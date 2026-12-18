import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router-dom";
import { api, fmtDate, fmtQty } from "../api";
import { useAuth } from "../auth";
import { useFilters, useList, useOptions } from "../hooks";
import { Button, DataTable, ErrorNote, Field, Modal, PageHeader, Pagination } from "../ui";
import { clp } from "./Costs";

const empty = () => ({ code: "", quantity: "" });
export default function Runs() {
  const { can } = useAuth();
  const qc = useQueryClient();
  const [filters, set] = useFilters("runs", { search:"", page:"1" });
  const [create, setCreate] = useState(false);
  const [entry, show] = useState<any>();
  const [material, setMaterial] = useState([empty()]);
  const [instrument, choose] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const instruments = useOptions("instruments", {}, create);
  const section = instruments.find(i=>String(i.id)===instrument)?.section;
  const prices = can("products.view_prices");
  const costs = useOptions("cost-sheets", {section}, create && !!section && prices);
  const q = useList("lab-runs", filters);
  const save = async (form:HTMLFormElement) => {
    const values = Object.fromEntries(new FormData(form));
    const sample_codes = String(values.sample_codes).split(/[\n,;\t]+/).map(c=>c.trim()).filter(Boolean);
    setBusy(true); setError("");
    try {
      const r = await api("/lab-runs/", {method:"POST", body:{...values, instrument, sheet:values.sheet || null, inputs:material, sample_codes}});
      qc.invalidateQueries({queryKey:["lab-runs"]}); setCreate(false); show(r);
    } catch(e) { setError((e as Error).message); } finally { setBusy(false); }
  };
  return <div className="space-y-4">
    <PageHeader title="Trazabilidad de corridas" subtitle="Consulte los vínculos registrados entre muestras, lotes, equipos y operadores.">
      {can("samples.register") && <Button onClick={()=>{choose("");setMaterial([empty()]);setError("");setCreate(true);}}>Registrar corrida</Button>}
    </PageHeader>
    <input className="input max-w-lg" value={filters.search} onChange={e=>set({search:e.target.value})} placeholder="Corrida, equipo, código de muestra o lote"/>
    <ErrorNote>{q.error?.message}</ErrorNote>
    <DataTable rows={q.data?.results ?? []} loading={q.isLoading} rowKey={r=>r.id} empty="No hay corridas para esta búsqueda." columns={[
      {header:"Corrida",cell:r=><button className="text-primary underline" onClick={()=>show(r)}>{r.code}</button>},
      {header:"Fecha",cell:r=>fmtDate(r.performed_on)}, {header:"Equipo",cell:r=>r.equipment}, {header:"Registró",cell:r=>r.operator},
      {header:"Muestras",cell:r=>r.samples.length}, {header:"Lotes",cell:r=><>{r.materials.length}{r.materials.some((m:any)=>m.warning) && <span className="ml-2 text-amber-700 dark:text-amber-300">Revisar estado</span>}</>},
    ]}/>
    <Pagination count={q.data?.count ?? 0} page={Number(filters.page)} onPage={p=>set({page:String(p)})}/>
    {create && <Modal title="Registrar corrida realizada" onClose={()=>setCreate(false)} wide>
      <form className="space-y-3" onSubmit={e=>{e.preventDefault();void save(e.currentTarget);}}>
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Identificador de corrida"><input name="code" maxLength={80} className="input" required/></Field>
          <Field label="Fecha"><input name="performed_on" type="date" className="input" required defaultValue={new Date().toLocaleDateString("sv-SE")}/></Field>
          <Field label="Equipo y sección"><select required className="input" value={instrument} onChange={e=>choose(e.target.value)}><option value="">Seleccione equipo</option>
            {instruments.map(i=><option key={i.id} value={i.id}>{i.code} · {i.name} · {i.section_name}</option>)}</select></Field>
          <Field label="Exámenes informados"><input className="input" name="outputs" required type="number" min={1}/></Field>
        </div>
        <Field label="Códigos de muestra de la sección del equipo"><textarea className="input font-mono" required name="sample_codes" rows={3} placeholder="Un código por línea"/></Field>
        <p className="text-sm">Registre cantidades ya utilizadas, en unidades de inventario. No se descontará stock adicional.</p>
        {material.map((line,i)=><div key={i} className="flex items-center gap-2">
          <input className="input" placeholder="Código interno de lote" value={line.code} required onChange={e=>setMaterial(material.map((m,j)=>i===j?{...m, code:e.target.value}:m))}/>
          <input className="input" type="number" placeholder="Cantidad" step="0.0001" min="0.0001" required value={line.quantity} onChange={e=>setMaterial(material.map((m,j)=>i===j?{...m, quantity:e.target.value}:m))}/>
          <Button variant="ghost" type="button" disabled={material.length===1} onClick={()=>setMaterial(material.filter((_,j)=>i!==j))}>Quitar</Button>
        </div>)}
        <Button variant="secondary" type="button" onClick={()=>setMaterial([...material,empty()])}>Agregar lote</Button>
        {prices && section && <Field label="Comparar con ficha de costos"><select key={section} className="input" name="sheet"><option value="">Sin comparación</option>
          {costs.map(c=><option key={c.id} value={c.id}>{c.name} · #{c.id}</option>)}</select></Field>}
        <ErrorNote>{error}</ErrorNote>
        <Button type="submit" disabled={busy}>Guardar registro</Button>
      </form>
    </Modal>}
    {entry && <Modal title={"Corrida " + entry.code} onClose={()=>show(undefined)} wide>
      <div className="space-y-4">
        <p>{fmtDate(entry.performed_on)} · {entry.equipment} · Registro de {entry.operator}</p>
        {prices && <p>Costo por examen informado · {entry.direct_cost == null ? "Faltan precios de lote en CLP" : clp(entry.direct_cost)}
          {entry.reference != null && <> · Referencia {entry.sheet_name} · {clp(entry.reference)}</>}</p>}
        <h3 className="font-semibold">Lotes y estado actual</h3>
        {entry.materials.map((m:any)=><p key={m.code} className="text-sm">{m.product} · {m.lot} · {m.code} · {fmtQty(m.quantity)} {m.unit} · <b>{m.current}</b></p>)}
        <h3 className="font-semibold">Muestras vinculadas</h3>
        <div className="flex flex-wrap gap-2">{entry.samples.map((s:string)=><Link className="rounded border p-1 font-mono text-sm text-primary" key={s} to={"/muestras/buscar?code=" + encodeURIComponent(s)}>{s}</Link>)}</div>
      </div>
    </Modal>}
  </div>;
}
