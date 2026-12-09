import { useQuery } from "@tanstack/react-query";
import { AlertTriangle, ArrowDown, ArrowUp, Flame, Minus } from "lucide-react";
import { ReactNode } from "react";
import { Link } from "react-router-dom";
import { api, fmtDateTime, fmtMoney, fmtQty } from "../../api";
import { useOptions } from "../../hooks";
import { Column } from "../../ui";

export interface Meta {
  statuses: { value: string; label: string; color: string }[];
  priorities: { value: string; label: string }[];
  rejection_reasons: { id: number; label: string; requires_notes: boolean }[];
  allow_partial_approval: boolean;
  dashboard: { overdue_hours: number; widgets: string[] };
}

export function useMeta() {
  return useQuery({ queryKey: ["purchase-meta"], queryFn: () => api<Meta>("/purchase-requests/meta/"), staleTime: 60_000 }).data;
}

/** Color de cada estado (mismo mapa que el backend, con clases de Tailwind explícitas). */
const COLORS: Record<string, string> = {
  slate: "bg-slate-200 text-slate-700 dark:bg-slate-800 dark:text-slate-300",
  amber: "bg-amber-100 text-amber-800 dark:bg-amber-950 dark:text-amber-300",
  blue: "bg-blue-100 text-blue-800 dark:bg-blue-950 dark:text-blue-300",
  orange: "bg-orange-100 text-orange-800 dark:bg-orange-950 dark:text-orange-300",
  green: "bg-green-100 text-green-800 dark:bg-green-950 dark:text-green-300",
  lime: "bg-lime-100 text-lime-800 dark:bg-lime-950 dark:text-lime-300",
  red: "bg-red-100 text-red-800 dark:bg-red-950 dark:text-red-300",
  indigo: "bg-indigo-100 text-indigo-800 dark:bg-indigo-950 dark:text-indigo-300",
  violet: "bg-violet-100 text-violet-800 dark:bg-violet-950 dark:text-violet-300",
  cyan: "bg-cyan-100 text-cyan-800 dark:bg-cyan-950 dark:text-cyan-300",
  teal: "bg-teal-100 text-teal-800 dark:bg-teal-950 dark:text-teal-300",
  emerald: "bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-300",
  zinc: "bg-zinc-200 text-zinc-600 dark:bg-zinc-800 dark:text-zinc-400",
};

export function StatusPill({ color, label }: { color: string; label: string }) {
  return <span className={`inline-flex items-center gap-1 whitespace-nowrap rounded-full px-2 py-0.5 text-xs font-medium ${COLORS[color] ?? COLORS.slate}`}><span className="h-1.5 w-1.5 rounded-full bg-current" aria-hidden />{label}</span>;
}

const PRIORITY: Record<string, [any, string]> = {
  low: [ArrowDown, "text-slate-500"], normal: [Minus, "text-slate-600"], high: [ArrowUp, "text-orange-600"], urgent: [Flame, "text-red-600"],
};
export function PriorityBadge({ value, label }: { value: string; label: string }) {
  const [Icon, cls] = PRIORITY[value] ?? PRIORITY.normal;
  return <span className={`inline-flex items-center gap-1 whitespace-nowrap text-xs font-medium ${cls}`}><Icon size={13} aria-hidden />{label}</span>;
}

export function waitLabel(h: number | null | undefined) {
  if (h === null || h === undefined) return "—";
  if (h < 1) return "menos de 1 h";
  if (h < 48) return `${Math.round(h)} h`;
  return `${Math.floor(h / 24)} d ${Math.round(h % 24)} h`;
}

export function Wait({ hours, limit }: { hours: number | null; limit?: number }) {
  const late = limit !== undefined && hours !== null && hours >= limit;
  return <span className={`inline-flex items-center gap-1 text-xs ${late ? "font-semibold text-red-600" : "text-slate-600 dark:text-slate-400"}`}>{late && <AlertTriangle size={12} aria-hidden />}{waitLabel(hours)}</span>;
}

export const numberLink = (r: any) => <Link to={`/solicitudes/${r.id}`} className="font-mono text-primary hover:underline">{r.number}</Link>;

export function requestColumns(opts: { prices?: boolean; wait?: boolean; limit?: number; requester?: boolean; actions?: (r: any) => ReactNode } = {}): Column<any>[] {
  const cols: Column<any>[] = [
    { header: "N.º", cell: numberLink },
    { header: "Fecha", cell: (r) => fmtDateTime(r.submitted_at || r.created_at) },
  ];
  if (opts.requester !== false) cols.push({ header: "Solicitante", cell: (r) => r.requested_by_name });
  cols.push(
    { header: "Sección", cell: (r) => r.section_name },
    { header: "Productos", className: "text-right", cell: (r) => <span title={r.items.map((i: any) => `${i.name} × ${fmtQty(i.quantity)}`).join("\n")}>{r.item_count}</span> },
  );
  if (opts.prices !== false) cols.push({ header: "Importe estimado", className: "text-right", cell: (r) => fmtMoney(r.total_estimated, r.currency) });
  cols.push({ header: "Prioridad", cell: (r) => <PriorityBadge value={r.priority} label={r.priority_label} /> });
  if (opts.wait) cols.push({ header: "Tiempo de espera", cell: (r) => <Wait hours={r.waiting_hours} limit={opts.limit} /> });
  cols.push({ header: "Estado", cell: (r) => <StatusPill color={r.color} label={r.status_label} /> });
  if (opts.actions) cols.push({ header: "Acciones", cell: opts.actions });
  return cols;
}

/** Filtros comunes de las bandejas (sección, solicitante, fechas, prioridad, proveedor, estado y monto). */
export function RequestFilters({ f, setF, meta, fields }: { f: Record<string, string>; setF: (p: any) => void; meta?: Meta; fields: string[] }) {
  const sections = useOptions("sections", { is_active: true });
  const suppliers = useOptions("suppliers", { is_active: true }, fields.includes("supplier"));
  const people = useQuery({ queryKey: ["purchase-requesters"], queryFn: () => api<any>("/purchase-requests/", { params: { page_size: 500 } }), enabled: fields.includes("requested_by"), staleTime: 60_000 });
  const requesters = Array.from(new Map((people.data?.results ?? []).map((r: any) => [r.requested_by, r.requested_by_name])).entries());
  return (
    <div className="mb-3 flex flex-wrap items-end gap-2">
      <input className="input max-w-[14rem]" placeholder="N.º, producto o justificación" value={f.search} onChange={(e) => setF({ search: e.target.value })} aria-label="Buscar" />
      {fields.includes("section") && <select className="input w-auto" value={f.section} onChange={(e) => setF({ section: e.target.value })} aria-label="Sección"><option value="">Todas las secciones</option>{sections.map((s: any) => <option key={s.id} value={s.id}>{s.name}</option>)}</select>}
      {fields.includes("requested_by") && <select className="input w-auto" value={f.requested_by} onChange={(e) => setF({ requested_by: e.target.value })} aria-label="Solicitante"><option value="">Todos los solicitantes</option>{requesters.map(([id, name]) => <option key={String(id)} value={String(id)}>{String(name)}</option>)}</select>}
      {fields.includes("priority") && <select className="input w-auto" value={f.priority} onChange={(e) => setF({ priority: e.target.value })} aria-label="Prioridad"><option value="">Toda prioridad</option>{meta?.priorities.map((p) => <option key={p.value} value={p.value}>{p.label}</option>)}</select>}
      {fields.includes("supplier") && <select className="input w-auto max-w-[12rem]" value={f.supplier} onChange={(e) => setF({ supplier: e.target.value })} aria-label="Proveedor"><option value="">Todo proveedor</option>{suppliers.map((s: any) => <option key={s.id} value={s.id}>{s.trade_name || s.legal_name}</option>)}</select>}
      {fields.includes("status") && <select className="input w-auto" value={f.status} onChange={(e) => setF({ status: e.target.value })} aria-label="Estado"><option value="">Todos los estados</option>{meta?.statuses.map((s) => <option key={s.value} value={s.value}>{s.label}</option>)}</select>}
      {fields.includes("date") && <>
        <label className="text-xs text-slate-500">Desde<input type="date" className="input" value={f.date_from} onChange={(e) => setF({ date_from: e.target.value })} /></label>
        <label className="text-xs text-slate-500">Hasta<input type="date" className="input" value={f.date_to} onChange={(e) => setF({ date_to: e.target.value })} /></label>
      </>}
      {fields.includes("amount") && <>
        <input type="number" min="0" className="input w-32" placeholder="Monto desde" value={f.min_amount} onChange={(e) => setF({ min_amount: e.target.value })} aria-label="Monto desde" />
        <input type="number" min="0" className="input w-32" placeholder="Monto hasta" value={f.max_amount} onChange={(e) => setF({ max_amount: e.target.value })} aria-label="Monto hasta" />
      </>}
    </div>
  );
}

export const FILTER_DEFAULTS = { search: "", section: "", requested_by: "", priority: "", supplier: "", status: "", date_from: "", date_to: "", min_amount: "", max_amount: "", page: "1" };

export function Tabs({ tabs, value, onChange }: { tabs: { key: string; label: string; count?: number }[]; value: string; onChange: (k: string) => void }) {
  return (
    <div className="mb-3 flex flex-wrap gap-1 border-b border-slate-200 dark:border-slate-800" role="tablist">
      {tabs.map((t) => (
        <button key={t.key} role="tab" aria-selected={value === t.key} onClick={() => onChange(t.key)}
          className={`-mb-px border-b-2 px-3 py-2 text-sm ${value === t.key ? "border-primary font-medium text-primary" : "border-transparent text-slate-600 hover:text-slate-900 dark:text-slate-400"}`}>
          {t.label}{t.count ? <span className="ml-1.5 rounded-full bg-red-600 px-1.5 text-[11px] font-semibold text-white">{t.count}</span> : null}
        </button>
      ))}
    </div>
  );
}
