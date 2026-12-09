import { useQuery } from "@tanstack/react-query";
import { Info } from "lucide-react";
import { ReactNode, useState } from "react";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api, downloadCsv, fmtDate, fmtMoney, fmtQty } from "../api";
import { useFilters, useOptions } from "../hooks";
import { Button, DataTable, ErrorNote, PageHeader, StateBadge } from "../ui";

const axis = { tick: { fill: "var(--chart-ink)", fontSize: 12 }, axisLine: { stroke: "var(--chart-grid)" }, tickLine: false as const };
const tip = { contentStyle: { borderRadius: 8, border: "1px solid var(--chart-grid)", fontSize: 12, color: "#191919" } };
const MONTHS = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"];
const periodLabel = (iso: string, group: string) => (group === "month" ? `${MONTHS[Number(iso.slice(5, 7)) - 1]} ${iso.slice(2, 4)}` : `${iso.slice(8, 10)}-${iso.slice(5, 7)}`);

function Formula({ text }: { text: string }) {
  return <p className="mt-2 flex gap-1.5 text-xs text-slate-500"><Info size={13} className="mt-0.5 shrink-0" />{text}</p>;
}
function Card({ title, children, formula }: { title: string; children: ReactNode; formula?: string }) {
  return <section className="card p-4"><h2 className="mb-2 text-sm font-semibold">{title}</h2>{children}{formula && <Formula text={formula} />}</section>;
}
function Ranked({ rows, label }: { rows: any[]; label: string }) {
  const max = Math.max(...rows.map((r) => Number(r.quantity)), 1);
  if (!rows.length) return <p className="text-sm text-slate-500">Sin datos en el período.</p>;
  return (
    <ul className="space-y-1.5 text-sm">
      {rows.slice(0, 8).map((r) => (
        <li key={r[label]} className="grid grid-cols-[minmax(0,10rem)_1fr_auto] items-center gap-2">
          <span className="truncate" title={r[label]}>{r[label]}</span>
          <span className="h-2 rounded bg-slate-100 dark:bg-slate-800"><span className="block h-2 rounded" style={{ width: `${(100 * Number(r.quantity)) / max}%`, background: "var(--series-1)" }} /></span>
          <span className="tabular-nums">{fmtQty(r.quantity)}</span>
        </li>
      ))}
    </ul>
  );
}

export default function Stats() {
  const [f, setF] = useFilters("stats", { tab: "consumo", section: "", category: "", date_from: "", date_to: "", group: "month" });
  const sections = useOptions("sections");
  const categories = useOptions("categories");
  const { tab, ...params } = f;
  const stats = useQuery({ queryKey: ["stats", params], queryFn: () => api("/stats/", { params }), enabled: tab !== "prediccion" });
  const forecast = useQuery({ queryKey: ["forecast", f.section, f.category], queryFn: () => api("/forecast/", { params: { section: f.section, category: f.category } }), enabled: tab === "prediccion" });
  const [detail, setDetail] = useState<number | null>(null);
  const d = stats.data;
  const series = (d?.series ?? []).map((s: any) => ({ ...s, label: periodLabel(s.period, d.group), quantity: Number(s.quantity) }));
  const exportProducts = () => downloadCsv("estadisticas-productos.csv", [
    ["Código", "Producto", "Consumo", "Promedio diario", "Stock", "Rotación", "Cobertura (días)", "ABC", "XYZ", "CV"],
    ...d.products.map((p: any) => [p.internal_code, p.name, p.consumption, p.daily_average, p.stock, p.turnover, p.coverage_days, p.abc, p.xyz, p.cv]),
  ]);
  const exportForecast = () => downloadCsv("prediccion-reposicion.csv", [
    ["Código", "Producto", "Consumo diario", "Stock utilizable", "Pendiente", "Cobertura (días)", "Agotamiento", "Proveedor preferente", "Tiempo de reposición", "Pedir antes de", "Cantidad recomendada", "Riesgo vencimiento", "Confiabilidad", "Explicación"],
    ...forecast.data.items.map((p: any) => [p.internal_code, p.name, p.daily_average, p.stock, p.on_order, p.coverage_days, fmtDate(p.depletion_date), p.supplier ?? "", p.lead_time_label, fmtDate(p.order_by_date), p.recommended_quantity, p.expiry_risk_quantity, p.reliability, p.explanation]),
  ]);

  return (
    <div>
      <PageHeader title="Estadísticas" subtitle="Consumo, rotación, clasificación ABC/XYZ y sugerencias de reposición. Cada indicador indica cómo se calcula.">
        {tab !== "prediccion" && d && <Button variant="secondary" onClick={exportProducts}>Exportar datos</Button>}
        {tab === "prediccion" && forecast.data && <Button variant="secondary" onClick={exportForecast}>Exportar datos</Button>}
      </PageHeader>
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <div className="flex rounded-md border border-slate-300 p-0.5 dark:border-slate-700" role="tablist">
          {[["consumo", "Consumo"], ["productos", "Productos (ABC/XYZ)"], ["prediccion", "Predicción y reposición"]].map(([k, label]) => (
            <button key={k} role="tab" aria-selected={tab === k} onClick={() => setF({ tab: k })} className={`rounded px-3 py-1.5 text-sm ${tab === k ? "bg-primary text-white" : "hover:bg-slate-100 dark:hover:bg-slate-800"}`}>{label}</button>
          ))}
        </div>
        <select className="input w-auto" value={f.section} onChange={(e) => setF({ section: e.target.value })} aria-label="Sección"><option value="">Todas las secciones</option>{sections.map((s: any) => <option key={s.id} value={s.id}>{s.name}</option>)}</select>
        <select className="input w-auto" value={f.category} onChange={(e) => setF({ category: e.target.value })} aria-label="Categoría"><option value="">Todas las categorías</option>{categories.map((c: any) => <option key={c.id} value={c.id}>{c.full_name}</option>)}</select>
        {tab !== "prediccion" && (<>
          <label className="flex items-center gap-1 text-sm">Desde <input type="date" className="input w-auto" value={f.date_from} onChange={(e) => setF({ date_from: e.target.value })} /></label>
          <label className="flex items-center gap-1 text-sm">Hasta <input type="date" className="input w-auto" value={f.date_to} onChange={(e) => setF({ date_to: e.target.value })} /></label>
        </>)}
      </div>
      {(stats.isError || forecast.isError) && <ErrorNote>{((stats.error || forecast.error) as Error).message}</ErrorNote>}

      {tab === "consumo" && d && (
        <div className="space-y-4">
          <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
            {[["Consumo del período", fmtQty(d.total_consumption)], ["Promedio diario", fmtQty(Number(d.total_consumption) / d.days)], ["Días analizados", d.days], ["Movimientos que agotaron un lote", d.stockout_events]].map(([k, v]) => (
              <div key={k} className="card p-4"><div className="text-xs font-medium uppercase tracking-wide text-slate-500">{k}</div><div className="mt-2 text-2xl font-semibold tabular-nums">{v}</div></div>
            ))}
          </div>
          <Card title="Consumo en el tiempo" formula={d.formulas.consumo}>
            <div className="mb-2 flex gap-1 text-xs">{[["day", "Diario"], ["week", "Semanal"], ["month", "Mensual"]].map(([k, l]) => <button key={k} onClick={() => setF({ group: k })} className={`rounded px-2 py-1 ${f.group === k ? "bg-slate-200 font-medium dark:bg-slate-700" : "hover:bg-slate-100 dark:hover:bg-slate-800"}`}>{l}</button>)}</div>
            {series.length ? (
              <div className="h-64"><ResponsiveContainer>
                <BarChart data={series} barCategoryGap="25%">
                  <CartesianGrid vertical={false} stroke="var(--chart-grid)" />
                  <XAxis dataKey="label" {...axis} /><YAxis {...axis} axisLine={false} width={44} />
                  <Tooltip cursor={{ fill: "var(--chart-grid)", opacity: 0.4 }} {...tip} formatter={(v: any) => [fmtQty(v), "Consumo"]} />
                  <Bar dataKey="quantity" fill="var(--series-1)" radius={[4, 4, 0, 0]} maxBarSize={28} />
                </BarChart>
              </ResponsiveContainer></div>
            ) : <p className="py-8 text-center text-sm text-slate-500">Sin consumos en el período.</p>}
          </Card>
          <div className="grid gap-4 lg:grid-cols-2">
            <Card title="Consumo por sección"><Ranked rows={d.by_section} label="section" /></Card>
            <Card title="Consumo por categoría"><Ranked rows={d.by_category} label="category" /></Card>
            <Card title="Consumo por usuario"><Ranked rows={d.by_user} label="user" /></Card>
            <Card title="Consumo por motivo"><Ranked rows={d.by_reason} label="reason" /></Card>
            {d.by_equipment?.length > 0 && <Card title="Consumo por equipo o metodología"><Ranked rows={d.by_equipment} label="equipment" /></Card>}
            <Card title="Pérdidas (bajas de inventario)" formula={d.formulas.perdidas}>
              <Ranked rows={d.losses} label="reason" />
              {d.loss_value && Object.keys(d.loss_value).length > 0 && <p className="mt-2 text-sm">Valor: {Object.entries(d.loss_value).map(([c, v]) => fmtMoney(v, c)).join(" · ")}</p>}
            </Card>
          </div>
        </div>
      )}

      {tab === "productos" && d && (
        <div className="space-y-3">
          <DataTable rows={d.products} rowKey={(p: any) => p.product} empty="Sin productos con stock o consumo en el período." columns={[
            { header: "Producto", cell: (p: any) => <div><div className="font-medium">{p.name}</div><div className="font-mono text-xs text-slate-500">{p.internal_code}</div></div> },
            { header: "Consumo", className: "text-right", cell: (p: any) => <span className="tabular-nums">{fmtQty(p.consumption)}</span> },
            { header: "Prom. diario", className: "text-right", cell: (p: any) => <span className="tabular-nums">{fmtQty(p.daily_average)}</span> },
            { header: "Stock", className: "text-right", cell: (p: any) => <span className="tabular-nums">{fmtQty(p.stock)}</span> },
            { header: "Rotación", className: "text-right", cell: (p: any) => (p.turnover === null ? "—" : fmtQty(p.turnover)) },
            { header: "Cobertura", className: "text-right", cell: (p: any) => (p.coverage_days === null ? "Sin consumo" : `${p.coverage_days} días`) },
            ...(d.products[0]?.consumption_value !== undefined ? [{ header: "Valor consumido", className: "text-right", cell: (p: any) => fmtQty(p.consumption_value) }] : []),
            { header: "ABC", cell: (p: any) => <StateBadge state={p.abc === "A" ? "approved" : p.abc === "B" ? "pending" : "inactive"} label={p.abc} /> },
            { header: "XYZ", cell: (p: any) => <StateBadge state={p.xyz === "X" ? "approved" : p.xyz === "Y" ? "warning" : "inactive"} label={`${p.xyz}${p.cv !== null ? ` · CV ${fmtQty(p.cv)}` : ""}`} /> },
          ]} />
          {["rotacion", "cobertura_dias", "abc", "xyz"].map((k) => <Formula key={k} text={`${k.replace("_", " ")}: ${d.formulas[k]}`} />)}
        </div>
      )}

      {tab === "prediccion" && forecast.data && (
        <div className="space-y-3">
          <p className="text-sm text-slate-600 dark:text-slate-400">Estimaciones basadas en los últimos {forecast.data.history_days} días. Son sugerencias: ninguna compra se genera sin autorización.</p>
          <DataTable rows={forecast.data.items} rowKey={(p: any) => p.product} empty="Sin productos con stock o consumo." columns={[
            { header: "Producto", cell: (p: any) => <button className="text-left" onClick={() => setDetail(detail === p.product ? null : p.product)}><div className="font-medium text-primary hover:underline">{p.name}</div><div className="font-mono text-xs text-slate-500">{p.internal_code}</div>{detail === p.product && <div className="mt-1 max-w-md whitespace-normal text-xs text-slate-600 dark:text-slate-400">{p.explanation}</div>}</button> },
            { header: "Consumo/día", className: "text-right", cell: (p: any) => fmtQty(p.daily_average) },
            { header: "Stock utilizable", className: "text-right", cell: (p: any) => <span>{fmtQty(p.stock)}{p.on_order > 0 && <span className="block text-xs text-slate-500">+{fmtQty(p.on_order)} por recibir</span>}</span> },
            { header: "Cobertura", className: "text-right", cell: (p: any) => (p.coverage_days === null ? "—" : `${p.coverage_days} días`) },
            { header: "Agotamiento", cell: (p: any) => fmtDate(p.depletion_date) },
            { header: "Reposición", cell: (p: any) => <span title={p.supplier ? `Proveedor preferente: ${p.supplier}` : "Sin proveedor preferente"} className={p.lead_time_days == null ? "text-slate-500" : ""}>{p.lead_time_label}</span> },
            { header: "Pedir antes de", cell: (p: any) => (p.needs_order ? <b>{fmtDate(p.order_by_date)}</b> : fmtDate(p.order_by_date)) },
            { header: "Cant. recomendada", className: "text-right", cell: (p: any) => (p.recommended_quantity ? <b>{fmtQty(p.recommended_quantity)}</b> : "—") },
            { header: "Alertas", cell: (p: any) => (
              <div className="flex flex-col items-start gap-1">
                {p.needs_order && <StateBadge state="low" label="Requiere reposición" />}
                {p.expiry_risk_quantity >= 0.5 && <StateBadge state="expiring" label={`${fmtQty(p.expiry_risk_quantity)} vencerían sin uso`} />}
                {p.overstock_risk && <StateBadge state="warning" label="Riesgo de sobrestock" />}
                {p.reliability === "limitada" && <StateBadge state="inactive" label="Confiabilidad limitada" />}
              </div>) },
          ]} />
          <p className="text-xs text-slate-500">Haga clic en un producto para ver la explicación del cálculo.</p>
          {["stock_seguridad", "punto_reposicion", "cantidad_recomendada", "riesgo_vencimiento", "confiabilidad"].map((k) => <Formula key={k} text={`${k.replace(/_/g, " ")}: ${forecast.data.formulas[k]}`} />)}
        </div>
      )}
    </div>
  );
}
