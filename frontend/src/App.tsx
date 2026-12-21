import { Navigate, Route, Routes, useSearchParams } from "react-router-dom";
import { useAuth } from "./auth";
import Layout from "./components/Layout";
import { PersonalizationProvider } from "./custom";
import { useNavGroups } from "./custom/nav";
import Personalization from "./pages/admin/Personalization";
import ConfigHistory from "./pages/admin/ConfigHistory";
import ModuleRecords from "./pages/ModuleRecords";
import Tasks from "./pages/Tasks";
import Dashboards from "./pages/Dashboards";
import ReportBuilder from "./pages/ReportBuilder";
import Tour from "./components/Tour";
import SetupWizard from "./components/SetupWizard";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "./api";
import Audit from "./pages/Audit";
import Consume from "./pages/Consume";
import Counts from "./pages/Counts";
import Notifications from "./pages/Notifications";
import Opened from "./pages/Opened";
import Supply from "./pages/Supply";
import Planning from "./pages/Planning";
import Transfers from "./pages/Transfers";
import Instruments from "./pages/Instruments";
import Temperatures from "./pages/Temperatures";
import Costs from "./pages/Costs";
import Runs from "./pages/Runs";
import Operations from "./pages/Operations";
import Dashboard from "./pages/Dashboard";
import ImportPage from "./pages/Import";
import Inventory from "./pages/Inventory";
import Lists from "./pages/Lists";
import { Sections, Suppliers } from "./pages/Masters";
import OrgExplorer from "./pages/organization/Explorer";
import OrgInfrastructure from "./pages/organization/Infrastructure";
import OrgUnits from "./pages/organization/Units";
import { LEGACY_ROUTES } from "./nav";
import Login from "./pages/Login";
import Lots from "./pages/Lots";
import Movements from "./pages/Movements";
import Products from "./pages/Products";
import Brands from "./pages/Brands";
import MigrationReview from "./pages/MigrationReview";
import { PurchaseOrders } from "./pages/Purchasing";
import { ApprovalInbox, ApprovedInbox, MyRequests, RequestsAll } from "./pages/purchasing/Inboxes";
import RequestDetail from "./pages/purchasing/RequestDetail";
import PurchaseStats from "./pages/purchasing/PurchaseStats";
import ApprovalFlows from "./pages/admin/ApprovalFlows";
import NotificationTemplates from "./pages/admin/NotificationTemplates";
import Quotations from "./pages/Quotations";
import Quality from "./pages/Quality";
import Receipts from "./pages/Receipts";
import Reception from "./pages/Reception";
import BarcodeFormats from "./pages/admin/BarcodeFormats";
import Reports from "./pages/Reports";
import Stats from "./pages/Stats";
import SettingsPage from "./pages/Settings";
import Help from "./pages/Help";
import Security from "./pages/Security";
import Setup from "./pages/Setup";
import UsersPage from "./pages/Users";
import SamplesDashboard from "./pages/samples/Dashboard";
import StoreSamples from "./pages/samples/Store";
import SearchSamples from "./pages/samples/Search";
import SampleRacks from "./pages/samples/Racks";
import RackDesigner from "./pages/samples/Designer";
import RackTemplates from "./pages/samples/Templates";
import SampleMovements from "./pages/samples/Movements";
import SampleWithdrawals from "./pages/samples/Withdrawals";
import SampleDisposal from "./pages/samples/Disposal";
import SamplesReports from "./pages/samples/Reports";
import SamplesSettings from "./pages/samples/Settings";

const PAGES: Record<string, React.ComponentType> = {
  "/reposiciones": Supply, "/planificacion": Planning,
  "/": Dashboard, "/operaciones": Operations, "/muestras/corridas": Runs, "/costos": Costs, "/consumos": Consume, "/ingresos": Receipts, "/inventario": Inventory, "/lotes": Lots,
  "/movimientos": Movements, "/productos": Products, "/proveedores": Suppliers,
  "/organizacion/secciones": Sections, "/organizacion/infraestructura": OrgInfrastructure, "/organizacion/unidades": OrgUnits, "/organizacion/ubicaciones": OrgExplorer, "/abiertos": Opened, "/transferencias": Transfers, "/inventario-fisico": Counts,
  "/notificaciones": Notifications, "/calidad": Quality, "/solicitudes": RequestsAll, "/mis-solicitudes": MyRequests, "/solicitudes-por-aprobar": ApprovalInbox, "/solicitudes-aprobadas": ApprovedInbox, "/estadisticas-compras": PurchaseStats, "/flujos-aprobacion": ApprovalFlows, "/plantillas-notificacion": NotificationTemplates, "/ordenes": PurchaseOrders, "/cotizaciones": Quotations,
  "/estadisticas": Stats, "/informes": Reports, "/importar": ImportPage, "/listas": Lists, "/usuarios": UsersPage, "/auditoria": Audit, "/configuracion": SettingsPage,
  "/personalizacion": Personalization, "/historial-configuracion": ConfigHistory, "/tareas": Tasks, "/tableros": Dashboards,
  "/disenar-informes": ReportBuilder, "/formatos-codigos": BarcodeFormats, "/marcas": Brands, "/revision-migracion": MigrationReview,
  "/muestras": SamplesDashboard, "/muestras/almacenar": StoreSamples, "/muestras/buscar": SearchSamples,
  "/muestras/racks": SampleRacks, "/muestras/disenador": RackDesigner, "/muestras/plantillas": RackTemplates, "/muestras/movimientos": SampleMovements,
  "/muestras/retiros": SampleWithdrawals, "/muestras/descarte": SampleDisposal, "/muestras/informes": SamplesReports, "/muestras/configuracion": SamplesSettings,
};

export default function App() {
  const { me, info } = useAuth();
  if (info.needs_setup) return <Setup />;
  if (!me) return <Login />;
  if (me.must_setup_2fa) return <Layout minimal><Security /></Layout>;
  return <PersonalizationProvider enabled><Main /></PersonalizationProvider>;
}

/** Rutas anteriores a 1.7.0: llevan a «Organización del laboratorio» conservando el elemento que señalaban. */
function LegacyRedirect({ from }: { from: string }) {
  const [sp] = useSearchParams();
  if (sp.get("rack")) return <Navigate to={`/muestras/racks?${sp.toString()}`} replace />;
  const sel = sp.get("equipment") ? `?sel=unit:${sp.get("equipment")}` : sp.get("compartment") ? `?sel=compartment:${sp.get("compartment")}` : "";
  return <Navigate to={LEGACY_ROUTES[from] + sel} replace />;
}

function Main() {
  const { me, can } = useAuth();
  const allowed = useNavGroups().flatMap((g) => g.items);
  const settings = useQuery({ queryKey: ["settings"], queryFn: () => api("/settings/"), enabled: can("settings.manage") });
  const [wizardClosed, setWizardClosed] = useState(false);
  const wizard = !!me?.is_superuser && settings.data && settings.data.setup_wizard_done === false && !wizardClosed;
  const home = allowed.find((i) => PAGES[i.to])?.to;
  return (
    <Layout>
      {wizard ? <SetupWizard onDone={() => setWizardClosed(true)} /> : <Tour />}
      <Routes>
        {allowed.filter((i) => PAGES[i.to]).map((i) => { const C = PAGES[i.to]; return <Route key={i.to} path={i.to} element={<C />} />; })}
        {Object.keys(LEGACY_ROUTES).map((from) => <Route key={from} path={from} element={<LegacyRedirect from={from} />} />)}
        {/* Etiquetas y avisos existentes siguen funcionando fuera del menú. */}
        {can("organization.view") && <Route path="/equipos" element={<Instruments />} />}
        {can("organization.view") && <Route path="/temperaturas" element={<Temperatures />} />}
        <Route path="/m/:code" element={<ModuleRecords />} />
        {/* Destino de los enlaces de los correos: exige sesión; el servidor valida que pueda verla. */}
        <Route path="/solicitudes/:id" element={<RequestDetail />} />
        {can("receipts.create") && <Route path="/ingresos/recepcion/:id" element={<Reception />} />}
        <Route path="/ayuda" element={<Help />} />
        <Route path="/ayuda/:slug" element={<Help />} />
        <Route path="/seguridad" element={<Security />} />
        <Route path="*" element={home ? <Navigate to={home} replace /> : <p className="text-slate-500">Su cuenta no tiene permisos asignados. Contacte al administrador.</p>} />
      </Routes>
    </Layout>
  );
}
