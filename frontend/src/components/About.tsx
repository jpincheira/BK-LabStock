import { useQuery } from "@tanstack/react-query";
import { BookOpen, Bug, CheckCircle2, ChevronDown, ChevronRight, Copy, ExternalLink, Info, RefreshCw, Scale, Tag, WifiOff, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { api } from "../api";
import { useAuth } from "../auth";
import { usePersonalization } from "../custom";
import { Button } from "../ui";

declare const __APP_VERSION__: string;
/** Versión del frontend compilado: la inyecta Vite desde package.json al construir (no está escrita en el código). */
export const FRONTEND_VERSION: string | undefined = typeof __APP_VERSION__ !== "undefined" ? __APP_VERSION__ : undefined;

export interface AboutData {
  software: string; subtitle: string; tagline: string; description: string; version: string; app_name: string; customized_name: boolean;
  author: { role: string; name: string; country: string }; ai: { name: string; by: string }[];
  copyright: { holder: string; since: number }; footer: string[];
  links: { repository: string; releases: string; issues: string; documentation: string; license?: string };
  technical: Record<string, string>;
}
type Update = { status: "up_to_date" | "update_available" | "unavailable"; installed?: string; latest?: string; url?: string } | null;

export function useAbout() {
  const { me } = useAuth();
  return useQuery({ queryKey: ["about"], queryFn: () => api<AboutData>("/about/"), enabled: !!me, staleTime: 3_600_000 });
}

const TECH_LABELS: [string, string][] = [["software", "Software"], ["version", "Versión"], ["backend_version", "Versión backend"], ["frontend_version", "Versión frontend"],
  ["build_number", "Compilación"], ["build_date", "Fecha de compilación"], ["commit", "Commit"], ["install_type", "Tipo de instalación"]];

/** Solo datos de versión y compilación: nunca credenciales, variables de entorno, direcciones ni datos del laboratorio. */
export function technicalRows(about: AboutData, frontendVersion = FRONTEND_VERSION): [string, string][] {
  const data: Record<string, string | undefined> = { ...about.technical, frontend_version: frontendVersion };
  return TECH_LABELS.filter(([k]) => data[k]).map(([k, label]) => [label, String(data[k])]);
}
export const technicalText = (rows: [string, string][]) => rows.map(([k, v]) => `${k}: ${v}`).join("\n");

/** Marca de GitHub (lucide-react ya no incluye iconos de marcas). */
function GitHubMark() {
  return <svg viewBox="0 0 16 16" width="26" height="26" fill="currentColor" aria-hidden className="shrink-0"><path d="M8 0C3.58 0 0 3.58 0 8c0 3.54 2.29 6.53 5.47 7.59.4.07.55-.17.55-.38 0-.19-.01-.82-.01-1.49-2.01.37-2.53-.49-2.69-.94-.09-.23-.48-.94-.82-1.13-.28-.15-.68-.52-.01-.53.63-.01 1.08.58 1.23.82.72 1.21 1.87.87 2.33.66.07-.52.28-.87.51-1.07-1.78-.2-3.64-.89-3.64-3.95 0-.87.31-1.59.82-2.15-.08-.2-.36-1.02.08-2.12 0 0 .67-.21 2.2.82.64-.18 1.32-.27 2-.27s1.36.09 2 .27c1.53-1.04 2.2-.82 2.2-.82.44 1.1.16 1.92.08 2.12.51.56.82 1.27.82 2.15 0 3.07-1.87 3.75-3.65 3.95.29.25.54.73.54 1.48 0 1.07-.01 1.93-.01 2.2 0 .21.15.46.55.38A8.01 8.01 0 0 0 16 8c0-4.42-3.58-8-8-8Z" /></svg>;
}

const year = (since: number) => { const now = new Date().getFullYear(); return now > since ? `${since}–${now}` : String(since); };

function ExtLink({ href, icon, children }: { href: string; icon: React.ReactNode; children: React.ReactNode }) {
  return (
    <a href={href} target="_blank" rel="noopener noreferrer" className="flex items-center gap-2 rounded-md border border-slate-200 px-3 py-2 text-sm hover:border-primary hover:text-primary focus:outline-none focus-visible:ring-2 focus-visible:ring-primary dark:border-slate-700">
      {icon}<span className="flex-1">{children}</span><ExternalLink size={13} aria-hidden className="text-slate-400" /><span className="sr-only">(se abre en una pestaña nueva)</span>
    </a>
  );
}

export function AboutDialog({ onClose }: { onClose: () => void }) {
  const about = useAbout();
  const { info } = useAuth();
  const theme = usePersonalization().theme ?? info.theme ?? {};
  const [tech, setTech] = useState(false);
  const [copied, setCopied] = useState(false);
  const [update, setUpdate] = useState<Update>(null);
  const [checking, setChecking] = useState(false);
  const closeRef = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    const h = (e: KeyboardEvent) => { if (e.key === "Escape") { e.preventDefault(); onClose(); } };
    window.addEventListener("keydown", h);
    closeRef.current?.focus();
    return () => window.removeEventListener("keydown", h);
  }, [onClose]);
  const d = about.data;
  const rows = d ? technicalRows(d) : [];
  const copy = async () => { try { await navigator.clipboard.writeText(technicalText(rows)); setCopied(true); setTimeout(() => setCopied(false), 2500); } catch { setCopied(false); } };
  // Comprobación MANUAL: el servidor consulta la lista pública de versiones; no se envía ningún dato del laboratorio.
  const check = async () => {
    setChecking(true); setUpdate(null);
    try { setUpdate(await api("/about/check-updates/", { method: "POST" })); }
    catch { setUpdate({ status: "unavailable" }); }
    finally { setChecking(false); }
  };
  const logo = theme.logo || info.icon?.url || "/favicon.svg";
  return (
    <div className="fixed inset-0 z-50 flex items-start justify-center overflow-y-auto bg-slate-900/60 p-3 sm:p-6" role="dialog" aria-modal="true" aria-labelledby="about-title" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className="card my-4 w-full max-w-xl overflow-hidden">
        <div className="relative bg-gradient-to-b from-primary/10 to-transparent px-6 pb-4 pt-7 text-center">
          <button ref={closeRef} onClick={onClose} aria-label="Cerrar" className="absolute right-3 top-3 rounded p-1.5 hover:bg-slate-200/60 focus:outline-none focus-visible:ring-2 focus-visible:ring-primary dark:hover:bg-slate-800"><X size={18} /></button>
          <img src={logo} alt="" className="mx-auto h-16 max-w-[200px] rounded-lg object-contain" />
          <h2 id="about-title" className="mt-3 text-2xl font-semibold tracking-tight">{d?.software ?? "BK-LabStock"}</h2>
          <p className="text-sm text-slate-600 dark:text-slate-300">{d?.subtitle}</p>
          {d && <span className="mt-2 inline-flex items-center gap-1 rounded-full bg-primary px-3 py-0.5 text-sm font-medium text-white" data-testid="about-version"><Tag size={13} aria-hidden />Versión {d.version}</span>}
          {d?.customized_name && <p className="mt-2 text-xs text-slate-500">Instalado como «{d.app_name}»</p>}
        </div>
        {about.isLoading && <p className="px-6 pb-6 text-center text-sm text-slate-500">Cargando…</p>}
        {about.isError && <p className="px-6 pb-6 text-center text-sm text-red-600">No fue posible cargar la información de la versión.</p>}
        {d && (
          <div className="space-y-5 px-6 pb-6">
            <div className="text-center">
              <p className="text-sm font-medium text-primary">{d.tagline}</p>
              <p className="mt-1 text-sm text-slate-600 dark:text-slate-300">{d.description}</p>
            </div>
            <section aria-label="Autoría" className="rounded-lg border border-slate-200 p-4 text-center dark:border-slate-800">
              <p className="text-xs uppercase tracking-wide text-slate-500">{d.author.role}</p>
              <p className="mt-1 text-base font-semibold">{d.author.name}</p>
              <p className="text-sm text-slate-600 dark:text-slate-300">{d.author.country}</p>
              <p className="mt-3 text-xs uppercase tracking-wide text-slate-500">Desarrollo asistido por inteligencia artificial</p>
              <ul className="mt-1 flex flex-wrap justify-center gap-x-6 gap-y-1 text-sm">
                {d.ai.map((a) => <li key={a.name}><span className="font-medium">{a.name}</span> <span className="text-slate-500">— {a.by}</span></li>)}
              </ul>
            </section>
            <section aria-label="Repositorio y enlaces" className="space-y-2">
              <a href={d.links.repository} target="_blank" rel="noopener noreferrer" className="flex items-center gap-3 rounded-lg border border-slate-200 p-3 hover:border-primary focus:outline-none focus-visible:ring-2 focus-visible:ring-primary dark:border-slate-700">
                <GitHubMark />
                <span className="min-w-0 flex-1"><span className="block text-sm font-medium">Repositorio oficial</span><span className="block truncate text-xs text-slate-500">{d.links.repository}</span></span>
                <ExternalLink size={15} aria-hidden className="text-slate-400" /><span className="sr-only">(se abre en una pestaña nueva)</span>
              </a>
              <div className="grid gap-2 sm:grid-cols-2">
                <ExtLink href={d.links.releases} icon={<Tag size={15} aria-hidden />}>Versiones publicadas</ExtLink>
                <ExtLink href={d.links.issues} icon={<Bug size={15} aria-hidden />}>Reportar un problema</ExtLink>
                <ExtLink href={d.links.documentation} icon={<BookOpen size={15} aria-hidden />}>Documentación</ExtLink>
                {d.links.license && <ExtLink href={d.links.license} icon={<Scale size={15} aria-hidden />}>Licencia</ExtLink>}
              </div>
            </section>
            <section aria-label="Actualizaciones" className="rounded-lg border border-slate-200 p-3 dark:border-slate-800">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="text-sm">Versión instalada: <b>{d.version}</b></span>
                <Button variant="secondary" onClick={check} disabled={checking}><RefreshCw size={15} className={checking ? "animate-spin" : ""} aria-hidden />{checking ? "Comprobando…" : "Buscar actualizaciones"}</Button>
              </div>
              <div role="status" aria-live="polite" className="text-sm">
                {update?.status === "up_to_date" && <p className="mt-2 flex items-center gap-2 text-green-700 dark:text-green-400"><CheckCircle2 size={16} aria-hidden />Está utilizando la última versión.</p>}
                {update?.status === "update_available" && <p className="mt-2 flex flex-wrap items-center gap-2 text-primary"><Info size={16} aria-hidden />Hay una nueva versión disponible: {update.latest}.{update.url && <a className="inline-flex items-center gap-1 underline" href={update.url} target="_blank" rel="noopener noreferrer">Ver la versión<ExternalLink size={13} aria-hidden /></a>}</p>}
                {update?.status === "unavailable" && <p className="mt-2 flex items-center gap-2 text-slate-600 dark:text-slate-300"><WifiOff size={16} aria-hidden />No fue posible comprobar actualizaciones.</p>}
              </div>
              <p className="mt-2 text-xs text-slate-500">La comprobación es manual, no descarga ni instala nada y no envía datos del laboratorio.</p>
            </section>
            <section>
              <button type="button" className="flex w-full items-center gap-1 text-sm font-medium focus:outline-none focus-visible:ring-2 focus-visible:ring-primary" aria-expanded={tech} aria-controls="about-tech" onClick={() => setTech(!tech)}>
                {tech ? <ChevronDown size={16} aria-hidden /> : <ChevronRight size={16} aria-hidden />}Información técnica
              </button>
              {tech && (
                <div id="about-tech" className="mt-2 rounded-lg bg-slate-50 p-3 dark:bg-slate-900">
                  <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-sm">
                    {rows.map(([k, v]) => <div key={k} className="contents"><dt className="text-slate-500">{k}</dt><dd className="font-mono">{v}</dd></div>)}
                  </dl>
                  <div className="mt-3 flex items-center gap-3"><Button variant="secondary" onClick={copy}><Copy size={15} aria-hidden />Copiar información técnica</Button><span role="status" className="text-xs text-green-700 dark:text-green-400">{copied ? "Copiada al portapapeles." : ""}</span></div>
                </div>)}
            </section>
            <footer className="border-t border-slate-200 pt-4 text-center text-xs text-slate-500 dark:border-slate-800">
              <p>{d.footer[0]}</p>
              <p>© {year(d.copyright.since)} {d.copyright.holder}</p>
              <p className="mt-1">{d.footer[1]}</p>
            </footer>
          </div>
        )}
      </div>
    </div>
  );
}

/** Pie de la barra lateral: acceso «Acerca de» y versión instalada. Visible para todo usuario autenticado. */
export function AboutEntry({ open, navy }: { open: boolean; navy: boolean }) {
  const about = useAbout();
  const [show, setShow] = useState(false);
  const cls = navy ? "nav-link" : "text-slate-700 hover:bg-slate-100 dark:text-slate-300 dark:hover:bg-slate-800";
  return (
    <div className="p-2">
      <button type="button" onClick={() => setShow(true)} title="Acerca de" className={`flex w-full items-center gap-2.5 rounded-md px-2.5 py-2 text-left text-sm ${cls}`}>
        <Info size={17} className="shrink-0" aria-hidden />{open ? <span className="truncate">Acerca de</span> : <span className="sr-only">Acerca de</span>}
      </button>
      {open && about.data && (
        <button type="button" onClick={() => setShow(true)} data-testid="sidebar-version" className={`mt-1 block w-full truncate rounded px-2.5 py-1 text-left text-[11px] ${navy ? "text-white/55 hover:text-white" : "text-slate-400 hover:text-slate-600 dark:hover:text-slate-200"}`} aria-label={`${about.data.software} versión ${about.data.version}. Abrir «Acerca de»`}>
          {about.data.software} · v{about.data.version}
        </button>)}
      {show && <AboutDialog onClose={() => setShow(false)} />}
    </div>
  );
}
