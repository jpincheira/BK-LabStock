import { useQueryClient } from "@tanstack/react-query";
import { FileText, Plus } from "lucide-react";
import { FormEvent, useState } from "react";
import { api, fmtDate, fmtDateTime } from "../api";
import { useAuth } from "../auth";
import { useFilters, useList, useOptions } from "../hooks";
import { Attachments } from "../components/Attachments";
import { Button, DataTable, ErrorNote, Field, Modal, PageHeader, Pagination, StateBadge, useToast } from "../ui";

const STATUS: Record<string, [string, string]> = { draft: ["in_evaluation", "En evaluación"], pending_review: ["warning", "Pendiente de revisión"], approved: ["approved", "Aprobada: lote liberado"], rejected: ["rejected", "Rechazada: lote rechazado"] };
const TEXTS = [["acceptance_criteria", "Criterios de aceptación"], ["expected_results", "Resultados esperados"], ["obtained_results", "Resultados obtenidos"], ["conclusion", "Conclusión"], ["notes", "Observaciones"]];

function Evaluation({ ev, onClose, onDone }: { ev: any; onClose: () => void; onDone: () => void }) {
  const { can } = useAuth();
  const toast = useToast();
  const isNew = !ev.id;
  const pending = useOptions("lots", { in_stock: "1" }, isNew).filter((l: any) => ["pending", "quarantine", "in_evaluation"].includes(l.quality_status));
  const [v, setV] = useState<any>({ lot: "", methodology: "", evaluated_at: new Date().toLocaleDateString("sv-SE"), reference_lot: "", expected_results: "", obtained_results: "", acceptance_criteria: "", conclusion: "", notes: "", ...ev, ...(ev.reference_lot ? { reference_lot: String(ev.reference_lot) } : {}) });
  const lotObj = isNew ? pending.find((l: any) => String(l.id) === String(v.lot)) : null;
  const refs = useOptions("lots", { product: isNew ? lotObj?.product : undefined, search: isNew ? undefined : ev.product_name }, isNew ? !!lotObj : true).filter((l: any) => l.id !== Number(v.lot) && (isNew || l.product_name === ev.product_name));
  const [review, setReview] = useState("");
  const [error, setError] = useState("");
  const editable = isNew || (ev.status === "draft" && can("lots.evaluate"));
  const [answers, setAnswers] = useState<Record<string, any>>(ev.answers ?? {});
  const criteria: any[] = ev.criteria ?? [];
  const body = () => ({ ...Object.fromEntries(["methodology", "evaluated_at", ...TEXTS.map((t) => t[0])].map((k) => [k, v[k]])), reference_lot: v.reference_lot || null, ...(criteria.length ? { answers } : {}) });
  const RES: Record<string, [string, string]> = { pass: ["approved", "Cumple"], fail: ["rejected", "No cumple"] };
  const run = async (fn: () => Promise<any>, msg: string, close = true) => { try { await fn(); toast("ok", msg); onDone(); if (close) onClose(); } catch (e) { setError((e as Error).message); } };
  const save = (e: FormEvent) => { e.preventDefault(); run(() => (isNew ? api("/quality-evaluations/", { method: "POST", body: { lot: v.lot, ...body() } }) : api(`/quality-evaluations/${ev.id}/`, { method: "PATCH", body: body() })), isNew ? "Evaluación iniciada: el lote quedó «En evaluación»." : "Evaluación guardada."); };
  const submit = () => run(async () => { await api(`/quality-evaluations/${ev.id}/`, { method: "PATCH", body: body() }); await api(`/quality-evaluations/${ev.id}/submit/`, { method: "POST" }); }, "Evaluación enviada a revisión.");
  return (
    <Modal title={isNew ? "Nueva evaluación de lote" : `Evaluación ${ev.number} · ${ev.product_name} · lote ${ev.lot_number}`} onClose={onClose} wide>
      <form onSubmit={save} className="space-y-3 text-sm">
        {!isNew && <StateBadge state={STATUS[ev.status][0]} label={STATUS[ev.status][1]} />}
        <div className="grid gap-3 sm:grid-cols-2">
          {isNew && (
            <Field label="Lote a evaluar" required className="sm:col-span-2" hint="Solo lotes sin liberar con existencias.">
              <select name="lot" className="input" required value={v.lot} onChange={(e) => setV({ ...v, lot: e.target.value, reference_lot: "" })}>
                <option value="">— Seleccione —</option>{pending.map((l: any) => <option key={l.id} value={l.id}>{l.product_name} · lote {l.lot_number} ({l.quality_label})</option>)}
              </select>
            </Field>
          )}
          <Field label="Metodología utilizada"><input name="methodology" className="input" disabled={!editable} value={v.methodology} onChange={(e) => setV({ ...v, methodology: e.target.value })} /></Field>
          <Field label="Fecha de evaluación"><input type="date" className="input" disabled={!editable} value={v.evaluated_at} onChange={(e) => setV({ ...v, evaluated_at: e.target.value })} /></Field>
          <Field label="Lote anterior de referencia" className="sm:col-span-2">
            <select className="input" disabled={!editable} value={v.reference_lot ?? ""} onChange={(e) => setV({ ...v, reference_lot: e.target.value })}>
              <option value="">— Sin lote de referencia —</option>{refs.map((l: any) => <option key={l.id} value={l.id}>Lote {l.lot_number} (vence {fmtDate(l.expiry_date)})</option>)}
            </select>
          </Field>
          {criteria.length > 0 && (
            <fieldset className="sm:col-span-2 rounded border border-slate-200 p-3 dark:border-slate-700">
              <legend className="px-1 text-xs font-semibold uppercase tracking-wide text-slate-500">Formulario «{ev.form_name}»</legend>
              <div className="grid gap-3 sm:grid-cols-2">
                {criteria.map((c) => {
                  const val = answers[c.key];
                  const set = (x: any) => setAnswers({ ...answers, [c.key]: x });
                  const limits = c.type === "number" && (c.min != null || c.max != null) ? `Aceptación: ${c.min ?? "…"} – ${c.max ?? "…"}${c.unit ? ` ${c.unit}` : ""}` : c.type === "choice" && c.accept?.length ? `Aceptación: ${c.accept.join(", ")}` : undefined;
                  return (
                    <Field key={c.key} label={c.label} required={c.required} hint={limits}>
                      <div className="flex items-center gap-2">
                        {c.type === "bool" ? (
                          <select className="input" disabled={!editable} value={val === true ? "true" : val === false ? "false" : ""} onChange={(e) => set(e.target.value === "" ? null : e.target.value === "true")}><option value="">—</option><option value="true">Sí</option><option value="false">No</option></select>
                        ) : c.type === "choice" ? (
                          <select className="input" disabled={!editable} value={val ?? ""} onChange={(e) => set(e.target.value)}><option value="">—</option>{c.options.map((o: string) => <option key={o}>{o}</option>)}</select>
                        ) : (
                          <input className="input" type={c.type === "number" ? "number" : "text"} step="any" disabled={!editable} value={val ?? ""} onChange={(e) => set(e.target.value)} />
                        )}
                        {c.unit && c.type === "number" && <span className="text-xs text-slate-500">{c.unit}</span>}
                        {ev.results?.[c.key] && <StateBadge state={RES[ev.results[c.key]][0]} label={RES[ev.results[c.key]][1]} />}
                      </div>
                    </Field>
                  );
                })}
              </div>
              {ev.auto_result && <p className="mt-2 text-xs">Resultado automático: <b>{ev.auto_result === "pass" ? "cumple todos los criterios con límites" : "al menos un criterio no cumple"}</b>. La decisión final es del supervisor.</p>}
            </fieldset>
          )}
          {TEXTS.map(([k, label]) => <Field key={k} label={label} className={k === "notes" ? "sm:col-span-2" : ""}><textarea name={k} className="input" rows={2} disabled={!editable} value={v[k]} onChange={(e) => setV({ ...v, [k]: e.target.value })} /></Field>)}
        </div>
        {!isNew && <Attachments entity="evaluation" id={ev.id} canManage={can("lots.evaluate") && ev.status === "draft"} kinds={["coa", "other", "image", "datasheet"]} title="Evidencia adjunta" />}
        {!isNew && ev.reviewed_by_name && <p>Revisó <b>{ev.reviewed_by_name}</b> el {fmtDateTime(ev.reviewed_at)}{ev.review_notes && `: ${ev.review_notes}`}</p>}
        {ev.status === "pending_review" && can("lots.release") && <Field label="Observaciones de la revisión (obligatorias para rechazar)"><input name="review" className="input" value={review} onChange={(e) => setReview(e.target.value)} /></Field>}
        <ErrorNote>{error}</ErrorNote>
        <div className="flex flex-wrap justify-end gap-2">
          <Button variant="secondary" onClick={onClose}>Cerrar</Button>
          {!isNew && <Button variant="secondary" onClick={() => window.open(`/api/quality-evaluations/${ev.id}/pdf/`, "_blank", "noopener")}><FileText size={15} />Informe PDF</Button>}
          {editable && <Button type="submit" variant={isNew ? "primary" : "secondary"}>{isNew ? "Iniciar evaluación" : "Guardar"}</Button>}
          {!isNew && editable && <Button onClick={submit}>Enviar a revisión</Button>}
          {ev.status === "pending_review" && can("lots.release") && <Button variant="danger" onClick={() => run(() => api(`/quality-evaluations/${ev.id}/reject/`, { method: "POST", body: { notes: review } }), "Evaluación rechazada: el lote quedó rechazado.")}>Rechazar lote</Button>}
          {ev.status === "pending_review" && can("lots.release") && <Button onClick={() => run(() => api(`/quality-evaluations/${ev.id}/approve/`, { method: "POST", body: { notes: review } }), "Lote liberado para consumo.")}>Aprobar y liberar lote</Button>}
        </div>
      </form>
    </Modal>
  );
}

const CTYPES: Record<string, string> = { number: "Número (con rango)", bool: "Sí / No", choice: "Opción", text: "Texto" };

function CriteriaEditor({ value, onChange }: { value: any[]; onChange: (v: any[]) => void }) {
  const set = (i: number, patch: any) => onChange(value.map((c, j) => (j === i ? { ...c, ...patch } : c)));
  return (
    <div className="space-y-2">
      {value.map((c, i) => (
        <div key={i} className="grid grid-cols-2 gap-2 rounded border border-slate-200 p-2 text-sm dark:border-slate-700 sm:grid-cols-6">
          <input className="input sm:col-span-2" placeholder="Criterio" aria-label="Nombre del criterio" value={c.label} onChange={(e) => set(i, { label: e.target.value })} />
          <select className="input" aria-label="Tipo" value={c.type} onChange={(e) => set(i, { type: e.target.value })}>{Object.entries(CTYPES).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select>
          {c.type === "number" ? (<>
            <input className="input" type="number" step="any" placeholder="Mín." aria-label="Mínimo" value={c.min ?? ""} onChange={(e) => set(i, { min: e.target.value === "" ? null : e.target.value })} />
            <input className="input" type="number" step="any" placeholder="Máx." aria-label="Máximo" value={c.max ?? ""} onChange={(e) => set(i, { max: e.target.value === "" ? null : e.target.value })} />
            <input className="input" placeholder="Unidad" aria-label="Unidad" value={c.unit ?? ""} onChange={(e) => set(i, { unit: e.target.value })} />
          </>) : c.type === "choice" ? (<>
            <input className="input sm:col-span-2" placeholder="Opciones, separadas por coma" aria-label="Opciones" value={(c.options ?? []).join(", ")} onChange={(e) => set(i, { options: e.target.value.split(",").map((x) => x.trim()).filter(Boolean) })} />
            <input className="input" placeholder="Aceptables" aria-label="Opciones aceptables" value={(c.accept ?? []).join(", ")} onChange={(e) => set(i, { accept: e.target.value.split(",").map((x) => x.trim()).filter(Boolean) })} />
          </>) : <span className="sm:col-span-3 self-center text-xs text-slate-500">{c.type === "bool" ? "Cumple si la respuesta es «Sí»." : "Se registra sin evaluación automática."}</span>}
          <label className="flex items-center gap-1 text-xs"><input type="checkbox" checked={!!c.required} onChange={(e) => set(i, { required: e.target.checked })} />Obligatorio</label>
          <button type="button" className="text-xs text-red-700 hover:underline sm:col-span-5 sm:justify-self-end" onClick={() => onChange(value.filter((_, j) => j !== i))}>Quitar criterio</button>
        </div>
      ))}
      <button type="button" className="text-sm text-primary hover:underline" onClick={() => onChange([...value, { label: "", type: "number", required: true }])}>+ Agregar criterio</button>
    </div>
  );
}

function Forms() {
  const { can } = useAuth();
  const toast = useToast();
  const qc = useQueryClient();
  const list = useList<any>("evaluation-forms");
  const products = useOptions("products", { is_active: true });
  const categories = useOptions("categories");
  const [v, setV] = useState<any>(null);
  const [error, setError] = useState("");
  const manage = can("lots.release");
  const rows = list.data?.results ?? [];
  if (!manage && !rows.length) return null;
  const save = async () => {
    try {
      await api(v.id ? `/evaluation-forms/${v.id}/` : "/evaluation-forms/", { method: v.id ? "PATCH" : "POST", body: { ...v, product: v.product || null, category: v.category || null } });
      toast("ok", "Formulario guardado."); setV(null); qc.invalidateQueries({ queryKey: ["evaluation-forms"] });
    } catch (e) { setError((e as Error).message); }
  };
  return (
    <section className="mt-8">
      <PageHeader title="Formularios de evaluación" subtitle="Criterios por tipo de reactivo. Se aplica el del producto; si no hay, el de su categoría (o superior); si no, el general.">
        {manage && <Button variant="secondary" onClick={() => { setError(""); setV({ name: "", product: "", category: "", methodology: "", acceptance_criteria: "", criteria: [], is_active: true }); }}><Plus size={16} />Nuevo formulario</Button>}
      </PageHeader>
      <DataTable rows={rows} loading={list.isLoading} rowKey={(r) => r.id} empty="Sin formularios: las evaluaciones usan texto libre." columns={[
        { header: "Nombre", cell: (r) => r.name },
        { header: "Aplica a", cell: (r) => r.product_name ? `Producto: ${r.product_name}` : r.category_name ? `Categoría: ${r.category_name}` : "General" },
        { header: "Criterios", className: "text-right", cell: (r) => r.criteria.length },
        { header: "Estado", cell: (r) => <StateBadge state={r.is_active ? "approved" : "inactive"} label={r.is_active ? "Activo" : "Inactivo"} /> },
        ...(manage ? [{ header: "", className: "text-right", cell: (r: any) => <Button variant="ghost" onClick={() => { setError(""); setV({ ...r, product: r.product ?? "", category: r.category ?? "" }); }}>Editar</Button> }] : []),
      ]} />
      {v && (
        <Modal title={v.id ? "Editar formulario" : "Nuevo formulario de evaluación"} onClose={() => setV(null)} wide>
          <div className="space-y-3">
            <div className="grid gap-3 sm:grid-cols-3">
              <Field label="Nombre" required><input name="form_name" className="input" value={v.name} onChange={(e) => setV({ ...v, name: e.target.value })} /></Field>
              <Field label="Producto"><select className="input" value={v.product} onChange={(e) => setV({ ...v, product: e.target.value, category: "" })}><option value="">—</option>{products.map((p: any) => <option key={p.id} value={p.id}>{p.name}</option>)}</select></Field>
              <Field label="o categoría"><select className="input" value={v.category} onChange={(e) => setV({ ...v, category: e.target.value, product: "" })}><option value="">—</option>{categories.map((c: any) => <option key={c.id} value={c.id}>{c.full_name}</option>)}</select></Field>
              <Field label="Metodología sugerida" className="sm:col-span-3"><input className="input" value={v.methodology} onChange={(e) => setV({ ...v, methodology: e.target.value })} /></Field>
              <Field label="Criterios de aceptación (texto para el informe)" className="sm:col-span-3"><textarea className="input" rows={2} value={v.acceptance_criteria} onChange={(e) => setV({ ...v, acceptance_criteria: e.target.value })} /></Field>
            </div>
            <CriteriaEditor value={v.criteria} onChange={(criteria) => setV({ ...v, criteria })} />
            <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={v.is_active} onChange={(e) => setV({ ...v, is_active: e.target.checked })} />Activo</label>
            <ErrorNote>{error}</ErrorNote>
            <div className="flex justify-end gap-2"><Button variant="secondary" onClick={() => setV(null)}>Cancelar</Button><Button disabled={!v.name} onClick={save}>Guardar</Button></div>
          </div>
        </Modal>
      )}
    </section>
  );
}

export default function Quality() {
  const { can } = useAuth();
  const qc = useQueryClient();
  const [f, setF] = useFilters("quality", { search: "", status: "", page: "1" });
  const list = useList<any>("quality-evaluations", f);
  const [open, setOpen] = useState<any>(null);
  const refresh = () => ["quality-evaluations", "lots", "stock", "dashboard"].forEach((k) => qc.invalidateQueries({ queryKey: [k] }));
  return (
    <div>
      <PageHeader title="Control de calidad" subtitle="Evaluación de lotes nuevos y liberación por el supervisor.">
        {can("lots.evaluate") && <Button onClick={() => setOpen({})}><Plus size={16} />Nueva evaluación</Button>}
      </PageHeader>
      <div className="mb-3 flex flex-wrap gap-2">
        <input className="input max-w-xs" placeholder="N.º, producto o lote" value={f.search} onChange={(e) => setF({ search: e.target.value })} aria-label="Buscar" />
        <select className="input w-auto" value={f.status} onChange={(e) => setF({ status: e.target.value })} aria-label="Estado"><option value="">Todos los estados</option>{Object.entries(STATUS).map(([k, x]) => <option key={k} value={k}>{x[1]}</option>)}</select>
      </div>
      {list.isError && <ErrorNote>{(list.error as Error).message}</ErrorNote>}
      <DataTable rows={list.data?.results ?? []} loading={list.isLoading} rowKey={(r) => r.id} empty="No hay evaluaciones registradas." columns={[
        { header: "N.º", cell: (r) => <button className="font-mono text-primary hover:underline" onClick={() => setOpen(r)}>{r.number}</button> },
        { header: "Producto", cell: (r) => <div><div className="font-medium">{r.product_name}</div><div className="text-xs text-slate-500">Lote {r.lot_number}</div></div> },
        { header: "Fecha", cell: (r) => fmtDate(r.evaluated_at) },
        { header: "Metodología", cell: (r) => r.methodology || "—" },
        { header: "Responsable", cell: (r) => r.evaluator_name },
        { header: "Revisó", cell: (r) => r.reviewed_by_name ?? "—" },
        { header: "Estado", cell: (r) => <StateBadge state={STATUS[r.status][0]} label={STATUS[r.status][1]} /> },
      ]} />
      <Pagination page={Number(f.page)} count={list.data?.count ?? 0} onPage={(p) => setF({ page: String(p) })} />
      <Forms />
      {open && <Evaluation ev={open} onClose={() => setOpen(null)} onDone={refresh} />}
    </div>
  );
}
