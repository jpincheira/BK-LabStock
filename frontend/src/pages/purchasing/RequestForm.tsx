import { useQueryClient } from "@tanstack/react-query";
import { Lightbulb, PackagePlus, Plus, Send, Trash2 } from "lucide-react";
import { FormEvent, useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api, fmtMoney, fmtQty } from "../../api";
import { useAuth } from "../../auth";
import { SearchSelect } from "../../components/SearchSelect";
import { useOptions } from "../../hooks";
import { Button, ErrorNote, Field, Modal, useToast } from "../../ui";
import { useMeta } from "./common";

type Line = { key: number; product: string; new_product_name: string; catalog_number: string; brand_name: string; quantity: string; unit_price: string; suggested_supplier: string; notes: string; info?: any; isNew?: boolean };
const blank = (): Line => ({ key: Math.random(), product: "", new_product_name: "", catalog_number: "", brand_name: "", quantity: "", unit_price: "", suggested_supplier: "", notes: "" });

/** Crear o editar una solicitud (borrador o con correcciones). Muestra el stock de cada producto al elegirlo. */
export default function RequestForm({ request, onClose, initialProduct = "" }: { initialProduct?: string; request?: any; onClose: () => void }) {
  const { me, can } = useAuth();
  const toast = useToast();
  const qc = useQueryClient();
  const nav = useNavigate();
  const meta = useMeta();
  const sections = useOptions("sections", { is_active: true });
  const products = useOptions("products", { is_active: true });
  const suppliers = useOptions("suppliers", { is_active: true });
  const mySections = sections.filter((s: any) => !me?.section_ids || me.section_ids.includes(s.id));
  const [v, setV] = useState<any>(() => request ? {
    section: String(request.section), cost_center: request.cost_center, priority: request.priority, required_date: request.required_date ?? "",
    justification: request.justification, currency: request.currency, notes: request.notes,
  } : { section: me?.default_section ? String(me.default_section) : "", cost_center: "", priority: "normal", required_date: "", justification: "", currency: "CLP", notes: "" });
  const [lines, setLines] = useState<Line[]>(() => request ? request.items.map((i: any) => ({
    key: Math.random(), product: i.product ? String(i.product) : "", new_product_name: i.new_product_name, catalog_number: i.catalog_number, brand_name: i.brand_name,
    quantity: String(Number(i.quantity)), unit_price: i.unit_price ?? "", suggested_supplier: i.suggested_supplier ? String(i.suggested_supplier) : "", notes: i.notes, isNew: !i.product,
  })) : [{ ...blank(), product: initialProduct }]);
  const [hints, setHints] = useState<any[] | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const canNew = can("purchasing.request_new_product");
  const productOpts = useMemo(() => products.map((p: any) => ({ value: String(p.id), label: `${p.internal_code} · ${p.name}`, hint: [p.brand_name, p.catalog_number].filter(Boolean).join(" · ") })), [products]);
  const upd = (i: number, patch: Partial<Line>) => setLines((xs) => xs.map((x, j) => (j === i ? { ...x, ...patch } : x)));

  // Datos del producto (stock, mínimo, marca, referencia, precio y proveedor preferente).
  const loadInfo = async (i: number, product: string) => {
    if (!product) return upd(i, { info: undefined });
    try {
      const info = await api("/purchase-requests/product-info/", { params: { product, section: v.section } });
      setLines((xs) => xs.map((x, j) => (j === i ? {
        ...x, info, catalog_number: x.catalog_number || info.catalog_number || "", brand_name: x.brand_name || info.brand || "",
        unit_price: x.unit_price || (info.reference_price && info.currency === v.currency ? String(Number(info.reference_price)) : ""),
        suggested_supplier: x.suggested_supplier || (info.supplier ? String(info.supplier) : ""),
      } : x)));
    } catch { /* sin datos adicionales */ }
  };
  useEffect(() => { lines.forEach((l, i) => l.product && loadInfo(i, l.product)); /* eslint-disable-line react-hooks/exhaustive-deps */ }, [v.section]);
  useEffect(() => { if (!request && v.section) { const s = sections.find((x: any) => String(x.id) === v.section); if (s?.cost_center && !v.cost_center) setV((o: any) => ({ ...o, cost_center: s.cost_center })); } }, [v.section, sections]); // eslint-disable-line react-hooks/exhaustive-deps

  const suggest = async () => {
    try {
      const s = await api<any[]>("/purchase-suggestions/");
      setHints(s);
      if (s.length) {
        const next = s.map((x) => ({ ...blank(), product: String(x.product), quantity: String(Number(x.suggested_quantity)) }));
        setLines(next);
        next.forEach((l, i) => loadInfo(i, l.product));
      }
    } catch (e) { setError((e as Error).message); }
  };
  const total = lines.reduce((acc, l) => acc + (Number(l.quantity) || 0) * (Number(l.unit_price) || 0), 0);

  const save = async (submit: boolean, e?: FormEvent) => {
    e?.preventDefault();
    setBusy(true); setError("");
    const body = { ...v, required_date: v.required_date || null, items: lines.filter((l) => l.product || l.new_product_name.trim()).map((l) => ({
      product: l.isNew ? null : l.product || null, new_product_name: l.isNew ? l.new_product_name : "", catalog_number: l.catalog_number, brand_name: l.brand_name,
      quantity: l.quantity, unit_price: l.unit_price === "" ? null : l.unit_price, suggested_supplier: l.suggested_supplier || null, notes: l.notes,
    })) };
    try {
      let r;
      if (request) {
        r = await api(`/purchase-requests/${request.id}/`, { method: "PATCH", body });
        if (submit) r = await api(`/purchase-requests/${request.id}/submit/`, { method: "POST" });
      } else {
        r = await api("/purchase-requests/", { method: "POST", body: { ...body, submit } });
      }
      toast("ok", submit ? `Solicitud ${r.number} enviada a aprobación.` : `Solicitud ${r.number} guardada como borrador.`);
      qc.invalidateQueries({ queryKey: ["purchase-requests"] }); qc.invalidateQueries({ queryKey: ["purchase-request"] }); qc.invalidateQueries({ queryKey: ["purchase-counters"] });
      onClose();
      if (!request) nav(`/solicitudes/${r.id}`);
    } catch (err: any) {
      setError(err.message);
      // Sin aprobador: el borrador quedó guardado; se abre para que el usuario lo vea.
      if (err.data?.code === "no_approver" && err.data.id && !request) { qc.invalidateQueries({ queryKey: ["purchase-requests"] }); setTimeout(() => { onClose(); nav(`/solicitudes/${err.data.id}`); }, 2500); }
    } finally { setBusy(false); }
  };

  return (
    <Modal title={request ? `Editar solicitud ${request.number}` : "Nueva solicitud de compra"} onClose={onClose} wide>
      <form onSubmit={(e) => save(false, e)} className="space-y-4">
        {request?.status === "changes_requested" && request.resolution_notes && <div className="rounded-md bg-orange-50 p-3 text-sm text-orange-900 dark:bg-orange-950 dark:text-orange-200"><b>Correcciones solicitadas:</b> {request.resolution_notes}</div>}
        <div className="grid gap-3 sm:grid-cols-4">
          <Field label="Sección del laboratorio" required className="sm:col-span-2"><select name="section" className="input" required value={v.section} onChange={(e) => setV({ ...v, section: e.target.value })}><option value="">— Seleccione —</option>{mySections.map((s: any) => <option key={s.id} value={s.id}>{s.name}</option>)}</select></Field>
          <Field label="Centro de costo"><input name="cost_center" className="input" value={v.cost_center} onChange={(e) => setV({ ...v, cost_center: e.target.value })} /></Field>
          <Field label="Prioridad"><select name="priority" className="input" value={v.priority} onChange={(e) => setV({ ...v, priority: e.target.value })}>{meta?.priorities.map((p) => <option key={p.value} value={p.value}>{p.label}</option>)}</select></Field>
          <Field label="Fecha requerida"><input name="required_date" type="date" className="input" value={v.required_date} onChange={(e) => setV({ ...v, required_date: e.target.value })} /></Field>
          <Field label="Moneda"><select name="currency" className="input" value={v.currency} onChange={(e) => setV({ ...v, currency: e.target.value })}>{["CLP", "USD", "EUR"].map((c) => <option key={c}>{c}</option>)}</select></Field>
          <Field label="Justificación de la compra" required className="sm:col-span-2" hint="Obligatoria para enviar a aprobación."><textarea name="justification" rows={2} className="input" value={v.justification} onChange={(e) => setV({ ...v, justification: e.target.value })} /></Field>
        </div>

        <fieldset>
          <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
            <legend className="text-xs font-semibold uppercase tracking-wide text-slate-500">Productos solicitados</legend>
            <Button variant="secondary" onClick={suggest}><Lightbulb size={15} />Sugerir por stock mínimo</Button>
          </div>
          {hints && (hints.length ? <ul className="mb-2 rounded-md bg-slate-50 p-3 text-xs text-slate-600 dark:bg-slate-800 dark:text-slate-300">{hints.map((h) => <li key={h.product}><b>{h.name}:</b> {h.explanation}</li>)}</ul> : <p className="mb-2 text-sm text-slate-500">Ningún producto está bajo su stock mínimo.</p>)}
          <div className="space-y-3">
            {lines.map((l, i) => (
              <div key={l.key} className="rounded-md border border-slate-200 p-3 dark:border-slate-700" data-line={i}>
                <div className="grid gap-2 sm:grid-cols-12">
                  <div className="sm:col-span-5">
                    {l.isNew
                      ? <input className="input" placeholder="Nombre del producto nuevo" aria-label="Producto nuevo" value={l.new_product_name} onChange={(e) => upd(i, { new_product_name: e.target.value })} />
                      : <SearchSelect ariaLabel="Producto" options={productOpts} value={l.product} onChange={(val) => { upd(i, { product: val ?? "", info: undefined, catalog_number: "", brand_name: "", unit_price: "", suggested_supplier: "" }); loadInfo(i, val ?? ""); }} placeholder="— Producto del catálogo —" />}
                  </div>
                  <input className="input sm:col-span-2" type="number" min="0.001" step="any" placeholder="Cantidad" aria-label="Cantidad" value={l.quantity} onChange={(e) => upd(i, { quantity: e.target.value })} />
                  <input className="input sm:col-span-2" type="number" min="0" step="any" placeholder="Precio unit. est." aria-label="Precio unitario estimado" value={l.unit_price} onChange={(e) => upd(i, { unit_price: e.target.value })} />
                  <select className="input sm:col-span-2" aria-label="Proveedor sugerido" value={l.suggested_supplier} onChange={(e) => upd(i, { suggested_supplier: e.target.value })}><option value="">Proveedor sugerido</option>{suppliers.map((s: any) => <option key={s.id} value={s.id}>{s.trade_name || s.legal_name}</option>)}</select>
                  <button type="button" aria-label="Quitar producto" onClick={() => setLines((xs) => xs.filter((_, j) => j !== i))} className="justify-self-end rounded p-2 text-slate-500 hover:bg-slate-100 dark:hover:bg-slate-800"><Trash2 size={16} /></button>
                  {l.isNew && <>
                    <input className="input sm:col-span-3" placeholder="Referencia de catálogo" aria-label="Referencia de catálogo" value={l.catalog_number} onChange={(e) => upd(i, { catalog_number: e.target.value })} />
                    <input className="input sm:col-span-3" placeholder="Fabricante o marca" aria-label="Fabricante" value={l.brand_name} onChange={(e) => upd(i, { brand_name: e.target.value })} />
                  </>}
                  <input className={`input ${l.isNew ? "sm:col-span-6" : "sm:col-span-12"}`} placeholder="Observaciones del producto" aria-label="Observaciones del producto" value={l.notes} onChange={(e) => upd(i, { notes: e.target.value })} />
                </div>
                {l.info && (
                  <dl className="mt-2 flex flex-wrap gap-x-5 gap-y-1 text-xs text-slate-600 dark:text-slate-400" aria-label="Datos del producto">
                    <div><dt className="inline">Código: </dt><dd className="inline font-mono">{l.info.internal_code}</dd></div>
                    <div><dt className="inline">Referencia: </dt><dd className="inline">{l.info.catalog_number || "—"}</dd></div>
                    <div><dt className="inline">Fabricante: </dt><dd className="inline">{l.info.brand || "—"}</dd></div>
                    <div className={Number(l.info.stock) < Number(l.info.min_stock) ? "font-semibold text-orange-700" : ""}><dt className="inline">Stock utilizable: </dt><dd className="inline">{fmtQty(l.info.stock)} {l.info.unit}{l.info.section_stock !== null && ` (sección: ${fmtQty(l.info.section_stock)})`}</dd></div>
                    <div><dt className="inline">Stock mínimo: </dt><dd className="inline">{fmtQty(l.info.min_stock)}</dd></div>
                    {l.unit_price && l.quantity && <div><dt className="inline">Subtotal: </dt><dd className="inline">{fmtMoney(Number(l.quantity) * Number(l.unit_price), v.currency)}</dd></div>}
                  </dl>
                )}
              </div>
            ))}
          </div>
          <div className="mt-2 flex flex-wrap gap-2">
            <Button variant="secondary" onClick={() => setLines((xs) => [...xs, blank()])}><Plus size={16} />Agregar producto</Button>
            {canNew && <Button variant="secondary" onClick={() => setLines((xs) => [...xs, { ...blank(), isNew: true }])}><PackagePlus size={16} />Producto no registrado</Button>}
          </div>
        </fieldset>

        <Field label="Observaciones"><textarea name="notes" rows={2} className="input" value={v.notes} onChange={(e) => setV({ ...v, notes: e.target.value })} /></Field>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <span className="text-sm">Costo total estimado: <b>{fmtMoney(total, v.currency)}</b></span>
          <span className="text-xs text-slate-500">Las cotizaciones se adjuntan en el detalle de la solicitud, mientras esté en borrador o con correcciones.</span>
        </div>
        <ErrorNote>{error}</ErrorNote>
        <div className="flex flex-wrap justify-end gap-2">
          <Button variant="secondary" onClick={onClose}>Cancelar</Button>
          <Button variant="secondary" type="submit" disabled={busy}>Guardar borrador</Button>
          {can("purchasing.submit") && <Button disabled={busy} onClick={() => save(true)}><Send size={15} />{request?.status === "changes_requested" ? "Guardar y reenviar" : "Enviar para aprobación"}</Button>}
        </div>
      </form>
    </Modal>
  );
}
