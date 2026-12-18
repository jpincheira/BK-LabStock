import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useSearchParams } from "react-router-dom";
import { api, fmtDate, fmtMoney } from "../api";
import { useAuth } from "../auth";
import { Attachments } from "../components/Attachments";
import { useFilters, useList, useOptions } from "../hooks";
import { Button, DataTable, ErrorNote, Field, Modal, PageHeader, Pagination } from "../ui";

const fields = [
  ["code", "Código"], ["name", "Nombre"], ["brand", "Marca"], ["model", "Modelo"], ["serial", "N.º de serie"],
  ["place", "Ubicación"], ["installed", "Instalación", "date"], ["warranty", "Fin de garantía", "date"],
  ["maintenance_due", "Próxima mantención", "date"], ["calibration_due", "Próxima calibración", "date"],
  ["provider", "Servicio técnico"],
];
const kinds = { maintenance: "Mantención preventiva", calibration: "Calibración", check: "Verificación", failure: "Falla", repair: "Mantención correctiva" };
function Editor({ asset, event, onDone, onClose }: { asset?: any; event: boolean; onDone: () => void; onClose: () => void }) {
  const { can, me } = useAuth();
  const sections = useOptions("sections", { is_active: true }, !event);
  const [kind, setKind] = useState("maintenance");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const save = async (form: HTMLFormElement) => {
    setBusy(true); setError("");
    const body = Object.fromEntries(new FormData(form));
    const data = Object.fromEntries(Object.entries(body).map(([k, v]) =>
      [k, !v && ["installed", "warranty", "maintenance_due", "calibration_due", "next_date", "cost_clp"].includes(k) ? null : v]));
    try {
      await api(asset ? "/instruments/" + asset.id + "/" + (event ? "intervene/" : "") : "/instruments/",
        { method: !asset || event ? "POST" : "PATCH", body: data });
      onDone();
    } catch (e) { setError((e as Error).message); }
    finally { setBusy(false); }
  };
  return <Modal title={event ? "Registrar intervención" : asset ? "Editar equipo" : "Nuevo equipo"} onClose={onClose} wide>
    <form className="grid gap-3 sm:grid-cols-2" onSubmit={e => { e.preventDefault(); void save(e.currentTarget); }}>
      {event ? <>
        <Field label="Intervención"><select className="input" name="kind" value={kind} onChange={e => setKind(e.target.value)}>
          {Object.entries(kinds).map(([k,v]) => <option key={k} value={k}>{v}</option>)}</select></Field>
        <Field label="Fecha"><input className="input" type="date" required name="date" defaultValue={new Date().toLocaleDateString("sv-SE")}/></Field>
        <Field label="Servicio técnico"><input className="input" name="provider" defaultValue={asset.provider}/></Field>
        {can("products.view_prices") && <Field label="Costo en CLP"><input type="number" className="input" name="cost_clp" min={0}/></Field>}
        {["maintenance","calibration"].includes(kind) && <Field label="Próxima fecha" required><input name="next_date" className="input" type="date" required/></Field>}
        <Field label="Detalle" className="sm:col-span-2"><textarea className="input" name="details" required maxLength={1000}/></Field>
      </> : <>
        {fields.map(([k, label, type]) => <Field key={k} label={label}><input className="input" name={k} type={type || "text"}
          defaultValue={asset?.[k] ?? ""} required={["code","name","place"].includes(k)} /></Field>)}
        <Field label="Sección propietaria"><select className="input" name="section" disabled={!!asset} required defaultValue={asset?.section ?? me?.default_section ?? ""}>
          <option value="">Seleccione</option>{sections.filter(s => !me?.section_ids || me.section_ids.includes(s.id)).map(s => <option key={s.id} value={s.id}>{s.name}</option>)}</select></Field>
        <Field label="Estado"><select className="input" name="status" defaultValue={asset?.status ?? "active"}><option value="active">Operativo</option><option value="repair">En reparación</option><option value="retired">De baja</option></select></Field>
      </>}
      <div className="sm:col-span-2"><ErrorNote>{error}</ErrorNote><Button type="submit" disabled={busy}>Guardar</Button></div>
    </form>
  </Modal>;
}

export default function Instruments() {
  const { can } = useAuth();
  const [sp, setSp] = useSearchParams();
  const [filters, setFilters] = useFilters("instruments", { search: "", due: "", page: "1" });
  const id = Number(sp.get("id"));
  const manage = can("organization.units_manage");
  const [edit, setEdit] = useState<"new" | "edit" | "event">();
  const qc = useQueryClient();
  const list = useList("instruments", filters, !id);
  const detail = useQuery({ queryKey: ["instruments", id], queryFn: () => api("/instruments/" + id + "/"), enabled: !!id });
  const history = useQuery({ queryKey: ["instruments", id, "history"], queryFn: () => api<any[]>("/instruments/" + id + "/history/"), enabled: !!id });
  const item = detail.data;
  return <div className="space-y-4">
    <PageHeader title={item?.name || "Equipos y mantenciones"} subtitle={item?.section_name || "Hoja de vida, intervenciones y próximas fechas."}>
      {id ? <Button variant="secondary" onClick={() => setSp({})}>Volver a equipos</Button> : manage && <Button onClick={() => setEdit("new")}>Nuevo equipo</Button>}
    </PageHeader>
    <ErrorNote>{(list.error || detail.error || history.error)?.message}</ErrorNote>
    {id ? item && <>
      <div className="card grid grid-cols-2 gap-4 p-4 md:grid-cols-4">{fields.map(([k,label,type]) =>
        <div key={k}><div className="text-xs text-slate-500">{label}</div>{item[k] ? type === "date" ? fmtDate(item[k]) : item[k] : "—"}</div>)}
        <div><div className="text-xs text-slate-500">Estado</div>{item.status_label}</div>
      </div>
      <div className="flex flex-wrap items-center gap-3">
        {manage && <><Button onClick={() => setEdit("event")}>Registrar intervención</Button><Button variant="secondary" onClick={() => setEdit("edit")}>Editar ficha</Button></>}
        <a className="text-sm text-primary underline" target="_blank" rel="noreferrer" href={"/api/instruments/" + id + "/label/"}>Etiqueta QR</a>
      </div>
      <DataTable rows={history.data ?? []} loading={history.isLoading} rowKey={r => r.id} empty="Sin intervenciones." columns={[
        {header:"Fecha", cell:r=>fmtDate(r.date)}, {header:"Intervención", cell:r=>r.label}, {header:"Detalle", cell:r=>r.details},
        {header:"Servicio técnico", cell:r=>r.provider || "—"}, {header:"Registro", cell:r=>r.operator},
        {header:"Próxima", cell:r=>fmtDate(r.next_date)}, {header:"Costo", cell:r=>r.cost_clp == null ? "—" : fmtMoney(r.cost_clp, "CLP")},
      ]}/>
      <Attachments entity="instrument" id={id} canManage={manage} title="Certificados y documentos" kinds={["other", "datasheet", "image"]}/>
    </> : <>
      <div className="flex flex-wrap items-center gap-3"><input className="input max-w-md" placeholder="Equipo, código, serie o ubicación" value={filters.search} onChange={e=>setFilters({ search:e.target.value })}/>
        <label className="text-sm"><input type="checkbox" checked={filters.due === "1"} onChange={e=>setFilters({ due:e.target.checked ? "1" : "" })}/> Vencidos y próximos 30 días</label></div>
      <DataTable rows={list.data?.results ?? []} loading={list.isLoading} rowKey={r=>r.id} empty="Sin equipos para este filtro." columns={[
        {header:"Equipo",cell:r=><button className="text-primary underline" onClick={()=>setSp({id:String(r.id)})}>{r.code} · {r.name}</button>},
        {header:"Sección",cell:r=>r.section_name}, {header:"Ubicación",cell:r=>r.place},
        {header:"Mantención",cell:r=>fmtDate(r.maintenance_due)}, {header:"Calibración",cell:r=>fmtDate(r.calibration_due)},
        {header:"Estado",cell:r=><>{r.status_label}{r.due != null && r.due <= 30 && <div className="font-semibold text-amber-700 dark:text-amber-300">{r.due < 0 ? "Plazo vencido" : "Plazo en " + r.due + " días"}</div>}</>},
      ]}/>
      <Pagination page={Number(filters.page)} count={list.data?.count ?? 0} onPage={p=>setFilters({page:String(p)})}/>
    </>}
    {edit && <Editor event={edit==="event"} asset={edit === "new" ? undefined : item} onClose={()=>setEdit(undefined)}
      onDone={()=>{ setEdit(undefined); qc.invalidateQueries({ queryKey:["instruments"] }); }}/>}
  </div>;
}
