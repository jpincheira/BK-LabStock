/** Diseñador de informes: fuente, columnas, filtros, agrupación y totales (36.11). */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowDown, ArrowUp, Pencil, Play, Plus } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { api, ApiError } from "../api";
import { useList } from "../hooks";
import { Button, DataTable, ErrorNote, Field, Modal, PageHeader, useToast } from "../ui";

interface Source { code: string; label: string; fields: { key: string; label: string; type: string }[] }
const OPS: Record<string, string> = { eq: "es igual a", ne: "es distinto de", gt: "mayor que", gte: "mayor o igual a", lt: "menor que", lte: "menor o igual a", contains: "contiene", in: "es uno de (separados por coma)", isnull: "está vacío", notnull: "no está vacío" };
const FNS: Record<string, string> = { count: "Cantidad de registros", sum: "Suma", avg: "Promedio", min: "Mínimo", max: "Máximo", count_distinct: "Valores distintos" };
const BLANK = { code: "", name: "", description: "", source: "stock", columns: [] as string[], filters: [] as any[], group_by: "", aggregates: [] as any[], order_by: "", orientation: "landscape", signatures: false, perm: "reports.view", is_active: true };

export default function ReportBuilder() {
  const qc = useQueryClient();
  const toast = useToast();
  const list = useList<any>("report-definitions", { page_size: 100 });
  const sources = useQuery({ queryKey: ["report-sources"], queryFn: () => api<Source[]>("/report-definitions/sources/") });
  const [edit, setEdit] = useState<any>(null);
  const [preview, setPreview] = useState<any>(null);
  const [error, setError] = useState("");
  const [reason, setReason] = useState("");
  const src = sources.data?.find((s) => s.code === edit?.source);
  const set = (k: string, v: any) => setEdit((e: any) => ({ ...e, [k]: v }));
  const run = async () => {
    setError("");
    try { setPreview(await api("/report-definitions/preview/", { method: "POST", body: edit })); } catch (e) { setError((e as Error).message); }
  };
  const save = useMutation({
    mutationFn: () => api(edit.id ? `/report-definitions/${edit.id}/` : "/report-definitions/", { method: edit.id ? "PATCH" : "POST", body: { ...edit, reason } }),
    onSuccess: () => { toast("ok", "Informe guardado. Ya aparece en Informes, con exportación a PDF, Excel y CSV y envío programado."); setEdit(null); qc.invalidateQueries({ queryKey: ["report-definitions"] }); },
    onError: (e) => setError(e instanceof ApiError ? e.message : "No fue posible guardar."),
  });
  const moveCol = (i: number, d: number) => { const c = [...edit.columns]; const [x] = c.splice(i, 1); c.splice(i + d, 0, x); set("columns", c); };
  const label = (k: string) => src?.fields.find((f) => f.key === k)?.label ?? k;
  return (
    <div>
      <PageHeader title="Diseñador de informes" subtitle="Cree informes propios sin programar. Respetan los permisos y secciones de quien los ejecuta.">
        <Button onClick={() => { setError(""); setPreview(null); setReason(""); setEdit({ ...BLANK }); }}><Plus size={15} />Nuevo informe</Button>
      </PageHeader>
      <DataTable rows={list.data?.results ?? []} loading={list.isLoading} rowKey={(r) => r.id} empty="Aún no hay informes diseñados." columns={[
        { header: "Informe", cell: (r) => <Link className="font-medium text-primary hover:underline" to={`/informes?report=${r.code}`}>{r.name}</Link> },
        { header: "Fuente", cell: (r) => sources.data?.find((s) => s.code === r.source)?.label ?? r.source },
        { header: "Agrupado por", cell: (r) => r.group_by || "—" },
        { header: "Activo", cell: (r) => (r.is_active ? "Sí" : "No") },
        { header: "", className: "text-right", cell: (r) => <Button variant="ghost" onClick={() => { setError(""); setPreview(null); setReason(""); setEdit(r); }} aria-label={`Editar ${r.name}`}><Pencil size={14} /></Button> },
      ]} />
      {edit && (
        <Modal title={edit.id ? `Informe: ${edit.name}` : "Nuevo informe"} onClose={() => setEdit(null)} wide>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
            <Field label="Nombre" required><input className="input" value={edit.name} onChange={(e) => setEdit({ ...edit, name: e.target.value, code: edit.id ? edit.code : e.target.value.toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, "").replace(/[^a-z0-9]+/g, "_").replace(/^_|_$/g, "").slice(0, 60) })} /></Field>
            <Field label="Código"><input className="input font-mono" value={edit.code} disabled={!!edit.id} onChange={(e) => set("code", e.target.value)} /></Field>
            <Field label="Fuente de datos" required><select className="input" value={edit.source} onChange={(e) => setEdit({ ...edit, source: e.target.value, columns: [], filters: [], group_by: "", aggregates: [] })}>{(sources.data ?? []).map((s) => <option key={s.code} value={s.code}>{s.label}</option>)}</select></Field>
            <Field label="Descripción" className="sm:col-span-3"><input className="input" value={edit.description} onChange={(e) => set("description", e.target.value)} /></Field>
            {src && <>
              <div className="sm:col-span-3">
                <span className="mb-1 block text-sm font-medium">Columnas {edit.group_by && <span className="font-normal text-slate-500">(con agrupación se muestran el grupo y los totales)</span>}</span>
                <div className="flex flex-wrap gap-1">
                  {edit.columns.map((c: string, i: number) => (
                    <span key={c} className="inline-flex items-center gap-1 rounded bg-primary/10 px-2 py-1 text-xs">
                      {label(c)}
                      <button disabled={i === 0} onClick={() => moveCol(i, -1)} aria-label="Mover a la izquierda"><ArrowUp size={11} className="-rotate-90" /></button>
                      <button disabled={i === edit.columns.length - 1} onClick={() => moveCol(i, 1)} aria-label="Mover a la derecha"><ArrowDown size={11} className="-rotate-90" /></button>
                      <button onClick={() => set("columns", edit.columns.filter((x: string) => x !== c))} aria-label="Quitar">×</button>
                    </span>
                  ))}
                  <select className="input w-56" value="" onChange={(e) => e.target.value && set("columns", [...edit.columns, e.target.value])} aria-label="Agregar columna"><option value="">+ Agregar columna</option>{src.fields.filter((f) => !edit.columns.includes(f.key)).map((f) => <option key={f.key} value={f.key}>{f.label}</option>)}</select>
                </div>
              </div>
              <div className="space-y-1 sm:col-span-3">
                <span className="block text-sm font-medium">Filtros fijos</span>
                {edit.filters.map((f: any, i: number) => (
                  <div key={i} className="flex flex-wrap gap-2">
                    <select className="input w-56" value={f.field} onChange={(e) => set("filters", edit.filters.map((x: any, j: number) => (j === i ? { ...x, field: e.target.value } : x)))} aria-label="Campo">{src.fields.map((x) => <option key={x.key} value={x.key}>{x.label}</option>)}</select>
                    <select className="input w-56" value={f.op} onChange={(e) => set("filters", edit.filters.map((x: any, j: number) => (j === i ? { ...x, op: e.target.value } : x)))} aria-label="Condición">{Object.entries(OPS).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select>
                    {!["isnull", "notnull"].includes(f.op) && <input className="input w-56" placeholder="Valor (fechas: hoy, hoy+30, hoy-7)" value={f.value ?? ""} onChange={(e) => set("filters", edit.filters.map((x: any, j: number) => (j === i ? { ...x, value: e.target.value } : x)))} aria-label="Valor" />}
                    <Button variant="ghost" onClick={() => set("filters", edit.filters.filter((_: any, j: number) => j !== i))} aria-label="Quitar filtro">×</Button>
                  </div>
                ))}
                <Button variant="secondary" onClick={() => set("filters", [...edit.filters, { field: src.fields[0]?.key, op: "eq", value: "" }])}><Plus size={14} />Agregar filtro</Button>
                <p className="text-xs text-slate-500">Al ejecutar el informe también se puede filtrar por sección, categoría y fechas.</p>
              </div>
              <Field label="Agrupar por"><select className="input" value={edit.group_by} onChange={(e) => set("group_by", e.target.value)}><option value="">Sin agrupar (detalle)</option>{src.fields.map((f) => <option key={f.key} value={f.key}>{f.label}</option>)}</select></Field>
              {edit.group_by && (
                <div className="space-y-1 sm:col-span-2">
                  <span className="block text-sm font-medium">Totales por grupo</span>
                  {edit.aggregates.map((a: any, i: number) => (
                    <div key={i} className="flex gap-2">
                      <select className="input" value={a.fn} onChange={(e) => set("aggregates", edit.aggregates.map((x: any, j: number) => (j === i ? { ...x, fn: e.target.value } : x)))} aria-label="Cálculo">{Object.entries(FNS).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select>
                      {a.fn !== "count" && <select className="input" value={a.field ?? ""} onChange={(e) => set("aggregates", edit.aggregates.map((x: any, j: number) => (j === i ? { ...x, field: e.target.value } : x)))} aria-label="Campo"><option value="">— Campo —</option>{src.fields.map((f) => <option key={f.key} value={f.key}>{f.label}</option>)}</select>}
                      <Button variant="ghost" onClick={() => set("aggregates", edit.aggregates.filter((_: any, j: number) => j !== i))} aria-label="Quitar">×</Button>
                    </div>
                  ))}
                  <Button variant="secondary" onClick={() => set("aggregates", [...edit.aggregates, { fn: "count" }])}><Plus size={14} />Agregar total</Button>
                </div>
              )}
              <Field label="Ordenar por">
                <select className="input" value={edit.order_by} onChange={(e) => set("order_by", e.target.value)}>
                  <option value="">Predeterminado</option>
                  {edit.group_by ? <><option value="-value">Mayor total primero</option><option value="value">Menor total primero</option></> :
                    src.fields.flatMap((f) => [<option key={f.key} value={f.key}>{f.label} (ascendente)</option>, <option key={`-${f.key}`} value={`-${f.key}`}>{f.label} (descendente)</option>])}
                </select>
              </Field>
            </>}
            <Field label="Orientación del PDF"><select className="input" value={edit.orientation} onChange={(e) => set("orientation", e.target.value)}><option value="landscape">Horizontal</option><option value="portrait">Vertical</option></select></Field>
            <label className="flex items-center gap-2 self-end py-2 text-sm"><input type="checkbox" checked={edit.signatures} onChange={(e) => set("signatures", e.target.checked)} />Espacio para firmas</label>
            <label className="flex items-center gap-2 self-end py-2 text-sm"><input type="checkbox" checked={edit.is_active} onChange={(e) => set("is_active", e.target.checked)} />Activo</label>
            <Field label="Motivo del cambio" className="sm:col-span-3"><input className="input" value={reason} onChange={(e) => setReason(e.target.value)} /></Field>
          </div>
          <ErrorNote>{error}</ErrorNote>
          {preview && (
            <div className="mt-3">
              <p className="mb-1 text-xs text-slate-500">Vista previa: {preview.count} fila(s){preview.count >= 200 ? " (se muestran las primeras 200)" : ""}.</p>
              <div className="max-h-72 overflow-auto"><table className="min-w-full text-sm"><thead><tr>{preview.columns.map((c: string) => <th key={c} className="th">{c}</th>)}</tr></thead>
                <tbody className="divide-y divide-slate-100 dark:divide-slate-800">{preview.rows.slice(0, 50).map((r: any[], i: number) => <tr key={i}>{r.map((c, j) => <td key={j} className="td">{String(c ?? "")}</td>)}</tr>)}</tbody></table></div>
            </div>
          )}
          <div className="mt-4 flex justify-end gap-2">
            <Button variant="secondary" onClick={run}><Play size={14} />Vista previa</Button>
            <Button variant="secondary" onClick={() => setEdit(null)}>Cancelar</Button>
            <Button onClick={() => save.mutate()} disabled={!edit.name || !edit.code || save.isPending}>Guardar</Button>
          </div>
        </Modal>
      )}
    </div>
  );
}
