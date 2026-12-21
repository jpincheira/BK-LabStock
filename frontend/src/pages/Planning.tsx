import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router-dom";
import { api, downloadCsv, fmtDate, fmtQty } from "../api";
import { useAuth } from "../auth";
import { useFilters } from "../hooks";
import { Button, DataTable, ErrorNote, Field, Modal, PageHeader, StateBadge, useToast } from "../ui";

const states = {
  red: ["expired", "Cobertura insuficiente"], yellow: ["warning", "Compra próxima"],
  ordered: ["pending", "En abastecimiento"], normal: ["available", "Normal"],
  low: ["low", "Bajo el mínimo manual"], manual: ["inactive", "Mínimo manual"],
};
const modes = { manual: "Manual", suggest: "Sugerencias", auto: "Automático" };
type Plan = {
  product: number; name: string; code: string; unit: string; supplier: string; lead: number | null;
  mean_lead: number | null; max_lead: number | null; samples: number; mode: keyof typeof modes;
  central: number; satellite: number; other: number; transit: number; total: number; rate: number;
  margin: number; history: number; min_days: number; min_events: number; release_days: number; lead_source: string;
  network: boolean; days: number; events: number; ready: boolean; predictive: boolean; state: keyof typeof states;
  accepted_min: number | null; manual_min: number; yellow?: number; critical?: number; coverage?: number;
  depletion?: string; slack?: number; order_by?: string; deficit?: number; compatible?: number; reduction?: number;
  orders: { number: string; eta?: string; qty: number; counted: boolean }[];
};
const endpoint = "/supply/planning/";
const small = "text-xs text-slate-500 dark:text-slate-400";
const badge = (r: Plan) => <StateBadge state={states[r.state][0]} label={states[r.state][1]} />;
export function deadline(r: Plan) {
  if (!r.predictive || r.slack == null) return "—";
  if (r.slack < 0) return "Faltan " + fmtQty(r.deficit) + " " + r.unit;
  if (!r.slack) return "Emitir OC hoy";
  return r.state === "ordered" ? "Entrega prevista" : fmtDate(r.order_by);
}

function Review({ item: p, close }: { item: Plan; close: () => void }) {
  const [v, set] = useState(p);
  const { can } = useAuth();
  const toast = useToast();
  const qc = useQueryClient();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const edit = can("products.manage");
  const save = async (accept: boolean) => {
    setBusy(true);
    try {
      await api(endpoint, { method: "PUT", body: { ...v, accept } });
      await qc.invalidateQueries({ queryKey: ["planning"] });
      toast("ok", accept ? "Sugerencia aceptada." : "Planificación guardada."); close();
    } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  };
  const fields = [["margin", "Anticipación (días)"], ["history", "Historial (días)"], ["min_days", "Días mínimos"],
    ["min_events", "Egresos mínimos"], ["release_days", "Liberación (días)"]] as const;
  return <Modal title={p.name + " · " + p.code} onClose={close} wide>
    <div className="space-y-4 text-sm">
      <div className="flex flex-wrap items-center justify-between gap-2">{badge(p)}<span>{p.supplier || "Sin proveedor preferente"} · {p.lead == null ? "Plazo sin configurar" : p.lead + " días de entrega"}</span></div>
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-5">
        {[["Central", p.central], ["Satélites", p.satellite], ["En tránsito", p.transit], ["Independiente", p.other], ["Total", p.total]].map(([k, n]) =>
          <div key={k} className="rounded-md bg-slate-50 p-3 dark:bg-slate-800"><div className={small}>{k}</div><b className="text-lg">{fmtQty(n)}</b></div>)}
      </div>
      <div className="space-y-1">
        {p.network && <p className={small}>Las unidades independientes se muestran aparte y se excluyen de la cobertura de la red.</p>}
        <p>Consumo registrado en satélites · {p.events} egresos en {p.days} días. Mínimo manual del catálogo · {fmtQty(p.manual_min)} {p.unit}.</p>
        {p.ready ? <>
          <p>Demanda estimada · {fmtQty(p.rate)} {p.unit}/día. Con el stock actual quedan {fmtQty(p.coverage)} días hasta el {fmtDate(p.depletion)}.</p>
          <p>Umbrales sugeridos · Amarillo desde {fmtQty(p.yellow)} {p.unit}. Para cubrir el plazo se necesitan {fmtQty(p.critical)} {p.unit}.</p>
          {p.accepted_min != null && <p>Mínimo aceptado para dimensionar la compra · {fmtQty(p.accepted_min)} {p.unit}. Los avisos siguen la cobertura actual.</p>}
          {p.predictive && <b className="block">{deadline(p)}</b>}
        </> : <p className="text-amber-700 dark:text-amber-300">Se conserva el mínimo manual. Revise el plazo del proveedor y la cantidad de consumos y días registrados.</p>}
        {p.state === "red" && <div className="rounded-md bg-red-50 p-3 text-red-800 dark:bg-red-950 dark:text-red-200">
          <b>Déficit proyectado de {fmtQty(p.deficit)} {p.unit}.</b> El ritmo compatible con la cobertura es de {fmtQty(p.compatible)} {p.unit}/día, un {fmtQty(p.reduction)} % inferior al habitual. Revise entregas anticipadas y redistribución con la jefatura. Este cálculo es informativo.
        </div>}
      </div>
      {!!p.orders.length && <DataTable rows={p.orders} rowKey={r => r.number} columns={[
        { header: "Orden", cell: r => r.number }, { header: "Saldo", cell: r => fmtQty(r.qty) },
        { header: "Llegada", cell: r => fmtDate(r.eta) }, { header: "Proyección", cell: r => r.counted ? "Según fecha" : "Revisar fecha de entrega" }]} />}
      <fieldset disabled={!edit} className="space-y-3 border-t pt-4 dark:border-slate-700">
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Planificación por producto"><select className="input" value={v.mode} onChange={e => set({ ...v, mode: e.target.value as Plan["mode"] })}>
            {Object.entries(modes).map(([key, name]) => <option key={key} value={key}>{name}</option>)}</select></Field>
          <Field label="Plazo del proveedor"><select className="input" value={v.lead_source} onChange={e => set({ ...v, lead_source: e.target.value })}>
            <option value="supplier">Ficha del proveedor</option><option value="mean">Promedio histórico</option><option value="max">Mayor plazo observado</option></select></Field>
        </div>
        <p className={small}>{p.samples ? p.samples + " órdenes con recepción · Promedio " + fmtQty(p.mean_lead) + " días · Mayor plazo " + fmtQty(p.max_lead) + " días." : "Sin entregas históricas. Se usa el plazo del proveedor preferente."}</p>
        <div className="grid grid-cols-2 gap-3 md:grid-cols-5">
          {fields.map(([k, label]) => <Field label={label} key={k}><input className="input" type="number" min={k === "release_days" ? 0 : 1} value={v[k]} onChange={e => set({ ...v, [k]: Number(e.target.value) })} /></Field>)}
        </div>
        <p className={small}>El modo automático actualiza los límites al recalcular. En sugerencias, guarde primero y revise los valores antes de aceptarlos. El mínimo manual se conserva como respaldo. Ninguna modalidad emite órdenes.</p>
      </fieldset>
      <ErrorNote>{error}</ErrorNote>
      <div className="flex flex-wrap items-center justify-end gap-2">
        {can("purchasing.request") && <Link className="mr-auto text-primary" to={"/mis-solicitudes?nueva=1&producto=" + p.product}>Solicitar compra</Link>}
        <Button variant="secondary" onClick={close}>Cerrar</Button>
        {edit && p.ready && p.mode === "suggest" && p === v && <Button disabled={busy} onClick={() => save(true)}>Aceptar sugerencia</Button>}
        {edit && <Button disabled={busy || v === p} onClick={() => save(false)}>Guardar cambios</Button>}
      </div>
    </div>
  </Modal>;
}

export default function Planning() {
  const [f, setF] = useFilters("planning", { search: "", state: "", mode: "" });
  const [opened, open] = useState<Plan>();
  const { data, error, isLoading } = useQuery({ queryKey: ["planning"], queryFn: () => api<Plan[]>(endpoint), refetchInterval: 60000 });
  const rows = (data || []).filter(r => (!f.state || f.state === r.state) && (!f.mode || f.mode === r.mode)
    && [r.code, r.name, r.supplier].join(" ").toLowerCase().includes(f.search.trim().toLowerCase()));
  return <div>
    <PageHeader title="Planificación de compras" subtitle="Cobertura consolidada del laboratorio según el consumo de las bodegas satélite. Plazos en días corridos.">
      <Button variant="secondary" onClick={() => downloadCsv("planificacion.csv", [
        ["Código", "Producto", "Central", "Satélites", "En tránsito", "Independiente", "Total", "Unidad", "Consumo diario", "Plazo", "Cobertura", "Estado", "Déficit", "Margen OC"],
        ...rows.map(r => [r.code, r.name, r.central, r.satellite, r.transit, r.other, r.total, r.unit, r.rate, r.lead, r.coverage, states[r.state][1], r.deficit, r.slack])])}>Exportar datos</Button>
    </PageHeader>
    <div className="mb-4 grid grid-cols-2 gap-3 md:grid-cols-4">
      {(["red", "yellow", "ordered", "low"] as const).map(k => <button key={k} onClick={() => setF({state: f.state === k ? "" : k})}
        className={"card p-4 text-left " + (f.state === k ? "ring-2 ring-primary" : "")}>
        <StateBadge state={states[k][0]} label={states[k][1]} /><div className="mt-2 text-2xl font-semibold tabular-nums">{(data || []).filter(p => p.state === k).length}</div>
      </button>)}
    </div>
    <div className="mb-3 flex flex-wrap gap-2">
      <input className="input w-64" placeholder="Producto, código o proveedor" aria-label="Buscar" value={f.search} onChange={e => setF({ search: e.target.value })} />
      <select className="input w-auto" aria-label="Estado" value={f.state} onChange={e => setF({ state: e.target.value })}>
        <option value="">Todos los estados</option>{Object.entries(states).map(([k, x]) => <option key={k} value={k}>{x[1]}</option>)}</select>
      <select className="input w-auto" aria-label="Modalidad" value={f.mode} onChange={e => setF({ mode: e.target.value })}>
        <option value="">Todas las modalidades</option>{Object.entries(modes).map(([k, x]) => <option key={k} value={k}>{x}</option>)}</select>
    </div>
    <ErrorNote>{error?.message}</ErrorNote>
    <DataTable rows={rows} loading={isLoading} rowKey={r => r.product} columns={[
      { header: "Producto", cell: r => <><button className="text-left font-medium text-primary hover:underline" onClick={() => open(r)}>{r.name}</button><div className={small}>{r.code} · {modes[r.mode]}</div></> },
      { header: "Central / satélites", cell: r => fmtQty(r.central) + " / " + fmtQty(r.satellite) },
      { header: "Total", cell: r => <b>{fmtQty(r.total)} {r.unit}</b> },
      { header: "Consumo/día", cell: r => r.days ? fmtQty(r.rate) : "—" },
      { header: "Entrega", cell: r => r.lead == null ? "Sin plazo" : r.lead + " días" },
      { header: "Cobertura", cell: r => r.ready ? fmtQty(r.coverage) + " días" : "—" },
      { header: "Situación", cell: r => <>{badge(r)}<div className={small}>{deadline(r)}</div></> },
      { header: "", cell: r => <Button variant="ghost" onClick={() => open(r)}>Revisar</Button> }
    ]} />
    <p className={"mt-3 " + small}>La proyección usa el stock central, satélite y en tránsito interno. En modo manual o sin historial se incluyen también las unidades independientes. Se excluyen los lotes vencidos y sin liberar.</p>
    {opened && <Review item={opened} close={() => open(undefined)} />}
  </div>;
}
