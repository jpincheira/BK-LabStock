"""Operaciones de mantenimiento que invoca BK-LabStock Manager (sin pasar por la API web).

- Configuración inicial no interactiva (crea el administrador y los ajustes del laboratorio).
- Verificación de credenciales de un superadministrador antes de operaciones destructivas.
- Reseteo de preferencias (nivel 2) y de datos seleccionados (nivel 3), con análisis previo de
  dependencias: nunca se elimina algo que deje referencias inconsistentes en datos que se conservan.

El restablecimiento de fábrica (nivel 4) y el de configuración del servidor (nivel 1) los ejecuta el
Manager fuera de la aplicación (base de datos nueva / archivo .env), porque no dependen del backend.
"""
from collections import OrderedDict

from django.apps import apps
from django.contrib.auth import authenticate, get_user_model
from django.contrib.auth.password_validation import validate_password
from django.db import models, transaction
from django.db.models.deletion import Collector

from .audit import audit
from .models import SystemSetting

# --------------------------------------------------------------------------- configuración inicial

SETUP_SETTINGS = {
    # clave del asistente del instalador → clave de SystemSetting
    "lab_name": "lab_name",
    "app_name": "app_name",
    "institution_name": "institution_name",
    "country": "country",
    "language": "language",
    "timezone": "timezone",
    "main_currency": "main_currency",
    "secondary_currencies": "secondary_currencies",
    "date_format": "date_format",
    "time_format": "time_format",
    "server_name": "server_name",
}


class SetupError(Exception):
    pass


@transaction.atomic
def initial_setup(data):
    """Equivale al asistente web (POST /api/setup/), con los datos adicionales del instalador.

    Idempotente: si ya existe un usuario no crea otro y lo informa (``created=False``)."""
    from django.db import connection

    User = get_user_model()
    with connection.cursor() as cur:  # mismo bloqueo consultivo que SetupView
        cur.execute("SELECT pg_advisory_xact_lock(741001)")
    if User.objects.exists():
        existing = User.objects.filter(username=data.get("username")).first()
        return {"created": False, "admin_exists": bool(existing and existing.is_superuser)}
    for key in ("username", "email", "password", "lab_name"):
        if not data.get(key):
            raise SetupError(f"Falta el dato obligatorio «{key}».")
    probe = User(username=data["username"], email=data["email"], first_name=data.get("first_name", ""),
                 last_name=data.get("last_name", ""))
    try:
        validate_password(data["password"], probe)
    except Exception as exc:  # ValidationError: mensajes en español del validador de Django
        raise SetupError(" ".join(getattr(exc, "messages", [str(exc)])))
    user = User.objects.create_superuser(
        username=data["username"], email=data["email"], password=data["password"],
        first_name=data.get("first_name", ""), last_name=data.get("last_name", ""), all_sections=True,
    )
    from apps.accounts.defaults import ensure_default_roles
    from .defaults import ensure_base_catalogs

    ensure_default_roles()
    user.roles.add(*user.roles.model.objects.filter(code="superadmin"))
    if data.get("load_base_catalogs", True):
        ensure_base_catalogs()
    for src, key in SETUP_SETTINGS.items():
        if src in data and data[src] not in (None, ""):
            SystemSetting.put(key, data[src], user)
    SystemSetting.put("setup_completed", True, user)
    audit("setup_completed", user=user, detail="Configuración inicial desde el instalador (BK-LabStock Manager).")
    return {"created": True, "admin_exists": True}


def check_admin(username, password):
    """True si las credenciales son de un superadministrador activo (no registra la contraseña)."""
    user = authenticate(username=username, password=password)
    ok = bool(user and user.is_active and (user.is_superuser or user.has_code("settings.manage")))
    audit("manager_admin_check" if ok else "manager_admin_check_failed", user=user if ok else None,
          username=username, detail="Verificación de identidad para una operación de BK-LabStock Manager.")
    return ok


# --------------------------------------------------------------------------- nivel 2: preferencias

PREFERENCE_SETTING_KEYS = ("primary_color", "theme", "terminology", "modules", "section_overrides", "tours_enabled")
PREFERENCE_MODELS = ("custom.UserPreference", "custom.SavedView", "custom.DashboardDefinition")


def reset_preferences(apply=False):
    counts = OrderedDict()
    counts["Ajustes visuales y de interfaz"] = SystemSetting.objects.filter(pk__in=PREFERENCE_SETTING_KEYS).count()
    for label in PREFERENCE_MODELS:
        model = apps.get_model(label)
        counts[str(model._meta.verbose_name_plural).capitalize()] = model._base_manager.count()
    if apply:
        with transaction.atomic():
            SystemSetting.objects.filter(pk__in=PREFERENCE_SETTING_KEYS).delete()
            for label in PREFERENCE_MODELS:
                model = apps.get_model(label)
                model._base_manager.all().delete()
            audit("reset_preferences", detail="Reseteo de preferencias (nivel 2) desde BK-LabStock Manager.")
    return {"level": 2, "counts": counts, "applied": apply}


# --------------------------------------------------------------------------- nivel 3: datos seleccionados

GROUPS = OrderedDict([
    ("notificaciones", {
        "label": "Notificaciones y correos enviados",
        "models": ["core.Notification", "core.EmailLog", "core.OutgoingEmail", "core.SectionEmailedAlert"],
    }),
    ("solicitudes", {
        "label": "Solicitudes de compra",
        "models": ["purchasing.PurchaseRequest", "purchasing.PurchaseRequestItem", "purchasing.PurchaseRequestApproval",
                   "purchasing.PurchaseRequestVersion", "purchasing.PurchaseRequestEvent"],
    }),
    ("ordenes", {
        "label": "Órdenes de compra, cotizaciones y evaluaciones de proveedores",
        "models": ["purchasing.PurchaseOrder", "purchasing.PurchaseOrderItem", "purchasing.PurchaseOrderAllocation",
                   "purchasing.Quotation", "purchasing.QuotationItem", "purchasing.SupplierEvaluation"],
    }),
    ("movimientos", {
        "label": "Movimientos (ingresos, consumos, transferencias, inventarios físicos, recepciones)",
        "models": ["inventory.StockMovement", "inventory.ConsumptionSession", "inventory.Receipt",
                   "inventory.ReceiptItem", "inventory.Transfer", "inventory.TransferItem",
                   "inventory.PhysicalInventory", "inventory.PhysicalInventoryItem", "inventory.OpenedReagent",
                   "inventory.OpenedReagentUsage", "receiving.ReceptionDraft", "receiving.ReceptionLine",
                   "receiving.ScanEvent", "receiving.ReceptionLog"],
        "requires": ["inventario"],
        "why": "Los saldos de inventario se calculan a partir de los movimientos: se eliminan juntos.",
    }),
    ("inventario", {
        "label": "Inventario (saldos por lote y ubicación)",
        "models": ["inventory.StockBalance"],
        "requires": ["movimientos"],
        "why": "Eliminar los saldos sin sus movimientos dejaría un libro de movimientos que no cuadra.",
    }),
    ("lotes", {
        "label": "Lotes y evaluaciones de lote",
        "models": ["inventory.Lot", "inventory.QualityEvaluation"],
    }),
    ("catalogo", {
        "label": "Catálogo de productos (reactivos, marcas, categorías, códigos y formularios)",
        "models": ["catalog.Product", "catalog.ProductSupplier", "catalog.ProductUnit", "catalog.Brand",
                   "catalog.Category", "catalog.CatalogMigrationRecord", "inventory.EvaluationForm",
                   "receiving.ProductCode", "catalog.SupplierBrand"],
    }),
    ("proveedores", {
        "label": "Proveedores",
        "models": ["catalog.Supplier", "catalog.SupplierBrand", "catalog.ProductSupplier"],
    }),
    ("personalizacion", {
        "label": "Configuraciones personalizadas (campos, módulos, automatizaciones, reglas de aprobación, informes)",
        "models": ["custom.FieldDefinition", "custom.FormLayout", "custom.CustomModule", "custom.CustomRecord",
                   "custom.AutomationRule", "custom.AutomationExecution", "custom.Task", "custom.ReportDefinition",
                   "custom.ConfigVersion", "purchasing.ApprovalRule", "reports.ReportSchedule"],
    }),
    ("usuarios", {
        "label": "Usuarios (solo los que no tienen historial; nunca los superadministradores)",
        "rows": "users",
    }),
    ("roles", {
        "label": "Roles creados por el laboratorio (los roles del sistema se conservan)",
        "rows": "roles",
    }),
])


class ResetError(Exception):
    pass


def _expand(selected):
    unknown = [g for g in selected if g not in GROUPS]
    if unknown:
        raise ResetError(f"Grupos desconocidos: {', '.join(unknown)}.")
    chosen = list(dict.fromkeys(selected))
    notes = []
    changed = True
    while changed:
        changed = False
        for g in list(chosen):
            for req in GROUPS[g].get("requires", []):
                if req not in chosen:
                    chosen.append(req)
                    notes.append(f"Se agrega «{GROUPS[req]['label']}»: {GROUPS[g]['why']}")
                    changed = True
    return chosen, notes


def _models_for(groups):
    out = []
    for g in groups:
        for label in GROUPS[g].get("models", []):
            model = apps.get_model(label)
            if model not in out:
                out.append(model)
    return out


def _deletable_users():
    """Usuarios sin registros protegidos que los referencien (auditoría, movimientos, solicitudes…)."""
    User = get_user_model()
    keep, delete = [], []
    for user in User.objects.filter(is_superuser=False):
        collector = Collector(using="default")
        try:
            collector.collect([user])
            delete.append(user.pk)
        except models.ProtectedError:
            keep.append(user.pk)
        except models.RestrictedError:
            keep.append(user.pk)
    return delete, keep


def plan_reset(selected):
    """Análisis previo (no modifica nada): registros afectados, bloqueos y consecuencias."""
    groups, notes = _expand(selected)
    target = _models_for(groups)
    target_set = set(target)
    counts = OrderedDict()
    for model in target:
        counts[model._meta.label] = model._base_manager.count()
    blockers, consequences = [], []
    for model in target:
        for rel in model._meta.related_objects:
            other = rel.related_model
            if other in target_set:
                continue
            if rel.many_to_many:
                through = rel.through if hasattr(rel, "through") else rel.field.remote_field.through
                n = through._base_manager.count()
                if n:
                    consequences.append(f"{other._meta.verbose_name_plural.capitalize()} pierden {n} vínculo(s) con "
                                        f"{model._meta.verbose_name_plural}.")
                continue
            if rel.on_delete is models.SET_NULL:
                n = other._base_manager.filter(**{f"{rel.field.name}__isnull": False}).count()
                if n:
                    consequences.append(f"{n} registro(s) de {other._meta.verbose_name_plural} dejan de apuntar a "
                                        f"{model._meta.verbose_name_plural} (el campo queda vacío).")
                continue
            if rel.on_delete is models.DO_NOTHING:
                continue
            n = other._base_manager.filter(**{f"{rel.field.name}__isnull": False}).count()
            if n:
                blockers.append({
                    "model": other._meta.label, "field": rel.field.name, "count": n,
                    "detail": f"{n} registro(s) de «{other._meta.verbose_name_plural}» que se conservan hacen "
                              f"referencia a «{model._meta.verbose_name_plural}».",
                })
    extra = OrderedDict()
    if "usuarios" in groups:
        delete, keep = _deletable_users()
        extra["accounts.User"] = len(delete)
        if keep:
            consequences.append(f"Se conservan {len(keep)} usuario(s) que tienen historial (trazabilidad).")
    if "roles" in groups:
        from apps.accounts.models import Role

        custom = Role.objects.filter(is_system=False)
        extra["accounts.Role"] = custom.count()
        assigned = sum(r.users.count() for r in custom)
        if assigned:
            consequences.append(f"{assigned} asignación(es) de roles personalizados a usuarios se quitan.")
    counts.update(extra)
    return {
        "groups": groups,
        "labels": {g: GROUPS[g]["label"] for g in groups},
        "notes": notes,
        "counts": counts,
        "total": sum(counts.values()),
        "blockers": blockers,
        "consequences": consequences,
        "allowed": not blockers,
    }


def _delete_all(querysets):
    """Elimina los conjuntos en el orden que permitan las relaciones PROTECT internas del propio grupo.

    Se reintenta por rondas: un conjunto protegido por otro que también se eliminará espera a la ronda
    siguiente. El análisis previo ya garantizó que nada fuera de los grupos lo impide."""
    pending = list(querysets)
    deleted = 0
    while pending:
        progress = False
        for qs in list(pending):
            if not qs.exists():
                pending.remove(qs)
                progress = True
                continue
            collector = Collector(using="default")
            try:
                collector.collect(qs)
            except (models.ProtectedError, models.RestrictedError):
                continue
            n, _ = collector.delete()
            deleted += n
            pending.remove(qs)
            progress = True
        if not progress:
            raise ResetError("No fue posible ordenar la eliminación por dependencias internas; no se modificó nada.")
    return deleted


def apply_reset(selected):
    plan = plan_reset(selected)
    if not plan["allowed"]:
        raise ResetError("La operación dejaría referencias inconsistentes: " +
                         " ".join(b["detail"] for b in plan["blockers"]))
    groups = plan["groups"]
    with transaction.atomic():
        target = _models_for(groups)
        querysets = [m._base_manager.all() for m in target]
        if "usuarios" in groups:
            User = get_user_model()
            delete, _ = _deletable_users()
            querysets.append(User._base_manager.filter(pk__in=delete))
        if "roles" in groups:
            from apps.accounts.models import Role

            querysets.append(Role.objects.filter(is_system=False))
        from django.db import connection

        ledger = "movimientos" in groups
        if ledger:
            # El libro de movimientos es inmutable (disparador en la base de datos). Solo esta operación
            # administrativa, respaldada y auditada, lo suspende dentro de la misma transacción.
            with connection.cursor() as cur:
                cur.execute("SET CONSTRAINTS ALL IMMEDIATE")  # sin eventos pendientes antes de ALTER TABLE
                cur.execute("ALTER TABLE inventory_stockmovement DISABLE TRIGGER stockmovement_immutable")
        deleted = _delete_all(querysets)
        if ledger:
            with connection.cursor() as cur:
                cur.execute("SET CONSTRAINTS ALL IMMEDIATE")  # valida ahora las claves foráneas
                cur.execute("ALTER TABLE inventory_stockmovement ENABLE TRIGGER stockmovement_immutable")
                cur.execute("SET CONSTRAINTS ALL DEFERRED")
        if "personalizacion" in groups:
            SystemSetting.objects.filter(pk__in=("terminology", "modules")).delete()
        audit("reset_data", entity="reset", changes={"groups": groups, "counts": dict(plan["counts"])},
              detail="Reseteo de datos seleccionados (nivel 3) desde BK-LabStock Manager.")
    plan["deleted"] = deleted
    plan["applied"] = True
    return plan
