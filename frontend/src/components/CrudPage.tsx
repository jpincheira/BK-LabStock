import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Pencil, Plus, Search } from "lucide-react";
import { FormEvent, ReactNode, useState } from "react";
import { api, ApiError } from "../api";
import { useAuth } from "../auth";
import { useFilters, useList, useOptions } from "../hooks";
import { Button, Column, DataTable, ErrorNote, Field, Modal, PageHeader, Pagination, useToast } from "../ui";
import { CustomFilters, customColumns, customFieldDef, filterKeysFor, useCustomFields, useTerm } from "../custom";
import { ColumnChooser, SavedViews, useColumnPrefs } from "../custom/views";
import { Opt, SearchSelect } from "./SearchSelect";

export interface FieldDef {
  name: string;
  label: string;
  type?: "text" | "number" | "textarea" | "select" | "multiselect" | "combo" | "multicombo" | "checkbox" | "date" | "password" | "email" | "color" | "custom";
  /** Para type "custom": editor propio del valor. */
  render?: (value: any, onChange: (v: any) => void, values: Record<string, any>, setMany: (patch: Record<string, any>) => void) => ReactNode;
  required?: boolean;
  hint?: string;
  options?: { value: string; label: string }[];
  /** Recurso de la API del que se obtienen las opciones. */
  resource?: string;
  optionLabel?: (o: any) => string;
  group?: string;
  step?: string;
  default?: any;
  /** Solo se muestra al crear (p. ej. códigos que no deben cambiar). */
  createOnly?: boolean;
  full?: boolean;
  /** Parámetros de la consulta de opciones (p. ej. la lista de Categorías y listas). */
  params?: Record<string, any>;
  placeholder?: string;
  /** Se envía con el formulario pero no se dibuja (lo edita otro campo, p. ej. un bloque personalizado). */
  hidden?: boolean;
}

function RemoteOptions({ f, current, children }: { f: FieldDef; current?: any; children: (opts: Opt[]) => ReactNode }) {
  const rows = useOptions(f.resource!, f.params ?? {}, !!f.resource);
  const keep = new Set((Array.isArray(current) ? current : current ? [current] : []).map(String));
  // Solo opciones activas para asignaciones nuevas; las inactivas ya asignadas se conservan y se muestran como tales.
  const opts: Opt[] = f.resource
    ? rows.filter((o: any) => o.is_active !== false || keep.has(String(o.id))).map((o: any) => ({
      value: String(o.id), label: (f.optionLabel ? f.optionLabel(o) : o.name ?? o.label ?? String(o.id)) + (o.is_active === false ? " (inactivo)" : ""), muted: o.is_active === false }))
    : f.options ?? [];
  return <>{children(opts)}</>;
}

export function FormFields({ fields, values, onChange, editing }: { fields: FieldDef[]; values: Record<string, any>; onChange: (name: string, value: any) => void; editing?: boolean }) {
  const groups: string[] = [];
  for (const f of fields) if (!f.hidden && !groups.includes(f.group ?? "")) groups.push(f.group ?? "");
  return (
    <div className="space-y-5">
      {groups.map((g) => (
        <fieldset key={g}>
          {g && <legend className="mb-2 text-xs font-semibold uppercase tracking-wide text-slate-500">{g}</legend>}
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            {fields.filter((f) => (f.group ?? "") === g && !f.hidden && !(f.createOnly && editing)).map((f) => {
              const v = values[f.name];
              const common = { required: f.required, name: f.name };
              const wide = f.full || f.type === "textarea" || f.type === "multiselect" || f.type === "multicombo" || f.type === "custom";
              if (f.type === "checkbox")
                return (
                  <label key={f.name} className="flex items-center gap-2 self-end py-2 text-sm">
                    <input type="checkbox" name={f.name} checked={!!v} onChange={(e) => onChange(f.name, e.target.checked)} className="h-4 w-4 rounded border-slate-300" />
                    {f.label}
                  </label>
                );
              return (
                <Field key={f.name} label={f.label} required={f.required} hint={f.hint} className={wide ? "sm:col-span-2" : ""}>
                  {f.type === "custom" ? f.render!(v, (val) => onChange(f.name, val), values, (patch) => Object.entries(patch).forEach(([k, val]) => onChange(k, val))) : f.type === "combo" || f.type === "multicombo" ? (
                    <RemoteOptions f={f} current={v}>{(opts) => (
                      <SearchSelect name={f.name} ariaLabel={f.label} options={opts} multiple={f.type === "multicombo"} placeholder={f.placeholder}
                        value={f.type === "multicombo" ? (v ?? []).map(String) : v != null && v !== "" ? String(v) : null}
                        onChange={(val) => onChange(f.name, val)} />
                    )}</RemoteOptions>
                  ) : f.type === "textarea" ? (
                    <textarea {...common} className="input" rows={2} value={v ?? ""} onChange={(e) => onChange(f.name, e.target.value)} />
                  ) : f.type === "select" ? (
                    <RemoteOptions f={f}>{(opts) => (
                      <select {...common} className="input" value={v ?? ""} onChange={(e) => onChange(f.name, e.target.value === "" ? null : e.target.value)}>
                        <option value="">— Seleccione —</option>
                        {opts.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
                      </select>
                    )}</RemoteOptions>
                  ) : f.type === "multiselect" ? (
                    <RemoteOptions f={f}>{(opts) => (
                      <div className="flex max-h-40 flex-wrap gap-x-4 gap-y-1 overflow-y-auto rounded-md border border-slate-300 p-2 dark:border-slate-700">
                        {opts.map((o) => {
                          const list: string[] = (v ?? []).map(String);
                          return (
                            <label key={o.value} className="flex items-center gap-1.5 text-sm">
                              <input type="checkbox" checked={list.includes(o.value)} onChange={(e) => onChange(f.name, e.target.checked ? [...list, o.value] : list.filter((x) => x !== o.value))} />
                              {o.label}
                            </label>
                          );
                        })}
                        {!opts.length && <span className="text-sm text-slate-500">Sin opciones disponibles.</span>}
                      </div>
                    )}</RemoteOptions>
                  ) : (
                    <input {...common} className={f.type === "color" ? "h-10 w-20" : "input"} type={f.type ?? "text"} step={f.step ?? (f.type === "number" ? "any" : undefined)}
                      autoComplete={f.type === "password" ? "new-password" : "off"} value={v ?? ""} onChange={(e) => onChange(f.name, e.target.value)} />
                  )}
                </Field>
              );
            })}
          </div>
        </fieldset>
      ))}
    </div>
  );
}

/** Normaliza los valores del formulario antes de enviarlos (cadenas vacías → null en campos no textuales). */
export function cleanValues(fields: FieldDef[], values: Record<string, any>, editing: boolean) {
  const out: Record<string, any> = {};
  for (const f of fields) {
    if (f.createOnly && editing) continue;
    let v = values[f.name];
    if (f.type === "password" && !v) continue;
    if (f.type === "custom" && v === undefined) continue;
    if (["number", "date", "select", "combo"].includes(f.type ?? "") && (v === "" || v === undefined)) v = null;
    if (f.type === "multiselect" || f.type === "multicombo") v = v ?? [];
    if (v === undefined) v = f.type === "checkbox" ? false : "";
    out[f.name] = v;
  }
  return out;
}

interface Props<T> {
  title: string;
  subtitle?: string;
  resource: string;
  columns: Column<T>[];
  fields: FieldDef[];
  managePerm: string;
  filterKey: string;
  searchPlaceholder?: string;
  extraFilters?: (values: Record<string, string>, set: (p: Record<string, string>) => void) => ReactNode;
  filterDefaults?: Record<string, string>;
  canCreate?: boolean;
  newLabel?: string;
  wide?: boolean;
  invalidate?: string[];
  /** Entidad de campos personalizados (agrega columnas, filtros y la sección del formulario). */
  customEntity?: string;
  customScope?: (values: Record<string, any>) => { section?: number | null; category?: number | null };
}

export function CrudPage<T extends { id: number }>({ title, subtitle, resource, columns, fields, managePerm, filterKey, searchPlaceholder = "Buscar…", extraFilters, filterDefaults = {}, canCreate = true, newLabel = "Nuevo", wide, invalidate = [], customEntity, customScope }: Props<T>) {
  const { can } = useAuth();
  const t = useTerm();
  const toast = useToast();
  const qc = useQueryClient();
  const defs = useCustomFields(customEntity);
  if (defs.length) {
    fields = [...fields, customFieldDef(customEntity!, "Campos personalizados", customScope)];
    columns = [...columns, ...customColumns<any>(defs)];
  }
  const [filters, setFilters] = useFilters(filterKey, { search: "", page: "1", ...filterDefaults, ...filterKeysFor(defs) });
  const list = useList<T>(resource, filters);
  const [editing, setEditing] = useState<Partial<T> | null>(null);
  const [values, setValues] = useState<Record<string, any>>({});
  const [error, setError] = useState("");
  const manage = can(managePerm);

  const open = (row?: T) => {
    const init: Record<string, any> = {};
    for (const f of fields) init[f.name] = row ? (row as any)[f.name] : f.default ?? (f.type === "checkbox" ? false : f.type === "multiselect" || f.type === "multicombo" ? [] : "");
    if (row) init.id = row.id;
    setValues(init);
    setError("");
    setEditing(row ?? {});
  };

  const save = useMutation({
    mutationFn: () => {
      const isEdit = !!editing?.id;
      return api(isEdit ? `/${resource}/${editing!.id}/` : `/${resource}/`, { method: isEdit ? "PATCH" : "POST", body: cleanValues(fields, values, isEdit) });
    },
    onSuccess: () => {
      toast("ok", "Cambios guardados.");
      setEditing(null);
      [resource, ...invalidate].forEach((k) => qc.invalidateQueries({ queryKey: [k] }));
    },
    onError: (e) => setError(e instanceof ApiError ? e.message : "No fue posible guardar."),
  });

  const prefs = useColumnPrefs(filterKey, columns);
  const cols: Column<T>[] = manage
    ? [...prefs.visible, { header: "", className: "w-10 text-right", cell: (r) => <button onClick={() => open(r)} aria-label="Editar" title="Editar" className="rounded p-1.5 text-slate-500 hover:bg-slate-100 hover:text-primary dark:hover:bg-slate-800"><Pencil size={15} /></button> }]
    : prefs.visible;

  return (
    <div>
      <PageHeader title={title} subtitle={subtitle}>
        <SavedViews page={filterKey} filters={filters} apply={(f) => setFilters({ ...Object.fromEntries(Object.keys(filters).map((k) => [k, ""])), ...f } as any)} hidden={prefs.hidden} setHidden={prefs.setHidden} />
        <ColumnChooser columns={columns} hidden={prefs.hidden} setHidden={prefs.setHidden} />
        {manage && canCreate && <Button onClick={() => open()}><Plus size={16} />{t(newLabel)}</Button>}
      </PageHeader>
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <div className="relative w-full max-w-xs">
          <Search size={15} className="pointer-events-none absolute left-2.5 top-2.5 text-slate-400" />
          <input className="input pl-8" placeholder={searchPlaceholder} value={filters.search} onChange={(e) => setFilters({ search: e.target.value })} aria-label="Buscar" />
        </div>
        {extraFilters?.(filters, setFilters as any)}
        <CustomFilters defs={defs} values={filters} set={setFilters as any} />
      </div>
      {list.isError && <ErrorNote>{(list.error as Error).message}</ErrorNote>}
      <DataTable columns={cols} rows={list.data?.results ?? []} loading={list.isLoading} rowKey={(r) => r.id} />
      <Pagination page={Number(filters.page)} count={list.data?.count ?? 0} onPage={(p) => setFilters({ page: String(p) } as any)} />
      {editing && (
        <Modal title={t(editing.id ? `Editar ${title.toLowerCase()}` : newLabel)} onClose={() => setEditing(null)} wide={wide}>
          <form onSubmit={(e: FormEvent) => { e.preventDefault(); save.mutate(); }} className="space-y-4">
            <FormFields fields={fields} values={values} editing={!!editing.id} onChange={(n, v) => setValues((s) => ({ ...s, [n]: v }))} />
            <ErrorNote>{error}</ErrorNote>
            <div className="flex justify-end gap-2">
              <Button variant="secondary" onClick={() => setEditing(null)}>Cancelar</Button>
              <Button type="submit" disabled={save.isPending}>{save.isPending ? "Guardando…" : "Guardar"}</Button>
            </div>
          </form>
        </Modal>
      )}
    </div>
  );
}

export const ACTIVE_FIELD: FieldDef = { name: "is_active", label: "Activo", type: "checkbox", default: true };
export const activeFilter = (v: Record<string, string>, set: (p: Record<string, string>) => void) => (
  <select className="input w-auto" value={v.is_active ?? ""} onChange={(e) => set({ is_active: e.target.value })} aria-label="Estado">
    <option value="">Todos los estados</option>
    <option value="true">Activos</option>
    <option value="false">Inactivos</option>
  </select>
);
