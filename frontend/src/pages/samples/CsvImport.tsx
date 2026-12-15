import { AlertTriangle, CheckCircle2, FileSpreadsheet, Loader2, ScanBarcode, Square, Upload } from "lucide-react";
import { useMemo, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { ApiError, upload } from "../../api";
import { Button, ErrorNote, Field } from "../../ui";
import { GridData, ProposedMap, RackGrid } from "./common";

/** Fila de la vista previa: una muestra del archivo, en el orden en que se entregará al motor de almacenamiento. */
export interface CsvRow {
  order: number | null; row: number; code: string; source_position: string; target: string | null; target_id: number | null;
  status: "ready" | "error" | "deferred"; reason: string; message: string;
}
export interface CsvPreview {
  file_name: string; headers: string[]; mapping: { code: string | null; position: string | null }; recognized: boolean;
  needs_mapping: boolean; rows: CsvRow[]; preview_id?: string; csv_order: string;
  summary: {
    total_rows: number; samples: number; no_sample: number; excluded: number; ready: number; errors: number; deferred: number;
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

const CAPACITY = ["rack_full", "sequence_exhausted"];
const Row = ({ k, v, strong }: { k: string; v: any; strong?: boolean }) => (
  <><dt className="text-slate-500">{k}</dt><dd className={strong ? "font-semibold" : ""}>{v ?? "—"}</dd></>
);

/**
 * Modalidad «Importar desde CSV» de una sesión de almacenamiento (1.8.0): escaneo masivo virtual.
 * Seleccionar archivo → revisar las posiciones propuestas → almacenar el lote completo. El servidor ordena las
 * muestras por columnas del extractor y decide las posiciones con el mismo motor del escaneo individual; aquí solo
 * se muestra el plan. Nada se da por almacenado hasta que el servidor confirma la transacción.
 */
export default function CsvImport({ sessionId, grid, pending, onBusy, onStored, onScan, onFinish }: {
  sessionId: number; grid?: GridData; pending: number; onBusy: (busy: boolean) => void;
  onStored: (session: any) => void; onScan: () => void; onFinish: () => void;
}) {
  const fileRef = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File | null>(null);
  const [mapping, setMapping] = useState<{ code: string; position: string }>({ code: "", position: "" });
  const [opts, setOpts] = useState<{ excluded: number[]; limit: number | null }>({ excluded: [], limit: null });
  const [preview, setPreview] = useState<CsvPreview | null>(null);
  const [result, setResult] = useState<CsvResult | null>(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusyState] = useState<"" | "preview" | "commit">("");
  const [selected, setSelected] = useState<number | null>(null); // id de la posición propuesta destacada
  const key = useRef(""); // clave de idempotencia del lote: la misma en los reintentos de una misma vista previa
  const setBusy = (b: "" | "preview" | "commit") => { setBusyState(b); onBusy(b === "commit"); };

  const form = (f: File, map: { code: string; position: string }, o: { excluded: number[]; limit: number | null }) => {
    const fd = new FormData();
    fd.append("file", f);
    if (map.code || map.position) fd.append("mapping", JSON.stringify(map));
    if (o.excluded.length) fd.append("excluded", JSON.stringify(o.excluded));
    if (o.limit) fd.append("limit", String(o.limit));
    return fd;
  };

  const runPreview = async (f: File, map = mapping, o = opts) => {
    setBusy("preview"); setError(""); setSelected(null);
    try {
      const p = await upload<CsvPreview>(`/samples/sessions/${sessionId}/csv-preview/`, form(f, map, o));
      setPreview(p); setOpts(o); setMapping({ code: p.mapping.code ?? "", position: p.mapping.position ?? "" });
      key.current = crypto.randomUUID();
    } catch (e) { setPreview(null); setError((e as Error).message || "No fue posible leer el archivo."); }
    finally { setBusy(""); }
  };

  const choose = (f: File | null) => {
    setFile(f); setPreview(null); setResult(null); setNotice(""); setError("");
    const clean = { excluded: [], limit: null };
    setOpts(clean); setMapping({ code: "", position: "" });
    if (f) runPreview(f, { code: "", position: "" }, clean);
  };

  const store = async () => {
    if (!file || !preview?.preview_id) return;
    setBusy("commit"); setError(""); setNotice("");
    try {
      const fd = form(file, mapping, opts);
      fd.append("preview_id", preview.preview_id);
      fd.append("idempotency_key", key.current);
      const r = await upload<{ result: CsvResult; session: any }>(`/samples/sessions/${sessionId}/csv-commit/`, fd);
      setResult(r.result); setPreview(null); onStored(r.session);  // éxito solo con la confirmación del servidor
    } catch (e) {
      if (e instanceof ApiError && e.data?.reason === "preview_stale") {
        setNotice("El rack cambió después de generar la vista previa. Se recalcularon las posiciones: revíselas antes de almacenar.");
        setBusy("");
        await runPreview(file);
        return;
      }
      setError(e instanceof ApiError ? e.message : "No se pudo confirmar con el servidor. No se muestra el lote como almacenado; "
        + "puede reintentar sin riesgo de duplicarlo.");
    } finally { setBusy(""); }
  };

  const proposed = useMemo<ProposedMap>(() => {
    const m: ProposedMap = {};
    for (const r of preview?.rows ?? []) if (r.status === "ready" && r.target_id && r.order) m[r.target_id] = { order: r.order, code: r.code, source: r.source_position };
    return m;
  }, [preview]);

  // ---------------------------------------------------------------- resultado (después de la confirmación del servidor)
  if (result) {
    return (
      <div className="card space-y-3 border-2 border-green-300 p-4 dark:border-green-800" data-testid="csv-result">
        <div className="flex items-center gap-2 text-lg font-semibold"><CheckCircle2 className="text-green-600" size={22} /> Importación completada</div>
        <dl className="grid grid-cols-[minmax(0,12rem)_1fr] gap-y-1 text-sm">
          <Row k="Archivo" v={result.file_name} />
          <Row k="Registros leídos" v={result.total_rows} />
          <Row k="Muestras almacenadas" v={result.stored} strong />
          <Row k="Registros sin muestra" v={result.no_sample} />
          {!!result.excluded && <Row k="Registros excluidos" v={result.excluded} />}
          {!!result.deferred && <Row k="Pendientes para otro rack" v={result.deferred} />}
          <Row k="Errores" v={result.errors} />
          <Row k="Rack" v={result.rack.display_name} />
          <Row k="Primera posición" v={<span className="font-mono">{result.first_position}</span>} />
          <Row k="Última posición" v={<span className="font-mono">{result.last_position}</span>} />
          <Row k="Próxima posición" v={<span className="font-mono">{result.next_position ?? "— (rack completo)"}</span>} />
        </dl>
        {!!result.deferred && <p className="text-sm text-slate-600 dark:text-slate-400">Para las {result.deferred} muestras pendientes, finalice esta sesión, elija otro rack y cargue el mismo archivo: las ya almacenadas se excluyen con un clic.</p>}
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
  const rows = preview?.rows ?? [];
  const errors = rows.filter((r) => r.status === "error");
  const fixable = errors.filter((r) => !CAPACITY.includes(r.reason));
  const selectedRow = rows.find((r) => r.target_id === selected && r.status === "ready");
  const canStore = !!preview?.preview_id && !!sm && sm.ready > 0 && sm.errors === 0 && !pending && !busy;

  return (
    <div className="space-y-3" data-testid="csv-import">
      <div className="card space-y-3 p-3">
        <div className="flex flex-wrap items-center gap-3">
          <FileSpreadsheet className="text-primary" size={28} aria-hidden />
          <input ref={fileRef} type="file" accept=".csv,text/csv" className="hidden" data-testid="csv-file" aria-label="Archivo CSV del extractor"
            onChange={(e) => { choose(e.target.files?.[0] ?? null); e.target.value = ""; }} />
          <Button onClick={() => fileRef.current?.click()} disabled={!!busy}><Upload size={15} /> {file ? "Elegir otro archivo" : "Seleccionar archivo CSV"}</Button>
          <span className="min-w-0 flex-1 truncate text-sm">{file ? <b>{file.name}</b> : <span className="text-slate-500">Cargue el CSV exportado por el equipo de extracción. Las muestras se ordenan por columnas del extractor (A1, B1 … H1, A2 …) y se ubican según el orden de llenado de este rack.</span>}</span>
          {busy === "preview" && <span className="inline-flex items-center gap-1 text-xs text-slate-500"><Loader2 size={13} className="animate-spin" /> Calculando posiciones…</span>}
        </div>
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
            <Button variant="secondary" disabled={!mapping.code || !mapping.position || !!busy} onClick={() => file && runPreview(file, mapping, { excluded: [], limit: null })}>Generar vista previa</Button>
          </div>
        )}
      </div>

      {preview && sm && !preview.needs_mapping && (
        <>
          <div className="card grid gap-4 p-3 lg:grid-cols-2" data-testid="csv-summary">
            <dl className="grid grid-cols-[minmax(0,12rem)_1fr] gap-y-1 text-sm">
              <Row k="Archivo" v={preview.file_name} strong />
              <Row k="Registros leídos" v={sm.total_rows} />
              <Row k="Muestras detectadas" v={sm.samples} strong />
              <Row k="Registros sin muestra" v={sm.no_sample} />
              {!!sm.excluded && <Row k="Registros excluidos" v={sm.excluded} />}
              {!!sm.deferred && <Row k="Pendientes para otro rack" v={sm.deferred} />}
            </dl>
            <dl className="grid grid-cols-[minmax(0,12rem)_1fr] gap-y-1 text-sm">
              <Row k="Rack" v={sm.rack.display_name} strong />
              <Row k="Posiciones disponibles" v={sm.usable_positions === sm.available ? sm.available : `${sm.usable_positions} utilizables de ${sm.available} libres`} />
              <Row k="Próxima posición" v={<span className="font-mono font-semibold text-primary">{sm.next_position ?? "—"}{sm.manual_target ? " (elegida manualmente)" : ""}</span>} />
              <Row k="Orden de lectura CSV" v="Por columnas del extractor" />
              <Row k="Orden de llenado del rack" v={`${sm.fill_order_label} · ${sm.fill_mode_label}`} />
              {sm.ready > 0 && <Row k="Posiciones propuestas" v={<span className="font-mono">{sm.first_position} → {sm.last_position}</span>} />}
            </dl>
          </div>

          {sm.missing_positions > 0 && (
            <div className="card space-y-2 border-2 border-orange-300 p-3 dark:border-orange-800" data-testid="csv-capacity">
              <div className="flex items-center gap-2 font-semibold"><AlertTriangle className="text-orange-600" size={18} /> El rack no tiene capacidad para el lote completo</div>
              <dl className="grid max-w-sm grid-cols-[minmax(0,12rem)_1fr] gap-y-1 text-sm">
                <Row k="Muestras detectadas" v={sm.samples} /><Row k="Posiciones utilizables" v={sm.usable_positions} /><Row k="Posiciones faltantes" v={sm.missing_positions} strong />
              </dl>
              <p className="text-sm text-slate-600 dark:text-slate-400">No se almacenó nada. No se crean racks ni se reparten muestras entre racks sin que usted lo decida.</p>
              <div className="flex flex-wrap gap-2">
                <Button variant="secondary" onClick={onFinish}>Finalizar y elegir o crear otro rack</Button>
                {sm.suggested_limit && <Button variant="secondary" disabled={!!busy} onClick={() => file && runPreview(file, mapping, { ...opts, limit: sm.suggested_limit })}>Almacenar aquí solo las primeras {sm.suggested_limit} y dejar {sm.missing_positions} para otro rack</Button>}
              </div>
            </div>
          )}
          {fixable.length > 0 && (
            <div className="card space-y-2 border-2 border-red-300 p-3 dark:border-red-800" data-testid="csv-errors">
              <div className="flex items-center gap-2 font-semibold"><AlertTriangle className="text-red-600" size={18} /> {fixable.length} registro(s) no se pueden almacenar</div>
              <ul className="max-h-40 space-y-0.5 overflow-auto text-sm">
                {fixable.map((r) => <li key={r.row}><span className="font-mono font-semibold">{r.code}</span> <span className="text-slate-500">(extractor {r.source_position || "—"}, fila {r.row})</span>: {r.message}</li>)}
              </ul>
              <Button variant="secondary" disabled={!!busy} onClick={() => file && runPreview(file, mapping, { ...opts, excluded: [...opts.excluded, ...fixable.map((r) => r.row)] })}>Excluir estos {fixable.length} registro(s) y revisar de nuevo</Button>
            </div>
          )}

          <div className="grid gap-3 xl:grid-cols-[minmax(0,26rem)_minmax(0,1fr)]">
            <div className="card max-h-[32rem] overflow-auto" data-testid="csv-rows">
              <table className="min-w-full text-sm">
                <thead className="sticky top-0 bg-slate-50 dark:bg-slate-900"><tr><th className="th">Orden</th><th className="th">Código de muestra</th><th className="th">Posición extractor</th><th className="th">Posición destino</th><th className="th">Estado</th></tr></thead>
                <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                  {rows.map((r) => (
                    <tr key={r.row} title={r.message || undefined} aria-selected={!!r.target_id && r.target_id === selected}
                      onClick={() => r.status === "ready" && setSelected(r.target_id === selected ? null : r.target_id)}
                      className={`${r.status === "ready" ? "cursor-pointer hover:bg-slate-50 dark:hover:bg-slate-800/50" : ""} ${r.target_id && r.target_id === selected ? "bg-green-50 dark:bg-green-950/40" : ""}`}>
                      <td className="td">{r.order ?? "—"}</td>
                      <td className="td font-mono">{r.code}</td>
                      <td className="td font-mono">{r.source_position || "—"}</td>
                      <td className="td font-mono font-semibold text-primary">{r.target ?? "—"}</td>
                      <td className="td">{r.status === "ready" ? <span className="text-green-700 dark:text-green-400">Lista</span> : r.status === "deferred" ? <span className="text-slate-500">Otro rack</span> : <span className="text-red-700 dark:text-red-400">{CAPACITY.includes(r.reason) ? "Sin espacio" : "Error"}</span>}</td>
                    </tr>
                  ))}
                  {!rows.length && <tr><td colSpan={5} className="td py-6 text-center text-slate-500">El archivo no contiene muestras para almacenar.</td></tr>}
                </tbody>
              </table>
            </div>
            <div className="card p-3">
              {grid ? <RackGrid grid={grid} proposed={proposed} selectedId={selected}
                onSelect={(p) => setSelected(proposed[p.id] ? (p.id === selected ? null : p.id) : null)} /> : <p className="text-sm text-slate-500">Cargando cuadrícula…</p>}
              <div className="mt-2 min-h-[2.25rem] rounded bg-slate-50 p-2 text-sm dark:bg-slate-800/50" data-testid="csv-selection">
                {selectedRow ? <>Posición <b className="font-mono">{selectedRow.target}</b> ← <b className="font-mono">{selectedRow.code}</b> · n.º {selectedRow.order} del lote · posición {selectedRow.source_position} en el extractor</>
                  : <span className="text-slate-500">Seleccione una fila o una posición propuesta para ver dónde quedará cada muestra. La vista previa no modifica el rack.</span>}
              </div>
            </div>
          </div>

          <div className="card flex flex-wrap items-center justify-between gap-3 p-3">
            <span className="text-sm text-slate-600 dark:text-slate-400">{sm.errors > 0 ? "Resuelva los registros indicados para poder almacenar el lote completo." : "Se almacenará el lote completo o nada. La sesión seguirá abierta."}</span>
            <Button className="px-5 py-3 text-base" disabled={!canStore} onClick={store} data-testid="csv-store">
              {busy === "commit" ? <Loader2 size={18} className="animate-spin" /> : <CheckCircle2 size={18} />} Almacenar {sm.ready} muestra{sm.ready === 1 ? "" : "s"}
            </Button>
          </div>
        </>
      )}
    </div>
  );
}
