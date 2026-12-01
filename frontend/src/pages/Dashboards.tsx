/** Tableros configurables por usuario o compartidos por rol (36.12). */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Pencil, Plus, Trash2 } from "lucide-react";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Bar, BarChart, CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api, ApiError, fmtQty } from "../api";
import { useAuth } from "../auth";
import { useOptions } from "../hooks";
import { Button, ErrorNote, Field, Modal, PageHeader, useToast } from "../ui";

const axis = { tick: { fill: "var(--chart-ink)", fontSize: 12 }, axisLine: { stroke: "var(--chart-grid)" }, tickLine: false as const };
const tip = { contentStyle: { borderRadius: 8, border: "1px solid var(--chart-grid)", fontSize: 12, color: "#191919" } };

const TYPES: Record<string, string> = {
  kpi: "Indicador (un número)", bar: "Gráfico de barras", line: "Gráfico de línea", table: "Tabla", text: "Texto o instrucciones",
  expiring: "Lotes próximos a vencer", low_stock: "Stock bajo el punto de reposición", alerts: "Mis notificaciones sin leer",
  tasks: "Mis tareas pendientes", approvals: "Aprobaciones pendientes",
};
const FNS: Record<string, string> = { count: "Cantidad de registros", sum: "Suma", avg: "Promedio", min: "Mínimo", max: "Máximo", count_distinct: "Valores distintos" };
const SIZES: Record<string, string> = { "1": "Pequeño", "2": "Mediano", "3": "Ancho completo" };

interface Source { code: string; label: string; fields: { key: string; label: string; type: string }[] }

function Widget({ w, d }: { w: any; d: any }) {
  const span = w.size === "3" ? "lg:col-span-3" : w.size === "2" ? "lg:col-span-2" : "";
  return (
    <section className={`card p-4 ${span}`}>
      <h3 className="mb-2 text-sm font-semibold">{w.title || TYPES[w.type]}</h3>
      {!d ? <p className="text-sm text-slate-500">Cargando…</p> : d.error ? <p className="text-sm text-red-700">{d.error}</p> : <Body w={w} d={d} />}
    </section>
  );
}

function Body({ w, d }: { w: any; d: any }) {
  if (w.type === "kpi") return <p className="text-3xl font-semibold tabular-nums">{d.value === null || d.value === undefined ? "—" : fmtQty(d.value)}</p>;
  if (w.type === "text") return <p className="whitespace-pre-wrap text-sm">{d.text}</p>;
  if (w.type === "bar" || w.type === "pie" || w.type === "line") {
    if (!d.series?.length) return <p className="text-sm text-slate-500">Sin datos.</p>;
    const label = FNS[w.fn ?? "count"];
    return (
      <div className="h-56">
        <ResponsiveContainer>
          {w.type === "line" ? (
            <LineChart data={d.series} margin={{ left: 0, right: 8, top: 4 }}>
              <CartesianGrid vertical={false} stroke="var(--chart-grid)" />
              <XAxis dataKey="label" {...axis} /><YAxis {...axis} width={48} />
              <Tooltip {...tip} formatter={(v: any) => [fmtQty(v), label]} />
              <Line dataKey="value" stroke="var(--series-1)" strokeWidth={2} dot={{ r: 4 }} activeDot={{ r: 5 }} />
            </LineChart>
          ) : (
            <BarChart data={d.series} layout="vertical" margin={{ left: 8, right: 8 }}>
              <CartesianGrid horizontal={false} stroke="var(--chart-grid)" />
              <XAxis type="number" {...axis} /><YAxis type="category" dataKey="label" {...axis} width={120} />
              <Tooltip cursor={{ fill: "var(--chart-grid)", opacity: 0.4 }} {...tip} formatter={(v: any) => [fmtQty(v), label]} />
              <Bar dataKey="value" fill="var(--series-1)" radius={[0, 4, 4, 0]} maxBarSize={22} />
            </BarChart>
          )}
        </ResponsiveContainer>
      </div>
    );
  }
  if (w.type === "table")
    return (
      <div className="overflow-x-auto"><table className="min-w-full text-sm">
        <thead><tr>{d.columns.map((c: string) => <th key={c} className="th">{c}</th>)}</tr></thead>
        <tbody className="divide-y divide-slate-100 dark:divide-slate-800">{d.rows.map((r: any[], i: number) => <tr key={i}>{r.map((c, j) => <td key={j} className="td">{String(c ?? "")}</td>)}</tr>)}</tbody>
      </table></div>
    );
  if (!d.items?.length) return <p className="text-sm text-slate-500">Nada pendiente.</p>;
  return <ul className="space-y-1.5 text-sm">{d.items.map((it: any, i: number) => <li key={i}>{it.link ? <Link to={it.link} className="font-medium text-primary hover:underline">{it.title}</Link> : <span className="font-medium">{it.title}</span>}{it.detail && <span className="block text-xs text-slate-500">{it.detail}</span>}</li>)}</ul>;
}

function WidgetEditor({ w, sources, onChange, onRemove }: { w: any; sources: Source[]; onChange: (w: any) => void; onRemove: () => void }) {
  const set = (k: string, v: any) => onChange({ ...w, [k]: v });
  const src = sources.find((s) => s.code === w.source);
  const needsSource = ["kpi", "bar", "line", "table"].includes(w.type);
  return (
    <div className="grid grid-cols-1 gap-2 rounded-md border border-slate-200 p-2 sm:grid-cols-4 dark:border-slate-700">
      <select className="input" value={w.type} onChange={(e) => set("type", e.target.value)} aria-label="Tipo de widget">{Object.entries(TYPES).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select>
      <input className="input" placeholder="Título" value={w.title ?? ""} onChange={(e) => set("title", e.target.value)} aria-label="Título" />
      <select className="input" value={w.size ?? "1"} onChange={(e) => set("size", e.target.value)} aria-label="Tamaño">{Object.entries(SIZES).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select>
      <Button variant="ghost" onClick={onRemove} aria-label="Quitar widget"><Trash2 size={14} />Quitar</Button>
      {w.type === "text" && <textarea className="input sm:col-span-4" rows={2} value={w.text ?? ""} onChange={(e) => set("text", e.target.value)} aria-label="Texto" />}
      {needsSource && <select className="input" value={w.source ?? ""} onChange={(e) => set("source", e.target.value)} aria-label="Fuente de datos"><option value="">— Fuente de datos —</option>{sources.map((s) => <option key={s.code} value={s.code}>{s.label}</option>)}</select>}
      {["kpi", "bar", "line"].includes(w.type) && src && <>
        <select className="input" value={w.fn ?? "count"} onChange={(e) => set("fn", e.target.value)} aria-label="Cálculo">{Object.entries(FNS).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select>
        {(w.fn ?? "count") !== "count" && <select className="input" value={w.field ?? ""} onChange={(e) => set("field", e.target.value)} aria-label="Campo"><option value="">— Campo —</option>{src.fields.map((f) => <option key={f.key} value={f.key}>{f.label}</option>)}</select>}
      </>}
      {["bar", "line"].includes(w.type) && src && <select className="input" value={w.group_by ?? ""} onChange={(e) => set("group_by", e.target.value)} aria-label="Agrupar por"><option value="">— Agrupar por —</option>{src.fields.map((f) => <option key={f.key} value={f.key}>{f.label}</option>)}</select>}
      {w.type === "table" && src && <select multiple className="input h-24 sm:col-span-2" value={w.columns ?? []} onChange={(e) => set("columns", [...e.target.selectedOptions].map((o) => o.value))} aria-label="Columnas">{src.fields.map((f) => <option key={f.key} value={f.key}>{f.label}</option>)}</select>}
      {needsSource && src?.code !== "products" && <input className="input" type="number" min={1} placeholder="Últimos N días (opcional)" value={w.days ?? ""} onChange={(e) => set("days", e.target.value)} aria-label="Últimos días" />}
    </div>
  );
}

export default function Dashboards() {
  const { can } = useAuth();
  const qc = useQueryClient();
  const toast = useToast();
  const list = useQuery({ queryKey: ["dashboards"], queryFn: () => api<any[]>("/dashboards/") });
  const sources = useQuery({ queryKey: ["report-sources"], queryFn: () => api<Source[]>("/report-definitions/sources/") });
  const roles = useOptions("roles", {}, can("users.view"));
  const [current, setCurrent] = useState<number | null>(null);
  const [edit, setEdit] = useState<any>(null);
  const [error, setError] = useState("");
  const [section, setSection] = useState("");
  const sectionsList = useOptions("sections");
  const dashes = list.data ?? [];
  useEffect(() => { if (!current && dashes.length) setCurrent((dashes.find((d) => d.is_default) ?? dashes[0]).id); }, [dashes, current]);
  const dash = dashes.find((d) => d.id === current);
  const data = useQuery({ queryKey: ["dashboard-data", current, section], queryFn: () => api(`/dashboards/${current}/data/`, { params: { section } }), enabled: !!current });
  const byId = Object.fromEntries((data.data?.widgets ?? []).map((w: any) => [w.id, w]));
  const save = useMutation({
    mutationFn: () => api(edit.id ? `/dashboards/${edit.id}/` : "/dashboards/", { method: edit.id ? "PATCH" : "POST", body: edit }),
    onSuccess: (r: any) => { toast("ok", "Tablero guardado."); setEdit(null); setCurrent(r.id); qc.invalidateQueries({ queryKey: ["dashboards"] }); qc.invalidateQueries({ queryKey: ["dashboard-data"] }); },
    onError: (e) => setError(e instanceof ApiError ? e.message : "No fue posible guardar."),
  });
  const remove = async () => { await api(`/dashboards/${dash.id}/`, { method: "DELETE" }); setCurrent(null); qc.invalidateQueries({ queryKey: ["dashboards"] }); };
  const editable = dash && (dash.mine || (dash.owner === null && can("custom.design")));
  return (
    <div>
      <PageHeader title="Tableros" subtitle="Indicadores, gráficos y listas a su medida. Los datos respetan siempre sus permisos y secciones.">
        {dashes.length > 0 && <select className="input w-auto" value={current ?? ""} onChange={(e) => setCurrent(Number(e.target.value))} aria-label="Tablero">{dashes.map((d) => <option key={d.id} value={d.id}>{d.name}{d.owner === null ? " (compartido)" : ""}</option>)}</select>}
        <select className="input w-auto" value={section} onChange={(e) => setSection(e.target.value)} aria-label="Sección"><option value="">Todas mis secciones</option>{sectionsList.map((s: any) => <option key={s.id} value={s.id}>{s.name}</option>)}</select>
        {editable && <Button variant="secondary" onClick={() => { setError(""); setEdit({ ...dash }); }}><Pencil size={15} />Editar</Button>}
        <Button onClick={() => { setError(""); setEdit({ name: "", description: "", widgets: [{ type: "kpi", title: "Lotes con existencias", source: "stock", fn: "count", size: "1" }, { type: "expiring", size: "2" }], roles: [], shared: false, is_default: false }); }}><Plus size={15} />Nuevo tablero</Button>
      </PageHeader>
      {!dashes.length && !list.isLoading && <p className="text-sm text-slate-500">Aún no tiene tableros. Cree uno con «Nuevo tablero».</p>}
      {dash && <>
        {dash.description && <p className="mb-3 text-sm text-slate-500">{dash.description}</p>}
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">{(dash.widgets ?? []).map((w: any) => <Widget key={w.id} w={w} d={byId[w.id]} />)}</div>
      </>}
      {edit && (
        <Modal title={edit.id ? `Editar ${edit.name}` : "Nuevo tablero"} onClose={() => setEdit(null)} wide>
          <div className="space-y-3">
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <Field label="Nombre" required><input className="input" value={edit.name} onChange={(e) => setEdit({ ...edit, name: e.target.value })} /></Field>
              <Field label="Descripción"><input className="input" value={edit.description} onChange={(e) => setEdit({ ...edit, description: e.target.value })} /></Field>
              {can("custom.design") && !edit.id && <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={!!edit.shared} onChange={(e) => setEdit({ ...edit, shared: e.target.checked })} />Compartido (no personal)</label>}
              {can("custom.design") && (edit.shared || edit.owner === null) && roles.length > 0 && (
                <Field label="Visible para los roles" hint="Vacío: todos."><select multiple className="input h-20" value={edit.roles ?? []} onChange={(e) => setEdit({ ...edit, roles: [...e.target.selectedOptions].map((o) => o.value) })}>{roles.map((r: any) => <option key={r.code} value={r.code}>{r.name}</option>)}</select></Field>
              )}
              <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={!!edit.is_default} onChange={(e) => setEdit({ ...edit, is_default: e.target.checked })} />Abrir este tablero por defecto</label>
            </div>
            <span className="block text-sm font-medium">Widgets</span>
            {edit.widgets.map((w: any, i: number) => <WidgetEditor key={i} w={w} sources={sources.data ?? []} onChange={(nw) => setEdit({ ...edit, widgets: edit.widgets.map((x: any, j: number) => (j === i ? nw : x)) })} onRemove={() => setEdit({ ...edit, widgets: edit.widgets.filter((_: any, j: number) => j !== i) })} />)}
            <Button variant="secondary" onClick={() => setEdit({ ...edit, widgets: [...edit.widgets, { type: "kpi", size: "1" }] })}><Plus size={14} />Agregar widget</Button>
            <ErrorNote>{error}</ErrorNote>
            <div className="flex justify-between gap-2">
              {edit.id ? <Button variant="danger" onClick={() => { remove(); setEdit(null); }}>Eliminar tablero</Button> : <span />}
              <div className="flex gap-2"><Button variant="secondary" onClick={() => setEdit(null)}>Cancelar</Button><Button onClick={() => save.mutate()} disabled={!edit.name.trim() || save.isPending}>Guardar</Button></div>
            </div>
          </div>
        </Modal>
      )}
    </div>
  );
}
