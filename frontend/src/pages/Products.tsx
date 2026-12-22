import { useQueryClient } from "@tanstack/react-query";
import { Link2, Plus } from "lucide-react";
import { useState } from "react";
import { api, fmtMoney, fmtQty } from "../api";
import { useAuth } from "../auth";
import { ACTIVE_FIELD, activeFilter, CrudPage, FieldDef } from "../components/CrudPage";
import { MultiFilter, Opt, SearchSelect } from "../components/SearchSelect";
import { useOptions } from "../hooks";
import { Attachments } from "../components/Attachments";
import { ProductCodes } from "../components/ProductCodes";
import { ActiveBadge, Button, ErrorNote, Field, Modal, StateBadge, useToast } from "../ui";

const CUR = ["CLP", "USD", "EUR"].map((c) => ({ value: c, label: c }));
const supName = (s: any) => s.trade_name || s.legal_name;
const ids = (v: any): string[] => (Array.isArray(v) ? v.map(String) : []);

function Conversions({ value, onChange, baseUnit }: { value: any[] | undefined; onChange: (v: any[]) => void; baseUnit: string }) {
  const units = useOptions("units");
  const rows = Array.isArray(value) ? value : [];
  const base = units.find((u: any) => String(u.id) === String(baseUnit));
  const set = (i: number, patch: any) => onChange(rows.map((r, j) => (j === i ? { ...r, ...patch } : r)));
  return (
    <div className="space-y-2 rounded-md border border-slate-300 p-2 dark:border-slate-700">
      {rows.map((r, i) => (
        <div key={i} className="flex flex-wrap items-center gap-2 text-sm">
          <span>1</span>
          <select className="input w-auto" aria-label="Unidad alternativa" value={r.unit ?? ""} onChange={(e) => set(i, { unit: e.target.value })}>
            <option value="">— Unidad —</option>{units.filter((u: any) => String(u.id) !== String(baseUnit)).map((u: any) => <option key={u.id} value={u.id}>{u.name}</option>)}
          </select>
          <span>=</span>
          <input type="number" min="0.0001" step="any" className="input w-28" aria-label="Factor" value={r.factor ?? ""} onChange={(e) => set(i, { factor: e.target.value })} />
          <span>{base?.name ?? "unidades base"}</span>
          <button type="button" className="text-red-700 hover:underline" onClick={() => onChange(rows.filter((_, j) => j !== i))}>Quitar</button>
        </div>
      ))}
      <button type="button" className="text-sm text-primary hover:underline" onClick={() => onChange([...rows, { unit: "", factor: "" }])}>+ Agregar unidad alternativa</button>
    </div>
  );
}

/** Categoría y subcategoría (jerarquía de Categorías y listas). El reactivo guarda la más específica. */
function CategoryFields({ value, onChange }: { value: any; onChange: (v: any) => void }) {
  const cats = useOptions("categories");
  const current = cats.find((c: any) => String(c.id) === String(value));
  const top = current ? (current.parent ? String(current.parent) : String(current.id)) : "";
  const sub = current?.parent ? String(current.id) : "";
  const keep = (c: any) => c.is_active || String(c.id) === top || String(c.id) === sub;
  const tops: Opt[] = cats.filter((c: any) => !c.parent && keep(c)).map((c: any) => ({ value: String(c.id), label: c.name + (c.is_active ? "" : " (inactiva)") }));
  const subs: Opt[] = cats.filter((c: any) => top && String(c.parent) === top && keep(c)).map((c: any) => ({ value: String(c.id), label: c.name + (c.is_active ? "" : " (inactiva)") }));
  return (
    <div className="grid gap-3 sm:grid-cols-2">
      <Field label="Categoría"><SearchSelect name="category" ariaLabel="Categoría" options={tops} value={top} onChange={(v) => onChange(v)} /></Field>
      <Field label="Subcategoría" hint={top && !subs.length ? "Esta categoría no tiene subcategorías." : undefined}>
        <SearchSelect name="subcategory" ariaLabel="Subcategoría" options={subs} value={sub} disabled={!top || !subs.length} placeholder={top ? "— Sin subcategoría —" : "Elija una categoría"} onChange={(v) => onChange(v || top || null)} />
      </Field>
    </div>
  );
}

/** Marca, proveedores asociados y proveedor preferente, con la relación dinámica Marca ↔ Proveedor. */
function CommercialFields({ values, setMany }: { values: Record<string, any>; setMany: (p: Record<string, any>) => void }) {
  const { can } = useAuth();
  const toast = useToast();
  const qc = useQueryClient();
  const canLink = can("suppliers.manage");
  const brands = useOptions("brands");
  const suppliers = useOptions("suppliers");
  const [showAll, setShowAll] = useState(false);
  const [error, setError] = useState("");
  const brand = values.brand != null && values.brand !== "" ? String(values.brand) : "";
  const selected = ids(values.suppliers);
  const preferred = values.preferred_supplier != null && values.preferred_supplier !== "" ? String(values.preferred_supplier) : "";
  const sells = (s: any, b: string) => (s.brands ?? []).map(String).includes(b);
  const supById = (id: string) => suppliers.find((s: any) => String(s.id) === id);

  // Marcas: si ya hay proveedores elegidos, solo las que comercializan todos ellos.
  const chosen = selected.map(supById).filter(Boolean);
  const brandOpts: Opt[] = brands
    .filter((b: any) => (b.is_active || String(b.id) === brand) && (brand === String(b.id) || !chosen.length || chosen.every((s: any) => sells(s, String(b.id)))))
    .map((b: any) => ({ value: String(b.id), label: b.name + (b.is_active ? "" : " (inactiva)"), muted: !b.is_active }));
  // Proveedores: si hay marca, solo los que la comercializan (salvo «mostrar todos» para quien puede asociar).
  const supOpts: Opt[] = suppliers
    .filter((s: any) => (s.is_active || selected.includes(String(s.id))) && (!brand || showAll || sells(s, brand) || selected.includes(String(s.id))))
    .map((s: any) => ({ value: String(s.id), label: supName(s) + (s.is_active ? "" : " (inactivo)"), muted: !s.is_active,
      hint: brand && !sells(s, brand) ? "no comercializa la marca" : s.lead_time_days != null ? `${s.lead_time_days} días` : undefined }));
  const missing = brand ? chosen.filter((s: any) => !sells(s, brand)) : [];
  const brandName = brands.find((b: any) => String(b.id) === brand)?.name ?? "";
  const pref = supById(preferred) ?? (chosen.length === 1 ? chosen[0] : null);

  const refresh = () => { qc.invalidateQueries({ queryKey: ["suppliers"] }); qc.invalidateQueries({ queryKey: ["brands"] }); };
  const link = async (s: any) => {
    try { await api(`/suppliers/${s.id}/add-brand/`, { method: "POST", body: { brand: Number(brand) } }); toast("ok", `${brandName} quedó asociada a ${supName(s)}.`); refresh(); setError(""); }
    catch (e) { setError((e as Error).message); }
  };
  const createBrand = async (name: string, close: () => void) => {
    try {
      const b = await api("/brands/", { method: "POST", body: { name, suppliers: selected.map(Number) } });
      toast("ok", `Marca «${b.name}» creada${selected.length ? " y asociada a los proveedores elegidos" : ""}.`);
      refresh(); setMany({ brand: String(b.id) }); close(); setError("");
    } catch (e) { setError((e as Error).message); close(); }
  };
  const setSuppliers = (v: string[]) => setMany({ suppliers: v, preferred_supplier: v.includes(preferred) ? preferred : v.length === 1 ? v[0] : null });

  return (
    <div className="space-y-3">
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Marca" hint={chosen.length && !brand ? "Se muestran las marcas que comercializan los proveedores elegidos." : undefined}>
          <SearchSelect name="brand" ariaLabel="Marca" options={brandOpts} value={brand} onChange={(v) => setMany({ brand: v })}
            emptyText={chosen.length ? "Los proveedores elegidos no comercializan ninguna marca registrada." : "Sin coincidencias."}
            footer={canLink ? (q, close) => q.trim() && !brands.some((b: any) => b.name.toLowerCase() === q.trim().toLowerCase())
              ? <button type="button" className="flex items-center gap-1 text-sm text-primary hover:underline" onClick={() => createBrand(q.trim(), close)}><Plus size={14} />Crear la marca «{q.trim()}»</button>
              : <span className="text-xs text-slate-500">Escriba el nombre para crear una marca nueva.</span> : undefined} />
        </Field>
        <Field label="Proveedor preferente" hint={pref ? `Tiempo de reposición: ${pref.lead_time_days != null ? `${pref.lead_time_days} días` : "No configurado"} (tiempo habitual de entrega de ${supName(pref)}).` : "Se usa para estimar la reposición."}>
          <SearchSelect name="preferred_supplier" ariaLabel="Proveedor preferente" placeholder={selected.length ? "— Sin preferente —" : "Elija primero los proveedores"} disabled={!selected.length}
            options={supOpts.filter((o) => selected.includes(o.value))} value={preferred} onChange={(v) => setMany({ preferred_supplier: v })} />
        </Field>
      </div>
      <Field label="Proveedores asociados" hint={brand ? `Se muestran los proveedores que comercializan ${brandName}.` : "Proveedores registrados en Abastecimiento → Proveedores."}>
        <SearchSelect name="suppliers" ariaLabel="Proveedores asociados" multiple options={supOpts} value={selected} onChange={setSuppliers}
          emptyText={brand ? `Ningún proveedor comercializa ${brandName}.` : "Sin coincidencias."}
          footer={brand && canLink ? () => (
            <label className="flex items-center gap-2 text-xs"><input type="checkbox" checked={showAll} onChange={(e) => setShowAll(e.target.checked)} />Mostrar también proveedores que aún no comercializan {brandName}</label>
          ) : undefined} />
      </Field>
      {missing.length > 0 && (
        <div role="alert" className="space-y-1 rounded-md border border-orange-300 bg-orange-50 p-2 text-sm text-orange-900 dark:border-orange-800 dark:bg-orange-950/40 dark:text-orange-200">
          {missing.map((s: any) => (
            <div key={s.id} className="flex flex-wrap items-center gap-2">
              <span>{supName(s)} no comercializa {brandName}. No se puede guardar esta combinación.</span>
              {canLink && s.is_active
                ? <Button variant="secondary" className="py-1" onClick={() => link(s)}><Link2 size={14} />Asociar {brandName} a {supName(s)}</Button>
                : <span className="text-xs">Pida a quien administra proveedores que asocie la marca, o quite el proveedor.</span>}
            </div>
          ))}
        </div>
      )}
      <ErrorNote>{error}</ErrorNote>
    </div>
  );
}

export default function Products() {
  const { can } = useAuth();
  const prices = can("products.view_prices");
  const brands = useOptions("brands");
  const suppliers = useOptions("suppliers");
  const categories = useOptions("categories");
  const sections = useOptions("sections");
  const temps = useOptions("option-items", { option_list__code: "temperaturas_almacenamiento" });
  const equipos = useOptions("option-items", { option_list__code: "equipos" });
  const metodologias = useOptions("option-items", { option_list__code: "metodologias" });
  const [docs, setDocs] = useState<any>(null);
  const [codes, setCodes] = useState<any>(null);
  const opt = (rows: any[], label: (r: any) => string = (r) => r.name ?? r.label): Opt[] => rows.map((r: any) => ({ value: String(r.id), label: label(r) + (r.is_active === false ? " (inactivo)" : ""), muted: r.is_active === false }));
  const G = { general: "Información general", commercial: "Información comercial", storage: "Presentación y almacenamiento", stock: "Control de inventario", tech: "Información técnica" };
  const fields: FieldDef[] = [
    { group: G.general, name: "internal_code", label: "Identificador interno", required: true },
    { group: G.general, name: "name", label: "Nombre del reactivo", required: true },
    { group: G.general, name: "trade_name", label: "Nombre comercial" },
    { group: G.general, name: "catalog_number", label: "Referencia o número de catálogo" },
    { group: G.general, name: "description", label: "Descripción", type: "textarea" },
    { group: G.general, name: "manufacturer_barcode", label: "GTIN", hint: "GTIN/EAN principal del fabricante." },
    { group: G.general, name: "internal_barcode", label: "Código de barras interno" },
    { group: G.general, name: "alt_codes", hidden: false, label: "Códigos de barras alternativos", type: "custom", render: (_v, _s, all) => all.id
      ? <Button variant="secondary" onClick={() => setCodes({ id: all.id, name: all.name })}>Ver y editar los códigos alternativos</Button>
      : <span className="text-sm text-slate-500">Disponible después de guardar el reactivo (otros GTIN, códigos de proveedor y propietarios).</span> },
    { group: G.general, name: "category", label: "Categoría y subcategoría", type: "custom", render: (v, set) => <CategoryFields value={v} onChange={set} /> },
    { group: G.general, ...ACTIVE_FIELD, label: "Activo (estado)" },
    { group: G.commercial, name: "brand", label: "Marca, proveedores y proveedor preferente", type: "custom", default: null, render: (_v, _s, all, setMany) => <CommercialFields values={all} setMany={setMany} /> },
    { group: G.commercial, name: "suppliers", label: "Proveedores asociados", type: "custom", default: [], hidden: true },
    { group: G.commercial, name: "preferred_supplier", label: "Proveedor preferente", type: "custom", default: null, hidden: true },
    ...(prices ? [
      { group: G.commercial, name: "reference_price", label: "Precio de referencia", type: "number" } as FieldDef,
      { group: G.commercial, name: "currency", label: "Moneda", type: "select", options: CUR, default: "CLP", required: true } as FieldDef,
    ] : []),
    { group: G.storage, name: "unit", label: "Unidad de medida", type: "select", resource: "units", required: true },
    { group: G.storage, name: "presentation", label: "Presentación comercial" },
    { group: G.storage, name: "units_per_package", label: "Unidades por presentación", type: "number", step: "1" },
    { group: G.storage, name: "tests_per_kit", label: "Número de determinaciones", type: "number", step: "1" },
    { group: G.storage, name: "storage_temperature", label: "Temperatura de almacenamiento", type: "combo", resource: "option-items", params: { option_list__code: "temperaturas_almacenamiento" }, optionLabel: (o) => o.label, hint: "Opciones de Categorías y listas → Temperaturas de almacenamiento." },
    { group: G.storage, name: "storage_conditions", label: "Condiciones especiales de almacenamiento", hint: "Opcional, p. ej. «Proteger de la luz»." },
    { group: G.storage, name: "stability_after_opening_days", label: "Estabilidad después de apertura (días)", type: "number", step: "1" },
    { group: G.storage, name: "stability_after_reconstitution_days", label: "Estabilidad después de reconstitución (días)", type: "number", step: "1" },
    { group: G.storage, name: "has_expiry", label: "Controla fecha de vencimiento", type: "checkbox", default: true },
    { group: G.storage, name: "expiry_alert_days", label: "Anticipación de alerta de vencimiento (días)", type: "number", step: "1", hint: "Vacío: la de la categoría, la sección o la configuración general." },
    { group: G.storage, name: "conversions", default: [], label: "Unidades alternativas (para ingresar o consumir por caja, pack, etc.)", type: "custom", render: (v, set, all) => <Conversions value={v} onChange={set} baseUnit={all.unit} /> },
    // 1.7.0: la sección indica QUIÉN usa el producto; es independiente de dónde se guarda. Lista vacía = todas.
    { group: G.stock, name: "sections", label: "Secciones que utilizan este producto", type: "custom", default: [], render: (v, setVal) => <SectionModePicker value={v ?? []} onChange={setVal} sections={sections} /> },
    { group: G.stock, name: "default_location", label: "Ubicación física predeterminada", type: "combo", resource: "locations", full: true, optionLabel: (l) => `${l.physical_path || l.path || l.name} · ${l.code}`, hint: "Es una sugerencia al registrar ingresos: las existencias reales pueden estar en otras ubicaciones y trasladarse." },
    { group: G.stock, name: "additional_locations", label: "Ubicaciones adicionales", type: "multicombo", resource: "locations", default: [], full: true, optionLabel: (l) => `${l.physical_path || l.path || l.name} · ${l.code}`, hint: "Incluya otros equipos centrales o satélites sin repetir la ubicación predeterminada." },
    { group: G.stock, name: "min_stock", label: "Stock mínimo", type: "number", default: "0", required: true, hint: "Bajo este valor se generan las alertas y sugerencias de compra." },
    { group: G.stock, name: "max_stock", label: "Stock máximo", type: "number" },
    { group: G.tech, name: "equipment", label: "Equipos compatibles", type: "multicombo", resource: "option-items", params: { option_list__code: "equipos" }, optionLabel: (o) => o.label },
    { group: G.tech, name: "methodologies", label: "Metodologías asociadas", type: "multicombo", resource: "option-items", params: { option_list__code: "metodologias" }, optionLabel: (o) => o.label },
    { group: G.tech, name: "regulatory_class", label: "Clasificación IVD o RUO", type: "select", options: [{ value: "IVD", label: "IVD" }, { value: "RUO", label: "RUO" }, { value: "NA", label: "No aplica" }], default: "NA", required: true },
    { group: G.tech, name: "requires_quarantine", label: "Requiere evaluación y liberación de lote", type: "checkbox" },
    { group: G.tech, name: "documents", label: "Documentación técnica", type: "custom", render: (_v, _s, all) => all.id
      ? <Button variant="secondary" onClick={() => setDocs({ id: all.id, name: all.name })}>Fichas técnicas, insertos y hojas de seguridad</Button>
      : <span className="text-sm text-slate-500">Disponible después de guardar el reactivo.</span> },
    { group: G.tech, name: "notes", label: "Observaciones", type: "textarea" },
  ];
  return (
    <>
    {codes && (
      <Modal title={`Códigos de barras · ${codes.name}`} onClose={() => setCodes(null)} wide>
        <ProductCodes product={codes} canManage={can("products.manage")} />
      </Modal>
    )}
    {docs && (
      <Modal title={`Documentos e imágenes · ${docs.name}`} onClose={() => setDocs(null)} wide>
        <Attachments entity="product" id={docs.id} canManage={can("products.manage")} kinds={["image", "datasheet", "sds", "coa", "other"]} title="Imágenes, fichas técnicas, insertos y hojas de seguridad" />
      </Modal>
    )}
    <CrudPage<any> title="Catálogo de reactivos" subtitle="Catálogo maestro de productos. Las existencias se gestionan por lote en Inventario." resource="products" customEntity="product" customScope={(v) => ({ category: v.category })}
      managePerm="products.manage" filterKey="products" newLabel="Nuevo producto" wide searchPlaceholder="Nombre, código, referencia, marca o proveedor"
      filterDefaults={{ brand: "", suppliers: "", preferred_supplier: "", category: "", subcategory: "", sections: "", storage_temperature: "", equipment: "", methodologies: "", is_active: "" }}
      extraFilters={(v, set) => (<>
        <MultiFilter label="Marca" options={opt(brands)} value={v.brand} onChange={(x) => set({ brand: x })} />
        <MultiFilter label="Proveedor" options={opt(suppliers, supName)} value={v.suppliers} onChange={(x) => set({ suppliers: x })} />
        <MultiFilter label="Proveedor preferente" options={opt(suppliers, supName)} value={v.preferred_supplier} onChange={(x) => set({ preferred_supplier: x })} />
        <MultiFilter label="Categoría" options={opt(categories.filter((c: any) => !c.parent))} value={v.category} onChange={(x) => set({ category: x })} />
        <MultiFilter label="Subcategoría" options={opt(categories.filter((c: any) => c.parent), (c) => c.full_name)} value={v.subcategory} onChange={(x) => set({ subcategory: x })} />
        <MultiFilter label="Sección" options={opt(sections)} value={v.sections} onChange={(x) => set({ sections: x })} />
        <MultiFilter label="Temperatura" options={opt(temps)} value={v.storage_temperature} onChange={(x) => set({ storage_temperature: x })} />
        <MultiFilter label="Equipo" options={opt(equipos)} value={v.equipment} onChange={(x) => set({ equipment: x })} />
        <MultiFilter label="Metodología" options={opt(metodologias)} value={v.methodologies} onChange={(x) => set({ methodologies: x })} />
        {activeFilter(v, set)}
      </>)}
      columns={[
        { header: "Código", cell: (r) => <span className="font-mono">{r.internal_code}</span> },
        { header: "Producto", cell: (r) => <div><div className="font-medium">{r.name}</div><div className="text-xs text-slate-500">{[r.brand_name, r.catalog_number].filter(Boolean).join(" · ")}</div></div> },
        { header: "Categoría", cell: (r) => r.category_name ?? "—" },
        { header: "Quién lo usa", cell: (r) => <span title={(r.section_names ?? []).join(", ")}>{r.section_mode?.mode === "all" ? "Todas las secciones" : r.section_mode?.mode === "one" ? r.section_names?.[0] : `${r.section_names?.length ?? 0} secciones`}</span> },
        { header: "Proveedor preferente", cell: (r) => { const p = (r.supplier_details ?? []).find((s: any) => s.is_preferred); return p ? p.name : (r.supplier_details?.length ? <span className="text-slate-500">{r.supplier_details.length} sin preferente</span> : "—"); } },
        { header: "Temperatura", cell: (r) => r.storage_temperature_label ?? "—" },
        { header: "Stock", className: "text-right", cell: (r) => <span className="tabular-nums">{fmtQty(r.stock_total)} {r.unit_name}</span> },
        { header: "Mínimo", className: "text-right", cell: (r) => <span className="tabular-nums">{fmtQty(r.min_stock)}</span> },
        { header: "Nivel", cell: (r) => (Number(r.stock_total) <= 0 ? <StateBadge state="depleted" label="Sin stock" /> : Number(r.stock_total) < Number(r.min_stock) ? <StateBadge state="low" label="Bajo mínimo" /> : <StateBadge state="available" />) },
        ...(prices ? [{ header: "Precio ref.", className: "text-right", cell: (r: any) => fmtMoney(r.reference_price, r.currency) }] : []),
        { header: "Estado", cell: (r) => <ActiveBadge active={r.is_active} /> },
        { header: "", className: "text-right", cell: (r) => <div className="flex justify-end"><Button variant="ghost" onClick={() => setCodes(r)}>Códigos</Button><Button variant="ghost" onClick={() => setDocs(r)}>Documentos</Button></div> },
      ]}
      fields={fields} />
    </>
  );
}

/** Modalidad de uso del producto, explícita: todas las secciones, una o varias. Se guarda como lista (vacía = todas). */
export function SectionModePicker({ value, onChange, sections }: { value: any; onChange: (v: number[]) => void; sections: any[] }) {
  const ids = (Array.isArray(value) ? value : []).map(Number);
  const [mode, setMode] = useState<"all" | "one" | "several">(ids.length === 0 ? "all" : ids.length === 1 ? "one" : "several");
  const pick = (m: "all" | "one" | "several") => { setMode(m); if (m === "all") onChange([]); else if (m === "one") onChange(ids.slice(0, 1)); };
  const options = sections.filter((x: any) => x.is_active !== false || ids.includes(x.id)).map((x: any) => ({ value: String(x.id), label: x.name }));
  const MODES: ["all" | "one" | "several", string, string][] = [["all", "Todas las secciones", "Uso general: cualquier sección puede consumirlo."], ["one", "Una sección", "Uso exclusivo de esa sección."], ["several", "Varias secciones", "Uso compartido entre las secciones elegidas."]];
  return (
    <div className="space-y-2" data-testid="section-mode">
      <div className="grid gap-2 sm:grid-cols-3" role="radiogroup" aria-label="Secciones que utilizan este producto">
        {MODES.map(([m, label, hint]) => (
          <label key={m} className={`flex cursor-pointer gap-2 rounded-md border p-2 text-sm ${mode === m ? "border-primary bg-primary/5" : "border-slate-200 dark:border-slate-700"}`}>
            <input type="radio" name="section_mode" className="mt-0.5" checked={mode === m} onChange={() => pick(m)} />
            <span><span className="block font-medium">{label}</span><span className="block text-xs font-normal text-slate-500">{hint}</span></span>
          </label>))}
      </div>
      {mode !== "all" && <SearchSelect name="sections" ariaLabel="Secciones autorizadas" multiple={mode === "several"} options={options}
        value={mode === "several" ? ids.map(String) : (ids[0] != null ? String(ids[0]) : null) as any}
        onChange={(x: any) => onChange((Array.isArray(x) ? x : x ? [x] : []).map(Number))} placeholder={mode === "one" ? "— Seleccione la sección —" : "— Seleccione dos o más secciones —"} />}
      <p className="text-xs text-slate-500">Las secciones autorizadas comparten un único stock físico: no se duplican existencias. Compartir un refrigerador o una bodega con otra sección no le da acceso a este producto.</p>
    </div>
  );
}
