from .models import Role
from .permissions import ALL_PERMISSIONS

VIEW_ALL = ["reports.view", "dashboard.view", "products.view", "inventory.view", "receipts.view", "movements.view", "suppliers.view"]

DEFAULT_ROLES = {
    "superadmin": ("Superadministrador", "Acceso completo al sistema.", ALL_PERMISSIONS),
    "inventory_admin": ("Administrador de inventario", "Productos, ingresos, egresos, ajustes y proveedores.", VIEW_ALL + [
        "products.manage", "products.view_prices", "costs.create", "costs.edit", "catalogs.manage", "lots.manage", "lots.edit_expiry",
        "receipts.create", "consumption.create", "consumption.dispose", "consumption.fefo_override",
        "movements.reverse", "locations.manage", "suppliers.manage", "opened.use", "transfers.view",
        "transfers.request", "transfers.approve", "transfers.execute", "counts.view", "counts.count",
        "alerts.receive", "lots.evaluate", "purchasing.view", "purchasing.request", "purchasing.manage", "imports.run", "reports.schedule"]),
    "supervisor": ("Jefe de sección o supervisor", "Aprobaciones, liberación de lotes y revisión de su sección.", VIEW_ALL + [
        "products.view_prices", "costs.create", "costs.edit", "lots.manage", "lots.release", "receipts.create", "consumption.create",
        "consumption.dispose", "consumption.fefo_override", "movements.reverse", "opened.use", "transfers.view",
        "transfers.request", "transfers.approve", "transfers.execute", "counts.view", "counts.count",
        "counts.approve", "alerts.receive", "lots.evaluate", "purchasing.view", "purchasing.request",
        "purchasing.approve", "reports.schedule"]),
    "operator": ("Usuario operador", "Consulta de inventario autorizado y registro de consumos.",
                 ["dashboard.view", "products.view", "inventory.view", "consumption.create", "movements.view",
                  "opened.use", "transfers.view", "transfers.request", "counts.view", "counts.count",
                  "lots.evaluate", "purchasing.view", "purchasing.request"]),
    "purchasing": ("Usuario de compras", "Existencias, proveedores y precios.",
                   ["dashboard.view", "products.view", "products.view_prices", "inventory.view", "suppliers.view",
                    "suppliers.manage", "purchasing.view", "purchasing.request", "purchasing.manage",
                    "receipts.view", "reports.view"]),
    "auditor": ("Auditor o calidad", "Acceso de solo lectura, auditoría y trazabilidad.",
                VIEW_ALL + ["products.view_prices", "users.view", "audit.view", "transfers.view", "counts.view",
                            "purchasing.view"]),
}


def ensure_default_roles():
    for code, (name, description, perms) in DEFAULT_ROLES.items():
        Role.objects.get_or_create(
            code=code, defaults={"name": name, "description": description, "permissions": list(perms), "is_system": True}
        )


# Permisos incorporados después de la versión inicial: se agregan a los roles predeterminados ya instalados.
PHASE3_ADDITIONS = {
    code: [p for p in perms if p.split(".")[0] in ("opened", "transfers", "counts", "alerts")]
    for code, (_, _, perms) in DEFAULT_ROLES.items()
}

PHASE4_ADDITIONS = {
    code: [p for p in perms if p.startswith("purchasing.") or p in ("lots.evaluate", "receipts.view")]
    for code, (_, _, perms) in DEFAULT_ROLES.items()
}

PHASE5_ADDITIONS = {code: [p for p in perms if p in ("reports.view", "imports.run")]
                    for code, (_, _, perms) in DEFAULT_ROLES.items()}

PHASE6_ADDITIONS = {code: [p for p in perms if p == "help.manage"] for code, (_, _, perms) in DEFAULT_ROLES.items()}

PHASE7_ADDITIONS = {code: [p for p in perms if p in ("reports.schedule",)]
                    for code, (_, _, perms) in DEFAULT_ROLES.items()}

PHASE8_ADDITIONS = {"superadmin": ["custom.manage", "custom.design", "custom.history", "tasks.view"],
                    "inventory_admin": ["custom.design", "tasks.view"], "supervisor": ["custom.design", "tasks.view"],
                    "operator": ["tasks.view"], "purchasing": ["tasks.view"], "auditor": ["custom.history"]}
for _code, _perms in PHASE8_ADDITIONS.items():
    if _code != "superadmin":
        DEFAULT_ROLES[_code][2].extend(p for p in _perms if p not in DEFAULT_ROLES[_code][2])

# Recepción por escaneo de códigos de barras (versión 1.1.0).
PHASE9_ADDITIONS = {"superadmin": ["barcodes.manage", "receipts.manage_drafts", "receipts.authorize_serial"],
                    "inventory_admin": ["barcodes.manage", "receipts.manage_drafts", "receipts.authorize_serial"],
                    "supervisor": ["receipts.manage_drafts", "receipts.authorize_serial"]}
for _code, _perms in PHASE9_ADDITIONS.items():
    if _code != "superadmin":
        DEFAULT_ROLES[_code][2].extend(p for p in _perms if p not in DEFAULT_ROLES[_code][2])


# Solicitudes y aprobación de compras (versión 1.3.0). Los permisos nuevos se derivan de los que cada rol ya
# tenía, para que ningún rol (predeterminado o creado por la institución) pierda acceso.
REQUESTER = ["purchasing.edit_own", "purchasing.delete_draft", "purchasing.submit", "purchasing.view_own",
             "purchasing.cancel"]
APPROVER = ["purchasing.reject", "purchasing.request_changes", "purchasing.view_section", "purchasing.history"]
BUYER = ["purchasing.manage_approved", "purchasing.register", "purchasing.view_all", "purchasing.cancel",
         "purchasing.history"]


def phase10_additions(perms):
    """Permisos de la 1.3.0 que corresponden a una lista de permisos anterior."""
    perms = set(perms or [])
    add = set()
    if "purchasing.view" in perms:
        add |= {"purchasing.view_own", "purchasing.view_section"}
    if "purchasing.request" in perms:
        add |= set(REQUESTER)
    if "purchasing.approve" in perms:
        add |= set(APPROVER)
    if "purchasing.manage" in perms:
        add |= set(BUYER)
    if "settings.manage" in perms or "users.manage" in perms:
        add |= {"purchasing.configure_flows", "notifications.configure", "purchasing.history", "purchasing.view_all"}
    if "audit.view" in perms:
        add |= {"purchasing.history", "purchasing.view_all"}
    if "products.manage" in perms and "purchasing.request" in perms:
        add.add("purchasing.request_new_product")
    return sorted(add - perms)


for _code, (_n, _d, _perms) in DEFAULT_ROLES.items():
    if _code != "superadmin":
        _perms.extend(p for p in phase10_additions(_perms) if p not in _perms)


# Versión 1.5.0: recepción contra órdenes de compra, cierre de solicitudes y notificación a proveedores.
# Derivados de los permisos que cada rol ya tenía: nadie pierde acceso y se conserva el comportamiento anterior
# (por ejemplo, quien registraba ingresos sin orden puede seguir haciéndolo hasta que la institución lo restrinja).
def phase11_additions(perms):
    perms = set(perms or [])
    add = set()
    if "purchasing.approve" in perms:
        add |= {"purchasing.authorize_orders", "receipts.authorize_exceptions"}
    if "receipts.authorize_serial" in perms:
        add.add("receipts.authorize_exceptions")
    if "receipts.create" in perms:
        add.add("receipts.without_order")
    if "movements.reverse" in perms and "receipts.create" in perms:
        add.add("receipts.annul")
    if "purchasing.manage" in perms:
        add.add("purchasing.notify_suppliers")
    if "purchasing.manage_approved" in perms:
        add.add("purchasing.close_requests")
    return sorted(add - perms)


PHASE11_ALL = ["receipts.authorize_exceptions", "receipts.without_order", "receipts.annul",
               "purchasing.authorize_orders", "purchasing.notify_suppliers", "purchasing.close_requests"]

for _code, (_n, _d, _perms) in DEFAULT_ROLES.items():
    if _code != "superadmin":
        _perms.extend(p for p in phase11_additions(_perms) if p not in _perms)


# Versión 1.6.0: almacenamiento de muestras biológicas. Se agregan solo a los roles predeterminados (los roles
# creados por la institución no cambian: el administrador decide quién usa el módulo).
SAMPLES_ALL = ["samples.view", "samples.search", "samples.locations_view", "samples.register", "samples.store",
               "samples.racks_create", "samples.templates_manage", "samples.equipment_manage", "samples.locations_manage",
               "samples.move", "samples.racks_move", "samples.withdraw", "samples.return", "samples.discard",
               "samples.retention_manage", "samples.export", "samples.audit", "samples.configure"]
SAMPLES_OPERATOR = ["samples.view", "samples.search", "samples.locations_view", "samples.register", "samples.store",
                    "samples.racks_create", "samples.move", "samples.withdraw", "samples.return"]
PHASE12_ADDITIONS = {
    "superadmin": SAMPLES_ALL,
    "inventory_admin": [p for p in SAMPLES_ALL if p not in ("samples.discard", "samples.configure")],
    "supervisor": SAMPLES_OPERATOR + ["samples.racks_move", "samples.locations_manage", "samples.discard",
                                      "samples.retention_manage", "samples.export", "samples.audit"],
    "operator": SAMPLES_OPERATOR,
    "auditor": ["samples.view", "samples.search", "samples.locations_view", "samples.export", "samples.audit"],
}
for _code, _perms in PHASE12_ADDITIONS.items():
    if _code != "superadmin":
        DEFAULT_ROLES[_code][2].extend(p for p in _perms if p not in DEFAULT_ROLES[_code][2])


# Versión 1.7.0: organización del laboratorio. A diferencia de 1.6.0, estos permisos reemplazan capacidades que los
# roles YA tenían (administrar ubicaciones o equipos), por lo que se otorgan a todo rol —predeterminado o creado por
# la institución— según lo que ya podía hacer. No se quita ningún permiso.
ORGANIZATION_ALL = ["organization.view", "organization.infrastructure_manage", "organization.units_manage",
                    "organization.compartments_manage", "organization.restrictions_manage", "organization.deactivate",
                    "inventory.relocate"]


def phase13_additions(perms):
    perms, add = set(perms or []), set()
    if perms & {"inventory.view", "samples.locations_view", "locations.manage", "samples.equipment_manage"}:
        add.add("organization.view")
    if "samples.equipment_manage" in perms:
        add.add("organization.infrastructure_manage")
    if perms & {"locations.manage", "samples.equipment_manage"}:
        add |= {"organization.units_manage", "organization.compartments_manage", "organization.restrictions_manage",
                "organization.deactivate"}
    if perms & {"transfers.execute", "locations.manage"} and "inventory.view" in perms:
        add.add("inventory.relocate")
    return sorted(add - perms)


for _code, (_n, _d, _perms) in DEFAULT_ROLES.items():
    if _code != "superadmin":
        _perms.extend(p for p in phase13_additions(_perms) if p not in _perms)

SUPPLY_PERMISSIONS = {
    "superadmin": ["supply.manage", "supply.dispatch", "supply.receive", "supply.plan", "supply.central_use"],
    "inventory_admin": ["supply.manage", "supply.dispatch", "supply.receive", "supply.plan"],
    "supervisor": ["supply.receive"],
    "operator": ["supply.receive"],
    "purchasing": ["supply.plan"],
}
for _code, _extra in SUPPLY_PERMISSIONS.items():
    DEFAULT_ROLES[_code][2].extend(p for p in _extra if p not in DEFAULT_ROLES[_code][2])
