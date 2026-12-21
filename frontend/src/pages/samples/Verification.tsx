import { useRef, useState } from "react";
import { api } from "../../api";
import { Button, ErrorNote, Field, Modal } from "../../ui";
import { GridData, useInvalidateSamples } from "./common";

type Item = { id: number; barcode: string; position: string; position_id: number };
type Result = { audit_id: number; counts: Record<string, number>; differences: { position: string; kind: string }[] };
const labels: Record<string, string> = { missing: "Falta tubo", different: "Código distinto", unexpected: "Tubo inesperado" };

export function VerifyRack({ grid, onClose }: { grid: GridData; onClose: () => void }) {
  // Congelar la lista al abrir. Un cambio concurrente invalidará el cotejo del servidor.
  const [places] = useState(() => grid.positions.filter(p => p.exists).sort((a, b) => a.fill_index! - b.fill_index!));
  const [read, setRead] = useState<Record<number, string>>({});
  const [index, setIndex] = useState(0);
  const [error, setError] = useState("");
  const [result, setResult] = useState<Result>();
  const [busy, setBusy] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  const current = places[index];
  const next = (code: string) => {
    if (code && Object.entries(read).some(([id, s]) => Number(id) !== current.id && s === code)) {
      setError("El código ya se leyó en otra posición. Revise el tubo."); return;
    }
    setError("");
    const entries = { ...read, [current.id]: code };
    setRead(entries);
    const pending = places.findIndex(p => !(p.id in entries));
    if (pending >= 0) setIndex(pending);
    if (input.current) { input.current.value = ""; input.current.focus(); }
  };
  const save = async () => {
    setBusy(true); setError("");
    const positions = Object.fromEntries(places.map(p => [p.id, { sample: p.sample?.id ?? null, code: read[p.id] }]));
    try { setResult(await api<Result>(`/samples/racks/${grid.rack.id}/reconcile/`, { method: "POST", body: { positions } })); }
    catch (e) { setError((e as Error).message); }
    finally { setBusy(false); }
  };
  const complete = Object.keys(read).length === places.length;
  return <Modal title={"Cotejo físico · " + grid.rack.display_name} onClose={() => { if (!busy) onClose(); }} wide>
    {result ? <div role="status" className="space-y-3">
      <p>Registro #{result.audit_id} · {result.counts.matched} coincidencias · {result.counts.empty} vacías · {result.differences.length} diferencias</p>
      {result.differences.map(d => <div key={d.position}>{d.position} · {labels[d.kind]}</div>)}
      <p className="text-sm">Las ubicaciones se conservan. Revise cada diferencia antes de hacer traslados.</p>
      <Button onClick={onClose}>Cerrar</Button>
    </div> : current && <div className="space-y-3">
      <p className="text-sm">Recorra el rack en orden. Escanee cada tubo o marque la posición vacía. Puede elegir una posición para corregirla.</p>
      <div className="flex items-end gap-2">
        <Field label={"Posición " + current.label} className="flex-1">
          <input key={current.id} autoFocus ref={input} placeholder="Código + Enter" aria-label="Lectura física" className="input font-mono" maxLength={80} disabled={busy}
            onKeyDown={e => { if (e.key === "Enter" && e.currentTarget.value.trim()) { e.preventDefault(); next(e.currentTarget.value.trim()); } }} />
        </Field>
        <Button disabled={busy} variant="secondary" onClick={() => next("")}>Vacía</Button>
      </div>
      <div className="flex max-h-52 flex-wrap gap-1 overflow-auto">{places.map((p, i) =>
        <button key={p.id} disabled={busy} onClick={() => setIndex(i)} aria-pressed={index === i}
          className={"min-w-11 rounded border px-2 py-1 text-sm " + (index === i ? "bg-primary text-white" : p.id in read ? "bg-emerald-100 text-emerald-900" : "")}>
          {p.label}{p.id in read ? read[p.id] ? " ✓" : " —" : ""}
        </button>)}</div>
      <ErrorNote>{error}</ErrorNote>
      <div className="flex items-center justify-between"><span>{Object.keys(read).length} de {places.length} revisadas</span>
        <Button disabled={busy || !complete} onClick={save}>Guardar cotejo</Button></div>
    </div>}
  </Modal>;
}

export function GuidedWithdrawal({ items, onDone }: { items: Item[]; onDone: (id: number) => void }) {
  const [reason, setReason] = useState("");
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [scan, setScan] = useState("");
  const lock = useRef(false);
  const inv = useInvalidateSamples();
  const input = useRef<HTMLInputElement>(null);
  const submit = async () => {
    if (lock.current || !reason.trim() || !scan.trim()) return;
    const item = items.find(s => s.barcode === scan.trim());
    setError(""); setMessage(""); setScan("");
    if (!item) { setError("Código ajeno a la lista pendiente o ya retirado."); return; }
    lock.current = true; setBusy(true);
    try {
      await api(`/samples/items/${item.id}/withdraw/`, { method: "POST", body: {
        expected_position: item.position_id, scanned: scan.trim(), reason: reason.trim(), reserve: true,
      } });
      onDone(item.id); inv(); setMessage(item.barcode + " · Retirada con posición reservada");
    } catch (e) { setError((e as Error).message); }
    finally { lock.current = false; setBusy(false); input.current?.focus(); }
  };
  return <div className="space-y-2 rounded-md border p-3">
    <p className="text-sm font-semibold">{items.length ? "Retiro guiado · " + items.length + " pendientes" : "Lista de retiros completada"}</p>
    {!!items.length && <>
      <p className="text-xs">Cada lectura confirmada registra un retiro y reserva el espacio para la devolución.</p>
      <input className="input" aria-label="Motivo del retiro" placeholder="Motivo del retiro" maxLength={150} value={reason} onChange={e => setReason(e.target.value)} />
      <input ref={input} className="input" aria-label="Confirmar tubo" value={scan} disabled={!reason.trim()} readOnly={busy}
        onChange={e => setScan(e.target.value)} placeholder="Escanee el tubo + Enter" onKeyDown={e => { if (e.key === "Enter") { e.preventDefault(); void submit(); } }} />
    </>}
    <ErrorNote>{error}</ErrorNote><p className="text-sm text-emerald-700 dark:text-emerald-300" role="status">{message}</p>
  </div>;
}
