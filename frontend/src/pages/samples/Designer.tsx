import { useQuery } from "@tanstack/react-query";
import { RotateCcw, Save } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { api } from "../../api";
import { useAuth } from "../../auth";
import { Button, ErrorNote, Field, PageHeader, useToast } from "../../ui";
import { useInvalidateSamples, useSamplesOptions } from "./common";
import { axisLabels, capacity, FILL_ORDERS, GeometryCfg, label, NAMINGS, path } from "./geometry";

const EMPTY = {
  name: "", rack_type: "", rows: 9, cols: 9, shape: "circle", orientation: "horizontal", container_type: "" as any,
  tube_volume_ml: "", tube_diameter_mm: "", width_mm: "", depth_mm: "", height_mm: "", spacing_mm: "", color: "",
  naming: "alpha_num", row_prefix: "", col_prefix: "", separator: "-", seq_digits: 3, fill_order: "rows",
  disabled_positions: [] as [number, number][], notes: "", is_active: true,
};

/** Diseñador de racks: define una plantilla reutilizable con vista previa inmediata. */
export default function Designer() {
  const [sp] = useSearchParams();
  const id = sp.get("template");
  const nav = useNavigate();
  const toast = useToast();
  const inv = useInvalidateSamples();
  const { can } = useAuth();
  const o = useSamplesOptions();
  const [v, setV] = useState<typeof EMPTY>(EMPTY);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const tpl = useQuery({ queryKey: ["samples-template", id], enabled: !!id, queryFn: () => api<any>(`/samples/templates/${id}/`) });
  useEffect(() => {
    if (tpl.data) setV(Object.fromEntries(Object.keys(EMPTY).map((k) => [k, tpl.data[k] ?? (EMPTY as any)[k]])) as any);
  }, [tpl.data]);
  const set = (k: keyof typeof EMPTY) => (e: any) => setV({ ...v, [k]: e.target.type === "checkbox" ? e.target.checked : e.target.value });
  const rows = Math.max(0, Math.min(60, Number(v.rows) || 0));
  const cols = Math.max(0, Math.min(60, Number(v.cols) || 0));
  const g: GeometryCfg = { ...v, rows, cols, seq_digits: Number(v.seq_digits) || 3, disabled_positions: v.disabled_positions.filter(([r, c]) => r < rows && c < cols) };
  const order = useMemo(() => { const m = new Map<string, number>(); path(g).forEach(([r, c], i) => m.set(`${r},${c}`, i + 1)); return m; }, [JSON.stringify(g)]);
  const [rl, cl] = rows && cols ? axisLabels(g) : [[], []];
  const off = new Set(g.disabled_positions!.map(([r, c]) => `${r},${c}`));
  const toggle = (r: number, c: number) => {
    const k = `${r},${c}`;
    setV({ ...v, disabled_positions: off.has(k) ? v.disabled_positions.filter(([a, b]) => `${a},${b}` !== k) : [...v.disabled_positions, [r, c]] });
  };
  const sizeErr = rows < 1 || cols < 1 ? "Indique al menos una fila y una columna." : Number(v.rows) > 60 || Number(v.cols) > 60 ? "El máximo es 60 × 60." : "";
  const save = async () => {
    setError(""); setBusy(true);
    try {
      const body = { ...Object.fromEntries(Object.entries(v).map(([k, x]) => [k, x === "" ? null : x])), rows, cols, disabled_positions: g.disabled_positions, separator: v.separator ?? "", row_prefix: v.row_prefix ?? "", col_prefix: v.col_prefix ?? "", rack_type: v.rack_type ?? "", color: v.color ?? "", notes: v.notes ?? "" };
      const out = await api<any>(id ? `/samples/templates/${id}/` : "/samples/templates/", { method: id ? "PATCH" : "POST", body });
      toast("ok", id ? `Plantilla actualizada (versión ${out.version}). Los racks existentes conservan su configuración.` : "Plantilla creada.");
      inv(); nav("/muestras/plantillas");
    } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  };
  const cell = Math.max(18, Math.min(40, Math.floor(560 / Math.max(cols, 1))));
  const editable = can("samples.templates_manage");
  return (
    <div>
      <PageHeader title={id ? `Diseñador de racks — ${tpl.data?.name ?? ""}` : "Diseñador de racks"} subtitle="Defina filas, columnas, nomenclatura y orden de llenado. Haga clic en una posición para deshabilitarla.">
        <Link to="/muestras/plantillas"><Button variant="secondary">Plantillas</Button></Link>
      </PageHeader>
      {id && tpl.data && <p className="mb-3 rounded-md bg-blue-50 px-3 py-2 text-sm text-blue-900 dark:bg-blue-950/40 dark:text-blue-200">Versión actual {tpl.data.version}. Guardar crea una versión nueva; los {tpl.data.rack_count} rack(s) creados con versiones anteriores no cambian.</p>}
      <div className="grid gap-4 xl:grid-cols-[420px_minmax(0,1fr)]">
        <form className="card space-y-3 p-4" onSubmit={(e) => { e.preventDefault(); save(); }}>
          <Field label="Nombre de la plantilla" required><input className="input" value={v.name} onChange={set("name")} required placeholder="Microtubos 1,5 mL — 9 × 9" /></Field>
          <div className="grid grid-cols-2 gap-3">
            <Field label="Tipo de rack"><input className="input" value={v.rack_type} onChange={set("rack_type")} placeholder="Caja criogénica" /></Field>
            <Field label="Tipo de contenedor"><select className="input" value={v.container_type ?? ""} onChange={set("container_type")}><option value="">—</option>{o?.container_types.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}</select></Field>
            <Field label="Filas" required><input type="number" min={1} max={60} className="input" value={v.rows} onChange={set("rows")} /></Field>
            <Field label="Columnas" required><input type="number" min={1} max={60} className="input" value={v.cols} onChange={set("cols")} /></Field>
            <Field label="Forma de las posiciones"><select className="input" value={v.shape} onChange={set("shape")}><option value="circle">Circular</option><option value="square">Cuadrada</option><option value="rect">Rectangular</option></select></Field>
            <Field label="Orientación"><select className="input" value={v.orientation} onChange={set("orientation")}><option value="horizontal">Horizontal</option><option value="vertical">Vertical</option></select></Field>
          </div>
          <Field label="Nomenclatura"><select className="input" value={v.naming} onChange={set("naming")}>{NAMINGS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></Field>
          <div className="grid grid-cols-3 gap-3">
            <Field label="Prefijo filas"><input className="input" value={v.row_prefix} onChange={set("row_prefix")} maxLength={10} /></Field>
            <Field label="Prefijo columnas"><input className="input" value={v.col_prefix} onChange={set("col_prefix")} maxLength={10} disabled={v.naming === "sequential"} /></Field>
            {v.naming === "num_num" && <Field label="Separador"><input className="input" value={v.separator} onChange={set("separator")} maxLength={3} /></Field>}
            {v.naming === "sequential" && <Field label="Dígitos"><input type="number" min={1} max={6} className="input" value={v.seq_digits} onChange={set("seq_digits")} /></Field>}
          </div>
          <Field label="Orden de llenado"><select className="input" value={v.fill_order} onChange={set("fill_order")}>{FILL_ORDERS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></Field>
          <details>
            <summary className="cursor-pointer text-sm font-medium">Medidas y otros datos (opcional)</summary>
            <div className="mt-2 grid grid-cols-2 gap-3">
              <Field label="Volumen tubo (mL)"><input type="number" step="0.01" className="input" value={v.tube_volume_ml ?? ""} onChange={set("tube_volume_ml")} /></Field>
              <Field label="Diámetro tubo (mm)"><input type="number" step="0.01" className="input" value={v.tube_diameter_mm ?? ""} onChange={set("tube_diameter_mm")} /></Field>
              <Field label="Ancho (mm)"><input type="number" step="0.1" className="input" value={v.width_mm ?? ""} onChange={set("width_mm")} /></Field>
              <Field label="Profundidad (mm)"><input type="number" step="0.1" className="input" value={v.depth_mm ?? ""} onChange={set("depth_mm")} /></Field>
              <Field label="Alto (mm)"><input type="number" step="0.1" className="input" value={v.height_mm ?? ""} onChange={set("height_mm")} /></Field>
              <Field label="Separación (mm)"><input type="number" step="0.01" className="input" value={v.spacing_mm ?? ""} onChange={set("spacing_mm")} /></Field>
              <Field label="Color identificador"><input type="color" className="input h-9 p-1" value={v.color || "#2563eb"} onChange={set("color")} /></Field>
              <label className="flex items-center gap-2 self-end py-2 text-sm"><input type="checkbox" checked={v.is_active} onChange={set("is_active")} /> Activa</label>
            </div>
            <Field label="Observaciones"><textarea className="input" rows={2} value={v.notes ?? ""} onChange={set("notes")} /></Field>
          </details>
          {(sizeErr || error) && <ErrorNote>{sizeErr || error}</ErrorNote>}
          {editable && <div className="flex gap-2">
            <Button type="submit" disabled={busy || !!sizeErr}><Save size={14} /> {id ? "Guardar nueva versión" : "Crear plantilla"}</Button>
            {!!v.disabled_positions.length && <Button type="button" variant="secondary" onClick={() => setV({ ...v, disabled_positions: [] })}><RotateCcw size={14} /> Habilitar todas</Button>}
          </div>}
        </form>
        <div className="card min-w-0 p-4">
          <div className="mb-2 flex flex-wrap gap-4 text-sm">
            <span>Capacidad física: <b>{rows * cols}</b></span>
            <span>Posiciones útiles: <b>{sizeErr ? 0 : capacity(g)}</b></span>
            <span>Primera: <b>{!sizeErr && path(g)[0] ? label(g, ...path(g)[0]) : "—"}</b></span>
            <span>Última: <b>{!sizeErr && path(g).length ? label(g, ...path(g)[path(g).length - 1]) : "—"}</b></span>
          </div>
          <p className="mb-2 text-xs text-slate-500">El número pequeño indica el orden de llenado. Las posiciones con X están deshabilitadas.</p>
          {!sizeErr && <div className="overflow-auto" data-testid="designer-preview">
            <div className="inline-grid gap-1" style={{ gridTemplateColumns: `auto repeat(${cols}, ${cell}px)` }}>
              <span />
              {cl.map((c) => <span key={c} className="text-center text-[10px] text-slate-500">{c}</span>)}
              {rl.map((r, ri) => [
                <span key={`r${ri}`} className="pr-1 text-right text-[10px] leading-none text-slate-500" style={{ alignSelf: "center" }}>{r}</span>,
                ...Array.from({ length: cols }, (_, ci) => {
                  const k = `${ri},${ci}`;
                  const dis = off.has(k);
                  return (
                    <button type="button" key={k} disabled={!editable} onClick={() => toggle(ri, ci)} title={`${label(g, ri, ci)}${dis ? " (deshabilitada)" : ` · orden ${order.get(k)}`}`}
                      className={`relative flex items-center justify-center border text-[9px] ${v.shape === "circle" ? "rounded-full" : v.shape === "square" ? "rounded-sm" : "rounded"} ${dis ? "border-slate-500 bg-slate-500 text-white dark:bg-slate-600" : "border-slate-300 bg-slate-100 text-slate-500 hover:border-primary dark:border-slate-600 dark:bg-slate-800"}`}
                      style={{ width: cell, height: v.shape === "rect" ? Math.round(cell * 0.7) : cell }}>
                      {dis ? "✕" : cell >= 26 ? order.get(k) : ""}
                    </button>
                  );
                }),
              ])}
            </div>
          </div>}
        </div>
      </div>
    </div>
  );
}
