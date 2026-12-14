import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api, ApiError, fmtQty } from "../../api";
import { Field, useToast } from "../../ui";
import { ModalForm } from "../samples/common";
import { EMPTY_PLACE, Place, PlacePicker } from "./common";

export interface RelocateBalance { lot: number; location: number; product: number; product_name: string; lot_number: string; quantity: any; unit?: string; location_path?: string }

/** Traslado físico de un lote entre ubicaciones. No cambia las secciones autorizadas ni la reserva del stock. */
export function RelocateDialog({ balance, onClose }: { balance: RelocateBalance; onClose: () => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [place, setPlace] = useState<Place>(EMPTY_PLACE);
  const [qty, setQty] = useState(String(Number(balance.quantity)));
  const [reason, setReason] = useState("");
  const [notes, setNotes] = useState("");
  const [warning, setWarning] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [key] = useState(() => crypto.randomUUID());
  const submit = async () => {
    if (!place.location) return setError("Seleccione la ubicación de destino.");
    if (place.location === balance.location) return setError("El destino es la misma ubicación de origen.");
    setBusy(true); setError("");
    try {
      await api("/relocations/", { method: "POST", body: { lot: balance.lot, from_location: balance.location, to_location: place.location, quantity: qty, reason, notes, idempotency_key: key, confirm_temperature: !!warning } });
      toast("ok", `Traslado registrado: ${balance.product_name} · lote ${balance.lot_number} → ${place.text}.`);
      ["stock", "organization", "movements", "dashboard", "lots", "relocations"].forEach((k) => qc.invalidateQueries({ queryKey: [k] }));
      onClose();
    } catch (e) {
      if (e instanceof ApiError && e.status === 409 && e.data?.confirm === "temperature") setWarning(e.message);
      else setError((e as Error).message);
    } finally { setBusy(false); }
  };
  return (
    <ModalForm title="Trasladar a otra ubicación física" onClose={onClose} onSubmit={submit} busy={busy} error={error} submitLabel={warning ? "Trasladar de todos modos" : "Registrar traslado"} wide>
      <p className="text-sm"><b>{balance.product_name}</b> · lote {balance.lot_number}<span className="block text-slate-500">Origen: {balance.location_path} · disponible {fmtQty(balance.quantity)} {balance.unit}</span></p>
      <PlacePicker value={place} onChange={(p) => { setPlace(p); setWarning(""); }} kind="reagents" label="Unidad de destino" required />
      <div className="grid gap-3 sm:grid-cols-3">
        <Field label="Cantidad" required><input className="input" name="quantity" type="number" min="0.001" step="any" max={Number(balance.quantity)} required value={qty} onChange={(e) => setQty(e.target.value)} /></Field>
        <Field label="Motivo" required className="sm:col-span-2"><input className="input" name="reason" required value={reason} onChange={(e) => setReason(e.target.value)} placeholder="p. ej. Reorganización del refrigerador" /></Field>
        <Field label="Observaciones" className="sm:col-span-3"><input className="input" value={notes} onChange={(e) => setNotes(e.target.value)} /></Field>
      </div>
      {warning && <p role="alert" className="rounded-md bg-yellow-50 px-3 py-2 text-sm text-yellow-900 dark:bg-yellow-950 dark:text-yellow-200">{warning} Confirme para continuar; la advertencia quedará registrada.</p>}
      <p className="text-xs text-slate-500">El traslado cambia solo el lugar físico. Las secciones autorizadas del producto y el stock total no cambian.</p>
    </ModalForm>
  );
}
