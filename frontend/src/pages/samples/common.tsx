import { useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, ArrowRight, CircleDot, Grid3x3, LayoutList, Lock, MapPin, Minus, Plus, Rows3, X } from "lucide-react";
import { ReactNode, useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { api, fmtDate, fmtDateTime } from "../../api";
import { useAuth } from "../../auth";
import { Button, ErrorNote, Field, Modal, StateBadge, useToast } from "../../ui";
import { fillLabel } from "./geometry";

const cx = (...c: (string | false | undefined | null)[]) => c.filter(Boolean).join(" ");

// ------------------------------------------------------------------ datos comunes

export interface SamplesOptions {
  sections: { id: number; code: string; name: string }[];
  all_sections: { id: number; code: string; name: string }[];
  sample_types: { id: number; name: string; temp_min: string | null; temp_max: string | null }[];
  container_types: { id: number; name: string; volume_ml: string | null }[];
  templates: { id: number; name: string; rows: number; cols: number; capacity: number; container_type: number | null }[];
  equipment: { id: number; code: string; name: string; temperature: string; status: string; section: number | null; location: string }[];
  compartments: { id: number; equipment: number; name: string; code: string; path: string; temperature: string }[];
  policies: { id: number; name: string; days: number | null }[];
  nodes: { id: number; name: string; kind: string; kind_label: string; parent: number | null }[];
  rack_states: [string, string][]; fill_modes: [string, string][]; equipment_types: [string, string][];
  equipment_statuses: [string, string][]; compartment_kinds: [string, string][]; node_kinds: [string, string][];
  sample_statuses: [string, string][]; event_actions: [string, string][];
  today: string; config: { default_fill_mode: string; sound: boolean; discard_warn_days: number; repeat_window_seconds: number };
}

export function useSamplesOptions() {
  const q = useQuery({ queryKey: ["samples-options"], queryFn: () => api<SamplesOptions>("/samples/options/"), staleTime: 30_000 });
  return q.data;
}

export function useInvalidateSamples() {
  const qc = useQueryClient();
  return () => qc.invalidateQueries({ predicate: (q) => String(q.queryKey[0]).startsWith("samples") });
}

export const SAMPLE_STATUS_BADGE: Record<string, string> = { stored: "approved", registered: "pending", withdrawn: "warning", discarded: "rejected" };
export const SampleStatus = ({ s }: { s: { status: string; status_label: string } }) => <StateBadge state={SAMPLE_STATUS_BADGE[s.status] ?? "inactive"} label={s.status_label} />;
export const RACK_STATUS_BADGE: Record<string, string> = { empty: "inactive", partial: "available", full: "low", closed: "warning", in_transit: "pending", out_of_service: "rejected", archived: "inactive" };
export const RackStatus = ({ r }: { r: any }) => <StateBadge state={RACK_STATUS_BADGE[r.summary?.status ?? r.state] ?? "inactive"} label={r.summary?.status_label ?? r.state_label} />;

/** Confirmación sonora (opcional): agudo = registrado; doble medio = advertencia; doble grave = error. */
export function beep(kind: "ok" | "warning" | "error") {
  try {
    const Ctx = window.AudioContext || (window as any).webkitAudioContext;
    const ctx = new Ctx();
    const tone = (freq: number, start: number, dur: number) => {
      const o = ctx.createOscillator(); const g = ctx.createGain();
      o.frequency.value = freq; o.connect(g); g.connect(ctx.destination); g.gain.value = 0.15;
      o.start(ctx.currentTime + start); o.stop(ctx.currentTime + start + dur);
    };
    if (kind === "ok") tone(1320, 0, 0.1);
    else if (kind === "warning") { tone(660, 0, 0.12); tone(660, 0.18, 0.12); }
    else { tone(220, 0, 0.18); tone(220, 0.25, 0.18); }
    setTimeout(() => ctx.close(), 900);
  } catch { /* audio no disponible */ }
}

export async function download(path: string, params: Record<string, any> = {}, method: "GET" | "POST" = "GET", body?: any) {
  let url = `/api${path}`;
  const q = new URLSearchParams(Object.entries(params).filter(([, v]) => v !== "" && v != null).map(([k, v]) => [k, String(v)]));
  if (method === "GET" && q.toString()) url += `?${q}`;
  const csrf = document.cookie.split("; ").find((c) => c.startsWith("csrftoken="))?.split("=")[1] ?? "";
  const res = await fetch(url, { method, credentials: "same-origin", headers: method === "POST" ? { "Content-Type": "application/json", "X-CSRFToken": csrf } : {}, body: body ? JSON.stringify(body) : undefined });
  if (!res.ok) { let msg = `Error ${res.status}`; try { msg = (await res.json()).detail ?? msg; } catch { /* binario */ } throw new Error(msg); }
  const blob = await res.blob();
  const name = /filename="([^"]+)"/.exec(res.headers.get("Content-Disposition") ?? "")?.[1] ?? "archivo";
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob); a.download = name; a.click(); URL.revokeObjectURL(a.href);
}

// ------------------------------------------------------------------ ubicación legible

export function LocationBlock({ loc, compact, title = "Ubicación física" }: { loc: any; compact?: boolean; title?: string }) {
  if (!loc) return <p className="text-sm text-slate-500">Sin ubicación actual.</p>;
  const rows: [string, ReactNode][] = [
    ["Sede", loc.site], ["Edificio", loc.building], ["Piso", loc.floor],
    ...((loc.levels ?? []).map((l: any) => [l.kind, l.name]) as [string, string][]),
    ["Sección", loc.section || loc.area], ["Unidad de almacenamiento", loc.equipment?.name],
    ["Temperatura nominal", loc.temperature ? <span key="t">{loc.temperature} <span className="text-xs text-slate-500">(configurada, no medida)</span></span> : ""],
    ["Compartimento", (loc.compartments ?? []).map((c: any) => c.name).join(" / ")],
    ["Rack", loc.rack?.display_name],
  ];
  if (loc.position) rows.push(["Posición", <span key="p" className="text-lg font-bold text-primary">{loc.position}</span>]);
  if (loc.position && !compact) rows.push(["Fila / columna", `${loc.row} / ${loc.col}`]);
  return (
    <div>
      {!compact && <h3 className="mb-2 flex items-center gap-1.5 text-sm font-semibold"><MapPin size={15} className="text-primary" />{title}</h3>}
      <dl className={cx("grid gap-x-4 gap-y-1 text-sm", compact ? "grid-cols-[auto_1fr]" : "grid-cols-[minmax(0,10rem)_1fr]")}>
        {rows.filter(([, v]) => v).map(([k, v]) => <div key={k} className="contents"><dt className="text-slate-500">{k}</dt><dd className="font-medium">{v}</dd></div>)}
      </dl>
    </div>
  );
}

// ------------------------------------------------------------------ cuadrícula del rack

export interface GridPos { id: number; row: number; col: number; label: string; fill_index: number | null; state: string; exists: boolean; reserved_for: string | null; note?: string; sample: any | null }
export interface GridData { rack: any; row_labels: string[]; col_labels: string[]; shape: string; orientation: string; fill_order: string; positions: GridPos[]; next_position: string | null; next_position_id: number | null; next_reason: string | null; session: any }

type View = "compact" | "detailed" | "table";

export function useRackGrid(rackId?: number | null) {
  return useQuery({ queryKey: ["samples-grid", rackId], queryFn: () => api<GridData>(`/samples/racks/${rackId}/grid/`), enabled: !!rackId });
}

/** Posiciones PROPUESTAS por la vista previa de una importación CSV (1.8.0): {id de posición: orden y código}.
 * Es solo una capa visual sobre la cuadrícula; no cambia el estado real de ninguna posición. */
export type ProposedMap = Record<number, { order: number; code: string; source?: string }>;

function cellKind(p: GridPos, nextId: number | null, proposed?: ProposedMap) {
  if (!p.exists || p.state === "blocked") return "blocked";
  if (p.sample) return "occupied";
  if (p.state === "reserved") return "reserved";
  if (proposed) return proposed[p.id] ? "proposed" : "free";
  if (p.id === nextId) return "next";
  return "free";
}

const CELL_CLS: Record<string, string> = {
  occupied: "bg-blue-600 text-white border-blue-700 dark:bg-blue-500 dark:border-blue-400",
  free: "bg-slate-100 text-slate-400 border-slate-300 hover:bg-slate-200 dark:bg-slate-800 dark:border-slate-600 dark:text-slate-500",
  next: "bg-green-200 text-green-900 border-green-600 border-2 dark:bg-green-900/60 dark:text-green-100 dark:border-green-400",
  proposed: "bg-violet-100 text-violet-900 border-violet-500 border-dashed hover:bg-violet-200 dark:bg-violet-900/50 dark:text-violet-100 dark:border-violet-400",
  reserved: "bg-yellow-300 text-yellow-900 border-yellow-500 dark:bg-yellow-600/70 dark:text-yellow-50",
  blocked: "bg-slate-600 text-slate-200 border-slate-700 dark:bg-slate-700 dark:text-slate-400",
};

export function GridLegend({ showFill, proposed }: { showFill?: string; proposed?: boolean }) {
  const item = (cls: string, text: string, icon?: ReactNode) => (
    <span className="inline-flex items-center gap-1.5"><span className={cx("inline-flex h-4 w-4 items-center justify-center rounded-full border text-[9px]", cls)}>{icon}</span>{text}</span>
  );
  return (
    <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-slate-600 dark:text-slate-400">
      {item(CELL_CLS.occupied, "Ocupada", "●")}
      {item(CELL_CLS.free, "Disponible")}
      {proposed ? item(CELL_CLS.proposed, "Propuesta para el archivo", "1") : item(CELL_CLS.next, "Próxima posición", <ArrowRight size={9} />)}
      {item("bg-green-600 border-green-700 ring-2 ring-green-500 ring-offset-1", "Seleccionada")}
      {item(CELL_CLS.reserved, "Reservada", "R")}
      {item(CELL_CLS.blocked, "Bloqueada", <X size={9} />)}
      {item("bg-blue-600 border-blue-700 ring-2 ring-red-500", "Plazo de conservación cumplido", "!")}
      {showFill && <span className="inline-flex items-center gap-1"><ArrowRight size={12} /> Orden de llenado: {fillLabel(showFill)}</span>}
    </div>
  );
}

/**
 * Cuadrícula abstracta del rack (CSS Grid). Ejes en los bordes, colores con iconos, tooltip, selección,
 * resaltado de una posición, vista compacta, detallada (con códigos) y de tabla, y ampliación.
 */
export function RackGrid({ grid, selectedId, highlightId, onSelect, pickMode, defaultView = "compact", showPath: showPathDefault, toolbarExtra, proposed }: {
  grid: GridData; selectedId?: number | null; highlightId?: number | null; onSelect?: (p: GridPos) => void;
  pickMode?: boolean; defaultView?: View; showPath?: boolean; toolbarExtra?: ReactNode; proposed?: ProposedMap;
}) {
  const [view, setView] = useState<View>(() => (localStorage.getItem("labstock:rack-view") as View) || defaultView);
  const [zoom, setZoom] = useState(() => Number(localStorage.getItem("labstock:rack-zoom") || 1));
  const [showPath, setShowPath] = useState(!!showPathDefault);
  const [hover, setHover] = useState<GridPos | null>(null);
  const setV = (v: View) => { setView(v); localStorage.setItem("labstock:rack-view", v); };
  const setZ = (z: number) => { const v = Math.min(2.5, Math.max(0.5, Math.round(z * 10) / 10)); setZoom(v); localStorage.setItem("labstock:rack-zoom", String(v)); };
  const vertical = grid.orientation === "vertical";
  const byCoord = useMemo(() => { const m = new Map<string, GridPos>(); grid.positions.forEach((p) => m.set(`${p.row},${p.col}`, p)); return m; }, [grid.positions]);
  // En orientación vertical se dibuja traspuesto (las filas del rack quedan como columnas en pantalla).
  const R = vertical ? grid.col_labels : grid.row_labels;
  const C = vertical ? grid.row_labels : grid.col_labels;
  const at = (i: number, j: number) => byCoord.get(vertical ? `${j},${i}` : `${i},${j}`);
  const base = view === "detailed" ? 64 : 30;
  const size = Math.round(base * zoom);
  const shape = grid.shape === "square" ? "rounded-sm" : grid.shape === "rect" ? "rounded" : "rounded-full";
  const cellW = grid.shape === "rect" || view === "detailed" ? Math.round(size * 1.35) : size;
  const nextId = grid.next_position_id;

  const tip = (p: GridPos) => {
    const s = p.sample;
    if (s) return `${p.label} · ${s.barcode}${s.sample_type ? ` · ${s.sample_type}` : ""}${s.stored_at ? ` · almacenada ${fmtDate(s.stored_at)}` : ""}${s.overdue ? " · PLAZO DE CONSERVACIÓN CUMPLIDO" : ""}`;
    if (!p.exists) return `${p.label} · posición inexistente en el diseño`;
    if (p.state === "blocked") return `${p.label} · bloqueada${p.note ? ` (${p.note})` : ""}`;
    if (p.state === "reserved") return `${p.label} · reservada${p.reserved_for ? ` para ${p.reserved_for}` : ""}`;
    if (proposed?.[p.id]) return `${p.label} · propuesta n.º ${proposed[p.id].order} · ${proposed[p.id].code}${proposed[p.id].source ? ` (extractor ${proposed[p.id].source})` : ""}`;
    return `${p.label} · disponible${p.id === nextId ? " · próxima posición" : ""}${p.fill_index !== null ? ` · n.º ${p.fill_index + 1} del recorrido` : ""}`;
  };

  return (
    <div>
      <div className="mb-2 flex flex-wrap items-center gap-2">
        <div className="inline-flex rounded-md border border-slate-300 dark:border-slate-700" role="group" aria-label="Modo de visualización">
          {([["compact", "Compacta", Grid3x3], ["detailed", "Con códigos", Rows3], ["table", "Tabla", LayoutList]] as const).map(([k, l, I]) => (
            <button key={k} type="button" onClick={() => setV(k)} aria-pressed={view === k}
              className={cx("inline-flex items-center gap-1 px-2.5 py-1 text-xs", view === k ? "bg-primary text-white" : "hover:bg-slate-100 dark:hover:bg-slate-800")}><I size={13} />{l}</button>
          ))}
        </div>
        {view !== "table" && <>
          <div className="inline-flex items-center gap-1 text-xs">
            <Button variant="ghost" className="px-1.5 py-1" onClick={() => setZ(zoom - 0.2)} aria-label="Reducir"><Minus size={13} /></Button>
            <span className="w-10 text-center">{Math.round(zoom * 100)} %</span>
            <Button variant="ghost" className="px-1.5 py-1" onClick={() => setZ(zoom + 0.2)} aria-label="Ampliar"><Plus size={13} /></Button>
          </div>
          <label className="flex items-center gap-1 text-xs"><input type="checkbox" checked={showPath} onChange={(e) => setShowPath(e.target.checked)} /> Mostrar recorrido</label>
        </>}
        {toolbarExtra}
        {grid.next_position && <span className="ml-auto inline-flex items-center gap-1 rounded-full bg-green-100 px-2 py-0.5 text-xs font-medium text-green-800 dark:bg-green-950 dark:text-green-300"><CircleDot size={12} /> Próxima: {grid.next_position}</span>}
        {!grid.next_position && grid.next_reason === "sequence_exhausted" && <span className="ml-auto inline-flex items-center gap-1 rounded-full bg-amber-100 px-2 py-0.5 text-xs font-medium text-amber-800 dark:bg-amber-950 dark:text-amber-300"><AlertTriangle size={12} /> Recorrido secuencial agotado (quedan espacios libres anteriores)</span>}
        {!grid.next_position && grid.next_reason === "full" && <span className="ml-auto inline-flex items-center gap-1 rounded-full bg-orange-100 px-2 py-0.5 text-xs font-medium text-orange-800 dark:bg-orange-950 dark:text-orange-300">Rack completo</span>}
      </div>
      {view === "table" ? (
        <div className="max-h-[480px] overflow-auto rounded border border-slate-200 dark:border-slate-800">
          <table className="min-w-full text-sm">
            <thead className="sticky top-0 bg-slate-50 dark:bg-slate-900"><tr><th className="th">Posición</th><th className="th">Estado</th><th className="th">Muestra</th><th className="th">Tipo</th><th className="th">Almacenada</th><th className="th">Eliminación programada</th></tr></thead>
            <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
              {[...grid.positions].sort((a, b) => (a.fill_index ?? 1e9) - (b.fill_index ?? 1e9)).map((p) => {
                const k = cellKind(p, nextId, proposed);
                return (
                  <tr key={p.id} onClick={() => onSelect?.(p)} className={cx("cursor-pointer hover:bg-slate-50 dark:hover:bg-slate-800/50", (p.id === selectedId || p.id === highlightId) && "bg-green-50 dark:bg-green-950/40")}>
                    <td className="td font-mono font-semibold">{p.label}</td>
                    <td className="td">{{ occupied: "Ocupada", free: "Disponible", next: "Próxima posición", reserved: "Reservada", blocked: "Bloqueada", proposed: `Propuesta n.º ${proposed?.[p.id]?.order ?? ""}` }[k]}</td>
                    <td className="td font-mono">{p.sample?.barcode ?? proposed?.[p.id]?.code ?? (p.reserved_for ? `(reservada: ${p.reserved_for})` : "")}{p.sample?.overdue && <span className="ml-1 text-red-600">⚠</span>}</td>
                    <td className="td">{p.sample?.sample_type}</td>
                    <td className="td">{p.sample ? fmtDate(p.sample.stored_at) : ""}</td>
                    <td className="td">{p.sample?.discard_due ? fmtDate(p.sample.discard_due) : ""}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      ) : (
        <div className="max-h-[70vh] overflow-auto rounded border border-slate-200 bg-white p-3 dark:border-slate-800 dark:bg-slate-950" data-testid="rack-grid">
          <div className="inline-grid gap-1" style={{ gridTemplateColumns: `auto repeat(${C.length}, ${cellW}px)` }}>
            <div />
            {C.map((c) => <div key={c} className="text-center text-[11px] font-semibold text-slate-500">{c}</div>)}
            {R.map((r, i) => (
              <div key={r} className="contents">
                <div className="flex items-center justify-end pr-1 text-[11px] font-semibold text-slate-500">{r}</div>
                {C.map((_, j) => {
                  const p = at(i, j);
                  if (!p) return <div key={j} style={{ width: cellW, height: size }} />;
                  const k = cellKind(p, nextId, proposed);
                  const selected = p.id === selectedId;
                  const highlighted = p.id === highlightId;
                  const disabled = pickMode && (k === "occupied" || k === "blocked" || k === "reserved");
                  return (
                    <button key={j} type="button" title={tip(p)} aria-label={tip(p)} data-label={p.label} data-state={k} data-highlight={highlighted ? "1" : undefined} disabled={disabled}
                      onMouseEnter={() => setHover(p)} onMouseLeave={() => setHover(null)} onClick={() => onSelect?.(p)}
                      style={{ width: cellW, height: size, fontSize: Math.max(8, Math.round(size / (view === "detailed" ? 6 : 3.2))) }}
                      className={cx("relative flex items-center justify-center overflow-hidden border leading-none transition", shape, CELL_CLS[k],
                        p.sample?.overdue && "ring-2 ring-red-500", selected && "!bg-green-600 !text-white ring-2 ring-green-500 ring-offset-1 dark:ring-offset-slate-950",
                        highlighted && "z-10 animate-pulse ring-4 ring-green-500 ring-offset-2 dark:ring-offset-slate-950",
                        pickMode && !disabled && "cursor-crosshair", disabled && "cursor-not-allowed opacity-60")}>
                      {k === "blocked" ? <X size={Math.max(10, size / 2.2)} aria-hidden /> :
                        k === "reserved" ? <span className="font-bold">R</span> :
                          k === "next" ? <ArrowRight size={Math.max(10, size / 2.2)} aria-hidden /> :
                            k === "proposed" ? <span className="truncate px-0.5 font-mono">{view === "detailed" ? proposed![p.id].code : proposed![p.id].order}</span> :
                            view === "detailed" && p.sample ? <span className="truncate px-0.5 font-mono">{p.sample.barcode}</span> :
                              showPath && k === "free" && p.fill_index !== null ? <span>{p.fill_index + 1}</span> :
                                view === "detailed" ? <span className="opacity-60">{p.label}</span> : null}
                      {p.sample?.overdue && <span className="absolute right-0 top-0 flex h-2.5 w-2.5 items-center justify-center rounded-full bg-red-600 text-[7px] text-white" aria-hidden>!</span>}
                    </button>
                  );
                })}
              </div>
            ))}
          </div>
        </div>
      )}
      <div className="mt-1 min-h-[1.25rem] text-xs text-slate-600 dark:text-slate-400" aria-live="polite">{hover ? tip(hover) : ""}</div>
      <GridLegend showFill={grid.fill_order} proposed={!!proposed} />
    </div>
  );
}

// ------------------------------------------------------------------ panel de una posición

export function PositionPanel({ grid, pos, onChanged, extraActions }: { grid: GridData; pos: GridPos; onChanged: () => void; extraActions?: ReactNode }) {
  const { can } = useAuth();
  const toast = useToast();
  const s = pos.sample;
  const detail = useQuery({ queryKey: ["samples-item", s?.id], queryFn: () => api(`/samples/items/${s!.id}/`), enabled: !!s });
  const [action, setAction] = useState<string | null>(null);
  const [reason, setReason] = useState("");
  const [error, setError] = useState("");
  const setState = async (state: string) => {
    setError("");
    try {
      await api(`/samples/racks/${grid.rack.id}/position-state/`, { method: "POST", body: { position: pos.id, state, reason } });
      toast("ok", `Posición ${pos.label} actualizada.`); setAction(null); setReason(""); onChanged();
    } catch (e) { setError((e as Error).message); }
  };
  const d: any = detail.data;
  return (
    <div className="space-y-3 text-sm">
      <div className="flex items-center justify-between">
        <h3 className="text-base font-semibold">Posición <span className="font-mono text-primary">{pos.label}</span></h3>
        <span className="text-xs text-slate-500">Fila {grid.row_labels[pos.row]} · Columna {grid.col_labels[pos.col]}</span>
      </div>
      {s ? (
        <>
          <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1">
            <dt className="text-slate-500">Código</dt><dd className="font-mono font-semibold">{s.barcode}</dd>
            {s.external_code && <><dt className="text-slate-500">Código LIS</dt><dd className="font-mono">{s.external_code}</dd></>}
            {s.parent && <><dt className="text-slate-500">Alícuota de</dt><dd className="font-mono">{s.parent}</dd></>}
            <dt className="text-slate-500">Tipo de muestra</dt><dd>{s.sample_type || "—"}</dd>
            <dt className="text-slate-500">Recipiente</dt><dd>{s.container_type || "—"}</dd>
            <dt className="text-slate-500">Almacenada</dt><dd>{fmtDateTime(s.stored_at)}</dd>
            <dt className="text-slate-500">Estado</dt><dd>{d ? <SampleStatus s={d} /> : "…"}</dd>
            <dt className="text-slate-500">Eliminación programada</dt><dd className={s.overdue ? "font-semibold text-red-600" : ""}>{s.discard_due ? fmtDate(s.discard_due) : "Indefinida"}{s.overdue && " · plazo cumplido"}{s.on_hold && " · retenida"}</dd>
          </dl>
          {d?.location && <div className="rounded-md bg-slate-50 p-2 dark:bg-slate-800/50"><LocationBlock loc={d.location} compact /></div>}
          {d?.history && (
            <details>
              <summary className="cursor-pointer text-xs font-semibold text-slate-600">Historial ({d.history.length})</summary>
              <ul className="mt-1 max-h-48 space-y-1 overflow-auto text-xs">
                {d.history.map((e: any) => <li key={e.id}><span className="text-slate-500">{fmtDateTime(e.created_at)}</span> · {e.action_label} · {e.user}{e.reason && ` · ${e.reason}`}</li>)}
              </ul>
            </details>
          )}
          <div className="flex flex-wrap gap-2">
            <Link className="text-xs text-primary underline" to={`/muestras/buscar?code=${encodeURIComponent(s.barcode)}`}>Ver ficha</Link>
            {can("samples.move") && <Link className="text-xs text-primary underline" to={`/muestras/movimientos?code=${encodeURIComponent(s.barcode)}`}>Trasladar</Link>}
            {can("samples.withdraw") && <Link className="text-xs text-primary underline" to={`/muestras/retiros?code=${encodeURIComponent(s.barcode)}`}>Retirar</Link>}
            {can("samples.discard") && <Link className="text-xs text-primary underline" to={`/muestras/descarte?code=${encodeURIComponent(s.barcode)}`}>Descartar</Link>}
          </div>
        </>
      ) : (
        <>
          <p className="text-slate-600 dark:text-slate-400">
            {!pos.exists ? "Posición físicamente inexistente en el diseño del rack." :
              pos.state === "blocked" ? `Bloqueada${pos.note ? `: ${pos.note}` : "."}` :
                pos.state === "reserved" ? `Reservada${pos.reserved_for ? ` para la devolución de ${pos.reserved_for}` : ""}${pos.note ? ` (${pos.note})` : ""}.` :
                  pos.id === grid.next_position_id ? "Disponible. Es la próxima posición de asignación." : "Disponible."}
          </p>
          {can("samples.locations_manage") && pos.exists && (
            action ? (
              <div className="space-y-2">
                <Field label="Motivo" required><input className="input" value={reason} onChange={(e) => setReason(e.target.value)} autoFocus /></Field>
                <ErrorNote>{error}</ErrorNote>
                <div className="flex gap-2"><Button variant="secondary" onClick={() => setAction(null)}>Cancelar</Button><Button disabled={!reason.trim()} onClick={() => setState(action)}>Confirmar</Button></div>
              </div>
            ) : (
              <div className="flex flex-wrap gap-2">
                {pos.state === "available" && <Button variant="secondary" onClick={() => setAction("blocked")}><Lock size={14} /> Bloquear</Button>}
                {pos.state === "available" && <Button variant="secondary" onClick={() => setAction("reserved")}>Reservar</Button>}
                {pos.state !== "available" && <Button variant="secondary" onClick={() => setAction("available")}>Liberar</Button>}
              </div>
            )
          )}
        </>
      )}
      {extraActions}
    </div>
  );
}

// ------------------------------------------------------------------ selección de rack

export function RackSelect({ value, onChange, onlyAccepting, exclude, label = "Rack" }: { value: number | null; onChange: (r: any | null) => void; onlyAccepting?: boolean; exclude?: number; label?: string }) {
  const [q, setQ] = useState("");
  const racks = useQuery({ queryKey: ["samples-racks-pick", q, onlyAccepting], queryFn: () => api<any[]>("/samples/racks/", { params: { q, accepts: onlyAccepting ? 1 : "" } }) });
  const rows = (racks.data ?? []).filter((r) => r.id !== exclude);
  const selected = rows.find((r) => r.id === value);
  return (
    <Field label={label}>
      <input className="input mb-1" placeholder="Escanee o escriba el código o nombre del rack…" value={q} onChange={(e) => setQ(e.target.value)}
        onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); if (rows.length === 1) onChange(rows[0]); } }} />
      <select className="input" value={value ?? ""} onChange={(e) => onChange(rows.find((r) => r.id === Number(e.target.value)) ?? null)}>
        <option value="">— Seleccione —</option>
        {rows.map((r) => <option key={r.id} value={r.id}>{r.display_name} · {r.summary.available} libres · {r.location?.equipment?.name ?? "sin ubicación"}</option>)}
      </select>
      {selected && <span className="mt-1 block text-xs text-slate-500">{selected.location?.text} · próxima {selected.summary.next_position ?? "—"}</span>}
    </Field>
  );
}

export function EquipmentCompartmentSelect({ equipment, compartment, onChange }: { equipment: number | null; compartment: number | null; onChange: (eq: number | null, comp: number | null) => void }) {
  const o = useSamplesOptions();
  const comps = (o?.compartments ?? []).filter((c) => c.equipment === equipment);
  return (
    <div className="grid gap-3 sm:grid-cols-2">
      <Field label="Unidad de almacenamiento" required>
        <select className="input" value={equipment ?? ""} onChange={(e) => onChange(e.target.value ? Number(e.target.value) : null, null)}>
          <option value="">— Seleccione —</option>
          {(o?.equipment ?? []).map((e) => <option key={e.id} value={e.id} disabled={e.status !== "operational"}>{e.name}{e.temperature ? ` (${e.temperature})` : ""}{e.status !== "operational" ? " · no operativo" : ""}</option>)}
        </select>
      </Field>
      <Field label="Compartimento / estante / bandeja">
        <select className="input" value={compartment ?? ""} onChange={(e) => onChange(equipment, e.target.value ? Number(e.target.value) : null)} disabled={!equipment}>
          <option value="">— Directamente en la unidad —</option>
          {comps.map((c) => <option key={c.id} value={c.id}>{c.path}{c.temperature ? ` (${c.temperature})` : ""}</option>)}
        </select>
      </Field>
    </div>
  );
}

// ------------------------------------------------------------------ creación de rack

export function CreateRackForm({ onCreated, onCancel, defaultTemplate }: { onCreated: (rack: any) => void; onCancel?: () => void; defaultTemplate?: number }) {
  const o = useSamplesOptions();
  const { me } = useAuth();
  const toast = useToast();
  const inv = useInvalidateSamples();
  const [v, setV] = useState<any>({ section: me?.default_section ?? "", template: defaultTemplate ?? "", container_type: "", equipment: null, compartment: null, temperature_label: "", notes: "" });
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const preview = useQuery({ queryKey: ["samples-next-identity", v.section], queryFn: () => api("/samples/racks/next_identity/", { params: { section: v.section } }), enabled: !!v.section });
  const tpl = o?.templates.find((t) => t.id === Number(v.template));
  const eq = o?.equipment.find((e) => e.id === v.equipment);
  const comp = o?.compartments.find((c) => c.id === v.compartment);
  const submit = async () => {
    setBusy(true); setError("");
    try {
      const r = await api("/samples/racks/", { method: "POST", body: { ...v, section: Number(v.section), template: Number(v.template), container_type: v.container_type ? Number(v.container_type) : null } });
      toast("ok", `Rack creado: ${r.display_name}`); inv(); onCreated(r);
    } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  };
  return (
    <div className="space-y-3">
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Sección propietaria" required>
          <select className="input" value={v.section} onChange={(e) => setV({ ...v, section: e.target.value })}>
            <option value="">— Seleccione —</option>{o?.sections.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
          </select>
        </Field>
        <Field label="Plantilla de rack" required>
          <select className="input" value={v.template} onChange={(e) => setV({ ...v, template: e.target.value })}>
            <option value="">— Seleccione —</option>{o?.templates.map((t) => <option key={t.id} value={t.id}>{t.name} ({t.capacity} posiciones)</option>)}
          </select>
        </Field>
        <Field label="Tipo de recipiente" hint="Vacío: el de la plantilla.">
          <select className="input" value={v.container_type} onChange={(e) => setV({ ...v, container_type: e.target.value })}>
            <option value="">— El de la plantilla —</option>{o?.container_types.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
          </select>
        </Field>
        <Field label="Temperatura de almacenamiento" hint={`Vacío: se hereda ${comp?.temperature ? `del compartimento (${comp.temperature})` : eq?.temperature ? `de la unidad (${eq.temperature})` : "de la unidad o compartimento"}.`}>
          <input className="input" value={v.temperature_label} onChange={(e) => setV({ ...v, temperature_label: e.target.value })} placeholder={comp?.temperature || eq?.temperature || ""} />
        </Field>
      </div>
      <EquipmentCompartmentSelect equipment={v.equipment} compartment={v.compartment} onChange={(equipment, compartment) => setV({ ...v, equipment, compartment })} />
      <Field label="Observaciones"><input className="input" value={v.notes} onChange={(e) => setV({ ...v, notes: e.target.value })} /></Field>
      {preview.data && (
        <div className="rounded-md border border-primary/30 bg-primary/5 p-3 text-sm">
          <div className="text-xs text-slate-500">Identificador que se asignará (se confirma al crear)</div>
          <div className="text-base font-semibold">{(preview.data as any).display_name}</div>
          <div className="font-mono text-xs">{(preview.data as any).barcode}</div>
          {tpl && <div className="mt-1 text-xs text-slate-600">{tpl.rows} × {tpl.cols} · capacidad {tpl.capacity} posiciones</div>}
        </div>
      )}
      <ErrorNote>{error}</ErrorNote>
      <div className="flex justify-end gap-2">
        {onCancel && <Button variant="secondary" onClick={onCancel}>Cancelar</Button>}
        <Button onClick={submit} disabled={busy || !v.section || !v.template}>Crear rack</Button>
      </div>
    </div>
  );
}

export function SectionTitle({ children, icon }: { children: ReactNode; icon?: ReactNode }) {
  return <h2 className="mb-2 flex items-center gap-2 text-sm font-semibold uppercase tracking-wide text-slate-500">{icon}{children}</h2>;
}

export function ModalForm({ title, onClose, onSubmit, children, submitLabel = "Guardar", busy, error, wide, danger }: { title: string; onClose: () => void; onSubmit: () => void; children: ReactNode; submitLabel?: string; busy?: boolean; error?: string; wide?: boolean; danger?: boolean }) {
  return (
    <Modal title={title} onClose={onClose} wide={wide}>
      <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); onSubmit(); }}>
        {children}
        <ErrorNote>{error}</ErrorNote>
        <div className="flex justify-end gap-2"><Button variant="secondary" onClick={onClose}>Cancelar</Button><Button type="submit" variant={danger ? "danger" : "primary"} disabled={busy}>{submitLabel}</Button></div>
      </form>
    </Modal>
  );
}

// ------------------------------------------------------------------ selección de muestra y de destino

/** Campo para escanear o escribir el código de una muestra; resuelve la muestra exacta (con su ubicación). */
export function SampleCodeInput({ initial, onFound, label = "Código de la muestra", autoFocus = true }: { initial?: string; onFound: (s: any | null) => void; label?: string; autoFocus?: boolean }) {
  const [code, setCode] = useState(initial ?? "");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const resolve = async (c: string) => {
    c = c.trim(); setError("");
    if (!c) { onFound(null); return; }
    setBusy(true);
    try {
      const r = await api<any>("/samples/items/lookup/", { params: { code: c } });
      onFound(r.sample);
    } catch (e) {
      onFound(null);
      setError((e as any)?.status === 404 ? `No existe una muestra con el código «${c}».` : (e as Error).message);
    } finally { setBusy(false); }
  };
  useEffect(() => { if (initial) resolve(initial); }, [initial]); // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <Field label={label}>
      <div className="flex gap-2">
        <input className="input font-mono" autoFocus={autoFocus} value={code} onChange={(e) => setCode(e.target.value)} data-testid="sample-code"
          onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); resolve(code); } }} placeholder="Escanee o escriba el código y presione Enter" />
        <Button type="button" variant="secondary" onClick={() => resolve(code)} disabled={busy}>Buscar</Button>
      </div>
      {error && <span className="mt-1 block text-xs text-red-600">{error}</span>}
    </Field>
  );
}

/** Ficha breve de la muestra seleccionada. */
export function SampleCard({ s }: { s: any }) {
  return (
    <div className="rounded-md border border-slate-200 p-3 text-sm dark:border-slate-700">
      <div className="flex flex-wrap items-center gap-2"><span className="font-mono text-base font-semibold">{s.barcode}</span><SampleStatus s={s} />{s.on_hold && <StateBadge state="warning" label="Retención" />}</div>
      <div className="text-xs text-slate-500">{[s.sample_type_name, s.container_type_name, s.section_name, s.external_code && `LIS ${s.external_code}`, s.parent_barcode && `alícuota de ${s.parent_barcode}`].filter(Boolean).join(" · ")}</div>
      {s.location ? <div className="mt-1"><LocationBlock loc={s.location} compact /></div> : s.last_known_location ? <div className="mt-1 text-xs text-slate-500">Última ubicación conocida: {s.last_known_location}</div> : null}
      {s.discard_due && <div className="mt-1 text-xs">Conservar hasta: <b>{fmtDate(s.discard_due)}</b></div>}
    </div>
  );
}

/** Destino de una muestra: rack + posición elegida en la cuadrícula (o la próxima disponible si no se elige). */
export function TargetPicker({ rack, position, onChange, exclude }: { rack: any | null; position: GridPos | null; onChange: (rack: any | null, pos: GridPos | null) => void; exclude?: number }) {
  const grid = useRackGrid(rack?.id);
  return (
    <div className="space-y-2">
      <RackSelect value={rack?.id ?? null} onChange={(r) => onChange(r, null)} onlyAccepting label="Rack de destino" />
      {grid.data && <>
        <p className="text-xs text-slate-500">Haga clic en una posición disponible para elegirla. Si no elige, se usará la próxima posición disponible ({grid.data.next_position ?? "ninguna"}).</p>
        <RackGrid grid={grid.data} pickMode selectedId={position?.id} onSelect={(p) => { if (!p.sample && p.exists && p.state === "available" && p.id !== exclude) onChange(rack, p); }} />
        {position && <p className="text-sm">Posición elegida: <b className="font-mono">{position.label}</b> <button type="button" className="text-xs text-primary underline" onClick={() => onChange(rack, null)}>usar la próxima</button></p>}
      </>}
    </div>
  );
}
