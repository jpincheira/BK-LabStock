import { useQuery } from "@tanstack/react-query";
import { ArrowLeftRight, Download } from "lucide-react";
import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api, fmtDateTime } from "../../api";
import { useAuth } from "../../auth";
import { Button, DataTable, ErrorNote, Field, PageHeader, useToast } from "../../ui";
import { download, GridPos, SampleCard, SampleCodeInput, TargetPicker, useInvalidateSamples, useSamplesOptions } from "./common";

/** Traslados individuales e historial de movimientos de muestras y racks. */
export default function Movements() {
  const { can } = useAuth();
  const [sp, setSp] = useSearchParams();
  const tab = sp.get("tab") ?? (can("samples.move") ? "move" : "samples");
  const tabs: [string, string, boolean][] = [["move", "Trasladar muestra", can("samples.move")], ["samples", "Historial de muestras", can("samples.audit")], ["racks", "Historial de racks", can("samples.audit")]];
  return (
    <div>
      <PageHeader title="Movimientos" subtitle="Traslados entre posiciones y racks; historial inmutable de todas las operaciones." />
      <div className="mb-3 inline-flex rounded-md border border-slate-300 dark:border-slate-700">
        {tabs.filter((t) => t[2]).map(([k, l]) => <button key={k} onClick={() => setSp({ tab: k })} className={`px-3 py-1.5 text-sm ${tab === k ? "bg-primary text-white" : ""}`}>{l}</button>)}
      </div>
      {tab === "move" && can("samples.move") && <MoveSample initial={sp.get("code") ?? undefined} />}
      {tab === "samples" && can("samples.audit") && <SampleHistory />}
      {tab === "racks" && can("samples.audit") && <RackHistory />}
    </div>
  );
}

function MoveSample({ initial }: { initial?: string }) {
  const toast = useToast();
  const inv = useInvalidateSamples();
  const [sample, setSample] = useState<any | null>(null);
  const [rack, setRack] = useState<any | null>(null);
  const [pos, setPos] = useState<GridPos | null>(null);
  const [reason, setReason] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState<any | null>(null);
  const submit = async () => {
    setBusy(true); setError("");
    try {
      const s = await api<any>(`/samples/items/${sample.id}/move/`, { method: "POST", body: { rack: rack.id, position: pos?.id ?? null, reason } });
      toast("ok", "Muestra trasladada."); inv(); setDone(s); setSample(null); setRack(null); setPos(null); setReason("");
    } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  };
  return (
    <div className="grid gap-4 lg:grid-cols-[380px_minmax(0,1fr)]">
      <div className="card space-y-3 p-4">
        <SampleCodeInput initial={initial} onFound={(s) => { setSample(s); setDone(null); }} />
        {sample && <SampleCard s={sample} />}
        {sample && sample.status !== "stored" && <ErrorNote>Solo se trasladan muestras almacenadas. {sample.status === "withdrawn" ? "Use «Retiros y devoluciones» para devolverla." : ""}</ErrorNote>}
        <Field label="Motivo del traslado" required><input className="input" value={reason} onChange={(e) => setReason(e.target.value)} placeholder="Reorganización, cambio de equipo…" /></Field>
        <ErrorNote>{error}</ErrorNote>
        <Button onClick={submit} disabled={busy || !sample || sample.status !== "stored" || !rack || !reason.trim()}><ArrowLeftRight size={14} /> Confirmar traslado</Button>
        {done && <div className="rounded-md bg-green-50 p-3 text-sm text-green-900 dark:bg-green-950/40 dark:text-green-200">Trasladada <b className="font-mono">{done.barcode}</b> a {done.location?.text}.</div>}
      </div>
      <div className="card min-w-0 p-4">
        {sample?.status === "stored" ? <TargetPicker rack={rack} position={pos} onChange={(r, p) => { setRack(r); setPos(p); }} /> : <p className="text-sm text-slate-500">Escanee la muestra para elegir el destino.</p>}
      </div>
    </div>
  );
}

function SampleHistory() {
  const o = useSamplesOptions();
  const toast = useToast();
  const { can } = useAuth();
  const [f, setF] = useState({ q: "", action: "", user: "", date_from: "", date_to: "" });
  const q = useQuery({ queryKey: ["samples-movements", f], queryFn: () => api<any[]>("/samples/movements/", { params: f }) });
  const set = (k: keyof typeof f) => (e: any) => setF({ ...f, [k]: e.target.value });
  const exp = (output: string) => download("/samples/movements/", { ...f, output }).catch((e) => toast("error", e.message));
  return (
    <div>
      <div className="card mb-3 flex flex-wrap items-end gap-2 p-3">
        <Field label="Código o motivo"><input className="input" value={f.q} onChange={set("q")} /></Field>
        <Field label="Acción"><select className="input" value={f.action} onChange={set("action")}><option value="">Todas</option>{o?.event_actions.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></Field>
        <Field label="Usuario"><input className="input" value={f.user} onChange={set("user")} /></Field>
        <Field label="Desde"><input type="date" className="input" value={f.date_from} onChange={set("date_from")} /></Field>
        <Field label="Hasta"><input type="date" className="input" value={f.date_to} onChange={set("date_to")} /></Field>
        {can("samples.export") && <div className="ml-auto flex gap-1">{["xlsx", "csv", "pdf"].map((x) => <Button key={x} variant="secondary" onClick={() => exp(x)}><Download size={14} /> {x === "xlsx" ? "Excel" : x.toUpperCase()}</Button>)}</div>}
      </div>
      <DataTable rows={q.data ?? []} loading={q.isLoading} rowKey={(e) => e.id} columns={[
        { header: "Fecha", cell: (e) => fmtDateTime(e.created_at) },
        { header: "Muestra", cell: (e) => <Link className="font-mono text-primary hover:underline" to={`/muestras/buscar?code=${encodeURIComponent(e.barcode)}`}>{e.barcode}</Link> },
        { header: "Acción", cell: (e) => e.action_label },
        { header: "Origen", cell: (e) => <span className="text-xs">{e.from_location || "—"}</span> },
        { header: "Destino", cell: (e) => <span className="text-xs">{e.to_location || "—"}</span> },
        { header: "Usuario", cell: (e) => e.user ?? "—" },
        { header: "Motivo", cell: (e) => <span className="text-xs">{e.reason}</span> },
      ]} />
    </div>
  );
}

const RACK_ACTIONS: [string, string][] = [["created", "Creación"], ["moved", "Traslado"], ["location_assigned", "Asignación de ubicación"], ["state", "Cambio de estado"], ["geometry", "Cambio de geometría"], ["position", "Bloqueo o reserva de posición"]];

function RackHistory() {
  const [action, setAction] = useState("");
  const q = useQuery({ queryKey: ["samples-rack-movements", action], queryFn: () => api<any[]>("/samples/movements/", { params: { kind: "racks", action } }) });
  return (
    <div>
      <div className="card mb-3 flex items-end gap-2 p-3">
        <Field label="Acción"><select className="input" value={action} onChange={(e) => setAction(e.target.value)}><option value="">Todas</option>{RACK_ACTIONS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></Field>
      </div>
      <DataTable rows={q.data ?? []} loading={q.isLoading} rowKey={(m) => m.id} columns={[
        { header: "Fecha", cell: (m) => fmtDateTime(m.created_at) },
        { header: "Rack", cell: (m) => <Link className="text-primary hover:underline" to={`/muestras/racks?rack=${m.rack}`}>{m.rack_name}</Link> },
        { header: "Acción", cell: (m) => m.action_label },
        { header: "Origen", cell: (m) => <span className="text-xs">{m.from_location || "—"}</span> },
        { header: "Destino", cell: (m) => <span className="text-xs">{m.to_location || "—"}</span> },
        { header: "Muestras", cell: (m) => m.sample_count },
        { header: "Usuario", cell: (m) => m.user ?? "—" },
        { header: "Motivo", cell: (m) => <span className="text-xs">{m.reason}</span> },
      ]} />
    </div>
  );
}
