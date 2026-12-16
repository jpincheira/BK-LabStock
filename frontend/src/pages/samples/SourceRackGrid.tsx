import { AlertTriangle, Archive, BoxSelect, Check, CheckCheck, Clock, Grid3x3, Paintbrush, Rows3, SquareDashed, ToggleLeft, X } from "lucide-react";
import { KeyboardEvent, PointerEvent as RPointerEvent, ReactNode, useCallback, useEffect, useMemo, useRef, useState } from "react";

const cx = (...c: (string | false | undefined | null)[]) => c.filter(Boolean).join(" ");

/** Registro del CSV tal como lo entrega el catálogo del servidor (1.9.0). `row` (fila del archivo) es su identidad estable. */
export interface CatalogItem {
  row: number; code: string; source_position: string; r: number | null; c: number | null;
  kind: "sample" | "no_sample" | "bad_position" | "duplicate_position" | "duplicate_code";
  message: string; seq: number | null; stored: boolean; stored_at: string | null;
}
export interface SourceLayout { rows: number; cols: number; row_labels: string[]; col_labels: string[]; reliable: boolean; name: string }
/** Estado de una muestra SELECCIONADA según la última vista previa del servidor. */
export interface RowStatus { target?: string | null; target_id?: number | null; order?: number | null; pending?: boolean; error?: string }

export type CellState = "selected" | "available" | "empty" | "no_sample" | "invalid" | "stored" | "pending" | "error";
type Mode = "paint" | "rect";
type View = "compact" | "codes";

/** Solo las muestras con posición válida, sin duplicados y que no estén ya almacenadas se pueden seleccionar en el rack. */
export const eligible = (i: CatalogItem | undefined) => !!i && i.kind === "sample" && !i.stored;
export const INVALID_KINDS = ["bad_position", "duplicate_position", "duplicate_code"];

export function cellState(item: CatalogItem | undefined, selected: boolean, st?: RowStatus): CellState {
  if (!item) return "empty";
  if (item.kind === "no_sample") return "no_sample";
  if (selected && st?.error) return "error";
  if (selected && st?.pending) return "pending";
  if (selected) return "selected";
  if (INVALID_KINDS.includes(item.kind)) return "invalid";
  if (item.stored) return "stored";
  return "available";
}

export const SOURCE_CLS: Record<CellState, string> = {
  selected: "bg-green-600 text-white border-green-700 dark:bg-green-500 dark:border-green-300 dark:text-green-950",
  available: "bg-slate-100 text-slate-600 border-slate-300 hover:bg-slate-200 dark:bg-slate-800 dark:text-slate-300 dark:border-slate-600 dark:hover:bg-slate-700",
  empty: "border-dashed border-slate-200 bg-transparent text-transparent dark:border-slate-700/70",
  no_sample: "border-dashed border-slate-300 bg-transparent text-slate-300 dark:border-slate-600 dark:text-slate-600",
  invalid: "bg-red-50 text-red-700 border-red-500 dark:bg-red-950/60 dark:text-red-300 dark:border-red-500",
  stored: "bg-blue-100 text-blue-800 border-blue-500 dark:bg-blue-950/70 dark:text-blue-200 dark:border-blue-400",
  pending: "bg-amber-100 text-amber-900 border-amber-500 border-2 dark:bg-amber-900/50 dark:text-amber-100 dark:border-amber-400",
  error: "bg-red-600 text-white border-red-700 dark:bg-red-500 dark:border-red-300",
};
const STATE_TEXT: Record<CellState, string> = {
  selected: "seleccionada", available: "no seleccionada", empty: "posición vacía", no_sample: "registro sin muestra",
  invalid: "registro inválido", stored: "ya almacenada", pending: "seleccionada · pendiente por falta de capacidad", error: "seleccionada · con error",
};

const MARK: Partial<Record<CellState, ReactNode>> = {
  selected: <Check size={9} strokeWidth={3.5} aria-hidden />, invalid: <AlertTriangle size={9} strokeWidth={3} aria-hidden />,
  stored: <Archive size={9} strokeWidth={3} aria-hidden />, pending: <Clock size={9} strokeWidth={3} aria-hidden />, error: <X size={9} strokeWidth={3.5} aria-hidden />,
};

export function SourceLegend() {
  const item = (s: CellState, text: string) => (
    <span className="inline-flex items-center gap-1.5"><span className={cx("inline-flex h-4 w-4 items-center justify-center rounded-full border", SOURCE_CLS[s])}>{MARK[s]}</span>{text}</span>
  );
  return (
    <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-slate-600 dark:text-slate-400" data-testid="source-legend">
      {item("selected", "Seleccionada")}{item("available", "No seleccionada")}{item("stored", "Ya almacenada")}
      {item("invalid", "Inválida")}{item("pending", "Sin capacidad")}{item("no_sample", "Sin muestra / vacía")}
      <span className="inline-flex items-center gap-1.5"><span className="inline-flex h-4 w-4 rounded-full border border-slate-300 ring-2 ring-sky-400 dark:border-slate-600" />Arrastre en curso</span>
    </div>
  );
}

interface Drag { kind: Mode; add: boolean; start: [number, number]; cur: [number, number]; visited: Set<number>; base: Set<number>; pointerId: number }

/**
 * Rack de ORIGEN (equipo de extracción, 1.9.0): las muestras del CSV en sus posiciones originales (A1, B1 …),
 * seleccionables solo con el mouse, sin digitar rangos ni usar Ctrl/Shift:
 * - clic: agrega o quita una muestra (no borra la selección anterior);
 * - arrastre por recorrido: agrega (o quita, si comenzó sobre una seleccionada) cada posición recorrida, una sola vez;
 * - arrastre rectangular: agrega o quita el bloque entre la posición inicial y la actual (A1 → D3);
 * - clic en una fila o columna: la selecciona completa, o la deselecciona si ya lo estaba.
 * El orden de los clics NO es el orden de almacenamiento: el servidor siempre procesa en el orden del extractor.
 * Durante el gesto solo cambia la vista; `onChange(…, true)` se emite al soltar (o con cada acción de la barra).
 */
export default function SourceRackGrid({ layout, catalog, selected, onChange, status = {}, highlightRow, onInspect, toolbarExtra, disabled }: {
  layout: SourceLayout; catalog: CatalogItem[]; selected: Set<number>; onChange: (next: Set<number>, final: boolean) => void;
  status?: Record<number, RowStatus>; highlightRow?: number | null; onInspect?: (item: CatalogItem | null) => void; toolbarExtra?: ReactNode; disabled?: boolean;
}) {
  const [mode, setModeState] = useState<Mode>(() => (localStorage.getItem("labstock:csv-select-mode") as Mode) === "rect" ? "rect" : "paint");
  const [view, setViewState] = useState<View>(() => (localStorage.getItem("labstock:csv-source-view") as View) === "codes" ? "codes" : "compact");
  const setMode = (m: Mode) => { setModeState(m); localStorage.setItem("labstock:csv-select-mode", m); };
  const setView = (v: View) => { setViewState(v); localStorage.setItem("labstock:csv-source-view", v); };
  const [live, setLive] = useState<{ sel: Set<number>; touched: Set<number> } | null>(null);
  const [hover, setHover] = useState<CatalogItem | null>(null);
  const [focus, setFocus] = useState<[number, number]>([0, 0]);
  const drag = useRef<Drag | null>(null);
  const root = useRef<HTMLDivElement>(null);

  const { R, C } = { R: layout.rows, C: layout.cols };
  // Posición → registro. Una coordenada repetida se representa con el primero; todos aparecen en «incidencias».
  const at = useMemo(() => {
    const m = new Map<string, CatalogItem>();
    for (const i of catalog) if (i.r !== null && i.c !== null && i.r < R && i.c < C && !m.has(`${i.r},${i.c}`)) m.set(`${i.r},${i.c}`, i);
    return m;
  }, [catalog, R, C]);
  const pool = useMemo(() => catalog.filter(eligible), [catalog]);
  const shown = live?.sel ?? selected;
  const touched = live?.touched;

  const compute = (d: Drag): { sel: Set<number>; touched: Set<number> } => {
    let hit: Set<number>;
    if (d.kind === "paint") hit = d.visited;
    else {
      const [r0, r1] = [Math.min(d.start[0], d.cur[0]), Math.max(d.start[0], d.cur[0])];
      const [c0, c1] = [Math.min(d.start[1], d.cur[1]), Math.max(d.start[1], d.cur[1])];
      hit = new Set(pool.filter((i) => i.r! >= r0 && i.r! <= r1 && i.c! >= c0 && i.c! <= c1).map((i) => i.row));
    }
    const sel = new Set(d.base);
    hit.forEach((row) => (d.add ? sel.add(row) : sel.delete(row)));
    return { sel, touched: hit };
  };

  const end = useCallback((commit: boolean) => {
    const d = drag.current;
    if (!d) return;
    drag.current = null;
    const result = compute(d).sel;
    setLive(null);
    if (commit) onChange(result, true);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [onChange, pool]);

  // Fin o cancelación del gesto en cualquier parte de la ventana (también fuera del rack).
  useEffect(() => {
    if (!live) return;
    const up = () => end(true);
    const cancel = () => end(false);
    const key = (e: globalThis.KeyboardEvent) => { if (e.key === "Escape") end(false); };
    const move = (e: PointerEvent) => { // táctil o lápiz: el puntero queda capturado, se busca la celda bajo el dedo
      if (e.pointerType === "mouse" || !drag.current) return;
      const el = document.elementFromPoint?.(e.clientX, e.clientY)?.closest?.("[data-rc]") as HTMLElement | null;
      if (el) over(el.dataset.rc!);
    };
    window.addEventListener("pointerup", up);
    window.addEventListener("pointercancel", cancel);
    window.addEventListener("blur", cancel);
    window.addEventListener("keydown", key);
    window.addEventListener("pointermove", move);
    return () => {
      window.removeEventListener("pointerup", up); window.removeEventListener("pointercancel", cancel);
      window.removeEventListener("blur", cancel); window.removeEventListener("keydown", key); window.removeEventListener("pointermove", move);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [!!live, end]);

  const over = (rc: string) => {
    const d = drag.current;
    if (!d) return;
    const [r, c] = rc.split(",").map(Number);
    if (d.cur[0] === r && d.cur[1] === c && d.kind === "rect") return;
    d.cur = [r, c];
    const item = at.get(rc);
    if (d.kind === "paint" && eligible(item)) d.visited.add(item!.row); // un conjunto: pasar de nuevo no alterna el estado
    setLive(compute(d));
  };

  const down = (e: RPointerEvent<HTMLElement>, r: number, c: number) => {
    if (disabled || e.button !== 0) return;
    e.preventDefault(); // sin selección de texto ni arrastre nativo
    const item = at.get(`${r},${c}`);
    // El modo (agregar o quitar) se fija al comenzar y se mantiene hasta soltar el botón.
    const add = !(eligible(item) && selected.has(item!.row));
    const d: Drag = { kind: mode, add, start: [r, c], cur: [r, c], visited: new Set(), base: new Set(selected), pointerId: e.pointerId };
    if (eligible(item)) d.visited.add(item!.row);
    drag.current = d;
    setFocus([r, c]);
    if (e.pointerType !== "mouse") (e.currentTarget as HTMLElement).releasePointerCapture?.(e.pointerId);
    setLive(compute(d));
  };

  const toggleRows = (rows: number[]) => {
    if (disabled || !rows.length) return;
    const next = new Set(selected);
    const all = rows.every((r) => next.has(r));
    rows.forEach((r) => (all ? next.delete(r) : next.add(r)));
    onChange(next, true);
  };
  const lineRows = (axis: "r" | "c", n: number) => pool.filter((i) => i[axis] === n).map((i) => i.row);

  const keyNav = (e: KeyboardEvent<HTMLDivElement>) => {
    const [r, c] = focus;
    const moves: Record<string, [number, number]> = { ArrowUp: [r - 1, c], ArrowDown: [r + 1, c], ArrowLeft: [r, c - 1], ArrowRight: [r, c + 1], Home: [r, 0], End: [r, C - 1] };
    if (moves[e.key]) {
      e.preventDefault();
      const [nr, nc] = [Math.max(0, Math.min(R - 1, moves[e.key][0])), Math.max(0, Math.min(C - 1, moves[e.key][1]))];
      setFocus([nr, nc]);
      (root.current?.querySelector(`[data-rc="${nr},${nc}"]`) as HTMLElement | null)?.focus();
    } else if (e.key === " " || e.key === "Enter") {
      e.preventDefault();
      const item = at.get(`${r},${c}`);
      if (eligible(item)) toggleRows([item!.row]);
    }
  };

  const small = C > 12 || R > 8;
  const size = view === "codes" ? (small ? 34 : 50) : small ? 20 : 30;
  const cellW = view === "codes" ? Math.round(size * 1.5) : size;
  const tip = (i: CatalogItem | undefined, label: string, st: CellState) => {
    if (!i) return `${label} · posición vacía`;
    if (i.kind === "no_sample") return `${label} · registro sin muestra (fila ${i.row} del CSV)`;
    const s = status[i.row];
    return [`${i.source_position} · ${i.code}`, i.seq ? `n.º de orden ${i.seq}` : "", STATE_TEXT[st],
      i.stored && i.stored_at ? `almacenada en ${i.stored_at}` : "", s?.target && st === "selected" ? `destino propuesto ${s.target}` : "",
      s?.error || (INVALID_KINDS.includes(i.kind) ? i.message : "")].filter(Boolean).join(" · ");
  };

  const btn = "inline-flex items-center gap-1 rounded px-2 py-1 text-xs hover:bg-slate-100 disabled:opacity-50 dark:hover:bg-slate-800";
  return (
    <div data-testid="source-rack">
      <div className="mb-2 flex flex-wrap items-center gap-1.5" role="toolbar" aria-label="Selección de muestras">
        <button type="button" className={btn} disabled={disabled} onClick={() => onChange(new Set([...selected, ...pool.map((i) => i.row)]), true)} title="Seleccionar todas las muestras disponibles"><CheckCheck size={14} />Todas</button>
        <button type="button" className={btn} disabled={disabled} onClick={() => onChange(new Set(), true)} title="Quitar todas las muestras de la selección"><SquareDashed size={14} />Ninguna</button>
        <button type="button" className={btn} disabled={disabled} onClick={() => onChange(new Set(pool.filter((i) => !selected.has(i.row)).map((i) => i.row)), true)} title="Invertir la selección"><ToggleLeft size={14} />Invertir</button>
        <span className="mx-1 h-5 w-px bg-slate-200 dark:bg-slate-700" aria-hidden />
        <div className="inline-flex rounded-md border border-slate-300 dark:border-slate-700" role="group" aria-label="Modalidad de selección">
          {([["paint", "Recorrido", Paintbrush, "Arrastre sobre las muestras para agregarlas (o quitarlas, si comienza sobre una seleccionada)"],
            ["rect", "Rectángulo", BoxSelect, "Arrastre en diagonal para seleccionar un bloque rectangular (p. ej. de A1 a D3)"]] as const).map(([k, l, I, t]) => (
            <button key={k} type="button" aria-pressed={mode === k} title={t} onClick={() => setMode(k)} data-testid={`select-mode-${k}`}
              className={cx("inline-flex items-center gap-1 px-2 py-1 text-xs", mode === k ? "bg-primary text-white" : "hover:bg-slate-100 dark:hover:bg-slate-800")}><I size={13} />{l}</button>
          ))}
        </div>
        <div className="inline-flex rounded-md border border-slate-300 dark:border-slate-700" role="group" aria-label="Vista del rack de origen">
          {([["compact", "Compacta", Grid3x3], ["codes", "Códigos", Rows3]] as const).map(([k, l, I]) => (
            <button key={k} type="button" aria-pressed={view === k} onClick={() => setView(k)} title={k === "codes" ? "Mostrar el código de cada muestra" : "Vista compacta con el número de orden"}
              className={cx("inline-flex items-center gap-1 px-2 py-1 text-xs", view === k ? "bg-primary text-white" : "hover:bg-slate-100 dark:hover:bg-slate-800")}><I size={13} />{l}</button>
          ))}
        </div>
        {toolbarExtra}
        <span className="ml-auto rounded-full bg-green-100 px-2 py-0.5 text-xs font-semibold text-green-800 dark:bg-green-950 dark:text-green-300" data-testid="source-count" aria-live="polite">
          {shown.size} seleccionada{shown.size === 1 ? "" : "s"} de {pool.length} disponible{pool.length === 1 ? "" : "s"}
        </span>
      </div>
      <div className="overflow-auto rounded border border-slate-200 bg-white p-2 dark:border-slate-800 dark:bg-slate-950">
        <div ref={root} role="grid" aria-label={`Rack de origen: ${layout.name}`} aria-multiselectable onKeyDown={keyNav}
          className={cx("inline-grid select-none gap-1 p-1", disabled && "pointer-events-none opacity-60")} style={{ gridTemplateColumns: `auto repeat(${C}, ${cellW}px)`, touchAction: "none" }}
          onDragStart={(e) => e.preventDefault()} onContextMenu={(e) => live && e.preventDefault()} data-testid="source-grid">
          <div role="row" className="contents">
            <div />
            {layout.col_labels.map((l, c) => (
              <button key={l} type="button" role="columnheader" onClick={() => toggleRows(lineRows("c", c))} data-col={l} tabIndex={-1}
                title={`Columna ${l}: seleccionar o quitar todas sus muestras disponibles`}
                className="rounded text-center text-[11px] font-semibold text-slate-500 hover:bg-primary/10 hover:text-primary">{l}</button>
            ))}
          </div>
          {layout.row_labels.map((rl, r) => (
            <div key={rl} role="row" className="contents">
              <button type="button" role="rowheader" onClick={() => toggleRows(lineRows("r", r))} data-rowlabel={rl} tabIndex={-1}
                title={`Fila ${rl}: seleccionar o quitar todas sus muestras disponibles`}
                className="flex items-center justify-end rounded pr-1 text-[11px] font-semibold text-slate-500 hover:bg-primary/10 hover:text-primary">{rl}</button>
              {layout.col_labels.map((cl, c) => {
                const item = at.get(`${r},${c}`);
                const isSel = !!item && shown.has(item.row);
                const st = cellState(item, isSel, item ? status[item.row] : undefined);
                const label = `${rl}${cl}`;
                const focused = focus[0] === r && focus[1] === c;
                return (
                  <div key={cl} role="gridcell" data-rc={`${r},${c}`} data-src={label} data-state={st} data-row={item?.row}
                    aria-selected={eligible(item) || isSel ? isSel : undefined} aria-disabled={!eligible(item) || undefined}
                    aria-label={tip(item, label, st)} title={tip(item, label, st)} tabIndex={focused ? 0 : -1}
                    data-drag={touched && item && touched.has(item.row) ? "1" : undefined}
                    onPointerDown={(e) => down(e, r, c)} onPointerOver={() => over(`${r},${c}`)}
                    onPointerEnter={() => { setHover(item ?? null); onInspect?.(item ?? null); }} onPointerLeave={() => { setHover(null); onInspect?.(null); }}
                    style={{ width: cellW, height: size, fontSize: Math.max(8, Math.round(size / (view === "codes" ? 4.6 : 2.6))) }}
                    className={cx("relative flex cursor-pointer flex-col items-center justify-center rounded-full border leading-none outline-none transition-colors duration-75",
                      view === "codes" && "rounded-md", SOURCE_CLS[st], !eligible(item) && !isSel && "cursor-default",
                      touched && item && touched.has(item.row) && "ring-2 ring-sky-400 ring-offset-1 dark:ring-offset-slate-950",
                      highlightRow != null && item?.row === highlightRow && "z-10 ring-[3px] ring-violet-500 ring-offset-1 dark:ring-offset-slate-950",
                      "focus-visible:ring-2 focus-visible:ring-primary")}>
                    {item && item.kind !== "no_sample" && (view === "codes"
                      ? <><span className="max-w-full overflow-hidden truncate px-0.5 font-mono font-semibold">{item.code}</span><span className="text-[8px] opacity-75">{item.seq ?? "—"}</span></>
                      : <span className="font-semibold tabular-nums">{item.seq ?? "!"}</span>)}
                    {item?.kind === "no_sample" && <span aria-hidden>–</span>}
                    {MARK[st] && <span className={cx("absolute -right-1 -top-1 flex h-3 w-3 items-center justify-center rounded-full ring-1 ring-white dark:ring-slate-950",
                      st === "selected" ? "bg-white text-green-700 dark:bg-green-950 dark:text-green-300" : st === "stored" ? "bg-blue-600 text-white" : st === "pending" ? "bg-amber-500 text-white" : "bg-red-600 text-white",
                      size < 24 && "h-2 w-2")}>{size >= 24 && MARK[st]}</span>}
                  </div>
                );
              })}
            </div>
          ))}
        </div>
      </div>
      <div className="mt-1 min-h-[1.25rem] text-xs text-slate-600 dark:text-slate-400" aria-live="polite" data-testid="source-hover">{hover ? tip(hover, hover.source_position, cellState(hover, shown.has(hover.row), status[hover.row])) : ""}</div>
      <SourceLegend />
    </div>
  );
}
