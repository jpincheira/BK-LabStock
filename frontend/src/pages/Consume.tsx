import { useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, Download, Eraser, ScanBarcode, XCircle } from "lucide-react";
import { FormEvent, useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { api, ApiError, downloadCsv, fmtDate, fmtDateTime, fmtQty } from "../api";
import { useAuth } from "../auth";
import { useList } from "../hooks";
import { Button, DataTable, ErrorNote, Field, Modal, PageHeader, StateBadge, stockState } from "../ui";

/** Confirmación sonora: tono agudo corto = correcto; tono grave doble = error o advertencia. */
function beep(ok: boolean) {
  try {
    const Ctx = window.AudioContext || (window as any).webkitAudioContext;
    const ctx = new Ctx();
    const tone = (freq: number, start: number, dur: number) => {
      const o = ctx.createOscillator(); const g = ctx.createGain();
      o.frequency.value = freq; o.connect(g); g.connect(ctx.destination); g.gain.value = 0.15;
      o.start(ctx.currentTime + start); o.stop(ctx.currentTime + start + dur);
    };
    if (ok) tone(1320, 0, 0.12); else { tone(220, 0, 0.18); tone(220, 0.25, 0.18); }
    setTimeout(() => ctx.close(), 800);
  } catch { /* audio no disponible */ }
}

type Pending = { lot: number; location: number; label: string };

export default function Consume() {
  const { can } = useAuth();
  const qc = useQueryClient();
  const inputRef = useRef<HTMLInputElement>(null);
  const settings = useQuery({ queryKey: ["settings"], queryFn: () => api("/settings/") });
  const reasons = useQuery({ queryKey: ["option-lists", "motivos_egreso"], queryFn: () => api("/option-lists/motivos_egreso/") });
  const current = useQuery({ queryKey: ["consumption-current"], queryFn: () => api("/consumption-sessions/current/") });
  const past = useList<any>("consumption-sessions", { page_size: 6 });
  // Sección consumidora (1.7.0): quién usa el stock, con independencia de dónde está guardado. Se mantiene durante la sesión.
  const consumerInfo = useQuery({ queryKey: ["consumer-sections"], queryFn: () => api<{ sections: { id: number; name: string }[]; default: number | null; active: number | null }>("/consumer-sections/") });
  const [consumer, setConsumer] = useState("");
  const [code, setCode] = useState("");
  const [qty, setQty] = useState("1");
  const [reason, setReason] = useState("");
  const [equipment, setEquipment] = useState("");
  const equipmentList = useQuery({ queryKey: ["option-lists", "equipos"], queryFn: () => api("/option-lists/equipos/").catch(() => null) });
  const methodList = useQuery({ queryKey: ["option-lists", "metodologias"], queryFn: () => api("/option-lists/metodologias/").catch(() => null) });
  const equipOnly = (equipmentList.data?.items ?? []).filter((x: any) => x.is_active);
  const methods = (methodList.data?.items ?? []).filter((x: any) => x.is_active);
  const equipments = [...equipOnly, ...methods];
  const [auto, setAuto] = useState<boolean | null>(null);
  const [feedback, setFeedback] = useState<{ ok: boolean; text: string } | null>(null);
  const [choices, setChoices] = useState<any>(null);
  const [fefo, setFefo] = useState<{ pending: Pending; data: any; canOverride: boolean } | null>(null);
  const [dup, setDup] = useState<{ pending: Pending; text: string; extra: any } | null>(null);
  const [justification, setJustification] = useState("");
  const [busy, setBusy] = useState(false);

  const activeReasons = (reasons.data?.items ?? []).filter((r: any) => r.is_active && (can("consumption.dispose") || !r.behavior?.disposal));
  useEffect(() => { if (!reason && activeReasons.length) setReason(String((activeReasons.find((r: any) => r.is_default) ?? activeReasons[0]).id)); }, [activeReasons, reason]);
  useEffect(() => { if (!consumer && consumerInfo.data?.active) setConsumer(String(consumerInfo.data.active)); }, [consumerInfo.data, consumer]);
  const consumerSections = consumerInfo.data?.sections ?? [];
  const changeConsumer = async (value: string) => {
    setConsumer(value);
    if (value) { try { await api("/consumer-sections/", { method: "POST", body: { consumer_section: Number(value) } }); qc.invalidateQueries({ queryKey: ["consumption-current"] }); } catch (e) { fail((e as Error).message); } }
    inputRef.current?.focus();
  };
  useEffect(() => { if (auto === null && settings.data) setAuto(!!settings.data.auto_deduct_on_scan); }, [settings.data, auto]);
  const modalOpen = !!(choices || fefo || dup);
  useEffect(() => { if (!modalOpen) inputRef.current?.focus(); }, [modalOpen, feedback]);

  const fail = (text: string) => { setFeedback({ ok: false, text }); beep(false); };

  const doConsume = async (p: Pending, extra: Record<string, any> = {}, key: string = crypto.randomUUID()) => {
    setBusy(true);
    try {
      const mv = await api("/consume/", { method: "POST", body: { lot: p.lot, location: p.location, quantity: qty || "1", reason, equipment: equipment || null, consumer_section: consumer || null, idempotency_key: key, ...extra } });
      setFeedback({ ok: true, text: `Descontado: ${mv.product_name} · lote ${mv.lot_number} · ${fmtQty(-mv.quantity)} u. Saldo en ${mv.location_code}: ${fmtQty(mv.balance_after)}.${mv.consumer_section_name ? ` Consumo de ${mv.consumer_section_name}.` : ""}` });
      beep(true);
      setChoices(null); setFefo(null); setDup(null); setJustification("");
      ["consumption-current", "consumption-sessions", "stock", "dashboard", "lots", "movements"].forEach((k) => qc.invalidateQueries({ queryKey: [k] }));
    } catch (e) {
      if (e instanceof ApiError && e.status === 409 && e.data?.confirm === "fefo") { beep(false); setChoices(null); setFefo({ pending: p, data: e.data.fefo, canOverride: e.data.can_override }); }
      else if (e instanceof ApiError && e.status === 409 && e.data?.confirm === "duplicate") { beep(false); setDup({ pending: p, text: e.message, extra }); }
      else if (e instanceof ApiError && e.data?.reason === "consumer_section_required") {
        // Stock compartido y usuario con varias secciones sin una predeterminada: se elige una vez y queda para la sesión.
        setFefo(null); setDup(null); setChoices(null); fail("Seleccione la sección consumidora y vuelva a escanear. Quedará seleccionada durante la sesión.");
      }
      else { setFefo(null); setDup(null); setChoices(null); fail((e as Error).message); }
    } finally { setBusy(false); }
  };

  const scan = async (e: FormEvent) => {
    e.preventDefault();
    const value = code.trim();
    setCode("");
    if (!value) return;
    if (!reason) return fail("Seleccione un motivo de egreso.");
    try {
      const r = await api("/scan/", { method: "POST", body: { code: value, consumer_section: consumer || null } });
      if (!r.candidates.length) return fail(`${r.product.name}: sin existencias disponibles para ${consumerSections.find((x) => String(x.id) === consumer)?.name ?? "sus secciones"}.`);
      if (r.unambiguous && auto) return doConsume({ lot: r.candidates[0].lot, location: r.candidates[0].location, label: r.candidates[0].lot_number });
      setChoices(r);
    } catch (err) { fail((err as Error).message); }
  };

  const movements: any[] = current.data?.movements ?? [];
  const exportList = () => downloadCsv(`consumos-sesion-${current.data.session.id}.csv`, [
    ["Fecha", "Código", "Producto", "Lote", "Ubicación", "Sección consumidora", "Cantidad", "Motivo", "Usuario"],
    ...movements.map((m) => [fmtDateTime(m.created_at), m.product_code, m.product_name, m.lot_number, m.location_path || m.location_code, m.consumer_section_name ?? "", -Number(m.quantity), m.reason_label, m.username]),
  ]);
  const clearList = async () => {
    await api(`/consumption-sessions/${current.data.session.id}/close/`, { method: "POST" });
    qc.invalidateQueries({ queryKey: ["consumption-current"] }); qc.invalidateQueries({ queryKey: ["consumption-sessions"] });
  };

  return (
    <div>
      <PageHeader title="Consumos" subtitle="Escanee el código del reactivo. El lector USB actúa como teclado y envía Enter al finalizar." />
      <div className="grid gap-4 lg:grid-cols-3">
        <div className="space-y-4 lg:col-span-2">
          <form onSubmit={scan} className="card space-y-3 p-4">
            {consumerSections.length > 0 && (
              <div className="flex flex-wrap items-center gap-2 rounded-md bg-slate-50 px-3 py-2 text-sm dark:bg-slate-900" data-testid="consumer-section">
                <span className="font-medium">Sección consumidora:</span>
                {consumerSections.length === 1 ? <span>{consumerSections[0].name}</span> : (
                  <select name="consumer_section" aria-label="Sección consumidora" className="input w-auto py-1.5" value={consumer} onChange={(e) => changeConsumer(e.target.value)}>
                    <option value="">Automática (según el stock)</option>
                    {consumerSections.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
                  </select>)}
                <span className="text-xs text-slate-500">Se registra en cada consumo y se mantiene durante la sesión.</span>
              </div>)}
            <div className="grid gap-3 sm:grid-cols-4">
              <Field label="Código" className="sm:col-span-2">
                <div className="relative">
                  <ScanBarcode size={18} className="pointer-events-none absolute left-3 top-3 text-slate-400" />
                  <input ref={inputRef} name="code" className="input py-2.5 pl-10 text-base" autoFocus autoComplete="off" placeholder="Escanee o escriba el código y presione Enter" value={code} onChange={(e) => setCode(e.target.value)} />
                </div>
              </Field>
              <Field label="Cantidad"><input name="quantity" type="number" min="0.001" step="any" className="input py-2.5" value={qty} onChange={(e) => setQty(e.target.value)} /></Field>
              {equipments.length > 0 && <Field label="Equipo o metodología"><select name="equipment" className="input py-2.5" value={equipment} onChange={(e) => setEquipment(e.target.value)}><option value="">— Sin indicar —</option>{equipOnly.length > 0 && <optgroup label="Equipos">{equipOnly.map((x: any) => <option key={x.id} value={x.id}>{x.label}</option>)}</optgroup>}{methods.length > 0 && <optgroup label="Metodologías">{methods.map((x: any) => <option key={x.id} value={x.id}>{x.label}</option>)}</optgroup>}</select></Field>}
              <Field label="Motivo">
                <select name="reason" className="input py-2.5" value={reason} onChange={(e) => setReason(e.target.value)}>
                  {activeReasons.map((r: any) => <option key={r.id} value={r.id}>{r.label}</option>)}
                </select>
              </Field>
            </div>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={!!auto} onChange={(e) => setAuto(e.target.checked)} />Descontar automáticamente al escanear un código inequívoco</label>
              <Button type="submit" disabled={busy}>Buscar</Button>
            </div>
            {feedback && (
              <div role="status" data-testid="scan-feedback" className={`flex items-start gap-2 rounded-md px-3 py-3 text-sm font-medium ${feedback.ok ? "bg-green-100 text-green-900 dark:bg-green-950 dark:text-green-200" : "bg-red-100 text-red-900 dark:bg-red-950 dark:text-red-200"}`}>
                {feedback.ok ? <CheckCircle2 size={18} className="shrink-0" /> : <XCircle size={18} className="shrink-0" />}{feedback.text}
              </div>
            )}
          </form>

          <section>
            <div className="mb-2 flex items-center justify-between">
              <h2 className="text-sm font-semibold">Consumos de esta sesión ({movements.length})</h2>
              <div className="flex gap-2">
                <Button variant="secondary" disabled={!movements.length} onClick={exportList}><Download size={15} />Descargar</Button>
                <Button variant="secondary" disabled={!current.data?.session} onClick={clearList} title="Los movimientos registrados se conservan"><Eraser size={15} />Limpiar listado</Button>
              </div>
            </div>
            <DataTable rows={movements} rowKey={(m) => m.id} empty="Aún no hay consumos en esta sesión." columns={[
              { header: "Hora", cell: (m) => fmtDateTime(m.created_at).slice(11) },
              { header: "Producto", cell: (m) => m.product_name },
              { header: "Lote", cell: (m) => m.lot_number },
              { header: "Ubicación", cell: (m) => <span title={m.location_path}>{m.location_code}</span> },
              { header: "Consumió", cell: (m) => m.consumer_section_name ?? "—" },
              { header: "Cantidad", className: "text-right", cell: (m) => <span className="tabular-nums">{fmtQty(-m.quantity)}</span> },
              { header: "Motivo", cell: (m) => m.reason_label },
              { header: "", cell: (m) => (m.is_reversed ? <StateBadge state="inactive" label="Revertido" /> : null) },
            ]} />
          </section>
        </div>

        <aside className="card h-fit p-4">
          <h2 className="mb-2 text-sm font-semibold">Sesiones anteriores</h2>
          <ul className="divide-y divide-slate-100 text-sm dark:divide-slate-800">
            {(past.data?.results ?? []).filter((s: any) => s.closed_at).map((s: any) => (
              <li key={s.id} className="flex items-center justify-between py-2">
                <span>{fmtDateTime(s.started_at)}<span className="block text-xs text-slate-500">{s.username} · {s.movement_count} movimiento(s)</span></span>
                {can("movements.view") && <Link className="text-primary hover:underline" to={`/movimientos?session=${s.id}`}>Ver</Link>}
              </li>
            ))}
            {!(past.data?.results ?? []).some((s: any) => s.closed_at) && <li className="py-2 text-slate-500">Sin sesiones cerradas.</li>}
          </ul>
        </aside>
      </div>

      {choices && (
        <Modal title={`Seleccione el lote · ${choices.product.name}`} onClose={() => setChoices(null)} wide>
          <p className="mb-3 text-sm text-slate-600 dark:text-slate-400">{choices.unambiguous ? "Confirme el descuento." : "El código no identifica un único lote o ubicación. El primero es el recomendado por rotación."}</p>
          <DataTable rows={choices.candidates} rowKey={(c: any) => c.id} columns={[
            { header: "Lote", cell: (c: any) => c.lot_number },
            { header: "Vencimiento", cell: (c: any) => fmtDate(c.expiry_date) },
            { header: "Estado", cell: (c: any) => <StateBadge state={stockState(c.state, c.days_to_expiry)} /> },
            { header: "Ubicación física", cell: (c: any) => <div>{c.location_path}{c.physical?.temperature && <span className="text-slate-500"> · {c.physical.temperature}</span>}<div className="text-xs text-slate-500">{c.reservation === "reserved" ? `Reservado a ${c.section_name}` : "Stock compartido"}</div></div> },
            { header: "Disponible", className: "text-right", cell: (c: any) => fmtQty(c.quantity) },
            { header: "", className: "text-right", cell: (c: any) => <Button disabled={busy} onClick={() => doConsume({ lot: c.lot, location: c.location, label: c.lot_number })}>Descontar</Button> },
          ]} />
        </Modal>
      )}

      {fefo && (
        <Modal title={`Advertencia de rotación (${fefo.data.strategy})`} onClose={() => setFefo(null)}>
          <div className="space-y-3 text-sm">
            <p>Existe un lote de <b>{fefo.data.product}</b> que debe consumirse antes.</p>
            <div className="grid grid-cols-2 gap-3">
              <div className="rounded-md border border-orange-300 bg-orange-50 p-3 dark:border-orange-800 dark:bg-orange-950">
                <div className="text-xs font-semibold uppercase text-orange-700 dark:text-orange-300">Lote escaneado</div>
                <div className="font-medium">{fefo.data.scanned_lot}</div><div>Vence: {fmtDate(fefo.data.scanned_expiry)}</div>
              </div>
              <div className="rounded-md border border-green-300 bg-green-50 p-3 dark:border-green-800 dark:bg-green-950">
                <div className="text-xs font-semibold uppercase text-green-700 dark:text-green-300">Lote recomendado</div>
                <div className="font-medium">{fefo.data.recommended_lot}</div><div>Vence: {fmtDate(fefo.data.recommended_expiry)}</div>
                <div>{[fefo.data.recommended_section, fefo.data.recommended_location].filter(Boolean).join(" · ")}</div><div>Disponible: {fmtQty(fefo.data.available)}</div>
              </div>
            </div>
            {fefo.canOverride
              ? <Field label="Justificación para continuar con el lote escaneado"><textarea name="justification" className="input" rows={2} value={justification} onChange={(e) => setJustification(e.target.value)} /></Field>
              : <ErrorNote>Su rol no permite continuar con el lote escaneado. Utilice el lote recomendado o solicite autorización.</ErrorNote>}
            <div className="flex flex-wrap justify-end gap-2">
              <Button variant="secondary" onClick={() => setFefo(null)}>Cancelar</Button>
              <Button variant="secondary" disabled={busy} onClick={() => doConsume({ lot: fefo.data.recommended_lot_id, location: fefo.data.recommended_location_id, label: fefo.data.recommended_lot })}>Usar lote recomendado</Button>
              {fefo.canOverride && <Button disabled={busy || !justification.trim()} onClick={() => doConsume(fefo.pending, { confirm_fefo: true, justification })}>Continuar de todos modos</Button>}
            </div>
          </div>
        </Modal>
      )}

      {dup && (
        <Modal title="Posible escaneo duplicado" onClose={() => setDup(null)}>
          <p className="mb-4 text-sm">{dup.text}</p>
          <div className="flex justify-end gap-2">
            <Button variant="secondary" onClick={() => setDup(null)}>No, cancelar</Button>
            <Button disabled={busy} onClick={() => doConsume(dup.pending, { ...dup.extra, confirm_duplicate: true })}>Sí, descontar otra vez</Button>
          </div>
        </Modal>
      )}
    </div>
  );
}
