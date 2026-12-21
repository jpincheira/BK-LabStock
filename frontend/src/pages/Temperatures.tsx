import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { LineChart, Line, CartesianGrid, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api, fmtDateTime } from "../api";
import { useAuth } from "../auth";
import { useFilters, useList, useOptions } from "../hooks";
import { Button, DataTable, ErrorNote, Field, Modal, PageHeader, Pagination, useToast } from "../ui";

export default function Temperatures() {
  const { can } = useAuth();
  const qc = useQueryClient();
  const toast = useToast();
  const [f, filter] = useFilters("temperatures", { unit: "", open: "", page: "1" });
  const units = useOptions("organization/units", { usable: "1" });
  const unit = units.find(u => String(u.id) === f.unit);
  const q = useList("temperatures", f);
  const [row, select] = useState<any>();
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const impact = useQuery({ queryKey: ["temperatures", row?.id], queryFn: () => api("/temperatures/" + row.id + "/affected/"), enabled: !!row });
  const submit = async (form: HTMLFormElement, id?: number) => {
    setBusy(true); setError("");
    try {
      const r = await api(id ? "/temperatures/" + id + "/resolve/" : "/temperatures/", { method:"POST",
        body: { unit: f.unit, ...Object.fromEntries(new FormData(form)) } });
      form.reset(); select(undefined); filter({ page: "1" });
      qc.invalidateQueries({ queryKey: ["temperatures"] });
      toast(r.deviation ? "error" : "ok", r.deviation ? "Registrada fuera de rango. Revise el contenido afectado." : "Registro guardado.");
    } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  };
  const chart = (q.data?.results ?? []).map(r => ({ date:fmtDateTime(r.created_at), value:Number(r.measured) })).reverse();
  return <div className="space-y-4">
    <PageHeader title="Temperaturas de almacenamiento" subtitle="Registro manual en °C. Cada medición conserva los límites vigentes al registrarla."/>
    <div className="card flex flex-wrap items-end gap-4 p-4">
      <Field label="Unidad"><select className="input" disabled={busy} value={f.unit} onChange={e=>filter({unit:e.target.value})}>
        <option value="">Todas las unidades</option>{units.map(u=><option key={u.id} value={u.id}>{u.code} · {u.name}</option>)}</select></Field>
      <label className="pb-2 text-sm"><input type="checkbox" checked={f.open === "1"} onChange={e=>filter({open:e.target.checked ? "1" : ""})}/> Solo desviaciones pendientes</label>
    </div>
    {unit && <div className="card space-y-3 p-4">
      <h2 className="font-semibold">{unit.name} · Límites actuales {unit.temp_min ?? "—"} a {unit.temp_max ?? "—"} °C</h2>
      {can("organization.temperature_record") && <form key={unit.id} className="flex flex-wrap items-end gap-3" onSubmit={e=>{ e.preventDefault(); void submit(e.currentTarget); }}>
        <Field label="Medición (°C)"><input type="number" step="0.1" name="measured" className="input w-32" required/></Field>
        <Field label="Observaciones" className="flex-1"><input className="input" name="notes" maxLength={350}/></Field>
        <Button type="submit" disabled={busy}>Registrar lectura</Button>
      </form>}
      {!f.open && !!chart.length && <div className="h-48"><ResponsiveContainer width="100%" height="100%">
        <LineChart data={chart}><CartesianGrid strokeDasharray="4 4"/><XAxis dataKey="date" tick={{ fontSize:10 }}/><YAxis width={45} domain={["auto", "auto"]}/><Tooltip/>
          {[unit.temp_min, unit.temp_max].map((v,i)=>v != null && <ReferenceLine key={i} y={Number(v)} stroke="#d97706" strokeDasharray="6 4" ifOverflow="extendDomain"/>)}
          <Line dataKey="value" name="Medición °C" type="linear" stroke="#2563eb" strokeWidth={2} isAnimationActive={false}/>
        </LineChart></ResponsiveContainer></div>}
      {!f.open && !!chart.length && <p className="text-xs text-slate-500">Lecturas de esta página. Las líneas punteadas marcan los límites actuales.</p>}
    </div>}
    <ErrorNote>{q.error?.message || (!row ? error : "")}</ErrorNote>
    <DataTable rows={q.data?.results ?? []} loading={q.isLoading} rowKey={r=>r.id} empty="Sin registros para este filtro." columns={[
      {header:"Registro",cell:r=><>{fmtDateTime(r.created_at)}<br/>{r.operator}</>}, {header:"Unidad",cell:r=>r.name},
      {header:"Medición",cell:r=><strong>{r.measured} °C</strong>}, {header:"Límites (°C)",cell:r=>(r.minimum ?? "—")+" a "+(r.maximum ?? "—")},
      {header:"Observaciones",cell:r=>r.notes}, {header:"Estado",cell:r=>r.deviation ?
        <button className="font-semibold text-amber-700 underline dark:text-amber-300" onClick={()=>{setError("");select(r);}}>{r.action ? "Revisada" : "Revisar desviación"}</button> : "En rango"},
    ]}/>
    <Pagination page={Number(f.page)} count={q.data?.count ?? 0} onPage={p=>filter({page:String(p)})}/>
    {row && <Modal title={row.name + " · " + row.measured + " °C"} onClose={()=>{select(undefined);setError("");}}>
      <p className="text-sm">Contenido registrado al medir, sujeto a sus permisos. Esta referencia no determina el estado de los materiales.</p>
      <ErrorNote>{impact.error?.message || error}</ErrorNote>
      {impact.data && <div className="my-4 max-h-56 space-y-2 overflow-auto text-sm">
        {impact.data.lots && <p><b>Lotes · </b>{impact.data.lots.map((l:string[])=>l.join(" / ")).join(", ") || "Sin registros"}</p>}
        {impact.data.opened && <p><b>Envases abiertos · </b>{impact.data.opened.join(", ") || "Sin registros"}</p>}
        {impact.data.samples && <p><b>Muestras · </b>{impact.data.samples.join(", ") || "Sin registros"}</p>}
      </div>}
      {row.action ? <p>{row.reviewed_by} · {fmtDateTime(row.reviewed_at)} · {row.action}</p> : can("organization.units_manage") &&
        <form onSubmit={e=>{e.preventDefault();void submit(e.currentTarget,row.id);}}>
          <Field label="Acción correctiva"><textarea required className="input" maxLength={900} name="action"/></Field>
          <Button type="submit" disabled={busy}>Guardar revisión</Button>
        </form>}
    </Modal>}
  </div>;
}
