import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "../api";
import { useList } from "../hooks";
import { ActiveBadge, Button, DataTable, ErrorNote, Field, useConfirm, useToast } from "../ui";

const KINDS = [["gtin", "GTIN principal"], ["gtin_alt", "GTIN alternativo"], ["manufacturer", "Código del fabricante"], ["internal", "Código interno"], ["reference", "Referencia comercial"], ["legacy", "Presentación anterior"], ["supplier", "Código de proveedor"], ["proprietary", "Código propietario"]];
const PACKS = [["unit", "Unidad"], ["box", "Caja"], ["kit", "Kit"], ["pack", "Pack"], ["other", "Otra presentación"]];
const empty = { id: null, code: "", kind: "gtin_alt", packaging: "unit", packaging_label: "", unit: "", supplier: "", notes: "", is_active: true };

/** Códigos de barras de un producto: varios GTIN, códigos de proveedores, propietarios y presentaciones. */
export function ProductCodes({ product, canManage }: { product: any; canManage: boolean }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [ask, confirmDialog] = useConfirm();
  const list = useList<any>("product-codes", { product: product.id, page_size: 200 });
  const suppliers = useList<any>("suppliers", { page_size: 500 }).data?.results ?? [];
  const [v, setV] = useState<any>(null);
  const [error, setError] = useState("");
  const refresh = () => qc.invalidateQueries({ queryKey: ["product-codes"] });
  const save = async () => {
    setError("");
    const body = { ...v, product: product.id, unit: v.unit || null, supplier: v.supplier || null };
    try {
      if (v.id) await api(`/product-codes/${v.id}/`, { method: "PATCH", body }); else await api("/product-codes/", { method: "POST", body });
      toast("ok", "Código guardado."); setV(null); refresh();
    } catch (e) { setError((e as Error).message); }
  };
  const toggle = async (c: any) => {
    try { await api(`/product-codes/${c.id}/`, { method: "PATCH", body: { is_active: !c.is_active } }); refresh(); }
    catch (e) { toast("error", (e as Error).message); }
  };
  const remove = async (c: any) => {
    if (!(await ask(`¿Eliminar el código ${c.code}? Si ya se usó en ingresos, solo podrá desactivarse.`))) return;
    try { await api(`/product-codes/${c.id}/`, { method: "DELETE" }); refresh(); }
    catch (e) { toast("error", (e as Error).message); }
  };
  return (
    <div className="space-y-3">
      {confirmDialog}
      <p className="text-sm text-slate-600 dark:text-slate-400">Códigos con los que se reconoce <b>{product.name}</b> al escanear. Un código activo no puede pertenecer a dos productos. {product.manufacturer_barcode && <>El campo «Código de barras del fabricante» ({product.manufacturer_barcode}) también se consulta.</>}</p>
      <DataTable rows={list.data?.results ?? []} loading={list.isLoading} rowKey={(c) => c.id} empty="Sin códigos asociados." columns={[
        { header: "Código", cell: (c) => <span className="font-mono">{c.code}</span> },
        { header: "Tipo", cell: (c) => c.kind_label },
        { header: "Presentación", cell: (c) => <span>{c.packaging_label_display}{c.packaging_label && ` · ${c.packaging_label}`}{c.unit_name && <span className="block text-xs text-slate-500">Cada escaneo = 1 {c.unit_name}</span>}</span> },
        { header: "Proveedor", cell: (c) => c.supplier_name ?? "—" },
        { header: "Estado", cell: (c) => <ActiveBadge active={c.is_active} /> },
        { header: "", className: "text-right", cell: (c) => canManage ? (
          <div className="flex justify-end gap-1">
            <Button variant="ghost" className="py-1 text-xs" onClick={() => { setError(""); setV({ ...c, unit: c.unit ?? "", supplier: c.supplier ?? "" }); }}>Modificar</Button>
            <Button variant="ghost" className="py-1 text-xs" onClick={() => toggle(c)}>{c.is_active ? "Desactivar" : "Activar"}</Button>
            <Button variant="ghost" className="py-1 text-xs text-red-700" onClick={() => remove(c)}>Eliminar</Button>
          </div>) : null },
      ]} />
      {canManage && !v && <Button variant="secondary" onClick={() => { setError(""); setV({ ...empty }); }}>+ Agregar código</Button>}
      {v && (
        <div className="grid gap-3 rounded-md border border-slate-200 p-3 dark:border-slate-800 sm:grid-cols-3">
          <Field label="Código" required><input className="input font-mono" name="code" value={v.code} onChange={(e) => setV({ ...v, code: e.target.value })} /></Field>
          <Field label="Tipo" required><select className="input" name="kind" value={v.kind} onChange={(e) => setV({ ...v, kind: e.target.value })}>{KINDS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></Field>
          <Field label="Presentación"><select className="input" value={v.packaging} onChange={(e) => setV({ ...v, packaging: e.target.value })}>{PACKS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></Field>
          <Field label="Descripción de la presentación"><input className="input" value={v.packaging_label} onChange={(e) => setV({ ...v, packaging_label: e.target.value })} placeholder="Ej.: caja de 10 kits" /></Field>
          <Field label="Cada escaneo cuenta 1 de" hint="Solo unidades con conversión configurada en «Unidades alternativas».">
            <select className="input" value={v.unit} onChange={(e) => setV({ ...v, unit: e.target.value })}>
              <option value="">{product.unit_name} (unidad base)</option>{(product.conversions ?? []).map((c: any) => <option key={c.unit} value={c.unit}>{c.unit_name} (= {Number(c.factor)} {product.unit_name})</option>)}
            </select>
          </Field>
          <Field label="Proveedor"><select className="input" value={v.supplier} onChange={(e) => setV({ ...v, supplier: e.target.value })}><option value="">—</option>{suppliers.map((s: any) => <option key={s.id} value={s.id}>{s.trade_name || s.legal_name}</option>)}</select></Field>
          <Field label="Observaciones" className="sm:col-span-2"><input className="input" value={v.notes} onChange={(e) => setV({ ...v, notes: e.target.value })} /></Field>
          <label className="flex items-center gap-2 self-end py-2 text-sm"><input type="checkbox" checked={v.is_active} onChange={(e) => setV({ ...v, is_active: e.target.checked })} />Activo</label>
          <div className="sm:col-span-3"><ErrorNote>{error}</ErrorNote></div>
          <div className="flex justify-end gap-2 sm:col-span-3"><Button variant="secondary" onClick={() => setV(null)}>Cancelar</Button><Button onClick={save}>Guardar código</Button></div>
        </div>
      )}
    </div>
  );
}
