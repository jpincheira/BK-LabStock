"""Reglas del módulo de muestras. Toda modificación de ubicación pasa por aquí, dentro de transacciones atómicas.

Garantías (además de las restricciones de PostgreSQL de models.py):
- Correlativo de racks por (fecha, sección) con bloqueo de fila; nunca se reutiliza un número.
- Cada lectura de una sesión se guarda al instante, bajo bloqueo del rack, y es idempotente por `client_id`.
- Una lectura rechazada no avanza la posición. El cursor secuencial nunca retrocede.
- Una sola sesión activa por rack (bloqueo operativo con liberación por inactividad).
"""
import datetime
import re
from collections import defaultdict
from datetime import timedelta

from django.db import IntegrityError, transaction
from django.db.models import Count, Q
from django.utils import timezone

from apps.core.audit import audit
from apps.core.exceptions import BusinessError, ConfirmationRequired

from . import config
from .geometry import Geometry
from .models import (GEOMETRY_KEYS, Rack, RackMovement, RackPosition, RackSequence, RackTemplate, RackTemplateVersion,
                     RetentionPolicy, Sample, SampleDisposal, SampleEvent, SampleWithdrawal, StorageCompartment,
                     StorageEquipment, StorageNode, StorageScanEvent, StorageSession)


class Conflict(BusinessError):
    http_status = 409
    code = "conflict"


# ------------------------------------------------------------------ acceso por sección

def section_filter(user, field="section_id"):
    ids = user.section_ids()
    return Q() if ids is None else Q(**{f"{field}__in": ids})


def visible_racks(user):
    """Racks de las secciones del usuario (sección responsable del rack).

    1.7.0: compartir una unidad de almacenamiento con otra sección NO da acceso a sus racks."""
    ids = user.section_ids()
    qs = Rack.objects.filter(deleted=False)
    return qs if ids is None else qs.filter(section_id__in=ids)


def visible_samples(user):
    ids = user.section_ids()
    qs = Sample.objects.all()
    if ids is None:
        return qs
    # 1.7.0: la visibilidad depende de la sección de la muestra o del rack, nunca de la unidad física compartida.
    return qs.filter(Q(section_id__in=ids) | Q(position__rack__section_id__in=ids))


def check_section(user, section_id, what="esta sección"):
    if section_id is not None and not user.can_access_section(section_id):
        raise PermissionDeniedError(f"No tiene acceso a {what}.")


def check_rack(user, rack):
    """Operar un rack exige acceso a su sección propietaria."""
    if rack.deleted:
        raise BusinessError("El rack fue eliminado.")
    if not user.can_access_section(rack.section_id):
        raise PermissionDeniedError(f"No tiene acceso a la sección propietaria del rack {rack.display_name}.")


def check_equipment(user, equipment):
    """Acceso a una unidad de almacenamiento: de uso general, o autorizada para alguna sección del usuario."""
    from apps.organization import rules as R

    if equipment is not None and not R.effective(equipment).usable_by_user(user):
        raise PermissionDeniedError(f"No tiene acceso a la unidad de almacenamiento {equipment.name}: no está "
                                    "autorizada para sus secciones.")


def check_sample(user, sample):
    if not user.can_access_section(sample.section_id):
        raise PermissionDeniedError(f"No tiene acceso a la sección propietaria de la muestra {sample.barcode}.")


class PermissionDeniedError(BusinessError):
    http_status = 403
    code = "forbidden"


# ------------------------------------------------------------------ ubicaciones

NODE_KEYS = {"site": "site", "building": "building", "floor": "floor", "area": "area"}


def effective_temperature(rack=None, compartment=None, equipment=None):
    """Temperatura nominal efectiva y su origen: rack → compartimento más cercano → equipo."""
    if rack is not None:
        compartment, equipment = rack.compartment, rack.equipment
        if rack.temperature_label or rack.temp_min is not None or rack.temp_max is not None:
            return {"label": rack.temperature_label, "min": rack.temp_min, "max": rack.temp_max, "source": "rack"}
    for comp in reversed(compartment.chain() if compartment else []):
        if comp.temperature_label or comp.temp_min is not None or comp.temp_max is not None:
            return {"label": comp.temperature_label, "min": comp.temp_min, "max": comp.temp_max, "source": "compartment"}
    if equipment is not None:
        return {"label": equipment.temperature_label, "min": equipment.temp_min, "max": equipment.temp_max, "source": "equipment"}
    return {"label": "", "min": None, "max": None, "source": None}


def _num(v):
    return None if v is None else float(v)


def place_info(equipment, compartment=None, rack=None):
    """Ubicación estructurada (para mostrar y para guardar en el historial) de un equipo/compartimento/rack."""
    nodes = equipment.node.chain() if equipment and equipment.node_id else []
    info = {"site": "", "building": "", "floor": "", "area": "", "levels": [], "section": "",
            "equipment": None, "temperature": "", "temperature_source": None, "compartments": [], "shelf_or_tray": "",
            "rack": None, "text": ""}
    for n in nodes:
        key = NODE_KEYS.get(n.kind)
        if key and not info[key]:
            info[key] = n.name
        else:
            info["levels"].append({"kind": n.get_kind_display(), "name": n.name})
    if equipment is not None:
        # 1.7.0: la unidad no pertenece a una sección; se informa su modalidad de uso.
        from apps.organization import rules as R

        info["usage_mode"] = R.effective(equipment, compartment).mode.label
        info["equipment"] = {"id": equipment.id, "code": equipment.code, "name": equipment.name,
                             "type": equipment.get_equipment_type_display(), "status": equipment.status}
    comps = compartment.chain() if compartment else []
    info["compartments"] = [{"id": c.id, "code": c.code, "name": c.name, "kind": c.kind, "kind_label": c.get_kind_display()} for c in comps]
    info["shelf_or_tray"] = next((c.name for c in reversed(comps) if c.kind in ("shelf", "tray")), "")
    temp = effective_temperature(rack=rack) if rack is not None else effective_temperature(compartment=compartment, equipment=equipment)
    info["temperature"], info["temperature_source"] = temp["label"], temp["source"]
    info["temp_min"], info["temp_max"] = _num(temp["min"]), _num(temp["max"])
    if rack is not None:
        info["rack"] = {"id": rack.id, "display_name": rack.display_name, "barcode": rack.barcode}
        info["section"] = rack.section.name  # sección responsable del rack: independiente de la ubicación física
    parts = [n.name for n in nodes]
    if equipment is not None:
        parts.append(equipment.name + (f" ({info['temperature']})" if info["temperature"] else ""))
    parts += [c.name for c in comps]
    if rack is not None:
        parts.append(f"Rack {rack.display_name}")
    info["text"] = " / ".join(parts)
    return info


def rack_location(rack):
    if rack.equipment_id is None:
        info = place_info(None, None, rack)
        info["text"] = f"Rack {rack.display_name} (sin ubicación física asignada)"
        return info
    return place_info(rack.equipment, rack.compartment, rack)


def sample_location(sample):
    """Ubicación ACTUAL de la muestra (derivada de su posición), o None si no está almacenada."""
    if sample.position_id is None:
        return None
    pos = sample.position
    info = rack_location(pos.rack)
    g = Geometry.from_config(pos.rack.geometry)
    rows, cols = g.axis_labels()
    info.update(position=pos.label, row=rows[pos.row] if pos.row < len(rows) else str(pos.row + 1),
                col=cols[pos.col] if pos.col < len(cols) else str(pos.col + 1), position_id=pos.id)
    info["text"] = f"{info['text']} / Posición {pos.label}"
    return info


def position_text(pos):
    return f"{rack_location(pos.rack)['text']} / Posición {pos.label}" if pos else ""


def last_known_location(sample):
    """Última ubicación conocida (histórica) de una muestra que ya no está almacenada."""
    ev = sample.events.exclude(from_location="").filter(action__in=["withdrawn", "discarded", "moved"]).first()
    if ev:
        return {"text": ev.from_location, "at": ev.created_at, "action": ev.get_action_display()}
    ev = sample.events.exclude(to_location="").first()
    return {"text": ev.to_location, "at": ev.created_at, "action": ev.get_action_display()} if ev else None


# ------------------------------------------------------------------ prevención de ciclos

def check_node_parent(node, parent):
    guard, p = 0, parent
    while p is not None and guard < 100:
        if node.pk and p.pk == node.pk:
            raise BusinessError("La jerarquía no puede contener ciclos: un nivel no puede quedar dentro de sí mismo.")
        p, guard = p.parent, guard + 1


def check_compartment_parent(comp, parent, equipment):
    if parent is None:
        return
    if parent.equipment_id != equipment.id:
        raise BusinessError("La división superior debe pertenecer al mismo equipo.")
    guard, p = 0, parent
    while p is not None and guard < 100:
        if comp.pk and p.pk == comp.pk:
            raise BusinessError("La jerarquía no puede contener ciclos: una división no puede quedar dentro de sí misma.")
        p, guard = p.parent, guard + 1


# ------------------------------------------------------------------ plantillas

def validate_geometry(cfg):
    g = Geometry.from_config(cfg)
    errs = g.errors()
    if errs:
        raise BusinessError(" ".join(errs))
    return g


def snapshot_template(template, user):
    """Nueva versión inmutable de la plantilla (al crearla y cada vez que cambia su configuración)."""
    return RackTemplateVersion.objects.create(template=template, version=template.version, config=template.config(),
                                              created_by=user)


@transaction.atomic
def save_template(template, data, *, user, request=None):
    creating = template.pk is None
    before = template.config() if not creating else {}
    for k, v in data.items():
        setattr(template, k, v)
    validate_geometry(template.config())
    if not creating and template.config() != before:
        template.version += 1
    template.save()
    if creating or template.config() != before:
        snapshot_template(template, user)
    changes = {k: [before.get(k), v] for k, v in template.config().items() if before.get(k) != v}
    audit("create" if creating else "update", request=request, user=user, obj=template, entity="racktemplate",
          changes=changes, detail=f"Versión {template.version}")
    return template


# ------------------------------------------------------------------ identificación de racks

def _section_token(section, mode):
    return section.code if mode == "code" else section.name


def rack_identity(section, date, number, cfg=None):
    cfg = cfg or config.get()
    fmt = config.DATE_FORMATS.get(cfg["rack_date_format"], "%d/%m/%Y")
    sep = cfg["rack_separator"] if cfg["rack_separator"] is not None else " "
    digits = max(1, min(int(cfg["rack_digits"] or 3), 6))
    parts = [p for p in (cfg["rack_prefix"], date.strftime(fmt), _section_token(section, cfg["rack_section_label"]),
                         f"{number:0{digits}d}", cfg["rack_suffix"]) if p]
    display = sep.join(parts)
    code = re.sub(r"[^A-Z0-9]", "", section.code.upper()) or f"S{section.id}"
    prefix = re.sub(r"[^A-Z0-9]", "", (cfg["rack_barcode_prefix"] or "R").upper()) or "R"
    barcode = f"{prefix}-{code}-{date:%Y%m%d}-{number:0{max(3, digits)}d}"
    if Rack.objects.filter(display_name=display).exists():
        base = display
        suffix = 2
        while Rack.objects.filter(display_name=display).exists():
            tail = f" ({suffix})"
            display = base[:160-len(tail)] + tail
            suffix += 1
    return display, barcode


def next_sequence_number(section, date):
    """Siguiente correlativo bajo bloqueo de fila. Llamar dentro de una transacción."""
    RackSequence.objects.get_or_create(section=section, date=date)  # carrera: get_or_create reintenta con la unicidad
    seq = RackSequence.objects.select_for_update().get(section=section, date=date)
    seq.last_number += 1
    seq.save(update_fields=["last_number"])
    return seq.last_number


def build_positions(rack, g):
    RackPosition.objects.bulk_create([
        RackPosition(rack=rack, row=p["row"], col=p["col"], label=p["label"], fill_index=p["fill_index"],
                     state=RackPosition.State.AVAILABLE if p["enabled"] else RackPosition.State.BLOCKED)
        for p in g.positions()])


def validate_placement(equipment, compartment, section_id=None, moving_rack=None):
    """Valida el destino de un rack contra la organización central (1.7.0): unidad y compartimento activos,
    finalidad «muestras», sección responsable del rack autorizada y capacidad del compartimento (si está en racks)."""
    from apps.organization import rules as R

    if compartment is not None and equipment is None:
        equipment = compartment.equipment
    if compartment is not None and compartment.equipment_id != equipment.id:
        raise BusinessError("El compartimento no pertenece al equipo seleccionado.")
    if equipment is not None and not equipment.is_active:
        raise BusinessError(f"El equipo {equipment.name} está desactivado.")
    if compartment is not None and not compartment.is_active:
        raise BusinessError(f"El compartimento {compartment.name} está desactivado.")
    if equipment is not None:
        rules = R.effective(equipment, compartment)
        if not rules.allows_kind("samples"):
            raise BusinessError(f"{rules.name} no está autorizada para almacenar muestras biológicas.", reason="purpose")
        if section_id is not None and not rules.allows_section(section_id):
            raise BusinessError(f"{rules.name} no está autorizada para la sección responsable del rack "
                                f"({rules.mode.label.lower()}).", reason="section")
        if compartment is not None and compartment.capacity and (compartment.capacity_unit or "").lower().startswith("rack"):
            used = Rack.objects.filter(compartment=compartment).exclude(state=Rack.State.ARCHIVED)
            if moving_rack is not None:
                used = used.exclude(pk=moving_rack.pk)
            if used.count() >= compartment.capacity:
                raise BusinessError(f"El compartimento {compartment.name} está completo ({compartment.capacity} "
                                    f"{compartment.capacity_unit}).", reason="capacity")
    return equipment, compartment


def create_rack(*, user, section, template=None, geometry=None, container_type=None, equipment=None, compartment=None,
                notes="", temperature_label="", temp_min=None, temp_max=None, fill_mode=None, request=None):
    """Crea un rack físico con identificador automático y sus posiciones. Seguro ante creación simultánea."""
    check_section(user, section.id, f"la sección {section.name}")
    if not section.is_active:
        raise BusinessError("La sección propietaria está desactivada.")
    if template is not None and not template.is_active:
        raise BusinessError("La plantilla está desactivada.")
    if template is None and not geometry:
        raise BusinessError("Seleccione una plantilla de rack.")
    equipment, compartment = validate_placement(equipment, compartment, section_id=section.id)
    check_equipment(user, equipment)
    cfg_geom = {k: v for k, v in (template.config() if template else geometry).items()}
    g = validate_geometry(cfg_geom)
    if container_type is None and template is not None:
        container_type = template.container_type
    cfg = config.get()
    for attempt in range(3):
        try:
            with transaction.atomic():
                date = config.local_today()
                number = next_sequence_number(section, date)
                display, barcode = rack_identity(section, date, number, cfg)
                version = template.versions.filter(version=template.version).first() if template else None
                if template is not None and version is None:
                    version = snapshot_template(template, user)
                rack = Rack.objects.create(
                    display_name=display, barcode=barcode, section=section, created_date=date, sequence_number=number,
                    template=template, template_version=version, geometry=cfg_geom, rows=g.rows, cols=g.cols,
                    container_type=container_type, equipment=equipment, compartment=compartment, notes=notes,
                    temperature_label=temperature_label or "", temp_min=temp_min, temp_max=temp_max,
                    fill_mode=fill_mode or cfg["default_fill_mode"], created_by=user)
                build_positions(rack, g)
                loc = rack_location(rack)
                RackMovement.objects.create(rack=rack, action=RackMovement.Action.CREATED, user=user,
                                            to_equipment=equipment, to_compartment=compartment,
                                            to_location=loc["text"] if equipment else "",
                                            data={"template": template.name if template else None,
                                                  "template_version": version.version if version else None})
                audit("create", user=user, request=request, obj=rack, entity="rack",
                      changes={"identificador": [None, display], "código": [None, barcode], "ubicación": [None, loc["text"]]})
                return rack
        except IntegrityError:
            # El nombre visible puede coincidir si dos secciones tienen el mismo nombre: se reintenta con el
            # siguiente correlativo (el número consumido no se reutiliza).
            if attempt == 2:
                raise BusinessError("No fue posible generar un identificador único para el rack. Revise el formato configurado.")
    raise AssertionError("inalcanzable")


# ------------------------------------------------------------------ estado y ocupación de racks

def rack_counts(rack_ids):
    """Ocupación de varios racks en dos consultas: {rack_id: {...}}."""
    rows = (RackPosition.objects.filter(rack_id__in=rack_ids, removed=False)
            .values("rack_id").annotate(total=Count("id"),
                                         enabled=Count("id", filter=Q(fill_index__isnull=False)),
                                         occupied=Count("id", filter=Q(sample__isnull=False)),
                                         blocked=Count("id", filter=Q(state="blocked", sample__isnull=True)),
                                         reserved=Count("id", filter=Q(state="reserved", sample__isnull=True)),
                                         free=Count("id", filter=Q(state="available", sample__isnull=True, fill_index__isnull=False))))
    out = {r["rack_id"]: r for r in rows}
    for rid in rack_ids:
        out.setdefault(rid, {"rack_id": rid, "total": 0, "enabled": 0, "occupied": 0, "blocked": 0, "reserved": 0, "free": 0})
    return out


def free_positions(rack):
    return (RackPosition.objects.filter(rack=rack, removed=False, fill_index__isnull=False, state=RackPosition.State.AVAILABLE,
                                        sample__isnull=True).order_by("fill_index"))


def next_position(rack, mode=None):
    """Próxima posición según la estrategia. Devuelve (posición o None, motivo)."""
    mode = mode or rack.fill_mode
    free = free_positions(rack)
    if mode == Rack.FillMode.REUSE:
        pos = free.first()
        return (pos, None) if pos else (None, "full")
    pos = free.filter(fill_index__gte=rack.fill_cursor).first()
    if pos:
        return pos, None
    return (None, "sequence_exhausted") if free.exists() else (None, "full")


def occupancy_label(counts):
    if counts["occupied"] == 0:
        return "empty"
    if counts["free"] == 0:
        return "full"
    return "partial"


OCCUPANCY_LABELS = {"empty": "Vacío", "partial": "Parcialmente ocupado", "full": "Completo"}


def rack_status(rack, counts=None):
    counts = counts or rack_counts([rack.id])[rack.id]
    occ = occupancy_label(counts)
    if rack.state != Rack.State.ACTIVE:
        return rack.state, rack.get_state_display()
    return occ, OCCUPANCY_LABELS[occ]


def rack_summary(rack, counts=None, with_next=True):
    counts = counts or rack_counts([rack.id])[rack.id]
    status, label = rack_status(rack, counts)
    out = {"capacity": counts["enabled"], "physical_capacity": rack.rows * rack.cols, "occupied": counts["occupied"],
           "available": counts["free"], "blocked": counts["blocked"], "reserved": counts["reserved"],
           "status": status, "status_label": label, "occupancy": occupancy_label(counts)}
    if with_next:
        pos, reason = next_position(rack)
        out["next_position"] = pos.label if pos else None
        out["next_position_id"] = pos.id if pos else None
        out["next_reason"] = reason
    return out


def accepts_samples(rack):
    """None si el rack admite nuevas muestras; si no, el motivo."""
    if rack.state == Rack.State.CLOSED:
        return "El rack está cerrado para nuevos ingresos."
    if rack.state == Rack.State.OUT_OF_SERVICE:
        return "El rack está fuera de servicio."
    if rack.state == Rack.State.ARCHIVED:
        return "El rack está archivado."
    if rack.state == Rack.State.IN_TRANSIT:
        return "El rack está en traslado."
    if rack.equipment_id is None:
        return "El rack no tiene una ubicación física asignada. Asígnele un equipo antes de almacenar."
    if not rack.equipment.usable:
        return f"El equipo {rack.equipment.name} no está operativo ({rack.equipment.get_status_display().lower()})."
    return None


# ------------------------------------------------------------------ conservación

def matching_policy(sample, rack=None):
    temp_label = effective_temperature(rack=rack)["label"] if rack is not None else ""
    best, best_score = None, -1
    for p in RetentionPolicy.objects.filter(is_active=True):
        criteria = [(p.sample_type_id, sample.sample_type_id), (p.section_id, sample.section_id),
                    (p.container_type_id, sample.container_type_id)]
        if any(want is not None and want != have for want, have in criteria):
            continue
        if p.temperature_label and p.temperature_label.strip().lower() != (temp_label or "").strip().lower():
            continue
        score = sum(want is not None for want, _ in criteria) + bool(p.temperature_label)
        if score > best_score:
            best, best_score = p, score
    return best


def apply_retention(sample, rack=None):
    """Calcula la eliminación programada desde la política aplicable (si la muestra no tiene una fecha manual)."""
    policy = matching_policy(sample, rack)
    sample.retention_policy = policy
    base = (timezone.localtime(sample.stored_at, config.tz()).date() if sample.stored_at else config.local_today())
    sample.discard_due = base + timedelta(days=policy.days) if policy and policy.days is not None else None


def temperature_conflict(sample_type, rack):
    """Texto del conflicto si la temperatura del rack no cumple la requerida por el tipo de muestra."""
    if sample_type is None or (sample_type.temp_min is None and sample_type.temp_max is None):
        return None
    t = effective_temperature(rack=rack)
    if t["min"] is None and t["max"] is None:
        return None
    lo = t["min"] if t["min"] is not None else t["max"]
    hi = t["max"] if t["max"] is not None else t["min"]
    if (sample_type.temp_min is not None and lo < sample_type.temp_min) or (sample_type.temp_max is not None and hi > sample_type.temp_max):
        req = f"{sample_type.temp_min if sample_type.temp_min is not None else '−∞'} a {sample_type.temp_max if sample_type.temp_max is not None else '+∞'} °C"
        return f"Temperatura incompatible: {sample_type.name} requiere {req} y el rack está a {t['label'] or f'{lo} a {hi} °C'}."
    return None


# ------------------------------------------------------------------ historial

def event(sample, action, user, *, from_pos=None, to_pos=None, from_location="", to_location="", reason="", changes=None,
          session=None, rack_movement=None, disposal=None):
    return SampleEvent.objects.create(
        sample=sample, action=action, user=user, from_position=from_pos, to_position=to_pos,
        from_location=(from_location or position_text(from_pos))[:400], to_location=(to_location or position_text(to_pos))[:400],
        reason=reason[:300], changes=changes or {}, session=session, rack_movement=rack_movement, disposal=disposal)


# ------------------------------------------------------------------ sesiones de almacenamiento

def _session_expired(session, cfg):
    return session.last_activity_at < timezone.now() - timedelta(minutes=int(cfg["lock_timeout_minutes"] or 15))


def _close_session(session, user=None, note=""):
    session.status = StorageSession.Status.FINISHED
    session.ended_at = timezone.now()
    session.ended_by = user
    session.save(update_fields=["status", "ended_at", "ended_by"])
    Rack.objects.filter(pk=session.rack_id, locked_by=session).update(locked_by=None)
    audit("samples_session_end", user=user, entity="storagesession",
          detail=f"Sesión {session.uid} en {session.rack.display_name}: {session.stored_count} muestra(s). {note}".strip())


DEFAULT_KEYS = ("sample_type", "container_type", "section", "stored_date", "received_date", "retention_policy", "notes",
                "volume_ml")


def clean_defaults(defaults, rack, user):
    from .models import ContainerType, RetentionPolicy as RP, SampleType
    from apps.core.models import Section
    d = {k: v for k, v in (defaults or {}).items() if k in DEFAULT_KEYS and v not in ("", None)}
    out = {}
    if "sample_type" in d:
        st = SampleType.objects.filter(pk=d["sample_type"], is_active=True).first()
        if not st:
            raise BusinessError("Tipo de muestra no válido.")
        out["sample_type"] = st.id
        conflict = temperature_conflict(st, rack)
        if conflict:
            raise BusinessError(conflict, reason="temperature")
    ct_id = d.get("container_type") or rack.container_type_id
    if ct_id:
        ct = ContainerType.objects.filter(pk=ct_id).first()
        if not ct:
            raise BusinessError("Tipo de recipiente no válido.")
        if rack.container_type_id and ct.id != rack.container_type_id:
            raise BusinessError(f"Tipo de recipiente incompatible: el rack admite {rack.container_type.name} y la sesión indica {ct.name}.",
                                reason="container")
        out["container_type"] = ct.id
    section_id = int(d.get("section") or rack.section_id)
    if not Section.objects.filter(pk=section_id, is_active=True).exists():
        raise BusinessError("Sección propietaria no válida.")
    check_section(user, section_id, "la sección propietaria indicada")
    out["section"] = section_id
    for key in ("stored_date", "received_date"):
        if key in d:
            try:
                value = datetime.date.fromisoformat(str(d[key])[:10])
            except ValueError:
                raise BusinessError("Fecha no válida.")
            if value > config.local_today():
                raise BusinessError("La fecha no puede ser futura.")
            out[key] = value.isoformat()
    if "retention_policy" in d:
        if not RP.objects.filter(pk=d["retention_policy"], is_active=True).exists():
            raise BusinessError("Política de conservación no válida.")
        out["retention_policy"] = int(d["retention_policy"])
    if "volume_ml" in d:
        out["volume_ml"] = str(d["volume_ml"])
    if "notes" in d:
        out["notes"] = str(d["notes"])[:500]
    return out


def start_session(*, user, rack, defaults=None, fill_mode=None, takeover=False, request=None):
    """Inicia (o reanuda) la sesión del usuario en un rack. Bloquea el rack para otras sesiones."""
    cfg = config.get()
    with transaction.atomic():
        rack = Rack.objects.select_for_update(of=("self",)).select_related("equipment", "compartment", "section").get(pk=rack.pk)
        check_rack(user, rack)
        reason = accepts_samples(rack)
        if reason:
            raise BusinessError(reason, reason="rack_unavailable")
        current = StorageSession.objects.filter(rack=rack, status=StorageSession.Status.ACTIVE).select_related("user").first()
        if current is not None:
            if current.user_id == user.id:
                return current, True
            if not (takeover and (_session_expired(current, cfg) or user.has_code("samples.configure"))):
                who = current.user.get_full_name() or current.user.username
                raise Conflict(f"El rack está en uso por {who} desde {timezone.localtime(current.started_at):%d-%m-%Y %H:%M} "
                               f"(última lectura {timezone.localtime(current.last_activity_at):%H:%M}).",
                               reason="locked", locked_by=who, expired=_session_expired(current, cfg),
                               can_takeover=_session_expired(current, cfg) or user.has_code("samples.configure"))
            _close_session(current, user, note=f"Liberada por {user.username} (toma del rack).")
        mode = fill_mode or rack.fill_mode
        if mode not in Rack.FillMode.values:
            raise BusinessError("Estrategia de llenado no válida.")
        clean = clean_defaults(defaults, rack, user)
        loc = rack_location(rack)
        session = StorageSession.objects.create(rack=rack, user=user, fill_mode=mode, defaults=clean, location_text=loc["text"][:400])
        rack.locked_by = session
        if mode != rack.fill_mode:
            rack.fill_mode = mode
        rack.save(update_fields=["locked_by", "fill_mode"])
        audit("samples_session_start", user=user, request=request, entity="storagesession",
              detail=f"Sesión {session.uid} en {rack.display_name} ({loc['text']}), modo {session.get_fill_mode_display()}.")
        return session, False


def heartbeat(session, user):
    if session.user_id != user.id:
        raise PermissionDeniedError("La sesión pertenece a otro usuario.")
    StorageSession.objects.filter(pk=session.pk, status="active").update(last_activity_at=timezone.now())


CONTROL = re.compile(r"[\x00-\x1f\x7f]")


def normalize_code(code):
    return CONTROL.sub("", str(code or "")).strip()


def validate_code(code, cfg):
    if not code:
        return "Lectura vacía."
    if len(code) < int(cfg["barcode_min_length"] or 1):
        return f"Código demasiado corto (mínimo {cfg['barcode_min_length']} caracteres)."
    if len(code) > int(cfg["barcode_max_length"] or 80) or len(code) > 80:
        return f"Código demasiado largo (máximo {min(int(cfg['barcode_max_length'] or 80), 80)} caracteres)."
    if not re.fullmatch(r"[\x20-\x7e]+", code):
        return "El código contiene caracteres no válidos."
    if cfg["barcode_pattern"]:
        try:
            if not re.fullmatch(cfg["barcode_pattern"], code):
                return "El código no cumple el formato configurado para las muestras."
        except re.error:
            pass
    return None


def sample_brief(sample, with_location=True):
    out = {"id": sample.id, "uid": str(sample.uid), "barcode": sample.barcode, "external_code": sample.external_code,
           "status": sample.status, "status_label": sample.get_status_display(),
           "sample_type": sample.sample_type.name if sample.sample_type_id else "",
           "stored_at": sample.stored_at, "section": sample.section.name, "parent": sample.parent.barcode if sample.parent_id else None}
    if with_location:
        loc = sample_location(sample)
        out["location"] = loc
        if loc is None:
            out["last_known_location"] = last_known_location(sample)
    return out


def _scan_result(scan, session, rack, sample=None, extra=None):
    counts = rack_counts([rack.id])[rack.id]
    out = {"seq": scan.seq, "client_id": scan.client_id, "code": scan.code, "result": scan.result, "reason": scan.reason,
           "message": scan.message, "position": scan.position_label, "position_id": scan.position_id,
           "created_at": scan.created_at, "rack": rack_summary(rack, counts),
           "session": {"stored_count": session.stored_count, "rejected_count": session.rejected_count,
                       "first_label": session.first_label, "last_label": session.last_label,
                       "next_target": session.next_target.label if session.next_target_id else None}}
    if sample is not None:
        out["sample"] = sample_brief(sample)
    if extra:
        out.update(extra)
    return out


def _record(session, client_id, code, result, reason="", message="", sample=None, position=None, origin=None):
    seq = (session.scans.order_by("-seq").values_list("seq", flat=True).first() or 0) + 1
    scan = StorageScanEvent.objects.create(session=session, seq=seq, client_id=client_id, code=code[:200], result=result,
                                           reason=reason, message=message[:400], sample=sample, position=position,
                                           position_label=position.label if position else "",
                                           batch=origin.batch if origin else None,
                                           source_position=origin.source_position if origin else "")
    fields = ["last_activity_at"]
    session.last_activity_at = timezone.now()
    if result != StorageScanEvent.Result.STORED:
        session.rejected_count += 1
        fields.append("rejected_count")
    session.save(update_fields=fields)
    return scan


def _lock_session(session):
    """Bloquea el rack y la sesión (en ese orden, igual en todo el módulo). Llamar dentro de una transacción."""
    rack = Rack.objects.select_for_update(of=("self",)).select_related("equipment", "compartment", "section", "container_type").get(pk=session.rack_id)
    session = StorageSession.objects.select_for_update(of=("self",)).select_related("next_target").get(pk=session.pk)
    return rack, session


def _check_session(session, rack, user):
    if session.user_id != user.id:
        raise PermissionDeniedError("La sesión pertenece a otro usuario.")
    if session.status != StorageSession.Status.ACTIVE:
        raise Conflict("La sesión de almacenamiento ya finalizó. Inicie una nueva para continuar.", reason="session_closed")
    if rack.locked_by_id != session.id:
        raise Conflict("Otra sesión tomó el control de este rack. Finalice esta sesión y vuelva a seleccionar el rack.",
                       reason="lock_lost")


def scan(*, session, user, code, client_id, new_aliquot_of=None, additional_tube=False, request=None):
    """Procesa una lectura: registra/recupera la muestra, la asigna a la próxima posición y lo guarda al instante.

    Idempotente: reenviar el mismo `client_id` devuelve el resultado original sin repetir la operación.
    """
    cfg = config.get()
    client_id = str(client_id or "")[:64]
    if not client_id:
        raise BusinessError("Falta el identificador de la lectura (client_id).")
    with transaction.atomic():
        rack, session = _lock_session(session)
        prior = session.scans.filter(client_id=client_id).first()
        if prior is not None:
            return _scan_result(prior, session, rack, prior.sample, {"replayed": True})
        _check_session(session, rack, user)
        s, sample, extra = store_read(session=session, rack=rack, user=user, code=code, client_id=client_id, cfg=cfg,
                                      new_aliquot_of=new_aliquot_of, additional_tube=additional_tube, request=request)
        return _scan_result(s, session, rack, sample, extra)


def store_read(*, session, rack, user, code, client_id, cfg, new_aliquot_of=None, additional_tube=False, request=None, origin=None):
    """Motor de almacenamiento de UNA lectura. Lo comparten el escaneo individual (`scan`) y la importación por lotes
    desde el CSV de un extractor (`csv_batch`): mismas validaciones, misma asignación de posición, mismo cursor,
    misma conservación, mismos eventos y auditoría.

    Requiere una transacción abierta con el rack y la sesión bloqueados (`_lock_session`) y la sesión ya comprobada.
    Devuelve (StorageScanEvent, muestra o None, datos extra). Una lectura rechazada no avanza la posición.
    `origin` (lote de importación y posición en el extractor) solo se usa para la trazabilidad.
    """
    raw = str(code or "")
    code = normalize_code(raw)
    def reject(result, reason, message, sample=None, extra=None):
        return _record(session, client_id, code or raw[:200], result, reason, message, sample, origin=origin), sample, extra

    if code and Rack.objects.filter(barcode__iexact=code).exists():
        return reject(StorageScanEvent.Result.INVALID, "rack_code", "Se leyó el código de un rack, no el de una muestra.")
    invalid = validate_code(code, cfg)
    if invalid:
        return reject(StorageScanEvent.Result.INVALID, "invalid_format", invalid)
    unavailable = accepts_samples(rack)
    if unavailable:
        return reject(StorageScanEvent.Result.REJECTED, "rack_unavailable", unavailable)

    window = int(cfg["repeat_window_seconds"] or 0)
    last = session.scans.order_by("-seq").first()
    existing = Sample.objects.select_related("position__rack", "section", "sample_type", "parent").filter(
        barcode=code).exclude(status=Sample.Status.DISCARDED).first()
    if additional_tube:
        if new_aliquot_of or not existing or existing.status != Sample.Status.STORED:
            raise BusinessError("Vuelva a escanear el código para confirmar otro tubo.")
        check_sample(user, existing)
        existing = None
    parent = None
    if new_aliquot_of:
        parent = Sample.objects.filter(pk=new_aliquot_of).exclude(status=Sample.Status.DISCARDED).first()
        if parent is None:
            return reject(StorageScanEvent.Result.REJECTED, "parent_missing", "La muestra original indicada no existe o fue descartada.")
        check_sample(user, parent)
        if existing is not None:
            return reject(StorageScanEvent.Result.REJECTED, "duplicate", f"El código {code} ya pertenece a otra unidad física. "
                          "Una alícuota necesita un código de barras propio.", existing)
    if existing is not None:
        if existing.status == Sample.Status.STORED:
            if last and last.code == code and last.result == StorageScanEvent.Result.STORED and window and \
                    (timezone.now() - last.created_at).total_seconds() <= window:
                return reject(StorageScanEvent.Result.REPEATED, "repeated",
                              f"Lectura repetida: {code} ya se almacenó en {last.position_label}. No se registró de nuevo.", existing)
            loc = sample_location(existing)
            return reject(StorageScanEvent.Result.ALREADY_STORED, "already_stored",
                          f"La muestra {code} ya está almacenada en {loc['text']}. No se registró una segunda unidad.",
                          existing, {"actions": ["skip", "view", "move", "aliquot"]})
        if existing.status == Sample.Status.WITHDRAWN:
            return reject(StorageScanEvent.Result.REJECTED, "withdrawn",
                          f"La muestra {code} está retirada temporalmente. Regístrela desde «Retiros y devoluciones».", existing,
                          {"actions": ["view", "return"]})
        if not user.can_access_section(existing.section_id):
            return reject(StorageScanEvent.Result.REJECTED, "forbidden", "La muestra pertenece a una sección a la que no tiene acceso.")

    d = session.defaults or {}
    from .models import SampleType
    sample_type_id = existing.sample_type_id if existing and existing.sample_type_id else (parent.sample_type_id if parent else d.get("sample_type"))
    st = SampleType.objects.filter(pk=sample_type_id).first() if sample_type_id else None
    conflict = temperature_conflict(st, rack)
    if conflict:
        return reject(StorageScanEvent.Result.REJECTED, "temperature", conflict, existing)
    container_id = existing.container_type_id if existing and existing.container_type_id else d.get("container_type")
    if rack.container_type_id and container_id and container_id != rack.container_type_id:
        return reject(StorageScanEvent.Result.REJECTED, "container",
                      f"Tipo de recipiente incompatible con el rack ({rack.container_type.name}).", existing)

    # Posición: destino elegido explícitamente para esta lectura o la siguiente según la estrategia.
    target = session.next_target
    if target is not None:
        target = RackPosition.objects.select_for_update().filter(pk=target.pk).first()
        if target is None or target.removed or target.fill_index is None or target.state != RackPosition.State.AVAILABLE \
                or Sample.objects.filter(position=target).exists():
            session.next_target = None
            session.save(update_fields=["next_target"])
            return reject(StorageScanEvent.Result.REJECTED, "position_unavailable",
                          "La posición elegida manualmente ya no está disponible. Vuelva a escanear para usar la siguiente.")
        pos, why = target, None
    else:
        pos, why = next_position(rack, session.fill_mode)
    if pos is None:
        if why == "sequence_exhausted":
            return reject(StorageScanEvent.Result.REJECTED, "sequence_exhausted",
                          "El recorrido secuencial del rack está agotado, pero quedan posiciones libres anteriores. "
                          "Active la reutilización de espacios, elija una posición o seleccione otro rack.")
        return reject(StorageScanEvent.Result.REJECTED, "rack_full", "El rack está completo. Cree un rack nuevo o seleccione otro.")

    now = timezone.now()
    stored_at = now
    if d.get("stored_date"):
        sd = datetime.date.fromisoformat(d["stored_date"])
        if sd != config.local_today():
            stored_at = datetime.datetime.combine(sd, datetime.time(12, 0), tzinfo=config.tz())
    if existing is None:
        sample = Sample(barcode=code, additional_tube=additional_tube, parent=parent, sample_type_id=sample_type_id,
                        container_type_id=container_id or rack.container_type_id,
                        section_id=parent.section_id if parent else d.get("section") or rack.section_id,
                        received_date=datetime.date.fromisoformat(d["received_date"]) if d.get("received_date") else None,
                        volume_ml=d.get("volume_ml") or None, notes=d.get("notes", ""), created_by=user)
        created = True
    else:
        sample, created = existing, False
    sample.position = pos
    sample.status = Sample.Status.STORED
    sample.stored_at = sample.stored_at or stored_at
    if d.get("retention_policy") and created:
        policy = RetentionPolicy.objects.get(pk=d["retention_policy"])
        sample.retention_policy = policy
        base = timezone.localtime(sample.stored_at, config.tz()).date()
        sample.discard_due = base + timedelta(days=policy.days) if policy.days is not None else None
    elif created or sample.discard_due is None:
        apply_retention(sample, rack)
    try:
        with transaction.atomic():
            sample.save()
    except IntegrityError:
        # Carrera con otra sesión que registró el mismo código o la misma posición en el mismo instante.
        return reject(StorageScanEvent.Result.REJECTED, "conflict", "Conflicto simultáneo con otra operación. Escanee de nuevo.")
    if pos.fill_index is not None and pos.fill_index + 1 > rack.fill_cursor:
        rack.fill_cursor = pos.fill_index + 1
        rack.save(update_fields=["fill_cursor"])
    to_loc = position_text(pos)
    if created and parent is not None:
        event(parent, SampleEvent.Action.ALIQUOT, user, reason=f"Alícuota {code}", session=session)
    event(sample, SampleEvent.Action.STORED, user, to_pos=pos, to_location=to_loc, session=session,
          reason=origin.reason() if origin else "",
          changes={"posición": [None, pos.label]} if created else {"estado": ["registered", "stored"], "posición": [None, pos.label]})
    audit("samples_store", user=user, request=request, entity="sample", obj=sample,
          changes={"posición": [None, to_loc]},
          detail=f"Sesión {session.uid}" + (" · alícuota" if parent else "") + (f" · {origin.reason()}" if origin else ""))
    session.stored_count += 1
    session.first_label = session.first_label or pos.label
    session.last_label = pos.label
    session.next_target = None
    session.save(update_fields=["stored_count", "first_label", "last_label", "next_target"])
    s = _record(session, client_id, code, StorageScanEvent.Result.STORED, "", f"{code} → {pos.label}", sample, pos, origin=origin)
    return s, sample, {"created": created}


def set_next_target(session, user, position):
    """Acción explícita: la próxima lectura irá a esta posición libre (en vez de la automática)."""
    with transaction.atomic():
        session = StorageSession.objects.select_for_update().get(pk=session.pk)
        if session.user_id != user.id or session.status != "active":
            raise BusinessError("La sesión no está activa.")
        if position is not None:
            if position.rack_id != session.rack_id:
                raise BusinessError("La posición no pertenece al rack de la sesión.")
            if position.removed or position.fill_index is None or position.state != RackPosition.State.AVAILABLE or \
                    Sample.objects.filter(position=position).exists():
                raise BusinessError(f"La posición {position.label} no está disponible.")
        session.next_target = position
        session.save(update_fields=["next_target"])
        return session


def set_session_mode(session, user, mode):
    if mode not in Rack.FillMode.values:
        raise BusinessError("Estrategia de llenado no válida.")
    with transaction.atomic():
        session = StorageSession.objects.select_for_update().get(pk=session.pk)
        if session.user_id != user.id or session.status != "active":
            raise BusinessError("La sesión no está activa.")
        session.fill_mode = mode
        session.save(update_fields=["fill_mode"])
        Rack.objects.filter(pk=session.rack_id).update(fill_mode=mode)
        audit("samples_fill_mode", user=user, entity="rack", detail=f"{session.rack.display_name}: {session.get_fill_mode_display()}")
        return session


def finish_session(session, user, request=None):
    with transaction.atomic():
        session = StorageSession.objects.select_for_update(of=("self",)).select_related("rack").get(pk=session.pk)
        if session.user_id != user.id and not user.has_code("samples.configure"):
            raise PermissionDeniedError("Solo quien inició la sesión puede finalizarla.")
        if session.status == StorageSession.Status.ACTIVE:
            _close_session(session, user)
    return session_summary(session)


def session_summary(session):
    rack = session.rack
    rejected = list(session.scans.exclude(result=StorageScanEvent.Result.STORED).order_by("seq")
                    .values("seq", "code", "result", "reason", "message", "created_at"))
    return {"id": session.id, "uid": str(session.uid), "status": session.status, "rack": {"id": rack.id, "display_name": rack.display_name, "barcode": rack.barcode},
            "location": session.location_text or rack_location(rack)["text"], "started_at": session.started_at, "ended_at": session.ended_at,
            "user": session.user.get_full_name() or session.user.username, "stored_count": session.stored_count,
            "first_label": session.first_label, "last_label": session.last_label, "rejected_count": session.rejected_count,
            "rejected": rejected, "fill_mode": session.fill_mode, "fill_mode_label": session.get_fill_mode_display(),
            "imports": [{"batch": str(b.uid), "file_name": b.file_name, "stored": b.stored_count, "created_at": b.created_at}
                        for b in session.batches.order_by("created_at")],
            "rack_summary": rack_summary(rack)}


# ------------------------------------------------------------------ registro directo (API / LIS / alícuotas sin ubicar)

def register_sample(*, user, barcode, section, sample_type=None, container_type=None, external_code="", volume_ml=None,
                    received_date=None, notes="", parent=None, request=None):
    barcode = normalize_code(barcode)
    invalid = validate_code(barcode, config.get())
    if invalid:
        raise BusinessError(invalid)
    check_section(user, section.id, f"la sección {section.name}")
    if parent is not None:
        check_sample(user, parent)
    with transaction.atomic():
        if Sample.objects.filter(barcode=barcode).exclude(status=Sample.Status.DISCARDED).exists():
            raise Conflict(f"Ya existe una unidad física activa con el código {barcode}.", reason="duplicate")
        try:
            with transaction.atomic():
                sample = Sample.objects.create(barcode=barcode, section=section, sample_type=sample_type, container_type=container_type,
                                               external_code=external_code or "", volume_ml=volume_ml, received_date=received_date,
                                               notes=notes or "", parent=parent, created_by=user)
        except IntegrityError:
            raise Conflict(f"Ya existe una unidad física activa con el código {barcode}.", reason="duplicate")
        apply_retention(sample)
        sample.discard_due = None if sample.retention_policy is None else sample.discard_due
        sample.save(update_fields=["retention_policy", "discard_due"])
        event(sample, SampleEvent.Action.REGISTERED, user, reason="Registro sin ubicación")
        if parent is not None:
            event(parent, SampleEvent.Action.ALIQUOT, user, reason=f"Alícuota {barcode}")
        audit("create", user=user, request=request, obj=sample, entity="sample",
              changes={"código": [None, barcode]}, detail="Alícuota de " + parent.barcode if parent else "")
        return sample


EDITABLE_SAMPLE_FIELDS = ("external_code", "sample_type", "container_type", "volume_ml", "received_date", "notes")


def update_sample(sample, data, *, user, reason="", request=None):
    """Corrección trazable de datos administrativos (nunca de la ubicación: eso es un traslado)."""
    check_sample(user, sample)
    if sample.status == Sample.Status.DISCARDED:
        raise BusinessError("Una muestra descartada no se modifica.")
    changes = {}
    for k in EDITABLE_SAMPLE_FIELDS:
        if k in data:
            old = getattr(sample, k)
            new = data[k]
            if old != new:
                changes[k] = [str(old) if old is not None else None, str(new) if new is not None else None]
                setattr(sample, k, new)
    if not changes:
        return sample
    if not reason:
        raise BusinessError("Indique el motivo de la corrección.")
    with transaction.atomic():
        sample.save()
        event(sample, SampleEvent.Action.CORRECTED, user, reason=reason, changes=changes)
        audit("update", user=user, request=request, obj=sample, entity="sample", changes=changes, detail=reason)
    return sample


# ------------------------------------------------------------------ traslados

def _lock_target(rack, position, mode=None):
    """Valida y bloquea la posición de destino (o elige la siguiente). Llamar dentro de una transacción."""
    unavailable = accepts_samples(rack)
    if unavailable:
        raise BusinessError(unavailable)
    if position is not None:
        position = RackPosition.objects.select_for_update().get(pk=position.pk)
        if position.rack_id != rack.id:
            raise BusinessError("La posición no pertenece al rack de destino.")
        if position.removed or position.fill_index is None or position.state == RackPosition.State.BLOCKED:
            raise BusinessError(f"La posición {position.label} está bloqueada.")
        if Sample.objects.filter(position=position).exists():
            raise BusinessError(f"La posición {position.label} está ocupada.")
        return position
    pos, why = next_position(rack, mode)
    if pos is None:
        raise BusinessError("El rack de destino no tiene posiciones disponibles en su recorrido." if why == "sequence_exhausted"
                            else "El rack de destino está completo.")
    return RackPosition.objects.select_for_update().get(pk=pos.pk)


def _in_session_by_other(rack, user):
    s = StorageSession.objects.filter(rack=rack, status="active").exclude(user=user).first()
    if s and not _session_expired(s, config.get()):
        raise Conflict(f"El rack {rack.display_name} tiene una sesión de almacenamiento en curso de {s.user.username}. "
                       "Espere a que finalice para no alterar el orden de llenado.", reason="locked")


def move_sample(*, sample, rack, position=None, user, reason="", request=None):
    """Traslado individual atómico: libera la posición anterior y ocupa la nueva."""
    check_sample(user, sample)
    if not reason:
        raise BusinessError("Indique el motivo del traslado.")
    with transaction.atomic():
        rack = Rack.objects.select_for_update(of=("self",)).select_related("equipment").get(pk=rack.pk)
        check_rack(user, rack)
        check_equipment(user, rack.equipment)
        sample = Sample.objects.select_for_update().get(pk=sample.pk)
        if sample.status != Sample.Status.STORED:
            raise BusinessError(f"La muestra está «{sample.get_status_display()}»: solo se trasladan muestras almacenadas.")
        _in_session_by_other(rack, user)
        conflict = temperature_conflict(sample.sample_type, rack)
        if conflict:
            raise BusinessError(conflict)
        if rack.container_type_id and sample.container_type_id and rack.container_type_id != sample.container_type_id:
            raise BusinessError(f"Tipo de recipiente incompatible con el rack ({rack.container_type.name}).")
        target = _lock_target(rack, position)
        old = sample.position
        old_text = position_text(old)
        sample.position = None
        sample.status = Sample.Status.REGISTERED
        sample.save(update_fields=["position", "status"])
        sample.position = target
        sample.status = Sample.Status.STORED
        sample.save(update_fields=["position", "status", "updated_at"])
        if target.fill_index is not None and target.fill_index + 1 > rack.fill_cursor and rack.fill_mode == Rack.FillMode.SEQUENTIAL and position is None:
            rack.fill_cursor = target.fill_index + 1
            rack.save(update_fields=["fill_cursor"])
        new_text = position_text(target)
        event(sample, SampleEvent.Action.MOVED, user, from_pos=old, to_pos=target, from_location=old_text, to_location=new_text, reason=reason,
              changes={"posición": [old.label if old else None, target.label]})
        audit("samples_move", user=user, request=request, obj=sample, entity="sample",
              changes={"ubicación": [old_text, new_text]}, detail=reason)
        return sample


def move_rack(*, rack, equipment, compartment=None, user, reason, request=None, confirm_temperature=False):
    """Traslado de un rack completo. Las muestras conservan su posición; su ubicación se deriva del rack."""
    if not reason:
        raise BusinessError("Indique el motivo del traslado.")
    with transaction.atomic():
        rack = Rack.objects.select_for_update(of=("self",)).select_related("equipment", "compartment").get(pk=rack.pk)
        check_rack(user, rack)
        equipment, compartment = validate_placement(equipment, compartment, section_id=rack.section_id, moving_rack=rack)
        if equipment is None:
            raise BusinessError("Seleccione el equipo de destino.")
        check_equipment(user, equipment)
        _in_session_by_other(rack, user)
        if equipment.status != StorageEquipment.Status.OPERATIONAL:
            raise BusinessError(f"El equipo de destino no está operativo ({equipment.get_status_display().lower()}).")
        samples = list(Sample.objects.filter(position__rack=rack).select_related("sample_type", "position"))
        old_eq, old_comp = rack.equipment, rack.compartment
        old_text = rack_location(rack)["text"] if rack.equipment_id else ""
        rack.equipment, rack.compartment = equipment, compartment
        conflicts = sorted({c for c in (temperature_conflict(s.sample_type, rack) for s in samples) if c})
        if conflicts and not confirm_temperature:
            raise ConfirmationRequired("El destino tiene una temperatura incompatible con muestras del rack: " + " ".join(conflicts),
                                       reason="temperature", conflicts=conflicts)
        if rack.state == Rack.State.IN_TRANSIT:
            rack.state = Rack.State.ACTIVE
        rack.save(update_fields=["equipment", "compartment", "state"])
        new_text = rack_location(rack)["text"]
        mv = RackMovement.objects.create(rack=rack, action=RackMovement.Action.MOVED if old_eq else RackMovement.Action.LOCATION_ASSIGNED,
                                         user=user, from_equipment=old_eq, from_compartment=old_comp, to_equipment=equipment,
                                         to_compartment=compartment, from_location=old_text, to_location=new_text, reason=reason,
                                         sample_count=len(samples),
                                         data={"samples": [s.barcode for s in samples][:5000], "temperature_warnings": conflicts})
        for s in samples:
            event(s, SampleEvent.Action.RACK_MOVED, user, from_location=f"{old_text} / Posición {s.position.label}" if old_text else "",
                  to_location=f"{new_text} / Posición {s.position.label}", reason=reason, rack_movement=mv)
        audit("samples_rack_move", user=user, request=request, obj=rack, entity="rack",
              changes={"ubicación": [old_text, new_text]}, detail=f"{reason} · {len(samples)} muestra(s) afectada(s)")
        return rack, mv


def set_rack_state(rack, state, *, user, reason="", request=None):
    if state not in Rack.State.values:
        raise BusinessError("Estado no válido.")
    with transaction.atomic():
        rack = Rack.objects.select_for_update().get(pk=rack.pk)
        check_rack(user, rack)
        if rack.state == state:
            return rack
        if state in (Rack.State.CLOSED, Rack.State.OUT_OF_SERVICE, Rack.State.ARCHIVED, Rack.State.IN_TRANSIT):
            active = StorageSession.objects.filter(rack=rack, status="active").first()
            if active:
                _close_session(active, user, note=f"Cerrada al cambiar el rack a «{Rack.State(state).label}».")
        if state == Rack.State.ARCHIVED and Sample.objects.filter(position__rack=rack).exists():
            raise BusinessError("Solo se archiva un rack vacío. Traslade o descarte sus muestras primero.")
        old = rack.get_state_display()
        rack.state = state
        rack.save(update_fields=["state"])
        RackMovement.objects.create(rack=rack, action=RackMovement.Action.STATE, user=user, reason=reason,
                                    data={"from": old, "to": rack.get_state_display()},
                                    from_location=rack_location(rack)["text"], to_location=rack_location(rack)["text"])
        audit("samples_rack_state", user=user, request=request, obj=rack, entity="rack",
              changes={"estado": [old, rack.get_state_display()]}, detail=reason)
        return rack


def set_position_state(position, state, *, user, reason="", request=None):
    """Bloquear, reservar o liberar una posición. No se bloquea ni reserva una posición ocupada."""
    if state not in RackPosition.State.values:
        raise BusinessError("Estado de posición no válido.")
    with transaction.atomic():
        position = RackPosition.objects.select_for_update(of=("self",)).select_related("rack").get(pk=position.pk)
        check_rack(user, position.rack)
        if position.removed:
            raise BusinessError("La posición ya no existe en la geometría actual del rack.")
        if position.fill_index is None and state != RackPosition.State.BLOCKED:
            raise BusinessError("Esta posición no existe físicamente en el diseño del rack.")
        if state != RackPosition.State.AVAILABLE and Sample.objects.filter(position=position).exists():
            raise BusinessError(f"La posición {position.label} está ocupada. Traslade primero la muestra.")
        if position.state == RackPosition.State.RESERVED and state == RackPosition.State.AVAILABLE and position.reserved_for_id:
            w = SampleWithdrawal.objects.filter(sample_id=position.reserved_for_id, returned_at__isnull=True, reserved=True).first()
            if w:
                w.reserved = False
                w.save(update_fields=["reserved"])
        old = position.get_state_display()
        position.state = state
        if state != RackPosition.State.RESERVED:
            position.reserved_for = None
        position.note = reason[:200]
        position.save(update_fields=["state", "reserved_for", "note"])
        RackMovement.objects.create(rack=position.rack, action=RackMovement.Action.POSITION, user=user, reason=reason,
                                    data={"position": position.label, "from": old, "to": position.get_state_display()})
        audit("samples_position_state", user=user, request=request, obj=position.rack, entity="rack",
              changes={f"posición {position.label}": [old, position.get_state_display()]}, detail=reason)
        return position


# ------------------------------------------------------------------ retiros y devoluciones

def withdraw(*, sample, user, reason, destination="", reserve=True, request=None, expected_position=None, scanned=None):
    if not reason:
        raise BusinessError("Indique el motivo del retiro.")
    with transaction.atomic():
        sample = Sample.objects.select_for_update(of=("self",)).select_related("position__rack").get(pk=sample.pk)
        check_sample(user, sample)
        if sample.status != Sample.Status.STORED:
            raise BusinessError(f"La muestra está «{sample.get_status_display()}»: no se puede retirar.")
        if expected_position is not None or scanned is not None:
            if expected_position != sample.position_id or normalize_code(scanned) != sample.barcode:
                raise Conflict("La muestra o su posición cambiaron. Actualice la lista antes de continuar.")
        pos = RackPosition.objects.select_for_update().get(pk=sample.position_id)
        text = position_text(pos)
        sample.position = None
        sample.status = Sample.Status.WITHDRAWN
        sample.save(update_fields=["position", "status", "updated_at"])
        if reserve:
            pos.state = RackPosition.State.RESERVED
            pos.reserved_for = sample
            pos.note = f"Reservada para la devolución de {sample.barcode}"
            pos.save(update_fields=["state", "reserved_for", "note"])
        w = SampleWithdrawal.objects.create(sample=sample, withdrawn_by=user, reason=reason, destination=destination,
                                            original_position=pos, original_location=text, reserved=reserve)
        event(sample, SampleEvent.Action.WITHDRAWN, user, from_pos=pos, from_location=text, reason=reason,
              to_location=destination or "", changes={"reserva": [None, pos.label if reserve else "no"]})
        audit("samples_withdraw", user=user, request=request, obj=sample, entity="sample",
              changes={"ubicación": [text, destination or "Retirada"]}, detail=reason)
        return w


def return_sample(*, sample, user, mode="original", rack=None, position=None, reason="", request=None):
    """Devolución: a la posición original (reservada o libre), a la siguiente posición de un rack o a una posición elegida."""
    with transaction.atomic():
        sample = Sample.objects.select_for_update().get(pk=sample.pk)
        check_sample(user, sample)
        if sample.status != Sample.Status.WITHDRAWN:
            raise BusinessError("La muestra no está retirada.")
        w = SampleWithdrawal.objects.select_for_update().filter(sample=sample, returned_at__isnull=True).first()
        if mode == "original":
            if w is None or w.original_position_id is None:
                raise BusinessError("No se conoce la posición original.")
            target = RackPosition.objects.select_for_update(of=("self",)).select_related("rack").get(pk=w.original_position_id)
            rack = target.rack
            check_rack(user, rack)
            unavailable = accepts_samples(rack)
            if unavailable:
                raise BusinessError(unavailable)
            if Sample.objects.filter(position=target).exists():
                raise BusinessError(f"La posición original {target.label} está ocupada.")
            if target.state == RackPosition.State.BLOCKED or target.removed:
                raise BusinessError(f"La posición original {target.label} está bloqueada.")
            if target.state == RackPosition.State.RESERVED and target.reserved_for_id not in (None, sample.id):
                raise BusinessError(f"La posición original {target.label} está reservada para otra muestra.")
        else:
            if rack is None:
                raise BusinessError("Seleccione el rack de destino.")
            rack = Rack.objects.select_for_update().get(pk=rack.pk)
            check_rack(user, rack)
            _in_session_by_other(rack, user)
            target = _lock_target(rack, position if mode == "position" else None)
        conflict = temperature_conflict(sample.sample_type, rack)
        if conflict:
            raise BusinessError(conflict)
        # Liberar la reserva original si se devuelve a otro lugar.
        if w and w.original_position_id and w.reserved:
            RackPosition.objects.filter(pk=w.original_position_id, state=RackPosition.State.RESERVED, reserved_for=sample) \
                .update(state=RackPosition.State.AVAILABLE, reserved_for=None, note="")
            target.refresh_from_db()
        sample.position = target
        sample.status = Sample.Status.STORED
        sample.save(update_fields=["position", "status", "updated_at"])
        text = position_text(target)
        if w:
            w.returned_at, w.returned_by, w.return_position, w.return_location = timezone.now(), user, target, text
            w.reserved = False
            w.save(update_fields=["returned_at", "returned_by", "return_position", "return_location", "reserved"])
        event(sample, SampleEvent.Action.RETURNED, user, to_pos=target, to_location=text, reason=reason or "Devolución",
              changes={"posición": [w.original_position.label if w and w.original_position_id else None, target.label]})
        audit("samples_return", user=user, request=request, obj=sample, entity="sample", changes={"ubicación": ["Retirada", text]},
              detail=reason)
        return sample


# ------------------------------------------------------------------ conservación y descarte

def extend_retention(*, sample, user, new_date=None, indefinite=False, reason, request=None):
    if not reason:
        raise BusinessError("Justifique la extensión del período de conservación.")
    with transaction.atomic():
        sample = Sample.objects.select_for_update().get(pk=sample.pk)
        check_sample(user, sample)
        if sample.status == Sample.Status.DISCARDED:
            raise BusinessError("La muestra ya fue descartada.")
        old = sample.discard_due
        if indefinite:
            sample.discard_due = None
        else:
            if new_date is None:
                raise BusinessError("Indique la nueva fecha de eliminación programada.")
            if old and new_date <= old:
                raise BusinessError("La nueva fecha debe ser posterior a la actual para extender la conservación.")
            sample.discard_due = new_date
        sample.save(update_fields=["discard_due", "updated_at"])
        changes = {"eliminación programada": [str(old) if old else "indefinida", str(sample.discard_due) if sample.discard_due else "indefinida"]}
        event(sample, SampleEvent.Action.RETENTION, user, reason=reason, changes=changes)
        audit("samples_retention_extend", user=user, request=request, obj=sample, entity="sample", changes=changes, detail=reason)
        return sample


def set_hold(*, sample, user, hold, reason, request=None):
    if not reason:
        raise BusinessError("Indique el motivo.")
    with transaction.atomic():
        sample = Sample.objects.select_for_update().get(pk=sample.pk)
        check_sample(user, sample)
        if sample.on_hold == hold:
            return sample
        sample.on_hold = hold
        sample.save(update_fields=["on_hold", "updated_at"])
        changes = {"retenida": [not hold, hold]}
        event(sample, SampleEvent.Action.HOLD, user, reason=reason, changes=changes)
        audit("samples_hold", user=user, request=request, obj=sample, entity="sample", changes=changes, detail=reason)
        return sample


def discard(*, samples, user, reason, method="", rack=None, request=None):
    """Descarte explícito de una o varias muestras. Libera sus posiciones y conserva el historial completo."""
    if not reason:
        raise BusinessError("Indique el motivo del descarte.")
    ids = [s.pk for s in samples]
    if not ids:
        raise BusinessError("No hay muestras seleccionadas.")
    with transaction.atomic():
        locked = list(Sample.objects.select_for_update().filter(pk__in=ids).order_by("pk"))
        if len(locked) != len(set(ids)):
            raise BusinessError("Alguna de las muestras no existe.")
        for s in locked:
            check_sample(user, s)
            if s.status == Sample.Status.DISCARDED:
                raise BusinessError(f"La muestra {s.barcode} ya fue descartada.")
            if s.on_hold:
                raise BusinessError(f"La muestra {s.barcode} está retenida. Quite la retención antes de descartarla.")
        disposal = SampleDisposal.objects.create(user=user, reason=reason, method=method, sample_count=len(locked), rack=rack)
        for s in locked:
            pos = RackPosition.objects.select_related("rack").get(pk=s.position_id) if s.position_id else None
            text = position_text(pos) if pos else ""
            if s.status == Sample.Status.WITHDRAWN:
                w = SampleWithdrawal.objects.filter(sample=s, returned_at__isnull=True).first()
                if w:
                    text = w.original_location
                    if w.reserved and w.original_position_id:
                        RackPosition.objects.filter(pk=w.original_position_id, reserved_for=s).update(state="available", reserved_for=None, note="")
                    w.returned_at, w.returned_by, w.return_location, w.reserved = timezone.now(), user, "Descartada", False
                    w.save(update_fields=["returned_at", "returned_by", "return_location", "reserved"])
            old_status = s.get_status_display()
            s.position = None
            s.status = Sample.Status.DISCARDED
            s.save(update_fields=["position", "status", "updated_at"])
            event(s, SampleEvent.Action.DISCARDED, user, from_pos=pos, from_location=text, reason=reason, disposal=disposal,
                  changes={"estado": [old_status, "Descartada"]})
        audit("samples_discard", user=user, request=request, entity="sampledisposal", obj=disposal,
              detail=f"{len(locked)} muestra(s): {', '.join(s.barcode for s in locked[:50])}{'…' if len(locked) > 50 else ''}. Motivo: {reason}")
        return disposal


# ------------------------------------------------------------------ migración controlada de geometría

def geometry_change_plan(rack, new_cfg):
    """Compara la geometría actual con la nueva: posiciones afectadas y si el cambio es compatible."""
    g = validate_geometry(new_cfg)
    old = Geometry.from_config(rack.geometry)
    new_positions = {(p["row"], p["col"]): p for p in g.positions()}
    occupied = {(p.row, p.col): p for p in RackPosition.objects.filter(rack=rack, removed=False, sample__isnull=False)}
    reserved = {(p.row, p.col): p for p in RackPosition.objects.filter(rack=rack, removed=False, state="reserved", sample__isnull=True)}
    blocking, relabeled = [], []
    for key, pos in list(occupied.items()) + list(reserved.items()):
        np = new_positions.get(key)
        if np is None:
            blocking.append({"label": pos.label, "problem": "La posición desaparece en la nueva geometría."})
        elif not np["enabled"]:
            blocking.append({"label": pos.label, "problem": "La posición quedaría deshabilitada."})
        elif np["label"] != pos.label:
            relabeled.append({"from": pos.label, "to": np["label"]})
    removed = [p.label for p in RackPosition.objects.filter(rack=rack, removed=False)
               if (p.row, p.col) not in new_positions and (p.row, p.col) not in occupied]
    return {"compatible": not blocking, "blocking": blocking, "relabeled": relabeled, "removed_free": removed,
            "added": len([k for k in new_positions if k[0] >= old.rows or k[1] >= old.cols]),
            "capacity_before": old.capacity, "capacity_after": g.capacity}


def change_geometry(rack, new_cfg, *, user, confirm=False, reason="", request=None):
    if not reason:
        raise BusinessError("Indique el motivo del cambio de geometría.")
    new_cfg = {**rack.geometry, **{k: v for k, v in new_cfg.items() if k in GEOMETRY_KEYS}}
    with transaction.atomic():
        rack = Rack.objects.select_for_update().get(pk=rack.pk)
        check_rack(user, rack)
        if StorageSession.objects.filter(rack=rack, status="active").exists():
            raise Conflict("Finalice la sesión de almacenamiento en curso antes de cambiar la geometría.")
        plan = geometry_change_plan(rack, new_cfg)
        if not plan["compatible"]:
            raise BusinessError("El cambio invalida posiciones ocupadas o reservadas. Traslade esas muestras primero.", plan=plan)
        if not confirm:
            raise ConfirmationRequired("Revise las posiciones afectadas y confirme el cambio.", plan=plan)
        g = Geometry.from_config(new_cfg)
        new_positions = {(p["row"], p["col"]): p for p in g.positions()}
        existing = {(p.row, p.col): p for p in RackPosition.objects.select_for_update().filter(rack=rack)}
        # Paso 1: liberar etiquetas e índices para evitar choques con las restricciones únicas durante el cambio.
        RackPosition.objects.filter(rack=rack).update(fill_index=None)
        for p in existing.values():
            p.label = f"~{p.id}"
        RackPosition.objects.bulk_update(existing.values(), ["label"])
        to_create = []
        for key, np in new_positions.items():
            p = existing.get(key)
            if p is None:
                to_create.append(RackPosition(rack=rack, row=key[0], col=key[1], label=np["label"], fill_index=np["fill_index"],
                                              state="available" if np["enabled"] else "blocked"))
                continue
            p.label, p.fill_index, p.removed = np["label"], np["fill_index"], False
            if not np["enabled"]:
                p.state = RackPosition.State.BLOCKED
            elif p.state == RackPosition.State.BLOCKED and key in Geometry.from_config(rack.geometry).disabled:
                p.state = RackPosition.State.AVAILABLE
        for key, p in existing.items():
            if key not in new_positions:
                p.removed, p.fill_index, p.state = True, None, RackPosition.State.BLOCKED
        RackPosition.objects.bulk_update(existing.values(), ["label", "fill_index", "removed", "state"])
        RackPosition.objects.bulk_create(to_create)
        # El cursor secuencial se reubica tras la última posición ocupada en el nuevo recorrido.
        last = RackPosition.objects.filter(rack=rack, sample__isnull=False, fill_index__isnull=False).order_by("-fill_index").first()
        old_geometry = rack.geometry
        rack.geometry, rack.rows, rack.cols = new_cfg, g.rows, g.cols
        rack.fill_cursor = (last.fill_index + 1) if last else 0
        rack.save(update_fields=["geometry", "rows", "cols", "fill_cursor"])
        RackMovement.objects.create(rack=rack, action=RackMovement.Action.GEOMETRY, user=user, reason=reason,
                                    data={"before": old_geometry, "after": new_cfg, "plan": plan})
        audit("samples_rack_geometry", user=user, request=request, obj=rack, entity="rack",
              changes={k: [old_geometry.get(k), new_cfg.get(k)] for k in GEOMETRY_KEYS if old_geometry.get(k) != new_cfg.get(k)},
              detail=reason)
        return rack, plan


# ------------------------------------------------------------------ búsqueda

def search(user, q="", *, exact_first=True, filters=None, limit=50):
    """Búsqueda: primero la coincidencia exacta del código de barras; luego coincidencias parciales."""
    qs = visible_samples(user).select_related("position__rack__equipment__node", "position__rack__compartment",
                                               "position__rack__section", "section", "sample_type", "container_type", "parent")
    filters = filters or {}
    for key, field in (("sample_type", "sample_type_id"), ("section", "section_id"), ("status", "status"),
                       ("equipment", "position__rack__equipment_id"), ("rack", "position__rack_id"),
                       ("container_type", "container_type_id")):
        if filters.get(key):
            qs = qs.filter(**{field: filters[key]})
    if filters.get("stored_from"):
        qs = qs.filter(stored_at__date__gte=filters["stored_from"])
    if filters.get("stored_to"):
        qs = qs.filter(stored_at__date__lte=filters["stored_to"])
    q = normalize_code(q)
    if not q:
        return list(qs.order_by("-stored_at", "-id")[:limit]), False
    exact = list(qs.filter(Q(barcode=q) | Q(uid=q) if _is_uuid(q) else Q(barcode=q)).order_by("-created_at"))
    # Activas primero, luego las descartadas con el mismo código.
    exact.sort(key=lambda s: s.status == Sample.Status.DISCARDED)
    partial = qs.filter(Q(barcode__icontains=q) | Q(external_code__icontains=q) | Q(parent__barcode__iexact=q)).exclude(
        pk__in=[s.pk for s in exact]).order_by("barcode")[:limit]
    return exact + list(partial), bool(exact)


def _is_uuid(text):
    try:
        import uuid
        uuid.UUID(text)
        return True
    except ValueError:
        return False


def retrieval_list(user, codes):
    """Lista de recuperación agrupada por equipo, compartimento y rack (minimiza aperturas de equipos)."""
    codes = [normalize_code(c) for c in codes if normalize_code(c)]
    seen, ordered = set(), []
    for c in codes:
        if c not in seen:
            seen.add(c)
            ordered.append(c)
    found = defaultdict(list)
    matches = visible_samples(user).filter(barcode__in=ordered).exclude(status="discarded").select_related(
        "position__rack__equipment__node", "position__rack__compartment", "section", "sample_type")
    for sample in matches:
        found[sample.barcode].append(sample)
    groups = defaultdict(list)
    missing, not_stored = [], []
    for c in ordered:
        if not found[c]:
            missing.append(c)
        for s in found[c]:
            if s.position_id is None:
                not_stored.append(sample_brief(s))
                continue
            rack = s.position.rack
            groups[(rack.equipment_id or 0, rack.compartment_id or 0, rack.id)].append(s)
    out = []
    for (eq_id, comp_id, rack_id), items in sorted(groups.items(), key=lambda kv: (kv[1][0].position.rack.equipment.name if kv[1][0].position.rack.equipment_id else "",
                                                                                     kv[1][0].position.rack.display_name)):
        rack = items[0].position.rack
        loc = rack_location(rack)
        out.append({"equipment": loc["equipment"], "temperature": loc["temperature"], "location": loc["text"],
                    "compartments": [c["name"] for c in loc["compartments"]],
                    "rack": {"id": rack.id, "display_name": rack.display_name, "barcode": rack.barcode},
                    "samples": [{"id": s.id, "barcode": s.barcode, "position": s.position.label, "position_id": s.position_id, "sample_type": s.sample_type.name if s.sample_type_id else ""}
                                for s in sorted(items, key=lambda s: (s.position.fill_index is None, s.position.fill_index or 0))]})
    return {"groups": out, "missing": missing, "not_stored": not_stored, "requested": len(ordered),
            "found": sum(len(g["samples"]) for g in out)}


@transaction.atomic
def reconcile_rack(rack, readings, user, request=None):
    """Cotejo de posiciones. No traslada muestras ni corrige discrepancias automáticamente."""
    rack = Rack.objects.select_for_update().get(pk=rack.pk)
    check_rack(user, rack)
    if StorageSession.objects.filter(rack=rack, status=StorageSession.Status.ACTIVE).exists():
        raise Conflict("Hay una sesión de almacenamiento activa. Finalícela antes del cotejo.")
    if not isinstance(readings, dict):
        raise BusinessError("Faltan las posiciones revisadas.")
    places = list(RackPosition.objects.filter(rack=rack, removed=False, fill_index__isnull=False)
                  .select_related("sample").select_for_update(of=("self",)).order_by("fill_index"))
    if set(readings) != {str(p.pk) for p in places} or not places:
        raise Conflict("El mapa de posiciones cambió. Actualice el rack.")
    counts = {"matched": 0, "missing": 0, "unexpected": 0, "different": 0, "empty": 0}
    differences = []
    seen = set()
    for pos in places:
        item = readings[str(pos.pk)]
        sample = getattr(pos, "sample", None)
        if not isinstance(item, dict) or "sample" not in item or item["sample"] != (sample.pk if sample else None):
            raise Conflict("Cambió la ocupación del rack. Actualice el mapa y vuelva a revisar.")
        if not isinstance(item.get("code"), str) or len(item["code"]) > 80:
            raise BusinessError(f"Lectura no válida en {pos.label}.")
        code = normalize_code(item["code"])
        if code and code in seen:
            raise BusinessError(f"Hay una lectura repetida en {pos.label}.")
        if code:
            seen.add(code)
        if sample:
            kind = "matched" if code == sample.barcode else "different" if code else "missing"
        else:
            kind = "unexpected" if code else "empty"
        counts[kind] += 1
        if kind not in ("matched", "empty"):
            differences.append({"position": pos.label, "kind": kind})
    result = {"counts": counts, "differences": differences}
    entry = audit("samples_rack_check", user=user, request=request, obj=rack,
                  detail=f"Cotejo físico de {len(places)} posiciones. Diferencias: {len(differences)}.",
                  changes={"cotejo": [None, result]})
    return {**result, "audit_id": entry.pk}
