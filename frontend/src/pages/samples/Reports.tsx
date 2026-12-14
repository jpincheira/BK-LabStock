import { useQuery } from "@tanstack/react-query";
import { Download, FileUp, Printer } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../../api";
import { useAuth } from "../../auth";
import { Button, ErrorNote, Field, PageHeader, useToast } from "../../ui";
import { download, RackSelect, useSamplesOptions } from "./common";

const FORMATS: [string, string][] = [["xlsx", "Excel"], ["csv", "CSV"], ["pdf", "PDF"]];

/** Informes, exportaciones, etiquetas e importación masiva del módulo de muestras. */
export default function SamplesReports() {
  const { can } = useAuth();
  const toast = useToast();
  const [discarded, setDiscarded] = useState(false);
  const [rack, setRack] = useState<any | null>(null);
  const get = (path: string, params: any) => download(path, params).catch((e) => toast("error", e.message));
  return (
    <div className="max-w-5xl">
      <PageHeader title="Informes y etiquetas" subtitle="Exportaciones en Excel, CSV o PDF, etiquetas con código QR y de barras, e importación masiva." />
      <div className="grid gap-4 md:grid-cols-2">
        <div className="card space-y-3 p-4">
          <h3 className="font-semibold">Inventario de muestras</h3>
          <p className="text-xs text-slate-500">Todas las muestras visibles con su ubicación física completa, tipo, fechas y estado.</p>
          <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={discarded} onChange={(e) => setDiscarded(e.target.checked)} /> Incluir descartadas</label>
          <div className="flex gap-2">{FORMATS.map(([k, l]) => <Button key={k} variant="secondary" onClick={() => get("/samples/export/inventory/", { output: k, include_discarded: discarded ? 1 : "" })}><Download size={14} /> {l}</Button>)}</div>
        </div>
        <div className="card space-y-3 p-4">
          <h3 className="font-semibold">Ocupación</h3>
          <p className="text-xs text-slate-500">Capacidad y ocupación por unidad de almacenamiento y por sección, con alertas de umbral. Para filtrar, use el panel del módulo.</p>
          <div className="flex gap-2">{FORMATS.map(([k, l]) => <Button key={k} variant="secondary" onClick={() => get("/samples/export/occupancy/", { output: k })}><Download size={14} /> {l}</Button>)}</div>
        </div>
        <div className="card space-y-3 p-4 md:col-span-2">
          <h3 className="font-semibold">Contenido y mapa de un rack</h3>
          <RackSelect value={rack?.id ?? null} onChange={setRack} />
          <div className="flex flex-wrap gap-2">
            {FORMATS.map(([k, l]) => <Button key={k} variant="secondary" disabled={!rack} onClick={() => get("/samples/export/rack/", { rack: rack.id, output: k })}><Download size={14} /> Contenido {l}</Button>)}
            <Button variant="secondary" disabled={!rack} onClick={() => get("/samples/export/map/", { rack: rack.id, output: "pdf" })}><Download size={14} /> Mapa PDF</Button>
            <Button variant="secondary" disabled={!rack} onClick={() => get("/samples/export/map/", { rack: rack.id, output: "xlsx" })}><Download size={14} /> Mapa Excel</Button>
          </div>
        </div>
        <Labels />
        {can("imports.run+samples.register") && (
          <div className="card space-y-3 p-4">
            <h3 className="font-semibold">Importación masiva</h3>
            <p className="text-xs text-slate-500">Cargue muestras existentes desde Excel o CSV con su rack y posición. El sistema valida duplicados, posiciones ocupadas, bloqueadas o reservadas, compatibilidad de recipiente y temperatura, y muestra una vista previa antes de confirmar.</p>
            <Link to="/importar?entity=samples"><Button variant="secondary"><FileUp size={14} /> Ir a importación de muestras</Button></Link>
          </div>
        )}
      </div>
    </div>
  );
}

function Labels() {
  const o = useSamplesOptions();
  const [kind, setKind] = useState("rack");
  const [ids, setIds] = useState<number[]>([]);
  const [codes, setCodes] = useState("");
  const [opts, setOpts] = useState({ include_location: false, width_mm: 60, height_mm: 30, copies: 1, sheet: false });
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const racks = useQuery({ queryKey: ["samples-racks-labels"], enabled: kind === "rack", queryFn: () => api<any[]>("/samples/racks/") });
  const list: { id: number; name: string }[] =
    kind === "rack" ? (racks.data ?? []).map((r) => ({ id: r.id, name: `${r.display_name} · ${r.barcode}` }))
      : kind === "equipment" ? (o?.equipment ?? []).map((e) => ({ id: e.id, name: e.name }))
        : kind === "compartment" ? (o?.compartments ?? []).map((c) => ({ id: c.id, name: `${o?.equipment.find((e) => e.id === c.equipment)?.name ?? ""} / ${c.path}` }))
          : kind === "node" ? (o?.nodes ?? []).map((n) => ({ id: n.id, name: `${n.kind_label}: ${n.name}` })) : [];
  const print = async () => {
    setError(""); setBusy(true);
    try {
      const wanted = codes.split(/[\s,;]+/).map((c) => c.trim()).filter(Boolean);
      if (kind === "sample" && !wanted.length) throw new Error("Escanee o escriba los códigos de las muestras.");
      await download("/samples/labels/", {}, "POST", kind === "sample" ? { kind, codes: wanted, ...opts } : { kind, ids, ...opts });
    } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  };
  return (
    <div className="card space-y-3 p-4">
      <h3 className="flex items-center gap-2 font-semibold"><Printer size={16} /> Etiquetas</h3>
      <Field label="Imprimir etiquetas de"><select className="input" value={kind} onChange={(e) => { setKind(e.target.value); setIds([]); }}>
        <option value="rack">Racks</option><option value="sample">Muestras y alícuotas</option><option value="equipment">Unidades de almacenamiento</option><option value="compartment">Compartimentos, estantes o cajones</option><option value="node">Sedes, pisos o áreas</option>
      </select></Field>
      {kind === "sample"
        ? <Field label="Códigos (uno por línea o separados por coma)"><textarea className="input font-mono" rows={4} value={codes} onChange={(e) => setCodes(e.target.value)} /></Field>
        : <Field label="Elementos (Ctrl o Mayús para elegir varios)"><select multiple className="input h-36" value={ids.map(String)} onChange={(e) => setIds([...e.target.selectedOptions].map((x) => Number(x.value)))}>{list.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}</select></Field>}
      <div className="grid grid-cols-3 gap-2">
        <Field label="Ancho (mm)"><input type="number" className="input" value={opts.width_mm} onChange={(e) => setOpts({ ...opts, width_mm: Number(e.target.value) })} /></Field>
        <Field label="Alto (mm)"><input type="number" className="input" value={opts.height_mm} onChange={(e) => setOpts({ ...opts, height_mm: Number(e.target.value) })} /></Field>
        <Field label="Copias"><input type="number" min={1} max={20} className="input" value={opts.copies} onChange={(e) => setOpts({ ...opts, copies: Number(e.target.value) })} /></Field>
      </div>
      {(kind === "rack" || kind === "sample") && <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={opts.include_location} onChange={(e) => setOpts({ ...opts, include_location: e.target.checked })} /> Incluir la ubicación actual</label>}
      <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={opts.sheet} onChange={(e) => setOpts({ ...opts, sheet: e.target.checked })} /> Hoja carta (varias por página)</label>
      <ErrorNote>{error}</ErrorNote>
      <Button onClick={print} disabled={busy || (kind !== "sample" && !ids.length)}><Printer size={14} /> Generar PDF</Button>
    </div>
  );
}
