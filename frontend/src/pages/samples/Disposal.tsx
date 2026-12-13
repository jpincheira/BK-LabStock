import { useQuery } from "@tanstack/react-query";
import { CalendarPlus, Download, ShieldAlert, Trash2 } from "lucide-react";
import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api, fmtDate, fmtDateTime } from "../../api";
import { useAuth } from "../../auth";
import { Button, DataTable, ErrorNote, Field, PageHeader, useToast } from "../../ui";
import { download, ModalForm, RackSelect, SampleCard, SampleCodeInput, SampleStatus, useInvalidateSamples, useSamplesOptions } from "./common";

/** Conservación y descarte: las muestras nunca se eliminan solas; el descarte es explícito, justificado y auditado. */
export default function Disposal() {
  const { can } = useAuth();
  const [sp, setSp] = useSearchParams();
  const tab = sp.get("tab") ?? "due";
  const tabs: [string, string, boolean][] = [["due", "Por vencer y vencidas", true], ["sample", "Descartar por código", can("samples.discard")], ["rack", "Descartar contenido de un rack", can("samples.discard")], ["history", "Descartes registrados", true]];
  return (
    <div>
      <PageHeader title="Conservación y descarte" subtitle="Revise los plazos de conservación, extiéndalos, retenga muestras o registre su eliminación." />
      <div className="mb-3 inline-flex flex-wrap rounded-md border border-slate-300 dark:border-slate-700">
        {tabs.filter((t) => t[2]).map(([k, l]) => <button key={k} onClick={() => setSp({ tab: k })} className={`px-3 py-1.5 text-sm ${tab === k ? "bg-primary text-white" : ""}`}>{l}</button>)}
      </div>
      {tab === "due" && <Due initialOverdue={sp.get("overdue") === "1"} />}
      {tab === "sample" && <BySample initial={sp.get("code") ?? undefined} />}
      {tab === "rack" && <ByRack />}
      {tab === "history" && <History />}
    </div>
  );
}

type Action = { kind: "extend" | "hold" | "release" | "discard"; samples: any[] } | null;

function Due({ initialOverdue }: { initialOverdue: boolean }) {
  const { can } = useAuth();
  const toast = useToast();
  const o = useSamplesOptions();
  const [f, setF] = useState({ days: String(o?.config.discard_warn_days ?? 7), overdue: initialOverdue ? "1" : "", include_hold: "", section: "" });
  const [sel, setSel] = useState<Set<number>>(new Set());
  const [action, setAction] = useState<Action>(null);
  const q = useQuery({ queryKey: ["samples-due", f], queryFn: () => api<any[]>("/samples/due/", { params: f }) });
  const rows = q.data ?? [];
  const chosen = rows.filter((r) => sel.has(r.id));
  const toggle = (id: number) => setSel((s) => { const n = new Set(s); n.has(id) ? n.delete(id) : n.add(id); return n; });
  return (
    <div>
      <div className="card mb-3 flex flex-wrap items-end gap-2 p-3">
        <Field label="Vencen en los próximos (días)"><input type="number" min={0} className="input w-28" value={f.days} onChange={(e) => setF({ ...f, days: e.target.value })} /></Field>
        <Field label="Sección"><select className="input" value={f.section} onChange={(e) => setF({ ...f, section: e.target.value })}><option value="">Todas</option>{o?.sections.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}</select></Field>
        <label className="flex items-center gap-2 py-2 text-sm"><input type="checkbox" checked={f.overdue === "1"} onChange={(e) => setF({ ...f, overdue: e.target.checked ? "1" : "" })} /> Solo vencidas</label>
        <label className="flex items-center gap-2 py-2 text-sm"><input type="checkbox" checked={f.include_hold === "1"} onChange={(e) => setF({ ...f, include_hold: e.target.checked ? "1" : "" })} /> Incluir retenidas</label>
        {can("samples.export") && <Button variant="secondary" className="ml-auto" onClick={() => download("/samples/due/", { ...f, output: "xlsx" }).catch((e) => toast("error", e.message))}><Download size={14} /> Excel</Button>}
      </div>
      {!!chosen.length && (
        <div className="mb-2 flex flex-wrap items-center gap-2 rounded-md bg-slate-100 p-2 text-sm dark:bg-slate-800">
          <b>{chosen.length} seleccionada(s)</b>
          {can("samples.retention_manage") && <Button variant="secondary" onClick={() => setAction({ kind: "extend", samples: chosen })}><CalendarPlus size={14} /> Extender conservación</Button>}
          {can("samples.retention_manage") && <Button variant="secondary" onClick={() => setAction({ kind: "hold", samples: chosen })}><ShieldAlert size={14} /> Retener</Button>}
          {can("samples.retention_manage") && chosen.some((s) => s.on_hold) && <Button variant="secondary" onClick={() => setAction({ kind: "release", samples: chosen.filter((s) => s.on_hold) })}>Liberar retención</Button>}
          {can("samples.discard") && <Button variant="danger" onClick={() => setAction({ kind: "discard", samples: chosen })}><Trash2 size={14} /> Descartar</Button>}
        </div>
      )}
      <DataTable rows={rows} loading={q.isLoading} rowKey={(s) => s.id} empty="No hay muestras próximas a su fecha de eliminación." columns={[
        { header: "", cell: (s) => <input type="checkbox" aria-label={`Seleccionar ${s.barcode}`} checked={sel.has(s.id)} onChange={() => toggle(s.id)} /> },
        { header: "Muestra", cell: (s) => <Link className="font-mono text-primary hover:underline" to={`/muestras/buscar?code=${encodeURIComponent(s.barcode)}`}>{s.barcode}</Link> },
        { header: "Tipo", cell: (s) => s.sample_type_name || "—" },
        { header: "Ubicación", cell: (s) => <span className="text-xs">{s.location?.text ?? s.last_known_location ?? "—"}</span> },
        { header: "Política", cell: (s) => s.retention_policy_name ?? "—" },
        { header: "Eliminación programada", cell: (s) => <span className={s.days_left < 0 ? "font-semibold text-red-600" : "text-amber-700 dark:text-amber-400"}>{fmtDate(s.discard_due)} ({s.days_left < 0 ? `vencida hace ${-s.days_left} d` : `en ${s.days_left} d`})</span> },
        { header: "Estado", cell: (s) => <div className="flex gap-1"><SampleStatus s={s} />{s.on_hold && <span className="text-xs font-semibold text-amber-700">Retenida</span>}</div> },
      ]} />
      {action && <ActionModal action={action} onClose={(ok) => { setAction(null); if (ok) setSel(new Set()); }} />}
    </div>
  );
}

function ActionModal({ action, onClose, rack, expected }: { action: NonNullable<Action>; onClose: (ok: boolean) => void; rack?: any; expected?: number }) {
  const toast = useToast();
  const inv = useInvalidateSamples();
  const [v, setV] = useState({ reason: "", method: "", discard_due: "", indefinite: false, confirm: "" });
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const n = rack ? expected ?? 0 : action.samples.length;
  const title = { extend: "Extender período de conservación", hold: "Retener muestras", release: "Liberar retención", discard: "Descartar muestras" }[action.kind];
  const submit = async () => {
    setBusy(true); setError("");
    try {
      if (action.kind === "discard") {
        if (v.confirm.trim().toUpperCase() !== "DESCARTAR") throw new Error("Escriba DESCARTAR para confirmar.");
        await api("/samples/disposals/", { method: "POST", body: rack ? { rack: rack.id, expected_count: expected, reason: v.reason, method: v.method } : { samples: action.samples.map((s) => s.id), expected_count: n, reason: v.reason, method: v.method } });
        toast("ok", `${n} muestra(s) descartada(s).`);
      } else {
        const failed: string[] = [];
        for (const s of action.samples) {
          try {
            if (action.kind === "extend") await api(`/samples/items/${s.id}/extend/`, { method: "POST", body: { discard_due: v.discard_due || null, indefinite: v.indefinite, reason: v.reason } });
            else await api(`/samples/items/${s.id}/hold/`, { method: "POST", body: { hold: action.kind === "hold", reason: v.reason } });
          } catch (e) { failed.push(`${s.barcode}: ${(e as Error).message}`); }
        }
        if (failed.length) { inv(); throw new Error(failed.join(" · ")); }
        toast("ok", "Cambios registrados.");
      }
      inv(); onClose(true);
    } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  };
  return (
    <ModalForm title={title} onClose={() => onClose(false)} onSubmit={submit} busy={busy} error={error} danger={action.kind === "discard"} submitLabel={action.kind === "discard" ? `Descartar ${n} muestra(s)` : "Confirmar"}>
      <p className="text-sm">{rack ? <>Todo el contenido del rack <b>{rack.display_name}</b>: <b>{n}</b> muestra(s).</> : <>{n} muestra(s): <span className="font-mono text-xs">{action.samples.slice(0, 12).map((s) => s.barcode).join(", ")}{n > 12 ? "…" : ""}</span></>}</p>
      {action.kind === "extend" && <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Nueva fecha de eliminación"><input type="date" className="input" value={v.discard_due} disabled={v.indefinite} onChange={(e) => setV({ ...v, discard_due: e.target.value })} /></Field>
        <label className="flex items-center gap-2 self-end py-2 text-sm"><input type="checkbox" checked={v.indefinite} onChange={(e) => setV({ ...v, indefinite: e.target.checked })} /> Conservación indefinida</label>
      </div>}
      {action.kind === "discard" && <>
        <p className="rounded-md bg-red-50 p-2 text-sm text-red-800 dark:bg-red-950/40 dark:text-red-200">El descarte libera las posiciones y no se puede deshacer. Las muestras retenidas no se pueden descartar. El historial se conserva.</p>
        <Field label="Método de eliminación"><input className="input" value={v.method} onChange={(e) => setV({ ...v, method: e.target.value })} placeholder="Residuos biológicos (REAS), autoclave…" /></Field>
      </>}
      <Field label={action.kind === "extend" ? "Justificación" : "Motivo"} required><input className="input" value={v.reason} onChange={(e) => setV({ ...v, reason: e.target.value })} required /></Field>
      {action.kind === "discard" && <Field label="Escriba DESCARTAR para confirmar" required><input className="input" value={v.confirm} onChange={(e) => setV({ ...v, confirm: e.target.value })} /></Field>}
    </ModalForm>
  );
}

function BySample({ initial }: { initial?: string }) {
  const { can } = useAuth();
  const [s, setS] = useState<any | null>(null);
  const [action, setAction] = useState<Action>(null);
  const [key, setKey] = useState(0);
  return (
    <div className="card max-w-xl space-y-3 p-4">
      <SampleCodeInput key={key} initial={key === 0 ? initial : undefined} onFound={setS} />
      {s && <SampleCard s={s} />}
      {s && s.status === "discarded" && <ErrorNote>La muestra ya fue descartada.</ErrorNote>}
      {s && s.status !== "discarded" && <div className="flex flex-wrap gap-2">
        {can("samples.retention_manage") && <Button variant="secondary" onClick={() => setAction({ kind: "extend", samples: [s] })}><CalendarPlus size={14} /> Extender</Button>}
        {can("samples.retention_manage") && <Button variant="secondary" onClick={() => setAction({ kind: s.on_hold ? "release" : "hold", samples: [s] })}><ShieldAlert size={14} /> {s.on_hold ? "Liberar retención" : "Retener"}</Button>}
        <Button variant="danger" disabled={s.on_hold} onClick={() => setAction({ kind: "discard", samples: [s] })}><Trash2 size={14} /> Descartar</Button>
      </div>}
      {action && <ActionModal action={action} onClose={(ok) => { setAction(null); if (ok) { setS(null); setKey(key + 1); } }} />}
    </div>
  );
}

function ByRack() {
  const [rack, setRack] = useState<any | null>(null);
  const [action, setAction] = useState<Action>(null);
  const n = rack?.summary?.occupied ?? 0;
  return (
    <div className="card max-w-xl space-y-3 p-4">
      <RackSelect value={rack?.id ?? null} onChange={setRack} label="Rack" />
      {rack && <p className="text-sm">El rack contiene <b>{n}</b> muestra(s). Si el contenido cambia antes de confirmar, el sistema rechazará el descarte.</p>}
      <Button variant="danger" disabled={!rack || !n} onClick={() => setAction({ kind: "discard", samples: [] })}><Trash2 size={14} /> Descartar todo el contenido</Button>
      {action && rack && <ActionModal action={action} rack={rack} expected={n} onClose={(ok) => { setAction(null); if (ok) setRack(null); }} />}
    </div>
  );
}

function History() {
  const q = useQuery({ queryKey: ["samples-disposals"], queryFn: () => api<any[]>("/samples/disposals/") });
  return (
    <DataTable rows={q.data ?? []} loading={q.isLoading} rowKey={(d) => d.id} empty="Aún no hay descartes." columns={[
      { header: "Fecha", cell: (d) => fmtDateTime(d.created_at) },
      { header: "Usuario", cell: (d) => d.user },
      { header: "Muestras", cell: (d) => d.sample_count },
      { header: "Rack", cell: (d) => d.rack ?? "—" },
      { header: "Motivo", cell: (d) => d.reason },
      { header: "Método", cell: (d) => d.method || "—" },
    ]} />
  );
}
