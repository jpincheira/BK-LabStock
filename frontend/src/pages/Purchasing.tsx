import { useQuery, useQueryClient } from "@tanstack/react-query";
import { FileText, Mail, Plus, Trash2 } from "lucide-react";
import { FormEvent, useState } from "react";
import { Link } from "react-router-dom";
import { api, ApiError, fmtDate, fmtDateTime, fmtMoney, fmtQty } from "../api";
import { useAuth } from "../auth";
import { Attachments } from "../components/Attachments";
import { useFilters, useList, useOptions } from "../hooks";
import { Button, DataTable, ErrorNote, Field, Modal, PageHeader, Pagination, StateBadge, useToast } from "../ui";

// 1.5.0: el valor «approved» se conserva en la base de datos y se muestra como «Emitida».
export const ORD: Record<string, [string, string]> = { draft: ["inactive", "Borrador"], pending_approval: ["warning", "Pendiente de autorización"], approved: ["approved", "Emitida"], sent: ["pending", "Enviada al proveedor"], confirmed: ["pending", "Enviada al proveedor (confirmada)"], partially_received: ["expiring", "Recepción parcial"], received: ["available", "Recepción completa"], cancelled: ["inactive", "Cancelada"] };
const RECEIVABLE = ["approved", "sent", "confirmed", "partially_received"];
type Line = { key: number; product: string; quantity: string; unit_price?: string };
const line = (): Line => ({ key: Math.random(), product: "", quantity: "", unit_price: "" });

function Lines({ lines, setLines, products, prices }: { lines: Line[]; setLines: (f: (x: Line[]) => Line[]) => void; products: any[]; prices?: boolean }) {
  const upd = (i: number, patch: Partial<Line>) => setLines((xs) => xs.map((x, j) => (j === i ? { ...x, ...patch } : x)));
  return (
    <div className="space-y-2">
      {lines.map((l, i) => (
        <div key={l.key} className="flex gap-2" data-line={i}>
          <select className="input" aria-label="Producto" value={l.product} onChange={(e) => upd(i, { product: e.target.value })}><option value="">— Producto —</option>{products.map((p: any) => <option key={p.id} value={p.id}>{p.internal_code} · {p.name}</option>)}</select>
          <input className="input w-28" type="number" min="0.001" step="any" placeholder="Cant." aria-label="Cantidad" value={l.quantity} onChange={(e) => upd(i, { quantity: e.target.value })} />
          {prices && <input className="input w-32" type="number" min="0" step="any" placeholder="Precio unit." aria-label="Precio unitario" value={l.unit_price} onChange={(e) => upd(i, { unit_price: e.target.value })} />}
          <button type="button" aria-label="Quitar fila" onClick={() => setLines((xs) => xs.filter((_, j) => j !== i))} className="rounded p-2 text-slate-500 hover:bg-slate-100 dark:hover:bg-slate-800"><Trash2 size={16} /></button>
        </div>
      ))}
      <Button variant="secondary" onClick={() => setLines((xs) => [...xs, line()])}><Plus size={16} />Agregar producto</Button>
    </div>
  );
}

function NewOrder({ onClose, onDone }: { onClose: () => void; onDone: () => void }) {
  const toast = useToast();
  const suppliers = useOptions("suppliers", { is_active: true });
  const products = useOptions("products", { is_active: true });
  // Cantidades autorizadas aún no ordenadas (una misma cantidad aprobada no se compra dos veces).
  const approved = useQuery({ queryKey: ["purchasable-items"], queryFn: () => api<any[]>("/purchase-purchasable-items/") }).data ?? [];
  const [v, setV] = useState<any>({ supplier: "", currency: "CLP", expected_date: "", quotation_reference: "", notes: "" });
  const [picked, setPicked] = useState<number[]>([]);
  const [lines, setLines] = useState<Line[]>([]);
  const [error, setError] = useState("");
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    try {
      const r = await api("/purchase-orders/", { method: "POST", body: { ...v, expected_date: v.expected_date || null, request_items: picked, items: lines.filter((l) => l.product).map((l) => ({ product: l.product, quantity: l.quantity, unit_price: l.unit_price === "" ? null : l.unit_price })) } });
      toast("ok", r.status === "approved" ? `Orden ${r.number} emitida.` : r.status === "pending_approval" ? `Orden ${r.number} creada: requiere autorización (${(r.authorization_reasons ?? []).map((x: any) => x.text).join("; ")}).` : `Orden ${r.number} creada en borrador.`); onDone(); onClose();
    } catch (err) { setError((err as Error).message); }
  };
  return (
    <Modal title="Nueva orden de compra" onClose={onClose} wide>
      <form onSubmit={submit} className="space-y-3">
        <div className="grid gap-3 sm:grid-cols-4">
          <Field label="Proveedor" required className="sm:col-span-2"><select name="supplier" className="input" required value={v.supplier} onChange={(e) => setV({ ...v, supplier: e.target.value })}><option value="">— Seleccione —</option>{suppliers.map((s: any) => <option key={s.id} value={s.id}>{s.trade_name || s.legal_name}</option>)}</select></Field>
          <Field label="Moneda"><select className="input" value={v.currency} onChange={(e) => setV({ ...v, currency: e.target.value })}>{["CLP", "USD", "EUR"].map((c) => <option key={c}>{c}</option>)}</select></Field>
          <Field label="Entrega estimada"><input type="date" className="input" value={v.expected_date} onChange={(e) => setV({ ...v, expected_date: e.target.value })} /></Field>
          <Field label="Cotización" className="sm:col-span-2"><input className="input" value={v.quotation_reference} onChange={(e) => setV({ ...v, quotation_reference: e.target.value })} /></Field>
          <Field label="Observaciones" className="sm:col-span-2"><input className="input" value={v.notes} onChange={(e) => setV({ ...v, notes: e.target.value })} /></Field>
        </div>
        <fieldset>
          <legend className="mb-1 text-xs font-semibold uppercase tracking-wide text-slate-500">Solicitudes aprobadas por consolidar</legend>
          {approved.filter((i: any) => i.in_catalog).map((i: any) => (
            <label key={i.id} className="flex items-center gap-2 py-0.5 text-sm"><input type="checkbox" checked={picked.includes(i.id)} onChange={(e) => setPicked((x) => (e.target.checked ? [...x, i.id] : x.filter((y) => y !== i.id)))} />{i.request_number} · {i.section} · {i.name} × {fmtQty(i.pending)} pendiente</label>
          ))}
          {!approved.some((i: any) => i.in_catalog) && <p className="text-sm text-slate-500">No hay cantidades aprobadas pendientes de ordenar. Para ordenar cantidades parciales use «Solicitudes aprobadas → Generar orden de compra».</p>}
        </fieldset>
        <fieldset><legend className="mb-1 text-xs font-semibold uppercase tracking-wide text-slate-500">Productos adicionales</legend><Lines lines={lines} setLines={setLines} products={products} prices /></fieldset>
        <ErrorNote>{error}</ErrorNote>
        <div className="flex justify-end gap-2"><Button variant="secondary" onClick={onClose}>Cancelar</Button><Button type="submit">Crear orden</Button></div>
      </form>
    </Modal>
  );
}

function EmailOrder({ order, onClose, onSent }: { order: any; onClose: () => void; onSent: (o: any) => void }) {
  const [v, setV] = useState({ to: order.supplier_email || "", message: "", mark_sent: order.status === "approved" });
  // 1.5.0: también se sugieren los contactos del proveedor que reciben órdenes.
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const send = async () => {
    setBusy(true); setError("");
    try { onSent(await api(`/purchase-orders/${order.id}/email/`, { method: "POST", body: v })); }
    catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  };
  return (
    <Modal title={`Enviar ${order.number} al proveedor`} onClose={onClose}>
      <div className="space-y-3">
        <Field label="Para" required hint="Correo del proveedor registrado. Puede agregar otros separados por comas."><input name="order_email_to" className="input" value={v.to} onChange={(e) => setV({ ...v, to: e.target.value })} /></Field>
        <Field label="Mensaje" hint="Vacío: se usa un mensaje estándar. La orden va adjunta en PDF."><textarea className="input" rows={4} value={v.message} onChange={(e) => setV({ ...v, message: e.target.value })} /></Field>
        {order.status === "approved" && <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={v.mark_sent} onChange={(e) => setV({ ...v, mark_sent: e.target.checked })} />Marcar la orden como enviada</label>}
        <ErrorNote>{error}</ErrorNote>
        <div className="flex justify-end gap-2"><Button variant="secondary" onClick={onClose}>Cancelar</Button><Button disabled={busy || !v.to} onClick={send}>{busy ? "Enviando…" : "Enviar"}</Button></div>
      </div>
    </Modal>
  );
}

export function NotifyPending({ order, onClose, onSent }: { order: any; onClose: () => void; onSent: () => void }) {
  const toast = useToast();
  const q = useQuery({ queryKey: ["notify-pending", order.id], queryFn: () => api<any>(`/purchase-orders/${order.id}/notify-pending/`) });
  const [v, setV] = useState<any>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [confirming, setConfirming] = useState<null | { force: boolean; message: string }>(null);
  const d = q.data;
  if (d && !v) setV({ to: d.to, cc: "", subject: d.subject, body: d.body, attach_pdf: true });
  const send = async (force: boolean) => {
    setBusy(true); setError("");
    try {
      await api(`/purchase-orders/${order.id}/notify-pending/`, { method: "POST", body: { ...v, force } });
      toast("ok", `Aviso enviado a ${v.to}.`); onSent(); onClose();
    } catch (e) {
      if (e instanceof ApiError && e.data?.confirm === "duplicate_notification") setConfirming({ force: true, message: e.message });
      else setError((e as Error).message);
    } finally { setBusy(false); }
  };
  const addContact = (email: string) => setV((x: any) => {
    const list = String(x.to || "").split(",").map((s: string) => s.trim()).filter(Boolean);
    return list.some((s: string) => s.toLowerCase() === email.toLowerCase()) ? x : { ...x, to: [...list, email].join(", ") };
  });
  return (
    <Modal title={`Notificar productos pendientes · ${order.number}`} onClose={onClose} wide>
      {q.isError ? <ErrorNote>{(q.error as Error).message}</ErrorNote> : !d || !v ? <p>Preparando el aviso…</p> : (
        <div className="space-y-3 text-sm">
          <p className="text-slate-500">Revise y edite el correo antes de enviarlo. Nada se envía automáticamente. Última recepción: {d.last_receipt ? fmtDate(d.last_receipt) : "sin recepciones"}.</p>
          <Field label="Para" required hint="Separe varios correos con comas.">
            <input className="input" value={v.to} onChange={(e) => setV({ ...v, to: e.target.value })} />
          </Field>
          {d.contacts.length > 0 && <div className="flex flex-wrap gap-1.5">{d.contacts.map((c: any) => <button type="button" key={c.email} onClick={() => addContact(c.email)} className="rounded-full border border-slate-300 px-2 py-0.5 text-xs hover:bg-slate-100 dark:border-slate-700 dark:hover:bg-slate-800" title={c.role}>+ {c.name ? `${c.name} · ` : ""}{c.email}</button>)}</div>}
          {!d.contacts.length && <p className="text-amber-700">El proveedor no tiene correo ni contactos registrados. Escriba el destinatario o regístrelo en Proveedores.</p>}
          <Field label="Copia (CC)"><input className="input" value={v.cc} onChange={(e) => setV({ ...v, cc: e.target.value })} /></Field>
          <Field label="Asunto" required><input className="input" value={v.subject} onChange={(e) => setV({ ...v, subject: e.target.value })} /></Field>
          <Field label="Mensaje" hint="La tabla de productos pendientes se envía con formato en el correo."><textarea className="input font-mono text-xs" rows={14} value={v.body} onChange={(e) => setV({ ...v, body: e.target.value })} /></Field>
          <label className="flex items-center gap-2"><input type="checkbox" checked={v.attach_pdf} onChange={(e) => setV({ ...v, attach_pdf: e.target.checked })} />Adjuntar la orden de compra en PDF</label>
          {d.history.length > 0 && (
            <details className="rounded border border-slate-200 p-2 dark:border-slate-700"><summary className="cursor-pointer text-xs font-semibold uppercase text-slate-500">Comunicaciones anteriores ({d.history.length})</summary>
              <ul className="mt-2 space-y-1 text-xs">{d.history.map((c: any) => <li key={c.id}>{fmtDateTime(c.sent_at)} · {c.kind_label} · {c.to} · {c.sent_by}{c.status === "failed" && <span className="text-red-600"> · falló: {c.error}</span>}</li>)}</ul>
            </details>
          )}
          <ErrorNote>{error}</ErrorNote>
          {confirming ? (
            <div className="rounded border border-amber-300 bg-amber-50 p-3 dark:bg-amber-950/40">
              <p className="mb-2">{confirming.message}</p>
              <div className="flex justify-end gap-2"><Button variant="secondary" onClick={() => setConfirming(null)}>No enviar</Button><Button disabled={busy} onClick={() => send(true)}>Enviar de todos modos</Button></div>
            </div>
          ) : (
            <div className="flex justify-end gap-2"><Button variant="secondary" onClick={onClose}>Cancelar</Button>
              <Button disabled={busy || !v.to.trim() || !v.subject.trim()} onClick={() => { if (window.confirm(`¿Enviar el aviso de productos pendientes a ${v.to}?`)) send(false); }}><Mail size={15} />{busy ? "Enviando…" : "Enviar aviso"}</Button></div>
          )}
        </div>
      )}
    </Modal>
  );
}

function CancelPending({ order, item, onClose, onDone }: { order: any; item: any; onClose: () => void; onDone: (o: any) => void }) {
  const [v, setV] = useState({ quantity: String(Number(item.pending_quantity)), reason: "" });
  const [error, setError] = useState("");
  const submit = async () => {
    try { onDone(await api(`/purchase-orders/${order.id}/cancel-pending/`, { method: "POST", body: { item: item.id, ...v } })); }
    catch (e) { setError((e as Error).message); }
  };
  return (
    <Modal title={`Cancelar cantidad pendiente · ${item.product_name}`} onClose={onClose}>
      <div className="space-y-3 text-sm">
        <p className="text-slate-500">Úselo cuando el proveedor no entregará el saldo (descontinuado, sin stock, etc.). La cantidad cancelada deja de esperarse en la recepción y la solicitud de origen podrá cerrarse.</p>
        <Field label={`Cantidad a cancelar (pendiente: ${fmtQty(item.pending_quantity)})`} required><input type="number" min="0.001" step="any" max={item.pending_quantity} className="input" value={v.quantity} onChange={(e) => setV({ ...v, quantity: e.target.value })} /></Field>
        <Field label="Justificación" required><textarea className="input" rows={3} value={v.reason} onChange={(e) => setV({ ...v, reason: e.target.value })} /></Field>
        <ErrorNote>{error}</ErrorNote>
        <div className="flex justify-end gap-2"><Button variant="secondary" onClick={onClose}>Volver</Button><Button disabled={!v.reason.trim() || !(Number(v.quantity) > 0)} onClick={submit}>Cancelar pendiente</Button></div>
      </div>
    </Modal>
  );
}

function EditItems({ order, onClose, onDone }: { order: any; onClose: () => void; onDone: (o: any) => void }) {
  const products = useOptions("products", { is_active: true });
  const [rows, setRows] = useState<any[]>(order.items.map((i: any) => ({ id: i.id, product_name: i.product_name, quantity: String(Number(i.quantity)), unit_price: i.unit_price ?? "", min: Number(i.received_quantity) + Number(i.cancelled_quantity), allocated: i.requests?.length > 0 })));
  const [extra, setExtra] = useState<Line[]>([]);
  const [notes, setNotes] = useState("");
  const [error, setError] = useState("");
  const save = async () => {
    try {
      const lines = [...rows.map((r) => r.delete ? { id: r.id, delete: true } : { id: r.id, quantity: r.quantity, unit_price: r.unit_price === "" ? null : r.unit_price }),
        ...extra.filter((l) => l.product).map((l) => ({ product: l.product, quantity: l.quantity, unit_price: l.unit_price === "" ? null : l.unit_price }))];
      onDone(await api(`/purchase-orders/${order.id}/update-items/`, { method: "POST", body: { lines, notes } }));
    } catch (e) { setError((e as Error).message); }
  };
  return (
    <Modal title={`Editar productos · ${order.number}`} onClose={onClose} wide>
      <div className="space-y-3 text-sm">
        <p className="text-slate-500">Superar la cantidad aprobada en las solicitudes o el precio estimado exige autorización: la orden vuelve a «Pendiente de autorización».</p>
        {rows.map((r, i) => (
          <div key={r.id} className={`flex items-center gap-2 ${r.delete ? "opacity-50 line-through" : ""}`}>
            <span className="flex-1">{r.product_name}{r.allocated && <span className="ml-1 text-xs text-slate-500">(desde solicitud)</span>}</span>
            <input className="input w-28" type="number" min={r.min || 0.001} step="any" aria-label="Cantidad" value={r.quantity} disabled={r.delete} onChange={(e) => setRows(rows.map((x, j) => (j === i ? { ...x, quantity: e.target.value } : x)))} />
            <input className="input w-32" type="number" min="0" step="any" aria-label="Precio unitario" placeholder="Precio unit." value={r.unit_price} disabled={r.delete} onChange={(e) => setRows(rows.map((x, j) => (j === i ? { ...x, unit_price: e.target.value } : x)))} />
            {r.min === 0 && <button type="button" aria-label="Quitar" className="rounded p-2 text-slate-500 hover:bg-slate-100" onClick={() => setRows(rows.map((x, j) => (j === i ? { ...x, delete: !x.delete } : x)))}><Trash2 size={16} /></button>}
          </div>
        ))}
        <Lines lines={extra} setLines={setExtra} products={products} prices />
        <Field label="Motivo del cambio"><input className="input" value={notes} onChange={(e) => setNotes(e.target.value)} /></Field>
        <ErrorNote>{error}</ErrorNote>
        <div className="flex justify-end gap-2"><Button variant="secondary" onClick={onClose}>Cancelar</Button><Button onClick={save}>Guardar cambios</Button></div>
      </div>
    </Modal>
  );
}

function OrderReceptions({ order, onChanged }: { order: any; onChanged: () => void }) {
  const { can } = useAuth();
  const toast = useToast();
  const q = useQuery({ queryKey: ["order-receptions", order.id], queryFn: () => api<any[]>(`/purchase-orders/${order.id}/receptions/`) });
  const annul = async (r: any) => {
    const justification = window.prompt(`Anular la recepción ${r.number}: se revertirá el stock ingresado y se recalcularán la orden y las solicitudes. Indique la justificación:`);
    if (!justification?.trim()) return;
    try { await api(`/receipts/${r.id}/annul/`, { method: "POST", body: { justification } }); toast("ok", `Recepción ${r.number} anulada.`); q.refetch(); onChanged(); }
    catch (e) { toast("error", (e as Error).message); }
  };
  if (!q.data?.length) return null;
  return (
    <div>
      <h4 className="mb-1 text-xs font-semibold uppercase tracking-wide text-slate-500">Recepciones</h4>
      <ul className="divide-y divide-slate-100 rounded border border-slate-200 dark:divide-slate-800 dark:border-slate-700">
        {q.data.map((r) => (
          <li key={r.id} className={`flex flex-wrap items-center gap-2 px-3 py-1.5 ${r.annulled_at ? "text-slate-400 line-through" : ""}`}>
            <span className="font-mono">{r.number}</span><span>{fmtDate(r.received_at)}</span><span>{r.received_by}</span>{r.document_number && <span>Doc. {r.document_number}</span>}
            <span className="text-xs">{r.items.map((i: any) => `${i.product} (${i.lot}) × ${fmtQty(i.quantity)}`).join("; ")}</span>
            {r.annulled_at ? <span className="ml-auto text-xs no-underline">Anulada: {r.annul_reason}</span>
              : can("receipts.annul") && <button className="ml-auto text-xs text-red-600 hover:underline" onClick={() => annul(r)}>Anular</button>}
          </li>
        ))}
      </ul>
    </div>
  );
}

function OrderDetail({ id, onClose, onDone }: { id: number; onClose: () => void; onDone: () => void }) {
  const { can } = useAuth();
  const toast = useToast();
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["purchase-order", id], queryFn: () => api(`/purchase-orders/${id}/`) });
  const [error, setError] = useState("");
  const [dialog, setDialog] = useState<null | "email" | "notify" | "edit" | { cancel: any }>(null);
  const o = q.data;
  const set = (r: any) => { qc.setQueryData(["purchase-order", id], r); onDone(); };
  const act = async (action: string, msg: string, notes = "") => { try { set(await api(`/purchase-orders/${id}/transition/`, { method: "POST", body: { action, notes } })); toast("ok", msg); setError(""); } catch (e) { setError((e as Error).message); } };
  if (!o) return <Modal title="Orden de compra" onClose={onClose} wide>Cargando…</Modal>;
  const m = can("purchasing.manage"), auth = can("purchasing.authorize_orders|purchasing.approve"), prices = can("products.view_prices");
  const notify = can("purchasing.notify_suppliers") && RECEIVABLE.includes(o.status) && o.has_pending;
  const people: [string, string][] = [
    ["Creó", o.created_by_name],
    ...(o.approved_by_name ? [["Autorizó", `${o.approved_by_name} · ${fmtDateTime(o.approved_at)}`] as [string, string]] : []),
    ["Emitió", o.issued_by_name ? `${o.issued_by_name} · ${fmtDateTime(o.issued_at)}` : "—"],
    ["Envió al proveedor", o.sent_by_name || o.sent_at ? `${o.sent_by_name ?? "—"} · ${fmtDateTime(o.sent_at)}` : "—"],
    ["Origen", o.origin === "request" ? "Solicitudes aprobadas" : "Orden directa"],
    ["Entrega estimada", fmtDate(o.expected_date)], ["Cotización", o.quotation_reference || "—"],
    ...(o.last_receipt_at ? [["Última recepción", fmtDate(o.last_receipt_at)] as [string, string]] : []),
    ...(prices ? [["Total", fmtMoney(o.total, o.currency)] as [string, string]] : []),
  ];
  return (
    <Modal title={`Orden de compra ${o.number}`} onClose={onClose} wide>
      <div className="space-y-3 text-sm">
        <div className="flex flex-wrap items-center gap-3"><StateBadge state={ORD[o.status][0]} label={ORD[o.status][1]} />{o.is_late && <StateBadge state="expired" label="Entrega atrasada" />}<span>{o.supplier_name}</span></div>
        {o.status === "pending_approval" && o.authorization_reasons?.length > 0 && (
          <div className="rounded border border-amber-300 bg-amber-50 p-2 text-amber-900 dark:bg-amber-950/40 dark:text-amber-200">
            <b>Requiere autorización:</b><ul className="ml-5 list-disc">{o.authorization_reasons.map((r: any) => <li key={r.code + r.text}>{r.text}</li>)}</ul>
          </div>
        )}
        {o.status === "cancelled" && o.cancel_reason && <p className="text-slate-500">Motivo de cancelación: {o.cancel_reason}</p>}
        <dl className="grid grid-cols-2 gap-x-6 gap-y-1 sm:grid-cols-4">
          {people.map(([k, val]) => <div key={k}><dt className="text-xs text-slate-500">{k}</dt><dd>{val}</dd></div>)}
        </dl>
        <DataTable rows={o.items} rowKey={(i: any) => i.id} columns={[
          { header: "Producto", cell: (i: any) => <span><span className="font-mono text-xs text-slate-500">{i.product_code}</span> {i.product_name}{(i.brand || i.catalog_number) && <span className="block text-xs text-slate-500">{[i.brand, i.catalog_number].filter(Boolean).join(" · ")}</span>}</span> },
          { header: "Solicitud · aprobó", cell: (i: any) => i.requests?.length ? i.requests.map((r: any) => <div key={r.request} className="text-xs"><Link className="font-mono text-primary hover:underline" to={`/solicitudes/${r.request}`}>{r.number}</Link> · {r.section} · {fmtQty(r.quantity)}{r.approved_by && <span className="text-slate-500"> · aprobó {r.approved_by}</span>}</div>) : <span className="text-xs text-slate-500">Directa</span> },
          { header: "Ordenado", className: "text-right", cell: (i: any) => fmtQty(i.quantity) },
          { header: "Recibido", className: "text-right", cell: (i: any) => fmtQty(i.received_quantity) },
          { header: "Cancelado", className: "text-right", cell: (i: any) => Number(i.cancelled_quantity) ? <span title={i.cancel_reason}>{fmtQty(i.cancelled_quantity)}</span> : "—" },
          { header: "Pendiente", className: "text-right", cell: (i: any) => <span className={Number(i.pending_quantity) > 0 ? "font-medium text-amber-700 dark:text-amber-300" : "text-green-700 dark:text-green-400"}>{fmtQty(i.pending_quantity)}</span> },
          ...(prices ? [{ header: "Precio unit.", className: "text-right", cell: (i: any) => fmtMoney(i.unit_price, o.currency) }] : []),
          ...(m && RECEIVABLE.includes(o.status) ? [{ header: "", cell: (i: any) => Number(i.pending_quantity) > 0 && <button className="text-xs text-slate-500 hover:text-red-600 hover:underline" onClick={() => setDialog({ cancel: i })}>Cancelar pendiente</button> }] : []),
        ]} />
        <OrderReceptions order={o} onChanged={() => { q.refetch(); onDone(); }} />
        <Attachments entity="purchase_order" id={o.id} canManage={m} kinds={["quote", "invoice", "delivery_note", "other"]} />
        {RECEIVABLE.includes(o.status) && <p className="text-slate-500">Para recibir esta orden use <Link className="text-primary underline" to="/ingresos/recepcion">Recepción por escaneo</Link> con el motivo «Compra» y seleccione la orden.</p>}
        <ErrorNote>{error}</ErrorNote>
        <div className="flex flex-wrap justify-end gap-2">
          <Button variant="secondary" onClick={onClose}>Cerrar</Button>
          <Button variant="secondary" onClick={() => window.open(`/api/purchase-orders/${id}/pdf/`, "_blank", "noopener")}><FileText size={15} />PDF</Button>
          {m && ["draft", "pending_approval", "approved"].includes(o.status) && <Button variant="secondary" onClick={() => setDialog("edit")}>Editar productos</Button>}
          {notify && <Button variant="secondary" onClick={() => setDialog("notify")}><Mail size={15} />Notificar productos pendientes al proveedor</Button>}
          {m && RECEIVABLE.includes(o.status) && <Button variant="secondary" onClick={() => setDialog("email")}><Mail size={15} />Enviar OC por correo</Button>}
          {m && ["draft", "pending_approval", "approved", "sent", "confirmed"].includes(o.status) && <Button variant="secondary" onClick={() => { const r = window.prompt("Motivo de la cancelación de la orden:"); if (r?.trim()) act("cancel", "Orden cancelada.", r); }}>Cancelar orden</Button>}
          {m && o.status === "draft" && <Button onClick={() => act("issue", "Orden procesada.")}>Emitir orden</Button>}
          {auth && o.status === "pending_approval" && <Button variant="secondary" onClick={() => act("return_to_draft", "Orden devuelta a borrador.")}>Devolver a borrador</Button>}
          {auth && o.status === "pending_approval" && <Button onClick={() => act("approve", "Orden autorizada y emitida.")}>Autorizar y emitir</Button>}
          {m && o.status === "approved" && <Button onClick={() => act("mark_sent", "Orden marcada como enviada al proveedor.")}>Marcar como enviada al proveedor</Button>}
        </div>
      </div>
      {dialog === "email" && <EmailOrder order={o} onClose={() => setDialog(null)} onSent={(r) => { setDialog(null); set(r); toast("ok", `Orden enviada a ${r.emailed_to}.`); }} />}
      {dialog === "notify" && <NotifyPending order={o} onClose={() => setDialog(null)} onSent={() => q.refetch()} />}
      {dialog === "edit" && <EditItems order={o} onClose={() => setDialog(null)} onDone={(r) => { setDialog(null); set(r); toast("ok", r.status === "pending_approval" ? "Cambios guardados: la orden requiere autorización." : "Cambios guardados."); }} />}
      {dialog && typeof dialog === "object" && <CancelPending order={o} item={dialog.cancel} onClose={() => setDialog(null)} onDone={(r) => { setDialog(null); set(r); toast("ok", "Cantidad pendiente cancelada."); }} />}
    </Modal>
  );
}

export function PurchaseOrders() {
  const { can } = useAuth();
  const qc = useQueryClient();
  const [f, setF] = useFilters("purchase-orders", { search: "", status: "", page: "1", late: "" });
  const list = useList<any>("purchase-orders", f);
  const [creating, setCreating] = useState(false);
  const [openId, setOpenId] = useState<number | null>(null);
  const refresh = () => { ["purchase-orders", "purchase-requests", "purchasable-items", "purchase-counters"].forEach((k) => qc.invalidateQueries({ queryKey: [k] })); };
  return (
    <div>
      <PageHeader title="Órdenes de compra" subtitle="Solicitud aprobada → OC emitida → enviada al proveedor → recepción parcial o completa. Las órdenes directas pueden requerir autorización.">
        {can("purchasing.manage") && <Button onClick={() => setCreating(true)}><Plus size={16} />Nueva orden</Button>}
      </PageHeader>
      <div className="mb-3 flex flex-wrap gap-2">
        <input className="input max-w-xs" placeholder="N.º, proveedor o producto" value={f.search} onChange={(e) => setF({ search: e.target.value })} aria-label="Buscar" />
        <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={f.late === "1"} onChange={e => setF({ late: e.target.checked ? "1" : "" })}/>Solo atrasadas</label>
        <select className="input w-auto" value={f.status} onChange={(e) => setF({ status: e.target.value })} aria-label="Estado"><option value="">Todos los estados</option>{Object.entries(ORD).map(([k, x]) => <option key={k} value={k}>{x[1]}</option>)}</select>
      </div>
      {list.isError && <ErrorNote>{(list.error as Error).message}</ErrorNote>}
      <DataTable rows={list.data?.results ?? []} loading={list.isLoading} rowKey={(r) => r.id} empty="No hay órdenes de compra." columns={[
        { header: "N.º", cell: (r) => <button className="font-mono text-primary hover:underline" onClick={() => setOpenId(r.id)}>{r.number}</button> },
        { header: "Fecha", cell: (r) => fmtDateTime(r.created_at) },
        { header: "Proveedor", cell: (r) => r.supplier_name },
        { header: "Productos", cell: (r) => r.items.map((i: any) => `${i.product_name} × ${fmtQty(i.quantity)}`).join(", ") },
        { header: "Entrega estimada", cell: (r) => <span>{fmtDate(r.expected_date)}{r.is_late && <span className="ml-2"><StateBadge state="expired" label="Atrasada" /></span>}</span> },
        ...(can("products.view_prices") ? [{ header: "Total", className: "text-right", cell: (r: any) => fmtMoney(r.total, r.currency) }] : []),
        { header: "Estado", cell: (r) => <StateBadge state={ORD[r.status][0]} label={ORD[r.status][1]} /> },
      ]} />
      <Pagination page={Number(f.page)} count={list.data?.count ?? 0} onPage={(p) => setF({ page: String(p) })} />
      {creating && <NewOrder onClose={() => setCreating(false)} onDone={refresh} />}
      {openId && <OrderDetail id={openId} onClose={() => setOpenId(null)} onDone={refresh} />}
    </div>
  );
}
