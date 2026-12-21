import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Download, Plus, ScanBarcode } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { api, downloadCsv, fmtDate, fmtDateTime, fmtQty } from "../api";
import { useAuth } from "../auth";
import { SearchSelect } from "../components/SearchSelect";
import { useFilters, useOptions } from "../hooks";
import { Button, DataTable, ErrorNote, Field, Modal, PageHeader, StateBadge, useToast } from "../ui";
import SupplyMessages from "./SupplyMessages";

type Parcel = { id: number; lot: string; quantity: number; remaining: number; state: string; source: string; expiry: string };
type Row = {
  id: number; product: number; name: string; code: string; unit: string; section: number; section_name: string;
  source: number; destination: number; origin: string; destination_name: string; temperature: string;
  minimum: string; target: string; automatic: boolean; enabled: boolean; local: number;
  order_id: number; number: string; created: string; closed: string; requested: number; received: number;
  central?: number; sent: number; held: number; pending: number; state: string; manual: boolean; parcels: Parcel[];
  lots?: { id: number; lot: string; free: number; code: string; expiry: string; location: string }[];
  events?: { action: string; qty: number; lot: string; at: string; user: string; notes: string; movement: number }[];
};
const actions: Record<string, string> = { prepare: "Preparar", dispatch: "Despachar", receive: "Recibir", return: "Devolver",
  release: "Liberar reserva", cancel: "Cancelar solicitud", request: "Solicitar", resize: "Recalcular", complete: "Completar" };
const text = "text-xs text-slate-500 dark:text-slate-400";
const product = (r: Row) => <div><b>{r.name}</b><div className={text}>{r.code} · {r.unit} · {r.temperature}</div></div>;
const destination = (r: Row) => <div>{r.section_name}<div className={text}>{r.destination_name}</div></div>;

function RuleEditor({ row, close, saved }: { row?: Row; close: () => void; saved: () => void }) {
  const [v, setV] = useState<any>(row ?? { product: "", section: "", source: "", destination: "", minimum: "", target: "", automatic: true, enabled: true });
  const [term, setTerm] = useState("");
  const products = useOptions("products", { is_active: true, search: term }, !row);
  const sections = useOptions("sections", { is_active: true }, !row);
  const locations = useOptions("locations", { section: v.section, is_active: true }, !row && !!v.section);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const options = (role: string) => locations.filter(l => l.supply_role === role).map(l => ({ value: String(l.id), label: l.code + " · " + (l.physical_path || l.name) }));
  const save = async () => {
    setBusy(true);
    try { await api("/supply/", { method: "PUT", body: v }); saved(); }
    catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  };
  return <Modal title={row ? "Editar regla de reposición" : "Nueva regla de reposición"} onClose={close}>
    <div className="space-y-4">
      {row ? <div>{product(row)}<p className="mt-2 text-sm">{row.origin} → {row.destination_name} · {row.section_name}</p></div> : <>
        <Field label="Sección de destino" required><SearchSelect ariaLabel="Sección de destino" value={v.section}
          options={sections.map(s => ({ value: String(s.id), label: s.name }))} onChange={section => setV({ ...v, section, source: "", destination: "" })} /></Field>
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Buscar en el catálogo"><input className="input" value={term} onChange={e => setTerm(e.target.value)} placeholder="Código o nombre" /></Field>
          <Field label="Producto" required><SearchSelect ariaLabel="Producto" options={products.map(p => ({ value: String(p.id), label: p.internal_code + " · " + p.name }))}
            value={v.product} onChange={id => setV({ ...v, product: id })} /></Field>
        </div>
        <Field label="Bodega central" required hint="Una unidad completa permite buscar lotes en sus compartimentos.">
          <SearchSelect ariaLabel="Bodega central" value={v.source} options={options("central")} disabled={!v.section} onChange={source => setV({ ...v, source })} /></Field>
        <Field label="Bodega satélite" required hint="Seleccione la ubicación exacta donde se registrarán los consumos.">
          <SearchSelect ariaLabel="Bodega satélite" value={v.destination} options={options("satellite")} disabled={!v.section} onChange={destination => setV({ ...v, destination })} /></Field>
        <Link className="block text-xs text-primary" to="/organizacion/unidades">Configurar la función de las unidades de almacenamiento</Link>
      </>}
      <div className="grid grid-cols-2 gap-3">{[["minimum", "Mínimo local"], ["target", "Reponer hasta"]].map(([k, label]) =>
        <Field key={k} label={label} required><input type="number" min="0.001" step="0.001" className="input" value={v[k]} onChange={e => setV({ ...v, [k]: e.target.value })} /></Field>)}</div>
      <label className="flex gap-2 text-sm"><input type="checkbox" checked={v.automatic} onChange={e => setV({ ...v, automatic: e.target.checked })} />Solicitar automáticamente al bajar del mínimo</label>
      {row && <label className="flex gap-2 text-sm"><input type="checkbox" checked={v.enabled} onChange={e => setV({ ...v, enabled: e.target.checked })} />Regla activa</label>}
      <ErrorNote>{error}</ErrorNote>
      <div className="flex justify-end gap-2"><Button variant="secondary" onClick={close}>Cancelar</Button>
        <Button disabled={busy || !v.product || !v.source || !v.destination || !v.section || !v.minimum || !v.target} onClick={save}>Guardar regla</Button></div>
    </div>
  </Modal>;
}

// También funciona en instalaciones de red local sin HTTPS.
function newKey() {
  const b = crypto.getRandomValues(new Uint8Array(16));
  return Array.from(b, n => n.toString(16).padStart(2, "0")).join("");
}

function Operation({ row, action, parcel, close, saved }: {
  row: Row; action: string; parcel?: Parcel; close: () => void; saved: () => void;
}) {
  const lot = row.lots?.[0];
  const max = action === "prepare" ? Math.min(row.pending, lot?.free ?? 0) : parcel?.remaining;
  const [qty, setQty] = useState(String(max ?? Math.max(Number(row.target) - row.local, 1)));
  const [notes, setNotes] = useState("");
  const [code, setCode] = useState("");
  const [key] = useState(newKey);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const editable = ["receive", "prepare", "return", "request"].includes(action);
  const reason = ["return", "cancel"].includes(action);
  const submit = async () => {
    setBusy(true);
    try {
      await api("/supply/", { method: "POST", body: { key, action, policy_id: row.id, order_id: row.order_id,
        balance_id: action === "prepare" ? lot?.id : undefined, parcel_id: parcel?.id, quantity: editable ? qty : undefined, code, notes } });
      saved();
    } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  };
  return <Modal title={actions[action] + " · " + (row.number || row.section_name)} onClose={close}>
    <form className="space-y-4" onSubmit={e => { e.preventDefault(); if (!busy) submit(); }}>
      {product(row)}
      <p className="text-sm">{parcel?.source ?? lot?.location ?? row.origin} → {row.destination_name}</p>
      {(parcel || action === "prepare") && <div className="rounded-md bg-slate-50 p-3 text-sm dark:bg-slate-800">
        <b>Lote {parcel?.lot || lot?.lot}</b> · Vence {fmtDate(parcel?.expiry || lot?.expiry)}
        <div>{action === "prepare" ? "Disponible en el primer lote FEFO" : "Cantidad pendiente"} · {fmtQty(parcel?.remaining ?? lot?.free)} {row.unit}</div>
      </div>}
      {editable && <Field label={"Cantidad en " + row.unit} required><input required className="input" type="number" min="0.001" max={max} step="0.001" value={qty} onChange={e => setQty(e.target.value)} /></Field>}
      {["prepare", "dispatch", "receive"].includes(action) && <Field label="Verificar por escaneo" hint="Código interno del lote o GS1 con lote. Si se deja vacío, confirme el lote manualmente.">
        <div className="flex items-center gap-2"><ScanBarcode size={18} /><input autoFocus className="input" value={code} onChange={e => setCode(e.target.value)} placeholder="Escanee el envase" /></div></Field>}
      {action === "cancel" && !row.manual && <p className="text-sm text-amber-700 dark:text-amber-300">La regla quedará en modo manual hasta que vuelva a activar la reposición automática.</p>}
      {action === "return" && <p className="text-sm">Confirme solo las unidades devueltas físicamente al origen. El faltante seguirá pendiente.</p>}
      <Field label={reason ? "Motivo" : "Observaciones"} required={reason}><input className="input" required={reason} maxLength={500} value={notes} onChange={e => setNotes(e.target.value)} /></Field>
      <ErrorNote>{error}</ErrorNote>
      <div className="flex justify-end gap-2"><Button variant="secondary" onClick={close}>Volver</Button>
        <Button type="submit" variant={reason ? "danger" : "primary"} disabled={busy}>{actions[action]}</Button></div>
    </form>
  </Modal>;
}

function Details({ id, close }: { id: number; close: () => void }) {
  const { data: r, error } = useQuery({ queryKey: ["supply", "detail", id], queryFn: () => api<Row>("/supply/", { params: { id } }) });
  return <Modal title={"Seguimiento · " + (r?.number ?? "")} wide onClose={close}>
    <ErrorNote>{error?.message}</ErrorNote>
    {r && <div className="space-y-4">{product(r)}<p className="text-sm">{r.origin} → {r.destination_name} · {r.section_name}</p>
      <DataTable rows={r.events ?? []} rowKey={e => e.at + e.action} columns={[
        { header: "Fecha", cell: e => fmtDateTime(e.at) }, { header: "Operación", cell: e => actions[e.action] },
        { header: "Lote", cell: e => e.lot || "—" }, { header: "Cantidad", cell: e => fmtQty(e.qty) },
        { header: "Usuario", cell: e => e.user }, { header: "Observación", cell: e => e.notes },
        { header: "Movimiento", cell: e => e.movement ?? "—" }]} />
    </div>}
  </Modal>;
}

export default function Supply() {
  const { can } = useAuth();
  const qc = useQueryClient();
  const toast = useToast();
  const [f, setF] = useFilters("supply", { tab: "pending", search: "", section: "", origin: "", temperature: "" });
  const [edit, setEdit] = useState<{ row?: Row }>();
  const [detail, setDetail] = useState<number>();
  const [op, setOp] = useState<{ row: Row; action: string; parcel?: Parcel }>();
  const tabs = [["pending", "Pendientes"], ["sent", "Por recibir"], ["rules", "Reglas de stock"], ["history", "Historial"]];
  if (can("settings.manage")) tabs.push(["messages", "Avisos"]);
  const tab = tabs.some(t => t[0] === f.tab) ? f.tab : "pending";
  const source = ["pending", "sent"].includes(tab) ? "open" : tab;
  const q = useQuery({ queryKey: ["supply", source], queryFn: () => api<Row[]>("/supply/", { params: { tab: source } }),
    enabled: tab !== "messages", refetchInterval: source === "open" ? 30000 : false });
  const data = q.data ?? [];
  const rows = data.filter(r => (tab !== "sent" || r.sent > 0) && (!f.section || f.section === r.section_name)
    && (!f.origin || f.origin === r.origin) && (!f.temperature || f.temperature === r.temperature)
    && [r.name, r.number, r.code, r.destination_name].join(" ").toLowerCase().includes(f.search.trim().toLowerCase()));
  const saved = () => {
    setEdit(undefined); setOp(undefined); toast("ok", "Cambios registrados.");
    for (const key of ["supply", "stock", "movements", "dashboard", "forecast", "planning"]) qc.invalidateQueries({ queryKey: [key] });
  };
  const act = (row: Row, action: string, parcel?: Parcel) => <Button className="!px-2 !py-1 text-xs" key={action}
    variant={["cancel", "release", "return"].includes(action) ? "ghost" : "secondary"}
    onClick={() => setOp({ row, action, parcel })}>{actions[action]}</Button>;
  const filter = (k: "section" | "origin" | "temperature", label: string, values: string[]) =>
    <select className="input w-auto max-w-xs" aria-label={label} value={f[k]} onChange={e => setF({ [k]: e.target.value })}>
      <option value="">{label}</option>{Array.from(new Set(values)).sort().map(x => <option key={x}>{x}</option>)}</select>;
  return <div>
    <PageHeader title="Reposición interna" subtitle="Desde bodega central hasta la ubicación de consumo de cada sección.">
      {tab === "rules" && can("supply.manage") && <Button onClick={() => setEdit({})}><Plus size={16} />Nueva regla</Button>}
      {tab === "pending" && can("supply.dispatch") && <Button variant="secondary" disabled={!rows.length} onClick={() => downloadCsv("preparacion.csv",
        [["Origen", "Sección", "Destino", "Producto", "Temperatura", "Por preparar", "Unidad", "Lote FEFO", "Disponible en lote", "Solicitud"],
        ...rows.filter(r => r.pending > 0).map(r => [r.lots?.[0]?.location || r.origin, r.section_name, r.destination_name, r.name, r.temperature, r.pending, r.unit, r.lots?.[0]?.lot, r.lots?.[0]?.free, r.number])])}><Download size={16}/>Lista de preparación</Button>}
    </PageHeader>
    <div className="mb-4 inline-flex flex-wrap rounded-md border border-slate-300 p-0.5 dark:border-slate-700" role="tablist">
      {tabs.map(([k, label]) => <button key={k} role="tab" aria-selected={tab === k} className={"rounded px-3 py-1.5 text-sm " + (tab === k ? "bg-primary text-white" : "hover:bg-slate-100 dark:hover:bg-slate-800")}
        onClick={() => setF({ tab: k, origin: "", section: "", temperature: "", search: "" })}>{label}</button>)}
    </div>
    {tab === "messages" ? <SupplyMessages /> : <>
      {source === "open" && <div className="mb-4 grid grid-cols-2 gap-3 lg:grid-cols-4">
        {[["Solicitudes abiertas", data.length], ["Sin stock local", data.filter(r => !Number(r.local)).length],
          ["En preparación", data.filter(r => r.held > 0).length], ["En tránsito", data.filter(r => r.sent > 0).length]].map(([k, n]) =>
          <div key={k} className="card p-4"><div className="text-xs font-medium uppercase tracking-wide text-slate-500">{k}</div><div className="mt-1 text-2xl font-semibold tabular-nums">{n}</div></div>)}
      </div>}
      <div className="mb-3 flex flex-wrap gap-2">
        <input className="input w-auto" placeholder="Buscar producto o solicitud" aria-label="Buscar" value={f.search} onChange={e => setF({ search: e.target.value })} />
        {filter("section", "Todas las secciones", data.map(r => r.section_name))}
        {filter("origin", "Todas las bodegas", data.map(r => r.origin))}
        {filter("temperature", "Todas las temperaturas", data.map(r => r.temperature))}
      </div>
      <ErrorNote>{q.error?.message}</ErrorNote>
      {tab === "rules" ? <DataTable rows={rows} loading={q.isLoading} rowKey={r => r.id} empty="No hay reglas. Asigne la función central o satélite en Organización del laboratorio y cree la primera regla." columns={[
        { header: "Producto", cell: product }, { header: "Desde", cell: r => r.origin }, { header: "Hacia", cell: destination },
        { header: "Mínimo / objetivo", cell: r => fmtQty(r.minimum) + " / " + fmtQty(r.target) },
        { header: "Local", cell: r => fmtQty(r.local) }, { header: "Modalidad", cell: r => <StateBadge state={r.enabled ? "active" : "inactive"} label={!r.enabled ? "Inactiva" : r.automatic ? "Automática" : "Manual"} /> },
        { header: "", cell: r => <div className="flex gap-1">{can("supply.manage") && <Button variant="ghost" onClick={() => setEdit({ row: r })}>Editar</Button>}{can("transfers.request") && r.enabled && act(r, "request")}</div> }
      ]} /> : <DataTable rows={rows} loading={q.isLoading} rowKey={r => r.order_id} empty={tab === "pending" ? "Sin reposiciones pendientes. Las reglas activas se evalúan al registrar consumos." : "Sin solicitudes en esta vista."} columns={[
        { header: "Solicitud", cell: r => <><button className="font-medium text-primary hover:underline" onClick={() => setDetail(r.order_id)}>{r.number}</button><div className={text}>{fmtDateTime(r.created)}</div></> },
        { header: "Producto", cell: product }, { header: "Destino", cell: destination },
        { header: "Local / mínimo", cell: r => <span className={!Number(r.local) ? "font-semibold text-red-600" : ""}>{fmtQty(r.local)} / {fmtQty(r.minimum)}</span> },
        { header: "Recibido / pedido", cell: r => <>{fmtQty(r.received)} / {fmtQty(r.requested)}<div className={text}>{r.manual ? "Manual" : "Automática"}</div></> },
        { header: tab === "history" ? "Cierre" : "Preparación y entrega", cell: r => tab === "history" ?
          <><StateBadge state={r.state === "done" ? "available" : "inactive"} label={r.state === "done" ? "Completada" : "Cancelada"} /><div className={text}>{fmtDateTime(r.closed)}</div></> :
          <div className="min-w-60 space-y-2">
            {r.pending > 0 && tab !== "sent" && <div>
              <div className="flex flex-wrap items-center gap-2"><StateBadge state={r.central != null && r.central < r.pending ? "warning" : "pending"} label={"Por preparar · " + fmtQty(r.pending)} />
              {!!r.lots?.length && act(r, "prepare")}</div>
              <div className={text}>{r.origin}{r.central != null && " · " + fmtQty(r.central) + " disponibles"}</div>
              {r.lots?.[0] && <div className={text}>FEFO · {r.lots[0].lot} · {fmtDate(r.lots[0].expiry)} · {r.lots[0].location}</div>}
            </div>}
            {r.parcels.filter(p => p.state === "sent" || (tab !== "sent" && p.state === "held")).map(p =>
              <div key={p.id}><div className="mb-1 text-xs">{p.state === "sent" ? "En tránsito" : "Preparado"} · {fmtQty(p.remaining)} · Lote {p.lot}</div>
                {p.state === "held" && can("supply.dispatch") && <>{act(r, "dispatch", p)}{act(r, "release", p)}</>}
                {p.state === "sent" && can("supply.receive") && <>{act(r, "receive", p)}{act(r, "return", p)}</>}
              </div>)}
            {can("supply.manage") && !Number(r.sent) && !Number(r.held) && act(r, "cancel")}
          </div> }
      ]}/>}
    </>}
    {edit && <RuleEditor row={edit.row} close={() => setEdit(undefined)} saved={saved} />}
    {op && <Operation {...op} close={() => setOp(undefined)} saved={saved} />}
    {detail && <Details id={detail} close={() => setDetail(undefined)} />}
  </div>;
}
