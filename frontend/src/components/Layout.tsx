import { useQuery, useQueryClient } from "@tanstack/react-query";
import { CircleHelp, Compass, LogOut, Menu, Moon, ShieldCheck, Sun } from "lucide-react";
import { ReactNode, useState } from "react";
import { Link, useLocation } from "react-router-dom";
import { api } from "../api";
import { useAuth } from "../auth";
import { usePersonalization } from "../custom";
import { useNavGroups } from "../custom/nav";
import { CONTEXT_HELP } from "../nav";
import NotificationBell, { useCounters } from "./NotificationBell";
import { QuickFind } from "../pages/Operations";
import SidebarNav from "./SidebarNav";

// minimal: solo encabezado (p. ej. mientras la cuenta debe configurar la verificación en dos pasos).
export default function Layout({ children, minimal }: { children: ReactNode; minimal?: boolean }) {
  const { me, info } = useAuth();
  const groups = useNavGroups();
  const theme = usePersonalization().theme ?? info.theme ?? {};
  const navy = theme.sidebar_style !== "light"; // barra lateral institucional (azul marino) salvo que se elija «clara»
  const qc = useQueryClient();
  const { pathname } = useLocation();
  const helpTarget = CONTEXT_HELP[pathname] ?? (pathname.startsWith("/m/") ? "11_PERSONALIZACION#114-módulos-personalizados"
    : pathname.startsWith("/ingresos/recepcion/") ? "21_RECEPCION_POR_ESCANEO" : undefined);
  const [open, setOpen] = useState(() => localStorage.getItem("labstock:sidebar") !== "closed");
  const [dark, setDark] = useState(() => document.documentElement.classList.contains("dark"));
  const { can } = useAuth();
  const counters = useCounters(!minimal && can("purchasing.request|purchasing.approve|purchasing.manage_approved|purchasing.view_own"));
  const supply = useQuery({ queryKey: ["supply", "count"], queryFn: () => api("/supply/", { params: { tab: "count" } }),
    enabled: !minimal && can("inventory.view"), refetchInterval: 60000 });
  const toggleSidebar = () => { localStorage.setItem("labstock:sidebar", open ? "closed" : "open"); setOpen(!open); };
  const toggleDark = () => {
    document.documentElement.classList.toggle("dark", !dark);
    localStorage.setItem("labstock:theme", !dark ? "dark" : "light");
    setDark(!dark);
  };
  const logout = async () => { await api("/auth/logout/", { method: "POST" }); qc.clear(); window.location.assign("/"); };

  return (
    <div className="flex min-h-screen">
      <aside className={`${open ? "w-60" : "w-14"} sticky top-0 flex h-screen shrink-0 flex-col self-start border-r transition-all ${navy ? "sidebar-navy" : "border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900"}`}>
        <div className="sidebar-head flex h-14 shrink-0 items-center gap-2 border-b border-slate-200 px-3 dark:border-slate-800">
          <button onClick={toggleSidebar} aria-label="Contraer o expandir el menú" className="sidebar-btn rounded p-1.5 hover:bg-slate-100 dark:hover:bg-slate-800"><Menu size={18} /></button>
          {open && (theme.logo ? <img src={theme.logo} alt={info.app_name} className={`max-h-9 max-w-[150px] object-contain ${navy ? "rounded bg-white/95 px-1.5 py-0.5" : ""}`} />
            : <span className={`flex items-center gap-2 truncate font-semibold ${navy ? "text-white" : "text-primary"}`}>{info.icon?.url && <img src={info.icon.url} alt="" className="h-6 w-6 rounded" />}{info.app_name}</span>)}
        </div>
        {/* 1.9.0: grupos plegables; «Acerca de» va dentro del menú, después de «Ayuda» (sin pie fijo). */}
        {!minimal ? <SidebarNav groups={groups} open={open} navy={navy} counters={{ ...counters.data, supply: supply.data?.count ?? 0 }} /> : <div className="flex-1" />}
      </aside>
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="topbar-accent flex h-14 items-center justify-between border-b border-slate-200 bg-white px-5 dark:border-slate-800 dark:bg-slate-900">
          <span className="truncate text-sm text-slate-500 dark:text-slate-400">{info.lab_name}</span>
          <div className="flex items-center gap-1">
            {!minimal && <QuickFind groups={groups} />}
            {!minimal && <NotificationBell />}
            {!minimal && <button onClick={() => window.dispatchEvent(new Event("labstock:tour"))} aria-label="Recorrido guiado de esta pantalla" title="Recorrido guiado" className="rounded p-2 hover:bg-slate-100 dark:hover:bg-slate-800"><Compass size={17} /></button>}
            {!minimal && helpTarget && <Link data-tour="help" to={`/ayuda/${helpTarget}`} aria-label="Ayuda de esta pantalla" title="Ayuda de esta pantalla" className="rounded p-2 hover:bg-slate-100 dark:hover:bg-slate-800"><CircleHelp size={17} /></Link>}
            <button onClick={toggleDark} aria-label={dark ? "Cambiar a modo claro" : "Cambiar a modo oscuro"} title={dark ? "Modo claro" : "Modo oscuro"} className="rounded p-2 hover:bg-slate-100 dark:hover:bg-slate-800">{dark ? <Sun size={17} /> : <Moon size={17} />}</button>
            <span className="px-2 text-sm font-medium">{me?.first_name ? `${me.first_name} ${me.last_name}` : me?.username}</span>
            {!minimal && <Link to="/seguridad" aria-label="Seguridad de la cuenta" title="Seguridad de la cuenta (verificación en dos pasos)" className="rounded p-2 hover:bg-slate-100 dark:hover:bg-slate-800"><ShieldCheck size={17} /></Link>}
            <button onClick={logout} aria-label="Cerrar sesión" title="Cerrar sesión" className="rounded p-2 hover:bg-slate-100 dark:hover:bg-slate-800"><LogOut size={17} /></button>
          </div>
        </header>
        <main className="min-w-0 flex-1 p-5">{children}</main>
      </div>
    </div>
  );
}
