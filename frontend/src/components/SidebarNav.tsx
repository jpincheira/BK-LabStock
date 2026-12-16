import { ChevronDown, ChevronsDownUp, Folder } from "lucide-react";
import { useEffect, useState } from "react";
import { NavLink, useLocation } from "react-router-dom";
import type { EffectiveNavGroup } from "../custom/nav";
import { AboutEntry } from "./About";

/** Preferencia de los grupos del menú (1.9.0). Independiente de `labstock:sidebar` (contracción horizontal). */
export const GROUPS_KEY = "labstock:nav-groups";

type GroupState = Record<string, boolean>; // clave del grupo → expandido

export function loadGroups(): GroupState {
  try {
    const v = JSON.parse(localStorage.getItem(GROUPS_KEY) || "{}");
    return v && typeof v === "object" && !Array.isArray(v) ? v : {};
  } catch { return {}; }
}
const saveGroups = (g: GroupState) => { try { localStorage.setItem(GROUPS_KEY, JSON.stringify(g)); } catch { /* almacenamiento no disponible */ } };

/** Ruta activa según las mismas reglas de los enlaces del menú («/» y «/muestras» solo coinciden exactamente). */
export const isActive = (to: string, pathname: string) =>
  to === "/" || to === "/muestras" ? pathname === to : pathname === to || pathname.startsWith(`${to}/`);

/**
 * Grupos de navegación plegables (acordeón independiente por grupo). El estado se guarda en `localStorage` y se
 * conserva al cambiar de página, recargar, cerrar la aplicación o contraer el menú. El grupo de la página activa se
 * expande solo al navegar hacia ella. «Acerca de» es el último elemento, inmediatamente después de «Ayuda».
 * Sin preferencia guardada, todos los grupos comienzan expandidos (igual que antes de 1.9.0).
 */
export default function SidebarNav({ groups, open, navy, counters }: {
  groups: EffectiveNavGroup[]; open: boolean; navy: boolean; counters?: Record<string, number>;
}) {
  const { pathname } = useLocation();
  const [state, setState] = useState<GroupState>(loadGroups);
  const expanded = (key: string) => state[key] !== false;
  const update = (next: GroupState) => { setState(next); saveGroups(next); };
  const toggle = (key: string) => update({ ...state, [key]: !expanded(key) });
  const collapseAll = () => update(Object.fromEntries(groups.map((g) => [g.key, false])));

  const activeKey = groups.find((g) => g.items.some((i) => isActive(i.to, pathname)))?.key;
  // Al navegar hacia una página de un grupo contraído, el grupo se expande (y se recuerda).
  useEffect(() => {
    if (!activeKey) return;
    setState((s) => {
      if (s[activeKey] !== false) return s;
      const next = { ...s, [activeKey]: true };
      saveGroups(next);
      return next;
    });
  }, [activeKey, pathname]);

  const linkCls = (isActiveLink: boolean) => navy ? `nav-link flex items-center gap-2.5 rounded-md px-2.5 py-2 text-sm ${isActiveLink ? "active" : ""}`
    : `flex items-center gap-2.5 rounded-md px-2.5 py-2 text-sm ${isActiveLink ? "bg-primary/10 font-medium text-primary" : "text-slate-700 hover:bg-slate-100 dark:text-slate-300 dark:hover:bg-slate-800"}`;
  const headCls = navy ? "nav-group nav-group-btn" : "text-slate-400 hover:bg-slate-100 hover:text-slate-600 dark:hover:bg-slate-800 dark:hover:text-slate-200";
  const allCollapsed = groups.every((g) => !expanded(g.key));
  const aboutKey = groups.some((g) => g.key === "Ayuda") ? "Ayuda" : groups.at(-1)?.key;

  return (
    <nav className="min-h-0 flex-1 space-y-1 overflow-y-auto p-2" data-tour="menu" aria-label="Menú principal" data-testid="sidebar-nav">
      <div className={`flex ${open ? "justify-end" : "justify-center"} pb-0.5`}>
        <button type="button" onClick={collapseAll} disabled={allCollapsed} data-testid="nav-collapse-all"
          title="Contraer todos los grupos" aria-label="Contraer todos los grupos"
          className={`inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-[11px] disabled:opacity-40 ${headCls}`}>
          <ChevronsDownUp size={13} aria-hidden />{open && <span>Contraer todo</span>}
        </button>
      </div>
      {groups.map((g) => {
        const isOpen = expanded(g.key);
        const GroupIcon = g.icon ?? Folder;
        const id = `nav-group-${g.key.replace(/\W+/g, "-")}`;
        const hasActive = g.key === activeKey;
        const pendingBadge = g.items.some((i) => i.badge && !!counters?.[i.badge]);
        return (
          <div key={g.key} className={open ? "pb-1" : "sidebar-head border-t border-slate-200 pt-1 first-of-type:border-t-0 dark:border-slate-800"} data-testid="nav-group" data-group={g.key} data-expanded={isOpen ? "1" : "0"}>
            <button type="button" onClick={() => toggle(g.key)} aria-expanded={isOpen} aria-controls={id}
              title={open ? (isOpen ? `Contraer «${g.group}»` : `Expandir «${g.group}»`) : `${g.group} (${isOpen ? "contraer" : "expandir"})`}
              className={`flex w-full items-center gap-2 rounded-md px-2 py-1.5 text-left text-[11px] font-semibold uppercase tracking-wider ${headCls} ${open ? "" : "justify-center"}`}>
              <span className="relative shrink-0"><GroupIcon size={open ? 13 : 16} aria-hidden />
                {!isOpen && (hasActive || pendingBadge) && <span className={`absolute -right-1 -top-1 h-2 w-2 rounded-full ${pendingBadge ? "bg-red-600" : "bg-primary"}`} aria-hidden />}</span>
              {open ? <span className="min-w-0 flex-1 truncate">{g.group}</span> : <span className="sr-only">{g.group}</span>}
              {open && <ChevronDown size={13} aria-hidden className={`shrink-0 transition-transform ${isOpen ? "" : "-rotate-90"}`} />}
            </button>
            <div id={id} role="group" aria-label={g.group} hidden={!isOpen} className={open ? "" : "mt-0.5 border-l-0"}>
              {isOpen && g.items.map((i) => (
                <NavLink key={i.to} to={i.to} end={i.to === "/" || i.to === "/muestras"} title={i.label} className={({ isActive: a }) => linkCls(a)}>
                  <span className="relative shrink-0"><i.icon size={17} />
                    {!open && i.badge && !!counters?.[i.badge] && <span className="absolute -right-1.5 -top-1.5 h-2.5 w-2.5 rounded-full bg-red-600" aria-hidden />}</span>
                  {open ? <span className="truncate">{i.label}</span> : <span className="sr-only">{i.label}</span>}
                  {open && i.badge && !!counters?.[i.badge] && <span className="ml-auto min-w-5 rounded-full bg-red-600 px-1.5 text-center text-[11px] font-semibold leading-5 text-white" aria-label={`${counters[i.badge]} pendientes`}>{counters[i.badge] > 99 ? "99+" : counters[i.badge]}</span>}
                </NavLink>
              ))}
              {isOpen && g.key === aboutKey && <AboutEntry open={open} navy={navy} />}
            </div>
          </div>
        );
      })}
    </nav>
  );
}
