/** Campos personalizados y diseño de formularios con arrastrar y soltar (36.2–36.5). */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Archive, Copy, Eye, GripVertical, Pencil, Plus, RotateCcw } from "lucide-react";
import { useEffect, useState } from "react";
import { api, ApiError } from "../../api";
import { CustomFieldsForm, FieldDefinition } from "../../custom";
import { validate as validateFormula } from "../../formula";
import { useOptions } from "../../hooks";
import { Button, ErrorNote, Field, Modal, useToast } from "../../ui";

interface Catalog { entities: { code: string; label: string }[]; types: { code: string; label: string }[]; variables: string[]; functions: { name: string; help: string }[] }
interface Group { name: string; kind?: "section" | "tab" | "collapsible"; columns?: number; instructions?: string }

const BLANK: Partial<FieldDefinition> = {
  key: "", label: "", description: "", help_text: "", field_type: "text", required: false, default: null, group: "", position: 0, width: 1,
  options: [], option_list: null, validation: {}, formula: "", relation_entity: "", table_columns: [], visible_if: "", required_if: "",
  read_perm: "", edit_perm: "", sections: [], categories: [], show_in_list: false, filterable: false, in_reports: true, in_labels: false,
  hidden: false, is_active: true,
};

const slug = (s: string) => s.normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_+|_+$/g, "").replace(/^(\d)/, "c_$1").slice(0, 60);

function FormulaInput({ label, value, onChange, entity, hint, catalog }: { label: string; value: string; onChange: (v: string) => void; entity: string; hint: string; catalog?: Catalog }) {
  const [result, setResult] = useState<string>("");
  const local = value?.trim() ? validateFormula(value) : null;
  const test = async () => {
    const r = await api("/custom-fields/check-formula/", { method: "POST", body: { formula: value, entity } });
    setResult(r.ok ? `Válida. Usa: ${r.variables.join(", ") || "—"}${r.sample_result !== undefined ? ` · con valores vacíos da: ${JSON.stringify(r.sample_result)}` : ""}` : `Error: ${r.error}`);
  };
  return (
    <Field label={label} hint={hint} className="sm:col-span-2">
      <div className="flex gap-2">
        <input className="input font-mono" value={value ?? ""} onChange={(e) => { onChange(e.target.value); setResult(""); }} list={`vars-${entity}`} />
        <Button variant="secondary" onClick={test} disabled={!value?.trim()}>Probar</Button>
      </div>
      {local && <span className="mt-1 block text-xs text-red-600">{local}</span>}
      {result && <span className={`mt-1 block text-xs ${result.startsWith("Error") ? "text-red-600" : "text-green-700"}`}>{result}</span>}
      {catalog && <details className="mt-1 text-xs text-slate-500"><summary className="cursor-pointer">Campos y funciones disponibles</summary>
        <p className="mt-1"><b>Campos:</b> {catalog.variables.join(", ")}</p>
        <ul className="mt-1 list-disc pl-5">{catalog.functions.map((f) => <li key={f.name}><code>{f.name}</code>: {f.help}</li>)}</ul>
        <p className="mt-1">Operadores: + − * / %, = ≠ (!=) &lt; &gt; &lt;= &gt;=, y, o, no. Textos entre comillas.</p>
      </details>}
    </Field>
  );
}

function OptionsEditor({ value, onChange }: { value: { value: string; label: string; color?: string }[]; onChange: (v: any[]) => void }) {
  return (
    <div className="space-y-1 sm:col-span-2">
      <span className="block text-sm font-medium">Opciones</span>
      {value.map((o, i) => (
        <div key={i} className="flex gap-2">
          <input className="input" placeholder="Texto visible" value={o.label} onChange={(e) => onChange(value.map((x, j) => (j === i ? { ...x, label: e.target.value, value: x.value || slug(e.target.value) } : x)))} aria-label="Texto de la opción" />
          <input className="input w-40 font-mono" placeholder="valor" value={o.value} onChange={(e) => onChange(value.map((x, j) => (j === i ? { ...x, value: e.target.value } : x)))} aria-label="Valor interno" />
          <input type="color" className="h-10 w-12" value={o.color || "#64748b"} onChange={(e) => onChange(value.map((x, j) => (j === i ? { ...x, color: e.target.value } : x)))} aria-label="Color" />
          <Button variant="ghost" onClick={() => onChange(value.filter((_, j) => j !== i))} aria-label="Quitar opción">×</Button>
        </div>
      ))}
      <Button variant="secondary" onClick={() => onChange([...value, { value: "", label: "" }])}><Plus size={14} />Agregar opción</Button>
    </div>
  );
}

function FieldEditor({ entity, initial, groups, catalog, onClose }: { entity: string; initial: Partial<FieldDefinition>; groups: string[]; catalog?: Catalog; onClose: () => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [v, setV] = useState<Partial<FieldDefinition>>(initial);
  const [reason, setReason] = useState("");
  const [error, setError] = useState("");
  const [impact, setImpact] = useState<any>(null);
  const lists = useOptions("option-lists");
  const sections = useOptions("sections");
  const categories = useOptions("categories");
  const perms = useQuery({ queryKey: ["permissions"], queryFn: () => api<any[]>("/permissions/") });
  const set = (k: keyof FieldDefinition, val: any) => setV((s) => ({ ...s, [k]: val }));
  const setRule = (k: string, val: any) => setV((s) => ({ ...s, validation: { ...(s.validation ?? {}), [k]: val === "" ? undefined : val } }));
  useEffect(() => { if (initial.id) api(`/custom-fields/${initial.id}/impact/`).then(setImpact).catch(() => undefined); }, [initial.id]);
  const t = v.field_type ?? "text";
  const save = useMutation({
    mutationFn: () => api(v.id ? `/custom-fields/${v.id}/` : "/custom-fields/", { method: v.id ? "PATCH" : "POST", body: { ...v, entity, reason } }),
    onSuccess: () => { toast("ok", "Campo guardado."); qc.invalidateQueries({ queryKey: ["custom-fields"] }); qc.invalidateQueries({ queryKey: ["admin-fields"] }); onClose(); },
    onError: (e) => setError(e instanceof ApiError ? e.message : "No fue posible guardar."),
  });
  const permOptions = (perms.data ?? []).flatMap((g) => g.permissions);
  return (
    <Modal title={v.id ? `Campo: ${initial.label}` : "Nuevo campo"} onClose={onClose} wide>
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        <Field label="Nombre visible" required><input className="input" value={v.label} onChange={(e) => setV((s) => ({ ...s, label: e.target.value, key: s.id ? s.key : slug(e.target.value) }))} /></Field>
        <Field label="Identificador interno" hint={impact?.records_with_data ? "Tiene datos: no puede cambiarse." : "Minúsculas y guion bajo; se usa en fórmulas, filtros e importaciones."}>
          <input className="input font-mono" value={v.key} disabled={!!impact?.records_with_data} onChange={(e) => set("key", e.target.value)} />
        </Field>
        <Field label="Tipo de campo" required hint={impact?.records_with_data ? "Tiene datos: para otro tipo cree un campo nuevo." : undefined}>
          <select className="input" value={t} disabled={!!impact?.records_with_data} onChange={(e) => set("field_type", e.target.value)}>
            {(catalog?.types ?? []).map((x) => <option key={x.code} value={x.code}>{x.label}</option>)}
          </select>
        </Field>
        <Field label="Grupo o pestaña" hint="Los campos del mismo grupo se muestran juntos.">
          <input className="input" list="field-groups" value={v.group ?? ""} onChange={(e) => set("group", e.target.value)} />
          <datalist id="field-groups">{groups.map((g) => <option key={g} value={g} />)}</datalist>
        </Field>
        <Field label="Descripción"><input className="input" value={v.description ?? ""} onChange={(e) => set("description", e.target.value)} /></Field>
        <Field label="Texto de ayuda"><input className="input" value={v.help_text ?? ""} onChange={(e) => set("help_text", e.target.value)} /></Field>
        <Field label="Ancho en el formulario">
          <select className="input" value={v.width ?? 1} onChange={(e) => set("width", Number(e.target.value))}><option value={1}>Un tercio</option><option value={2}>Dos tercios</option><option value={3}>Ancho completo</option></select>
        </Field>
        {!["formula", "autonumber", "readonly", "table", "file", "image", "signature"].includes(t) && (
          <Field label="Valor predeterminado"><input className="input" value={v.default ?? ""} onChange={(e) => set("default", e.target.value || null)} /></Field>
        )}
        {["select", "multiselect", "radio"].includes(t) && <>
          <Field label="Lista centralizada" hint="Opcional: usar una lista de Categorías y listas en lugar de opciones propias.">
            <select className="input" value={v.option_list ?? ""} onChange={(e) => set("option_list", e.target.value ? Number(e.target.value) : null)}>
              <option value="">— Opciones propias —</option>{lists.map((l: any) => <option key={l.id} value={l.id}>{l.name}</option>)}
            </select>
          </Field>
          {!v.option_list && <OptionsEditor value={v.options ?? []} onChange={(o) => set("options", o)} />}
        </>}
        {t === "formula" && <FormulaInput label="Fórmula" value={v.formula ?? ""} onChange={(x) => set("formula", x)} entity={entity} catalog={catalog} hint="Ej.: precio / pruebas_por_kit · dias(vencimiento) · si(stock < 5, 'Bajo', 'OK')" />}
        {t === "relation" && (
          <Field label="Se relaciona con" required>
            <select className="input" value={v.relation_entity ?? ""} onChange={(e) => set("relation_entity", e.target.value)}>
              <option value="">— Seleccione —</option>{(catalog?.entities ?? []).map((x) => <option key={x.code} value={x.code}>{x.label}</option>)}
            </select>
          </Field>
        )}
        {t === "table" && (
          <Field label="Columnas de la tabla" hint="Una por línea: identificador:Nombre:tipo (tipo text, number o date)." className="sm:col-span-2">
            <textarea className="input font-mono" rows={3} value={(v.table_columns ?? []).map((c) => `${c.key}:${c.label}:${c.type ?? "text"}`).join("\n")}
              onChange={(e) => set("table_columns", e.target.value.split("\n").filter(Boolean).map((l) => { const [key, label, type] = l.split(":"); return { key: slug(key), label: label || key, type: type || "text" }; }))} />
          </Field>
        )}
        {t === "autonumber" && <>
          <Field label="Prefijo"><input className="input" value={v.validation?.prefix ?? ""} onChange={(e) => setRule("prefix", e.target.value)} /></Field>
          <Field label="Dígitos"><input className="input" type="number" min={0} max={10} value={v.validation?.width ?? ""} onChange={(e) => setRule("width", e.target.value ? Number(e.target.value) : "")} /></Field>
        </>}
        {["integer", "decimal", "percent", "money"].includes(t) && <>
          <Field label="Valor mínimo"><input className="input" type="number" step="any" value={v.validation?.min ?? ""} onChange={(e) => setRule("min", e.target.value)} /></Field>
          <Field label="Valor máximo"><input className="input" type="number" step="any" value={v.validation?.max ?? ""} onChange={(e) => setRule("max", e.target.value)} /></Field>
        </>}
        {["text", "textarea", "barcode", "qr", "phone"].includes(t) && <>
          <Field label="Largo máximo"><input className="input" type="number" min={1} value={v.validation?.max_length ?? ""} onChange={(e) => setRule("max_length", e.target.value ? Number(e.target.value) : "")} /></Field>
          <Field label="Formato (expresión regular)" hint="Opcional, p. ej. ^[A-Z]{3}-\d{4}$"><input className="input font-mono" value={v.validation?.regex ?? ""} onChange={(e) => setRule("regex", e.target.value)} /></Field>
          {v.validation?.regex && <Field label="Mensaje si no cumple el formato"><input className="input" value={v.validation?.regex_message ?? ""} onChange={(e) => setRule("regex_message", e.target.value)} /></Field>}
        </>}
        {t === "date" && <>
          <Field label="Fecha mínima"><input className="input" type="date" value={v.validation?.min_date ?? ""} onChange={(e) => setRule("min_date", e.target.value)} /></Field>
          <Field label="Fecha máxima"><input className="input" type="date" value={v.validation?.max_date ?? ""} onChange={(e) => setRule("max_date", e.target.value)} /></Field>
        </>}
        <FormulaInput label="Mostrar solo si (condición)" value={v.visible_if ?? ""} onChange={(x) => set("visible_if", x)} entity={entity} hint="Vacío: siempre visible. Ej.: requiere_frio = verdadero" />
        <FormulaInput label="Obligatorio si (condición)" value={v.required_if ?? ""} onChange={(x) => set("required_if", x)} entity={entity} hint="Ej.: riesgo = 'alto'" />
        <Field label="Permiso para ver" hint="Vacío: lo ve quien ve el registro.">
          <select className="input" value={v.read_perm ?? ""} onChange={(e) => set("read_perm", e.target.value)}><option value="">— Sin restricción —</option>{permOptions.map((p: any) => <option key={p.code} value={p.code}>{p.label}</option>)}</select>
        </Field>
        <Field label="Permiso para editar">
          <select className="input" value={v.edit_perm ?? ""} onChange={(e) => set("edit_perm", e.target.value)}><option value="">— Sin restricción —</option>{permOptions.map((p: any) => <option key={p.code} value={p.code}>{p.label}</option>)}</select>
        </Field>
        <Field label="Solo en estas secciones" hint="Vacío: todas.">
          <select multiple className="input h-24" value={(v.sections ?? []).map(String)} onChange={(e) => set("sections", [...e.target.selectedOptions].map((o) => Number(o.value)))}>{sections.map((s: any) => <option key={s.id} value={s.id}>{s.name}</option>)}</select>
        </Field>
        {["product", "lot", "movement"].includes(entity) && (
          <Field label="Solo en estas categorías" hint="Vacío: todas.">
            <select multiple className="input h-24" value={(v.categories ?? []).map(String)} onChange={(e) => set("categories", [...e.target.selectedOptions].map((o) => Number(o.value)))}>{categories.map((s: any) => <option key={s.id} value={s.id}>{s.name}</option>)}</select>
          </Field>
        )}
        <div className="grid grid-cols-2 gap-1 text-sm sm:col-span-2 sm:grid-cols-4">
          {([["required", "Obligatorio"], ["show_in_list", "Columna en listados"], ["filterable", "Disponible en filtros"], ["in_reports", "En informes"],
            ["in_labels", "En etiquetas"], ["hidden", "Oculto"], ["is_active", "Activo"]] as const).map(([k, l]) => (
            <label key={k} className="flex items-center gap-2"><input type="checkbox" checked={!!(v as any)[k]} onChange={(e) => set(k, e.target.checked)} />{l}</label>
          ))}
          <label className="flex items-center gap-2"><input type="checkbox" checked={!!v.validation?.unique} onChange={(e) => setRule("unique", e.target.checked || "")} />Valor único</label>
        </div>
        {impact && (impact.records_with_data > 0 || impact.references.length > 0) && (
          <div className="rounded-md border border-amber-300 bg-amber-50 p-3 text-sm sm:col-span-2 dark:border-amber-800 dark:bg-amber-950/40">
            <b>Impacto:</b> {impact.records_with_data} registro(s) con datos.
            {impact.references.length > 0 && <ul className="mt-1 list-disc pl-5">{impact.references.map((r: any, i: number) => <li key={i}>{r.name}: {r.detail}</li>)}</ul>}
          </div>
        )}
        <Field label="Motivo del cambio" hint="Queda en el historial de configuración." className="sm:col-span-2"><input className="input" value={reason} onChange={(e) => setReason(e.target.value)} /></Field>
      </div>
      <ErrorNote>{error}</ErrorNote>
      <div className="mt-4 flex justify-end gap-2">
        <Button variant="secondary" onClick={onClose}>Cancelar</Button>
        <Button onClick={() => save.mutate()} disabled={!v.label || !v.key || save.isPending}>Guardar</Button>
      </div>
    </Modal>
  );
}

export default function FieldsAdmin({ initialEntity }: { initialEntity?: string }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [entity, setEntity] = useState(initialEntity ?? "product");
  const [showArchived, setShowArchived] = useState(false);
  const [editing, setEditing] = useState<Partial<FieldDefinition> | null>(null);
  const [preview, setPreview] = useState(false);
  const [sample, setSample] = useState<Record<string, any>>({});
  const [drag, setDrag] = useState<number | null>(null);
  useEffect(() => { if (initialEntity) setEntity(initialEntity); }, [initialEntity]);
  const catalog = useQuery({ queryKey: ["field-catalog", entity], queryFn: () => api<Catalog>("/custom-fields/catalog/", { params: { entity } }) });
  const fields = useQuery({ queryKey: ["admin-fields", entity, showArchived], queryFn: () => api<FieldDefinition[]>("/custom-fields/", { params: { entity, ...(showArchived ? { archived: "true" } : {}) } }) });
  const layout = useQuery({ queryKey: ["form-layout", entity], queryFn: () => api<{ groups: Group[] }>(`/form-layouts/${encodeURIComponent(entity)}/`) });
  const [groups, setGroups] = useState<Group[]>([]);
  useEffect(() => { if (layout.data) setGroups(layout.data.groups ?? []); }, [layout.data]);
  const rows = (fields.data ?? []).slice().sort((a, b) => a.position - b.position);
  const groupNames = [...new Set([...groups.map((g) => g.name), ...rows.map((r) => r.group || "")])];
  if (!groupNames.includes("")) groupNames.unshift("");

  const move = async (id: number, group: string, before?: number) => {
    const list = rows.filter((r) => r.id !== id);
    const item = rows.find((r) => r.id === id)!;
    const idx = before ? list.findIndex((r) => r.id === before) : list.length;
    list.splice(idx < 0 ? list.length : idx, 0, { ...item, group });
    await api("/custom-fields/reorder/", { method: "POST", body: { items: list.map((r, i) => ({ id: r.id, group: r.id === id ? group : r.group, position: i * 10, width: r.width })) } });
    qc.invalidateQueries({ queryKey: ["admin-fields"] }); qc.invalidateQueries({ queryKey: ["custom-fields"] });
  };
  const saveGroups = async (g: Group[]) => {
    setGroups(g);
    await api(`/form-layouts/${encodeURIComponent(entity)}/`, { method: "PUT", body: { entity, groups: g } });
    qc.invalidateQueries({ queryKey: ["form-layout", entity] });
  };
  const archive = async (f: FieldDefinition) => {
    const r = await api(`/custom-fields/${f.id}/`, { method: "DELETE" });
    toast("ok", r?.archived ? `Campo archivado (${r.records_with_data} registros conservan su valor).` : "Campo eliminado.");
    qc.invalidateQueries({ queryKey: ["admin-fields"] }); qc.invalidateQueries({ queryKey: ["custom-fields"] });
  };
  const restore = async (f: FieldDefinition) => { await api(`/custom-fields/${f.id}/restore/`, { method: "POST" }); qc.invalidateQueries({ queryKey: ["admin-fields"] }); };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end gap-2">
        <Field label="Entidad" className="w-72">
          <select className="input" value={entity} onChange={(e) => setEntity(e.target.value)}>
            {(catalog.data?.entities ?? []).map((x) => <option key={x.code} value={x.code}>{x.label}</option>)}
          </select>
        </Field>
        <Button onClick={() => setEditing({ ...BLANK, group: groupNames.find(Boolean) ?? "" })}><Plus size={15} />Nuevo campo</Button>
        <Button variant="secondary" onClick={() => saveGroups([...groups, { name: `Grupo ${groups.length + 1}`, kind: "section", columns: 3 }])}><Plus size={15} />Nuevo grupo</Button>
        <Button variant="secondary" onClick={() => setPreview(true)}><Eye size={15} />Vista previa</Button>
        <label className="ml-auto flex items-center gap-2 text-sm"><input type="checkbox" checked={showArchived} onChange={(e) => setShowArchived(e.target.checked)} />Ver archivados</label>
      </div>
      <p className="text-sm text-slate-500">Arrastre los campos para ordenarlos o moverlos a otro grupo. Los cambios se aplican de inmediato y quedan en el historial.</p>
      {groupNames.map((g) => {
        const meta = groups.find((x) => x.name === g);
        const items = rows.filter((r) => (r.group || "") === g);
        return (
          <section key={g || "_"} className="card p-3" onDragOver={(e) => e.preventDefault()} onDrop={() => drag && move(drag, g)}>
            <div className="mb-2 flex flex-wrap items-center gap-2">
              {meta ? <>
                <input className="input w-56 font-semibold" value={meta.name} aria-label="Nombre del grupo"
                  onChange={(e) => setGroups(groups.map((x) => (x === meta ? { ...x, name: e.target.value } : x)))} onBlur={() => saveGroups(groups)} />
                <select className="input w-40" value={meta.kind ?? "section"} aria-label="Presentación" onChange={(e) => saveGroups(groups.map((x) => (x === meta ? { ...x, kind: e.target.value as any } : x)))}>
                  <option value="section">Sección</option><option value="tab">Pestaña</option><option value="collapsible">Desplegable</option>
                </select>
                <input className="input flex-1" placeholder="Instrucciones para el usuario (opcional)" value={meta.instructions ?? ""} aria-label="Instrucciones"
                  onChange={(e) => setGroups(groups.map((x) => (x === meta ? { ...x, instructions: e.target.value } : x)))} onBlur={() => saveGroups(groups)} />
                {!items.length && <Button variant="ghost" onClick={() => saveGroups(groups.filter((x) => x !== meta))}>Quitar grupo</Button>}
              </> : <h3 className="text-sm font-semibold text-slate-500">{g || "Sin grupo"}</h3>}
            </div>
            <ul className="space-y-1">
              {items.map((f) => (
                <li key={f.id} draggable onDragStart={() => setDrag(f.id)} onDragEnd={() => setDrag(null)} onDrop={(e) => { e.stopPropagation(); if (drag && drag !== f.id) move(drag, g, f.id); }}
                  className={`flex items-center gap-2 rounded-md border border-slate-200 bg-white px-2 py-1.5 text-sm dark:border-slate-700 dark:bg-slate-900 ${f.archived ? "opacity-50" : ""}`}>
                  <GripVertical size={15} className="cursor-grab text-slate-400" aria-hidden />
                  <span className="font-medium">{f.label}</span>
                  <code className="text-xs text-slate-500">{f.key}</code>
                  <span className="text-xs text-slate-500">· {f.type_label}{f.required && " · obligatorio"}{f.visible_if && " · condicional"}{f.read_perm && " · restringido"}{!f.is_active && " · inactivo"}</span>
                  <span className="ml-auto flex gap-1">
                    {f.archived ? <Button variant="ghost" onClick={() => restore(f)} title="Restaurar"><RotateCcw size={14} /></Button> : <>
                      <Button variant="ghost" onClick={() => setEditing(f)} title="Editar" aria-label={`Editar ${f.label}`}><Pencil size={14} /></Button>
                      <Button variant="ghost" onClick={() => setEditing({ ...f, id: undefined, key: `${f.key}_copia`, label: `${f.label} (copia)` })} title="Duplicar" aria-label={`Duplicar ${f.label}`}><Copy size={14} /></Button>
                      <Button variant="ghost" onClick={() => archive(f)} title="Archivar o eliminar" aria-label={`Archivar ${f.label}`}><Archive size={14} /></Button>
                    </>}
                  </span>
                </li>
              ))}
              {!items.length && <li className="rounded-md border border-dashed border-slate-300 px-2 py-3 text-center text-xs text-slate-500 dark:border-slate-700">Arrastre campos aquí.</li>}
            </ul>
          </section>
        );
      })}
      {editing && <FieldEditor entity={entity} initial={editing} groups={groupNames.filter(Boolean)} catalog={catalog.data} onClose={() => setEditing(null)} />}
      {preview && (
        <Modal title="Vista previa del formulario" onClose={() => setPreview(false)} wide>
          <p className="mb-3 text-sm text-slate-500">Pruebe las condiciones y los cálculos; nada se guarda.</p>
          <CustomFieldsForm entity={entity} value={sample} onChange={setSample} />
        </Modal>
      )}
    </div>
  );
}
