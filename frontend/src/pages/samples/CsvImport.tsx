import { AlertTriangle, CheckCircle2, FileSpreadsheet, LayoutList, Loader2, ScanBarcode, Square, Upload } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { ApiError, upload } from "../../api";
import { Button, ErrorNote, Field } from "../../ui";
import { GridData, ProposedMap, RackGrid } from "./common";
import SourceRackGrid, { CatalogItem, eligible, INVALID_KINDS, RowStatus, SourceLayout } from "./SourceRackGrid";

const cx = (...c: (string | false | undefined | null)[]) => c.filter(Boolean).join(" ");

/** Fila de la vista previa: una muestra del archivo, en el orden en que se entregará al motor de almacenamiento. */
export interface CsvRow {
  order: number | null; row: number; code: string; source_position: string; target: string | null; target_id: number | null;
  status: "ready" | "error" | "deferred"; reason: string; message: string;
}
export interface CsvPreview {
  file_name: string; headers: string[]; mapping: { code: string | null; position: string | null }; recognized: boolean;
  selection_key?: string; needs_mapping: boolean; rows: CsvRow[]; preview_id?: string; csv_order: string;
  /** 1.9.0: catálogo completo del archivo (independiente de la selección) y geometría del extractor. */
  catalog?: CatalogItem[]; source_layout?: SourceLayout; selected?: number[] | null; selection_mode?: boolean;
  summary: {
    total_rows: number; samples: number; no_sample: number; excluded: number; ready: number; errors: number; deferred: number;
    selected?: number; unselected?: number;
    available: number; usable_positions: number; missing_positions: number; suggested_limit: number | null;
    fill_order_label: string; fill_mode_label: string; next_position: string | null; manual_target: string | null;
    first_position: string | null; last_position: string | null; next_position_after: string | null;
    rack: { id: number; display_name: string; barcode: string };
  };
}
export interface CsvResult {
  batch: string; file_name: string; total_rows: number; stored: number; no_sample: number; excluded: number; deferred: number; errors: number;
  first_position: string | null; last_position: string | null; next_position: string | null;
  rack: { id: number; display_name: string; barcode: string };
}

// Se mantiene únicamente en memoria mientras el operador elige el siguiente rack.
export type CsvContinuation = { file: File; mapping: { code: string; position: string }; rows: number[] };

function continuationRows(key?: string): number[] {
  if (!key) return [];
  try {
    const rows = JSON.parse(sessionStorage.getItem("labstock:deferred:" + key) || "[]");
    return Array.isArray(rows) && rows.every(Number.isInteger) ? rows : [];
  } catch { return []; }
}

const CAPACITY = ["rack_full", "sequence_exhausted"];
const Row = ({ k, v, strong }: { k: string; v: any; strong?: boolean }) => (
  <><dt className="text-slate-500">{k}</dt><dd className={strong ? "font-semibold" : ""}>{v ?? "—"}</dd></>
);

/**
 * Modalidad «Importar desde CSV» de una sesión de almacenamiento (1.8.0; selección gráfica en 1.9.0).
 * Seleccionar archivo → elegir con el mouse, en el rack de ORIGEN (extractor), qué muestras almacenar → revisar las
 * posiciones propuestas en el rack de DESTINO → almacenar. El servidor ordena siempre por columnas del extractor y
 * decide las posiciones con el mismo motor del escaneo individual; el orden de los clics nunca cuenta. Cada cambio de
 * selección invalida la vista previa anterior y se recalcula (con debounce, sin una petición por celda recorrida);
 * una respuesta antigua no sobrescribe una selección más reciente. Nada se da por almacenado hasta que el servidor
 * confirma la transacción.
 */
export default function CsvImport({ sessionId, grid, pending, onBusy, onStored, onScan, onFinish, continuation, onContinue, onClear }: {
  continuation?: CsvContinuation; onContinue?: (batch: CsvContinuation) => void; onClear?: () => void;
  sessionId: number; grid?: GridData; pending: number; onBusy: (busy: boolean) => void;
  onStored: (session: any) => void; onScan: () => void; onFinish: () => void;
}) {
  const fileRef = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File | null>(null);
  const [mapping, setMapping] = useState<{ code: string; position: string }>({ code: "", position: "" });
  const [preview, setPreview] = useState<CsvPreview | null>(null);
  const [result, setResult] = useState<CsvResult | null>(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusyState] = useState<"" | "preview" | "commit">("");
  const [remaining, setRemaining] = useState<number[]>([]);
  const [selection, setSelection] = useState<Set<number>>(() => new Set());
  const [version, setVersion] = useState(0); // versión de la selección vigente
  const [previewVersion, setPreviewVersion] = useState(-1); // versión de la selección a la que corresponde `preview`
  const [limit, setLimit] = useState<number | null>(null);
  const [inspect, setInspect] = useState<number | null>(null); // fila del CSV inspeccionada (origen ↔ destino)
  const [table, setTable] = useState(false);
  const key = useRef(""); // clave de idempotencia del lote: la misma en los reintentos de una misma vista previa
  const req = useRef(0); // número de la última petición de vista previa: las respuestas anteriores se descartan
  const versionRef = useRef(0);
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined);
  const setBusy = (b: "" | "preview" | "commit") => { setBusyState(b); onBusy(b === "commit"); };
  useEffect(() => () => clearTimeout(timer.current), []);

  const form = (f: File, map: { code: string; position: string }, sel: Set<number> | null, lim: number | null) => {
    const fd = new FormData();
    fd.append("file", f);
    if (map.code || map.position) fd.append("mapping", JSON.stringify(map));
    if (sel) fd.append("selected", JSON.stringify([...sel].sort((a, b) => a - b)));
    if (lim) fd.append("limit", String(lim));
    return fd;
  };

  /** Pide una vista previa. Devuelve null si falló o si llegó tarde (ya hay una petición más reciente). */
  const request = async (f: File, map: { code: string; position: string }, sel: Set<number> | null, lim: number | null, ver: number) => {
    const id = ++req.current;
    setBusy("preview"); setError("");
    try {
      const p = await upload<CsvPreview>(`/samples/sessions/${sessionId}/csv-preview/`, form(f, map, sel, lim));
      if (id !== req.current) return null;
      setPreview(p); setPreviewVersion(ver);
      setMapping({ code: p.mapping.code ?? "", position: p.mapping.position ?? "" });
      key.current = crypto.randomUUID();
      return p;
    } catch (e) {
      if (id !== req.current) return null;
      if (!sel) setPreview(null);
      setError((e as Error).message || "No fue posible leer el archivo.");
      return null;
    } finally { if (id === req.current) setBusy(""); }
  };

  const bump = (sel: Set<number>) => { versionRef.current += 1; setSelection(sel); setVersion(versionRef.current); return versionRef.current; };

  // Una continuación nunca selecciona todas las filas elegibles. Se vuelven a validar
  // los códigos y las posiciones contra el nuevo rack, incluso si cambió el inventario.
  useEffect(() => {
    if (!continuation) return;
    const { file: source, mapping: columns, rows: pendingRows } = continuation;
    const selected = new Set(pendingRows);
    setFile(source); setMapping(columns);
    const v = bump(selected);
    void request(source, columns, selected, null, v);
    return () => { req.current += 1; };
  }, [sessionId]); // La continuación se consume una vez al entrar a la sesión.

  /** Primera lectura de un archivo (o tras indicar las columnas): se seleccionan todas las muestras elegibles. */
  const load = async (f: File, map: { code: string; position: string }) => {
    clearTimeout(timer.current);
    setLimit(null); setInspect(null);
    const p = await request(f, map, null, null, -2);
    if (!p || p.needs_mapping || !p.catalog) return;
    const pool = p.catalog.filter(eligible).map((i) => i.row);
    const saved = continuationRows(p.selection_key);
    if (saved.length) {
      const pending = new Set(saved);
      const selected = new Set(pool.filter((row) => pending.has(row)));
      const v = bump(selected);
      setNotice(`Se recuperaron ${selected.size} de ${saved.length} filas pendientes de esta pestaña. Revise la selección antes de confirmar.`);
      await request(f, map, selected, null, v);
      return;
    }
    const v = bump(new Set(pool));
    // Si no hay registros inválidos ni ya almacenados, la vista previa recibida ya es la de esta selección.
    if (pool.length === p.catalog.filter((i) => i.kind !== "no_sample").length) setPreviewVersion(v);
    else await request(f, map, new Set(pool), null, v);
  };

  const choose = (f: File | null) => {
    clearTimeout(timer.current);
    req.current += 1;
    onClear?.();
    setFile(f); setPreview(null); setResult(null); setNotice(""); setError(""); setBusy("");
    setMapping({ code: "", position: "" }); bump(new Set()); setPreviewVersion(-1);
    if (f) load(f, { code: "", position: "" });
  };

  /** Selección modificada con el mouse (al soltar) o con la barra: se recalcula el destino con debounce. */
  const changeSelection = (next: Set<number>, final: boolean) => {
    if (!final || !file) return;
    if (next.size === selection.size && [...next].every((r) => selection.has(r))) return; // sin cambios: la vista previa sigue vigente
    const v = bump(next);
    setLimit(null); setNotice("");
    clearTimeout(timer.current);
    timer.current = setTimeout(() => { request(file, mapping, next, null, v); }, 200);
  };

  const applyLimit = (n: number) => {
    if (!file) return;
    setLimit(n); setPreviewVersion(-1);
    request(file, mapping, selection, n, version);
  };

  const store = async () => {
    if (!file || !preview?.preview_id || previewVersion !== version) return;
    setBusy("commit"); setError(""); setNotice("");
    try {
      const fd = form(file, mapping, selection, limit);
      fd.append("preview_id", preview.preview_id);
      fd.append("idempotency_key", key.current);
      const r = await upload<{ result: CsvResult; session: any }>(`/samples/sessions/${sessionId}/csv-commit/`, fd);
      const rest = preview.rows.filter((row) => row.status === "deferred").map((row) => row.row);
      setRemaining(rest);
      if (preview.selection_key) {
        const key = "labstock:deferred:" + preview.selection_key;
        try {
          if (rest.length) sessionStorage.setItem(key, JSON.stringify(rest));
          else sessionStorage.removeItem(key);
        } catch { /* El botón de continuación también funciona sin almacenamiento del navegador. */ }
      }
      onClear?.();
      setResult(r.result); setPreview(null); onStored(r.session);  // éxito solo con la confirmación del servidor
    } catch (e) {
      if (e instanceof ApiError && e.data?.reason === "preview_stale") {
        setNotice("El rack cambió después de generar la vista previa. Se recalcularon las posiciones: revíselas antes de almacenar.");
        setBusy("");
        setPreviewVersion(-1);
        await request(file, mapping, selection, limit, version);
        return;
      }
      setError(e instanceof ApiError ? e.message : "No se pudo confirmar con el servidor. No se muestra el lote como almacenado; "
        + "puede reintentar sin riesgo de duplicarlo.");
    } finally { setBusy(""); }
  };

  const fresh = previewVersion === version;
  const rows = useMemo(() => preview?.rows ?? [], [preview]);
  const catalog = useMemo(() => preview?.catalog ?? [], [preview]);
  const status = useMemo(() => {
    const m: Record<number, RowStatus> = {};
    for (const r of rows) {
      if (r.status === "ready") m[r.row] = { target: r.target, target_id: r.target_id, order: r.order };
      else if (r.status === "deferred" || CAPACITY.includes(r.reason)) m[r.row] = { pending: true };
      else m[r.row] = { error: r.message };
    }
    return m;
  }, [rows]);
  const proposed = useMemo<ProposedMap>(() => {
    const m: ProposedMap = {};
    for (const r of rows) if (r.status === "ready" && r.target_id && r.order) m[r.target_id] = { order: r.order, code: r.code, source: r.source_position };
    return m;
  }, [rows]);

  if (result) {
    return (
      <div className="card space-y-3 border-2 border-green-300 p-4 dark:border-green-800" data-testid="csv-result">
        <div className="flex items-center gap-2 text-lg font-semibold"><CheckCircle2 className="text-green-600" size={22} /> Importación completada</div>
        <dl className="grid grid-cols-[minmax(0,12rem)_1fr] gap-y-1 text-sm">
          <Row k="Archivo" v={result.file_name} />
          <Row k="Registros leídos" v={result.total_rows} />
          <Row k="Muestras almacenadas" v={result.stored} strong />
          <Row k="Registros sin muestra" v={result.no_sample} />
          {!!result.excluded && <Row k="No seleccionadas (siguen en el archivo)" v={result.excluded} />}
          {!!result.deferred && <Row k="Pendientes para otro rack" v={result.deferred} />}
          <Row k="Errores" v={result.errors} />
          <Row k="Rack" v={result.rack.display_name} />
          <Row k="Primera posición" v={<span className="font-mono">{result.first_position}</span>} />
          <Row k="Última posición" v={<span className="font-mono">{result.last_position}</span>} />
          <Row k="Próxima posición" v={<span className="font-mono">{result.next_position ?? "— (rack completo)"}</span>} />
        </dl>
        {!!result.deferred && file && onContinue && remaining.length === result.deferred && (
          <div className="space-y-2 rounded-lg bg-sky-50 p-3 dark:bg-sky-950">
            <Button onClick={() => onContinue({ file, mapping, rows: remaining })}>
              Continuar con {remaining.length} pendientes en otro rack
            </Button>
            <p className="text-xs">Se cerrará la sesión actual. Elija el destino y revise las posiciones antes de confirmar. La selección se conserva mientras permanezca en esta pantalla, sin recargar la página.</p>
          </div>
        )}
        <div className="flex flex-wrap gap-2">
          <Link to={`/muestras/racks?rack=${result.rack.id}`} target="_blank" className="inline-flex items-center rounded-md border border-slate-300 px-3 py-2 text-sm dark:border-slate-700">Ver el rack</Link>
          <Button variant="secondary" onClick={() => choose(null)}><Upload size={15} /> Importar otro CSV</Button>
          <Button variant="secondary" onClick={onScan}><ScanBarcode size={15} /> Continuar escaneando</Button>
          <Button variant="danger" onClick={onFinish}><Square size={14} /> Finalizar almacenamiento</Button>
        </div>
      </div>
    );
  }

  const sm = preview?.summary;
  const layout = preview?.source_layout;
  const errors = rows.filter((r) => r.status === "error" && selection.has(r.row));
  const fixable = errors.filter((r) => !CAPACITY.includes(r.reason));
  const incidents = catalog.filter((i) => INVALID_KINDS.includes(i.kind));
  const pool = catalog.filter(eligible);
  const counts = {
    detected: catalog.filter((i) => i.kind !== "no_sample").length, selected: selection.size,
    unselected: pool.filter((i) => !selection.has(i.row)).length, stored: catalog.filter((i) => i.stored).length,
    noSample: catalog.filter((i) => i.kind === "no_sample").length, invalid: incidents.length,
  };
  const inspected = catalog.find((i) => i.row === inspect);
  const inspectedRow = rows.find((r) => r.row === inspect && r.status === "ready");
  const toStore = fresh && sm ? sm.ready : selection.size;
  const canStore = fresh && !!preview?.preview_id && !!sm && sm.ready > 0 && sm.errors === 0 && selection.size > 0 && !pending && !busy;
  const recalculating = !!preview && !preview.needs_mapping && !fresh;
  const toggleOne = (row: number) => { const n = new Set(selection); if (n.has(row)) n.delete(row); else n.add(row); changeSelection(n, true); };
  const Stat = ({ k, v, tone, testid }: { k: string; v: any; tone?: string; testid?: string }) => (
    <div className="rounded-md bg-slate-50 px-2 py-1 dark:bg-slate-800/60" data-testid={testid}><div className="truncate text-[11px] text-slate-500">{k}</div><div className={cx("text-base font-semibold tabular-nums", tone)}>{v ?? "—"}</div></div>
  );

  return (
    <div className="space-y-3" data-testid="csv-import">
      <div className="card space-y-3 p-3">
        <div className="flex flex-wrap items-center gap-3">
          <FileSpreadsheet className="text-primary" size={26} aria-hidden />
          <input ref={fileRef} type="file" accept=".csv,text/csv" className="hidden" data-testid="csv-file" aria-label="Archivo CSV del extractor"
            onChange={(e) => { choose(e.target.files?.[0] ?? null); e.target.value = ""; }} />
          <Button onClick={() => fileRef.current?.click()} disabled={busy === "commit"}><Upload size={15} /> {file ? "Elegir otro archivo" : "Seleccionar archivo CSV"}</Button>
          <span className="min-w-0 flex-1 truncate text-sm">{file ? <b>{file.name}</b> : <span className="text-slate-500">Cargue el CSV exportado por el equipo de extracción. Elija con el mouse las muestras a almacenar: siempre se procesan por columnas del extractor (A1, B1 … H1, A2 …) y se ubican según el orden de llenado de este rack.</span>}</span>
          {busy === "preview" && <span className="inline-flex items-center gap-1 text-xs text-slate-500"><Loader2 size={13} className="animate-spin" /> Calculando posiciones…</span>}
        </div>
        {continuation && !preview && !busy && error && <Button variant="secondary" onClick={() => {
          const selected = new Set(continuation.rows);
          void request(continuation.file, continuation.mapping, selected, null, bump(selected));
        }}>Reintentar con las pendientes</Button>}
        {!!pending && <p className="text-xs text-amber-700 dark:text-amber-300">Hay {pending} lectura(s) de escaneo pendientes de confirmar: se registrarán antes de poder almacenar el lote.</p>}
        <ErrorNote>{error}</ErrorNote>
        {notice && <div role="status" className="rounded-md border border-amber-300 bg-amber-50 px-3 py-2 text-sm text-amber-900 dark:border-amber-800 dark:bg-amber-950/40 dark:text-amber-200">{notice}</div>}
        {preview && !preview.recognized && (
          <div className="grid gap-3 sm:grid-cols-[1fr_1fr_auto] sm:items-end" data-testid="csv-mapping">
            <Field label="Columna con el código de muestra" required>
              <select className="input" value={mapping.code} onChange={(e) => setMapping({ ...mapping, code: e.target.value })}><option value="">— Seleccione —</option>{preview.headers.filter(Boolean).map((h) => <option key={h} value={h}>{h}</option>)}</select>
            </Field>
            <Field label="Columna con la posición en el extractor" required>
              <select className="input" value={mapping.position} onChange={(e) => setMapping({ ...mapping, position: e.target.value })}><option value="">— Seleccione —</option>{preview.headers.filter(Boolean).map((h) => <option key={h} value={h}>{h}</option>)}</select>
            </Field>
            <Button variant="secondary" disabled={!mapping.code || !mapping.position || !!busy} onClick={() => file && load(file, mapping)}>Generar vista previa</Button>
          </div>
        )}
      </div>

      {preview && sm && !preview.needs_mapping && (
        <>
          <div className="card space-y-2 p-3" data-testid="csv-summary">
            <div className="grid grid-cols-2 gap-2 sm:grid-cols-4 xl:grid-cols-8">
              <Stat k="Muestras detectadas" v={counts.detected} />
              <Stat k="Seleccionadas" v={counts.selected} tone="text-green-700 dark:text-green-400" testid="sum-selected" />
              <Stat k="No seleccionadas" v={counts.unselected} testid="sum-unselected" />
              <Stat k="Ya almacenadas" v={counts.stored} tone={counts.stored ? "text-blue-700 dark:text-blue-300" : ""} testid="sum-stored" />
              <Stat k="Registros sin muestra" v={counts.noSample} />
              <Stat k="Errores" v={counts.invalid + fixable.length} tone={counts.invalid + fixable.length ? "text-red-700 dark:text-red-400" : ""} testid="sum-errors" />
              <Stat k="Capacidad disponible" v={sm.usable_positions === sm.available ? sm.available : `${sm.usable_positions} de ${sm.available}`} testid="sum-capacity" />
              <Stat k="Posiciones faltantes" v={fresh ? sm.missing_positions : "…"} tone={fresh && sm.missing_positions ? "text-orange-700 dark:text-orange-400" : ""} testid="sum-missing" />
            </div>
            <dl className="flex flex-wrap gap-x-5 gap-y-1 text-xs text-slate-600 dark:text-slate-400">
              <div><dt className="inline">Archivo: </dt><dd className="inline font-medium text-slate-800 dark:text-slate-200">{preview.file_name}</dd></div>
              <div><dt className="inline">Registros leídos: </dt><dd className="inline font-medium">{sm.total_rows}</dd></div>
              <div><dt className="inline">Orden de lectura CSV: </dt><dd className="inline font-medium">Por columnas del extractor</dd></div>
              <div><dt className="inline">Orden de llenado del rack: </dt><dd className="inline font-medium">{sm.fill_order_label} · {sm.fill_mode_label}</dd></div>
              <div><dt className="inline">Próxima posición disponible: </dt><dd className="inline font-mono font-semibold text-primary">{sm.next_position ?? "—"}{sm.manual_target ? " (elegida manualmente)" : ""}</dd></div>
              <div data-testid="sum-range"><dt className="inline">Posiciones propuestas: </dt><dd className="inline font-mono font-semibold">{fresh ? (sm.ready > 0 ? `${sm.first_position} → ${sm.last_position}` : "—") : "recalculando…"}</dd></div>
              <div><dt className="inline">Capacidad necesaria: </dt><dd className="inline font-medium">{selection.size}</dd></div>
            </dl>
          </div>

          {fresh && sm.missing_positions > 0 && (
            <div className="card space-y-2 border-2 border-orange-300 p-3 dark:border-orange-800" data-testid="csv-capacity">
              <div className="flex items-center gap-2 font-semibold"><AlertTriangle className="text-orange-600" size={18} /> El rack no tiene capacidad para todas las muestras seleccionadas</div>
              <dl className="grid max-w-sm grid-cols-[minmax(0,12rem)_1fr] gap-y-1 text-sm">
                <Row k="Muestras seleccionadas" v={selection.size} /><Row k="Posiciones utilizables" v={sm.usable_positions} /><Row k="Posiciones faltantes" v={sm.missing_positions} strong />
              </dl>
              <p className="text-sm text-slate-600 dark:text-slate-400">No se almacenó nada. Quite muestras de la selección, o divida el lote: no se crean racks ni se reparten muestras entre racks sin que usted lo decida.</p>
              <div className="flex flex-wrap gap-2">
                <Button variant="secondary" onClick={() => file && onContinue ? onContinue({ file, mapping, rows: [...selection] }) : onFinish()}>Finalizar y elegir o crear otro rack</Button>
                {sm.suggested_limit && <Button variant="secondary" disabled={!!busy} onClick={() => applyLimit(sm.suggested_limit!)}>Almacenar aquí solo las primeras {sm.suggested_limit} y dejar {sm.missing_positions} para otro rack</Button>}
              </div>
            </div>
          )}
          {fresh && fixable.length > 0 && (
            <div className="card space-y-2 border-2 border-red-300 p-3 dark:border-red-800" data-testid="csv-errors">
              <div className="flex items-center gap-2 font-semibold"><AlertTriangle className="text-red-600" size={18} /> {fixable.length} muestra(s) seleccionada(s) no se pueden almacenar</div>
              <ul className="max-h-40 space-y-0.5 overflow-auto text-sm">
                {fixable.map((r) => <li key={r.row}><span className="font-mono font-semibold">{r.code}</span> <span className="text-slate-500">(extractor {r.source_position || "—"}, fila {r.row})</span>: {r.message}</li>)}
              </ul>
              <Button variant="secondary" disabled={!!busy} onClick={() => { const n = new Set(selection); fixable.forEach((r) => n.delete(r.row)); changeSelection(n, true); }}>Quitar estas {fixable.length} de la selección</Button>
            </div>
          )}

          <div className="grid gap-3 xl:grid-cols-2">
            <section className="card min-w-0 p-3" aria-labelledby="src-title">
              <header className="mb-2 flex flex-wrap items-baseline justify-between gap-2">
                <h3 id="src-title" className="text-sm font-semibold">Rack de origen — Equipo de extracción</h3>
                <span className="text-xs text-slate-500">{layout?.name}{layout && !layout.reliable && " · geometría no estándar"}</span>
              </header>
              {layout && <SourceRackGrid layout={layout} catalog={catalog} selected={selection} onChange={changeSelection} status={status}
                highlightRow={inspect} onInspect={(i) => setInspect(i?.row ?? null)} disabled={busy === "commit"}
                toolbarExtra={<button type="button" aria-pressed={table} onClick={() => setTable(!table)} data-testid="csv-table-toggle" title="Mostrar también la lista de registros"
                  className={cx("inline-flex items-center gap-1 rounded-md border border-slate-300 px-2 py-1 text-xs dark:border-slate-700", table ? "bg-primary text-white" : "hover:bg-slate-100 dark:hover:bg-slate-800")}><LayoutList size={13} />Tabla</button>} />}
              {incidents.length > 0 && (
                <details className="mt-2 rounded-md border border-red-200 bg-red-50/60 p-2 text-sm dark:border-red-900 dark:bg-red-950/30" data-testid="csv-incidents" open={incidents.length <= 5}>
                  <summary className="cursor-pointer font-semibold text-red-800 dark:text-red-300"><AlertTriangle size={14} className="mr-1 inline" />{incidents.length} incidencia(s): registros que no se pueden ubicar en el rack de origen</summary>
                  <ul className="mt-1 max-h-40 space-y-1 overflow-auto">
                    {incidents.map((i) => (
                      <li key={i.row} className="flex items-start gap-2">
                        {i.kind !== "bad_position"
                          ? <input type="checkbox" className="mt-0.5" checked={selection.has(i.row)} onChange={() => toggleOne(i.row)} aria-label={`Elegir el registro de la fila ${i.row}`} title="Elegir este registro (por ejemplo, uno de dos registros con la misma posición)" />
                          : <span className="w-[13px]" />}
                        <span><span className="font-mono font-semibold">{i.code || "—"}</span> <span className="text-slate-500">(extractor {i.source_position || "—"}, fila {i.row})</span>: {i.message}</span>
                      </li>
                    ))}
                  </ul>
                </details>
              )}
            </section>
            <section className="card relative min-w-0 p-3" aria-labelledby="dst-title" data-testid="dest-panel" aria-busy={recalculating}>
              <header className="mb-2 flex flex-wrap items-baseline justify-between gap-2">
                <h3 id="dst-title" className="text-sm font-semibold">Rack de destino — Almacenamiento</h3>
                <span className="text-xs text-slate-500">{sm.rack.display_name}</span>
              </header>
              {recalculating && <div className="absolute right-3 top-9 z-20 inline-flex items-center gap-1 rounded-full bg-white/90 px-2 py-0.5 text-xs text-slate-600 shadow dark:bg-slate-900/90 dark:text-slate-300" data-testid="dest-recalc"><Loader2 size={12} className="animate-spin" /> Recalculando posiciones…</div>}
              <div className={cx("transition-opacity", recalculating && "opacity-50")}>
                {grid ? <RackGrid grid={grid} proposed={proposed} selectedId={inspectedRow?.target_id ?? null}
                  onSelect={(p) => setInspect(proposed[p.id] ? (rows.find((r) => r.target_id === p.id && r.status === "ready")?.row ?? null) : null)} /> : <p className="text-sm text-slate-500">Cargando cuadrícula…</p>}
              </div>
              <div className="mt-2 min-h-[2.25rem] rounded bg-slate-50 p-2 text-sm dark:bg-slate-800/50" data-testid="csv-selection">
                {inspected && inspected.kind !== "no_sample" ? <><b className="font-mono">{inspected.code}</b> · posición {inspected.source_position} en el extractor · n.º {inspected.seq ?? "—"}
                  {inspectedRow ? <> → posición propuesta <b className="font-mono text-primary">{inspectedRow.target}</b> (n.º {inspectedRow.order} del lote)</>
                    : selection.has(inspected.row) ? (status[inspected.row]?.pending ? " · sin capacidad en este rack" : status[inspected.row]?.error ? ` · ${status[inspected.row].error}` : " · calculando…")
                      : inspected.stored ? ` · ya almacenada${inspected.stored_at ? ` en ${inspected.stored_at}` : ""}` : INVALID_KINDS.includes(inspected.kind) ? " · registro inválido" : " · no seleccionada"}</>
                  : <span className="text-slate-500">Pase el cursor sobre una muestra del extractor, o haga clic en una posición propuesta, para ver dónde quedará. La vista previa no modifica el rack.</span>}
              </div>
            </section>
          </div>

          {table && (
            <div className="card max-h-[24rem] overflow-auto" data-testid="csv-rows">
              <table className="min-w-full text-sm">
                <thead className="sticky top-0 bg-slate-50 dark:bg-slate-900"><tr><th className="th w-8"><span className="sr-only">Seleccionar</span></th><th className="th">N.º</th><th className="th">Código de muestra</th><th className="th">Posición extractor</th><th className="th">Posición destino</th><th className="th">Estado</th></tr></thead>
                <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                  {[...catalog].filter((i) => i.kind !== "no_sample").sort((a, b) => (a.seq ?? 1e9) - (b.seq ?? 1e9) || a.row - b.row).map((i) => {
                    const on = selection.has(i.row);
                    const st = status[i.row];
                    const pick = eligible(i) || (on && i.kind !== "bad_position");
                    return (
                      <tr key={i.row} title={i.message || undefined} aria-selected={on} onMouseEnter={() => setInspect(i.row)}
                        className={cx(i.row === inspect && "bg-violet-50 dark:bg-violet-950/30")}>
                        <td className="td">{pick && <input type="checkbox" checked={on} onChange={() => toggleOne(i.row)} aria-label={`Seleccionar ${i.code}`} />}</td>
                        <td className="td tabular-nums">{i.seq ?? "—"}</td>
                        <td className="td font-mono">{i.code}</td>
                        <td className="td font-mono">{i.source_position || "—"}</td>
                        <td className="td font-mono font-semibold text-primary">{on && st?.target ? st.target : "—"}</td>
                        <td className="td">{INVALID_KINDS.includes(i.kind) ? <span className="text-red-700 dark:text-red-400">Inválida</span>
                          : i.stored ? <span className="text-blue-700 dark:text-blue-300">Ya almacenada</span>
                            : !on ? <span className="text-slate-500">No seleccionada</span>
                              : st?.pending ? <span className="text-amber-700 dark:text-amber-300">Sin espacio</span>
                                : st?.error ? <span className="text-red-700 dark:text-red-400">Error</span> : <span className="text-green-700 dark:text-green-400">Seleccionada</span>}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}

          <div className="card flex flex-wrap items-center justify-between gap-3 p-3">
            <span className="text-sm text-slate-600 dark:text-slate-400">
              {!selection.size ? "Seleccione en el rack de origen las muestras que desea almacenar."
                : recalculating ? "Recalculando las posiciones de la selección…"
                  : sm.errors > 0 ? "Resuelva las incidencias de las muestras seleccionadas para poder almacenarlas."
                    : "Se almacenarán las muestras seleccionadas, en el orden del extractor, todas o ninguna. La sesión seguirá abierta."}
            </span>
            <Button className="px-5 py-3 text-base" disabled={!canStore} onClick={store} data-testid="csv-store">
              {busy === "commit" || recalculating ? <Loader2 size={18} className="animate-spin" /> : <CheckCircle2 size={18} />} Almacenar {toStore} muestra{toStore === 1 ? "" : "s"}
            </Button>
          </div>
        </>
      )}
    </div>
  );
}
