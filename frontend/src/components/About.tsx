import { useQuery } from "@tanstack/react-query";
import { ExternalLink, Info, X } from "lucide-react";
import { useRef, useState } from "react";
import { api } from "../api";
import { useAuth } from "../auth";
import { usePersonalization } from "../custom";
import { ModalLayer } from "./ModalLayer";

declare const __APP_VERSION__: string;
/** Versión del frontend compilado: la inyecta Vite desde package.json al construir (no está escrita en el código). */
export const FRONTEND_VERSION: string | undefined = typeof __APP_VERSION__ !== "undefined" ? __APP_VERSION__ : undefined;

export interface AboutData {
  software: string; subtitle: string; version: string; app_name: string; customized_name: boolean;
  author: { role: string; name: string; country: string }; ai: { name: string }[];
  copyright: { holder: string; since: number };
  links: { repository: string; license?: string };
  technical?: Record<string, string>;
}

export function useAbout() {
  const { me } = useAuth();
  return useQuery({ queryKey: ["about"], queryFn: () => api<AboutData>("/about/"), enabled: !!me, staleTime: 3_600_000 });
}

/**
 * Iconos de los asistentes de IA. Son marcas registradas de terceros: el repositorio no incluye sus logotipos y
 * muestra los nombres como texto. Para mostrarlos basta con copiar un SVG autorizado en `src/assets/ai/` con el
 * nombre en minúsculas (`chatgpt.svg`, `claude.svg`): se incrusta al compilar, sin servicios externos. Un SVG con
 * `fill="currentColor"` se adapta solo a los modos claro y oscuro.
 */
const AI_ICONS = Object.fromEntries(Object.entries(import.meta.glob("../assets/ai/*.svg", { eager: true, query: "?raw", import: "default" }) as Record<string, string>)
  .map(([path, svg]) => [path.slice(path.lastIndexOf("/") + 1, -4).toLowerCase(), svg]));
export const aiIcon = (name: string, icons: Record<string, string> = AI_ICONS): string | undefined => icons[name.toLowerCase().replace(/[^a-z0-9]/g, "")];

/** Marca de GitHub (lucide-react ya no incluye iconos de marcas). */
function GitHubMark() {
  return <svg viewBox="0 0 16 16" width="22" height="22" fill="currentColor" aria-hidden className="shrink-0"><path d="M8 0C3.58 0 0 3.58 0 8c0 3.54 2.29 6.53 5.47 7.59.4.07.55-.17.55-.38 0-.19-.01-.82-.01-1.49-2.01.37-2.53-.49-2.69-.94-.09-.23-.48-.94-.82-1.13-.28-.15-.68-.52-.01-.53.63-.01 1.08.58 1.23.82.72 1.21 1.87.87 2.33.66.07-.52.28-.87.51-1.07-1.78-.2-3.64-.89-3.64-3.95 0-.87.31-1.59.82-2.15-.08-.2-.36-1.02.08-2.12 0 0 .67-.21 2.2.82.64-.18 1.32-.27 2-.27s1.36.09 2 .27c1.53-1.04 2.2-.82 2.2-.82.44 1.1.16 1.92.08 2.12.51.56.82 1.27.82 2.15 0 3.07-1.87 3.75-3.65 3.95.29.25.54.73.54 1.48 0 1.07-.01 1.93-.01 2.2 0 .21.15.46.55.38A8.01 8.01 0 0 0 16 8c0-4.42-3.58-8-8-8Z" /></svg>;
}

/** Bandera de Chile dibujada en SVG: los emojis de bandera no se muestran en Windows. */
function ChileFlag() {
  return (
    <svg viewBox="0 0 30 20" width="18" height="12" role="img" aria-label="Bandera de Chile" className="shrink-0 rounded-[2px] ring-1 ring-slate-900/10 dark:ring-white/15">
      <rect width="30" height="20" fill="#fff" /><rect y="10" width="30" height="10" fill="#d52b1e" /><rect width="10" height="10" fill="#0039a6" />
      <path fill="#fff" d="m5 2 .7 2.1h2.2L6.1 5.4l.7 2.1L5 6.2 3.2 7.5l.7-2.1-1.8-1.3h2.2z" />
    </svg>
  );
}

const year = (since: number) => { const now = new Date().getFullYear(); return now > since ? `${since}–${now}` : String(since); };
const RULE = "border-t border-slate-200 dark:border-slate-700/70";
const MUTED = "text-slate-500 dark:text-slate-400";

/**
 * Ventana «Acerca de» (rediseño 1.7.1): solo identificación del software, versión instalada, créditos, repositorio
 * y pie. La versión y los créditos los entrega `/about/` (la versión, desde `settings.APP_VERSION`).
 */
export function AboutDialog({ onClose }: { onClose: () => void }) {
  const about = useAbout();
  const { info } = useAuth();
  const theme = usePersonalization().theme ?? info.theme ?? {};
  const panelRef = useRef<HTMLDivElement>(null);
  const d = about.data;
  const logo = theme.logo || info.icon?.url || "/favicon.svg";
  return (
    <ModalLayer onClose={onClose} labelledBy="about-title" panelRef={panelRef} testId="about-layer">
      <div ref={panelRef} tabIndex={-1} data-testid="about-panel" className="modal-panel w-full max-w-[460px] px-5 pb-4 pt-3 sm:px-6">
        <div className="-mr-2 flex items-center justify-between">
          <h2 id="about-title" className={`text-sm font-medium ${MUTED}`}>Acerca de</h2>
          <button type="button" onClick={onClose} aria-label="Cerrar" className={`rounded-md p-1.5 ${MUTED} hover:bg-slate-100 hover:text-slate-900 focus:outline-none focus-visible:ring-2 focus-visible:ring-primary dark:hover:bg-slate-800 dark:hover:text-slate-100`}><X size={18} aria-hidden /></button>
        </div>

        <div className="mt-3 flex items-center gap-4">
          <img src={logo} alt="" className="h-[58px] w-[58px] shrink-0 rounded-xl object-contain" />
          <div className="min-w-0">
            <p className="truncate text-xl font-semibold leading-tight tracking-tight">{d?.software ?? "BK-LabStock"}</p>
            {d && <p className={`mt-0.5 text-sm ${MUTED}`}>{d.subtitle}</p>}
            {d && <p className={`text-sm ${MUTED}`} data-testid="about-version">Versión {d.version}</p>}
            {about.isLoading && <p className={`mt-0.5 text-sm ${MUTED}`}>Cargando…</p>}
            {about.isError && <p className="mt-0.5 text-sm text-red-600 dark:text-red-400">No fue posible cargar la información de la versión.</p>}
          </div>
        </div>

        {d && (
          <>
            <div className={`mt-5 space-y-4 pt-4 ${RULE}`}>
              <div>
                <p className={`text-xs ${MUTED}`}>{d.author.role}</p>
                <p className="mt-0.5 break-words text-sm font-semibold">{d.author.name}</p>
              </div>
              <div>
                <p className={`text-xs ${MUTED}`}>Desarrollo asistido por IA</p>
                <p className="mt-1 flex flex-wrap items-center gap-x-2.5 gap-y-1 text-sm font-semibold">
                  {d.ai.map((a, i) => {
                    const icon = aiIcon(a.name);
                    return (
                      <span key={a.name} className="contents">
                        {i > 0 && <span aria-hidden className="font-normal text-slate-400 dark:text-slate-500">–</span>}
                        <span className="inline-flex items-center gap-1.5">
                          {icon && <span aria-hidden className="inline-flex h-[22px] w-[22px] shrink-0 [&>svg]:h-full [&>svg]:w-full" dangerouslySetInnerHTML={{ __html: icon }} />}
                          {a.name}
                        </span>
                      </span>
                    );
                  })}
                </p>
              </div>
            </div>

            <div className={`mt-4 pt-2 ${RULE}`}>
              <a href={d.links.repository} target="_blank" rel="noopener noreferrer"
                className="-mx-2 flex items-center gap-3 rounded-md px-2 py-2 hover:bg-slate-100 focus:outline-none focus-visible:ring-2 focus-visible:ring-primary dark:hover:bg-slate-800">
                <GitHubMark />
                <span className="min-w-0 flex-1">
                  <span className="block text-sm font-medium">Repositorio en GitHub</span>
                  <span className={`block truncate text-xs ${MUTED}`}>{d.links.repository.replace(/^https?:\/\//, "")}</span>
                </span>
                <ExternalLink size={15} aria-hidden className={`shrink-0 ${MUTED}`} /><span className="sr-only">(se abre en una pestaña nueva)</span>
              </a>
            </div>

            <footer className={`mt-2 flex items-center justify-between gap-3 pt-3 text-xs ${MUTED} ${RULE}`}>
              <span className="min-w-0 break-words">© {year(d.copyright.since)} {d.copyright.holder}</span>
              <span className="inline-flex shrink-0 items-center gap-1.5">{d.author.country}<ChileFlag /></span>
            </footer>
          </>
        )}
      </div>
    </ModalLayer>
  );
}

/** Acceso «Acerca de» (1.9.0: dentro del flujo del menú, inmediatamente después de «Ayuda»; sin pie fijo).
 * Con el menú expandido muestra además, discretamente, la versión instalada. Visible para todo usuario autenticado. */
export function AboutEntry({ open, navy }: { open: boolean; navy: boolean }) {
  const about = useAbout();
  const [show, setShow] = useState(false);
  const cls = navy ? "nav-link" : "text-slate-700 hover:bg-slate-100 dark:text-slate-300 dark:hover:bg-slate-800";
  return (
    <div data-testid="about-entry">
      <button type="button" onClick={() => setShow(true)} title="Acerca de" className={`flex w-full items-center gap-2.5 rounded-md px-2.5 py-2 text-left text-sm ${cls}`}>
        <Info size={17} className="shrink-0" aria-hidden />{open ? <span className="truncate">Acerca de</span> : <span className="sr-only">Acerca de</span>}
      </button>
      {open && about.data && (
        <button type="button" onClick={() => setShow(true)} data-testid="sidebar-version" className={`block w-full truncate rounded px-2.5 py-0.5 text-left text-[11px] ${navy ? "text-white/55 hover:text-white" : "text-slate-400 hover:text-slate-600 dark:hover:text-slate-200"}`} aria-label={`${about.data.software} versión ${about.data.version}. Abrir «Acerca de»`}>
          {about.data.software} · v{about.data.version}
        </button>)}
      {show && <AboutDialog onClose={() => setShow(false)} />}
    </div>
  );
}
