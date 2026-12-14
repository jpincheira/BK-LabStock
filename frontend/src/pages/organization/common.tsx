import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Archive, Box, Boxes, Building, Building2, DoorOpen, Grid2x2, HelpCircle, Inbox, Layers, LayoutPanelTop, LucideIcon, MapPin, Package, Rows3, Snowflake, Thermometer, ThermometerSnowflake, Warehouse } from "lucide-react";
import { ReactNode, useEffect, useMemo, useState } from "react";
import { api } from "../../api";
import { Field } from "../../ui";

/** Regla del módulo: la SECCIÓN dice quién usa o administra; la UBICACIÓN dice dónde está. Son independientes. */

export interface Counts { stock: number; racks: number; samples: number }
export interface TreeNode {
  type: "node" | "unit" | "compartment"; id: number; code: string; name: string; is_active: boolean; children: TreeNode[];
  total: Counts; own?: Counts; occupied: boolean; kind?: string; kind_label?: string; parent_id?: number | null;
  unit_type?: string; type_label?: string; status?: string; status_label?: string; purpose?: string; purpose_label?: string;
  usage_mode?: string; usage_label?: string; sections?: number[] | null; kinds?: string[]; temperature?: string;
  temp_min?: number | string | null; temp_max?: number | string | null; unit_id?: number; node_id?: number | null;
  location_id?: number | null; barcode?: string | null; capacity?: number | null; capacity_unit?: string; active?: boolean;
}
export interface OrgOptions {
  node_kinds: { value: string; label: string }[]; unit_types: { value: string; label: string; ambient: boolean }[];
  unit_statuses: { value: string; label: string }[]; compartment_kinds: { value: string; label: string }[];
  usage_modes: { value: string; label: string }[]; purposes: { value: string; label: string }[];
  temperature_policy: "warn" | "block"; sections: { id: number; code: string; name: string }[]; help: Record<string, string>;
}

export function useOrgOptions() {
  return useQuery({ queryKey: ["organization", "options"], queryFn: () => api<OrgOptions>("/organization/options/"), staleTime: 300_000 }).data;
}
export function useOrgTree(enabled = true) {
  return useQuery({ queryKey: ["organization", "tree"], queryFn: () => api<TreeNode[]>("/organization/tree/"), enabled });
}
export function useInvalidateOrg() {
  const qc = useQueryClient();
  return () => ["organization", "locations", "stock", "dashboard", "samples-equipment", "samples-tree", "samples"].forEach((k) => qc.invalidateQueries({ queryKey: [k] }));
}

const NODE_ICONS: Record<string, LucideIcon> = { site: Building2, building: Building, floor: Layers, area: LayoutPanelTop, room: DoorOpen, warehouse: Warehouse, none: HelpCircle };
const UNIT_ICONS: Record<string, LucideIcon> = {
  fridge: Thermometer, freezer: Snowflake, ult_freezer: ThermometerSnowflake, cold_room: ThermometerSnowflake, nitrogen: ThermometerSnowflake,
  warehouse: Warehouse, cabinet: Archive, gabinete: Archive, shelving: Rows3, container: Package, other: Box,
};
const COMP_ICONS: Record<string, LucideIcon> = { shelf: Rows3, drawer: Inbox, tray: Grid2x2, position: MapPin, compartment: Boxes };
/** Icono según el tipo de elemento (sede, refrigerador, cajón…). */
export function iconFor(n: Pick<TreeNode, "type" | "kind" | "unit_type">): LucideIcon {
  if (n.type === "node") return NODE_ICONS[n.kind ?? ""] ?? MapPin;
  if (n.type === "unit") return UNIT_ICONS[n.unit_type ?? ""] ?? Box;
  return COMP_ICONS[n.kind ?? ""] ?? Boxes;
}

export const keyOf = (n: Pick<TreeNode, "type" | "id">) => `${n.type}:${n.id}`;

const norm = (s: string) => s.normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();

/** Banda de temperatura de un elemento: ambiente (sin temperatura o ≥ 15 °C), refrigerado, congelado o ultracongelado. */
export function temperatureBand(n: TreeNode): "ambient" | "cold" | "frozen" | "ultra" {
  const hi = n.temp_max === null || n.temp_max === undefined || n.temp_max === "" ? null : Number(n.temp_max);
  const lo = n.temp_min === null || n.temp_min === undefined || n.temp_min === "" ? null : Number(n.temp_min);
  const ref = hi ?? lo;
  if (ref === null) return "ambient";
  if (ref <= -50) return "ultra";
  if (ref <= 0) return "frozen";
  if (ref < 15) return "cold";
  return "ambient";
}
export const BANDS = [["ambient", "Ambiente o sin control"], ["cold", "Refrigerado (2 a 8 °C)"], ["frozen", "Congelado"], ["ultra", "Ultracongelado"]] as const;

export interface TreeFilters { q: string; unitType: string; band: string; section: string; purpose: string; occupancy: string; inactive: boolean }
export const NO_FILTERS: TreeFilters = { q: "", unitType: "", band: "", section: "", purpose: "", occupancy: "", inactive: false };

function matches(n: TreeNode, f: TreeFilters, inheritedUnit?: TreeNode): boolean {
  if (!f.inactive && !n.is_active) return false;
  if (f.q) { const q = norm(f.q); if (!norm(n.name).includes(q) && !norm(n.code ?? "").includes(q) && !(n.barcode && norm(n.barcode) === q)) return false; }
  if (n.type === "node") return !(f.unitType || f.band || f.section || f.purpose || f.occupancy);
  const unit = n.type === "unit" ? n : inheritedUnit;
  if (f.unitType && unit?.unit_type !== f.unitType) return false;
  if (f.band && temperatureBand(n) !== f.band) return false;
  if (f.section && n.sections !== null && n.sections !== undefined && !n.sections.includes(Number(f.section))) return false;
  if (f.purpose && !(n.kinds ?? []).includes(f.purpose)) return false;
  if (f.occupancy === "occupied" && !n.occupied) return false;
  if (f.occupancy === "empty" && n.occupied) return false;
  return true;
}

/** Filtra el árbol conservando los ancestros de cada coincidencia. Sin filtros devuelve el árbol tal cual. */
export function filterTree(nodes: TreeNode[], f: TreeFilters, unit?: TreeNode): TreeNode[] {
  const active = !!(f.q || f.unitType || f.band || f.section || f.purpose || f.occupancy);
  const out: TreeNode[] = [];
  for (const n of nodes) {
    if (!f.inactive && !n.is_active) continue;
    const u = n.type === "unit" ? n : unit;
    const children = filterTree(n.children, f, u);
    if (!active || matches(n, f, u) || children.length) out.push({ ...n, children: active && matches(n, f, u) && !children.length ? filterTree(n.children, { ...NO_FILTERS, inactive: f.inactive }, u) : children });
  }
  return out;
}

export function flatten(nodes: TreeNode[], trail: TreeNode[] = []): { node: TreeNode; trail: TreeNode[] }[] {
  return nodes.flatMap((n) => [{ node: n, trail }, ...flatten(n.children, [...trail, n])]);
}
export const pathText = (trail: TreeNode[], n: TreeNode) => [...trail.filter((t) => t.id !== 0), n].map((t) => t.name).join(" → ");

export function countsText(c: Counts) {
  const parts = [c.stock ? `${c.stock} existencia${c.stock === 1 ? "" : "s"}` : "", c.racks ? `${c.racks} rack${c.racks === 1 ? "" : "s"}` : "", c.samples ? `${c.samples} muestra${c.samples === 1 ? "" : "s"}` : ""].filter(Boolean);
  return parts.length ? parts.join(" · ") : "Vacío";
}

const MODE_CLS: Record<string, string> = {
  general: "bg-sky-100 text-sky-800 dark:bg-sky-950 dark:text-sky-300",
  shared: "bg-violet-100 text-violet-800 dark:bg-violet-950 dark:text-violet-300",
  exclusive: "bg-amber-100 text-amber-800 dark:bg-amber-950 dark:text-amber-300",
};
export function ModeBadge({ mode, label }: { mode?: string | null; label?: string }) {
  if (!mode) return null;
  return <span className={`inline-flex whitespace-nowrap rounded-full px-2 py-0.5 text-xs font-medium ${MODE_CLS[mode] ?? MODE_CLS.general}`}>{label || ({ general: "Uso general", shared: "Compartida", exclusive: "Exclusiva" } as any)[mode]}</span>;
}

export function SectionNames({ ids, options, empty = "Todas las secciones" }: { ids?: number[] | null; options?: OrgOptions; empty?: string }) {
  if (ids === null || ids === undefined) return <>{empty}</>;
  const names = ids.map((id) => options?.sections.find((s) => s.id === id)?.name ?? `#${id}`);
  return <>{names.length ? names.join(", ") : empty}</>;
}

/** Aviso didáctico con la diferencia entre sección, infraestructura, unidad y compartimento. */
export function Concept({ k, options }: { k: "section" | "infrastructure" | "unit" | "compartment"; options?: OrgOptions }) {
  const text = options?.help?.[k];
  if (!text) return null;
  return <p className="mb-3 rounded-md border border-slate-200 bg-slate-50 px-3 py-2 text-sm text-slate-600 dark:border-slate-800 dark:bg-slate-900 dark:text-slate-300">{text}</p>;
}

export interface Place { unit: number | null; compartment: number | null; location: number | null; text: string }

/**
 * Selector jerárquico de ubicación física (unidad → compartimento) sobre la estructura centralizada.
 * `kind` limita a unidades que admiten reactivos o muestras; `section` a las autorizadas para esa sección.
 * Devuelve además la dirección de stock (`location`) cuando `kind` es "reagents".
 */
export function PlacePicker({ value, onChange, kind = "reagents", section, label = "Ubicación física", required, suggestion, exclude }: {
  value: Place; onChange: (p: Place) => void; kind?: "reagents" | "samples"; section?: number | string | null; label?: string; required?: boolean;
  suggestion?: { location: number; text: string } | null; exclude?: number | null;
}) {
  const tree = useOrgTree();
  const all = useMemo(() => flatten(tree.data ?? []), [tree.data]);
  const usable = (n: TreeNode) => n.is_active && n.active !== false && (n.kinds ?? []).includes(kind)
    && (!section || n.sections === null || n.sections === undefined || n.sections.includes(Number(section)));
  const units = all.filter((x) => x.node.type === "unit" && usable(x.node));
  const unit = units.find((x) => x.node.id === value.unit)?.node;
  const comps = unit ? flatten(unit.children).filter((x) => usable(x.node)) : [];
  const [error, setError] = useState("");
  const pick = async (u: TreeNode | undefined, c: TreeNode | undefined) => {
    setError("");
    if (!u) return onChange({ unit: null, compartment: null, location: null, text: "" });
    const trail = all.find((x) => x.node.type === "unit" && x.node.id === u.id)?.trail ?? [];
    const ctrail = c ? flatten(u.children).find((x) => x.node.id === c.id)?.trail ?? [] : [];
    const text = [pathText(trail, u), ...ctrail.map((t) => t.name), ...(c ? [c.name] : [])].join(" → ");
    let location = (c ? c.location_id : u.location_id) ?? null;
    if (kind === "reagents" && !location) {
      try { location = (await api("/organization/stock-location/", { params: c ? { compartment: c.id } : { unit: u.id } })).location; }
      catch (e) { setError((e as Error).message); }
    }
    onChange({ unit: u.id, compartment: c?.id ?? null, location, text });
  };
  // Sugerencia (ubicación predeterminada del producto): se propone, no se impone.
  useEffect(() => {
    if (!suggestion || value.unit || !all.length) return;
    const hit = all.find((x) => x.node.location_id === suggestion.location && usable(x.node));
    if (!hit) return;
    if (hit.node.type === "unit") pick(hit.node, undefined);
    else pick(all.find((x) => x.node.type === "unit" && x.node.id === hit.node.unit_id)?.node, hit.node);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [suggestion?.location, all.length]);
  return (
    <div className="grid gap-3 sm:grid-cols-2">
      <Field label={label} required={required} hint={suggestion && value.location === suggestion.location ? "Ubicación predeterminada del producto (sugerencia: puede cambiarla)." : undefined}>
        <select className="input" aria-label="Unidad de almacenamiento" value={value.unit ?? ""} onChange={(e) => pick(units.find((x) => x.node.id === Number(e.target.value))?.node, undefined)}>
          <option value="">— Unidad de almacenamiento —</option>
          {units.map(({ node, trail }) => <option key={node.id} value={node.id}>{pathText(trail, node)}{node.temperature ? ` · ${node.temperature}` : ""}</option>)}
        </select>
      </Field>
      <Field label="Ubicación o compartimento" hint={unit && !comps.length ? "Esta unidad no tiene compartimentos: se usa la unidad completa." : undefined}>
        <select className="input" aria-label="Ubicación o compartimento" value={value.compartment ?? ""} disabled={!unit} onChange={(e) => pick(unit, comps.find((x) => x.node.id === Number(e.target.value))?.node)}>
          <option value="">{unit ? "Unidad completa (sin compartimento)" : "—"}</option>
          {comps.filter((x) => x.node.location_id !== exclude || !exclude).map(({ node, trail }) => <option key={node.id} value={node.id}>{[...trail, node].map((t) => t.name).join(" → ")}</option>)}
        </select>
      </Field>
      {error && <p className="text-sm text-red-600 sm:col-span-2">{error}</p>}
    </div>
  );
}
export const EMPTY_PLACE: Place = { unit: null, compartment: null, location: null, text: "" };

export function Stat({ label, value, hint }: { label: string; value: ReactNode; hint?: string }) {
  return <div className="rounded-md border border-slate-200 p-3 dark:border-slate-800"><div className="text-xs font-medium uppercase tracking-wide text-slate-500">{label}</div><div className="mt-1 text-xl font-semibold tabular-nums">{value}</div>{hint && <div className="text-xs text-slate-500">{hint}</div>}</div>;
}

export const PHYSICAL_KEYS = ["site", "building", "floor", "unit", "compartment", "usage_mode"] as const;
export type PhysicalValues = Partial<Record<(typeof PHYSICAL_KEYS)[number], string>>;

/**
 * Filtros de ubicación física (sede, edificio, piso, unidad, compartimento y modalidad), independientes del filtro por
 * sección. `only` limita los que se muestran (p. ej. los que admite un informe). Sin infraestructura registrada, los
 * niveles vacíos no aparecen.
 */
export function PhysicalFilters({ values, set, only, className = "input w-auto max-w-[15rem]" }: { values: PhysicalValues; set: (p: PhysicalValues) => void; only?: readonly string[]; className?: string }) {
  const tree = useOrgTree();
  const all = useMemo(() => flatten(tree.data ?? []), [tree.data]);
  const show = (k: string) => !only || only.includes(k);
  const level = (kind: string) => all.filter((x) => x.node.type === "node" && x.node.kind === kind);
  const inside = (x: { trail: TreeNode[] }, key: "site" | "building" | "floor") => !values[key] || x.trail.some((t) => t.type === "node" && String(t.id) === values[key]);
  const units = all.filter((x) => x.node.type === "unit" && inside(x, "site") && inside(x, "building") && inside(x, "floor") && (!values.usage_mode || x.node.usage_mode === values.usage_mode));
  const unit = all.find((x) => x.node.type === "unit" && String(x.node.id) === values.unit)?.node;
  const comps = unit ? flatten(unit.children) : [];
  const sel = (key: (typeof PHYSICAL_KEYS)[number], label: string, all_: string, opts: { value: string | number; label: string }[], reset: PhysicalValues = {}) => show(key) && (opts.length > 0 || values[key]) ? (
    <select key={key} className={className} aria-label={label} value={values[key] ?? ""} onChange={(e) => set({ [key]: e.target.value, ...reset })}>
      <option value="">{all_}</option>
      {opts.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
    </select>) : null;
  return (<>
    {sel("site", "Sede", "Todas las sedes", level("site").map((x) => ({ value: x.node.id, label: x.node.name })), { building: "", floor: "", unit: "", compartment: "" })}
    {sel("building", "Edificio", "Todos los edificios", level("building").filter((x) => inside(x, "site")).map((x) => ({ value: x.node.id, label: x.node.name })), { floor: "", unit: "", compartment: "" })}
    {sel("floor", "Piso", "Todos los pisos", level("floor").filter((x) => inside(x, "site") && inside(x, "building")).map((x) => ({ value: x.node.id, label: pathText(x.trail, x.node) })), { unit: "", compartment: "" })}
    {sel("usage_mode", "Modalidad de uso", "Todas las modalidades", [{ value: "general", label: "Uso general" }, { value: "shared", label: "Uso compartido" }, { value: "exclusive", label: "Uso exclusivo" }], { unit: "", compartment: "" })}
    {sel("unit", "Unidad de almacenamiento", "Todas las unidades", units.map((x) => ({ value: x.node.id, label: x.node.name })), { compartment: "" })}
    {unit && sel("compartment", "Compartimento", "Toda la unidad", comps.map((x) => ({ value: x.node.id, label: [...x.trail, x.node].map((t) => t.name).join(" → ") })))}
  </>);
}
