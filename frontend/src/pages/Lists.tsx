import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowDown, ArrowUp, Plus, Search } from "lucide-react";
import { ReactNode, useState } from "react";
import { api } from "../api";
import { ACTIVE_FIELD, cleanValues, CrudPage, FieldDef, FormFields } from "../components/CrudPage";
import { useList } from "../hooks";
import { ActiveBadge, Button, ErrorNote, Modal, PageHeader, useConfirm, useToast } from "../ui";

interface ListManagerProps {
  title: string;
  subtitle?: string;
  resource: string;
  params?: Record<string, any>;
  /** Campos del formulario de alta y edición. */
  fields: FieldDef[];
  /** Valores del formulario a partir de un registro (edición) o vacíos (alta). */
  fromRow?: (row: any | null) => Record<string, any>;
  /** Cuerpo enviado a la API a partir de los valores del formulario. */
  toBody?: (values: Record<string, any>, row: any | null) => Record<string, any>;
  display: (row: any) => ReactNode;
  /** Texto en que se busca. */
  text: (row: any) => string;
  /** Orden de presentación y grupo de hermanos para reordenar (por defecto, todos). */
  arrange?: (rows: any[]) => { row: any; depth: number; siblings: any[] }[];
  extraActions?: (row: any, refresh: () => void) => ReactNode;
  noun: string;
}

/** Administración de una lista: agregar, modificar, desactivar, reactivar, eliminar sin dependencias,
 * reordenar, buscar y consultar los registros asociados. */
function ListManager({ title, subtitle, resource, params = {}, fields, fromRow, toBody, display, text, arrange, extraActions, noun }: ListManagerProps) {
  const qc = useQueryClient();
  const toast = useToast();
  const [confirm, confirmNode] = useConfirm();
  const q = useList<any>(resource, { page_size: 500, ...params });
  const rows: any[] = q.data?.results ?? [];
  const [search, setSearch] = useState("");
  const [editing, setEditing] = useState<any | undefined>(undefined);
  const [values, setValues] = useState<Record<string, any>>({});
  const [usage, setUsage] = useState<any>(null);
  const [error, setError] = useState("");
  const [formError, setFormError] = useState("");
  const refresh = () => { qc.invalidateQueries({ queryKey: [resource] }); qc.invalidateQueries({ queryKey: ["option-lists"] }); };
  const norm = (x: string) => x.toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "");
  const arranged = (arrange ?? ((r: any[]) => r.map((row) => ({ row, depth: 0, siblings: r }))))(rows);
  const visible = search ? arranged.filter((a) => norm(text(a.row)).includes(norm(search))) : arranged;

  const open = (row: any | null) => {
    const base: Record<string, any> = {};
    for (const f of fields) base[f.name] = row ? row[f.name] : f.default ?? (f.type === "checkbox" ? false : "");
    setValues({ ...base, ...(fromRow ? fromRow(row) : {}) });
    setFormError("");
    setEditing(row);
  };
  const save = async () => {
    try {
      const clean = cleanValues(fields, values, !!editing);
      const body = toBody ? toBody({ ...values, ...clean }, editing) : clean;
      if (editing) await api(`/${resource}/${editing.id}/`, { method: "PATCH", body });
      else await api(`/${resource}/`, { method: "POST", body });
      toast("ok", editing ? "Cambios guardados." : `${noun[0].toUpperCase()}${noun.slice(1)} agregado/a.`);
      setEditing(undefined); refresh();
    } catch (e) { setFormError((e as Error).message); }
  };
  const act = async (fn: () => Promise<any>, ok: string) => {
    try { await fn(); toast("ok", ok); setError(""); refresh(); } catch (e) { setError((e as Error).message); }
  };
  const move = (a: { row: any; siblings: any[] }, delta: number) => {
    const ids = a.siblings.map((r) => r.id);
    const i = ids.indexOf(a.row.id), j = i + delta;
    if (j < 0 || j >= ids.length) return;
    [ids[i], ids[j]] = [ids[j], ids[i]];
    act(() => api(`/${resource}/reorder/`, { method: "POST", body: { ids } }), "Orden actualizado.");
  };
  const remove = async (row: any) => {
    if (!(await confirm(`¿Eliminar «${text(row)}»? Solo es posible si no tiene registros asociados; si los tiene, desactívelo.`, "Eliminar"))) return;
    act(() => api(`/${resource}/${row.id}/`, { method: "DELETE" }), "Eliminado.");
  };
  const showUsage = async (row: any) => {
    try { setUsage(await api(`/${resource}/${row.id}/usage/`)); } catch (e) { setError((e as Error).message); }
  };
  return (
    <section>
      {confirmNode}
      <PageHeader title={title} subtitle={subtitle}>
        <Button onClick={() => open(null)}><Plus size={16} />Agregar {noun}</Button>
      </PageHeader>
      <div className="mb-2 flex items-center gap-2">
        <div className="relative w-full max-w-xs">
          <Search size={15} className="pointer-events-none absolute left-2.5 top-2.5 text-slate-400" />
          <input className="input pl-8" placeholder={`Buscar ${noun}`} aria-label={`Buscar en ${title}`} value={search} onChange={(e) => setSearch(e.target.value)} />
        </div>
        <span className="text-xs text-slate-500">{rows.length} opciones · {rows.filter((r) => r.is_active).length} activas</span>
      </div>
      {error && <div className="mb-2"><ErrorNote>{error}</ErrorNote></div>}
      <div className="card divide-y divide-slate-100 dark:divide-slate-800">
        {visible.map((a) => {
          const pos = a.siblings.findIndex((r) => r.id === a.row.id);
          return (
            <div key={a.row.id} className="flex flex-wrap items-center justify-between gap-2 px-4 py-2 text-sm" style={{ paddingLeft: 16 + a.depth * 24 }}>
              <span className={a.row.is_active ? "" : "text-slate-500"}>{display(a.row)}</span>
              <span className="flex flex-wrap items-center gap-1">
                <ActiveBadge active={a.row.is_active} />
                {!search && <>
                  <button type="button" className="rounded p-1 text-slate-500 hover:bg-slate-100 disabled:opacity-30 dark:hover:bg-slate-800" aria-label="Subir" title="Subir" disabled={pos <= 0} onClick={() => move(a, -1)}><ArrowUp size={15} /></button>
                  <button type="button" className="rounded p-1 text-slate-500 hover:bg-slate-100 disabled:opacity-30 dark:hover:bg-slate-800" aria-label="Bajar" title="Bajar" disabled={pos >= a.siblings.length - 1} onClick={() => move(a, 1)}><ArrowDown size={15} /></button>
                </>}
                <Button variant="ghost" onClick={() => open(a.row)}>Modificar</Button>
                <Button variant="ghost" onClick={() => act(() => api(`/${resource}/${a.row.id}/`, { method: "PATCH", body: { is_active: !a.row.is_active } }), a.row.is_active ? "Desactivado: ya no se ofrece en asignaciones nuevas." : "Reactivado.")}>{a.row.is_active ? "Desactivar" : "Reactivar"}</Button>
                <Button variant="ghost" onClick={() => showUsage(a.row)}>Registros asociados</Button>
                {extraActions?.(a.row, refresh)}
                <Button variant="ghost" className="text-red-700" onClick={() => remove(a.row)}>Eliminar</Button>
              </span>
            </div>
          );
        })}
        {!visible.length && <p className="px-4 py-3 text-sm text-slate-500">{rows.length ? "Sin coincidencias." : q.isError ? "No fue posible cargar la lista." : "Lista vacía."}</p>}
      </div>
      {editing !== undefined && (
        <Modal title={editing ? `Modificar ${noun}` : `Agregar ${noun}`} onClose={() => setEditing(undefined)}>
          <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); save(); }}>
            <FormFields fields={fields} values={values} editing={!!editing} onChange={(n, v) => setValues((s) => ({ ...s, [n]: v }))} />
            <ErrorNote>{formError}</ErrorNote>
            <div className="flex justify-end gap-2"><Button variant="secondary" onClick={() => setEditing(undefined)}>Cancelar</Button><Button type="submit">Guardar</Button></div>
          </form>
        </Modal>
      )}
      {usage && (
        <Modal title={`Registros asociados · ${usage.name}`} onClose={() => setUsage(null)} wide>
          {usage.total ? (
            <div className="space-y-3 text-sm">
              {usage.relations.map((r: any) => (
                <div key={r.label}>
                  <h3 className="font-semibold">{r.label} ({r.count})</h3>
                  <ul className="ml-5 list-disc text-slate-700 dark:text-slate-300">{r.items.map((x: string, i: number) => <li key={i}>{x}</li>)}</ul>
                  {r.count > r.items.length && <p className="text-xs text-slate-500">… y {r.count - r.items.length} más.</p>}
                </div>
              ))}
              <p className="text-xs text-slate-500">Con registros asociados no puede eliminarse; desactívela para que no se ofrezca en asignaciones nuevas. Al cambiar su nombre, el cambio se ve en todos los registros.</p>
            </div>
          ) : <p className="text-sm">Sin registros asociados: puede eliminarse.</p>}
        </Modal>
      )}
    </section>
  );
}

/** Lista de Categorías y listas (tabla OptionList), por su código. */
function OptionListManager({ code, title, subtitle, noun, extraFields = [], fromRow, toBody, display, moveTo }: { code: string; title: string; subtitle?: string; noun: string; extraFields?: FieldDef[]; fromRow?: (row: any | null) => Record<string, any>; toBody?: (v: Record<string, any>, row: any | null) => Record<string, any>; display?: (row: any) => ReactNode; moveTo?: { code: string; label: string } }) {
  const lst = useQuery({ queryKey: ["option-lists", code], queryFn: () => api(`/option-lists/${code}/`) });
  const toast = useToast();
  if (lst.isError) return <section><PageHeader title={title} /><ErrorNote>Primero cargue los catálogos base desde Configuración.</ErrorNote></section>;
  if (!lst.data) return null;
  return (
    <ListManager title={title} subtitle={subtitle} resource="option-items" params={{ option_list__code: code }} noun={noun}
      fields={[{ name: "label", label: "Nombre", required: true }, ...extraFields]}
      fromRow={fromRow}
      toBody={(v, row) => ({ ...(toBody ? toBody(v, row) : { label: v.label }), ...(row ? {} : { option_list: lst.data.id }) })}
      text={(r) => r.label} display={display ?? ((r) => r.label)}
      extraActions={moveTo ? (row, refresh) => (
        <Button variant="ghost" onClick={async () => {
          try { await api(`/option-items/${row.id}/move/`, { method: "POST", body: { to: moveTo.code } }); toast("ok", `Movido a ${moveTo.label} con sus asociaciones.`); refresh(); }
          catch (e) { toast("error", (e as Error).message); }
        }}>Mover a {moveTo.label}</Button>
      ) : undefined} />
  );
}

const num = (v: any) => (v === "" || v === null || v === undefined ? null : Number(v));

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
      <ListManager title="Categorías y subcategorías" subtitle="Una subcategoría es una categoría que depende de otra. El reactivo guarda la más específica." resource="categories" noun="categoría"
        fields={[{ name: "name", label: "Nombre", required: true }, { name: "parent", label: "Categoría superior (para crear una subcategoría)", type: "combo", resource: "categories", optionLabel: (c) => c.full_name }, { name: "expiry_alert_days", label: "Anticipación de alerta de vencimiento (días)", type: "number", step: "1", hint: "Vacío: hereda de la categoría superior o de la configuración." }, ACTIVE_FIELD]}
        text={(r) => r.full_name} display={(r) => (r.parent ? r.name : <b>{r.name}</b>)}
        arrange={(rows) => {
          const out: { row: any; depth: number; siblings: any[] }[] = [];
          const walk = (parent: number | null, depth: number) => {
            const sib = rows.filter((r) => (r.parent ?? null) === parent);
            for (const r of sib) { out.push({ row: r, depth, siblings: sib }); walk(r.id, depth + 1); }
          };
          walk(null, 0);
          return out;
        }} />
      <ListManager title="Unidades de medida" resource="units" noun="unidad"
        fields={[{ name: "code", label: "Código", required: true }, { name: "name", label: "Nombre", required: true }, ACTIVE_FIELD]}
        text={(r) => `${r.code} ${r.name}`} display={(r) => <span><span className="font-mono">{r.code}</span> · {r.name}</span>} />
      <OptionListManager code="temperaturas_almacenamiento" title="Temperaturas de almacenamiento" noun="temperatura"
        subtitle="Opciones del campo «Temperatura de almacenamiento» del catálogo. Con límites numéricos se verifica que la ubicación de destino sea compatible."
        extraFields={[{ name: "temp_min", label: "Temperatura mínima (°C)", type: "number", hint: "Opcional." }, { name: "temp_max", label: "Temperatura máxima (°C)", type: "number", hint: "Opcional. Para una temperatura específica indique un rango tolerado (p. ej. -25 a -15 para -20 °C)." }]}
        fromRow={(r) => ({ temp_min: r?.behavior?.temp_min ?? "", temp_max: r?.behavior?.temp_max ?? "" })}
        toBody={(v, r) => ({ label: v.label, behavior: { ...(r?.behavior ?? {}), temp_min: num(v.temp_min), temp_max: num(v.temp_max) } })}
        display={(r) => <span>{r.label}{(r.behavior?.temp_min != null || r.behavior?.temp_max != null) && <span className="ml-2 text-xs text-slate-500">límites: {r.behavior?.temp_min ?? "…"} a {r.behavior?.temp_max ?? "…"} °C</span>}</span>} />
      <OptionListManager code="equipos" title="Equipos" noun="equipo" moveTo={{ code: "metodologias", label: "Metodologías" }}
        subtitle="Opciones de «Equipos compatibles» del catálogo. También se ofrecen al registrar un consumo (informe de consumo por equipo)." />
      <OptionListManager code="metodologias" title="Metodologías" noun="metodología" moveTo={{ code: "equipos", label: "Equipos" }}
        subtitle="Opciones de «Metodologías asociadas» del catálogo. También se ofrecen al registrar un consumo." />
      <OptionListManager code="motivos_ingreso" title="Motivos de ingreso" noun="motivo" subtitle="Motivo opcional al registrar un ingreso." />
      <OptionListManager code="motivos_egreso" title="Motivos de egreso" noun="motivo" subtitle="Los motivos usados en movimientos históricos se desactivan; no se eliminan."
        extraFields={[{ name: "disposal", label: "Es una baja de inventario (requiere permiso)", type: "checkbox" }]}
        fromRow={(r) => ({ disposal: !!r?.behavior?.disposal })}
        toBody={(v, r) => ({ label: v.label, behavior: { ...(r?.behavior ?? {}), disposal: !!v.disposal } })}
        display={(r) => <span>{r.label}{r.behavior?.disposal && <span className="ml-2 text-xs text-slate-500">(baja de inventario: requiere permiso)</span>}</span>} />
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
      <p className="text-sm text-slate-500">Las marcas y los proveedores se administran en Abastecimiento → Marcas y Abastecimiento → Proveedores.</p>
    </div>
  );
}
