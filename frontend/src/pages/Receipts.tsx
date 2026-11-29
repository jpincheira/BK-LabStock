import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus, Trash2 } from "lucide-react";
import { FormEvent, useState } from "react";
import { api, ApiError, fmtDate, fmtQty } from "../api";
import { Attachments } from "../components/Attachments";
import { useAuth } from "../auth";
import { useFilters, useList, useOptions } from "../hooks";
import { Button, DataTable, ErrorNote, Field, Modal, PageHeader, Pagination, useToast } from "../ui";

const emptyItem = () => ({ key: Math.random(), product: "", location: "", lot_number: "", expiry_date: "", quantity: "", unit_price: "", unit: "" });
const today = () => new Date().toLocaleDateString("sv-SE");

function ReceiptForm({ onClose }: { onClose: () => void }) {
  const { me, can } = useAuth();
  const toast = useToast();
  const qc = useQueryClient();
  const sections = useOptions("sections", { is_active: true });
  const suppliers = useOptions("suppliers", { is_active: true });
  const products = useOptions("products", { is_active: true });
  const [h, setH] = useState<any>({ section: me?.default_section ? String(me.default_section) : "", supplier: "", document_number: "", purchase_order_number: "", received_at: today(), reception_temperature: "", transport_conditions: "", packaging_ok: true, discrepancies: "", notes: "" });
  const locations = useOptions("locations", { section: h.section, is_active: true }, !!h.section);
  const [items, setItems] = useState([emptyItem()]);
  const orders = useQuery({ queryKey: ["purchase-orders", "receivable"], queryFn: () => api<any[]>("/purchase-orders/receivable/").catch(() => []) });
  const pickOrder = (id: string) => {
    const o = (orders.data ?? []).find((x) => String(x.id) === id);
    setH((s: any) => ({ ...s, purchase_order: id, supplier: o ? String(o.supplier) : s.supplier, purchase_order_number: o ? o.number : "" }));
    if (o) setItems(o.items.filter((i: any) => Number(i.pending_quantity) > 0).map((i: any) => ({ ...emptyItem(), product: String(i.product), quantity: String(Number(i.pending_quantity)), unit_price: i.unit_price ?? "" })));
  };
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const setItem = (i: number, patch: any) => setItems((xs) => xs.map((x, j) => (j === i ? { ...x, ...patch } : x)));
  const prod = (id: string) => products.find((p: any) => String(p.id) === id);

  const [over, setOver] = useState<{ message: string; canAuthorize: boolean } | null>(null);
  const [overJustification, setOverJustification] = useState("");
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true); setError("");
    try {
      const body = {
        ...h, over_receipt_justification: overJustification, supplier: h.supplier || null, purchase_order: h.purchase_order || null, reception_temperature: h.reception_temperature === "" ? null : h.reception_temperature,
        items: items.map(({ key, ...i }) => { void key; return { ...i, unit: i.unit || null, expiry_date: i.expiry_date || null, unit_price: i.unit_price === "" ? null : i.unit_price }; }),
      };
      const r = await api("/receipts/", { method: "POST", body });
      toast("ok", `Ingreso ${r.number} registrado.`);
      (r.warnings as string[]).forEach((w) => toast("warn", w));
      ["receipts", "stock", "lots", "products", "dashboard", "purchase-orders"].forEach((k) => qc.invalidateQueries({ queryKey: [k] }));
      onClose();
    } catch (err) {
      const data = (err as ApiError).data;
      if (data?.confirm === "over_receipt") setOver({ message: data.detail, canAuthorize: data.can_authorize });
      else setError((err as Error).message);
    } finally { setBusy(false); }
  };

  return (
    <Modal title="Registrar ingreso" onClose={onClose} wide>
      <form onSubmit={submit} className="space-y-4">
        <div className="grid gap-3 sm:grid-cols-3">
          <Field label="Sección" required>
            <select className="input" name="section" required value={h.section} onChange={(e) => { setH({ ...h, section: e.target.value }); setItems((xs) => xs.map((x) => ({ ...x, location: "" }))); }}>
              <option value="">— Seleccione —</option>{sections.map((s: any) => <option key={s.id} value={s.id}>{s.name}</option>)}
            </select>
          </Field>
          <Field label="Proveedor">
            <select className="input" name="supplier" value={h.supplier} onChange={(e) => setH({ ...h, supplier: e.target.value })}>
              <option value="">— Sin proveedor —</option>{suppliers.map((s: any) => <option key={s.id} value={s.id}>{s.trade_name || s.legal_name}</option>)}
            </select>
          </Field>
          <Field label="Fecha de recepción" required><input type="date" className="input" required value={h.received_at} onChange={(e) => setH({ ...h, received_at: e.target.value })} /></Field>
          <Field label="N.º de factura o guía"><input className="input" name="document_number" value={h.document_number} onChange={(e) => setH({ ...h, document_number: e.target.value })} /></Field>
          <Field label="Orden de compra" hint="Opcional. Carga los productos pendientes de la orden.">
            <select name="purchase_order" className="input" value={h.purchase_order ?? ""} onChange={(e) => pickOrder(e.target.value)}>
              <option value="">— Sin orden —</option>{(orders.data ?? []).map((o) => <option key={o.id} value={o.id}>{o.number} · {o.supplier_name}</option>)}
            </select>
          </Field>
          <Field label="Temperatura de recepción (°C)"><input type="number" step="0.1" className="input" value={h.reception_temperature} onChange={(e) => setH({ ...h, reception_temperature: e.target.value })} /></Field>
          <Field label="Condiciones de transporte" className="sm:col-span-2"><input className="input" value={h.transport_conditions} onChange={(e) => setH({ ...h, transport_conditions: e.target.value })} /></Field>
          <label className="flex items-center gap-2 self-end py-2 text-sm"><input type="checkbox" checked={h.packaging_ok} onChange={(e) => setH({ ...h, packaging_ok: e.target.checked })} />Embalaje íntegro</label>
          <Field label="Discrepancias u observaciones" className="sm:col-span-3"><input className="input" value={h.discrepancies} onChange={(e) => setH({ ...h, discrepancies: e.target.value })} /></Field>
        </div>

        <div>
          <h3 className="mb-2 text-sm font-semibold">Productos recibidos</h3>
          <div className="space-y-2">
            {items.map((it, i) => {
              const p = prod(it.product);
              return (
                <div key={it.key} className="grid grid-cols-2 gap-2 rounded-md border border-slate-200 p-2 dark:border-slate-800 md:grid-cols-12" data-item={i}>
                  <select className="input col-span-2 md:col-span-3" required aria-label="Producto" value={it.product} onChange={(e) => setItem(i, { product: e.target.value })}>
                    <option value="">— Producto —</option>{products.map((x: any) => <option key={x.id} value={x.id}>{x.internal_code} · {x.name}</option>)}
                  </select>
                  <input className="input md:col-span-2" required placeholder="N.º de lote" aria-label="Número de lote" value={it.lot_number} onChange={(e) => setItem(i, { lot_number: e.target.value })} />
                  <input type="date" className="input md:col-span-2" aria-label="Fecha de vencimiento" title="Fecha de vencimiento" required={!p || p.has_expiry} value={it.expiry_date} onChange={(e) => setItem(i, { expiry_date: e.target.value })} />
                  <input type="number" min="0.001" step="any" className="input md:col-span-1" required placeholder="Cant." aria-label="Cantidad" value={it.quantity} onChange={(e) => setItem(i, { quantity: e.target.value })} />
                  <select className="input md:col-span-2" required aria-label="Ubicación" value={it.location} onChange={(e) => setItem(i, { location: e.target.value })}>
                    <option value="">{h.section ? "— Ubicación —" : "Elija una sección"}</option>{locations.map((l: any) => <option key={l.id} value={l.id}>{l.code} · {l.name}</option>)}
                  </select>
                  {can("products.view_prices")
                    ? <input type="number" min="0" step="any" className="input md:col-span-1" placeholder="Precio" aria-label="Precio unitario" value={it.unit_price} onChange={(e) => setItem(i, { unit_price: e.target.value })} />
                    : <span className="md:col-span-1" />}
                  <button type="button" aria-label="Quitar fila" disabled={items.length === 1} onClick={() => setItems((xs) => xs.filter((_, j) => j !== i))} className="justify-self-end rounded p-2 text-slate-500 hover:bg-slate-100 disabled:opacity-30 dark:hover:bg-slate-800 md:col-span-1"><Trash2 size={16} /></button>
                  {p?.conversions?.length > 0 && (
                    <label className="col-span-full flex flex-wrap items-center gap-2 text-xs">Cantidad expresada en
                      <select className="input w-auto py-1 text-xs" aria-label="Unidad de la cantidad" value={it.unit} onChange={(e) => setItem(i, { unit: e.target.value })}>
                        <option value="">{p.unit_name} (unidad base)</option>{p.conversions.map((c: any) => <option key={c.unit} value={c.unit}>{c.unit_name} (× {fmtQty(c.factor)})</option>)}
                      </select>
                      {it.unit && it.quantity && <span className="text-slate-500">= {fmtQty(Number(it.quantity) * Number(p.conversions.find((c: any) => String(c.unit) === it.unit)?.factor ?? 1))} {p.unit_name}{can("products.view_prices") && " · el precio se entiende por la unidad elegida"}</span>}
                    </label>
                  )}
                  {p?.requires_quarantine && <p className="col-span-full text-xs text-blue-700 dark:text-blue-300">Este producto ingresará en cuarentena hasta su liberación.</p>}
                </div>
              );
            })}
          </div>
          <Button variant="secondary" className="mt-2" onClick={() => setItems((xs) => [...xs, emptyItem()])}><Plus size={16} />Agregar producto o lote</Button>
        </div>
        {over && (
          <div role="alert" className="space-y-2 rounded border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900 dark:border-amber-700 dark:bg-amber-950 dark:text-amber-200">
            <p>{over.message}</p>
            {over.canAuthorize && <Field label="Justificación del exceso" required><input name="over_justification" className="input" value={overJustification} onChange={(e) => setOverJustification(e.target.value)} placeholder="Ej.: bonificación del proveedor" /></Field>}
            {over.canAuthorize && <p className="text-xs">Corrija la cantidad o ingrese la justificación y vuelva a registrar: quedará en el ingreso y en la auditoría.</p>}
          </div>
        )}
        <ErrorNote>{error}</ErrorNote>
        <div className="flex justify-end gap-2"><Button variant="secondary" onClick={onClose}>Cancelar</Button><Button type="submit" disabled={busy}>{busy ? "Registrando…" : "Registrar ingreso"}</Button></div>
      </form>
    </Modal>
  );
}

export default function Receipts() {
  const { can } = useAuth();
  const [f, setF] = useFilters("receipts", { search: "", section: "", page: "1" });
  const sections = useOptions("sections");
  const list = useList<any>("receipts", f);
  const [creating, setCreating] = useState(false);
  const [detail, setDetail] = useState<any>(null);
  return (
    <div>
      <PageHeader title="Ingresos" subtitle="Recepción de reactivos e insumos.">
        {can("receipts.create") && <Button onClick={() => setCreating(true)}><Plus size={16} />Registrar ingreso</Button>}
      </PageHeader>
      <div className="mb-3 flex flex-wrap gap-2">
        <input className="input max-w-xs" placeholder="N.º de ingreso, documento o lote" value={f.search} onChange={(e) => setF({ search: e.target.value })} aria-label="Buscar" />
        <select className="input w-auto" value={f.section} onChange={(e) => setF({ section: e.target.value })} aria-label="Sección">
          <option value="">Todas las secciones</option>{sections.map((s: any) => <option key={s.id} value={s.id}>{s.name}</option>)}
        </select>
      </div>
      {list.isError && <ErrorNote>{(list.error as Error).message}</ErrorNote>}
      <DataTable rows={list.data?.results ?? []} loading={list.isLoading} rowKey={(r) => r.id} columns={[
        { header: "N.º", cell: (r) => <button className="font-mono text-primary hover:underline" onClick={() => setDetail(r)}>{r.number}</button> },
        { header: "Fecha", cell: (r) => fmtDate(r.received_at) },
        { header: "Sección", cell: (r) => r.section_name },
        { header: "Proveedor", cell: (r) => r.supplier_name ?? "—" },
        { header: "Documento", cell: (r) => r.document_number || "—" },
        { header: "Ítems", className: "text-right", cell: (r) => r.items.length },
        { header: "Recibió", cell: (r) => r.received_by_name },
      ]} />
      <Pagination page={Number(f.page)} count={list.data?.count ?? 0} onPage={(p) => setF({ page: String(p) })} />
      {creating && <ReceiptForm onClose={() => setCreating(false)} />}
      {detail && (
        <Modal title={`Ingreso ${detail.number}`} onClose={() => setDetail(null)} wide>
          <dl className="mb-3 grid grid-cols-2 gap-x-6 gap-y-1 text-sm sm:grid-cols-3">
            {[["Fecha", fmtDate(detail.received_at)], ["Sección", detail.section_name], ["Proveedor", detail.supplier_name ?? "—"], ["Documento", detail.document_number || "—"], ["Orden de compra", detail.purchase_order_number || "—"],
              ["Temperatura", detail.reception_temperature ? `${detail.reception_temperature} °C` : "—"], ["Embalaje", detail.packaging_ok ? "Íntegro" : "Con daños"], ["Recibió", detail.received_by_name], ["Discrepancias", detail.discrepancies || "—"]]
              .map(([k, v]) => <div key={k}><dt className="text-xs text-slate-500">{k}</dt><dd>{v}</dd></div>)}
          </dl>
          <DataTable rows={detail.items} rowKey={(i: any) => i.id} columns={[
            { header: "Producto", cell: (i: any) => i.product_name },
            { header: "Lote", cell: (i: any) => <span>{i.lot_number} <span className="font-mono text-xs text-slate-500">{i.lot_code}</span></span> },
            { header: "Vencimiento", cell: (i: any) => fmtDate(i.expiry_date) },
            { header: "Ubicación", cell: (i: any) => i.location_code },
            { header: "Cantidad", className: "text-right", cell: (i: any) => fmtQty(i.quantity) },
          ]} />
          {detail.notes && <p className="mt-2 whitespace-pre-line text-sm text-slate-600 dark:text-slate-400">{detail.notes}</p>}
          <div className="mt-4"><Attachments entity="receipt" id={detail.id} canManage={can("receipts.create")} kinds={["invoice", "delivery_note", "coa", "image", "other"]} /></div>
        </Modal>
      )}
    </div>
  );
}
