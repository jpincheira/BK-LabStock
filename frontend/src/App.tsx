import { Navigate, Route, Routes } from "react-router-dom";
import { useAuth } from "./auth";
import Layout from "./components/Layout";
import { NAV } from "./nav";
import Audit from "./pages/Audit";
import Consume from "./pages/Consume";
import Counts from "./pages/Counts";
import Notifications from "./pages/Notifications";
import Opened from "./pages/Opened";
import Transfers from "./pages/Transfers";
import Dashboard from "./pages/Dashboard";
import ImportPage from "./pages/Import";
import Inventory from "./pages/Inventory";
import Lists from "./pages/Lists";
import { Locations, Sections, Suppliers } from "./pages/Masters";
import Login from "./pages/Login";
import Lots from "./pages/Lots";
import Movements from "./pages/Movements";
import Products from "./pages/Products";
import { PurchaseOrders, PurchaseRequests } from "./pages/Purchasing";
import Quotations from "./pages/Quotations";
import Quality from "./pages/Quality";
import Receipts from "./pages/Receipts";
import Reports from "./pages/Reports";
import Stats from "./pages/Stats";
import SettingsPage from "./pages/Settings";
import Help from "./pages/Help";
import Security from "./pages/Security";
import Setup from "./pages/Setup";
import UsersPage from "./pages/Users";

const PAGES: Record<string, React.ComponentType> = {
  "/": Dashboard, "/consumos": Consume, "/ingresos": Receipts, "/inventario": Inventory, "/lotes": Lots,
  "/movimientos": Movements, "/productos": Products, "/proveedores": Suppliers, "/ubicaciones": Locations,
  "/secciones": Sections, "/abiertos": Opened, "/transferencias": Transfers, "/inventario-fisico": Counts,
  "/notificaciones": Notifications, "/calidad": Quality, "/solicitudes": PurchaseRequests, "/ordenes": PurchaseOrders, "/cotizaciones": Quotations,
  "/estadisticas": Stats, "/informes": Reports, "/importar": ImportPage, "/listas": Lists, "/usuarios": UsersPage, "/auditoria": Audit, "/configuracion": SettingsPage,
};

export default function App() {
  const { me, info, can } = useAuth();
  if (info.needs_setup) return <Setup />;
  if (!me) return <Login />;
  if (me.must_setup_2fa) return <Layout minimal><Security /></Layout>;
  const allowed = NAV.flatMap((g) => g.items).filter((i) => !i.perm || can(i.perm));
  const home = allowed[0]?.to;
  return (
    <Layout>
      <Routes>
        {allowed.filter((i) => PAGES[i.to]).map((i) => { const C = PAGES[i.to]; return <Route key={i.to} path={i.to} element={<C />} />; })}
        <Route path="/ayuda" element={<Help />} />
        <Route path="/ayuda/:slug" element={<Help />} />
        <Route path="/seguridad" element={<Security />} />
        <Route path="*" element={home ? <Navigate to={home} replace /> : <p className="text-slate-500">Su cuenta no tiene permisos asignados. Contacte al administrador.</p>} />
      </Routes>
    </Layout>
  );
}
