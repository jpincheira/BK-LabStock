import { useQueryClient } from "@tanstack/react-query";
import { FileText, Plus } from "lucide-react";
import { FormEvent, useState } from "react";
import { api, fmtDate, fmtDateTime } from "../api";
import { useAuth } from "../auth";
import { useFilters, useList, useOptions } from "../hooks";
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
  const body = () => ({ ...Object.fromEntries(["methodology", "evaluated_at", ...TEXTS.map((t) => t[0])].map((k) => [k, v[k]])), reference_lot: v.reference_lot || null });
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
          {TEXTS.map(([k, label]) => <Field key={k} label={label} className={k === "notes" ? "sm:col-span-2" : ""}><textarea name={k} className="input" rows={2} disabled={!editable} value={v[k]} onChange={(e) => setV({ ...v, [k]: e.target.value })} /></Field>)}
        </div>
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
      {open && <Evaluation ev={open} onClose={() => setOpen(null)} onDone={refresh} />}
    </div>
  );
}
