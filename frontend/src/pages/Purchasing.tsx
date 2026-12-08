import { useQuery, useQueryClient } from "@tanstack/react-query";
import { FileText, Mail, Plus, Trash2 } from "lucide-react";
import { FormEvent, useState } from "react";
import { Link } from "react-router-dom";
import { api, fmtDate, fmtDateTime, fmtMoney, fmtQty } from "../api";
import { useAuth } from "../auth";
import { Attachments } from "../components/Attachments";
import { useFilters, useList, useOptions } from "../hooks";
import { Button, DataTable, ErrorNote, Field, Modal, PageHeader, Pagination, StateBadge, useToast } from "../ui";

const ORD: Record<string, [string, string]> = { draft: ["inactive", "Borrador"], pending_approval: ["warning", "Pendiente de aprobación"], approved: ["approved", "Aprobada"], sent: ["pending", "Enviada"], confirmed: ["pending", "Confirmada"], partially_received: ["expiring", "Parcialmente recibida"], received: ["available", "Recibida"], cancelled: ["inactive", "Cancelada"] };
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
      toast("ok", `Orden ${r.number} creada en borrador.`); onDone(); onClose();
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

function OrderDetail({ id, onClose, onDone }: { id: number; onClose: () => void; onDone: () => void }) {
  const { can } = useAuth();
  const toast = useToast();
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["purchase-order", id], queryFn: () => api(`/purchase-orders/${id}/`) });
  const [error, setError] = useState("");
  const [emailing, setEmailing] = useState(false);
  const o = q.data;
  const act = async (action: string, msg: string) => { try { qc.setQueryData(["purchase-order", id], await api(`/purchase-orders/${id}/transition/`, { method: "POST", body: { action } })); toast("ok", msg); setError(""); onDone(); } catch (e) { setError((e as Error).message); } };
  if (!o) return <Modal title="Orden de compra" onClose={onClose} wide>Cargando…</Modal>;
  const m = can("purchasing.manage"), a = can("purchasing.approve"), prices = can("products.view_prices");
  return (
    <Modal title={`Orden de compra ${o.number}`} onClose={onClose} wide>
      <div className="space-y-3 text-sm">
        <div className="flex flex-wrap items-center gap-3"><StateBadge state={ORD[o.status][0]} label={ORD[o.status][1]} />{o.is_late && <StateBadge state="expired" label="Entrega atrasada" />}<span>{o.supplier_name}</span></div>
        <dl className="grid grid-cols-2 gap-x-6 gap-y-1 sm:grid-cols-4">
          {[["Creó", o.created_by_name], ["Aprobó", o.approved_by_name ?? "—"], ["Entrega estimada", fmtDate(o.expected_date)], ["Cotización", o.quotation_reference || "—"], ...(prices ? [["Total", fmtMoney(o.total, o.currency)]] : [])].map(([k, val]) => <div key={k}><dt className="text-xs text-slate-500">{k}</dt><dd>{val}</dd></div>)}
        </dl>
        <DataTable rows={o.items} rowKey={(i: any) => i.id} columns={[
          { header: "Producto", cell: (i: any) => <span><span className="font-mono text-xs text-slate-500">{i.product_code}</span> {i.product_name}</span> },
          { header: "Solicitudes", cell: (i: any) => i.requests?.length ? i.requests.map((r: any) => <div key={r.request} className="text-xs"><Link className="font-mono text-primary hover:underline" to={`/solicitudes/${r.request}`}>{r.number}</Link> · {r.section} · {fmtQty(r.quantity)}</div>) : <span className="text-xs text-slate-500">—</span> },
          { header: "Ordenado", className: "text-right", cell: (i: any) => fmtQty(i.quantity) },
          { header: "Recibido", className: "text-right", cell: (i: any) => fmtQty(i.received_quantity) },
          { header: "Pendiente", className: "text-right", cell: (i: any) => fmtQty(i.pending_quantity) },
          ...(prices ? [{ header: "Precio unit.", className: "text-right", cell: (i: any) => fmtMoney(i.unit_price, o.currency) }] : []),
        ]} />
        <Attachments entity="purchase_order" id={o.id} canManage={m} kinds={["quote", "invoice", "delivery_note", "other"]} />
        {["approved", "sent", "confirmed", "partially_received"].includes(o.status) && <p className="text-slate-500">Para recibir esta orden, registre un ingreso y selecciónela en «Orden de compra».</p>}
        <ErrorNote>{error}</ErrorNote>
        <div className="flex flex-wrap justify-end gap-2">
          <Button variant="secondary" onClick={onClose}>Cerrar</Button>
          <Button variant="secondary" onClick={() => window.open(`/api/purchase-orders/${id}/pdf/`, "_blank", "noopener")}><FileText size={15} />PDF</Button>
          {m && ["approved", "sent", "confirmed", "partially_received"].includes(o.status) && <Button variant="secondary" onClick={() => setEmailing(true)}><Mail size={15} />Enviar por correo</Button>}
          {m && ["draft", "pending_approval", "approved", "sent", "confirmed"].includes(o.status) && <Button variant="secondary" onClick={() => act("cancel", "Orden cancelada.")}>Cancelar orden</Button>}
          {m && o.status === "draft" && <Button onClick={() => act("submit", "Orden enviada a aprobación.")}>Enviar a aprobación</Button>}
          {a && o.status === "pending_approval" && <Button variant="secondary" onClick={() => act("return_to_draft", "Orden devuelta a borrador.")}>Devolver a borrador</Button>}
          {a && o.status === "pending_approval" && <Button onClick={() => act("approve", "Orden aprobada.")}>Aprobar</Button>}
          {m && o.status === "approved" && <Button onClick={() => act("mark_sent", "Orden marcada como enviada al proveedor.")}>Marcar como enviada</Button>}
          {m && o.status === "sent" && <Button onClick={() => act("confirm", "Orden confirmada por el proveedor.")}>Marcar como confirmada</Button>}
        </div>
      </div>
      {emailing && <EmailOrder order={o} onClose={() => setEmailing(false)} onSent={(r) => { setEmailing(false); qc.setQueryData(["purchase-order", id], r); toast("ok", `Orden enviada a ${r.emailed_to}.`); onDone(); }} />}
    </Modal>
  );
}

export function PurchaseOrders() {
  const { can } = useAuth();
  const qc = useQueryClient();
  const [f, setF] = useFilters("purchase-orders", { search: "", status: "", page: "1" });
  const list = useList<any>("purchase-orders", f);
  const [creating, setCreating] = useState(false);
  const [openId, setOpenId] = useState<number | null>(null);
  const refresh = () => { ["purchase-orders", "purchase-requests", "purchasable-items", "purchase-counters"].forEach((k) => qc.invalidateQueries({ queryKey: [k] })); };
  return (
    <div>
      <PageHeader title="Órdenes de compra" subtitle="Borrador → aprobación → envío → confirmación → recepción parcial o total.">
        {can("purchasing.manage") && <Button onClick={() => setCreating(true)}><Plus size={16} />Nueva orden</Button>}
      </PageHeader>
      <div className="mb-3 flex flex-wrap gap-2">
        <input className="input max-w-xs" placeholder="N.º, proveedor o producto" value={f.search} onChange={(e) => setF({ search: e.target.value })} aria-label="Buscar" />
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
