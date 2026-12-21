import { useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, ArrowLeft, CheckCircle2, Columns3, FileDown, ListChecks, Minus, Pencil, Plus, RotateCcw, Save, ScanBarcode, Trash2, Volume2, VolumeX, Wifi, WifiOff, XCircle } from "lucide-react";
import { KeyboardEvent, ReactNode, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api, ApiError, fmtDate, fmtDateTime, fmtQty } from "../api";
import { useAuth } from "../auth";
import { useOptions } from "../hooks";
import { Button, ErrorNote, Field, Modal, PageHeader, StateBadge, useConfirm, useToast } from "../ui";
import { NotifyPending } from "./Purchasing";

const GS = "\x1d";
const today = () => new Date().toLocaleDateString("sv-SE");

/** Confirmación sonora: tono agudo = reconocido; doble tono medio = advertencia; doble tono grave = error. */
function beep(kind: "ok" | "warning" | "error") {
  try {
    const Ctx = window.AudioContext || (window as any).webkitAudioContext;
    const ctx = new Ctx();
    const tone = (freq: number, start: number, dur: number) => {
      const o = ctx.createOscillator(); const g = ctx.createGain();
      o.frequency.value = freq; o.connect(g); g.connect(ctx.destination); g.gain.value = 0.15;
      o.start(ctx.currentTime + start); o.stop(ctx.currentTime + start + dur);
    };
    if (kind === "ok") tone(1320, 0, 0.12);
    else if (kind === "warning") { tone(660, 0, 0.12); tone(660, 0.18, 0.12); }
    else { tone(220, 0, 0.18); tone(220, 0.25, 0.18); }
    setTimeout(() => ctx.close(), 900);
  } catch { /* audio no disponible */ }
}

export const LINE_STATES: Record<string, { badge: string; label: string; row: string }> = {
  ok: { badge: "approved", label: "Correcto", row: "" },
  warning: { badge: "warning", label: "Correcto con advertencias", row: "bg-yellow-50/60 dark:bg-yellow-950/20" },
  review: { badge: "pending", label: "Pendiente de revisión", row: "bg-blue-50/60 dark:bg-blue-950/20" },
  unknown_product: { badge: "expiring", label: "Producto no reconocido", row: "bg-orange-50/70 dark:bg-orange-950/20" },
  unknown_code: { badge: "rejected", label: "Código no reconocido", row: "bg-red-50/70 dark:bg-red-950/20" },
  error: { badge: "rejected", label: "Error de validación", row: "bg-red-50/70 dark:bg-red-950/20" },
};
export const LineState = ({ state }: { state: string }) => <StateBadge state={LINE_STATES[state]?.badge ?? "inactive"} label={LINE_STATES[state]?.label ?? state} />;

const COLUMNS: [string, string][] = [["no", "N.º"], ["product", "Producto"], ["manufacturer", "Marca"], ["reference", "Referencia"], ["gtin", "GTIN"], ["lot", "Lote"], ["mfg", "Fabricación"], ["expiry", "Vencimiento"], ["serial", "N.º de serie"], ["qty", "Cantidad"], ["unit", "Unidad"], ["location", "Ubicación"], ["state", "Validación"], ["actions", "Acciones"]];
const showable = (s: string) => s.replace(/\x1d/g, "⟨GS⟩");

type Feedback = { kind: "ok" | "warning" | "error"; text: string; action?: { label: string; run: () => void } };
type Queued = { code: string; client_id: string; at: string };

function useLocalState<T>(key: string, initial: T): [T, (v: T) => void] {
  const [v, setV] = useState<T>(() => { try { const s = localStorage.getItem(key); return s === null ? initial : JSON.parse(s); } catch { return initial; } });
  const set = useCallback((x: T) => { setV(x); localStorage.setItem(key, JSON.stringify(x)); }, [key]);
  return [v, set];
}

export default function Reception() {
  const { id } = useParams();
  const { me, can } = useAuth();
  const toast = useToast();
  const [ask, confirmDialog] = useConfirm();
  const qc = useQueryClient();
  const navigate = useNavigate();
  const key = ["reception-draft", id];
  const q = useQuery({ queryKey: key, queryFn: () => api(`/reception-drafts/${id}/`) });
  const draft: any = q.data;
  const setDraft = (d: any) => qc.setQueryData(key, d);
  const settings = useQuery({ queryKey: ["settings"], queryFn: () => api("/settings/") });

  const inputRef = useRef<HTMLInputElement>(null);
  const [code, setCode] = useState("");
  const [focused, setFocused] = useState(false);
  const [online, setOnline] = useState(navigator.onLine);
  const [sound, setSound] = useLocalState<boolean>(`labstock:reception-sound:${me?.id}`, true);
  const [cols, setCols] = useLocalState<string[]>(`labstock:reception-columns:${me?.id}`, COLUMNS.map(([k]) => k));
  const [queue, setQueue] = useLocalState<Queued[]>(`labstock:reception-queue:${id}`, []);
  const [feedback, setFeedback] = useState<Feedback | null>(null);
  const [lastLine, setLastLine] = useState<number | null>(null);
  const [modal, setModal] = useState<{ kind: string; line?: any; data?: any } | null>(null);
  const [colMenu, setColMenu] = useState(false);
  const chain = useRef<Promise<void>>(Promise.resolve());
  const queueRef = useRef<Queued[]>(queue);
  queueRef.current = queue;
  const open = draft?.status === "open";

  const notify = useCallback((f: Feedback) => { setFeedback(f); if (sound) beep(f.kind); }, [sound]);
  const refocus = useCallback(() => setTimeout(() => inputRef.current?.focus(), 30), []);

  // Recuperar el foco del campo de escaneo cuando no hay otra cosa enfocada.
  useEffect(() => {
    if (!modal && open) refocus();
  }, [modal, open, refocus]);
  useEffect(() => {
    const t = setInterval(() => {
      const a = document.activeElement;
      if (!modal && open && (!a || a === document.body)) inputRef.current?.focus();
    }, 1000);
    return () => clearInterval(t);
  }, [modal, open]);
  useEffect(() => {
    const on = () => setOnline(true); const off = () => setOnline(false);
    window.addEventListener("online", on); window.addEventListener("offline", off);
    return () => { window.removeEventListener("online", on); window.removeEventListener("offline", off); };
  }, []);

  const handleResult = useCallback((r: any, original: string) => {
    setDraft(r.draft);
    const line = r.line;
    if (line) setLastLine(line.id);
    if (r.status === "ignored_duplicate") {
      notify({ kind: "warning", text: r.message, action: { label: "Contar de todos modos", run: () => send(original, { force_duplicate: true }) } });
      return;
    }
    if (r.status === "serial_duplicate") {
      notify({ kind: "error", text: r.message });
      setModal({ kind: "serial", data: { code: original, message: r.message, canAuthorize: r.can_authorize } });
      return;
    }
    if (!line) return;
    const name = line.product_name ?? "Producto no identificado";
    const detail = [line.lot_number && `lote ${line.lot_number}`, line.expiry_date && `vence ${fmtDate(line.expiry_date)}`, `cantidad ${fmtQty(line.quantity)}`].filter(Boolean).join(" · ");
    const firstIssue = (line.messages ?? []).find((m: any) => ["error", "review", "warning"].includes(m.level));
    const kind = r.feedback as Feedback["kind"];
    notify({ kind, text: `${kind === "ok" ? "Reconocido" : kind === "warning" ? "Revise" : "Atención"}: ${name} · ${detail}${firstIssue && kind !== "ok" ? `. ${firstIssue.text}` : ""}` });
    if (r.created && (line.state === "unknown_product" || line.state === "unknown_code") && !line.pending_identification) setModal({ kind: "unknown", line });
    else if (r.created && line.state === "review" && line.interpretation?.ambiguous && line.candidate_index === null) setModal({ kind: "resolve", line });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [notify]);

  const post = (body: any) => api(`/reception-drafts/${id}/scan/`, { method: "POST", body });
  const isNetwork = (e: any) => !(e instanceof ApiError) || e.status >= 502;

  const send = useCallback((value: string, extra: Record<string, any> = {}) => {
    const item: Queued = { code: value, client_id: crypto.randomUUID(), at: new Date().toISOString() };
    chain.current = chain.current.then(async () => {
      if (queueRef.current.length) { setQueue([...queueRef.current, item]); notify({ kind: "warning", text: "Sin conexión con el servidor: la lectura quedó guardada en este equipo y se enviará automáticamente." }); return; }
      try { handleResult(await post({ code: value, client_id: item.client_id, ...extra }), value); }
      catch (e) {
        if (isNetwork(e)) { setQueue([...queueRef.current, item]); notify({ kind: "warning", text: "Sin conexión con el servidor: la lectura quedó guardada en este equipo y se enviará automáticamente." }); }
        else notify({ kind: "error", text: (e as Error).message });
      }
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [handleResult, notify]);

  // Envío de las lecturas guardadas localmente cuando vuelve la conexión (el servidor ignora repeticiones).
  useEffect(() => {
    if (!queue.length) return;
    const t = setInterval(() => {
      chain.current = chain.current.then(async () => {
        while (queueRef.current.length) {
          const [first, ...rest] = queueRef.current;
          try { handleResult(await post({ code: first.code, client_id: first.client_id }), first.code); }
          catch (e) { if (isNetwork(e)) return; notify({ kind: "error", text: `${showable(first.code)}: ${(e as Error).message}` }); }
          setQueue(rest);
        }
      });
    }, 4000);
    return () => clearInterval(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [queue.length]);

  const onKey = (e: KeyboardEvent<HTMLInputElement>) => {
    if (e.ctrlKey && (e.key === "]" || e.code === "BracketRight")) { // el lector envía FNC1/GS como Ctrl+]
      e.preventDefault(); setCode((c) => c + GS); return;
    }
    if (e.key === "Enter" || (e.key === "Tab" && code)) {
      e.preventDefault(); e.stopPropagation(); // Enter procesa la lectura; nunca confirma el ingreso
      const value = code;
      setCode("");
      if (!value.trim()) return;
      if (!open) { notify({ kind: "error", text: "Esta recepción ya no admite escaneos." }); return; }
      send(value);
    }
  };

  const act = async (path: string, body?: any, method = "POST") => {
    try {
      const r = await api(`/reception-drafts/${id}/${path}`, { method, body });
      if (r?.draft) setDraft(r.draft); else if (r?.id) setDraft(r);
      return r;
    } catch (e) { notify({ kind: "error", text: (e as Error).message }); throw e; }
  };
  const undo = async () => { const r = await act("undo/"); notify({ kind: "ok", text: `Último escaneo deshecho${r.line ? `: ${r.line.product_name ?? r.line.raw_code} queda en ${fmtQty(r.line.quantity)}` : " (la fila se quitó)"}.` }); refocus(); };
  const adjust = async (line: any, delta: number) => {
    if (delta < 0 && Number(line.quantity) <= 1 && !(await ask(`¿Quitar la fila ${line.line_no}?`))) return;
    await act(`lines/${line.id}/adjust/`, { delta }); refocus();
  };
  const removeLine = async (line: any) => { if (!(await ask(`¿Eliminar la fila ${line.line_no} (${fmtQty(line.quantity)} unidad(es))?`))) return; await act(`lines/${line.id}/`, undefined, "DELETE"); refocus(); };
  const authorizeException = async (line: any) => {
    const reason = window.prompt(`${line.product_name} no forma parte de la orden ${draft.purchase_order_number}. Si corresponde ingresarlo igualmente (fuera de la orden), indique la justificación:`);
    if (!reason?.trim()) { refocus(); return; }
    await act(`lines/${line.id}/authorize-exception/`, { reason }); notify({ kind: "warning", text: `Excepción autorizada: ${line.product_name} se ingresará fuera de la orden.` }); refocus();
  };
  const clearAll = async () => { if (!(await ask("¿Limpiar toda la lista de recepción? Los escaneos quedan registrados en el historial."))) return; await act("clear/"); refocus(); };
  const discard = async () => { if (!(await ask("¿Descartar este borrador? No se registrará ningún ingreso."))) return; await act("discard/"); toast("ok", "Borrador descartado."); navigate("/ingresos"); };

  const lines: any[] = draft?.lines ?? [];
  const s = draft?.summary;
  const lastId = lastLine ?? draft?.last_scan?.line ?? null;
  const last = lines.find((l) => l.id === lastId);
  const visible = COLUMNS.filter(([k]) => cols.includes(k));

  if (q.isError) return <ErrorNote>{(q.error as Error).message}</ErrorNote>;
  if (!draft) return <p className="text-slate-500">Cargando…</p>;

  const readerState = !online || queue.length
    ? { cls: "bg-red-100 text-red-800 dark:bg-red-950 dark:text-red-200", icon: <WifiOff size={14} />, text: queue.length ? `Sin conexión · ${queue.length} lectura(s) por enviar` : "Sin conexión" }
    : focused ? { cls: "bg-green-100 text-green-800 dark:bg-green-950 dark:text-green-200", icon: <Wifi size={14} />, text: "Lector listo" }
      : { cls: "bg-amber-100 text-amber-900 dark:bg-amber-950 dark:text-amber-200", icon: <AlertTriangle size={14} />, text: "Lector en pausa: haga clic en el campo para continuar" };

  const cell = (l: any, k: string): ReactNode => {
    switch (k) {
      case "no": return <span className="tabular-nums">{l.line_no}</span>;
      case "product": return (
        <div className="min-w-[10rem]">
          <div className="font-medium">{l.product_name ?? <span className="italic text-slate-500">No identificado</span>}</div>
          {l.product_code_internal && <div className="font-mono text-xs text-slate-500">{l.product_code_internal}{l.packaging && ` · ${l.packaging}`}</div>}
          {(l.messages ?? []).filter((m: any) => m.level !== "info").slice(0, 2).map((m: any, i: number) => <div key={i} className={`text-xs ${m.level === "error" ? "text-red-700 dark:text-red-300" : m.level === "review" ? "text-blue-700 dark:text-blue-300" : "text-amber-700 dark:text-amber-300"}`}>{m.text}</div>)}
        </div>);
      case "manufacturer": return l.brand || "—";
      case "reference": return l.catalog_number || l.reference || "—";
      case "gtin": return <span className="font-mono text-xs">{l.gtin || "—"}</span>;
      case "lot": return l.lot_number || <span className="text-slate-400">—</span>;
      case "mfg": return fmtDate(l.manufacture_date);
      case "expiry": return fmtDate(l.expiry_date);
      case "serial": return l.serial_number || "—";
      case "qty": return <span className="tabular-nums font-semibold">{fmtQty(l.quantity)}</span>;
      case "unit": return l.unit_name ?? l.base_unit_name ?? "—";
      case "location": return l.location_code ? <span>{l.location_code}<span className="block text-xs text-slate-500">{l.section_name}</span></span> : <span className="text-red-700">Sin ubicación</span>;
      case "state": return <LineState state={l.state} />;
      case "actions": return open ? (
        <div className="flex items-center justify-end gap-0.5 whitespace-nowrap">
          {l.interpretation?.ambiguous && l.candidate_index === null && <Button variant="secondary" className="px-2 py-1 text-xs" onClick={() => setModal({ kind: "resolve", line: l })}>Elegir lectura</Button>}
          {!l.product && l.source === "scan" && <Button variant="secondary" className="px-2 py-1 text-xs" onClick={() => setModal({ kind: "unknown", line: l })}>Identificar</Button>}
          {draft.purchase?.can_authorize_exceptions && (l.messages ?? []).some((m: any) => m.code === "not_in_order") && <Button variant="secondary" className="px-2 py-1 text-xs" onClick={() => authorizeException(l)}>Autorizar excepción</Button>}
          <IconBtn label="Aumentar cantidad" onClick={() => adjust(l, 1)}><Plus size={15} /></IconBtn>
          <IconBtn label="Disminuir cantidad" onClick={() => adjust(l, -1)}><Minus size={15} /></IconBtn>
          <IconBtn label="Editar" onClick={() => setModal({ kind: "edit", line: l })}><Pencil size={15} /></IconBtn>
          <IconBtn label="Eliminar fila" danger onClick={() => removeLine(l)}><Trash2 size={15} /></IconBtn>
        </div>) : (l.receipt_number ?? "—");
      default: return null;
    }
  };

  return (
    <div>
      {confirmDialog}
      <PageHeader title={`Registrar ingreso · ${draft.number}`} subtitle={`${draft.status_label} · responsable ${draft.user_full_name} · iniciado ${fmtDateTime(draft.created_at)}`}>
        <Link to="/ingresos" className="inline-flex items-center gap-1 text-sm text-primary hover:underline"><ArrowLeft size={15} />Volver a Ingresos</Link>
      </PageHeader>

      {draft.status === "confirmed" && (
        <div className="card mb-4 flex flex-wrap items-center justify-between gap-3 border-green-300 bg-green-50 p-4 text-sm dark:border-green-800 dark:bg-green-950">
          <span className="flex items-center gap-2 font-medium text-green-900 dark:text-green-200"><CheckCircle2 size={18} />Ingreso confirmado el {fmtDateTime(draft.confirmed_at)}: {draft.receipt_numbers.join(", ")}.</span>
          <a className="inline-flex items-center gap-1 text-primary hover:underline" href={`/api/reception-drafts/${id}/voucher/`} target="_blank" rel="noreferrer"><FileDown size={15} />Comprobante de recepción (PDF)</a>
        </div>
      )}
      {draft.status === "discarded" && <ErrorNote>Este borrador fue descartado. No se registró ningún ingreso.</ErrorNote>}

      <Header draft={draft} editable={open} onSaved={setDraft} />
      <ExpectedTable draft={draft} onNotify={can("purchasing.notify_suppliers") ? () => setModal({ kind: "notify" }) : undefined} />
      {open && draft.purchase?.is_purchase_reason && !draft.purchase_order && (
        <p className={`mt-2 rounded px-3 py-2 text-sm ${draft.purchase.can_without_order ? "bg-amber-50 text-amber-900 dark:bg-amber-950/40 dark:text-amber-200" : "bg-red-50 text-red-800 dark:bg-red-950/40 dark:text-red-200"}`}>
          {draft.purchase.can_without_order ? "Compra sin orden de compra: quedará registrada como tal en la auditoría." : "Para confirmar un ingreso por compra debe seleccionar la orden de compra (política de la institución)."}
        </p>
      )}

      <section className="mt-4">
        <h2 className="mb-2 text-sm font-semibold">Productos recibidos</h2>
        {open && (
          <div className="card space-y-3 p-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-medium ${readerState.cls}`} data-testid="reader-state">{readerState.icon}{readerState.text}</span>
              <div className="flex items-center gap-2 text-sm">
                <button type="button" className="inline-flex items-center gap-1 rounded px-2 py-1 hover:bg-slate-100 dark:hover:bg-slate-800" onClick={() => { setSound(!sound); refocus(); }} aria-pressed={sound} aria-label={sound ? "Desactivar sonido" : "Activar sonido"}>
                  {sound ? <Volume2 size={16} /> : <VolumeX size={16} />}{sound ? "Sonido activado" : "Sonido desactivado"}
                </button>
              </div>
            </div>
            <div className="relative">
              <ScanBarcode size={26} className="pointer-events-none absolute left-4 top-1/2 -translate-y-1/2 text-slate-400" />
              <input ref={inputRef} name="scan" aria-label="Campo de escaneo" autoFocus autoComplete="off" spellCheck={false}
                className="input h-16 pl-14 font-mono text-xl tracking-wide" placeholder="Escanee el código o péguelo y presione Enter"
                value={code} onChange={(e) => setCode(e.target.value)} onKeyDown={onKey} onFocus={() => setFocused(true)} onBlur={() => setFocused(false)} />
            </div>
            {feedback && (
              <div role="status" data-testid="scan-feedback" className={`flex flex-wrap items-center gap-2 rounded-md px-3 py-3 text-sm font-medium ${feedback.kind === "ok" ? "bg-green-100 text-green-900 dark:bg-green-950 dark:text-green-200" : feedback.kind === "warning" ? "bg-amber-100 text-amber-900 dark:bg-amber-950 dark:text-amber-200" : "bg-red-100 text-red-900 dark:bg-red-950 dark:text-red-200"}`}>
                {feedback.kind === "ok" ? <CheckCircle2 size={18} /> : feedback.kind === "warning" ? <AlertTriangle size={18} /> : <XCircle size={18} />}
                <span className="flex-1">{feedback.text}</span>
                {feedback.action && <Button variant="secondary" className="py-1 text-xs" onClick={() => { feedback.action!.run(); setFeedback(null); refocus(); }}>{feedback.action.label}</Button>}
              </div>
            )}
            <div className="grid gap-3 lg:grid-cols-3">
              <div className="rounded-md border border-slate-200 p-3 text-sm dark:border-slate-800 lg:col-span-2" data-testid="last-scanned">
                <div className="text-xs font-semibold uppercase text-slate-500">Último producto escaneado</div>
                {last ? (
                  <div className="mt-1 flex flex-wrap items-baseline gap-x-4 gap-y-1">
                    <span className="text-base font-semibold">{last.product_name ?? "No identificado"}</span>
                    <span>Lote <b>{last.lot_number || "—"}</b></span><span>Vence <b>{fmtDate(last.expiry_date)}</b></span>
                    <span>Cantidad <b>{fmtQty(last.quantity)}</b></span><span>{last.location_code ?? "Sin ubicación"}</span><LineState state={last.state} />
                  </div>
                ) : <div className="mt-1 text-slate-500">Aún no hay escaneos.</div>}
              </div>
              <div className="grid grid-cols-4 gap-2 text-center">
                {[["Escaneos", s.scans], ["Unidades", s.units], ["Productos", s.products], ["Lotes", s.lots]].map(([k, v]) => (
                  <div key={k as string} className="rounded-md bg-slate-50 p-2 dark:bg-slate-900"><div className="text-xl font-semibold tabular-nums" data-testid={`count-${k}`}>{fmtQty(v)}</div><div className="text-xs text-slate-500">{k}</div></div>
                ))}
              </div>
            </div>
            <div className="flex flex-wrap gap-2">
              <Button variant="secondary" onClick={undo} disabled={!s.scans}><RotateCcw size={15} />Deshacer último escaneo</Button>
              <Button variant="secondary" onClick={() => setModal({ kind: "manual" })}><Plus size={15} />Agregar producto manualmente</Button>
              <Button variant="secondary" onClick={() => { toast("ok", `Borrador ${draft.number} guardado. Puede continuarlo desde Ingresos › Recepciones pendientes.`); refocus(); }}><Save size={15} />Guardar borrador</Button>
              <Button variant="secondary" onClick={clearAll} disabled={!lines.length}><Trash2 size={15} />Limpiar recepción</Button>
              <Button variant="ghost" className="text-red-700" onClick={discard}>Descartar borrador</Button>
              <span className="flex-1" />
              <Button onClick={() => setModal({ kind: "confirm" })} disabled={!lines.length}><ListChecks size={15} />Confirmar ingreso</Button>
            </div>
          </div>
        )}

        <div className="mt-3 flex items-center justify-between">
          <span className="text-sm text-slate-500">{lines.length} fila(s){s.pending ? ` · ${s.pending} pendiente(s) de corrección` : ""}{s.with_warnings ? ` · ${s.with_warnings} con advertencias` : ""}</span>
          <div className="relative">
            <Button variant="ghost" onClick={() => setColMenu(!colMenu)} aria-expanded={colMenu}><Columns3 size={15} />Columnas</Button>
            {colMenu && (
              <div className="card absolute right-0 z-20 mt-1 w-52 p-2 text-sm shadow-lg">
                {COLUMNS.map(([k, label]) => (
                  <label key={k} className="flex items-center gap-2 px-1 py-0.5"><input type="checkbox" checked={cols.includes(k)} disabled={k === "product" || k === "qty"} onChange={(e) => setCols(e.target.checked ? [...cols, k] : cols.filter((c) => c !== k))} />{label}</label>
                ))}
              </div>
            )}
          </div>
        </div>
        <div className="card mt-1 overflow-x-auto">
          <table className="min-w-full divide-y divide-slate-200 text-sm dark:divide-slate-800" data-testid="reception-table">
            <thead className="bg-slate-50 dark:bg-slate-900/60"><tr>{visible.map(([k, label]) => <th key={k} className={`th ${k === "qty" || k === "actions" ? "text-right" : ""}`}>{label}</th>)}</tr></thead>
            <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
              {lines.map((l) => (
                <tr key={l.id} data-line={l.line_no} className={`${LINE_STATES[l.state]?.row ?? ""} ${l.id === lastId ? "outline outline-2 -outline-offset-2 outline-primary" : ""}`}>
                  {visible.map(([k]) => <td key={k} className={`td align-top ${k === "qty" || k === "actions" ? "text-right" : ""}`}>{cell(l, k)}</td>)}
                </tr>
              ))}
              {!lines.length && <tr><td colSpan={visible.length} className="td py-10 text-center text-slate-500">Escanee el primer producto o agréguelo manualmente.</td></tr>}
            </tbody>
          </table>
        </div>
      </section>

      {modal?.kind === "notify" && <NotifyPending order={{ id: draft.purchase_order, number: draft.purchase_order_number }} onClose={() => { setModal(null); refocus(); }} onSent={() => undefined} />}
      {modal?.kind === "edit" && <LineEditor draft={draft} line={modal.line} onClose={() => setModal(null)} onSaved={setDraft} canPrices={can("products.view_prices")} />}
      {modal?.kind === "manual" && <LineEditor draft={draft} onClose={() => setModal(null)} onSaved={setDraft} canPrices={can("products.view_prices")} />}
      {modal?.kind === "resolve" && <ResolveDialog draft={draft} line={modal.line} canRemember={can("products.manage")} onClose={() => setModal(null)} onSaved={setDraft} onManual={(l) => setModal({ kind: "edit", line: l })} />}
      {modal?.kind === "unknown" && <UnknownDialog draft={draft} line={modal.line} canAssociate={can("products.manage")} onClose={() => setModal(null)} onSaved={setDraft} />}
      {modal?.kind === "serial" && <SerialDialog data={modal.data} onClose={() => setModal(null)} onAuthorize={async (justification) => {
        try { handleResult(await post({ code: modal.data.code, client_id: crypto.randomUUID(), authorize_serial: true, justification }), modal.data.code); setModal(null); }
        catch (e) { notify({ kind: "error", text: (e as Error).message }); }
      }} />}
      {modal?.kind === "confirm" && <ConfirmDialog draft={draft} onClose={() => setModal(null)} onDone={(d) => { setDraft(d); setModal(null); ["receipts", "stock", "lots", "products", "dashboard", "purchase-orders", "reception-drafts", "movements"].forEach((k) => qc.invalidateQueries({ queryKey: [k] })); }} onSaved={setDraft} settings={settings.data} />}
    </div>
  );
}

function IconBtn({ label, onClick, children, danger }: { label: string; onClick: () => void; children: ReactNode; danger?: boolean }) {
  return <button type="button" title={label} aria-label={label} onClick={onClick} className={`rounded p-1.5 hover:bg-slate-100 dark:hover:bg-slate-800 ${danger ? "text-red-700 dark:text-red-400" : "text-slate-600 dark:text-slate-300"}`}>{children}</button>;
}

/** Datos generales de la recepción. Se guardan solos al modificar cada campo. */
function Header({ draft, editable, onSaved }: { draft: any; editable: boolean; onSaved: (d: any) => void }) {
  const sections = useOptions("sections", { is_active: true });
  const suppliers = useOptions("suppliers", { is_active: true });
  const entryReasons = useOptions("option-items", { option_list__code: "motivos_ingreso" });
  const locations = useOptions("locations", { is_active: true, section: draft.section ?? "" }, !!draft.section);
  const [v, setV] = useState<any>(draft);
  const [state, setState] = useState<"" | "saving" | "saved" | "error">("");
  const [error, setError] = useState("");
  const [openHdr, setOpenHdr] = useState(!draft.lines?.length);
  useEffect(() => { setV(draft); }, [draft.id, draft.updated_at]); // eslint-disable-line react-hooks/exhaustive-deps
  const save = async (patch: any) => {
    setV((x: any) => ({ ...x, ...patch })); setState("saving"); setError("");
    try { onSaved(await api(`/reception-drafts/${draft.id}/`, { method: "PATCH", body: patch })); setState("saved"); }
    catch (e) { setState("error"); setError((e as Error).message); }
  };
  const isPurchase = (rid: number | null) => { const x = entryReasons.find((r: any) => r.id === rid); return !!x && (!!x.behavior?.purchase || x.code === "compra"); };
  const purchase = isPurchase(v.reason ?? null) || !!draft.purchase?.is_purchase_reason && v.reason === draft.reason;
  const changeReason = async (rid: number | null) => {
    if (draft.purchase_order && !isPurchase(rid)) {
      const n = draft.lines?.length ?? 0;
      if (!window.confirm(`El motivo seleccionado no es «Compra»: se quitará la orden de compra ${draft.purchase_order_number}${n ? ` y se volverán a validar las ${n} fila(s) ya escaneadas (no se borran)` : ""}. ¿Continuar?`)) { setV({ ...v }); return; }
    }
    save({ reason: rid });
  };
  const text = (name: string) => ({ value: v[name] ?? "", disabled: !editable, onChange: (e: any) => setV({ ...v, [name]: e.target.value }), onBlur: (e: any) => e.target.value !== (draft[name] ?? "") && save({ [name]: e.target.value }) });
  const loadOrder = async () => {
    const rows = (draft.expected ?? []).filter((r: any) => r.order_item && Number(r.pending) > 0);
    if (!rows.length || !window.confirm(`¿Agregar ${rows.length} producto(s) pendiente(s) como filas manuales? Deberá completar el lote y el vencimiento de cada una.`)) return;
    for (const r of rows) {
      try { onSaved((await api(`/reception-drafts/${draft.id}/lines/`, { method: "POST", body: { product: r.product, quantity: String(Number(r.pending)) } })).draft); }
      catch (e) { setError((e as Error).message); }
    }
  };
  return (
    <section className="card p-4">
      <button type="button" className="flex w-full items-center justify-between text-left" onClick={() => setOpenHdr(!openHdr)} aria-expanded={openHdr}>
        <h2 className="text-sm font-semibold">Datos de la recepción</h2>
        <span className="text-xs text-slate-500">{[draft.section_name, draft.supplier_name, draft.document_number && `Doc. ${draft.document_number}`, draft.purchase_order_number && `OC ${draft.purchase_order_number}`].filter(Boolean).join(" · ") || "Sin datos"} · {state === "saving" ? "Guardando…" : state === "saved" ? "Guardado" : state === "error" ? "No se pudo guardar" : "Se guarda automáticamente"} · {openHdr ? "Ocultar" : "Mostrar"}</span>
      </button>
      {openHdr && (
        <div className="mt-3 grid gap-3 sm:grid-cols-3">
          <Field label="Sección de destino" required>
            <select className="input" name="section" disabled={!editable} value={v.section ?? ""} onChange={(e) => save({ section: e.target.value ? Number(e.target.value) : null, default_location: null })}>
              <option value="">— Seleccione —</option>{sections.map((x: any) => <option key={x.id} value={x.id}>{x.name}</option>)}
            </select>
          </Field>
          <Field label="Ubicación predeterminada" hint="Se asigna a cada producto escaneado; puede cambiarse por fila.">
            <select className="input" name="default_location" disabled={!editable || !draft.section} value={v.default_location ?? ""} onChange={(e) => save({ default_location: e.target.value ? Number(e.target.value) : null })}>
              <option value="">{draft.section ? "— La última usada para cada producto —" : "Elija una sección"}</option>{supplyLocations(locations, purchase).map((l: any) => <option key={l.id} value={l.id}>{l.code} · {l.physical_path || l.name}</option>)}
            </select>
          </Field>
          <Field label="Proveedor">
            <select className="input" name="supplier" disabled={!editable || !!draft.purchase_order} value={v.supplier ?? ""} onChange={(e) => save({ supplier: e.target.value ? Number(e.target.value) : null })}>
              <option value="">— Sin proveedor —</option>{suppliers.map((x: any) => <option key={x.id} value={x.id}>{x.trade_name || x.legal_name}</option>)}
            </select>
          </Field>
          <Field label="Motivo de ingreso">
            <select className="input" name="reason" disabled={!editable} value={v.reason ?? ""} onChange={(e) => changeReason(e.target.value ? Number(e.target.value) : null)}>
              <option value="">— Sin indicar —</option>{entryReasons.filter((x: any) => x.is_active || x.id === v.reason).map((x: any) => <option key={x.id} value={x.id}>{x.label}</option>)}
            </select>
          </Field>
          <Field label="Orden de compra" hint={!purchase ? "Disponible solo con el motivo «Compra»." : draft.purchase_order ? undefined : draft.purchase?.can_without_order ? "Puede registrar la compra sin orden." : "Seleccione la orden de compra que se recibe."}>
            <OrderPicker draft={draft} disabled={!editable || !purchase} onPick={(po) => save({ purchase_order: po })} />
            {editable && draft.purchase_order && <button type="button" className="mt-1 text-xs text-primary underline" onClick={loadOrder} title="Agrega como filas manuales los productos pendientes de la orden (sin lote: debe completarlo)">Agregar pendientes como filas manuales</button>}
          </Field>
          <Field label="N.º de factura o guía"><input className="input" name="document_number" {...text("document_number")} /></Field>
          <Field label="Fecha de recepción" required><input type="date" className="input" disabled={!editable} value={v.received_at ?? today()} onChange={(e) => save({ received_at: e.target.value })} /></Field>
          <Field label="Temperatura de recepción (°C)"><input type="number" step="0.1" className="input" disabled={!editable} value={v.reception_temperature ?? ""} onChange={(e) => setV({ ...v, reception_temperature: e.target.value })} onBlur={(e) => save({ reception_temperature: e.target.value === "" ? null : e.target.value })} /></Field>
          <Field label="Condiciones de transporte"><input className="input" {...text("transport_conditions")} /></Field>
          <label className="flex items-center gap-2 self-end py-2 text-sm"><input type="checkbox" disabled={!editable} checked={!!v.packaging_ok} onChange={(e) => save({ packaging_ok: e.target.checked })} />Embalaje íntegro</label>
          <Field label="Discrepancias" className="sm:col-span-3"><input className="input" {...text("discrepancies")} /></Field>
          <Field label="Observaciones" className="sm:col-span-3"><input className="input" {...text("notes")} /></Field>
          {error && <div className="sm:col-span-3"><ErrorNote>{error}</ErrorNote></div>}
        </div>
      )}
    </section>
  );
}

function Interpretation({ line }: { line: any }) {
  const it = line.interpretation ?? {};
  if (!it.raw && !line.raw_code) return null;
  return (
    <div className="space-y-2 rounded-md border border-slate-200 p-3 text-sm dark:border-slate-800">
      <div><span className="text-xs text-slate-500">Código original escaneado</span><div className="break-all font-mono">{showable(line.raw_code)}</div></div>
      {it.corrected_from && <div><span className="text-xs text-slate-500">Código corregido usado para interpretar</span><div className="break-all font-mono">{showable(it.raw)}</div></div>}
      <div className="grid grid-cols-2 gap-2 text-xs">
        <div><span className="text-slate-500">Simbología: </span>{it.symbology?.name ?? "—"}</div>
        <div><span className="text-slate-500">Contenido: </span>{it.content_label ?? "—"}</div>
        {it.rule && <div className="col-span-2"><span className="text-slate-500">Regla: </span>{it.rule.name} (v{it.rule.version})</div>}
        <div><span className="text-slate-500">Identificación: </span>{({ gtin: "por GTIN", barcode: "por código alternativo", proprietary: "por código propietario", lot_label: "por etiqueta de lote", internal: "por código interno", reference: "por referencia", manual: "elegido por el usuario" } as any)[line.match_method] ?? "—"}</div>
      </div>
      {(it.gs1?.elements ?? []).length > 0 && (
        <table className="w-full text-xs"><tbody>{it.gs1.elements.map((e: any, i: number) => <tr key={i}><td className="pr-2 font-mono">({e.ai})</td><td className="pr-2 text-slate-500">{e.title}</td><td className="font-mono">{e.value}{e.error && <span className="text-red-700"> · {e.error}</span>}</td></tr>)}</tbody></table>
      )}
      {it.gs1?.remainder && <div className="text-xs text-red-700">Sin interpretar: <span className="font-mono">{showable(it.gs1.remainder)}</span></div>}
      {(line.extra ?? []).length > 0 && <div className="text-xs"><span className="text-slate-500">Información adicional: </span>{line.extra.map((e: any) => `(${e.ai}) ${e.title}: ${e.value}`).join(" · ")}</div>}
      <ul className="space-y-1">{(line.messages ?? []).map((m: any, i: number) => <li key={i} className={`text-xs ${m.level === "error" ? "text-red-700 dark:text-red-300" : m.level === "warning" ? "text-amber-700 dark:text-amber-300" : m.level === "review" ? "text-blue-700 dark:text-blue-300" : "text-slate-500"}`}>• {m.text}</li>)}</ul>
    </div>
  );
}

function ScanHistory({ draft, line, onSaved }: { draft: any; line: any; onSaved: (d: any) => void }) {
  const q = useQuery({ queryKey: ["reception-scans", draft.id, line.id, line.quantity], queryFn: () => api<any[]>(`/reception-drafts/${draft.id}/scans/`, { params: { line: line.id } }) });
  const [ask, confirmDialog] = useConfirm();
  const del = async (scan: any) => {
    if (!(await ask(`¿Eliminar el escaneo n.º ${scan.seq}?`))) return;
    onSaved((await api(`/reception-drafts/${draft.id}/scans/${scan.id}/delete/`, { method: "POST" })).draft);
    q.refetch();
  };
  return (
    <details className="rounded-md border border-slate-200 p-2 text-sm dark:border-slate-800">
      {confirmDialog}
      <summary className="cursor-pointer text-xs font-semibold">Escaneos individuales de esta fila ({(q.data ?? []).length})</summary>
      <table className="mt-2 w-full text-xs"><tbody>
        {(q.data ?? []).map((sc) => (
          <tr key={sc.id} className="border-t border-slate-100 dark:border-slate-800">
            <td className="py-1 pr-2 tabular-nums">#{sc.seq}</td><td className="pr-2">{fmtDateTime(sc.scanned_at)}</td><td className="pr-2">{sc.username}</td><td className="pr-2">{sc.status_label}</td>
            <td className="text-right">{sc.status === "counted" && draft.status === "open" && <button type="button" className="text-red-700 hover:underline" onClick={() => del(sc)}>Eliminar</button>}</td>
          </tr>
        ))}
      </tbody></table>
    </details>
  );
}

/** Edición de una fila (o alta manual si no recibe `line`). Las correcciones no modifican el catálogo. */
function LineEditor({ draft, line, onClose, onSaved, canPrices }: { draft: any; line?: any; onClose: () => void; onSaved: (d: any) => void; canPrices: boolean }) {
  const products = useOptions("products", { is_active: true });
  const locations = useOptions("locations", { is_active: true });
  const [v, setV] = useState<any>(() => line ? {
    product: line.product ?? "", gtin: line.gtin, lot_number: line.lot_number, expiry_date: line.expiry_date ?? "", manufacture_date: line.manufacture_date ?? "",
    serial_number: line.serial_number, quantity: String(Number(line.quantity)), location: line.location ?? "", unit: line.unit ?? "", unit_price: line.unit_price ?? "", observations: line.observations, reviewed: line.reviewed,
  } : { product: "", lot_number: "", expiry_date: "", manufacture_date: "", serial_number: "", quantity: "1", location: draft.default_location ?? "", unit: "", unit_price: "", observations: "" });
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [corrected, setCorrected] = useState("");
  const p = products.find((x: any) => String(x.id) === String(v.product));
  const set = (patch: any) => setV((x: any) => ({ ...x, ...patch }));
  const save = async () => {
    setBusy(true); setError("");
    const body: any = { ...v, product: v.product ? Number(v.product) : null, location: v.location ? Number(v.location) : null, unit: v.unit ? Number(v.unit) : null, expiry_date: v.expiry_date || null, manufacture_date: v.manufacture_date || null, unit_price: v.unit_price === "" ? null : v.unit_price };
    if (!canPrices) delete body.unit_price;
    try {
      const r = line ? await api(`/reception-drafts/${draft.id}/lines/${line.id}/`, { method: "PATCH", body }) : await api(`/reception-drafts/${draft.id}/lines/`, { method: "POST", body });
      onSaved(r.draft); onClose();
    } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  };
  const reinterpret = async (codeOverride?: string) => {
    setBusy(true); setError("");
    try { const r = await api(`/reception-drafts/${draft.id}/lines/${line.id}/reinterpret/`, { method: "POST", body: codeOverride ? { code: codeOverride } : {} }); onSaved(r.draft); onClose(); }
    catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  };
  const block = (e: KeyboardEvent<HTMLDivElement>) => { if (e.key === "Enter" && (e.target as HTMLElement).tagName !== "TEXTAREA") e.preventDefault(); };
  return (
    <Modal title={line ? `Editar fila ${line.line_no}` : "Agregar producto manualmente"} onClose={onClose} wide>
      <div className="space-y-4" onKeyDown={block}>
        <div className="grid gap-3 sm:grid-cols-3">
          <Field label="Producto" required className="sm:col-span-3">
            <select className="input" name="product" value={v.product} onChange={(e) => set({ product: e.target.value, unit: "" })}>
              <option value="">— Seleccione —</option>{products.map((x: any) => <option key={x.id} value={x.id}>{x.internal_code} · {x.name}{x.catalog_number ? ` · ${x.catalog_number}` : ""}</option>)}
            </select>
          </Field>
          {line && <Field label="GTIN de la lectura"><input className="input font-mono" name="gtin" value={v.gtin} onChange={(e) => set({ gtin: e.target.value })} /></Field>}
          <Field label="N.º de lote" required><input className="input" name="lot_number" value={v.lot_number} onChange={(e) => set({ lot_number: e.target.value })} /></Field>
          <Field label="Vencimiento" required={!p || p.has_expiry}><input type="date" className="input" name="expiry_date" value={v.expiry_date} onChange={(e) => set({ expiry_date: e.target.value })} /></Field>
          <Field label="Fabricación"><input type="date" className="input" name="manufacture_date" value={v.manufacture_date} onChange={(e) => set({ manufacture_date: e.target.value })} /></Field>
          <Field label="N.º de serie"><input className="input" name="serial_number" value={v.serial_number} onChange={(e) => set({ serial_number: e.target.value })} /></Field>
          <Field label="Cantidad" required><input type="number" min="0.001" step="any" className="input" name="quantity" value={v.quantity} onChange={(e) => set({ quantity: e.target.value })} /></Field>
          <Field label="Presentación contada">
            <select className="input" name="unit" value={v.unit} onChange={(e) => set({ unit: e.target.value })}>
              <option value="">{p?.unit_name ?? "Unidad base"}</option>{(p?.conversions ?? []).map((c: any) => <option key={c.unit} value={c.unit}>{c.unit_name} (× {fmtQty(c.factor)})</option>)}
            </select>
          </Field>
          <Field label="Ubicación" required>
            <select className="input" name="location" value={v.location} onChange={(e) => set({ location: e.target.value })}>
              <option value="">— Seleccione —</option>{supplyLocations(locations, !!draft.purchase?.is_purchase_reason).map((l: any) => <option key={l.id} value={l.id}>{l.code} · {l.physical_path || l.name}</option>)}
            </select>
          </Field>
          {canPrices && <Field label="Precio unitario"><input type="number" min="0" step="any" className="input" value={v.unit_price} onChange={(e) => set({ unit_price: e.target.value })} /></Field>}
          <Field label="Observaciones" className="sm:col-span-3"><textarea className="input" rows={2} value={v.observations} onChange={(e) => set({ observations: e.target.value })} /></Field>
          {line && <label className="flex items-center gap-2 text-sm sm:col-span-3"><input type="checkbox" checked={!!v.reviewed} onChange={(e) => set({ reviewed: e.target.checked })} />Revisé los datos interpretados y son correctos</label>}
        </div>
        <p className="text-xs text-slate-500">Las correcciones quedan en el historial de la recepción con el valor original y el corregido. No modifican el catálogo maestro.</p>
        {line && <Interpretation line={line} />}
        {line && line.source === "scan" && (
          <div className="flex flex-wrap items-end gap-2">
            <Button variant="secondary" disabled={busy} onClick={() => reinterpret()}>Volver a interpretar</Button>
            <Field label="Corregir el código escaneado" className="flex-1"><input className="input font-mono" value={corrected} onChange={(e) => setCorrected(e.target.value)} placeholder="Pegue o escriba el código correcto" /></Field>
            <Button variant="secondary" disabled={busy || !corrected.trim()} onClick={() => reinterpret(corrected)}>Interpretar código corregido</Button>
          </div>
        )}
        {line && <ScanHistory draft={draft} line={line} onSaved={onSaved} />}
        <ErrorNote>{error}</ErrorNote>
        <div className="flex justify-end gap-2"><Button variant="secondary" onClick={onClose}>Cancelar</Button><Button disabled={busy} onClick={save}>{line ? "Guardar cambios" : "Agregar a la recepción"}</Button></div>
      </div>
    </Modal>
  );
}

function ResolveDialog({ draft, line, canRemember, onClose, onSaved, onManual }: { draft: any; line: any; canRemember: boolean; onClose: () => void; onSaved: (d: any) => void; onManual: (l: any) => void }) {
  const cands: any[] = line.interpretation?.candidates ?? [];
  const [pick, setPick] = useState<number>(0);
  const [remember, setRemember] = useState(false);
  const [error, setError] = useState("");
  const save = async () => {
    try { onSaved((await api(`/reception-drafts/${draft.id}/lines/${line.id}/resolve/`, { method: "POST", body: { index: pick, remember } })).draft); onClose(); }
    catch (e) { setError((e as Error).message); }
  };
  return (
    <Modal title="Código sin separadores: elija la interpretación" onClose={onClose} wide>
      <div className="space-y-3 text-sm">
        <p>El lector no envió los separadores entre campos de longitud variable y el código admite {line.interpretation?.candidates_total ?? cands.length} lecturas. Compare con la etiqueta del envase y elija la correcta. El sistema no elige por usted.</p>
        <div className="break-all rounded bg-slate-100 p-2 font-mono dark:bg-slate-900">{showable(line.raw_code)}</div>
        {line.product_name && <p>Producto identificado por el GTIN: <b>{line.product_name}</b></p>}
        <ul className="space-y-2">
          {cands.map((c) => (
            <li key={c.index}>
              <label className={`flex cursor-pointer gap-3 rounded-md border p-3 ${pick === c.index ? "border-primary bg-primary/5" : "border-slate-200 dark:border-slate-800"}`}>
                <input type="radio" name="candidate" checked={pick === c.index} onChange={() => setPick(c.index)} />
                <div className="flex-1">
                  <div className="font-medium">{c.label}{c.index === 0 && <span className="ml-2 text-xs font-normal text-slate-500">(más probable según la estructura)</span>}</div>
                  <div className="mt-1 font-mono text-xs text-slate-500">{c.elements.map((e: any) => `(${e.ai})${e.raw}`).join(" ")}</div>
                </div>
              </label>
            </li>
          ))}
        </ul>
        {(line.interpretation?.candidates_total ?? 0) > cands.length && <p className="text-xs text-slate-500">Se muestran las {cands.length} lecturas más plausibles. Si ninguna corresponde, complete los datos a mano.</p>}
        {canRemember && <label className="flex items-center gap-2"><input type="checkbox" checked={remember} onChange={(e) => setRemember(e.target.checked)} />Recordar esta interpretación para este mismo código en futuras recepciones</label>}
        <ErrorNote>{error}</ErrorNote>
        <div className="flex flex-wrap justify-end gap-2">
          <Button variant="secondary" onClick={onClose}>Revisar después</Button>
          <Button variant="secondary" onClick={() => { onClose(); onManual(line); }}>Completar a mano</Button>
          <Button onClick={save} disabled={!cands.length}>Usar esta interpretación</Button>
        </div>
      </div>
    </Modal>
  );
}

function UnknownDialog({ draft, line, canAssociate, onClose, onSaved }: { draft: any; line: any; canAssociate: boolean; onClose: () => void; onSaved: (d: any) => void }) {
  const qc = useQueryClient();
  const products = useOptions("products", { is_active: true });
  const [product, setProduct] = useState("");
  const [search, setSearch] = useState("");
  const [associate, setAssociate] = useState(canAssociate);
  const [kind, setKind] = useState(line.gtin ? "gtin_alt" : "proprietary");
  const [packaging, setPackaging] = useState("unit");
  const [corrected, setCorrected] = useState("");
  const [error, setError] = useState("");
  const it = line.interpretation ?? {};
  const filtered = useMemo(() => {
    const s = search.trim().toLowerCase();
    return s ? products.filter((p: any) => `${p.internal_code} ${p.name} ${p.catalog_number ?? ""} ${p.brand_name ?? ""}`.toLowerCase().includes(s)) : products;
  }, [products, search]);
  const run = async (path: string, body?: any) => {
    setError("");
    try { onSaved((await api(`/reception-drafts/${draft.id}/${path}`, { method: "POST", body })).draft); onClose(); }
    catch (e) { setError((e as Error).message); }
  };
  const cancelRead = async () => {
    const scans = await api<any[]>(`/reception-drafts/${draft.id}/scans/`, { params: { line: line.id } });
    const lastCounted = [...scans].reverse().find((s) => s.status === "counted");
    if (lastCounted) await run(`scans/${lastCounted.id}/delete/`, { cancel: true }); else onClose();
  };
  return (
    <Modal title={line.state === "unknown_code" ? "Código no reconocido" : "Producto no reconocido"} onClose={onClose} wide>
      <div className="space-y-4 text-sm">
        <div className="grid gap-2 rounded-md border border-slate-200 p-3 dark:border-slate-800 sm:grid-cols-3">
          <div className="sm:col-span-3"><span className="text-xs text-slate-500">Código leído</span><div className="break-all font-mono">{showable(line.raw_code)}</div></div>
          {[["Formato", it.content_label], ["Simbología", it.symbology?.name], ["GTIN", line.gtin], ["Lote", line.lot_number], ["Vencimiento", fmtDate(line.expiry_date)], ["Fabricación", fmtDate(line.manufacture_date)], ["N.º de serie", line.serial_number], ["Referencia", line.reference]]
            .filter(([, x]) => x && x !== "—").map(([k, x]) => <div key={k as string}><span className="text-xs text-slate-500">{k}</span><div>{x}</div></div>)}
          {(line.messages ?? []).filter((m: any) => m.source === "interpretation").map((m: any, i: number) => <p key={i} className="text-xs text-amber-700 sm:col-span-3">• {m.text}</p>)}
        </div>
        <div className="space-y-2">
          <h3 className="font-semibold">Buscar un producto existente</h3>
          <input className="input" placeholder="Nombre, código interno, referencia o fabricante" value={search} onChange={(e) => setSearch(e.target.value)} aria-label="Buscar producto" />
          <select className="input" size={6} value={product} onChange={(e) => setProduct(e.target.value)} aria-label="Producto">
            {filtered.slice(0, 200).map((p: any) => <option key={p.id} value={p.id}>{p.internal_code} · {p.name}{p.catalog_number ? ` · ${p.catalog_number}` : ""}</option>)}
          </select>
          {canAssociate ? (
            <div className="flex flex-wrap items-center gap-3">
              <label className="flex items-center gap-2"><input type="checkbox" checked={associate} onChange={(e) => setAssociate(e.target.checked)} />Asociar el código al producto para reconocerlo en futuros ingresos</label>
              {associate && <>
                <select className="input w-auto" value={kind} onChange={(e) => setKind(e.target.value)} aria-label="Tipo de código">
                  {line.gtin ? <><option value="gtin_alt">GTIN alternativo</option><option value="gtin">GTIN principal</option><option value="legacy">Presentación anterior</option></> : <><option value="proprietary">Código propietario</option><option value="manufacturer">Código del fabricante</option><option value="supplier">Código de proveedor</option><option value="internal">Código interno</option></>}
                </select>
                <select className="input w-auto" value={packaging} onChange={(e) => setPackaging(e.target.value)} aria-label="Presentación">
                  <option value="unit">Unidad</option><option value="box">Caja</option><option value="kit">Kit</option><option value="pack">Pack</option><option value="other">Otra</option>
                </select>
              </>}
            </div>
          ) : <p className="text-xs text-slate-500">Su rol no permite guardar asociaciones en el catálogo: el producto se asignará solo a esta recepción.</p>}
          <div className="flex flex-wrap gap-2">
            <Button disabled={!product} onClick={() => run(`lines/${line.id}/identify/`, { product: Number(product), associate: canAssociate && associate, kind, packaging })}>{canAssociate && associate ? "Asociar código y usar producto" : "Usar este producto"}</Button>
            {canAssociate && <a className="inline-flex items-center gap-1 self-center text-primary hover:underline" href="/productos" target="_blank" rel="noreferrer" onClick={() => setTimeout(() => qc.invalidateQueries({ queryKey: ["products"] }), 3000)}>Crear un producto nuevo en el catálogo (pestaña nueva)</a>}
          </div>
        </div>
        <div className="flex flex-wrap items-end gap-2 border-t border-slate-200 pt-3 dark:border-slate-800">
          <Field label="Corregir el código escaneado" className="flex-1"><input className="input font-mono" value={corrected} onChange={(e) => setCorrected(e.target.value)} /></Field>
          <Button variant="secondary" disabled={!corrected.trim()} onClick={() => run(`lines/${line.id}/reinterpret/`, { code: corrected })}>Interpretar</Button>
        </div>
        <ErrorNote>{error}</ErrorNote>
        <div className="flex flex-wrap justify-end gap-2 border-t border-slate-200 pt-3 dark:border-slate-800">
          <Button variant="danger" onClick={cancelRead}>Cancelar la lectura</Button>
          <Button variant="secondary" onClick={() => run(`lines/${line.id}/pending/`)}>Registrar como pendiente de identificación</Button>
        </div>
      </div>
    </Modal>
  );
}

function SerialDialog({ data, onClose, onAuthorize }: { data: any; onClose: () => void; onAuthorize: (j: string) => void }) {
  const [j, setJ] = useState("");
  return (
    <Modal title="Número de serie repetido" onClose={onClose}>
      <div className="space-y-3 text-sm">
        <p>{data.message}</p>
        {data.canAuthorize ? <>
          <Field label="Justificación para contar esta unidad de todos modos" required><textarea className="input" rows={2} value={j} onChange={(e) => setJ(e.target.value)} /></Field>
          <div className="flex justify-end gap-2"><Button variant="secondary" onClick={onClose}>No contar</Button><Button disabled={!j.trim()} onClick={() => onAuthorize(j)}>Autorizar y contar</Button></div>
        </> : <>
          <p className="text-slate-500">Su rol no permite autorizar números de serie repetidos. Solicite la revisión a un supervisor.</p>
          <div className="flex justify-end"><Button onClick={onClose}>Entendido</Button></div>
        </>}
      </div>
    </Modal>
  );
}

function ConfirmDialog({ draft, onClose, onDone, onSaved, settings }: { draft: any; onClose: () => void; onDone: (d: any) => void; onSaved: (d: any) => void; settings: any }) {
  const keyRef = useRef(crypto.randomUUID()); // misma clave aunque se pulse dos veces: el servidor no duplica
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [over, setOver] = useState<{ message: string; canAuthorize: boolean } | null>(null);
  const [justification, setJustification] = useState(draft.over_receipt_justification ?? "");
  const s = draft.summary;
  const blocking = draft.lines.filter((l: any) => ["review", "unknown_product", "unknown_code", "error"].includes(l.state));
  const warnings = draft.lines.filter((l: any) => l.state === "warning");
  void settings;
  const confirm = async () => {
    if (busy) return;
    setBusy(true); setError("");
    try {
      if (over && justification.trim()) onSaved(await api(`/reception-drafts/${draft.id}/`, { method: "PATCH", body: { over_receipt_justification: justification } }));
      const r = await api(`/reception-drafts/${draft.id}/confirm/`, { method: "POST", body: { confirm_key: keyRef.current } });
      onDone(r);
    } catch (e) {
      const data = (e as ApiError).data;
      if (data?.confirm === "over_receipt") setOver({ message: data.detail, canAuthorize: data.can_authorize });
      else setError((e as Error).message);
    } finally { setBusy(false); }
  };
  const row = (k: string, v: ReactNode) => <div key={k} className="flex justify-between gap-4 border-b border-slate-100 py-1 dark:border-slate-800"><span className="text-slate-500">{k}</span><span className="text-right font-medium">{v}</span></div>;
  return (
    <Modal title="Resumen de la recepción" onClose={onClose} wide>
      <div className="space-y-4 text-sm" onKeyDown={(e) => { if (e.key === "Enter") e.preventDefault(); }}>
        <div className="grid gap-x-8 sm:grid-cols-2">
          {row("Total de escaneos", fmtQty(s.scans))}{row("Productos diferentes", fmtQty(s.products))}
          {row("Lotes diferentes", fmtQty(s.lots))}{row("Unidades recibidas", fmtQty(s.units))}
          {row("Filas con advertencias", fmtQty(s.with_warnings))}{row("Filas pendientes de corrección", fmtQty(s.pending))}
          {row("Proveedor", s.supplier ?? "—")}{row("Orden de compra", s.purchase_order ?? "—")}
          {row("Sección(es) de destino", s.sections.join(", ") || "—")}{row("Ubicaciones", s.locations.join(", ") || "—")}
          {row("Usuario responsable", s.responsible)}{row("Fecha de recepción", fmtDate(draft.received_at))}
        </div>
        {s.sections.length > 1 && <p className="text-xs text-slate-500">Se generará un ingreso por sección, todos en la misma operación: o se registran todos o ninguno.</p>}
        {blocking.length > 0 && (
          <div className="rounded-md border border-red-300 bg-red-50 p-3 text-red-900 dark:border-red-800 dark:bg-red-950 dark:text-red-200">
            <p className="font-medium">Corrija estas filas antes de confirmar:</p>
            <ul className="mt-1 list-disc pl-5">{blocking.map((l: any) => <li key={l.id}>Fila {l.line_no} ({l.product_name ?? "sin identificar"}): {(l.messages.find((m: any) => ["error", "review"].includes(m.level)) ?? { text: l.state_label }).text}</li>)}</ul>
          </div>
        )}
        {warnings.length > 0 && (
          <div className="rounded-md border border-amber-300 bg-amber-50 p-3 text-amber-900 dark:border-amber-800 dark:bg-amber-950 dark:text-amber-200">
            <p className="font-medium">Productos con advertencias (pueden ingresarse):</p>
            <ul className="mt-1 list-disc pl-5">{warnings.map((l: any) => <li key={l.id}>Fila {l.line_no} ({l.product_name}): {l.messages.filter((m: any) => m.level === "warning").map((m: any) => m.text).join(" ")}</li>)}</ul>
          </div>
        )}
        {over && (
          <div role="alert" className="space-y-2 rounded border border-amber-300 bg-amber-50 p-3 text-amber-900 dark:border-amber-700 dark:bg-amber-950 dark:text-amber-200">
            <p>{over.message}</p>
            {over.canAuthorize && <Field label="Justificación del exceso" required><input className="input" value={justification} onChange={(e) => setJustification(e.target.value)} /></Field>}
          </div>
        )}
        <p className="text-xs text-slate-500">Al confirmar se actualizan las existencias, se crean o actualizan los lotes (con las reglas de cuarentena vigentes), se generan los movimientos de ingreso y el comprobante, y se registra la auditoría. La operación es atómica.</p>
        <ErrorNote>{error}</ErrorNote>
        <div className="flex justify-end gap-2">
          <Button variant="secondary" onClick={onClose}>Volver a la recepción</Button>
          <Button onClick={confirm} disabled={busy || !s.can_confirm || (!!over && !(over.canAuthorize && justification.trim()))}>{busy ? "Registrando…" : "Confirmar ingreso"}</Button>
        </div>
      </div>
    </Modal>
  );
}

/** Selector de orden de compra con búsqueda (número, proveedor, fecha o producto). Primero las parciales. */
function OrderPicker({ draft, disabled, onPick }: { draft: any; disabled: boolean; onPick: (id: number | null) => void }) {
  const [q, setQ] = useState("");
  const [open, setOpen] = useState(false);
  const [debounced, setDebounced] = useState("");
  useEffect(() => { const t = setTimeout(() => setDebounced(q), 250); return () => clearTimeout(t); }, [q]);
  const list = useQuery({ queryKey: ["purchase-orders", "receivable", debounced], queryFn: () => api<any[]>(`/purchase-orders/receivable/?q=${encodeURIComponent(debounced)}`), enabled: open && !disabled });
  if (draft.purchase_order) return (
    <div className="flex items-center gap-2">
      <span className="input flex items-center bg-slate-50 dark:bg-slate-800"><b className="font-mono">{draft.purchase_order_number}</b><span className="ml-2 truncate text-slate-500">{draft.supplier_name}</span></span>
      {!disabled && <Button variant="ghost" onClick={() => { if (window.confirm(`¿Quitar la orden ${draft.purchase_order_number} de esta recepción?`)) onPick(null); }}>Quitar</Button>}
    </div>
  );
  return (
    <div className="relative">
      <input className="input" name="purchase_order_search" disabled={disabled} placeholder={disabled ? "Requiere el motivo «Compra»" : "Buscar OC por número, proveedor, fecha o producto"} value={q}
        onChange={(e) => { setQ(e.target.value); setOpen(true); }} onFocus={() => setOpen(true)} onBlur={() => setTimeout(() => setOpen(false), 200)} aria-label="Buscar orden de compra" />
      {open && !disabled && (
        <ul className="card absolute z-30 mt-1 max-h-72 w-[32rem] max-w-[90vw] overflow-auto p-1 text-sm shadow-lg" role="listbox">
          {list.isLoading && <li className="px-2 py-1 text-slate-500">Buscando…</li>}
          {list.data?.map((o: any) => (
            <li key={o.id}><button type="button" className="w-full rounded px-2 py-1.5 text-left hover:bg-slate-100 dark:hover:bg-slate-800" onMouseDown={(e) => e.preventDefault()} onClick={() => { onPick(o.id); setOpen(false); setQ(""); }}>
              <div className="flex items-center gap-2"><b className="font-mono">{o.number}</b><span>{o.supplier_name}</span><span className="ml-auto"><StateBadge state={o.status === "partially_received" ? "expiring" : "pending"} label={o.status === "partially_received" ? "Recepción parcial" : "Pendiente"} /></span></div>
              <div className="truncate text-xs text-slate-500">{fmtDate(o.issued_at ?? o.created_at)} · {o.items.filter((i: any) => Number(i.pending_quantity) > 0).map((i: any) => `${i.product_name} (${fmtQty(i.pending_quantity)})`).join(", ")}</div>
            </button></li>
          ))}
          {list.data && !list.data.length && <li className="px-2 py-1 text-slate-500">No hay órdenes pendientes de recepción que coincidan.</li>}
        </ul>
      )}
    </div>
  );
}

const EXPECTED_STATE: Record<string, [string, string]> = {
  pending: ["inactive", "Pendiente"], partial: ["expiring", "Parcial"], complete: ["available", "Completo"],
  over: ["expired", "Excede lo solicitado"], discrepancy: ["warning", "Con discrepancia"], not_in_order: ["expired", "No está en la OC"],
};

/** Productos esperados de la OC, actualizados con cada escaneo (lo recibido antes + lo de esta sesión). */
export function ExpectedTable({ draft, onNotify }: { draft: any; onNotify?: () => void }) {
  const rows: any[] = draft.expected ?? [];
  if (!draft.purchase_order || !rows.length) return null;
  const ordered = rows.reduce((a, r) => a + Number(r.ordered ?? 0) - Number(r.cancelled ?? 0), 0);
  const total = rows.filter((r) => r.order_item).reduce((a, r) => a + Math.min(Number(r.total), Number(r.ordered) - Number(r.cancelled ?? 0)), 0);
  const pct = ordered ? Math.round((total / ordered) * 100) : 0;
  const pending = rows.some((r) => r.order_item && Number(r.pending) > 0);
  return (
    <section className="card mt-4 p-4" data-testid="expected-table">
      <div className="mb-2 flex flex-wrap items-center gap-3">
        <h2 className="text-sm font-semibold">Productos esperados · OC {draft.purchase_order_number}</h2>
        <div className="h-2 w-40 rounded bg-slate-200 dark:bg-slate-800" aria-label={`Avance ${pct} %`}><div className={`h-2 rounded ${pct >= 100 ? "bg-green-600" : "bg-primary"}`} style={{ width: `${Math.min(pct, 100)}%` }} /></div>
        <span className="text-xs text-slate-500">{pct} % recibido (incluida esta sesión)</span>
        <span className="flex-1" />
        {onNotify && pending && <Button variant="secondary" onClick={onNotify}>Notificar productos pendientes al proveedor</Button>}
      </div>
      <div className="overflow-x-auto">
        <table className="min-w-full text-sm">
          <thead><tr>{["Código", "Producto", "Marca", "Referencia", "Solicitado", "Recibido antes", "Esta sesión", "Total", "Pendiente", "Estado"].map((h, i) => <th key={h} className={`th ${i >= 4 && i <= 8 ? "text-right" : ""}`}>{h}</th>)}</tr></thead>
          <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
            {rows.map((r, i) => {
              const st = EXPECTED_STATE[r.state] ?? ["inactive", r.state_label];
              const tone = r.state === "complete" ? "bg-green-50/70 dark:bg-green-950/30" : r.state === "partial" ? "bg-amber-50/60 dark:bg-amber-950/20" : ["over", "not_in_order", "discrepancy"].includes(r.state) ? "bg-red-50/70 dark:bg-red-950/30" : "";
              return (
                <tr key={r.order_item ?? `x${i}`} className={tone}>
                  <td className="td font-mono text-xs">{r.internal_code}</td>
                  <td className="td">{r.name}</td><td className="td">{r.brand || "—"}</td><td className="td">{r.reference || "—"}</td>
                  <td className="td text-right tabular-nums">{r.order_item ? fmtQty(r.ordered) : "—"}{Number(r.cancelled) > 0 && <span className="block text-xs text-slate-500">cancelado {fmtQty(r.cancelled)}</span>}</td>
                  <td className="td text-right tabular-nums">{r.order_item ? fmtQty(r.previously_received) : "—"}</td>
                  <td className="td text-right font-semibold tabular-nums">{fmtQty(r.current)}</td>
                  <td className="td text-right tabular-nums">{fmtQty(r.total)}</td>
                  <td className="td text-right tabular-nums">{r.order_item ? fmtQty(r.pending) : "—"}</td>
                  <td className="td"><StateBadge state={st[0]} label={r.state_label || st[1]} /></td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </section>
  );
}

function supplyLocations(rows: any[], purchase: boolean) {
  const central = rows.filter((l) => l.supply_role === "central");
  return purchase && central.length ? central : rows;
}
