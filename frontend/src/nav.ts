import { ClipboardPen, MailCheck, PackageCheck, PieChart, Stamp, Workflow } from "lucide-react";
import { ArrowLeftRight, BadgeCheck, Barcode, CheckSquare, Gauge, PencilRuler, SlidersHorizontal, GitCompare, LifeBuoy, BarChart3, FileBarChart, FileUp, ClipboardList, Microscope, ShoppingCart, Bell, ClipboardCheck, LucideIcon, PackageOpen, ArrowDownToLine, Boxes, Building2, FlaskConical, History, LayoutDashboard, ListChecks, MapPin, Scale, ScanBarcode, Settings, ShieldCheck, Tags, Truck, Users } from "lucide-react";

export interface NavItem { to: string; label: string; icon: LucideIcon; perm: string; badge?: "to_approve" | "purchasing" | "corrections" }

/** Menú lateral. Solo aparecen módulos implementados; `perm` controla la visibilidad por rol. */
export const NAV: { group: string; items: NavItem[] }[] = [
  { group: "Operación", items: [
    { to: "/", label: "Dashboard", icon: LayoutDashboard, perm: "dashboard.view" },
    { to: "/tableros", label: "Mis tableros", icon: Gauge, perm: "dashboard.view" },
    { to: "/tareas", label: "Tareas", icon: CheckSquare, perm: "tasks.view" },
    { to: "/consumos", label: "Consumos", icon: ScanBarcode, perm: "consumption.create" },
    { to: "/ingresos", label: "Ingresos", icon: ArrowDownToLine, perm: "receipts.view" },
    { to: "/inventario", label: "Inventario", icon: Boxes, perm: "inventory.view" },
    { to: "/lotes", label: "Lotes y vencimientos", icon: ListChecks, perm: "inventory.view" },
    { to: "/abiertos", label: "Reactivos abiertos", icon: PackageOpen, perm: "inventory.view" },
    { to: "/transferencias", label: "Transferencias", icon: ArrowLeftRight, perm: "transfers.view" },
    { to: "/inventario-fisico", label: "Inventario físico", icon: ClipboardCheck, perm: "counts.view" },
    { to: "/calidad", label: "Control de calidad", icon: Microscope, perm: "inventory.view" },
    { to: "/movimientos", label: "Movimientos", icon: History, perm: "movements.view" },
    { to: "/notificaciones", label: "Notificaciones", icon: Bell, perm: "" },
  ] },
  { group: "Análisis", items: [
    { to: "/estadisticas", label: "Estadísticas", icon: BarChart3, perm: "reports.view" },
    { to: "/informes", label: "Informes", icon: FileBarChart, perm: "reports.view" },
    { to: "/disenar-informes", label: "Diseñador de informes", icon: PencilRuler, perm: "custom.design" },
  ] },
  { group: "Abastecimiento", items: [
    { to: "/proveedores", label: "Proveedores", icon: Truck, perm: "suppliers.view" },
    { to: "/marcas", label: "Marcas", icon: BadgeCheck, perm: "suppliers.view" },
    { to: "/mis-solicitudes", label: "Mis solicitudes de compra", icon: ClipboardPen, perm: "purchasing.request|purchasing.view_own", badge: "corrections" },
    { to: "/solicitudes-por-aprobar", label: "Solicitudes por aprobar", icon: Stamp, perm: "purchasing.approve", badge: "to_approve" },
    { to: "/solicitudes-aprobadas", label: "Solicitudes aprobadas", icon: PackageCheck, perm: "purchasing.manage_approved", badge: "purchasing" },
    { to: "/solicitudes", label: "Solicitudes de compra", icon: ClipboardList, perm: "purchasing.view_section|purchasing.view_all" },
    { to: "/ordenes", label: "Órdenes de compra", icon: ShoppingCart, perm: "purchasing.view" },
    { to: "/cotizaciones", label: "Cotizaciones", icon: Scale, perm: "purchasing.view+products.view_prices" },
    { to: "/estadisticas-compras", label: "Estadísticas de compras", icon: PieChart, perm: "purchasing.history" },
  ] },
  { group: "Catálogo", items: [
    { to: "/productos", label: "Catálogo de reactivos", icon: FlaskConical, perm: "products.view" },
    { to: "/ubicaciones", label: "Ubicaciones", icon: MapPin, perm: "inventory.view" },
    { to: "/secciones", label: "Secciones", icon: Building2, perm: "sections.manage" },
    { to: "/listas", label: "Categorías y listas", icon: Tags, perm: "catalogs.manage" },
    { to: "/revision-migracion", label: "Revisión de migración", icon: ClipboardCheck, perm: "products.manage" },
  ] },
  { group: "Administración", items: [
    { to: "/usuarios", label: "Usuarios y permisos", icon: Users, perm: "users.view" },
    { to: "/importar", label: "Importación masiva", icon: FileUp, perm: "imports.run" },
    { to: "/auditoria", label: "Auditoría", icon: ShieldCheck, perm: "audit.view" },
    { to: "/configuracion", label: "Configuración", icon: Settings, perm: "settings.manage" },
    { to: "/flujos-aprobacion", label: "Flujos de aprobación de compras", icon: Workflow, perm: "purchasing.configure_flows" },
    { to: "/plantillas-notificacion", label: "Plantillas de notificación", icon: MailCheck, perm: "notifications.configure" },
    { to: "/formatos-codigos", label: "Formatos de códigos", icon: Barcode, perm: "barcodes.manage" },
    { to: "/personalizacion", label: "Personalización", icon: SlidersHorizontal, perm: "custom.manage" },
    { to: "/historial-configuracion", label: "Historial de configuración", icon: GitCompare, perm: "custom.history" },
  ] },
  { group: "Ayuda", items: [
    { to: "/ayuda", label: "Ayuda", icon: LifeBuoy, perm: "" },
  ] },
];

/** Ayuda contextual: pantalla → manual y sección (anclas de los títulos de docs/). */
export const CONTEXT_HELP: Record<string, string> = {
  "/": "12_MANUAL_USUARIO",
  "/consumos": "12_MANUAL_USUARIO#122-registrar-un-consumo",
  "/ingresos": "21_RECEPCION_POR_ESCANEO",
  "/formatos-codigos": "21_RECEPCION_POR_ESCANEO#219-formatos-propietarios-de-fabricantes",
  "/inventario": "07_CONFIGURACION_INVENTARIO#78-verificar-la-consistencia",
  "/lotes": "12_MANUAL_USUARIO#129-liberar-rechazar-o-retirar-un-lote",
  "/abiertos": "12_MANUAL_USUARIO#124-registrar-la-apertura-de-un-reactivo",
  "/transferencias": "12_MANUAL_USUARIO#127-transferir-reactivos-entre-secciones",
  "/inventario-fisico": "12_MANUAL_USUARIO#1212-realizar-un-inventario-físico-y-conciliar-diferencias",
  "/calidad": "12_MANUAL_USUARIO#128-control-de-calidad-de-un-lote",
  "/movimientos": "12_MANUAL_USUARIO#1211-corregir-un-movimiento-incorrecto",
  "/notificaciones": "12_MANUAL_USUARIO#1217-alertas-y-notificaciones",
  "/estadisticas": "12_MANUAL_USUARIO#1214-consultar-estadísticas",
  "/informes": "12_MANUAL_USUARIO#1215-exportar-informes",
  "/solicitudes": "23_SOLICITUDES_Y_APROBACION_DE_COMPRAS",
  "/mis-solicitudes": "23_SOLICITUDES_Y_APROBACION_DE_COMPRAS#2311-crear-una-solicitud-de-compra",
  "/solicitudes-por-aprobar": "23_SOLICITUDES_Y_APROBACION_DE_COMPRAS#2312-aprobar-rechazar-o-solicitar-correcciones",
  "/solicitudes-aprobadas": "23_SOLICITUDES_Y_APROBACION_DE_COMPRAS#2313-gestionar-una-solicitud-aprobada",
  "/estadisticas-compras": "23_SOLICITUDES_Y_APROBACION_DE_COMPRAS#2317-estadísticas-de-compras",
  "/flujos-aprobacion": "23_SOLICITUDES_Y_APROBACION_DE_COMPRAS#238-paso-7-configurar-los-responsables-por-sección",
  "/plantillas-notificacion": "23_SOLICITUDES_Y_APROBACION_DE_COMPRAS#2310-paso-9-personalizar-las-plantillas-de-correo",
  "/ordenes": "12_MANUAL_USUARIO#1213-generar-solicitudes-de-compra",
  "/proveedores": "07_CONFIGURACION_INVENTARIO#74-proveedores-y-marcas",
  "/marcas": "07_CONFIGURACION_INVENTARIO#74-proveedores-y-marcas",
  "/revision-migracion": "22_MARCAS_PROVEEDORES_Y_MIGRACION#225-revisión-de-la-migración",
  "/productos": "07_CONFIGURACION_INVENTARIO#75-productos",
  "/ubicaciones": "07_CONFIGURACION_INVENTARIO#72-ubicaciones",
  "/secciones": "07_CONFIGURACION_INVENTARIO#71-secciones",
  "/listas": "07_CONFIGURACION_INVENTARIO#73-categorías-unidades-y-listas",
  "/usuarios": "06_USUARIOS_Y_PERMISOS",
  "/importar": "07_CONFIGURACION_INVENTARIO#77-carga-del-inventario-inicial",
  "/auditoria": "06_USUARIOS_Y_PERMISOS#67-registros-de-acceso",
  "/configuracion": "04_CONFIGURACION_INICIAL#43-configuración-institucional",
  "/seguridad": "06_USUARIOS_Y_PERMISOS#66-verificación-en-dos-pasos",
  "/personalizacion": "11_PERSONALIZACION",
  "/historial-configuracion": "11_PERSONALIZACION#119-historial-de-cambios-exportación-e-importación",
  "/disenar-informes": "11_PERSONALIZACION#116-diseñador-de-informes",
  "/tableros": "11_PERSONALIZACION#117-tableros",
  "/tareas": "11_PERSONALIZACION#115-automatizaciones-y-tareas",
};

/** Rutas que no pueden desactivarse desde la personalización. */
export const LOCKED_ROUTES = ["/configuracion", "/personalizacion", "/ayuda"];
