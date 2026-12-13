import { useQuery } from "@tanstack/react-query";
import { PackageOpen, Undo2 } from "lucide-react";
import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api, fmtDateTime } from "../../api";
import { useAuth } from "../../auth";
import { Button, DataTable, ErrorNote, Field, PageHeader, useToast } from "../../ui";
import { GridPos, ModalForm, SampleCard, SampleCodeInput, TargetPicker, useInvalidateSamples } from "./common";

/** Retiros temporales y devoluciones (a la posición original, a la próxima disponible o a una posición elegida). */
export default function Withdrawals() {
  const { can } = useAuth();
  const [sp] = useSearchParams();
  const [open, setOpen] = useState(true);
  const [returning, setReturning] = useState<any | null>(null);
  const q = useQuery({ queryKey: ["samples-withdrawals", open], queryFn: () => api<any[]>("/samples/withdrawals/", { params: { open: open ? 1 : 0 } }) });
  return (
    <div>
      <PageHeader title="Retiros y devoluciones" subtitle="Registre la salida temporal de una muestra (análisis, repetición, envío) y su devolución." />
      <div className="grid gap-4 xl:grid-cols-[400px_minmax(0,1fr)]">
        {can("samples.withdraw") ? <Withdraw initial={sp.get("code") ?? undefined} /> : <div />}
        <div className="min-w-0">
          <label className="mb-2 flex items-center gap-2 text-sm"><input type="checkbox" checked={!open} onChange={(e) => setOpen(!e.target.checked)} /> Incluir retiros ya devueltos</label>
          <DataTable rows={q.data ?? []} loading={q.isLoading} rowKey={(w) => w.id} empty="No hay muestras retiradas." columns={[
            { header: "Muestra", cell: (w) => <Link className="font-mono text-primary hover:underline" to={`/muestras/buscar?code=${encodeURIComponent(w.barcode)}`}>{w.barcode}</Link> },
            { header: "Retirada", cell: (w) => <div className="text-xs">{fmtDateTime(w.withdrawn_at)}<br />{w.withdrawn_by}</div> },
            { header: "Motivo / destino", cell: (w) => <div className="text-xs">{w.reason}{w.destination && <><br />→ {w.destination}</>}</div> },
            { header: "Posición original", cell: (w) => <div className="text-xs">{w.original_location}{w.reserved && <div className="font-semibold text-yellow-700 dark:text-yellow-400">Reservada</div>}</div> },
            { header: "Devolución", cell: (w) => w.returned_at ? <div className="text-xs">{fmtDateTime(w.returned_at)} · {w.returned_by}<br />{w.return_location}</div> : can("samples.return") ? <Button variant="secondary" className="!px-2 !py-1 text-xs" onClick={() => setReturning(w)}><Undo2 size={12} /> Devolver</Button> : "Pendiente" },
          ]} />
        </div>
      </div>
      {returning && <ReturnModal w={returning} onClose={() => setReturning(null)} />}
    </div>
  );
}

function Withdraw({ initial }: { initial?: string }) {
  const toast = useToast();
  const inv = useInvalidateSamples();
  const [sample, setSample] = useState<any | null>(null);
  const [v, setV] = useState({ reason: "", destination: "", reserve: true });
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [key, setKey] = useState(0);
  const submit = async () => {
    setBusy(true); setError("");
    try {
      await api(`/samples/items/${sample.id}/withdraw/`, { method: "POST", body: v });
      toast("ok", `Muestra ${sample.barcode} retirada.`); inv(); setSample(null); setV({ reason: "", destination: "", reserve: true }); setKey(key + 1);
    } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  };
  return (
    <div className="card space-y-3 p-4">
      <h3 className="flex items-center gap-2 font-semibold"><PackageOpen size={16} /> Retirar muestra</h3>
      <SampleCodeInput key={key} initial={key === 0 ? initial : undefined} onFound={setSample} />
      {sample && <SampleCard s={sample} />}
      {sample && sample.status !== "stored" && <ErrorNote>La muestra está «{sample.status_label}»: solo se retiran muestras almacenadas.</ErrorNote>}
      <Field label="Motivo" required><input className="input" value={v.reason} onChange={(e) => setV({ ...v, reason: e.target.value })} placeholder="Repetición de análisis, envío a referencia…" /></Field>
      <Field label="Destino (opcional)"><input className="input" value={v.destination} onChange={(e) => setV({ ...v, destination: e.target.value })} placeholder="Área de química, laboratorio externo…" /></Field>
      <label className="flex items-start gap-2 text-sm"><input type="checkbox" className="mt-1" checked={v.reserve} onChange={(e) => setV({ ...v, reserve: e.target.checked })} /> Reservar la posición original para la devolución (no se ocupará con otra muestra).</label>
      <ErrorNote>{error}</ErrorNote>
      <Button onClick={submit} disabled={busy || !sample || sample.status !== "stored" || !v.reason.trim()}>Registrar retiro</Button>
    </div>
  );
}

function ReturnModal({ w, onClose }: { w: any; onClose: () => void }) {
  const toast = useToast();
  const inv = useInvalidateSamples();
  const [mode, setMode] = useState<"original" | "auto" | "position">("original");
  const [rack, setRack] = useState<any | null>(null);
  const [pos, setPos] = useState<GridPos | null>(null);
  const [reason, setReason] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const submit = async () => {
    setBusy(true); setError("");
    try {
      const m = mode === "original" ? "original" : pos ? "position" : "auto";
      const s = await api<any>(`/samples/items/${w.sample}/return/`, { method: "POST", body: { mode: m, rack: rack?.id ?? null, position: pos?.id ?? null, reason } });
      toast("ok", `Devuelta a ${s.location?.text ?? "su posición"}.`); inv(); onClose();
    } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  };
  return (
    <ModalForm title={`Devolver ${w.barcode}`} onClose={onClose} onSubmit={submit} submitLabel="Registrar devolución" busy={busy || (mode !== "original" && !rack)} error={error} wide>
      <div className="space-y-1 text-sm">
        <label className="flex items-center gap-2"><input type="radio" checked={mode === "original"} onChange={() => setMode("original")} /> A su posición original: <b>{w.original_location || "—"}</b>{w.reserved ? " (reservada)" : ""}</label>
        <label className="flex items-center gap-2"><input type="radio" checked={mode !== "original"} onChange={() => setMode("auto")} /> A otro rack (próxima posición disponible o una posición elegida)</label>
      </div>
      {mode !== "original" && <TargetPicker rack={rack} position={pos} onChange={(r, p) => { setRack(r); setPos(p); }} />}
      <Field label="Observación"><input className="input" value={reason} onChange={(e) => setReason(e.target.value)} /></Field>
    </ModalForm>
  );
}
