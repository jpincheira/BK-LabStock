"""Catálogo de permisos y validación en backend.

Cada endpoint declara `perm_map`: acción (ViewSet) o método HTTP (APIView) → código de permiso.
`None` significa «cualquier usuario autenticado». Una acción no declarada se deniega (seguro por defecto).
"""
from rest_framework.permissions import BasePermission

PERMISSION_GROUPS = [
    ("Dashboard", [("dashboard.view", "Ver dashboard")]),
    ("Organización del laboratorio", [
        ("organization.view", "Visualizar la organización del laboratorio (infraestructura, unidades y compartimentos)"),
        ("organization.infrastructure_manage", "Administrar la infraestructura física (sedes, edificios, pisos, salas)"),
        ("organization.temperature_record", "Registrar temperaturas de almacenamiento"),
        ("organization.units_manage", "Crear y editar unidades de almacenamiento"),
        ("organization.compartments_manage", "Crear y editar ubicaciones y compartimentos"),
        ("organization.restrictions_manage", "Modificar restricciones de almacenamiento (modalidad de uso, secciones, finalidad, temperatura)"),
        ("organization.deactivate", "Desactivar unidades, compartimentos y niveles de infraestructura"),
    ]),
    ("Catálogo", [
        ("products.view", "Ver productos"),
        ("products.manage", "Crear y modificar productos"),
        ("products.view_prices", "Ver precios y costos"),
        ("costs.create", "Crear fichas de costos"),
        ("costs.edit", "Editar fichas de costos"),
        ("catalogs.manage", "Administrar categorías, unidades y listas"),
        ("barcodes.manage", "Administrar formatos de códigos de barras propietarios"),
    ]),
    ("Inventario", [
        ("inventory.view", "Ver existencias"),
        ("supply.manage", "Configurar reposición interna"),
        ("supply.dispatch", "Preparar y despachar desde la bodega central"),
        ("supply.receive", "Recibir reposiciones de la sección"),
        ("supply.plan", "Consultar planificación de compras del laboratorio completo"),
        ("supply.central_use", "Autorizar consumo directo de la bodega central"),
        ("lots.manage", "Modificar datos de lotes"),
        ("lots.edit_expiry", "Modificar fechas de vencimiento"),
        ("lots.release", "Liberar, rechazar o retirar lotes"),
        ("lots.evaluate", "Registrar evaluaciones de lotes"),
        ("receipts.view", "Ver ingresos"),
        ("receipts.create", "Registrar ingresos"),
        ("receipts.manage_drafts", "Ver, continuar o descartar borradores de recepción de otros usuarios"),
        ("receipts.authorize_serial", "Autorizar números de serie repetidos en una recepción"),
        ("receipts.authorize_exceptions", "Autorizar excepciones de recepción (productos fuera de la orden o en exceso)"),
        ("receipts.without_order", "Registrar ingresos por compra sin orden de compra"),
        ("receipts.annul", "Anular recepciones confirmadas (revierte el stock y recalcula órdenes y solicitudes)"),
        ("consumption.create", "Registrar consumos"),
        ("consumption.dispose", "Dar de baja (vencimiento, deterioro, pérdida)"),
        ("consumption.fefo_override", "Continuar un consumo pese a la advertencia FEFO"),
        ("movements.view", "Ver historial de movimientos"),
        ("movements.reverse", "Revertir movimientos"),
        ("locations.manage", "Administrar ubicaciones (interfaz anterior a 1.7.0 y API /locations/)"),
        ("inventory.relocate", "Registrar traslados de existencias entre ubicaciones"),
        ("opened.use", "Abrir reactivos y registrar su uso parcial"),
        ("transfers.view", "Ver transferencias"),
        ("transfers.request", "Solicitar transferencias"),
        ("transfers.approve", "Aprobar o rechazar transferencias"),
        ("transfers.execute", "Despachar y recibir transferencias"),
        ("counts.view", "Ver inventarios físicos"),
        ("counts.count", "Crear inventarios físicos y registrar conteos"),
        ("counts.approve", "Aprobar ajustes de inventario físico"),
        ("alerts.receive", "Recibir alertas de las secciones a las que accede"),
    ]),
    ("Abastecimiento", [
        ("suppliers.view", "Ver proveedores"),
        ("suppliers.manage", "Administrar proveedores"),
        ("purchasing.view", "Ver órdenes de compra y cotizaciones"),
        ("purchasing.manage", "Generar y gestionar órdenes de compra"),
        ("purchasing.register", "Registrar compras (envío y confirmación de órdenes)"),
        ("purchasing.authorize_orders", "Autorizar órdenes directas o que exceden lo aprobado en la solicitud"),
        ("purchasing.notify_suppliers", "Notificar productos pendientes a los proveedores"),
    ]),
    ("Solicitudes de compra", [
        ("purchasing.request", "Crear solicitudes de compra"),
        ("purchasing.request_new_product", "Solicitar productos que no están en el catálogo"),
        ("purchasing.edit_own", "Editar solicitudes propias (borrador o con correcciones)"),
        ("purchasing.edit_any", "Editar solicitudes de otros usuarios"),
        ("purchasing.delete_draft", "Eliminar borradores"),
        ("purchasing.submit", "Enviar solicitudes para aprobación"),
        ("purchasing.view_own", "Ver solicitudes propias"),
        ("purchasing.view_section", "Ver solicitudes de sus secciones"),
        ("purchasing.view_all", "Ver todas las solicitudes"),
        ("purchasing.approve", "Aprobar solicitudes (y autorizar órdenes de compra)"),
        ("purchasing.reject", "Rechazar solicitudes"),
        ("purchasing.request_changes", "Solicitar correcciones"),
        ("purchasing.cancel", "Cancelar solicitudes"),
        ("purchasing.manage_approved", "Gestionar solicitudes aprobadas (bandeja de compras)"),
        ("purchasing.close_requests", "Cierre administrativo de solicitudes con productos no recibidos"),
        ("purchasing.configure_flows", "Configurar flujos de aprobación y reasignar aprobaciones"),
        ("notifications.configure", "Configurar plantillas y reglas de notificación"),
        ("purchasing.history", "Consultar historial y auditoría de solicitudes"),
    ]),
    ("Almacenamiento de muestras", [
        ("samples.view", "Acceder al módulo de muestras (dashboard)"),
        ("samples.search", "Buscar muestras"),
        ("samples.locations_view", "Visualizar equipos, ubicaciones y racks"),
        ("samples.register", "Registrar muestras y alícuotas; corregir sus datos"),
        ("samples.store", "Iniciar sesiones de almacenamiento por escaneo"),
        ("samples.racks_create", "Crear racks"),
        ("samples.templates_manage", "Diseñar plantillas de racks"),
        ("samples.equipment_manage", "Administrar equipos, niveles y compartimentos"),
        ("samples.locations_manage", "Modificar racks: estado, posiciones bloqueadas o reservadas y geometría"),
        ("samples.move", "Trasladar muestras individualmente"),
        ("samples.racks_move", "Trasladar racks completos"),
        ("samples.withdraw", "Retirar muestras temporalmente"),
        ("samples.return", "Devolver muestras retiradas"),
        ("samples.discard", "Descartar muestras"),
        ("samples.retention_manage", "Modificar políticas de conservación, extender o retener muestras"),
        ("samples.export", "Exportar información de muestras e imprimir etiquetas"),
        ("samples.audit", "Consultar el historial y la auditoría de muestras"),
        ("samples.configure", "Configurar el módulo de muestras (tipos, recipientes, identificadores, activación)"),
    ]),
    ("Análisis", [
        ("reports.view", "Ver informes, estadísticas y predicción; exportar"),
        ("reports.schedule", "Programar envío periódico de informes por correo"),
    ]),
    ("Administración", [
        ("imports.run", "Importar datos masivamente"),
        ("backups.manage", "Gestionar respaldos"),
        ("api_tokens.manage", "Administrar tokens de API"),
        ("sections.manage", "Administrar secciones"),
        ("users.view", "Ver usuarios y roles"),
        ("users.manage", "Administrar usuarios y roles"),
        ("audit.view", "Ver auditoría"),
        ("settings.manage", "Modificar configuración institucional"),
        ("help.manage", "Administrar artículos del centro de ayuda"),
    ]),
    ("Personalización", [
        ("custom.manage", "Configurar campos, formularios, módulos, flujos, terminología, tema y automatizaciones"),
        ("custom.design", "Diseñar informes y tableros personalizados"),
        ("custom.history", "Ver y restaurar versiones de la configuración"),
        ("tasks.view", "Ver y completar tareas asignadas"),
    ]),
]
ALL_PERMISSIONS = [code for _, perms in PERMISSION_GROUPS for code, _ in perms]

MODULE_ACTIONS = [("view", "Ver registros"), ("manage", "Crear y editar registros"), ("approve", "Cambiar estados con aprobación")]


def module_permissions():
    """Permisos dinámicos de los módulos personalizados (mod.<código>.<acción>)."""
    try:
        from apps.custom.models import CustomModule
        mods = list(CustomModule.objects.filter(archived=False).only("code", "name"))
    except Exception:  # tablas aún no creadas (migraciones iniciales)
        return []
    return [(f"mod.{m.code}.{a}", f"{label}: {m.name}") for m in mods for a, label in MODULE_ACTIONS]


def permission_groups():
    groups = list(PERMISSION_GROUPS)
    dyn = module_permissions()
    if dyn:
        groups.append(("Módulos personalizados", dyn))
    return groups


def all_permission_codes():
    return set(ALL_PERMISSIONS) | {c for c, _ in module_permissions()}

_DENY = object()


class HasModulePermission(BasePermission):
    message = "No tiene permisos para realizar esta acción."

    def has_permission(self, request, view):
        user = request.user
        if not (user and user.is_authenticated and user.is_active):
            return False
        perm_map = getattr(view, "perm_map", None)
        if perm_map is None:
            return False
        key = getattr(view, "action", None) or request.method
        if request.method == "OPTIONS":
            return True
        required = perm_map.get(key, _DENY)
        if required is _DENY:
            return False
        token = getattr(request, "auth", None)
        is_token = token is not None and hasattr(token, "scopes")
        if not is_token and not getattr(view, "allow_without_2fa", False) and must_setup_2fa(user):
            self.message = "La institución exige la verificación en dos pasos. Configúrela para continuar."
            return False
        if is_token:
            # Un token de API solo alcanza los permisos que se le otorgaron explícitamente.
            if required is not None and required not in token.scopes:
                return False
            if getattr(view, "session_only", False):
                return False
        return required is None or user.has_code(required)


def must_setup_2fa(user):
    """Verdadero si la configuración exige 2FA y la cuenta aún no lo tiene (solo puede configurarlo)."""
    if getattr(user, "totp_enabled", True):
        return False
    from apps.core.models import SystemSetting
    return bool(SystemSetting.get("require_2fa"))


# Permisos que nunca pueden delegarse en un token de API.
TOKEN_FORBIDDEN = {"purchasing.configure_flows", "notifications.configure", "custom.manage", "custom.history", "users.manage", "settings.manage", "api_tokens.manage", "backups.manage", "sections.manage",
                   "organization.restrictions_manage", "organization.deactivate"}
