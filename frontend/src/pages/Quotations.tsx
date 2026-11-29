import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus, Scale, Trash2 } from "lucide-react";
import { useState } from "react";
import { api, fmtDate, fmtMoney, fmtQty } from "../api";
import { useAuth } from "../auth";
import { Attachments } from "../components/Attachments";
import { useFilters, useList, useOptions } from "../hooks";
import { Button, DataTable, ErrorNote, Field, Modal, PageHeader, Pagination, StateBadge, useToast } from "../ui";

const blank = () => ({ supplier: "", reference: "", quoted_at: new Date().toLocaleDateString("sv-SE"), valid_until: "", currency: "CLP", notes: "", items: [{ product: "", unit_price: "", min_quantity: "", lead_time_days: "" }] });

function QuotationForm({ initial, onClose, onSaved }: { initial: any; onClose: () => void; onSaved: () => void }) {
  const { can } = useAuth();
  const suppliers = useOptions("suppliers", { is_active: true });
  const products = useOptions("products", { is_active: true });
  const [v, setV] = useState<any>(initial);
  const [error, setError] = useState("");
  const manage = can("purchasing.manage");
  const setItem = (i: number, patch: any) => setV({ ...v, items: v.items.map((x: any, j: number) => (j === i ? { ...x, ...patch } : x)) });
  const save = async () => {
    try {
      const body = { ...v, valid_until: v.valid_until || null, items: v.items.filter((i: any) => i.product).map((i: any) => ({ product: i.product, unit_price: i.unit_price, min_quantity: i.min_quantity || null, lead_time_days: i.lead_time_days || null, notes: i.notes ?? "" })) };
      await api(v.id ? `/quotations/${v.id}/` : "/quotations/", { method: v.id ? "PATCH" : "POST", body });
      onSaved();
    } catch (e) { setError((e as Error).message); }
  };
  return (
    <Modal title={v.id ? `Cotización ${v.reference}` : "Registrar cotización"} onClose={onClose} wide>
      <div className="space-y-3 text-sm">
        <div className="grid gap-3 sm:grid-cols-3">
          <Field label="Proveedor" required><select name="supplier" className="input" disabled={!manage} value={v.supplier} onChange={(e) => setV({ ...v, supplier: e.target.value })}><option value="">— Seleccione —</option>{suppliers.map((s: any) => <option key={s.id} value={s.id}>{s.trade_name || s.legal_name}</option>)}</select></Field>
          <Field label="N.º de cotización" required><input name="reference" className="input" disabled={!manage} value={v.reference} onChange={(e) => setV({ ...v, reference: e.target.value })} /></Field>
          <Field label="Moneda"><select className="input" disabled={!manage} value={v.currency} onChange={(e) => setV({ ...v, currency: e.target.value })}>{["CLP", "USD", "EUR"].map((c) => <option key={c}>{c}</option>)}</select></Field>
          <Field label="Fecha" required><input type="date" className="input" disabled={!manage} value={v.quoted_at} onChange={(e) => setV({ ...v, quoted_at: e.target.value })} /></Field>
          <Field label="Válida hasta"><input type="date" className="input" disabled={!manage} value={v.valid_until ?? ""} onChange={(e) => setV({ ...v, valid_until: e.target.value })} /></Field>
          <Field label="Observaciones"><input className="input" disabled={!manage} value={v.notes} onChange={(e) => setV({ ...v, notes: e.target.value })} /></Field>
        </div>
        <h3 className="font-semibold">Productos cotizados</h3>
        {v.items.map((it: any, i: number) => (
          <div key={i} className="grid grid-cols-2 gap-2 sm:grid-cols-12">
            <select className="input col-span-2 sm:col-span-5" aria-label="Producto" disabled={!manage} value={it.product} onChange={(e) => setItem(i, { product: e.target.value })}><option value="">— Producto —</option>{products.map((p: any) => <option key={p.id} value={p.id}>{p.internal_code} · {p.name}</option>)}</select>
            <input className="input sm:col-span-2" type="number" step="any" min="0" placeholder="Precio unit." aria-label="Precio unitario" disabled={!manage} value={it.unit_price} onChange={(e) => setItem(i, { unit_price: e.target.value })} />
            <input className="input sm:col-span-2" type="number" step="any" min="0" placeholder="Cant. mínima" aria-label="Cantidad mínima" disabled={!manage} value={it.min_quantity ?? ""} onChange={(e) => setItem(i, { min_quantity: e.target.value })} />
            <input className="input sm:col-span-2" type="number" min="0" placeholder="Plazo (días)" aria-label="Plazo de entrega" disabled={!manage} value={it.lead_time_days ?? ""} onChange={(e) => setItem(i, { lead_time_days: e.target.value })} />
            {manage && <button type="button" aria-label="Quitar producto" disabled={v.items.length === 1} className="justify-self-end rounded p-2 text-slate-500 hover:bg-slate-100 disabled:opacity-30 dark:hover:bg-slate-800" onClick={() => setV({ ...v, items: v.items.filter((_: any, j: number) => j !== i) })}><Trash2 size={15} /></button>}
          </div>
        ))}
        {manage && <button type="button" className="text-primary hover:underline" onClick={() => setV({ ...v, items: [...v.items, { product: "", unit_price: "", min_quantity: "", lead_time_days: "" }] })}>+ Agregar producto</button>}
        {v.id && <Attachments entity="quotation" id={v.id} canManage={manage} kinds={["quote", "other"]} />}
        <ErrorNote>{error}</ErrorNote>
        <div className="flex justify-end gap-2"><Button variant="secondary" onClick={onClose}>Cerrar</Button>{manage && <Button disabled={!v.supplier || !v.reference} onClick={save}>Guardar</Button>}</div>
      </div>
    </Modal>
  );
}

function Compare({ onClose }: { onClose: () => void }) {
  const products = useOptions("products", { is_active: true });
  const [sel, setSel] = useState<string[]>([]);
  const [all, setAll] = useState(false);
  const q = useQuery({ queryKey: ["quotations-compare", sel, all], queryFn: () => api("/quotations/compare/", { params: { products: sel.join(","), all: all ? "1" : "" } }), enabled: sel.length > 0 });
  const d = q.data;
  return (
    <Modal title="Comparar precios" onClose={onClose} wide>
      <div className="space-y-3 text-sm">
        <Field label="Productos"><select multiple className="input h-32" aria-label="Productos a comparar" value={sel} onChange={(e) => setSel(Array.from(e.target.selectedOptions).map((o) => o.value))}>{products.map((p: any) => <option key={p.id} value={p.id}>{p.internal_code} · {p.name}</option>)}</select></Field>
        <label className="flex items-center gap-2"><input type="checkbox" checked={all} onChange={(e) => setAll(e.target.checked)} />Incluir cotizaciones vencidas</label>
        {d?.missing_rates?.length > 0 && <ErrorNote>{`Falta el tipo de cambio de ${d.missing_rates.join(", ")} (Configuración → Tipos de cambio): esas ofertas no se pueden comparar.`}</ErrorNote>}
        {d?.products?.map((row: any) => (
          <div key={row.product}>
            <h3 className="mb-1 font-semibold">{row.product_name}{row.saving_vs_worst != null && <span className="ml-2 text-xs font-normal text-emerald-700 dark:text-emerald-400">Diferencia entre la mejor y la peor oferta: {fmtMoney(row.saving_vs_worst, d.main_currency)} por unidad</span>}</h3>
            <DataTable rows={row.offers} rowKey={(o: any) => `${o.quotation}`} columns={[
              { header: "Proveedor", cell: (o: any) => <span>{o.supplier_name}{row.best?.quotation === o.quotation && <StateBadge state="approved" label="Mejor precio" />}</span> },
              { header: "Cotización", cell: (o: any) => `${o.reference} · ${fmtDate(o.quoted_at)}${o.expired ? " (vencida)" : ""}` },
              { header: "Precio", className: "text-right", cell: (o: any) => fmtMoney(o.unit_price, o.currency) },
              { header: `En ${d.main_currency}`, className: "text-right", cell: (o: any) => (o.unit_price_main != null ? fmtMoney(o.unit_price_main, d.main_currency) : "—") },
              { header: "Mínimo", className: "text-right", cell: (o: any) => (o.min_quantity ? fmtQty(o.min_quantity) : "—") },
              { header: "Plazo", className: "text-right", cell: (o: any) => (o.lead_time_days != null ? `${o.lead_time_days} d` : "—") },
            ]} />
          </div>
        ))}
        {sel.length > 0 && d && !d.products.length && <p className="text-slate-500">No hay cotizaciones para los productos elegidos.</p>}
      </div>
    </Modal>
  );
}

export default function Quotations() {
  const { can } = useAuth();
  const qc = useQueryClient();
  const toast = useToast();
  const [f, setF] = useFilters("quotations", { search: "", page: "1" });
  const list = useList<any>("quotations", f);
  const [open, setOpen] = useState<any>(null);
  const [comparing, setComparing] = useState(false);
  return (
    <div>
      <PageHeader title="Cotizaciones" subtitle="Precios ofrecidos por los proveedores, vigencia y comparación en la moneda principal.">
        <Button variant="secondary" onClick={() => setComparing(true)}><Scale size={16} />Comparar precios</Button>
        {can("purchasing.manage") && <Button onClick={() => setOpen(blank())}><Plus size={16} />Registrar cotización</Button>}
      </PageHeader>
      <div className="mb-3"><input className="input max-w-xs" placeholder="N.º, proveedor o producto" value={f.search} onChange={(e) => setF({ search: e.target.value })} aria-label="Buscar" /></div>
      {list.isError && <ErrorNote>{(list.error as Error).message}</ErrorNote>}
      <DataTable rows={list.data?.results ?? []} loading={list.isLoading} rowKey={(r) => r.id} empty="No hay cotizaciones registradas." columns={[
        { header: "N.º", cell: (r) => <button className="font-mono text-primary hover:underline" onClick={() => setOpen({ ...r, supplier: String(r.supplier), items: r.items.map((i: any) => ({ ...i, product: String(i.product) })) })}>{r.reference}</button> },
        { header: "Proveedor", cell: (r) => r.supplier_name },
        { header: "Fecha", cell: (r) => fmtDate(r.quoted_at) },
        { header: "Vigencia", cell: (r) => (r.valid_until ? <span>{fmtDate(r.valid_until)} {!r.is_valid && <StateBadge state="expired" label="Vencida" />}</span> : "Sin fecha") },
        { header: "Productos", cell: (r) => <span className="text-xs">{r.items.map((i: any) => i.product_name).join(", ")}</span> },
        { header: "Moneda", cell: (r) => r.currency },
      ]} />
      <Pagination page={Number(f.page)} count={list.data?.count ?? 0} onPage={(p) => setF({ page: String(p) })} />
      {open && <QuotationForm initial={open} onClose={() => setOpen(null)} onSaved={() => { setOpen(null); toast("ok", "Cotización guardada."); qc.invalidateQueries({ queryKey: ["quotations"] }); }} />}
      {comparing && <Compare onClose={() => setComparing(false)} />}
    </div>
  );
}
