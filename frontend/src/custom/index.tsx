/** Personalización en la interfaz: campos personalizados, terminología, módulos del menú y tema. */
import { useQuery } from "@tanstack/react-query";
import { createContext, ReactNode, useContext, useEffect, useMemo } from "react";
import { api, fmtDate, upload } from "../api";
import { check, evaluate } from "../formula";
import type { Column } from "../ui";

export interface FieldDefinition {
  id: number; entity: string; key: string; label: string; description: string; help_text: string; field_type: string;
  required: boolean; default: any; group: string; position: number; width: number; options: { value: string; label: string; color?: string }[];
  choices: { value: string; label: string; color?: string }[]; option_list: number | null; validation: Record<string, any>; formula: string;
  relation_entity: string; table_columns: { key: string; label: string; type?: string }[]; visible_if: string; required_if: string;
  read_perm: string; edit_perm: string; sections: number[]; categories: number[]; show_in_list: boolean; filterable: boolean;
  in_reports: boolean; in_labels: boolean; hidden: boolean; is_active: boolean; archived: boolean; type_label: string; entity_label: string;
}

export interface Personalization {
  terminology: Record<string, string>;
  modules: Record<string, { enabled?: boolean; label?: string; position?: number; roles?: string[] }>;
  theme: { logo?: string; favicon?: string; secondary_color?: string; navy_color?: string; accent_color?: string; sidebar_style?: "institutional" | "light"; density?: string; font_scale?: number; dark_default?: boolean };
  section_overrides: Record<string, Record<string, any>>;
  webhook_allowlist: string[];
  tours_enabled: boolean;
}

const EMPTY: Personalization = { terminology: {}, modules: {}, theme: {}, section_overrides: {}, webhook_allowlist: [], tours_enabled: true };
const Ctx = createContext<{ p: Personalization; t: (s: string) => string }>({ p: EMPTY, t: (s) => s });

function escapeRe(s: string) { return s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"); }

/** Construye la función de reemplazo de terminología (respeta mayúscula inicial y plurales simples). */
export function makeTerm(map: Record<string, string>) {
  const pairs: [RegExp, string][] = [];
  for (const [from, to] of Object.entries(map)) {
    if (!from.trim() || !to.trim()) continue;
    const forms: [string, string][] = [[from, to]];
    const plural = (w: string) => (/[aeiouáéó]$/i.test(w) ? w + "s" : w + "es");
    forms.unshift([plural(from), plural(to)]);
    for (const [f, r] of forms) {
      pairs.push([new RegExp(`(?<![\\p{L}])${escapeRe(f)}(?![\\p{L}])`, "giu"), r]);
    }
  }
  if (!pairs.length) return (s: string) => s;
  return (s: string) => {
    if (typeof s !== "string" || !s) return s;
    let out = s;
    for (const [re, rep] of pairs) {
      out = out.replace(re, (m) => (m[0] === m[0].toUpperCase() ? rep[0].toUpperCase() + rep.slice(1) : rep[0].toLowerCase() + rep.slice(1)));
    }
    return out;
  };
}

export function PersonalizationProvider({ children, enabled }: { children: ReactNode; enabled: boolean }) {
  const q = useQuery({ queryKey: ["personalization"], queryFn: () => api<Personalization>("/personalization/"), enabled, staleTime: 300_000 });
  const p = { ...EMPTY, ...(q.data ?? {}) };
  const t = useMemo(() => makeTerm(p.terminology || {}), [JSON.stringify(p.terminology)]);
  useEffect(() => applyTheme(p.theme), [JSON.stringify(p.theme)]);
  return <Ctx.Provider value={{ p, t }}>{children}</Ctx.Provider>;
}

export const usePersonalization = () => useContext(Ctx).p;
export const useTerm = () => useContext(Ctx).t;

export function hexToRgb(hex?: string) {
  const m = /^#?([0-9a-f]{2})([0-9a-f]{2})([0-9a-f]{2})$/i.exec(hex || "");
  return m ? m.slice(1).map((h) => parseInt(h, 16)).join(" ") : null;
}

/** Tema institucional BK-Lab (bklab.cl). «Aplicar tema institucional» restablece estos valores. */
export const INSTITUTIONAL_THEME = { primary_color: "#3368c6", secondary_color: "", navy_color: "", accent_color: "", sidebar_style: "institutional" as const };

export function applyTheme(theme: Personalization["theme"] = {}) {
  const root = document.documentElement;
  root.classList.remove("density-compact", "density-comfortable");
  if (theme.density === "compact" || theme.density === "comfortable") root.classList.add(`density-${theme.density}`);
  root.style.fontSize = theme.font_scale ? `${Math.max(80, Math.min(130, theme.font_scale))}%` : "";
  // Tokens de marca: solo se sobrescriben si la institución eligió un color; si no, rige el tema institucional.
  for (const [prop, value] of [["--secondary", theme.secondary_color], ["--navy", theme.navy_color], ["--accent", theme.accent_color]] as const) {
    const rgb = hexToRgb(value);
    if (rgb) root.style.setProperty(prop, rgb); else root.style.removeProperty(prop);
  }
  if (theme.dark_default && !localStorage.getItem("labstock:theme")) root.classList.add("dark");
}

// ------------------------------------------------------------------ campos personalizados

export function useCustomFields(entity: string | undefined | null) {
  const q = useQuery({
    queryKey: ["custom-fields", entity],
    queryFn: () => api<FieldDefinition[]>("/custom-fields/", { params: { entity } }),
    enabled: !!entity, staleTime: 60_000,
  });
  return (q.data ?? []).filter((d) => d.is_active && !d.archived).sort((a, b) => (a.group || "").localeCompare(b.group || "") || a.position - b.position);
}

function applies(d: FieldDefinition, scope?: { section?: number | null; category?: number | null }) {
  if (d.sections?.length && scope?.section && !d.sections.includes(Number(scope.section))) return false;
  if (d.categories?.length && scope?.category && !d.categories.includes(Number(scope.category))) return false;
  return true;
}

export function buildContext(defs: FieldDefinition[], values: Record<string, any>, extra: Record<string, any> = {}) {
  const ctx: Record<string, any> = { ...extra };
  for (const d of defs) ctx[d.key] = values?.[d.key] ?? null;
  return ctx;
}

export function displayValue(d: FieldDefinition, v: any): string {
  if (v === null || v === undefined || v === "" || (Array.isArray(v) && !v.length)) return "";
  switch (d.field_type) {
    case "checkbox": case "switch": return v ? "Sí" : "No";
    case "select": case "radio": case "multiselect": {
      const items = Array.isArray(v) ? v : [v];
      return items.map((x) => d.choices.find((o) => String(o.value) === String(x))?.label ?? x).join(", ");
    }
    case "date": return fmtDate(v);
    case "percent": return `${v} %`;
    case "money": return Number(v).toLocaleString("es-CL");
    case "table": return `${v.length} fila(s)`;
    case "signature": return `${v.name ?? ""} ${String(v.at ?? "").slice(0, 16).replace("T", " ")}`;
    default: return String(v);
  }
}

/** Columnas de listado para los campos marcados «columna en listados». */
export function customColumns<T extends { custom?: Record<string, any> }>(defs: FieldDefinition[]): Column<T>[] {
  return defs.filter((d) => d.show_in_list && !d.hidden).map((d) => ({ header: d.label, cell: (r: T) => displayValue(d, r.custom?.[d.key]) || "—" }));
}

/** Filtros para los campos «disponibles en filtros» (listas, casillas y fechas). */
export function CustomFilters({ defs, values, set }: { defs: FieldDefinition[]; values: Record<string, string>; set: (p: Record<string, string>) => void }) {
  return (
    <>
      {defs.filter((d) => d.filterable && !d.hidden).map((d) => {
        const name = `cf_${d.key}`;
        if (["select", "radio", "multiselect"].includes(d.field_type))
          return (
            <select key={d.key} className="input w-auto" value={values[name] ?? ""} onChange={(e) => set({ [name]: e.target.value })} aria-label={d.label}>
              <option value="">{d.label}: todos</option>
              {d.choices.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
            </select>
          );
        if (["checkbox", "switch"].includes(d.field_type))
          return (
            <select key={d.key} className="input w-auto" value={values[name] ?? ""} onChange={(e) => set({ [name]: e.target.value })} aria-label={d.label}>
              <option value="">{d.label}: todos</option><option value="true">Sí</option><option value="false">No</option>
            </select>
          );
        return <input key={d.key} className="input w-40" placeholder={d.label} aria-label={d.label} value={values[`${name}__contains`] ?? values[name] ?? ""}
          onChange={(e) => set({ [["text", "textarea", "barcode", "qr", "email", "url", "phone"].includes(d.field_type) ? `${name}__contains` : name]: e.target.value })} />;
      })}
    </>
  );
}

export function filterKeysFor(defs: FieldDefinition[]) {
  const out: Record<string, string> = {};
  for (const d of defs.filter((x) => x.filterable)) { out[`cf_${d.key}`] = ""; out[`cf_${d.key}__contains`] = ""; }
  return out;
}

function FileInput({ value, onChange, attach, image }: { value: any; onChange: (v: any) => void; attach?: { entity: string; id?: number }; image?: boolean }) {
  if (!attach?.id) return <p className="text-xs text-slate-500">Guarde primero el registro para adjuntar el archivo.</p>;
  const send = async (file: File) => {
    const form = new FormData();
    form.append("file", file); form.append("entity", attach.entity); form.append("object_id", String(attach.id)); form.append("kind", image ? "image" : "other");
    const r = await upload<{ id: number }>("/attachments/", form);
    onChange(r.id);
  };
  return (
    <div className="flex items-center gap-2 text-sm">
      {value ? <a className="text-primary underline" href={`/api/attachments/${value}/download/`} target="_blank" rel="noreferrer">{image ? "Ver imagen" : "Descargar archivo"}</a> : <span className="text-slate-500">Sin archivo</span>}
      <input type="file" accept={image ? "image/*" : undefined} onChange={(e) => e.target.files?.[0] && send(e.target.files[0])} aria-label="Adjuntar archivo" />
      {value && <button type="button" className="text-xs text-red-600" onClick={() => onChange(null)}>Quitar</button>}
    </div>
  );
}

function TableInput({ d, value, onChange }: { d: FieldDefinition; value: any[]; onChange: (v: any[]) => void }) {
  const rows = Array.isArray(value) ? value : [];
  const cols = d.table_columns?.length ? d.table_columns : [{ key: "valor", label: "Valor" }];
  return (
    <div className="overflow-x-auto rounded-md border border-slate-300 dark:border-slate-700">
      <table className="min-w-full text-sm">
        <thead><tr>{cols.map((c) => <th key={c.key} className="th">{c.label}</th>)}<th className="th w-8" /></tr></thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={i}>
              {cols.map((c) => <td key={c.key} className="p-1"><input className="input" type={c.type === "number" ? "number" : c.type === "date" ? "date" : "text"} value={r[c.key] ?? ""}
                onChange={(e) => onChange(rows.map((x, j) => (j === i ? { ...x, [c.key]: e.target.value } : x)))} aria-label={c.label} /></td>)}
              <td className="p-1"><button type="button" className="text-red-600" aria-label="Quitar fila" onClick={() => onChange(rows.filter((_, j) => j !== i))}>×</button></td>
            </tr>
          ))}
        </tbody>
      </table>
      <button type="button" className="m-1 text-xs text-primary" onClick={() => onChange([...rows, {}])}>+ Agregar fila</button>
    </div>
  );
}

function RelationInput({ d, value, onChange }: { d: FieldDefinition; value: any; onChange: (v: any) => void }) {
  const resource = RELATION_RESOURCES[d.relation_entity];
  const isModule = d.relation_entity?.startsWith("mod:");
  const q = useQuery({
    queryKey: ["relation", d.relation_entity],
    queryFn: () => api<any>(isModule ? "/custom-records/" : `/${resource}/`, { params: { page_size: 500, ...(isModule ? { module: d.relation_entity.slice(4) } : {}) } }),
    enabled: !!(resource || isModule),
  });
  const rows: any[] = Array.isArray(q.data) ? q.data : q.data?.results ?? [];
  return (
    <select className="input" value={value ?? ""} onChange={(e) => onChange(e.target.value ? Number(e.target.value) : null)}>
      <option value="">— Seleccione —</option>
      {rows.map((r) => <option key={r.id} value={r.id}>{r.number ?? r.internal_code ?? r.code ?? ""} {r.name ?? r.lot_number ?? r.username ?? ""}</option>)}
    </select>
  );
}

const RELATION_RESOURCES: Record<string, string> = {
  product: "products", lot: "lots", supplier: "suppliers", location: "locations", section: "sections", user: "users",
  purchase_order: "purchase-orders", purchase_request: "purchase-requests", transfer: "transfers", receipt: "receipts",
};

export function CustomFieldInput({ d, value, onChange, attach, disabled }: { d: FieldDefinition; value: any; onChange: (v: any) => void; attach?: { entity: string; id?: number }; disabled?: boolean }) {
  const t = d.field_type;
  const common = { className: "input", disabled, "aria-label": d.label };
  const opts = d.choices ?? [];
  if (t === "formula" || t === "autonumber" || t === "readonly") return <div className="rounded-md bg-slate-100 px-3 py-2 text-sm dark:bg-slate-800">{displayValue(d, value) || "—"}</div>;
  if (t === "textarea" || t === "richtext") return <textarea {...common} rows={t === "richtext" ? 5 : 3} value={value ?? ""} onChange={(e) => onChange(e.target.value)} />;
  if (["integer", "decimal", "percent", "money"].includes(t))
    return <input {...common} type="number" step={t === "integer" ? "1" : "any"} min={d.validation?.min} max={d.validation?.max} value={value ?? ""} onChange={(e) => onChange(e.target.value === "" ? null : e.target.value)} />;
  if (t === "date" || t === "time" || t === "datetime")
    return <input {...common} type={t === "datetime" ? "datetime-local" : t} value={value ? String(value).slice(0, t === "datetime" ? 16 : 10) : ""} onChange={(e) => onChange(e.target.value || null)} />;
  if (t === "checkbox" || t === "switch")
    return <label className="flex items-center gap-2 py-2 text-sm"><input type="checkbox" disabled={disabled} checked={!!value} onChange={(e) => onChange(e.target.checked)} className="h-4 w-4" />{t === "switch" ? (value ? "Sí" : "No") : d.label}</label>;
  if (t === "select")
    return <select {...common} value={value ?? ""} onChange={(e) => onChange(e.target.value || null)}><option value="">— Seleccione —</option>{opts.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}</select>;
  if (t === "radio")
    return <div className="flex flex-wrap gap-3 py-1" role="radiogroup" aria-label={d.label}>{opts.map((o) => <label key={o.value} className="flex items-center gap-1.5 text-sm"><input type="radio" disabled={disabled} checked={value === o.value} onChange={() => onChange(o.value)} />{o.label}</label>)}</div>;
  if (t === "multiselect") {
    const list: string[] = Array.isArray(value) ? value : [];
    return <div className="flex flex-wrap gap-x-4 gap-y-1 rounded-md border border-slate-300 p-2 dark:border-slate-700">{opts.map((o) => <label key={o.value} className="flex items-center gap-1.5 text-sm"><input type="checkbox" disabled={disabled} checked={list.includes(o.value)} onChange={(e) => onChange(e.target.checked ? [...list, o.value] : list.filter((x) => x !== o.value))} />{o.label}</label>)}</div>;
  }
  if (t === "file" || t === "image") return <FileInput value={value} onChange={onChange} attach={attach} image={t === "image"} />;
  if (t === "table") return <TableInput d={d} value={value} onChange={onChange} />;
  if (t === "relation") return <RelationInput d={d} value={value} onChange={onChange} />;
  if (t === "signature")
    return value?.name ? <div className="text-sm">Firmado por <b>{value.name}</b> el {String(value.at).slice(0, 16).replace("T", " ")} <button type="button" className="ml-2 text-xs text-red-600" onClick={() => onChange(null)}>Anular</button></div>
      : <SignButton onSign={onChange} />;
  const type = t === "email" ? "email" : t === "url" ? "url" : t === "phone" ? "tel" : "text";
  return <input {...common} type={type} maxLength={d.validation?.max_length} value={value ?? ""} onChange={(e) => onChange(e.target.value)} />;
}

function SignButton({ onSign }: { onSign: (v: any) => void }) {
  const me = useQuery({ queryKey: ["me"], queryFn: () => api<any>("/auth/me/") });
  const name = me.data ? `${me.data.first_name} ${me.data.last_name}`.trim() || me.data.username : "";
  return <button type="button" className="rounded-md border border-slate-300 px-3 py-2 text-sm hover:bg-slate-50 dark:border-slate-700" onClick={() => onSign({ name, user: me.data?.username, at: new Date().toISOString() })}>Firmar como {name}</button>;
}

/**
 * Entradas de los campos personalizados de una entidad, agrupadas por grupo/pestaña, con visibilidad y
 * obligatoriedad condicional y campos calculados actualizados al vuelo.
 */
export function CustomFieldsForm({ entity, value, onChange, scope, extraContext, attach, errors }: {
  entity: string; value: Record<string, any> | null | undefined; onChange: (v: Record<string, any>) => void;
  scope?: { section?: number | null; category?: number | null }; extraContext?: Record<string, any>;
  attach?: { entity: string; id?: number }; errors?: Record<string, string>;
}) {
  const t = useTerm();
  const all = useCustomFields(entity);
  const defs = all.filter((d) => !d.hidden && applies(d, scope));
  const values = value ?? {};
  const ctx = buildContext(all, values, extraContext);
  const computed: Record<string, any> = {};
  for (const d of defs) if (d.field_type === "formula" && d.formula) {
    try { computed[d.key] = evaluate(d.formula, { ...ctx, ...computed }); } catch { computed[d.key] = null; }
  }
  const full = { ...ctx, ...computed };
  const groups: string[] = [];
  for (const d of defs) if (!groups.includes(d.group || "")) groups.push(d.group || "");
  if (!defs.length) return null;
  return (
    <div className="space-y-4">
      {groups.map((g) => (
        <fieldset key={g} className="space-y-3">
          {g && <legend className="mb-1 text-xs font-semibold uppercase tracking-wide text-slate-500">{t(g)}</legend>}
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
            {defs.filter((d) => (d.group || "") === g && check(d.visible_if, full)).map((d) => {
              const required = d.required || (!!d.required_if && check(d.required_if, full));
              const v = d.field_type === "formula" ? computed[d.key] : values[d.key];
              const span = d.width >= 3 || ["table", "textarea", "richtext", "multiselect"].includes(d.field_type) ? "sm:col-span-3" : d.width === 2 ? "sm:col-span-2" : "";
              return (
                <div key={d.key} className={`block text-sm ${span}`}>
                  {d.field_type !== "checkbox" && <span className="mb-1 block font-medium text-slate-700 dark:text-slate-300">{t(d.label)}{required && <span className="text-red-600"> *</span>}</span>}
                  <CustomFieldInput d={d} value={v} attach={attach} onChange={(nv) => onChange({ ...values, [d.key]: nv })} />
                  {(d.help_text || d.description) && <span className="mt-1 block text-xs text-slate-500">{d.help_text || d.description}</span>}
                  {errors?.[d.key] && <span className="mt-1 block text-xs text-red-600">{errors[d.key]}</span>}
                </div>
              );
            })}
          </div>
        </fieldset>
      ))}
    </div>
  );
}

/** Valores en modo lectura (fichas y detalles). */
export function CustomValues({ entity, value }: { entity: string; value: Record<string, any> | null | undefined }) {
  const defs = useCustomFields(entity).filter((d) => !d.hidden);
  const rows = defs.map((d) => [d, displayValue(d, value?.[d.key])] as const).filter(([, v]) => v);
  if (!rows.length) return null;
  return (
    <dl className="grid grid-cols-1 gap-x-6 gap-y-1 text-sm sm:grid-cols-2">
      {rows.map(([d, v]) => <div key={d.key} className="flex gap-2"><dt className="text-slate-500">{d.label}:</dt><dd className="font-medium">{v}</dd></div>)}
    </dl>
  );
}

/** Definición para CrudPage: agrega la sección «Campos personalizados» al formulario. */
export function customFieldDef(entity: string, group = "Campos personalizados", scope?: (values: Record<string, any>) => { section?: number | null; category?: number | null }) {
  return {
    name: "custom", label: "", type: "custom" as const, group, default: {}, full: true,
    render: (v: any, set: (x: any) => void, values: Record<string, any>) => (
      <CustomFieldsForm entity={entity} value={v} onChange={set} scope={scope?.(values)} extraContext={values} attach={values.id ? { entity, id: values.id } : undefined} />
    ),
  };
}
