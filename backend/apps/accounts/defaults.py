from .models import Role
from .permissions import ALL_PERMISSIONS

VIEW_ALL = ["reports.view", "dashboard.view", "products.view", "inventory.view", "receipts.view", "movements.view", "suppliers.view"]

DEFAULT_ROLES = {
    "superadmin": ("Superadministrador", "Acceso completo al sistema.", ALL_PERMISSIONS),
    "inventory_admin": ("Administrador de inventario", "Productos, ingresos, egresos, ajustes y proveedores.", VIEW_ALL + [
        "products.manage", "products.view_prices", "catalogs.manage", "lots.manage", "lots.edit_expiry",
        "receipts.create", "consumption.create", "consumption.dispose", "consumption.fefo_override",
        "movements.reverse", "locations.manage", "suppliers.manage", "opened.use", "transfers.view",
        "transfers.request", "transfers.approve", "transfers.execute", "counts.view", "counts.count",
        "alerts.receive", "lots.evaluate", "purchasing.view", "purchasing.request", "purchasing.manage", "imports.run", "reports.schedule"]),
    "supervisor": ("Jefe de sección o supervisor", "Aprobaciones, liberación de lotes y revisión de su sección.", VIEW_ALL + [
        "products.view_prices", "lots.manage", "lots.release", "receipts.create", "consumption.create",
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
