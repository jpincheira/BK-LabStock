from .models import Role
from .permissions import ALL_PERMISSIONS

VIEW_ALL = ["dashboard.view", "products.view", "inventory.view", "receipts.view", "movements.view", "suppliers.view"]

DEFAULT_ROLES = {
    "superadmin": ("Superadministrador", "Acceso completo al sistema.", ALL_PERMISSIONS),
    "inventory_admin": ("Administrador de inventario", "Productos, ingresos, egresos, ajustes y proveedores.", VIEW_ALL + [
        "products.manage", "products.view_prices", "catalogs.manage", "lots.manage", "lots.edit_expiry",
        "receipts.create", "consumption.create", "consumption.dispose", "consumption.fefo_override",
        "movements.reverse", "locations.manage", "suppliers.manage"]),
    "supervisor": ("Jefe de sección o supervisor", "Aprobaciones, liberación de lotes y revisión de su sección.", VIEW_ALL + [
        "products.view_prices", "lots.manage", "lots.release", "receipts.create", "consumption.create",
        "consumption.dispose", "consumption.fefo_override", "movements.reverse"]),
    "operator": ("Usuario operador", "Consulta de inventario autorizado y registro de consumos.",
                 ["dashboard.view", "products.view", "inventory.view", "consumption.create", "movements.view"]),
    "purchasing": ("Usuario de compras", "Existencias, proveedores y precios.",
                   ["dashboard.view", "products.view", "products.view_prices", "inventory.view", "suppliers.view",
                    "suppliers.manage"]),
    "auditor": ("Auditor o calidad", "Acceso de solo lectura, auditoría y trazabilidad.",
                VIEW_ALL + ["products.view_prices", "users.view", "audit.view"]),
}


def ensure_default_roles():
    for code, (name, description, perms) in DEFAULT_ROLES.items():
        Role.objects.get_or_create(
            code=code, defaults={"name": name, "description": description, "permissions": list(perms), "is_system": True}
        )
