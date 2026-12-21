import { Network, Refrigerator } from "lucide-react";
import { ClipboardPen, MailCheck, PackageCheck, PieChart, Stamp, Workflow } from "lucide-react";
import { Archive, FileText, Grid3x3, LayoutGrid, Search, TestTubes, Trash2, Undo2 } from "lucide-react";
import { ArrowLeftRight, BadgeCheck, Barcode, CheckSquare, Gauge, PencilRuler, SlidersHorizontal, GitCompare, LifeBuoy, BarChart3, FileBarChart, FileUp, ClipboardList, Microscope, ShoppingCart, Bell, ClipboardCheck, LucideIcon, PackageOpen, ArrowDownToLine, Boxes, Building2, FlaskConical, History, LayoutDashboard, ListChecks, MapPin, Scale, ScanBarcode, Settings, ShieldCheck, Tags, Truck, Users } from "lucide-react";

export interface NavItem { to: string; label: string; icon: LucideIcon; perm: string; badge?: "supply" | "to_approve" | "purchasing" | "corrections" }
export interface NavGroup { group: string; icon?: LucideIcon; items: NavItem[] }

/** Menú lateral. Solo aparecen módulos implementados; `perm` controla la visibilidad por rol.
 * 1.9.0: cada grupo es una sección plegable con su propio icono (el nombre del grupo es también su clave de preferencia). */
export const NAV: NavGroup[] = [
  { group: "Operación", icon: LayoutDashboard, items: [
    { to: "/", label: "Dashboard", icon: LayoutDashboard, perm: "dashboard.view" },
    { to: "/operaciones", label: "Centro de operaciones", icon: ListChecks, perm: "dashboard.view" },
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
  { group: "Almacenamiento de muestras", icon: TestTubes, items: [
    { to: "/muestras", label: "Panel de muestras", icon: TestTubes, perm: "samples.view" },
    { to: "/muestras/almacenar", label: "Almacenar muestras", icon: ScanBarcode, perm: "samples.store" },
    { to: "/muestras/corridas", label: "Trazabilidad de corridas", icon: Microscope, perm: "samples.search+inventory.view+organization.view" },
    { to: "/muestras/buscar", label: "Buscar muestras", icon: Search, perm: "samples.search" },
    { to: "/muestras/racks", label: "Racks", icon: Grid3x3, perm: "samples.locations_view" },
    { to: "/muestras/disenador", label: "Diseñador de racks", icon: PencilRuler, perm: "samples.templates_manage" },
    { to: "/muestras/plantillas", label: "Plantillas de racks", icon: LayoutGrid, perm: "samples.locations_view" },
    { to: "/muestras/movimientos", label: "Movimientos de muestras", icon: ArrowLeftRight, perm: "samples.move|samples.audit" },
    { to: "/muestras/retiros", label: "Retiros y devoluciones", icon: Undo2, perm: "samples.withdraw|samples.return|samples.search" },
    { to: "/muestras/descarte", label: "Conservación y descarte", icon: Trash2, perm: "samples.search" },
    { to: "/muestras/informes", label: "Informes y etiquetas", icon: FileText, perm: "samples.export" },
    { to: "/muestras/configuracion", label: "Configuración de muestras", icon: Archive, perm: "samples.configure|samples.retention_manage" },
  ] },
  // 1.7.0 — La sección dice QUIÉN usa o administra; la ubicación dice DÓNDE está. Un único módulo para ambas.
  { group: "Organización del laboratorio", icon: Network, items: [
    { to: "/organizacion/secciones", label: "Secciones", icon: Building2, perm: "sections.manage" },
    { to: "/organizacion/infraestructura", label: "Infraestructura física", icon: Network, perm: "organization.view" },
    { to: "/organizacion/unidades", label: "Unidades de almacenamiento", icon: Refrigerator, perm: "organization.view" },
    { to: "/organizacion/ubicaciones", label: "Ubicaciones y compartimentos", icon: MapPin, perm: "organization.view" },
  ] },
  { group: "Análisis", icon: BarChart3, items: [
    { to: "/costos", label: "Costos por examen", icon: Scale, perm: "products.view_prices" },
    { to: "/estadisticas", label: "Estadísticas", icon: BarChart3, perm: "reports.view" },
    { to: "/informes", label: "Informes", icon: FileBarChart, perm: "reports.view" },
    { to: "/disenar-informes", label: "Diseñador de informes", icon: PencilRuler, perm: "custom.design" },
  ] },
  { group: "Abastecimiento", icon: ShoppingCart, items: [
    { to: "/reposiciones", label: "Reposición interna", icon: PackageCheck, perm: "inventory.view", badge: "supply" },
    { to: "/planificacion", label: "Planificación de compras", icon: BarChart3, perm: "supply.plan" },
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
  { group: "Catálogo", icon: FlaskConical, items: [
    { to: "/productos", label: "Catálogo de reactivos", icon: FlaskConical, perm: "products.view" },
    { to: "/listas", label: "Categorías y listas", icon: Tags, perm: "catalogs.manage" },
    { to: "/revision-migracion", label: "Revisión de migración", icon: ClipboardCheck, perm: "products.manage" },
  ] },
  { group: "Administración", icon: Settings, items: [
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
  { group: "Ayuda", icon: LifeBuoy, items: [
    { to: "/ayuda", label: "Ayuda", icon: LifeBuoy, perm: "" },
  ] },
];

/** Ayuda contextual: pantalla → manual y sección (anclas de los títulos de docs/). */
export const CONTEXT_HELP: Record<string, string> = {
  "/": "12_MANUAL_USUARIO",
  "/reposiciones": "32_ABASTECIMIENTO",
  "/planificacion": "32_ABASTECIMIENTO",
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
  "/muestras": "28_ALMACENAMIENTO_DE_MUESTRAS",
  "/muestras/almacenar": "28_ALMACENAMIENTO_DE_MUESTRAS#285-almacenar-muestras-por-escaneo",
  "/muestras/buscar": "28_ALMACENAMIENTO_DE_MUESTRAS#286-buscar-y-localizar-una-muestra",
  "/muestras/racks": "28_ALMACENAMIENTO_DE_MUESTRAS#284-racks",
  "/muestras/disenador": "28_ALMACENAMIENTO_DE_MUESTRAS#283-plantillas-y-diseñador-de-racks",
  "/muestras/plantillas": "28_ALMACENAMIENTO_DE_MUESTRAS#283-plantillas-y-diseñador-de-racks",
  "/muestras/movimientos": "28_ALMACENAMIENTO_DE_MUESTRAS#287-traslados-retiros-y-devoluciones",
  "/muestras/retiros": "28_ALMACENAMIENTO_DE_MUESTRAS#287-traslados-retiros-y-devoluciones",
  "/muestras/descarte": "28_ALMACENAMIENTO_DE_MUESTRAS#288-conservación-y-descarte",
  "/muestras/informes": "28_ALMACENAMIENTO_DE_MUESTRAS#289-informes-etiquetas-e-importación",
  "/muestras/configuracion": "28_ALMACENAMIENTO_DE_MUESTRAS#281-configuración-inicial",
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
  "/organizacion/secciones": "29_ORGANIZACION_DEL_LABORATORIO#292-secciones",
  "/organizacion/infraestructura": "29_ORGANIZACION_DEL_LABORATORIO#293-infraestructura-física",
  "/organizacion/unidades": "29_ORGANIZACION_DEL_LABORATORIO#294-unidades-de-almacenamiento",
  "/organizacion/ubicaciones": "29_ORGANIZACION_DEL_LABORATORIO#295-ubicaciones-y-compartimentos",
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
/** Rutas anteriores a 1.7.0 → su lugar en «Organización del laboratorio» (marcadores y enlaces guardados siguen funcionando). */
export const LEGACY_ROUTES: Record<string, string> = {
  "/ubicaciones": "/organizacion/ubicaciones", "/secciones": "/organizacion/secciones", "/muestras/ubicaciones": "/organizacion/ubicaciones",
};

export const LOCKED_ROUTES = ["/configuracion", "/personalizacion", "/ayuda"];
