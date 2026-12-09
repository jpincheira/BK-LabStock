import { useQuery, useQueryClient } from "@tanstack/react-query";
import { History, Pencil, Printer, ShieldCheck } from "lucide-react";
import { useState } from "react";
import { api, fmtDate, fmtDateTime, fmtQty } from "../api";
import { useAuth } from "../auth";
import { Attachments } from "../components/Attachments";
import { useFilters, useList, useOptions } from "../hooks";
import { Button, DataTable, ErrorNote, Field, Modal, PageHeader, Pagination, StateBadge, stockState, useToast } from "../ui";

function Trace({ lot, onClose }: { lot: any; onClose: () => void }) {
  const { can } = useAuth();
  const q = useQuery({ queryKey: ["lot-trace", lot.id], queryFn: () => api(`/lots/${lot.id}/trace/`) });
  return (
    <Modal title={`Trazabilidad · ${lot.product_name} · lote ${lot.lot_number}`} onClose={onClose} wide>
      {q.isError && <ErrorNote>{(q.error as Error).message}</ErrorNote>}
      {q.data && (
        <div className="space-y-4 text-sm">
          <div>
            <h3 className="mb-1 font-semibold">Existencias actuales</h3>
            {q.data.balances.filter((b: any) => Number(b.quantity) > 0).length
              ? <ul>{q.data.balances.filter((b: any) => Number(b.quantity) > 0).map((b: any) => <li key={b.id}>{b.section_name} · {b.location_path}: <b>{fmtQty(b.quantity)}</b> {b.unit}</li>)}</ul>
              : <p className="text-slate-500">Sin existencias.</p>}
          </div>
          <div>
            <h3 className="mb-1 font-semibold">Movimientos ({q.data.movements.length})</h3>
            <DataTable rows={q.data.movements} rowKey={(m: any) => m.id} columns={[
              { header: "Fecha", cell: (m: any) => fmtDateTime(m.created_at) },
              { header: "Tipo", cell: (m: any) => m.type_label },
              { header: "Ubicación", cell: (m: any) => m.location_code },
              { header: "Cantidad", className: "text-right", cell: (m: any) => <span className="tabular-nums">{Number(m.quantity) > 0 ? "+" : ""}{fmtQty(m.quantity)}</span> },
              { header: "Saldo", className: "text-right", cell: (m: any) => <span className="tabular-nums">{fmtQty(m.balance_after)}</span> },
              { header: "Motivo", cell: (m: any) => m.reason_label || m.notes || "—" },
              { header: "Usuario", cell: (m: any) => m.username },
            ]} />
          </div>
          <Attachments entity="lot" id={lot.id} canManage={can("lots.manage")} kinds={["coa", "sds", "image", "other"]} title="Certificados y documentos del lote" />
        </div>
      )}
    </Modal>
  );
}

export default function Lots() {
  const { can } = useAuth();
  const toast = useToast();
  const qc = useQueryClient();
  const [f, setF] = useFilters("lots", { search: "", quality_status: "", in_stock: "1", expiring_days: "", expired: "", page: "1" });
  const list = useList<any>("lots", f);
  const [trace, setTrace] = useState<any>(null);
  const [status, setStatus] = useState<any>(null);
  const [edit, setEdit] = useState<any>(null);
  const [form, setForm] = useState<any>({});
  const [error, setError] = useState("");
  const [selected, setSelected] = useState<number[]>([]);
  const [labels, setLabels] = useState<any>(null);
  const templates = useOptions("label-templates", { kind: "lot", is_active: true });
  const fromTemplate = (t: any) => ({ width: String(Number(t.width_mm)), height: String(Number(t.height_mm)), copies: "1", sheet: t.sheet, template: String(t.id) });
  const printLabels = () => {
    const q = new URLSearchParams({ lots: selected.join(","), width: labels.width, height: labels.height, copies: labels.copies, sheet: labels.sheet ? "1" : "0", ...(labels.template ? { template: labels.template } : {}) });
    window.open(`/api/labels/?${q}`, "_blank", "noopener");
    setLabels(null);
  };
  const refresh = () => ["lots", "stock", "dashboard"].forEach((k) => qc.invalidateQueries({ queryKey: [k] }));

  const submitStatus = async () => {
    try {
      await api(`/lots/${status.id}/set-status/`, { method: "POST", body: form });
      toast("ok", "Estado del lote actualizado."); setStatus(null); refresh();
    } catch (e) { setError((e as Error).message); }
  };
  const submitEdit = async () => {
    try {
      const body: any = { opened_at: form.opened_at || null, reconstituted_at: form.reconstituted_at || null, notes: form.notes ?? "" };
      if (can("lots.edit_expiry") && form.expiry_date !== edit.expiry_date) body.expiry_date = form.expiry_date || null;
      await api(`/lots/${edit.id}/`, { method: "PATCH", body });
      toast("ok", "Lote actualizado."); setEdit(null); refresh();
    } catch (e) { setError((e as Error).message); }
  };

  return (
    <div>
      <PageHeader title="Lotes y vencimientos" subtitle="Estado de calidad, vencimiento efectivo y trazabilidad de cada lote.">
        <Button variant="secondary" disabled={!selected.length} onClick={() => { const t = templates.find((x: any) => x.is_default); setLabels(t ? fromTemplate(t) : { width: "50", height: "25", copies: "1", sheet: false, template: "" }); }}><Printer size={16} />Etiquetas ({selected.length})</Button>
      </PageHeader>
      <div className="mb-3 flex flex-wrap gap-2">
        <input className="input max-w-xs" placeholder="Lote, código interno o producto" value={f.search} onChange={(e) => setF({ search: e.target.value })} aria-label="Buscar" />
        <select className="input w-auto" value={f.quality_status} onChange={(e) => setF({ quality_status: e.target.value })} aria-label="Estado de calidad">
          <option value="">Todos los estados de calidad</option>
          <option value="pending">Pendiente de evaluación</option><option value="quarantine">En cuarentena</option>
          <option value="in_evaluation">En evaluación</option><option value="approved">Aprobado</option>
          <option value="rejected">Rechazado</option><option value="withdrawn">Retirado</option>
        </select>
        <select className="input w-auto" value={f.expired === "1" ? "expired" : f.expiring_days} onChange={(e) => (e.target.value === "expired" ? setF({ expired: "1", expiring_days: "" }) : setF({ expired: "", expiring_days: e.target.value }))} aria-label="Vencimiento">
          <option value="">Cualquier vencimiento</option>
          <option value="expired">Vencidos</option>
          {[7, 15, 30, 60, 90, 180].map((d) => <option key={d} value={d}>Vencen en {d} días</option>)}
        </select>
        <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={f.in_stock === "1"} onChange={(e) => setF({ in_stock: e.target.checked ? "1" : "0" })} />Solo con existencias</label>
      </div>
      {list.isError && <ErrorNote>{(list.error as Error).message}</ErrorNote>}
      <DataTable rows={list.data?.results ?? []} loading={list.isLoading} rowKey={(r) => r.id} columns={[
        { header: "Sel.", className: "w-8", cell: (r) => <input type="checkbox" aria-label={`Seleccionar lote ${r.lot_number}`} checked={selected.includes(r.id)} onChange={(e) => setSelected((x) => (e.target.checked ? [...x, r.id] : x.filter((i) => i !== r.id)))} /> },
        { header: "Producto", cell: (r) => <div><div className="font-medium">{r.product_name}</div><div className="font-mono text-xs text-slate-500">{r.product_code}</div></div> },
        { header: "Lote", cell: (r) => <div>{r.lot_number}<div className="font-mono text-xs text-slate-500">{r.internal_code}</div></div> },
        { header: "Recepción", cell: (r) => fmtDate(r.received_at) },
        { header: "Vencimiento efectivo", cell: (r) => <div className="whitespace-nowrap">{fmtDate(r.effective_expiry)}{r.effective_expiry !== r.expiry_date && r.expiry_date && <div className="text-xs text-slate-500">original {fmtDate(r.expiry_date)}</div>}</div> },
        { header: "Estado", cell: (r) => <StateBadge state={stockState(r.state, r.days_to_expiry)} /> },
        { header: "Existencias", className: "text-right", cell: (r) => <span className="tabular-nums">{fmtQty(r.total)}</span> },
        { header: "", className: "text-right whitespace-nowrap", cell: (r) => (<>
          {can("movements.view") && <button title="Trazabilidad" aria-label="Trazabilidad" onClick={() => setTrace(r)} className="rounded p-1.5 text-slate-500 hover:bg-slate-100 dark:hover:bg-slate-800"><History size={15} /></button>}
          {can("lots.manage") && <button title="Editar lote" aria-label="Editar lote" onClick={() => { setError(""); setForm({ expiry_date: r.expiry_date ?? "", opened_at: r.opened_at ?? "", reconstituted_at: r.reconstituted_at ?? "", notes: r.notes }); setEdit(r); }} className="rounded p-1.5 text-slate-500 hover:bg-slate-100 dark:hover:bg-slate-800"><Pencil size={15} /></button>}
          {can("lots.release") && r.allowed_transitions.length > 0 && <button title="Cambiar estado de calidad" aria-label="Cambiar estado de calidad" onClick={() => { setError(""); setForm({ status: "", notes: "" }); setStatus(r); }} className="rounded p-1.5 text-slate-500 hover:bg-slate-100 dark:hover:bg-slate-800"><ShieldCheck size={15} /></button>}
        </>) },
      ]} />
      <Pagination page={Number(f.page)} count={list.data?.count ?? 0} onPage={(p) => setF({ page: String(p) })} />
      {trace && <Trace lot={trace} onClose={() => setTrace(null)} />}
      {labels && (
        <Modal title={`Imprimir ${selected.length} etiqueta(s)`} onClose={() => setLabels(null)}>
          <div className="space-y-3">
            <p className="text-sm text-slate-600 dark:text-slate-400">Cada etiqueta incluye el producto y el identificador interno del lote en QR y código de barras; los demás datos dependen de la plantilla (Listas y catálogos → Plantillas de etiqueta).</p>
            <Field label="Plantilla"><select name="label_template" className="input" value={labels.template} onChange={(e) => { const t = templates.find((x: any) => String(x.id) === e.target.value); setLabels(t ? fromTemplate(t) : { ...labels, template: "" }); }}><option value="">Estándar (lote, vencimiento, referencia, apertura)</option>{templates.map((t: any) => <option key={t.id} value={t.id}>{t.name}</option>)}</select></Field>
            <div className="grid grid-cols-3 gap-3">
              <Field label="Ancho (mm)"><input type="number" min="20" max="150" className="input" value={labels.width} onChange={(e) => setLabels({ ...labels, width: e.target.value })} /></Field>
              <Field label="Alto (mm)"><input type="number" min="12" max="150" className="input" value={labels.height} onChange={(e) => setLabels({ ...labels, height: e.target.value })} /></Field>
              <Field label="Copias"><input type="number" min="1" max="50" className="input" value={labels.copies} onChange={(e) => setLabels({ ...labels, copies: e.target.value })} /></Field>
            </div>
            <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={labels.sheet} onChange={(e) => setLabels({ ...labels, sheet: e.target.checked })} />Hoja A4 para impresora convencional (sin marcar: una etiqueta por página, para impresora térmica)</label>
            <div className="flex justify-end gap-2"><Button variant="secondary" onClick={() => setLabels(null)}>Cancelar</Button><Button onClick={printLabels}>Generar PDF</Button></div>
          </div>
        </Modal>
      )}
      {status && (
        <Modal title={`Estado de calidad · lote ${status.lot_number}`} onClose={() => setStatus(null)}>
          <div className="space-y-3">
            <p className="text-sm">Estado actual: <StateBadge state={status.quality_status} /></p>
            <Field label="Nuevo estado" required>
              <select className="input" name="status" value={form.status} onChange={(e) => setForm({ ...form, status: e.target.value })}>
                <option value="">— Seleccione —</option>
                {status.allowed_transitions.map((t: any) => <option key={t.value} value={t.value}>{t.label}</option>)}
              </select>
            </Field>
            <Field label="Observaciones"><textarea className="input" rows={2} value={form.notes} onChange={(e) => setForm({ ...form, notes: e.target.value })} /></Field>
            {["rejected", "withdrawn"].includes(form.status) && <p className="text-sm text-red-700 dark:text-red-300">Este cambio bloquea el consumo del lote y no puede deshacerse.</p>}
            <ErrorNote>{error}</ErrorNote>
            <div className="flex justify-end gap-2"><Button variant="secondary" onClick={() => setStatus(null)}>Cancelar</Button><Button disabled={!form.status} onClick={submitStatus}>Confirmar cambio</Button></div>
          </div>
        </Modal>
      )}
      {edit && (
        <Modal title={`Editar lote ${edit.lot_number}`} onClose={() => setEdit(null)}>
          <div className="space-y-3">
            <Field label="Fecha de vencimiento" hint={can("lots.edit_expiry") ? "El cambio queda registrado en auditoría." : "Requiere el permiso «Modificar fechas de vencimiento»."}>
              <input type="date" className="input" disabled={!can("lots.edit_expiry")} value={form.expiry_date} onChange={(e) => setForm({ ...form, expiry_date: e.target.value })} />
            </Field>
            <Field label="Fecha de apertura" hint="Acorta el vencimiento efectivo según la estabilidad del producto."><input type="date" className="input" value={form.opened_at} onChange={(e) => setForm({ ...form, opened_at: e.target.value })} /></Field>
            <Field label="Fecha de reconstitución"><input type="date" className="input" value={form.reconstituted_at} onChange={(e) => setForm({ ...form, reconstituted_at: e.target.value })} /></Field>
            <Field label="Observaciones"><textarea className="input" rows={2} value={form.notes} onChange={(e) => setForm({ ...form, notes: e.target.value })} /></Field>
            <ErrorNote>{error}</ErrorNote>
            <div className="flex justify-end gap-2"><Button variant="secondary" onClick={() => setEdit(null)}>Cancelar</Button><Button onClick={submitEdit}>Guardar</Button></div>
          </div>
        </Modal>
      )}
    </div>
  );
}
