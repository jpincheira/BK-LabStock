import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus } from "lucide-react";
import { useState } from "react";
import { api } from "../api";
import { ACTIVE_FIELD, activeFilter, CrudPage } from "../components/CrudPage";
import { ActiveBadge, Button, ErrorNote, PageHeader, useToast } from "../ui";

function ExitReasons({ code = "motivos_egreso", title = "Motivos de egreso", subtitle = "Los motivos usados en movimientos históricos se desactivan; no se eliminan.", noun = "motivo", withDisposal = true }: { code?: string; title?: string; subtitle?: string; noun?: string; withDisposal?: boolean }) {
  const qc = useQueryClient();
  const toast = useToast();
  const q = useQuery({ queryKey: ["option-lists", code], queryFn: () => api(`/option-lists/${code}/`) });
  const [label, setLabel] = useState("");
  const [disposal, setDisposal] = useState(false);
  const [error, setError] = useState("");
  const refresh = () => qc.invalidateQueries({ queryKey: ["option-lists"] });
  const add = async () => {
    try {
      const code = label.trim().toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, "").replace(/[^a-z0-9]+/g, "_").replace(/^_|_$/g, "");
      await api("/option-items/", { method: "POST", body: { option_list: q.data.id, code, label: label.trim(), position: q.data.items.length, behavior: disposal ? { disposal: true } : {} } });
      setLabel(""); setDisposal(false); setError(""); refresh(); toast("ok", "Elemento agregado.");
    } catch (e) { setError((e as Error).message); }
  };
  const toggle = async (item: any) => { await api(`/option-items/${item.id}/`, { method: "PATCH", body: { is_active: !item.is_active } }); refresh(); };
  if (q.isError) return <ErrorNote>Primero cargue los catálogos base desde Configuración.</ErrorNote>;
  return (
    <section>
      <PageHeader title={title} subtitle={subtitle} />
      <div className="card divide-y divide-slate-100 dark:divide-slate-800">
        {(q.data?.items ?? []).map((i: any) => (
          <div key={i.id} className="flex items-center justify-between px-4 py-2 text-sm">
            <span>{i.label}{i.behavior?.disposal && <span className="ml-2 text-xs text-slate-500">(baja de inventario: requiere permiso)</span>}</span>
            <span className="flex items-center gap-3"><ActiveBadge active={i.is_active} /><Button variant="ghost" onClick={() => toggle(i)}>{i.is_active ? "Desactivar" : "Activar"}</Button></span>
          </div>
        ))}
        <div className="flex flex-wrap items-center gap-2 px-4 py-3">
          <input className="input max-w-xs" placeholder={`Nuevo ${noun}`} aria-label={`Nuevo ${noun}`} value={label} onChange={(e) => setLabel(e.target.value)} />
          {withDisposal && <label className="flex items-center gap-1.5 text-sm"><input type="checkbox" checked={disposal} onChange={(e) => setDisposal(e.target.checked)} />Es una baja de inventario</label>}
          <Button disabled={!label.trim()} onClick={add}><Plus size={16} />Agregar</Button>
        </div>
      </div>
      <div className="mt-2"><ErrorNote>{error}</ErrorNote></div>
    </section>
  );
}

function LabelFields({ value, onChange, kind }: { value: string[] | undefined; onChange: (v: string[]) => void; kind: string }) {
  const q = useQuery({ queryKey: ["label-fields"], queryFn: () => api("/label-templates/fields/") });
  const opts: { value: string; label: string }[] = q.data?.[kind || "lot"] ?? [];
  const list = (value ?? []).filter((v) => opts.some((o) => o.value === v));
  return (
    <div className="space-y-1 rounded-md border border-slate-300 p-2 text-sm dark:border-slate-700">
      <p className="text-xs text-slate-500">Se imprimen en el orden en que se marcan, bajo el nombre del producto o de la ubicación.</p>
      <div className="flex flex-wrap gap-x-4 gap-y-1">
        {opts.map((o) => (
          <label key={o.value} className="flex items-center gap-1.5">
            <input type="checkbox" checked={list.includes(o.value)} onChange={(e) => onChange(e.target.checked ? [...list, o.value] : list.filter((x) => x !== o.value))} />
            {o.label}{list.includes(o.value) && <span className="text-xs text-slate-500">({list.indexOf(o.value) + 1})</span>}
          </label>
        ))}
      </div>
    </div>
  );
}

export default function Lists() {
  return (
    <div className="space-y-10">
      <CrudPage<any> title="Categorías" subtitle="Categorías y subcategorías de productos." resource="categories" managePerm="catalogs.manage" filterKey="categories" newLabel="Nueva categoría" extraFilters={activeFilter}
        columns={[{ header: "Categoría", cell: (r) => r.full_name }, { header: "Estado", cell: (r) => <ActiveBadge active={r.is_active} /> }]}
        fields={[{ name: "name", label: "Nombre", required: true }, { name: "parent", label: "Categoría superior", type: "select", resource: "categories", optionLabel: (c) => c.full_name }, { name: "expiry_alert_days", label: "Anticipación de alerta de vencimiento (días)", type: "number", step: "1", hint: "Vacío: hereda de la categoría superior o de la configuración." }, ACTIVE_FIELD]} />
      <CrudPage<any> title="Unidades de medida" resource="units" managePerm="catalogs.manage" filterKey="units" newLabel="Nueva unidad"
        columns={[{ header: "Código", cell: (r) => <span className="font-mono">{r.code}</span> }, { header: "Nombre", cell: (r) => r.name }, { header: "Estado", cell: (r) => <ActiveBadge active={r.is_active} /> }]}
        fields={[{ name: "code", label: "Código", required: true }, { name: "name", label: "Nombre", required: true }, ACTIVE_FIELD]} />
      <CrudPage<any> title="Plantillas de etiqueta" subtitle="Tamaño, códigos y datos de las etiquetas de lotes y ubicaciones. La predeterminada se propone al imprimir." resource="label-templates" managePerm="catalogs.manage" filterKey="label-templates" newLabel="Nueva plantilla"
        columns={[{ header: "Nombre", cell: (r) => <span>{r.name}{r.is_default && <span className="ml-2 text-xs text-primary">Predeterminada</span>}</span> }, { header: "Tipo", cell: (r) => r.kind_label }, { header: "Tamaño", cell: (r) => `${Number(r.width_mm)} × ${Number(r.height_mm)} mm${r.sheet ? " · hoja A4" : ""}` }, { header: "Estado", cell: (r) => <ActiveBadge active={r.is_active} /> }]}
        fields={[
          { name: "name", label: "Nombre", required: true },
          { name: "kind", label: "Tipo", type: "select", options: [{ value: "lot", label: "Lote" }, { value: "location", label: "Ubicación" }], default: "lot", required: true },
          { name: "width_mm", label: "Ancho (mm)", type: "number", default: "50", required: true },
          { name: "height_mm", label: "Alto (mm)", type: "number", default: "25", required: true },
          { name: "font_size", label: "Tamaño de letra (pt)", type: "number", hint: "Vacío: automático según el alto." },
          { name: "header", label: "Texto superior", hint: "Opcional, p. ej. el nombre del laboratorio." },
          { name: "fields", label: "Datos impresos", type: "custom", default: ["lot_number", "expiry"], render: (v, set, all) => <LabelFields value={v} onChange={set} kind={all.kind} /> },
          { name: "show_qr", label: "Código QR", type: "checkbox", default: true },
          { name: "show_barcode", label: "Código de barras lineal (si cabe)", type: "checkbox", default: true },
          { name: "sheet", label: "Hoja A4 (impresora convencional)", type: "checkbox" },
          { name: "is_default", label: "Predeterminada para su tipo", type: "checkbox" },
          ACTIVE_FIELD,
        ]} />
      <ExitReasons />
      <ExitReasons code="equipos" title="Equipos y metodologías" subtitle="Opcional. Si hay elementos activos, la pantalla de consumos permite indicar en qué equipo o metodología se usó el reactivo (informe y estadística por equipo)." noun="equipo o metodología" withDisposal={false} />
    </div>
  );
}
