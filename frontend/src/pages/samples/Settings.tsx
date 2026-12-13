import { useQuery } from "@tanstack/react-query";
import { Save } from "lucide-react";
import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { api } from "../../api";
import { useAuth } from "../../auth";
import { ACTIVE_FIELD, activeFilter, CrudPage } from "../../components/CrudPage";
import { Button, ErrorNote, Field, PageHeader, StateBadge, useToast } from "../../ui";
import { useInvalidateSamples, useSamplesOptions } from "./common";

const fmtDate = (f: string, d: Date) => {
  const dd = String(d.getDate()).padStart(2, "0"), mm = String(d.getMonth() + 1).padStart(2, "0"), yyyy = String(d.getFullYear());
  return f.replace("DD", dd).replace("MM", mm).replace("YYYY", yyyy).replace("YY", yyyy.slice(2));
};

/** Configuración del módulo: activación, identificador de racks, escaneo, alertas y catálogos. */
export default function SamplesSettings() {
  const [sp, setSp] = useSearchParams();
  const { can } = useAuth();
  const tab = sp.get("tab") ?? "general";
  const tabs: [string, string][] = [["general", "General"], ["types", "Tipos de muestra"], ["containers", "Tipos de recipiente"], ["policies", "Políticas de conservación"]];
  return (
    <div>
      <div className="mb-3 inline-flex flex-wrap rounded-md border border-slate-300 dark:border-slate-700">
        {tabs.map(([k, l]) => <button key={k} onClick={() => setSp({ tab: k })} className={`px-3 py-1.5 text-sm ${tab === k ? "bg-primary text-white" : ""}`}>{l}</button>)}
      </div>
      {tab === "general" && <General editable={can("samples.configure")} />}
      {tab === "types" && <CrudPage<any> title="Tipos de muestra" subtitle="Catálogo configurable. La temperatura indicada se valida contra la del rack de destino." resource="samples/sample-types" managePerm="samples.configure" filterKey="samples-types" newLabel="Nuevo tipo" invalidate={["samples-options"]} extraFilters={activeFilter}
        columns={[
          { header: "Código", cell: (r) => <span className="font-mono">{r.code}</span> },
          { header: "Nombre", cell: (r) => r.name },
          { header: "Temperatura requerida", cell: (r) => r.temp_min == null && r.temp_max == null ? "—" : `${r.temp_min ?? "−∞"} a ${r.temp_max ?? "+∞"} °C` },
          { header: "Estado", cell: (r) => <StateBadge state={r.is_active ? "active" : "inactive"} /> },
        ]}
        fields={[
          { name: "code", label: "Código", required: true }, { name: "name", label: "Nombre", required: true },
          { name: "temp_min", label: "Temperatura mínima (°C)", type: "number", step: "0.1" }, { name: "temp_max", label: "Temperatura máxima (°C)", type: "number", step: "0.1" },
          { name: "color", label: "Color", type: "color" }, { name: "position", label: "Orden", type: "number", default: 0 }, ACTIVE_FIELD,
        ]} />}
      {tab === "containers" && <CrudPage<any> title="Tipos de recipiente" subtitle="Tubos y recipientes. Si un rack indica su tipo, solo acepta muestras compatibles." resource="samples/container-types" managePerm="samples.configure" filterKey="samples-containers" newLabel="Nuevo tipo" invalidate={["samples-options"]} extraFilters={activeFilter}
        columns={[
          { header: "Código", cell: (r) => <span className="font-mono">{r.code}</span> },
          { header: "Nombre", cell: (r) => r.name },
          { header: "Volumen (mL)", cell: (r) => r.volume_ml ?? "—" },
          { header: "Diámetro (mm)", cell: (r) => r.diameter_mm ?? "—" },
          { header: "Estado", cell: (r) => <StateBadge state={r.is_active ? "active" : "inactive"} /> },
        ]}
        fields={[
          { name: "code", label: "Código", required: true }, { name: "name", label: "Nombre", required: true },
          { name: "volume_ml", label: "Volumen (mL)", type: "number", step: "0.01" }, { name: "diameter_mm", label: "Diámetro (mm)", type: "number", step: "0.01" },
          { name: "position", label: "Orden", type: "number", default: 0 }, ACTIVE_FIELD,
        ]} />}
      {tab === "policies" && <CrudPage<any> title="Políticas de conservación" subtitle="Plazos definidos por el laboratorio. Se aplica la política más específica (más criterios coincidentes). Ninguna muestra se elimina automáticamente." resource="samples/policies" managePerm="samples.retention_manage" filterKey="samples-policies" newLabel="Nueva política" invalidate={["samples-options"]} extraFilters={activeFilter}
        columns={[
          { header: "Nombre", cell: (r) => r.name },
          { header: "Criterios", cell: (r) => <span className="text-xs">{[r.sample_type_name, r.section_name, r.container_type_name, r.temperature_label].filter(Boolean).join(" · ") || "Todas las muestras"}</span> },
          { header: "Conservación", cell: (r) => (r.days == null ? "Indefinida" : `${r.days} días`) },
          { header: "Aviso", cell: (r) => `${r.warn_days} días antes` },
          { header: "Estado", cell: (r) => <StateBadge state={r.is_active ? "active" : "inactive"} /> },
        ]}
        fields={[
          { name: "name", label: "Nombre", required: true },
          { name: "days", label: "Días de conservación", type: "number", hint: "Vacío: conservación indefinida." },
          { name: "warn_days", label: "Avisar con anticipación (días)", type: "number", default: 7 },
          { name: "sample_type", label: "Tipo de muestra", type: "select", resource: "samples/sample-types" },
          { name: "section", label: "Sección", type: "select", resource: "sections" },
          { name: "container_type", label: "Tipo de recipiente", type: "select", resource: "samples/container-types" },
          { name: "temperature_label", label: "Temperatura de almacenamiento", placeholder: "−20 °C" },
          { name: "notes", label: "Observaciones", type: "textarea" }, ACTIVE_FIELD,
        ]} />}
    </div>
  );
}

function General({ editable }: { editable: boolean }) {
  const toast = useToast();
  const inv = useInvalidateSamples();
  const o = useSamplesOptions();
  const q = useQuery({ queryKey: ["samples-config"], queryFn: () => api<any>("/samples/config/") });
  const [v, setV] = useState<any>(null);
  const [error, setError] = useState("");
  useEffect(() => { if (q.data) setV({ ...q.data, occupancy_thresholds: (q.data.occupancy_thresholds ?? []).join(", ") }); }, [q.data]);
  if (!v) return <p className="text-slate-500">Cargando…</p>;
  const set = (k: string) => (e: any) => setV({ ...v, [k]: e.target.type === "checkbox" ? e.target.checked : e.target.value });
  const sec = o?.sections[0];
  const today = q.data.today ? new Date(`${q.data.today}T12:00:00`) : new Date();
  const digits = Math.max(1, Math.min(6, Number(v.rack_digits) || 3));
  const preview = [v.rack_prefix, fmtDate(v.rack_date_format, today), sec ? (v.rack_section_label === "code" ? sec.code : sec.name) : "Sección", "1".padStart(digits, "0"), v.rack_suffix].filter(Boolean).join(v.rack_separator ?? " ");
  const save = async () => {
    setError("");
    try {
      const keys = ["enabled", "rack_date_format", "rack_separator", "rack_section_label", "rack_digits", "rack_prefix", "rack_suffix", "rack_barcode_prefix", "default_fill_mode", "barcode_min_length", "barcode_max_length", "barcode_pattern", "repeat_window_seconds", "lock_timeout_minutes", "sound", "discard_warn_days"];
      const body: any = Object.fromEntries(keys.map((k) => [k, v[k]]));
      body.occupancy_thresholds = String(v.occupancy_thresholds).split(/[,; ]+/).filter(Boolean).map(Number);
      await api("/samples/config/", { method: "PATCH", body });
      toast("ok", "Configuración guardada."); inv(); q.refetch();
    } catch (e) { setError((e as Error).message); }
  };
  return (
    <div className="max-w-4xl">
      <PageHeader title="Configuración de almacenamiento de muestras" subtitle="Los cambios quedan registrados en la auditoría." />
      <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); save(); }}>
        <fieldset disabled={!editable} className="space-y-4">
          <div className="card p-4">
            <label className="flex items-start gap-2"><input type="checkbox" className="mt-1" checked={!!v.enabled} onChange={set("enabled")} />
              <span><b>Módulo activo</b><br /><span className="text-xs text-slate-500">Si se desactiva, el menú «Almacenamiento de muestras» se oculta y la API del módulo responde «módulo desactivado». Los datos se conservan.</span></span></label>
          </div>
          <div className="card space-y-3 p-4">
            <h3 className="font-semibold">Identificador de los racks</h3>
            <div className="grid gap-3 sm:grid-cols-3">
              <Field label="Formato de fecha"><select className="input" value={v.rack_date_format} onChange={set("rack_date_format")}>{(q.data.date_formats ?? []).map((f: string) => <option key={f} value={f}>{f}</option>)}</select></Field>
              <Field label="Sección como"><select className="input" value={v.rack_section_label} onChange={set("rack_section_label")}><option value="name">Nombre</option><option value="code">Código</option></select></Field>
              <Field label="Dígitos del correlativo"><input type="number" min={1} max={6} className="input" value={v.rack_digits} onChange={set("rack_digits")} /></Field>
              <Field label="Separador"><input className="input" value={v.rack_separator} onChange={set("rack_separator")} maxLength={3} /></Field>
              <Field label="Prefijo"><input className="input" value={v.rack_prefix} onChange={set("rack_prefix")} maxLength={20} /></Field>
              <Field label="Sufijo"><input className="input" value={v.rack_suffix} onChange={set("rack_suffix")} maxLength={20} /></Field>
              <Field label="Prefijo del código de barras"><input className="input" value={v.rack_barcode_prefix} onChange={set("rack_barcode_prefix")} maxLength={6} /></Field>
            </div>
            <div className="rounded-md bg-slate-50 p-3 text-sm dark:bg-slate-800/50">Vista previa: <b>{preview}</b> <span className="text-xs text-slate-500">(la fecha usa la zona horaria configurada; el correlativo es por sección y día, nunca se reutiliza)</span></div>
          </div>
          <div className="card space-y-3 p-4">
            <h3 className="font-semibold">Escaneo</h3>
            <div className="grid gap-3 sm:grid-cols-3">
              <Field label="Estrategia de llenado predeterminada"><select className="input" value={v.default_fill_mode} onChange={set("default_fill_mode")}><option value="sequential">Secuencial estricta</option><option value="reuse">Reutilizar espacios libres</option></select></Field>
              <Field label="Largo mínimo del código"><input type="number" className="input" value={v.barcode_min_length} onChange={set("barcode_min_length")} /></Field>
              <Field label="Largo máximo del código"><input type="number" className="input" value={v.barcode_max_length} onChange={set("barcode_max_length")} /></Field>
              <Field label="Formato del código (expresión regular, opcional)" className="sm:col-span-3"><input className="input font-mono" value={v.barcode_pattern} onChange={set("barcode_pattern")} placeholder="^[0-9]{6,12}$" /></Field>
              <Field label="Ventana de lectura repetida (segundos)"><input type="number" className="input" value={v.repeat_window_seconds} onChange={set("repeat_window_seconds")} /></Field>
              <Field label="Liberar rack sin actividad tras (minutos)"><input type="number" className="input" value={v.lock_timeout_minutes} onChange={set("lock_timeout_minutes")} /></Field>
              <label className="flex items-center gap-2 self-end py-2 text-sm"><input type="checkbox" checked={!!v.sound} onChange={set("sound")} /> Confirmación sonora</label>
            </div>
          </div>
          <div className="card space-y-3 p-4">
            <h3 className="font-semibold">Alertas</h3>
            <div className="grid gap-3 sm:grid-cols-2">
              <Field label="Umbrales de ocupación (%)" hint="Separados por coma. El mayor se muestra como crítico."><input className="input" value={v.occupancy_thresholds} onChange={set("occupancy_thresholds")} /></Field>
              <Field label="Avisar descarte con anticipación (días)"><input type="number" className="input" value={v.discard_warn_days} onChange={set("discard_warn_days")} /></Field>
            </div>
          </div>
        </fieldset>
        <ErrorNote>{error}</ErrorNote>
        {editable && <Button type="submit"><Save size={14} /> Guardar configuración</Button>}
      </form>
    </div>
  );
}
