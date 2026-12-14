"""Reglas de la organización del laboratorio (1.7.0).

Principio: la SECCIÓN identifica quién utiliza o administra un elemento; la UBICACIÓN identifica dónde está
físicamente. Ambas son independientes, pero relacionables:

- Una unidad de almacenamiento tiene una modalidad de uso (general, compartida o exclusiva) con sus secciones
  autorizadas y una finalidad (reactivos, muestras, ambos u otros materiales). Son independientes entre sí.
- Un compartimento hereda las restricciones de su unidad (y de sus divisiones superiores) y solo puede
  restringirlas más: nunca ampliar secciones ni finalidades.
- Que una ubicación sea accesible para una sección NO autoriza a esa sección a consumir un producto ni a ver
  registros de otras secciones: la autorización de consumo la da el producto (`Product.sections`, vacío = todas)
  y la reserva del saldo (`StockBalance.section`, vacío = compartido).
"""
from dataclasses import dataclass, field
from decimal import Decimal

from django.db.models import Exists, OuterRef, Q

from apps.core.exceptions import BusinessError, ConfirmationRequired
from apps.core.models import SystemSetting
from apps.samples.models import INHERIT, PURPOSE_KINDS, UsageMode

KIND_LABELS = {"reagents": "reactivos e insumos", "samples": "muestras biológicas", "other": "otros materiales"}


@dataclass
class Rules:
    """Restricciones efectivas de una unidad o compartimento."""

    sections: frozenset | None = None  # None = uso general (todas las secciones)
    kinds: frozenset = field(default_factory=lambda: frozenset({"reagents", "samples"}))
    active: bool = True
    inactive_reason: str = ""
    temp_min: Decimal | None = None
    temp_max: Decimal | None = None
    temp_label: str = ""
    conditions: list = field(default_factory=list)
    name: str = ""

    @property
    def mode(self):
        if self.sections is None:
            return UsageMode.GENERAL
        return UsageMode.EXCLUSIVE if len(self.sections) == 1 else UsageMode.SHARED

    def allows_section(self, section_id):
        return self.sections is None or section_id in self.sections

    def allows_kind(self, kind):
        return kind in self.kinds

    def usable_by_user(self, user):
        ids = user.section_ids()
        return ids is None or self.sections is None or bool(self.sections & set(ids))


def _section_ids(obj):
    if getattr(obj, "_prefetched_objects_cache", {}).get("sections") is not None:
        return frozenset(s.pk for s in obj.sections.all())
    return frozenset(obj.sections.values_list("id", flat=True))


def own_sections(obj):
    """Secciones de la modalidad propia del registro; None = general (o «heredar» en un compartimento)."""
    if obj.usage_mode in (UsageMode.GENERAL, INHERIT):
        return None
    return _section_ids(obj)


def effective(unit, compartment=None):
    """Restricciones efectivas: unidad → divisiones superiores → compartimento (solo se restringen)."""
    from apps.samples.models import StorageEquipment

    sections = own_sections(unit)
    kinds = frozenset(PURPOSE_KINDS.get(unit.purpose, {"reagents", "samples"}))
    active, reason = True, ""
    if not unit.is_active:
        active, reason = False, f"La unidad {unit.name} está desactivada."
    elif unit.status != StorageEquipment.Status.OPERATIONAL:
        active, reason = False, f"La unidad {unit.name} no está operativa ({unit.get_status_display().lower()})."
    tmin, tmax, tlabel = unit.temp_min, unit.temp_max, unit.temperature_label
    conditions = [unit.conditions] if unit.conditions else []
    name = unit.name
    for c in (compartment.chain() if compartment is not None else []):
        if c.usage_mode != INHERIT:
            mine = own_sections(c)
            if mine is not None:
                sections = mine if sections is None else sections & mine
        if c.purpose != INHERIT:
            kinds = kinds & frozenset(PURPOSE_KINDS.get(c.purpose, set()))
        if not c.is_active and active:
            active, reason = False, f"El compartimento {c.name} está desactivado."
        if c.temperature_label or c.temp_min is not None or c.temp_max is not None:
            tmin, tmax, tlabel = c.temp_min, c.temp_max, c.temperature_label
        if c.conditions:
            conditions.append(c.conditions)
        name = f"{name} → {c.name}"
    return Rules(sections=sections, kinds=kinds, active=active, inactive_reason=reason, temp_min=tmin, temp_max=tmax,
                 temp_label=tlabel, conditions=conditions, name=name)


def parent_rules(unit, parent=None):
    return effective(unit, parent) if parent is not None else effective(unit)


def location_rules(location):
    """Restricciones de una dirección de stock. Una ubicación sin unidad (dato heredado o creada directamente)
    conserva la regla de 1.6.0: exclusiva de su sección si la tiene."""
    if location.storage_unit_id is None:
        sections = frozenset({location.section_id}) if location.section_id else None
        return Rules(sections=sections, kinds=frozenset({"reagents"}), active=location.is_active,
                     inactive_reason="" if location.is_active else f"La ubicación {location.code} está inactiva.",
                     temp_min=location.temp_min, temp_max=location.temp_max, name=location.name)
    rules = effective(location.storage_unit, location.compartment)
    if not location.is_active and rules.active:
        rules.active, rules.inactive_reason = False, f"La ubicación {location.code} está inactiva."
    return rules


# ------------------------------------------------------------------ validación de la configuración

def validate_usage(mode, sections, *, label="La unidad"):
    """Modalidad general: sin secciones. Compartida: dos o más. Exclusiva: exactamente una."""
    n = len(sections or [])
    if mode == UsageMode.SHARED and n < 2:
        raise BusinessError(f"{label} de uso compartido debe tener dos o más secciones autorizadas.")
    if mode == UsageMode.EXCLUSIVE and n != 1:
        raise BusinessError(f"{label} de uso exclusivo debe tener exactamente una sección.")


def validate_compartment_restrictions(unit, parent, mode, sections, purpose):
    """Un compartimento no puede ampliar las autorizaciones ni las finalidades de su unidad o división superior."""
    upper = parent_rules(unit, parent)
    if mode not in (INHERIT, UsageMode.GENERAL):
        validate_usage(mode, sections, label="El compartimento")
        if upper.sections is not None:
            extra = {s.pk if hasattr(s, "pk") else s for s in sections} - set(upper.sections)
            if extra:
                raise BusinessError("Un compartimento no puede autorizar secciones que su unidad o división superior no "
                                    "autoriza.")
    elif mode == UsageMode.GENERAL and upper.sections is not None:
        raise BusinessError("Un compartimento no puede ser de uso general si su unidad o división superior está "
                            "restringida a algunas secciones. Use «Heredar».")
    if purpose != INHERIT:
        mine = frozenset(PURPOSE_KINDS.get(purpose, set()))
        if not mine <= upper.kinds:
            allowed = ", ".join(KIND_LABELS[k] for k in sorted(upper.kinds)) or "ninguna"
            raise BusinessError(f"Un compartimento no puede ampliar la finalidad de su unidad (admite: {allowed}).")


# ------------------------------------------------------------------ verificación antes de almacenar

def temperature_policy():
    return SystemSetting.get("storage_temperature_policy") or "warn"


def temperature_conflict(rules, tmin, tmax, what):
    """Mensaje si el rango nominal de la ubicación no cumple el rango requerido. La temperatura nominal es una
    configuración, no una medición."""
    if (tmin is None and tmax is None) or (rules.temp_min is None and rules.temp_max is None):
        return None
    lo_ok = tmin is None or rules.temp_min is None or rules.temp_min >= tmin
    hi_ok = tmax is None or rules.temp_max is None or rules.temp_max <= tmax
    if lo_ok and hi_ok:
        return None
    rng = lambda a, b: f"{'—' if a is None else a} a {'—' if b is None else b} °C"
    return (f"{rules.name} (temperatura nominal {rng(rules.temp_min, rules.temp_max)}) no cumple la temperatura de "
            f"almacenamiento de {what} ({rng(tmin, tmax)}).")


def check_store(rules, *, kind, section_id=None, temperature=None, confirm_temperature=False, what="el producto"):
    """Verifica una asignación. Las restricciones obligatorias (estado, finalidad, secciones) siempre bloquean; la
    temperatura advierte o bloquea según `storage_temperature_policy`. Devuelve la lista de advertencias."""
    if not rules.active:
        raise BusinessError(rules.inactive_reason or "La ubicación no está activa.", reason="inactive")
    if not rules.allows_kind(kind):
        allowed = ", ".join(KIND_LABELS[k] for k in sorted(rules.kinds)) or "ningún elemento"
        raise BusinessError(f"{rules.name} no está autorizada para almacenar {KIND_LABELS[kind]} (finalidad: {allowed}).",
                            reason="purpose")
    if section_id is not None and not rules.allows_section(section_id):
        raise BusinessError(f"{rules.name} no está autorizada para la sección indicada ({rules.mode.label.lower()}).",
                            reason="section")
    warnings = []
    if temperature is not None:
        msg = temperature_conflict(rules, *temperature, what)
        if msg:
            if temperature_policy() == "block":
                raise BusinessError(msg + " La política del laboratorio impide este almacenamiento.", reason="temperature")
            if confirm_temperature is None:
                warnings.append(msg)
            elif not confirm_temperature:
                raise ConfirmationRequired(msg + " ¿Desea continuar?", confirm="temperature", reason="temperature")
            else:
                warnings.append(msg)
    return warnings


# ------------------------------------------------------------------ autorización de stock por sección

def product_authorized_q(section_ids, ref="product_id"):
    """Productos autorizados para alguna de las secciones (lista vacía de secciones = todas). `ref` es el campo del
    queryset exterior que identifica al producto («pk» cuando se filtra Product directamente)."""
    from apps.catalog.models import Product

    through = Product.sections.through
    any_section = Exists(through.objects.filter(product_id=OuterRef(ref)))
    mine = Exists(through.objects.filter(product_id=OuterRef(ref), section_id__in=list(section_ids)))
    return ~any_section | mine


def stock_scope_q(user, *, movements=False):
    """Saldos (o movimientos) visibles para un usuario: reservados a sus secciones, o compartidos de productos
    autorizados para alguna de sus secciones. Compartir la ubicación no da acceso a nada."""
    ids = user.section_ids()
    if ids is None:
        return Q()
    q = Q(section_id__in=ids) | (Q(section__isnull=True) & product_authorized_q(ids))
    if movements:
        q |= Q(consumer_section_id__in=ids)
    return q


def section_stock_q(section_id):
    """Filtro «por sección» del inventario: lo reservado a ella y lo compartido que puede usar (exclusivos,
    compartidos y generales autorizados). Un saldo compartido aparece en cada sección autorizada, pero los
    indicadores consolidados lo cuentan una sola vez porque se calculan sobre filas únicas."""
    return Q(section_id=section_id) | (Q(section__isnull=True) & product_authorized_q([section_id]))


def product_allows_section(product, section_id):
    ids = set(product.sections.values_list("id", flat=True))
    return not ids or section_id in ids
