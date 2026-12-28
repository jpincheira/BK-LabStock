import { useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, ArrowLeft, CheckCircle2, CircleDot, FileSpreadsheet, Hand, Loader2, MapPin, Plus, ScanBarcode, Search, Square, Volume2, VolumeX, Wifi, WifiOff, XCircle } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api, ApiError, fmtDateTime } from "../../api";
import { useAuth } from "../../auth";
import { Button, DataTable, ErrorNote, Field, PageHeader, useToast } from "../../ui";
import CsvImport, { CsvContinuation } from "./CsvImport";
import { beep, CreateRackForm, EquipmentCompartmentSelect, GridPos, LocationBlock, RackGrid, RackStatus, useInvalidateSamples, useRackGrid, useSamplesOptions } from "./common";

type Pending = { additional_tube?: boolean; code: string; client_id: string; aliquot_of?: number | null };
type Feedback = { kind: "ok" | "warning" | "error"; title: string; text?: string; result?: any };

/** Almacenar muestras: seleccionar rack → verificar ubicación → escanear consecutivamente o importar el CSV del extractor → finalizar. */
export default function StoreSamples() {
  const [sp, setSp] = useSearchParams();
  const [carry, setCarry] = useState<CsvContinuation>();
  const sessionId = sp.get("session");
  const rackId = sp.get("rack");
  const summaryId = sp.get("summary");
  if (summaryId) return <Summary sessionId={Number(summaryId)} onAgain={(rack) => setSp(rack ? { rack: String(rack) } : {})} />;
  if (sessionId) return <ScanSession key={sessionId} sessionId={Number(sessionId)} continuation={carry} onClear={() => setCarry(undefined)}
    onFinished={(id, next) => { setCarry(next); setSp(next ? {} : { summary: String(id) }, { replace: !!next }); }} onChangeRack={() => setSp({})} />;
  if (rackId) return <Verify rackId={Number(rackId)} onBack={() => setSp({})} onStarted={(id) => setSp({ session: String(id) })} />;
  return <>
    {carry && <div role="status" className="card mb-3 flex items-center justify-between gap-3 border-sky-300 p-3">
      <span><b>{carry.rows.length} muestras pendientes.</b> Elija o cree el siguiente rack y confirme la distribución. No recargue la página.</span>
      <Button variant="ghost" onClick={() => setCarry(undefined)}>Cancelar continuación</Button>
    </div>}
    <SelectRack onSelect={(id) => setSp({ rack: String(id) })} onResume={(id) => setSp({ session: String(id) })} />
  </>;
}

// ------------------------------------------------------------------ paso 1: seleccionar el rack

function SelectRack({ onSelect, onResume }: { onSelect: (id: number) => void; onResume: (id: number) => void }) {
  const o = useSamplesOptions();
  const { can } = useAuth();
  const [tab, setTab] = useState<"existing" | "new">("existing");
  const [f, setF] = useState({ q: "", section: "", equipment: "", temperature: "", container_type: "", min_available: "" });
  const [codeError, setCodeError] = useState("");
  const racks = useQuery({ queryKey: ["samples-racks-select", f], queryFn: () => api<any[]>("/samples/racks/", { params: { ...f, q: "", accepts: 1 } }) });
  const active = useQuery({ queryKey: ["samples-sessions-active"], queryFn: () => api<any[]>("/samples/sessions/", { params: { status: "active" } }) });
  const scanRef = useRef<HTMLInputElement>(null);
  useEffect(() => { scanRef.current?.focus(); }, [tab]);
  const byCode = async () => {
    setCodeError("");
    const code = f.q.trim();
    if (!code) return;
    try { const r = await api("/samples/racks/by-code/", { params: { code } }); onSelect(r.id); }
    catch (e) { setCodeError((e as Error).message); }
  };
  const rows = (racks.data ?? []).filter((r) => !f.q || r.display_name.toLowerCase().includes(f.q.toLowerCase()) || r.barcode.toLowerCase().includes(f.q.toLowerCase()));
  return (
    <div className="max-w-6xl">
      <PageHeader title="Almacenar muestras" subtitle="Paso 1 de 3 · Seleccione el rack donde guardará las muestras." />
      {!!active.data?.length && (
        <div className="card mb-4 border-amber-300 p-3 dark:border-amber-800">
          <div className="mb-2 flex items-center gap-2 text-sm font-semibold text-amber-800 dark:text-amber-300"><AlertTriangle size={16} /> Sesiones sin finalizar</div>
          {active.data.map((s) => (
            <div key={s.id} className="flex flex-wrap items-center justify-between gap-2 border-t border-slate-100 py-2 text-sm dark:border-slate-800">
              <span><b>{s.rack_name}</b> · iniciada {fmtDateTime(s.started_at)} · {s.stored_count} muestra(s) registradas · última lectura {fmtDateTime(s.last_activity_at)}</span>
              <Button onClick={() => onResume(s.id)}>Continuar sesión</Button>
            </div>
          ))}
        </div>
      )}
      <div className="mb-3 inline-flex rounded-md border border-slate-300 dark:border-slate-700">
        <button type="button" onClick={() => setTab("existing")} className={`px-3 py-1.5 text-sm ${tab === "existing" ? "bg-primary text-white" : ""}`}>Continuar un rack existente</button>
        {can("samples.racks_create") && <button type="button" onClick={() => setTab("new")} className={`px-3 py-1.5 text-sm ${tab === "new" ? "bg-primary text-white" : ""}`}><Plus size={14} className="mr-1 inline" />Crear un rack nuevo</button>}
      </div>
      {tab === "new" ? (
        <div className="card max-w-3xl p-4"><CreateRackForm onCreated={(r) => onSelect(r.id)} /></div>
      ) : (
        <div className="card p-4">
          <div className="mb-3 flex flex-wrap items-end gap-2">
            <Field label="Escanee el código del rack o busque por identificador" className="min-w-[320px] flex-1">
              <div className="flex gap-2">
                <input ref={scanRef} className="input" value={f.q} placeholder="R-BM-20261213-001 o 13/12/2026 Biología…" onChange={(e) => setF({ ...f, q: e.target.value })}
                  onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); byCode(); } }} />
                <Button variant="secondary" onClick={byCode}><Search size={15} /></Button>
              </div>
            </Field>
            <Field label="Sección"><select className="input" value={f.section} onChange={(e) => setF({ ...f, section: e.target.value })}><option value="">Todas</option>{o?.sections.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}</select></Field>
            <Field label="Unidad de almacenamiento"><select className="input" value={f.equipment} onChange={(e) => setF({ ...f, equipment: e.target.value })}><option value="">Todos</option>{o?.equipment.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}</select></Field>
            <Field label="Temperatura"><input className="input w-28" value={f.temperature} onChange={(e) => setF({ ...f, temperature: e.target.value })} placeholder="−20" /></Field>
            <Field label="Recipiente"><select className="input" value={f.container_type} onChange={(e) => setF({ ...f, container_type: e.target.value })}><option value="">Todos</option>{o?.container_types.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}</select></Field>
            <Field label="Mín. libres"><input type="number" min={1} className="input w-24" value={f.min_available} onChange={(e) => setF({ ...f, min_available: e.target.value })} /></Field>
          </div>
          <ErrorNote>{codeError}</ErrorNote>
          <DataTable rowKey={(r: any) => r.id} rows={rows} loading={racks.isLoading} empty="No hay racks que admitan nuevas muestras con esos filtros."
            columns={[
              { header: "Rack", cell: (r: any) => <div><div className="font-semibold">{r.display_name}</div><div className="font-mono text-xs text-slate-500">{r.barcode}</div></div> },
              { header: "Sección", cell: (r: any) => r.section_name },
              { header: "Ubicación", cell: (r: any) => <span className="text-xs">{r.location?.text}</span> },
              { header: "Recipiente", cell: (r: any) => r.container_type_name ?? "—" },
              { header: "Ocupadas", cell: (r: any) => `${r.summary.occupied} / ${r.summary.capacity}` },
              { header: "Disponibles", cell: (r: any) => r.summary.available },
              { header: "Próxima", cell: (r: any) => <span className="font-mono font-semibold">{r.summary.next_position ?? "—"}</span> },
              { header: "Estado", cell: (r: any) => <RackStatus r={r} /> },
              { header: "", cell: (r: any) => <Button onClick={() => onSelect(r.id)}>Seleccionar</Button> },
            ]} />
        </div>
      )}
    </div>
  );
}

// ------------------------------------------------------------------ paso 2: verificar ubicación y valores de la sesión

function Verify({ rackId, onBack, onStarted }: { rackId: number; onBack: () => void; onStarted: (id: number) => void }) {
  const o = useSamplesOptions();
  const { can } = useAuth();
  const toast = useToast();
  const inv = useInvalidateSamples();
  const rack = useQuery({ queryKey: ["samples-rack", rackId], queryFn: () => api(`/samples/racks/${rackId}/`) });
  const r: any = rack.data;
  const [d, setD] = useState<any>({ sample_type: "", container_type: "", section: "", stored_date: "", retention_policy: "", notes: "" });
  const [mode, setMode] = useState<string>("");
  const [error, setError] = useState<any>(null);
  const [busy, setBusy] = useState(false);
  const [place, setPlace] = useState<{ eq: number | null; comp: number | null }>({ eq: null, comp: null });
  const start = async (takeover = false) => {
    setBusy(true); setError(null);
    try {
      const defaults = Object.fromEntries(Object.entries(d).filter(([, v]) => v !== ""));
      const s = await api("/samples/sessions/", { method: "POST", body: { rack: rackId, defaults, fill_mode: mode || undefined, takeover } });
      if (s.resumed) toast("warn", "Se recuperó su sesión anterior en este rack (sin perder lo ya registrado).");
      onStarted(s.id);
    } catch (e) { setError(e); } finally { setBusy(false); }
  };
  const assign = async () => {
    try {
      await api(`/samples/racks/${rackId}/move/`, { method: "POST", body: { equipment: place.eq, compartment: place.comp, reason: "Asignación de ubicación antes de almacenar" } });
      toast("ok", "Ubicación asignada."); inv(); rack.refetch();
    } catch (e) { setError(e); }
  };
  if (!r) return <p className="text-slate-500">Cargando…</p>;
  const loc = r.location;
  const noLocation = !r.equipment;
  const unavailable = r.state !== "active" ? `El rack está «${r.state_label}».` : null;
  const err = error as ApiError | null;
  return (
    <div className="max-w-5xl">
      <PageHeader title="Almacenar muestras" subtitle="Paso 2 de 3 · Verifique la ubicación física antes de comenzar.">
        <Button variant="secondary" onClick={onBack}><ArrowLeft size={15} /> Elegir otro rack</Button>
      </PageHeader>
      <div className="grid gap-4 lg:grid-cols-2">
        <div className="card p-4">
          <div className="mb-3">
            <div className="text-xs uppercase tracking-wide text-slate-500">Rack</div>
            <div className="text-xl font-semibold">{r.display_name}</div>
            <div className="font-mono text-sm text-slate-500">{r.barcode}</div>
          </div>
          <dl className="mb-3 grid grid-cols-[minmax(0,10rem)_1fr] gap-y-1 text-sm">
            <dt className="text-slate-500">Sección propietaria</dt><dd className="font-medium">{r.section_name}</dd>
            <dt className="text-slate-500">Capacidad</dt><dd className="font-medium">{r.summary.capacity} posiciones ({r.rows} × {r.cols})</dd>
            <dt className="text-slate-500">Ocupadas / disponibles</dt><dd className="font-medium">{r.summary.occupied} / {r.summary.available}</dd>
            <dt className="text-slate-500">Próxima posición</dt><dd className="text-lg font-bold text-primary">{r.summary.next_position ?? "—"}</dd>
            <dt className="text-slate-500">Recipiente</dt><dd>{r.container_type_name ?? "—"}</dd>
          </dl>
          {noLocation ? (
            <div className="space-y-3 rounded-md border border-amber-300 bg-amber-50 p-3 dark:border-amber-800 dark:bg-amber-950/40">
              <p className="text-sm font-medium text-amber-900 dark:text-amber-200">El rack no tiene una ubicación física válida. Asígnela antes de comenzar.</p>
              {can("samples.racks_move") ? <>
                <EquipmentCompartmentSelect equipment={place.eq} compartment={place.comp} onChange={(eq, comp) => setPlace({ eq, comp })} />
                <Button disabled={!place.eq} onClick={assign}><MapPin size={15} /> Asignar ubicación</Button>
              </> : <p className="text-sm">Solicite a un usuario con permiso de traslado de racks que le asigne una ubicación.</p>}
            </div>
          ) : <LocationBlock loc={loc} />}
        </div>
        <div className="card space-y-3 p-4">
          <h3 className="text-sm font-semibold">Datos que se aplicarán a cada muestra de esta sesión</h3>
          <p className="text-xs text-slate-500">Así, durante el escaneo solo necesitará leer el código de barras.</p>
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label="Tipo de muestra"><select className="input" value={d.sample_type} onChange={(e) => setD({ ...d, sample_type: e.target.value })}><option value="">— Sin especificar —</option>{o?.sample_types.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}</select></Field>
            <Field label="Tipo de recipiente"><select className="input" value={d.container_type} onChange={(e) => setD({ ...d, container_type: e.target.value })}><option value="">{r.container_type_name ? `El del rack (${r.container_type_name})` : "— Sin especificar —"}</option>{o?.container_types.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}</select></Field>
            <Field label="Sección propietaria de las muestras"><select className="input" value={d.section} onChange={(e) => setD({ ...d, section: e.target.value })}><option value="">La del rack ({r.section_name})</option>{o?.sections.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}</select></Field>
            <Field label="Fecha de almacenamiento" hint="Vacío: hoy (momento de cada lectura)."><input type="date" className="input" max={o?.today} value={d.stored_date} onChange={(e) => setD({ ...d, stored_date: e.target.value })} /></Field>
            <Field label="Política de conservación" hint="Vacío: se aplica la política que corresponda automáticamente."><select className="input" value={d.retention_policy} onChange={(e) => setD({ ...d, retention_policy: e.target.value })}><option value="">— Automática —</option>{o?.policies.map((p) => <option key={p.id} value={p.id}>{p.name} ({p.days == null ? "indefinida" : `${p.days} días`})</option>)}</select></Field>
            <Field label="Estrategia de llenado"><select className="input" value={mode || r.fill_mode} onChange={(e) => setMode(e.target.value)}>
              <option value="sequential">Secuencial continuo (después de la última posición alcanzada)</option>
              <option value="reuse">Reutilización de espacios (primera posición libre)</option>
            </select></Field>
          </div>
          <Field label="Observaciones comunes"><input className="input" value={d.notes} onChange={(e) => setD({ ...d, notes: e.target.value })} /></Field>
          {err && <ErrorNote>{err.message}</ErrorNote>}
          {err?.data?.can_takeover && <Button variant="danger" onClick={() => start(true)}>{err.data.expired ? "Tomar el rack (la otra sesión está inactiva)" : "Tomar el control del rack"}</Button>}
          {unavailable && <ErrorNote>{unavailable}</ErrorNote>}
          <Button className="w-full py-3 text-base" disabled={busy || noLocation || !!unavailable || !can("samples.store")} onClick={() => start(false)}><ScanBarcode size={18} /> Iniciar almacenamiento</Button>
        </div>
      </div>
    </div>
  );
}

// ------------------------------------------------------------------ paso 3: escaneo consecutivo

function useLocalQueue(key: string): [Pending[], (q: Pending[]) => void] {
  const [q, setQ] = useState<Pending[]>(() => { try { return JSON.parse(localStorage.getItem(key) || "[]"); } catch { return []; } });
  const set = useCallback((v: Pending[]) => { setQ(v); if (v.length) localStorage.setItem(key, JSON.stringify(v)); else localStorage.removeItem(key); }, [key]);
  return [q, set];
}

function ScanSession({ sessionId, onFinished, onChangeRack, continuation, onClear }: {
  sessionId: number; onFinished: (id: number, next?: CsvContinuation) => void; onChangeRack: () => void;
  continuation?: CsvContinuation; onClear: () => void;
}) {
  const { me } = useAuth();
  const toast = useToast();
  const qc = useQueryClient();
  const inv = useInvalidateSamples();
  const session = useQuery({ queryKey: ["samples-session", sessionId], queryFn: () => api(`/samples/sessions/${sessionId}/`) });
  const s: any = session.data;
  const grid = useRackGrid(s?.rack);
  const inputRef = useRef<HTMLInputElement>(null);
  const [code, setCode] = useState("");
  const [feedback, setFeedback] = useState<Feedback | null>(null);
  const [recent, setRecent] = useState<any[]>([]);
  const [queue, setQueue] = useLocalQueue(`labstock:samples-queue:${sessionId}`);
  const queueRef = useRef<Pending[]>(queue);
  queueRef.current = queue;
  const [online, setOnline] = useState(true);
  const [sound, setSound] = useState(() => localStorage.getItem(`labstock:samples-sound:${me?.id}`) !== "off");
  const [pick, setPick] = useState(false);
  const [aliquotOf, setAliquotOf] = useState<{ id: number; barcode: string } | null>(null);
  const [selected, setSelected] = useState<GridPos | null>(null);
  const [blocked, setBlocked] = useState<string | null>(null); // rack completo / recorrido agotado
  const busy = useRef(false);
  // 1.8.0: dos modalidades dentro de la misma sesión. Cambiar de una a otra no pierde lecturas pendientes ni el cursor.
  const [tab, setTab] = useState<"scan" | "csv">(continuation ? "csv" : "scan");
  const [importing, setImporting] = useState(false); // lote CSV confirmándose: no se finaliza ni se cambia de modalidad

  const refocus = useCallback(() => setTimeout(() => inputRef.current?.focus(), 20), []);
  useEffect(() => { refocus(); }, [refocus, s?.id, tab]);
  useEffect(() => {
    const t = setInterval(() => { const a = document.activeElement; if (!a || a === document.body) inputRef.current?.focus(); }, 800);
    return () => clearInterval(t);
  }, []);
  // Latido: mantiene el bloqueo operativo del rack mientras la pantalla está abierta.
  useEffect(() => {
    if (!s || s.status !== "active") return;
    const t = setInterval(() => api(`/samples/sessions/${sessionId}/heartbeat/`, { method: "POST" }).then(() => setOnline(true)).catch((e) => { if (!(e instanceof ApiError) || e.status >= 500) setOnline(false); }), 60_000);
    return () => clearInterval(t);
  }, [s, sessionId]);
  useEffect(() => { if (s?.scans && !recent.length) setRecent(s.scans); }, [s, recent.length]);

  const notify = useCallback((f: Feedback) => { setFeedback(f); if (sound) beep(f.kind); }, [sound]);

  const handle = useCallback((r: any) => {
    setRecent((x) => [r, ...x.filter((y) => y.client_id !== r.client_id)].slice(0, 30));
    qc.setQueryData(["samples-session", sessionId], (old: any) => old ? { ...old, stored_count: r.session.stored_count, rejected_count: r.session.rejected_count, first_label: r.session.first_label, last_label: r.session.last_label, rack_summary: r.rack, next_target: r.session.next_target } : old);
    grid.refetch();
    if (r.result === "stored") {
      setBlocked(null);
      notify({ kind: "ok", title: `${r.code} → ${r.position}`, text: `Guardada en ${r.position}. Siguiente: ${r.rack.next_position ?? "—"}`, result: r });
      if (!r.rack.next_position) { setBlocked(r.rack.next_reason); if (sound) beep("warning"); }
      return;
    }
    if (r.reason === "rack_full" || r.reason === "sequence_exhausted") setBlocked(r.reason);
    const kind = r.result === "repeated" ? "warning" : "error";
    notify({ kind, title: { repeated: "Lectura repetida", already_stored: "Muestra ya almacenada", invalid: "Código no válido", rejected: "Lectura rechazada" }[r.result as string] ?? "Rechazada", text: r.message, result: r });
  }, [grid, notify, qc, sessionId, sound]);

  // Envía la cola en orden: una lectura no se envía hasta que la anterior fue confirmada por el servidor.
  const flush = useCallback(async () => {
    if (busy.current) return;
    busy.current = true;
    try {
      while (queueRef.current.length) {
        const item = queueRef.current[0];
        try {
          const r = await api(`/samples/sessions/${sessionId}/scan/`, { method: "POST", body: { additional_tube: item.additional_tube, code: item.code, client_id: item.client_id, aliquot_of: item.aliquot_of ?? undefined } });
          setOnline(true);
          queueRef.current = queueRef.current.slice(1);
          setQueue(queueRef.current);
          handle(r);
        } catch (e) {
          if (e instanceof ApiError && e.status < 500 && e.status !== 0) {
            queueRef.current = queueRef.current.slice(1);
            setQueue(queueRef.current);
            notify({ kind: "error", title: "Lectura no registrada", text: e.message });
            if (e.status === 409) session.refetch();
          } else {
            setOnline(false);
            notify({ kind: "warning", title: "Sin conexión con el servidor", text: `Hay ${queueRef.current.length} lectura(s) pendientes de confirmar. Se reintentará automáticamente; aún NO están registradas.` });
            break;
          }
        }
      }
    } finally { busy.current = false; }
  }, [handle, notify, session, sessionId, setQueue]);

  useEffect(() => {
    if (!queue.length) return;
    const t = setInterval(flush, 3000);
    flush();
    return () => clearInterval(t);
  }, [queue.length, flush]);

  const submit = (another?: string) => {
    const value = another ?? code.replace(/[\r\n]/g, "").trim();
    setCode("");
    refocus();
    if (!value) return;
    const item: Pending = { additional_tube: !!another, code: value, client_id: crypto.randomUUID(), aliquot_of: aliquotOf?.id ?? null };
    setAliquotOf(null);
    queueRef.current = [...queueRef.current, item];
    setQueue(queueRef.current);
    flush();
  };

  const setTarget = async (p: GridPos | null) => {
    try { await api(`/samples/sessions/${sessionId}/target/`, { method: "POST", body: { position: p?.id ?? null } }); session.refetch(); grid.refetch(); toast("ok", p ? `La próxima lectura irá a ${p.label}.` : "Se volvió a la asignación automática."); }
    catch (e) { toast("error", (e as Error).message); }
    setPick(false); refocus();
  };
  const setMode = async (mode: string) => {
    try { await api(`/samples/sessions/${sessionId}/mode/`, { method: "POST", body: { fill_mode: mode } }); await session.refetch(); grid.refetch(); setBlocked(null); }
    catch (e) { toast("error", (e as Error).message); }
    refocus();
  };
  // Lote CSV confirmado por el servidor: contadores, lecturas recientes y cuadrícula se actualizan con su respuesta.
  const onImported = (fresh: any) => {
    qc.setQueryData(["samples-session", sessionId], fresh);
    setRecent(fresh.scans ?? []);
    setBlocked(fresh.rack_summary?.next_position ? null : fresh.rack_summary?.next_reason ?? null);
    setFeedback(null); setSelected(null);
    inv();
  };
  const finish = async (next?: CsvContinuation) => {
    if (importing) return;
    if (queueRef.current.length) { toast("error", "Hay lecturas pendientes de confirmar. Espere a que se registren antes de finalizar."); return; }
    try { await api(`/samples/sessions/${sessionId}/finish/`, { method: "POST" }); inv(); onFinished(sessionId, next); }
    catch (e) { toast("error", (e as Error).message); }
  };

  if (!s) return <p className="text-slate-500">Cargando sesión…</p>;
  if (s.status !== "active") return <Summary sessionId={sessionId} onAgain={() => onChangeRack()} />;
  const sum = s.rack_summary;
  const fb = feedback;
  const fbCls = !fb ? "border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900" : fb.kind === "ok" ? "border-green-300 bg-green-50 dark:border-green-800 dark:bg-green-950/50" : fb.kind === "warning" ? "border-amber-300 bg-amber-50 dark:border-amber-800 dark:bg-amber-950/50" : "border-red-300 bg-red-50 dark:border-red-800 dark:bg-red-950/50";
  const res = fb?.result;
  return (
    <div>
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <div>
          <h1 className="text-xl font-semibold">Almacenando en {s.rack_name}</h1>
          <p className="text-sm text-slate-500"><MapPin size={13} className="mr-1 inline" />{s.location?.text}</p>
        </div>
        <div className="flex items-center gap-2">
          <span className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs ${online ? "bg-green-100 text-green-800 dark:bg-green-950 dark:text-green-300" : "bg-red-100 text-red-800 dark:bg-red-950 dark:text-red-300"}`}>{online ? <Wifi size={12} /> : <WifiOff size={12} />}{online ? "Conectado" : "Sin conexión"}</span>
          <Button variant="ghost" onClick={() => { const v = !sound; setSound(v); localStorage.setItem(`labstock:samples-sound:${me?.id}`, v ? "on" : "off"); refocus(); }} aria-label="Sonido">{sound ? <Volume2 size={16} /> : <VolumeX size={16} />}</Button>
          <Button variant="danger" onClick={() => finish()} disabled={importing}><Square size={14} /> Finalizar almacenamiento</Button>
        </div>
      </div>
      <div className="mb-3 inline-flex rounded-md border border-slate-300 dark:border-slate-700" role="tablist" aria-label="Modalidad de almacenamiento">
        {([["scan", "Escanear muestras", ScanBarcode], ["csv", "Importar desde CSV", FileSpreadsheet]] as const).map(([k, label, Icon]) => (
          <button key={k} type="button" role="tab" aria-selected={tab === k} disabled={importing} data-testid={`mode-${k}`} onClick={() => { setTab(k); setPick(false); }}
            className={`inline-flex items-center gap-1.5 px-3 py-1.5 text-sm disabled:opacity-50 ${tab === k ? "bg-primary text-white" : "hover:bg-slate-100 dark:hover:bg-slate-800"}`}><Icon size={15} />{label}</button>
        ))}
      </div>
      {/* 1.9.0: en la importación CSV los dos racks usan todo el ancho; el panel de la sesión pasa abajo. */}
      <div className={tab === "csv" ? "grid gap-4 min-[1900px]:grid-cols-[minmax(0,1fr)_340px]" : "grid gap-4 xl:grid-cols-[minmax(0,1fr)_380px]"}>
        {tab === "csv" ? (
          <CsvImport sessionId={sessionId} grid={grid.data} pending={queue.length} onBusy={setImporting} onStored={onImported}
            onScan={() => setTab("scan")} onFinish={() => finish()} onContinue={finish} continuation={continuation} onClear={onClear} />
        ) : (
        <div className="space-y-3">
          <div className="card p-3">
            <form onSubmit={(e) => { e.preventDefault(); submit(); }} className="flex items-center gap-2">
              <ScanBarcode className="text-primary" size={28} aria-hidden />
              <input ref={inputRef} value={code} onChange={(e) => setCode(e.target.value)} autoComplete="off" spellCheck={false} aria-label="Código de la muestra" data-testid="scan-input"
                placeholder={aliquotOf ? `Escanee el código PROPIO de la nueva alícuota de ${aliquotOf.barcode}…` : "Escanee o digite el código de la muestra y presione Enter"}
                className="input h-14 flex-1 font-mono text-xl" />
            </form>
            <div className="mt-2 flex flex-wrap items-center gap-2 text-xs">
              <span className="rounded-full bg-primary/10 px-2 py-0.5 font-medium text-primary">Modo: {s.fill_mode_label}</span>
              <Button variant="ghost" className="py-0.5 text-xs" onClick={() => setMode(s.fill_mode === "reuse" ? "sequential" : "reuse")}>Cambiar a {s.fill_mode === "reuse" ? "secuencial continuo" : "reutilización de espacios"}</Button>
              <Button variant={pick ? "primary" : "ghost"} className="py-0.5 text-xs" onClick={() => setPick(!pick)}><Hand size={13} /> {pick ? "Haga clic en una posición libre…" : "Elegir posición manualmente"}</Button>
              {s.next_target && <span className="rounded-full bg-green-100 px-2 py-0.5 text-green-800 dark:bg-green-950 dark:text-green-300">Próxima lectura → {s.next_target} <button className="underline" onClick={() => setTarget(null)}>quitar</button></span>}
              {aliquotOf && <span className="rounded-full bg-violet-100 px-2 py-0.5 text-violet-800 dark:bg-violet-950 dark:text-violet-300">Alícuota de {aliquotOf.barcode} <button className="underline" onClick={() => { setAliquotOf(null); refocus(); }}>cancelar</button></span>}
              {!!queue.length && <span className="inline-flex items-center gap-1 rounded-full bg-slate-200 px-2 py-0.5 dark:bg-slate-700"><Loader2 size={12} className="animate-spin" /> {queue.length} pendiente(s) de confirmación</span>}
            </div>
          </div>
          <div className={`card border-2 p-3 ${fbCls}`} role="status" aria-live="assertive" data-testid="scan-feedback">
            {!fb ? <p className="text-sm text-slate-500">Listo para escanear. Próxima posición: <b className="text-primary">{s.next_target ?? sum?.next_position ?? "—"}</b></p> : (
              <div className="flex items-start gap-3">
                {fb.kind === "ok" ? <CheckCircle2 className="mt-0.5 shrink-0 text-green-600" size={28} /> : fb.kind === "warning" ? <AlertTriangle className="mt-0.5 shrink-0 text-amber-600" size={28} /> : <XCircle className="mt-0.5 shrink-0 text-red-600" size={28} />}
                <div className="min-w-0 flex-1">
                  <div className="text-lg font-semibold">{fb.title}</div>
                  {fb.text && <div className="text-sm">{fb.text}</div>}
                  {["repeated", "already_stored"].includes(res?.result) && !aliquotOf && (
                    <Button className="mt-2" disabled={!!queue.length || !!code} onClick={() => { setFeedback(null); submit(res.code); }}>
                      Guardar otro tubo con código {res.code}
                    </Button>
                  )}
                  {res?.result === "already_stored" && res.sample?.location && (
                    <div className="mt-2 space-y-2">
                      <div className="rounded bg-white/70 p-2 text-sm dark:bg-slate-900/60">
                        <div><b>{res.sample.barcode}</b> · almacenada {fmtDateTime(res.sample.stored_at)}</div>
                        <div>Rack: <b>{res.sample.location.rack?.display_name}</b> · Posición <b>{res.sample.location.position}</b></div>
                        <div className="text-xs text-slate-600">{res.sample.location.text}</div>
                      </div>
                      <div className="flex flex-wrap gap-2">
                        <Button variant="secondary" onClick={() => { setFeedback(null); refocus(); }}>Omitir lectura</Button>
                        <Link className="inline-flex items-center rounded-md border border-slate-300 px-3 py-2 text-sm" target="_blank" to={`/muestras/buscar?code=${encodeURIComponent(res.sample.barcode)}`}>Consultar muestra</Link>
                        <Link className="inline-flex items-center rounded-md border border-slate-300 px-3 py-2 text-sm" target="_blank" to={`/muestras/movimientos?code=${encodeURIComponent(res.sample.barcode)}`}>Trasladar muestra</Link>
                        <Button variant="secondary" onClick={() => { setAliquotOf({ id: res.sample.id, barcode: res.sample.barcode }); setFeedback(null); refocus(); }}>Registrar una nueva alícuota</Button>
                      </div>
                    </div>
                  )}
                  {res?.reason === "withdrawn" && <Link className="mt-1 inline-block text-sm text-primary underline" target="_blank" to={`/muestras/retiros?code=${encodeURIComponent(res.code)}`}>Ir a devoluciones</Link>}
                </div>
                {res?.result === "stored" && <div className="text-right"><div className="text-xs text-slate-500">Posición</div><div className="text-4xl font-bold text-primary">{res.position}</div></div>}
              </div>
            )}
          </div>
          {blocked && (
            <div className="card border-2 border-orange-300 p-3 dark:border-orange-800">
              <div className="mb-2 font-semibold">{blocked === "full" ? "El rack está completo." : "El recorrido secuencial del rack está agotado, pero quedan posiciones libres anteriores."}</div>
              <p className="mb-2 text-sm text-slate-600 dark:text-slate-400">No se asignarán muestras a otro rack sin que usted confirme el cambio físico.</p>
              <div className="flex flex-wrap gap-2">
                {blocked === "sequence_exhausted" && <Button onClick={() => setMode("reuse")}>Reutilizar espacios libres</Button>}
                {blocked === "sequence_exhausted" && <Button variant="secondary" onClick={() => setPick(true)}>Elegir una posición libre</Button>}
                <Button variant="secondary" onClick={async () => { await finish(); }}>Crear un rack nuevo / seleccionar otro rack</Button>
                <Button variant="danger" onClick={() => finish()}>Finalizar almacenamiento</Button>
              </div>
            </div>
          )}
          <div className="card p-3">
            {grid.data ? <RackGrid grid={grid.data} pickMode={pick} selectedId={selected?.id}
              highlightId={res?.result === "stored" ? res.position_id : res?.result === "already_stored" && res.sample?.location?.rack?.id === s.rack ? res.sample.location.position_id : null}
              onSelect={(p) => { if (pick) { if (!p.sample && p.exists && p.state === "available") setTarget(p); } else { setSelected(p); } refocus(); }} /> : <p className="text-sm text-slate-500">Cargando cuadrícula…</p>}
            {selected && !pick && <div className="mt-2 rounded bg-slate-50 p-2 text-sm dark:bg-slate-800/50"><b className="font-mono">{selected.label}</b> · {selected.sample ? `${selected.sample.barcode} · ${selected.sample.sample_type || "sin tipo"} · ${fmtDateTime(selected.sample.stored_at)}` : selected.state === "available" ? "Disponible" : selected.state === "reserved" ? "Reservada" : "Bloqueada"} <button className="ml-2 text-xs underline" onClick={() => setSelected(null)}>cerrar</button></div>}
          </div>
        </div>
        )}
        <div className="space-y-3">
          <div className="card grid grid-cols-2 gap-2 p-3 text-center">
            <Stat label="Registradas en esta sesión" value={s.stored_count} big />
            <Stat label="Rechazadas" value={s.rejected_count} />
            <Stat label="Ocupadas" value={`${sum?.occupied ?? 0} / ${sum?.capacity ?? 0}`} />
            <Stat label="Disponibles" value={sum?.available ?? 0} />
            <div className="col-span-2 rounded-md bg-green-50 p-2 dark:bg-green-950/40"><div className="text-xs text-slate-500">Próxima posición</div><div className="flex items-center justify-center gap-1 text-2xl font-bold text-green-700 dark:text-green-300"><CircleDot size={18} />{s.next_target ?? sum?.next_position ?? "—"}</div></div>
          </div>
          <div className="card p-3">
            <h3 className="mb-2 text-sm font-semibold">Lecturas recientes</h3>
            <ul className="max-h-[50vh] space-y-1 overflow-auto text-sm" data-testid="recent-scans">
              {queue.map((q) => <li key={q.client_id} className="flex items-center gap-2 text-slate-500"><Loader2 size={13} className="animate-spin" /><span className="font-mono">{q.code}</span><span className="text-xs">pendiente de confirmación</span></li>)}
              {recent.map((r) => (
                <li key={r.client_id ?? r.seq} className="flex items-center gap-2">
                  {r.result === "stored" ? <CheckCircle2 size={14} className="shrink-0 text-green-600" /> : r.result === "repeated" ? <AlertTriangle size={14} className="shrink-0 text-amber-600" /> : <XCircle size={14} className="shrink-0 text-red-600" />}
                  <span className="font-mono">{r.code}</span>
                  {r.source === "csv" && <span className="rounded bg-violet-100 px-1 text-[10px] font-medium text-violet-800 dark:bg-violet-950 dark:text-violet-300" title={`Importación CSV · posición ${r.source_position} en el extractor`}>CSV</span>}
                  <span className="ml-auto text-xs">{r.result === "stored" ? <b className="text-primary">{r.position}</b> : <span className="text-red-700 dark:text-red-400" title={r.message}>{r.message?.slice(0, 40)}</span>}</span>
                </li>
              ))}
              {!recent.length && !queue.length && <li className="text-slate-500">Sin lecturas todavía.</li>}
            </ul>
          </div>
        </div>
      </div>
    </div>
  );
}

const Stat = ({ label, value, big }: { label: string; value: any; big?: boolean }) => (
  <div className="rounded-md bg-slate-50 p-2 dark:bg-slate-800/50"><div className="text-xs text-slate-500">{label}</div><div className={big ? "text-2xl font-bold" : "text-lg font-semibold"}>{value}</div></div>
);

// ------------------------------------------------------------------ resumen final

function Summary({ sessionId, onAgain }: { sessionId: number; onAgain: (rack?: number) => void }) {
  const q = useQuery({ queryKey: ["samples-session-summary", sessionId], queryFn: () => api(`/samples/sessions/${sessionId}/summary/`) });
  const s: any = q.data;
  if (!s) return <p className="text-slate-500">Cargando resumen…</p>;
  const rs = s.rack_summary;
  return (
    <div className="max-w-4xl">
      <PageHeader title="Resumen del almacenamiento" subtitle={s.status === "active" ? "La sesión sigue abierta." : "Sesión finalizada. Cada muestra quedó registrada al momento de su lectura o de su importación."} />
      <div className="card space-y-4 p-4" data-testid="session-summary">
        <dl className="grid grid-cols-[minmax(0,13rem)_1fr] gap-y-1.5 text-sm">
          <dt className="text-slate-500">Rack</dt><dd className="font-semibold">{s.rack.display_name} <span className="font-mono text-xs text-slate-500">{s.rack.barcode}</span></dd>
          <dt className="text-slate-500">Ubicación</dt><dd>{s.location}</dd>
          <dt className="text-slate-500">Inicio</dt><dd>{fmtDateTime(s.started_at)}</dd>
          <dt className="text-slate-500">Término</dt><dd>{fmtDateTime(s.ended_at)}</dd>
          <dt className="text-slate-500">Usuario responsable</dt><dd>{s.user}</dd>
          <dt className="text-slate-500">Muestras incorporadas</dt><dd className="text-lg font-bold">{s.stored_count}</dd>
          <dt className="text-slate-500">Primera posición asignada</dt><dd className="font-mono">{s.first_label || "—"}</dd>
          <dt className="text-slate-500">Última posición asignada</dt><dd className="font-mono">{s.last_label || "—"}</dd>
          <dt className="text-slate-500">Posiciones disponibles restantes</dt><dd>{rs.available} de {rs.capacity} · <RackStatus r={{ summary: rs }} /></dd>
          {!!s.imports?.length && <><dt className="text-slate-500">Importaciones desde CSV</dt><dd>{s.imports.map((i: any) => `${i.file_name} (${i.stored})`).join(" · ")}</dd></>}
          <dt className="text-slate-500">Lecturas rechazadas o duplicadas</dt><dd>{s.rejected_count}</dd>
        </dl>
        {!!s.rejected.length && (
          <table className="min-w-full text-sm"><thead><tr><th className="th">#</th><th className="th">Código</th><th className="th">Motivo</th></tr></thead>
            <tbody>{s.rejected.map((r: any) => <tr key={r.seq}><td className="td">{r.seq}</td><td className="td font-mono">{r.code}</td><td className="td">{r.message}</td></tr>)}</tbody></table>
        )}
        {rs.status === "full" && <div className="rounded-md border border-orange-300 bg-orange-50 p-3 text-sm dark:border-orange-800 dark:bg-orange-950/40">El rack quedó completo.</div>}
        <div className="flex flex-wrap gap-2">
          <Button onClick={() => onAgain()}><Plus size={15} /> Almacenar en otro rack</Button>
          {rs.available > 0 && <Button variant="secondary" onClick={() => onAgain(s.rack.id)}>Continuar en este rack</Button>}
          <Link to={`/muestras/racks?rack=${s.rack.id}`} className="inline-flex items-center rounded-md border border-slate-300 px-3 py-2 text-sm dark:border-slate-700">Ver el rack</Link>
        </div>
      </div>
    </div>
  );
}
