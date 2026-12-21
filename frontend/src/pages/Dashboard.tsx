import { useQuery } from "@tanstack/react-query";
import { AlertTriangle, ArrowDownToLine, ArrowUpFromLine, Boxes, Clock, FlaskConical, PackageX, ShieldAlert, Wallet, XCircle } from "lucide-react";
import { ReactNode } from "react";
import { Link } from "react-router-dom";
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api, fmtDate, fmtMoney, fmtQty } from "../api";
import { useFilters, useOptions } from "../hooks";
import { ErrorNote, PageHeader } from "../ui";
import { useAuth } from "../auth";
import { PriorityBadge, Wait } from "./purchasing/common";
import { PhysicalFilters } from "./organization/common";

const MONTHS = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"];
const monthLabel = (m: string) => `${MONTHS[Number(m.slice(5)) - 1]} ${m.slice(2, 4)}`;

function Kpi({ label, value, icon, tone = "slate", to }: { label: string; value: ReactNode; icon: ReactNode; tone?: "slate" | "red" | "orange" | "blue" | "green"; to?: string }) {
  const tones = { slate: "text-slate-500", red: "text-red-600", orange: "text-orange-600", blue: "text-blue-600", green: "text-green-600" };
  const body = (
    <div className="card h-full p-4">
      <div className={`flex items-center gap-2 text-xs font-medium uppercase tracking-wide ${tones[tone]}`}>{icon}{label}</div>
      <div className="mt-2 text-2xl font-semibold tabular-nums">{value}</div>
    </div>
  );
  return to ? <Link to={to} className="block transition hover:opacity-80">{body}</Link> : body;
}

const tooltipStyle = { contentStyle: { background: "var(--tw-bg, #fff)", borderRadius: 8, border: "1px solid var(--chart-grid)", fontSize: 12, color: "#191919" } };
const axis = { tick: { fill: "var(--chart-ink)", fontSize: 12 }, axisLine: { stroke: "var(--chart-grid)" }, tickLine: false as const };

export default function Dashboard() {
  // Los filtros viven en la URL y en el navegador: la actualización automática (cada 60 s) reutiliza los mismos
  // parámetros, de modo que la selección se conserva.
  const [f, setF] = useFilters("dashboard", { section: "", category: "", brand: "", temperature: "", site: "", building: "", floor: "", unit: "", compartment: "", usage_mode: "" });
  const { can } = useAuth();
  const brands = useOptions("brands", {}, can("suppliers.view"));
  const temps = useQuery({ queryKey: ["option-lists", "temperaturas_almacenamiento"], queryFn: () => api("/option-lists/temperaturas_almacenamiento/").catch(() => null) });
  const filtered = Object.values(f).some(Boolean);
  const sections = useOptions("sections");
  const categories = useOptions("categories");
  const q = useQuery({ queryKey: ["dashboard", f], queryFn: () => api("/dashboard/", { params: f }), refetchInterval: 60_000, placeholderData: (prev: any) => prev });
  const d = q.data;
  const monthly = (d?.monthly ?? []).map((m: any) => ({ ...m, label: monthLabel(m.month), in: Number(m.in), out: Number(m.out) }));
  const bySection = (d?.by_section ?? []).map((s: any) => ({ ...s, out: Number(s.out) }));

  return (
    <div>
      <ApproverPanel />
      <PageHeader title="Dashboard" subtitle="Indicadores calculados en tiempo real sobre el inventario registrado.">
        <select className="input w-auto" value={f.section} onChange={(e) => setF({ section: e.target.value })} aria-label="Sección">
          <option value="">Todas las secciones</option>
          {sections.map((s: any) => <option key={s.id} value={s.id}>{s.name}</option>)}
        </select>
        <select className="input w-auto" value={f.category} onChange={(e) => setF({ category: e.target.value })} aria-label="Categoría">
          <option value="">Todas las categorías</option>
          {categories.map((c: any) => <option key={c.id} value={c.id}>{c.full_name}</option>)}
        </select>
      </PageHeader>
      <div className="mb-3 flex flex-wrap items-center gap-2" aria-label="Filtros de ubicación física" data-testid="dashboard-filters">
        {can("organization.view") && <PhysicalFilters values={f} set={setF} />}
        {brands.length > 0 && <select className="input w-auto max-w-[15rem]" value={f.brand} onChange={(e) => setF({ brand: e.target.value })} aria-label="Marca">
          <option value="">Todas las marcas</option>
          {brands.map((b: any) => <option key={b.id} value={b.id}>{b.name}</option>)}
        </select>}
        {(temps.data?.items ?? []).length > 0 && <select className="input w-auto max-w-[15rem]" value={f.temperature} onChange={(e) => setF({ temperature: e.target.value })} aria-label="Temperatura de almacenamiento">
          <option value="">Cualquier temperatura</option>
          {temps.data.items.filter((t: any) => t.is_active).map((t: any) => <option key={t.id} value={t.id}>{t.label}</option>)}
        </select>}
        {filtered && <button type="button" className="text-sm text-primary hover:underline" onClick={() => setF({ section: "", category: "", brand: "", temperature: "", site: "", building: "", floor: "", unit: "", compartment: "", usage_mode: "" })}>Quitar filtros</button>}
      </div>
      {d && filtered && <p className="mb-3 text-xs text-slate-500" role="status">Indicadores filtrados. El stock compartido se cuenta una sola vez: {d.stock_lines} existencia(s), {d.shared_lines} compartida(s) y {d.reserved_lines} reservada(s) a una sección.</p>}
      {q.isError && <ErrorNote>{(q.error as Error).message}</ErrorNote>}
      {d && (
        <div className="space-y-4">
          <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-5">
            <Kpi label="Productos activos" value={d.active_products} icon={<FlaskConical size={14} />} to="/productos" />
            <Kpi label="Unidades disponibles" value={<>{fmtQty(d.available_units ?? d.total_units)}<span className="block text-xs font-normal text-slate-500">{fmtQty(d.total_units)} físicas · {fmtQty(d.blocked_units ?? 0)} bloqueadas</span></>} icon={<Boxes size={14} />} to="/inventario" />
            <Kpi label="Sin stock" value={d.out_of_stock} icon={<PackageX size={14} />} tone={d.out_of_stock ? "red" : "slate"} />
            <Kpi label="Bajo stock mínimo" value={d.below_min} icon={<AlertTriangle size={14} />} tone={d.below_min ? "orange" : "slate"} />
            <Kpi label={`Vencen en ${d.alert_days} días`} value={d.expiring_lots} icon={<Clock size={14} />} tone={d.expiring_lots ? "orange" : "slate"} to="/inventario?state=expiring" />
            <Kpi label="Lotes vencidos con stock" value={d.expired_lots} icon={<XCircle size={14} />} tone={d.expired_lots ? "red" : "slate"} to="/inventario?state=expired" />
            <Kpi label="Lotes sin liberar" value={d.quarantine_lots} icon={<ShieldAlert size={14} />} tone={d.quarantine_lots ? "blue" : "slate"} to="/inventario?state=unreleased" />
            <Kpi label="Ingresos del mes" value={fmtQty(d.month_in)} icon={<ArrowDownToLine size={14} />} />
            <Kpi label="Egresos del mes" value={fmtQty(d.month_out)} icon={<ArrowUpFromLine size={14} />} />
            {d.inventory_value && (
              <Kpi label="Valor del inventario" icon={<Wallet size={14} />} value={
                Object.keys(d.inventory_value).length
                  ? <div className="space-y-0.5 text-base">{Object.entries(d.inventory_value).map(([c, v]) => <div key={c}>{fmtMoney(v, c)} <span className="text-xs font-normal text-slate-500">{c}</span></div>)}</div>
                  : "—"} />
            )}
          </div>

          <div className="grid gap-4 lg:grid-cols-2">
            <section className="card p-4">
              <h2 className="text-sm font-semibold">Ingresos y egresos por mes</h2>
              <p className="mb-2 text-xs text-slate-500">Unidades netas de reversiones, últimos 6 meses.</p>
              <div className="h-64">
                <ResponsiveContainer>
                  <BarChart data={monthly} barGap={2} barCategoryGap="28%">
                    <CartesianGrid vertical={false} stroke="var(--chart-grid)" />
                    <XAxis dataKey="label" {...axis} />
                    <YAxis {...axis} axisLine={false} width={40} allowDecimals={false} />
                    <Tooltip cursor={{ fill: "var(--chart-grid)", opacity: 0.4 }} {...tooltipStyle} formatter={(v: any) => fmtQty(v)} />
                    <Legend iconType="circle" iconSize={8} formatter={(v) => <span style={{ color: "var(--chart-ink)", fontSize: 12 }}>{v}</span>} />
                    <Bar dataKey="in" name="Ingresos" fill="var(--series-1)" radius={[4, 4, 0, 0]} maxBarSize={22} />
                    <Bar dataKey="out" name="Egresos" fill="var(--series-2)" radius={[4, 4, 0, 0]} maxBarSize={22} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
              <details className="mt-2 text-xs text-slate-600 dark:text-slate-400">
                <summary className="cursor-pointer">Ver datos en tabla</summary>
                <table className="mt-2 w-full"><thead><tr><th className="text-left">Mes</th><th className="text-right">Ingresos</th><th className="text-right">Egresos</th></tr></thead>
                  <tbody>{monthly.map((m: any) => <tr key={m.month}><td>{m.label}</td><td className="text-right tabular-nums">{fmtQty(m.in)}</td><td className="text-right tabular-nums">{fmtQty(m.out)}</td></tr>)}</tbody></table>
              </details>
            </section>

            <section className="card p-4">
              <h2 className="text-sm font-semibold">Consumo por sección</h2>
              <p className="mb-2 text-xs text-slate-500">Unidades egresadas por sección consumidora, últimos 6 meses.</p>
              {bySection.length ? (
                <div style={{ height: Math.max(120, bySection.length * 40 + 30) }}>
                  <ResponsiveContainer>
                    <BarChart data={bySection} layout="vertical" margin={{ left: 8, right: 40 }}>
                      <XAxis type="number" hide />
                      <YAxis type="category" dataKey="section" width={150} {...axis} axisLine={false} />
                      <Tooltip cursor={{ fill: "var(--chart-grid)", opacity: 0.4 }} {...tooltipStyle} formatter={(v: any) => [fmtQty(v), "Egresos"]} />
                      <Bar dataKey="out" fill="var(--series-1)" radius={[0, 4, 4, 0]} maxBarSize={18} label={{ position: "right", fill: "var(--chart-ink)", fontSize: 12, formatter: (v: any) => fmtQty(v) }} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              ) : <p className="py-8 text-center text-sm text-slate-500">Aún no hay consumos registrados.</p>}
              {d.top_consumed.length > 0 && (<>
                <h3 className="mt-3 text-xs font-semibold uppercase tracking-wide text-slate-500">Productos con mayor consumo</h3>
                <ul className="mt-1 divide-y divide-slate-100 text-sm dark:divide-slate-800">
                  {d.top_consumed.map((p: any) => <li key={p.product} className="flex justify-between py-1.5"><span className="truncate">{p.product}</span><span className="tabular-nums">{fmtQty(p.out)}</span></li>)}
                </ul>
              </>)}
            </section>
          </div>

          <div className="grid gap-4 lg:grid-cols-2">
            <section className="card p-4">
              <h2 className="mb-2 text-sm font-semibold">Productos bajo stock mínimo</h2>
              {d.low_stock.length ? (
                <ul className="divide-y divide-slate-100 text-sm dark:divide-slate-800">
                  {d.low_stock.map((p: any) => <li key={p.id} className="flex justify-between gap-3 py-1.5"><span className="truncate"><span className="font-mono text-xs text-slate-500">{p.internal_code}</span> {p.name}</span><span className="whitespace-nowrap tabular-nums">{fmtQty(p.stock)} / mín. {fmtQty(p.min_stock)}</span></li>)}
                </ul>
              ) : <p className="text-sm text-slate-500">Ningún producto con stock está bajo su mínimo.</p>}
            </section>
            <section className="card p-4">
              <h2 className="mb-2 text-sm font-semibold">Próximos vencimientos</h2>
              {d.expiring.length ? (
                <ul className="divide-y divide-slate-100 text-sm dark:divide-slate-800">
                  {d.expiring.map((e: any, i: number) => <li key={i} className="flex justify-between gap-3 py-1.5"><span className="truncate">{e.product} · lote {e.lot_number} <span className="text-xs text-slate-500">({e.location})</span></span><span className="whitespace-nowrap tabular-nums">{fmtDate(e.expiry_date)} · {fmtQty(e.quantity)} u.</span></li>)}
                </ul>
              ) : <p className="text-sm text-slate-500">No hay lotes por vencer en los próximos {d.alert_days} días.</p>}
            </section>
          </div>
        </div>
      )}
    </div>
  );
}

/** Panel del aprobador: solicitudes que esperan su decisión. Los indicadores visibles se configuran en
 * «Flujos de aprobación de compras». */
function ApproverPanel() {
  const { can } = useAuth();
  const q = useQuery({ queryKey: ["approver-dashboard"], queryFn: () => api<any>("/approver-dashboard/"), enabled: can("purchasing.approve"), refetchInterval: 60_000 });
  const d = q.data;
  if (!d?.enabled) return null;
  const w = new Set<string>(d.widgets);
  return (
    <section className="mb-6" aria-label="Solicitudes por aprobar">
      <div className="mb-2 flex items-center justify-between"><h2 className="font-semibold">Solicitudes por aprobar</h2><Link to="/solicitudes-por-aprobar" className="text-sm text-primary hover:underline">Ver bandeja</Link></div>
      <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
        {w.has("pending") && <Kpi label="Pendientes" value={d.pending} icon={<Clock size={14} />} tone={d.pending ? "blue" : "slate"} to="/solicitudes-por-aprobar" />}
        {w.has("urgent") && <Kpi label="Urgentes" value={d.urgent} icon={<AlertTriangle size={14} />} tone={d.urgent ? "red" : "slate"} to="/solicitudes-por-aprobar?priority=urgent" />}
        {w.has("overdue") && <Kpi label={`Más de ${d.overdue_hours} h`} value={d.overdue} icon={<XCircle size={14} />} tone={d.overdue ? "orange" : "slate"} />}
        {w.has("amount") && <Kpi label="Monto pendiente" icon={<Wallet size={14} />} value={d.amount_by_currency.length ? <div className="space-y-0.5 text-base">{d.amount_by_currency.map((m: any) => <div key={m.currency}>{fmtMoney(m.amount, m.currency)}</div>)}</div> : "—"} />}
        {w.has("approved_month") && <Kpi label="Aprobadas este mes" value={d.approved_month} icon={<Boxes size={14} />} tone="green" />}
        {w.has("rejected_month") && <Kpi label="Rechazadas este mes" value={d.rejected_month} icon={<PackageX size={14} />} />}
      </div>
      {d.items.length > 0 && (
        <ul className="card mt-3 divide-y divide-slate-100 text-sm dark:divide-slate-800">
          {d.items.map((r: any) => (
            <li key={r.id} className="flex flex-wrap items-center gap-3 px-3 py-2">
              <Link to={`/solicitudes/${r.id}`} className="font-mono text-primary hover:underline">{r.number}</Link>
              <span>{r.section} · {r.requested_by}</span>
              <PriorityBadge value={r.priority} label={r.priority_label} />
              <span className="ml-auto">{fmtMoney(r.total, r.currency)}</span>
              <Wait hours={r.waiting_hours} limit={d.overdue_hours} />
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
