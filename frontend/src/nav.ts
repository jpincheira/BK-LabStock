import { ArrowLeftRight, BarChart3, FileBarChart, FileUp, ClipboardList, Microscope, ShoppingCart, Bell, ClipboardCheck, LucideIcon, PackageOpen, ArrowDownToLine, Boxes, Building2, FlaskConical, History, LayoutDashboard, ListChecks, MapPin, ScanBarcode, Settings, ShieldCheck, Tags, Truck, Users } from "lucide-react";

export interface NavItem { to: string; label: string; icon: LucideIcon; perm: string }

/** Menú lateral. Solo aparecen módulos implementados; `perm` controla la visibilidad por rol. */
export const NAV: { group: string; items: NavItem[] }[] = [
  { group: "Operación", items: [
    { to: "/", label: "Dashboard", icon: LayoutDashboard, perm: "dashboard.view" },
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
  ] },
  { group: "Abastecimiento", items: [
    { to: "/solicitudes", label: "Solicitudes de compra", icon: ClipboardList, perm: "purchasing.view" },
    { to: "/ordenes", label: "Órdenes de compra", icon: ShoppingCart, perm: "purchasing.view" },
    { to: "/proveedores", label: "Proveedores", icon: Truck, perm: "suppliers.view" },
  ] },
  { group: "Catálogo", items: [
    { to: "/productos", label: "Catálogo de reactivos", icon: FlaskConical, perm: "products.view" },
    { to: "/ubicaciones", label: "Ubicaciones", icon: MapPin, perm: "inventory.view" },
    { to: "/secciones", label: "Secciones", icon: Building2, perm: "sections.manage" },
    { to: "/listas", label: "Categorías y listas", icon: Tags, perm: "catalogs.manage" },
  ] },
  { group: "Administración", items: [
    { to: "/usuarios", label: "Usuarios y permisos", icon: Users, perm: "users.view" },
    { to: "/importar", label: "Importación masiva", icon: FileUp, perm: "imports.run" },
    { to: "/auditoria", label: "Auditoría", icon: ShieldCheck, perm: "audit.view" },
    { to: "/configuracion", label: "Configuración", icon: Settings, perm: "settings.manage" },
  ] },
];
