import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useMemo, useState } from "react";
import { api, fmtDateTime, fmtMoney, fmtQty } from "../api";
import { useAuth } from "../auth";
import { SearchSelect } from "../components/SearchSelect";
import { useFilters, useList, useOptions } from "../hooks";
import { Button, DataTable, ErrorNote, Field, Modal, PageHeader, Pagination } from "../ui";

type CostLine = {
  product: number; code: string; name: string; quantity: string; unit: string;
  divisor: number; per_kit?: boolean; price: string; subtotal: string;
};
type Sheet = {
  id: number; name: string; section: number; section_name: string; outputs: number;
  sale_price: string | null; total: string; unit_cost: number; margin: number | null;
  lines: CostLine[]; created_at: string;
};

let nextKey = 0;
const blank = () => ({ key: nextKey++, label: "", product: "", quantity: "", per_kit: false });
export const clp = (x: string | number) => fmtMoney(x, "CLP");

function ComponentLine({ value, section, update, remove, editing, preview }: {
  editing: boolean; preview?: CostLine;
  value: ReturnType<typeof blank>; section: string; update: (v: ReturnType<typeof blank>) => void; remove: () => void;
}) {
  const [term, setTerm] = useState("");
  const products = useOptions("products", { is_active: true, search: term }, !!section);
  const product = products.find(p => String(p.id) === value.product);
  const options = products.map(p=>({ value:String(p.id), label:p.internal_code + " · " + p.name }));
  if (!product && value.product && value.label) options.unshift({value:value.product, label:value.label});
  const divisor = value.per_kit ? Number(product?.tests_per_kit) : 1;
  return <div className="space-y-2 rounded-md border p-3 dark:border-slate-700">
    <div className="grid items-end gap-2 sm:grid-cols-[1fr_2fr]">
      <Field label="Buscar en catálogo"><input className="input" value={term} onChange={e=>{setTerm(e.target.value);update({...value,product:""});}} placeholder="Código o nombre"/></Field>
      <SearchSelect options={options}
        value={value.product} onChange={product=>update({...value, product, label: options.find(o=>o.value===product)?.label || ""})} placeholder="Seleccione un insumo" />
    </div>
    <div className="flex flex-wrap items-center gap-2">
      <input aria-label="Cantidad por grupo" className="input w-32" type="number" min="0.001" step="0.001" required value={value.quantity} onChange={e=>update({...value, quantity:e.target.value})}/>
      <select aria-label="Unidad de consumo" className="input w-auto" value={value.per_kit ? "kit" : "base"} onChange={e=>update({...value, per_kit:e.target.value==="kit"})}>
        <option value="base">Unidades de stock</option><option value="kit">Determinaciones</option>
      </select>
      <span className="flex-1 text-sm">{editing ? (preview && <>{clp(preview.subtotal)} · {preview.unit} · Ref. {clp(preview.price)}</>) : product && (product.currency === "CLP" && product.reference_price != null && divisor > 0
        ? clp(Number(product.reference_price) * Number(value.quantity) / divisor) : "Revise precio CLP o rendimiento")}</span>
      <Button type="button" variant="ghost" onClick={remove}>Quitar</Button>
    </div>
  </div>;
}

export default function Costs() {
  const { me, can } = useAuth();
  const qc = useQueryClient();
  const [f, setF] = useFilters("costs", { search:"", page:"1" });
  const q = useList<Sheet>("cost-sheets", f);
  const sections = useOptions("sections", { is_active:true });
  const [section, setSection] = useState(String(me?.default_section || ""));
  const [lines, setLines] = useState(()=>[blank()]);
  const [active, setActive] = useState<Sheet | "form">();
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [editing, setEditing] = useState<Sheet>();
  const [outputs, setOutputs] = useState("");
  const [sale, setSale] = useState("");
  const [refresh, setRefresh] = useState(false);
  const [preview, setPreview] = useState<Sheet>();
  const [previewError, setPreviewError] = useState("");
  const openForm = (sheet?: Sheet) => {
    setEditing(sheet);
    setSection(String(sheet?.section ?? me?.default_section ?? ""));
    setOutputs(String(sheet?.outputs ?? ""));
    setSale(String(sheet?.sale_price ?? ""));
    setLines(sheet ? sheet.lines.map(l=>({
      ...blank(), product:String(l.product), label:l.code + " · " + l.name, quantity:l.quantity,
      per_kit:l.per_kit ?? (l.unit === "determinaciones" || l.divisor > 1),
    })) : [blank()]);
    setRefresh(false);
    setError("");
    setActive("form");
  };
  const close = () => {
    if (!busy) { setActive(undefined); setEditing(undefined); }
  };
  const payload = useMemo(()=>({
    section, outputs, sale_price:sale || null, refresh_prices:refresh,
    inputs:lines.map(({product, quantity, per_kit})=>({product, quantity, per_kit})),
  }), [section, outputs, sale, refresh, lines]);
  const url = editing ? "/cost-sheets/" + editing.id + "/" : "/cost-sheets/";
  const complete = !!section && !!outputs && lines.length > 0 && lines.every(l=>l.product && l.quantity);
  useEffect(()=>{
    setPreview(undefined);
    setPreviewError("");
    if (!editing || !complete) return;
    let cancelled = false;
    const timer = setTimeout(()=>{
      api<Sheet>(url + "preview/", { method:"POST", body:payload })
        .then(result=>{ if (!cancelled) setPreview(result); })
        .catch(e=>{ if (!cancelled) setPreviewError(e.message); });
    }, 250);
    return ()=>{ cancelled = true; clearTimeout(timer); };
  }, [editing, complete, payload, url]);
  const save = async (form: HTMLFormElement) => {
    const name = new FormData(form).get("name");
    setBusy(true); setError("");
    try {
      const record = await api<Sheet>(url, { method:editing ? "PATCH" : "POST", body:{...payload, name} });
      setEditing(undefined);
      setActive(record); setLines([blank()]); qc.invalidateQueries({ queryKey:["cost-sheets"] });
    } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  };
  return <div className="space-y-4">
    <PageHeader title="Costos por examen" subtitle="Costo directo de insumos en CLP por examen informado. Cada cálculo conserva sus precios de referencia.">
      {can("costs.create") && <Button onClick={()=>openForm()}>Nueva ficha</Button>}
    </PageHeader>
    <input className="input max-w-md" value={f.search} placeholder="Buscar prestación" onChange={e=>setF({search:e.target.value})}/>
    <ErrorNote>{q.error?.message}</ErrorNote>
    <DataTable rows={q.data?.results ?? []} loading={q.isLoading} rowKey={r=>r.id} empty="Sin fichas de costos." columns={[
      {header:"Prestación",cell:r=><button className="text-primary underline" onClick={()=>setActive(r)}>{r.name}</button>},
      {header:"Sección",cell:r=>r.section_name}, {header:"Fecha",cell:r=>fmtDateTime(r.created_at)},
      {header:"Informados",cell:r=>r.outputs}, {header:"Costo unitario",cell:r=>clp(r.unit_cost)}, {header:"Margen directo",cell:r=>r.margin == null ? "—" : clp(r.margin)},
      {header:"Acciones",cell:r=><div className="flex gap-2">
        <Button variant="ghost" onClick={()=>setActive(r)}>Ver ficha</Button>
        {can("costs.edit") && <Button variant="secondary" onClick={()=>openForm(r)}>Editar ficha</Button>}
      </div>},
    ]}/>
    <Pagination count={q.data?.count ?? 0} page={Number(f.page)} onPage={p=>setF({page:String(p)})}/>
    {active && <Modal wide title={active === "form" ? (editing ? "Editar ficha" : "Nueva ficha de costos") : active.name} onClose={close}>
      {active === "form" ? <form className="space-y-3" onSubmit={e=>{e.preventDefault();void save(e.currentTarget);}}>
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Prestación"><input name="name" defaultValue={editing?.name} className="input" maxLength={120} required/></Field>
          <Field label="Sección"><select className="input" value={section} required onChange={e=>{setSection(e.target.value);}}>
            <option value="">Seleccione</option>{sections.filter(s=>!me?.section_ids || me.section_ids.includes(s.id)).map(s=><option value={s.id} key={s.id}>{s.name}</option>)}</select></Field>
          <Field label="Exámenes informados"><input name="outputs" value={outputs} onChange={e=>setOutputs(e.target.value)} className="input" type="number" min="1" required/></Field>
          <Field label="Precio de venta por examen (opcional)"><input name="sale_price" value={sale} onChange={e=>setSale(e.target.value)} type="number" min="0" step="0.01" className="input"/></Field>
        </div>
        <p className="text-sm">Ingrese los insumos de todo el grupo, incluidos controles y repeticiones. El cálculo no genera egresos.</p>
        {lines.map((line,i)=><ComponentLine key={line.key} editing={!!editing} preview={preview?.lines[i]} value={line} section={section} update={v=>setLines(lines.map((l,j)=>j===i?v:l))} remove={()=>setLines(lines.filter((_,j)=>i!==j))}/>)}
        {editing && <>
          <Button type="button" variant="secondary" disabled={busy || refresh} onClick={()=>setRefresh(true)}>Actualizar precios desde catálogo</Button>
          {refresh && <p>Se aplicarán los precios y rendimientos vigentes al guardar. <button type="button" className="underline" onClick={()=>setRefresh(false)}>Restaurar valores guardados</button></p>}
          {preview && <p className="font-semibold">Total directo {clp(preview.total)} · Por examen {clp(preview.unit_cost)} · Margen {preview.margin == null ? "—" : clp(preview.margin)}</p>}
          <ErrorNote>{previewError}</ErrorNote>
        </>}
        <ErrorNote>{error}</ErrorNote>
        <div className="flex flex-wrap justify-between gap-2"><Button type="button" variant="secondary" onClick={()=>setLines([...lines, blank()])}>Agregar insumo</Button>
          <Button type="button" variant="ghost" disabled={busy} onClick={close}>Cancelar</Button>
          <Button type="submit" disabled={busy || !complete}>{editing ? "Guardar cambios" : "Calcular y guardar"}</Button></div>
      </form> : <div className="space-y-3">
        <p className="text-sm">Ficha #{active.id} · {active.section_name}</p>
        <p className="text-xl font-semibold">{clp(active.unit_cost)} por examen · {active.outputs} informados</p>
        {active.lines.map((l,i)=><div key={i} className="flex justify-between gap-3 border-b py-2 text-sm">
          <div>{l.code} · {l.name}<div className="text-slate-500">{fmtQty(l.quantity)} {l.unit} × {clp(l.price)} ÷ {l.divisor}</div></div><b>{clp(l.subtotal)}</b>
        </div>)}
        <p>Total directo · {clp(active.total)}</p>
        {active.sale_price != null && active.margin != null && <p>Precio de venta · {clp(active.sale_price)} · Margen directo por examen · {clp(active.margin)}</p>}
      </div>}
    </Modal>}
  </div>;
}
