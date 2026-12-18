import { useQuery } from "@tanstack/react-query";
import { ArrowRight, Search, Star } from "lucide-react";
import { useEffect, useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { api } from "../api";
import { useAuth } from "../auth";
import { useCounters } from "../components/NotificationBell";
import { EffectiveNavGroup, useNavGroups } from "../custom/nav";
import { Modal, PageHeader } from "../ui";

export const fold = (value: string) => value.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase().trim();
const changed = "labstock:shortcuts";
function useStars() {
  const { me } = useAuth();
  const key = "labstock:favorites:" + me?.id;
  const read = (): string[] => {
    try { const saved = JSON.parse(localStorage.getItem(key) || "[]"); return Array.isArray(saved) ? saved : []; }
    catch { return []; }
  };
  const [stars, setStars] = useState(read);
  useEffect(() => {
    const refresh = () => setStars(read());
    window.addEventListener(changed, refresh);
    return () => window.removeEventListener(changed, refresh);
  }, [key]);
  const toggle = (to: string) => {
    const next = stars.includes(to) ? stars.filter(k => k !== to) : [...stars, to];
    setStars(next);
    try { localStorage.setItem(key, JSON.stringify(next)); window.dispatchEvent(new Event(changed)); }
    catch { /* El navegador puede impedir la persistencia. */ }
  };
  return { stars, toggle };
}

export function QuickFind({ groups }: { groups: EffectiveNavGroup[] }) {
  const { stars, toggle } = useStars();
  const [open, setOpen] = useState(false);
  const [term, setTerm] = useState("");
  const nav = useNavigate();
  const loc = useLocation();
  useEffect(() => { setOpen(false); setTerm(""); }, [loc]);
  useEffect(() => {
    const shortcut = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k" && !document.querySelector('[role="dialog"]')) {
        e.preventDefault(); setOpen(true);
      }
    };
    document.addEventListener("keydown", shortcut);
    return () => document.removeEventListener("keydown", shortcut);
  }, []);
  const pages = groups.flatMap(g => g.items);
  const q = term.trim();
  const params = encodeURIComponent(q);
  const matches = pages.filter(p => fold(p.label).includes(fold(q))).sort((a, b) =>
    Number(stars.includes(b.to)) - Number(stars.includes(a.to)));
  const lookups = [
    { path: "/inventario", text: "Producto, código o lote", field: "search" },
    { path: "/muestras/buscar", text: "Muestra o código LIS", field: "code" },
    { path: "/muestras/racks", text: "Rack", field: "q" },
    { path: "/equipos", text: "Equipo o serie", field: "search" },
    { path: "/ordenes", text: "Orden de compra o proveedor", field: "search" },
  ].filter(t => q && pages.some(p => p.to === t.path));
  return <>
    <button title="Buscar (Ctrl + K)" aria-label="Buscar en BK-LabStock" className="flex items-center gap-2 rounded border px-2 py-1 text-xs" onClick={() => setOpen(true)}>
      <Search size={15}/><span className="hidden md:inline">Buscar · Ctrl K</span>
    </button>
    {open && <Modal title="Buscar en BK-LabStock" onClose={() => { setOpen(false); setTerm(""); }}>
      <input autoFocus className="input" aria-label="Nombre de módulo o código" value={term} onChange={e => setTerm(e.target.value)}
        placeholder="Escriba una pantalla o escanee un código" onKeyDown={e => {
          if (e.key === "Enter" && q) {
            const t = lookups[0]; const target = matches[0]?.to ?? (t && t.path + "?" + t.field + "=" + params);
            if (target) nav(target);
          }
        }} />
      <div className="mt-3 max-h-[55vh] overflow-auto">
        {lookups.map(t => <Link className="block truncate rounded p-2 text-sm text-primary hover:underline" key={t.path} to={t.path + "?" + t.field + "=" + params}>{t.text} · {q}</Link>)}
        {matches.map(p => <div className="flex items-center gap-2 border-b py-1 dark:border-slate-700" key={p.to}>
          <Link to={p.to} className="flex flex-1 items-center gap-2 py-1 text-sm hover:text-primary"><p.icon size={15}/> {p.label}</Link>
          <button className="p-2" aria-label={"Favorito " + p.label} aria-pressed={stars.includes(p.to)} onClick={() => toggle(p.to)}>
            <Star size={16} className={stars.includes(p.to) ? "fill-amber-400 text-amber-500" : "text-slate-400"}/>
          </button>
        </div>)}
        {!matches.length && !lookups.length && <p>No se encontraron coincidencias.</p>}
      </div>
    </Modal>}
  </>;
}

type Totals = { unavailable_products: Product[]; low_stock: Product[]; out_of_stock: number; below_min: number; quarantine_lots: number; expired_lots: number };
type Product = { id: number; internal_code: string; name: string };
export default function Operations() {
  const pages = useNavGroups().flatMap(g => g.items);
  const visible = (to: string) => pages.some(p => p.to === to);
  const { stars } = useStars();
  const query = { refetchInterval: 60_000, refetchOnWindowFocus: true };
  const dash = useQuery({ ...query, queryKey: ["dashboard", "operations"], queryFn: () => api<Totals>("/dashboard/?details=1"), enabled: visible("/") });
  const samples = useQuery({ ...query, queryKey: ["samples-dashboard", "operations"], queryFn: () => api<{withdrawn: number; overdue: number}>("/samples/dashboard/"), enabled: visible("/muestras") });
  const temperatures = useQuery({ ...query, queryKey: ["temperatures", "open"], queryFn: () => api<{count: number}>("/temperatures/?open=1&page_size=1"), enabled: visible("/temperaturas") });
  const maintenance = useQuery({ ...query, queryKey: ["instruments", "due"], queryFn: () => api<{count: number}>("/instruments/?due=1&page_size=1"), enabled: visible("/equipos") });
  const orders = useQuery({ ...query, queryKey: ["purchase-orders", "late"], queryFn: () => api<{count: number}>("/purchase-orders/?late=1&page_size=1"), enabled: visible("/ordenes") });
  const inbox = useCounters(visible("/solicitudes-por-aprobar"));
  const rows: [string, string, number | undefined, boolean][] = [
    ["/inventario?state=expired", "Lotes vencidos con existencias", dash.data?.expired_lots, true],
    ["/inventario?state=unreleased", "Lotes por liberar", dash.data?.quarantine_lots, false],
    ["/muestras/retiros", "Muestras por devolver", samples.data?.withdrawn, false],
    ["/muestras/descarte", "Conservación vencida", samples.data?.overdue, false],
    ["/temperaturas?open=1", "Desviaciones de temperatura pendientes", temperatures.data?.count, true],
    ["/equipos?due=1", "Mantenciones y calibraciones vencidas o a 30 días", maintenance.data?.count, false],
    ["/ordenes?late=1", "Órdenes atrasadas", orders.data?.count, true],
    ["/solicitudes-por-aprobar", "Solicitudes por aprobar", inbox.data?.to_approve, false],
  ];
  const favorites = pages.filter(p => stars.includes(p.to));
  return <div className="max-w-5xl">
    <PageHeader title="Centro de operaciones" subtitle="Pendientes de sus módulos autorizados. Actualización cada minuto."/>
    <div className="mb-5 flex flex-wrap items-center gap-2">
      <Star size={16} className="text-amber-500"/>
      {favorites.length ? favorites.map(p => <Link key={p.to} to={p.to} className="card px-3 py-2 text-sm hover:text-primary">{p.label}</Link>) :
        <span className="text-sm text-slate-500">Abra Ctrl + K y marque las estrellas para crear accesos rápidos.</span>}
    </div>
    {[dash, samples, orders, inbox, maintenance, temperatures].some(q => q.isError) && <p role="alert">Hay indicadores pendientes de actualización.</p>}
    <div className="card divide-y dark:divide-slate-700">
      {visible("/inventario") && (["unavailable_products", "low_stock"] as const).map(key =>
        <details key={key} className="p-4">
          <summary className="cursor-pointer">
            <span className="mx-2 inline-block min-w-9 rounded bg-slate-100 px-2 text-center font-semibold text-slate-800">{dash.data?.[key]?.length ?? "—"}</span>
            {key === "low_stock" ? "Productos bajo el mínimo" : "Productos sin stock utilizable"}
          </summary>
          <div className="mt-2 max-h-60 overflow-auto">{dash.data?.[key]?.map(p =>
            <Link className="block py-1 text-sm text-primary hover:underline" to={"/inventario?search=" + encodeURIComponent(p.internal_code)} key={p.id}>{p.internal_code} · {p.name}</Link>)}</div>
        </details>)}
      {rows.filter(([to]) => visible(to.split("?")[0])).map(([to, label, n, priority]) =>
        <Link key={label} to={to} className="flex items-center gap-4 p-4 hover:bg-slate-50 dark:hover:bg-slate-800">
          <span className={"w-14 rounded-md py-1 text-center font-semibold tabular-nums " + (!n ? "bg-slate-100 text-slate-600" : priority ? "bg-red-100 text-red-800" : "bg-amber-100 text-amber-800")}>{n ?? "—"}</span>
          <span className="flex-1">{label}</span><ArrowRight size={16}/>
        </Link>)}
    </div>
  </div>;
}
