import { useQuery } from "@tanstack/react-query";
import { AlertTriangle, Archive, Clock, Download, Grid3x3, PackageOpen, ScanBarcode, Search, TestTubes } from "lucide-react";
import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api, fmtDateTime, fmtQty } from "../../api";
import { useAuth } from "../../auth";
import { useFilters } from "../../hooks";
import { Button, Field, PageHeader, useToast } from "../../ui";
import { download, useSamplesOptions } from "./common";

function Kpi({ label, value, icon, tone = "slate", to, hint }: { label: string; value: ReactNode; icon: ReactNode; tone?: "slate" | "red" | "orange" | "blue"; to?: string; hint?: string }) {
  const tones = { slate: "", red: "text-red-600 dark:text-red-400", orange: "text-amber-600 dark:text-amber-400", blue: "text-blue-600 dark:text-blue-400" };
  const body = (
    <div className="card h-full p-3">
      <div className="flex items-center gap-1.5 text-xs text-slate-500">{icon}{label}</div>
      <div className={`mt-1 text-2xl font-semibold ${tones[tone]}`}>{value}</div>
      {hint && <div className="text-[11px] text-slate-500">{hint}</div>}
    </div>
  );
  return to ? <Link to={to} className="block hover:opacity-90">{body}</Link> : body;
}

const barColor = (pct: number, t: number[]) => (pct >= (t[2] ?? 95) ? "#dc2626" : pct >= (t[1] ?? 90) ? "#ea580c" : pct >= (t[0] ?? 80) ? "#d97706" : "var(--series-1)");

function OccChart({ data, thresholds }: { data: any[]; thresholds: number[] }) {
  if (!data.length) return <p className="py-8 text-center text-sm text-slate-500">Sin datos.</p>;
  return (
    <div style={{ height: Math.max(140, data.length * 34 + 40) }}>
      <ResponsiveContainer>
        <BarChart data={data} layout="vertical" margin={{ left: 8, right: 48 }}>
          <CartesianGrid horizontal={false} stroke="var(--chart-grid)" />
          <XAxis type="number" domain={[0, 100]} unit=" %" tick={{ fill: "var(--chart-ink)", fontSize: 12 }} />
          <YAxis type="category" dataKey="name" width={140} tick={{ fill: "var(--chart-ink)", fontSize: 12 }} />
          <Tooltip formatter={(v: any, _n: any, p: any) => [`${fmtQty(v)} % (${p.payload.occupied}/${p.payload.capacity})`, "Ocupación"]} />
          <Bar dataKey="pct" radius={[0, 4, 4, 0]} maxBarSize={18} label={{ position: "right", fill: "var(--chart-ink)", fontSize: 12, formatter: (v: any) => `${fmtQty(v)} %` }}
            shape={(p: any) => <rect x={p.x} y={p.y} width={p.width} height={p.height} rx={3} fill={barColor(p.payload.pct, thresholds)} />} />
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}

/** Panel del módulo: ocupación, alertas por umbral, conservación y actividad reciente. */
export default function SamplesDashboard() {
  const { can } = useAuth();
  const toast = useToast();
  const o = useSamplesOptions();
  const [f, setF] = useFilters("samples-dashboard", { section: "", equipment: "", floor: "", temperature: "", sample_type: "", container_type: "", date_from: "", date_to: "" });
  const q = useQuery({ queryKey: ["samples-dashboard", f], queryFn: () => api<any>("/samples/dashboard/", { params: f }) });
  const d = q.data;
  const set = (k: string) => (e: any) => setF({ ...f, [k]: e.target.value });
  const floors = (o?.nodes ?? []).filter((n) => ["floor", "building", "site", "area"].includes(n.kind));
  return (
    <div>
      <PageHeader title="Almacenamiento de muestras" subtitle="Ocupación de unidades de almacenamiento y racks, alertas y muestras por vencer.">
        {can("samples.store") && <Link to="/muestras/almacenar"><Button><ScanBarcode size={16} /> Almacenar muestras</Button></Link>}
        {can("samples.search") && <Link to="/muestras/buscar"><Button variant="secondary"><Search size={16} /> Buscar</Button></Link>}
        {can("samples.export") && <Button variant="secondary" onClick={() => download("/samples/export/occupancy/", { ...f, output: "xlsx" }).catch((e) => toast("error", e.message))}><Download size={14} /> Excel</Button>}
        {can("samples.export") && <Button variant="secondary" onClick={() => download("/samples/export/occupancy/", { ...f, output: "pdf" }).catch((e) => toast("error", e.message))}><Download size={14} /> PDF</Button>}
      </PageHeader>
      <details className="card mb-4 p-3">
        <summary className="cursor-pointer text-sm font-medium">Filtros</summary>
        <div className="mt-3 grid gap-3 sm:grid-cols-4">
          <Field label="Sección"><select className="input" value={f.section} onChange={set("section")}><option value="">Todas</option>{o?.sections.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}</select></Field>
          <Field label="Unidad de almacenamiento"><select className="input" value={f.equipment} onChange={set("equipment")}><option value="">Todos</option>{o?.equipment.map((e) => <option key={e.id} value={e.id}>{e.name}</option>)}</select></Field>
          <Field label="Piso / área"><select className="input" value={f.floor} onChange={set("floor")}><option value="">Todos</option>{floors.map((n) => <option key={n.id} value={n.id}>{n.kind_label}: {n.name}</option>)}</select></Field>
          <Field label="Temperatura"><input className="input" value={f.temperature} onChange={set("temperature")} placeholder="−20, 4 °C…" /></Field>
          <Field label="Tipo de muestra"><select className="input" value={f.sample_type} onChange={set("sample_type")}><option value="">Todos</option>{o?.sample_types.map((s: any) => <option key={s.id} value={s.id}>{s.name}</option>)}</select></Field>
          <Field label="Tipo de rack / contenedor"><select className="input" value={f.container_type} onChange={set("container_type")}><option value="">Todos</option>{o?.container_types.map((s: any) => <option key={s.id} value={s.id}>{s.name}</option>)}</select></Field>
          <Field label="Almacenadas desde"><input type="date" className="input" value={f.date_from} onChange={set("date_from")} /></Field>
          <Field label="Hasta"><input type="date" className="input" value={f.date_to} onChange={set("date_to")} /></Field>
        </div>
      </details>
      {q.isLoading && <p className="text-slate-500">Cargando…</p>}
      {d && <>
        <div className="mb-4 grid grid-cols-2 gap-3 md:grid-cols-4 xl:grid-cols-7">
          <Kpi label="Muestras almacenadas" value={d.total_stored} icon={<TestTubes size={14} />} to="/muestras/buscar" />
          <Kpi label="Racks activos" value={`${d.racks_active}`} hint={`${d.racks_empty} vacíos · ${d.racks_partial} parciales · ${d.racks_full} llenos · ${d.racks_closed} cerrados`} icon={<Grid3x3 size={14} />} to="/muestras/racks" />
          <Kpi label="Ocupación" value={`${fmtQty(d.occupancy_pct)} %`} hint={`${d.occupied} de ${d.useful_capacity} posiciones útiles`} icon={<Archive size={14} />} tone={d.occupancy_pct >= (d.thresholds?.[0] ?? 80) ? "orange" : "blue"} />
          <Kpi label="Posiciones disponibles" value={d.available} hint={`${d.reserved} reservadas · ${d.blocked} bloqueadas · ${d.physical_capacity} físicas`} icon={<Grid3x3 size={14} />} />
          <Kpi label={`Por vencer (${d.warn_days} días)`} value={d.due_soon} icon={<Clock size={14} />} tone={d.due_soon ? "orange" : "slate"} to="/muestras/descarte" />
          <Kpi label="Vencidas" value={d.overdue} icon={<AlertTriangle size={14} />} tone={d.overdue ? "red" : "slate"} to="/muestras/descarte?overdue=1" />
          <Kpi label="Retiradas temporalmente" value={d.withdrawn} icon={<PackageOpen size={14} />} tone={d.withdrawn ? "orange" : "slate"} to="/muestras/retiros" />
        </div>
        {!!d.alerts.length && (
          <div className="mb-4 space-y-1" role="alert">
            {d.alerts.map((a: any, i: number) => (
              <div key={i} className={`rounded-md border px-3 py-2 text-sm ${a.severity === "critical" ? "border-red-300 bg-red-50 text-red-800 dark:border-red-800 dark:bg-red-950/40 dark:text-red-200" : "border-amber-300 bg-amber-50 text-amber-900 dark:border-amber-800 dark:bg-amber-950/40 dark:text-amber-200"}`}>
                <AlertTriangle size={14} className="mr-1 inline" /> {a.kind} <b>{a.name}</b>: ocupación {fmtQty(a.pct)} % (umbral {a.threshold} %).
              </div>
            ))}
          </div>
        )}
        <div className="grid gap-4 lg:grid-cols-2">
          <div className="card p-4"><h3 className="mb-2 font-semibold">Ocupación por unidad de almacenamiento</h3><OccChart data={d.by_equipment} thresholds={d.thresholds} /></div>
          <div className="card p-4"><h3 className="mb-2 font-semibold">Ocupación por sección</h3><OccChart data={d.by_section} thresholds={d.thresholds} /></div>
          <div className="card p-4">
            <h3 className="mb-2 font-semibold">Muestras almacenadas por tipo</h3>
            {d.by_sample_type.length ? <table className="w-full text-sm"><tbody>{d.by_sample_type.map((t: any) => <tr key={t.name} className="border-b border-slate-100 dark:border-slate-800"><td className="py-1">{t.name}</td><td className="py-1 text-right font-semibold">{t.count}</td></tr>)}</tbody></table> : <p className="text-sm text-slate-500">Sin muestras almacenadas.</p>}
          </div>
          <div className="card p-4">
            <h3 className="mb-2 font-semibold">Sesiones de almacenamiento recientes</h3>
            {d.recent_sessions.length ? <table className="w-full text-sm"><thead className="text-left text-xs text-slate-500"><tr><th>Rack</th><th>Usuario</th><th>Inicio</th><th className="text-right">Almacenadas</th></tr></thead><tbody>
              {d.recent_sessions.map((s: any) => <tr key={s.id} className="border-b border-slate-100 dark:border-slate-800"><td className="py-1"><Link className="text-primary hover:underline" to={`/muestras/racks?rack=${s.rack}`}>{s.rack_name}</Link>{s.status === "active" && <span className="ml-1 text-xs text-green-600">(en curso)</span>}</td><td>{s.user}</td><td>{fmtDateTime(s.started_at)}</td><td className="text-right">{s.stored_count}</td></tr>)}
            </tbody></table> : <p className="text-sm text-slate-500">Aún no hay sesiones.</p>}
          </div>
        </div>
      </>}
    </div>
  );
}
