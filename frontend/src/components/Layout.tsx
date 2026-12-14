import { useQueryClient } from "@tanstack/react-query";
import { CircleHelp, Compass, LogOut, Menu, Moon, ShieldCheck, Sun } from "lucide-react";
import { ReactNode, useState } from "react";
import { Link, NavLink, useLocation } from "react-router-dom";
import { api } from "../api";
import { useAuth } from "../auth";
import { usePersonalization } from "../custom";
import { useNavGroups } from "../custom/nav";
import { CONTEXT_HELP } from "../nav";
import { AboutEntry } from "./About";
import NotificationBell, { useCounters } from "./NotificationBell";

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
        <nav className="min-h-0 flex-1 space-y-4 overflow-y-auto p-2" data-tour="menu">
          {!minimal && groups.map((g) => {
            const items = g.items;
            return (
              <div key={g.group}>
                {open && <div className="nav-group px-2 pb-1 text-[11px] font-semibold uppercase tracking-wider text-slate-400">{g.group}</div>}
                {items.map((i) => (
                  <NavLink key={i.to} to={i.to} end={i.to === "/" || i.to === "/muestras"} title={i.label}
                    className={({ isActive }) => navy ? `nav-link flex items-center gap-2.5 rounded-md px-2.5 py-2 text-sm ${isActive ? "active" : ""}`
                      : `flex items-center gap-2.5 rounded-md px-2.5 py-2 text-sm ${isActive ? "bg-primary/10 font-medium text-primary" : "text-slate-700 hover:bg-slate-100 dark:text-slate-300 dark:hover:bg-slate-800"}`}>
                    <span className="relative shrink-0"><i.icon size={17} />
                      {!open && i.badge && !!counters.data?.[i.badge] && <span className="absolute -right-1.5 -top-1.5 h-2.5 w-2.5 rounded-full bg-red-600" aria-hidden />}</span>
                    {open && <span className="truncate">{i.label}</span>}
                    {open && i.badge && !!counters.data?.[i.badge] && <span className="ml-auto min-w-5 rounded-full bg-red-600 px-1.5 text-center text-[11px] font-semibold leading-5 text-white" aria-label={`${counters.data[i.badge]} pendientes`}>{counters.data[i.badge] > 99 ? "99+" : counters.data[i.badge]}</span>}
                  </NavLink>
                ))}
              </div>
            );
          })}
        </nav>
        {!minimal && <div className="sidebar-head shrink-0 border-t border-slate-200 dark:border-slate-800"><AboutEntry open={open} navy={navy} /></div>}
      </aside>
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="topbar-accent flex h-14 items-center justify-between border-b border-slate-200 bg-white px-5 dark:border-slate-800 dark:bg-slate-900">
          <span className="truncate text-sm text-slate-500 dark:text-slate-400">{info.lab_name}</span>
          <div className="flex items-center gap-1">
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
