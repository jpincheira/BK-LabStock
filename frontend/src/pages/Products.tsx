import { fmtMoney, fmtQty } from "../api";
import { useAuth } from "../auth";
import { ACTIVE_FIELD, activeFilter, CrudPage, FieldDef } from "../components/CrudPage";
import { useOptions } from "../hooks";
import { useState } from "react";
import { Attachments } from "../components/Attachments";
import { ProductCodes } from "../components/ProductCodes";
import { ActiveBadge, Button, Modal, StateBadge } from "../ui";

const CRIT = [{ value: "low", label: "Baja" }, { value: "medium", label: "Media" }, { value: "high", label: "Alta" }, { value: "critical", label: "Crítica" }];
const CUR = ["CLP", "USD", "EUR"].map((c) => ({ value: c, label: c }));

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

export default function Products() {
  const { can } = useAuth();
  const prices = can("products.view_prices");
  const categories = useOptions("categories");
  const [docs, setDocs] = useState<any>(null);
  const [codes, setCodes] = useState<any>(null);
  const fields: FieldDef[] = [
    { group: "Identificación", name: "internal_code", label: "Identificador interno", required: true },
    { group: "Identificación", name: "name", label: "Nombre del producto", required: true },
    { group: "Identificación", name: "trade_name", label: "Nombre comercial" },
    { group: "Identificación", name: "category", label: "Categoría", type: "select", resource: "categories", optionLabel: (c) => c.full_name },
    { group: "Identificación", name: "manufacturer", label: "Fabricante" },
    { group: "Identificación", name: "brand", label: "Marca" },
    { group: "Identificación", name: "catalog_number", label: "Referencia / n.º de catálogo" },
    { group: "Identificación", name: "manufacturer_barcode", label: "Código de barras del fabricante", hint: "GTIN/EAN principal. Para más códigos (otros GTIN, proveedores, propietarios) use el botón «Códigos» del listado." },
    { group: "Identificación", name: "internal_barcode", label: "Código de barras interno" },
    { group: "Identificación", name: "regulatory_class", label: "Clasificación", type: "select", options: [{ value: "IVD", label: "IVD" }, { value: "RUO", label: "RUO" }, { value: "NA", label: "No aplica" }], default: "NA", required: true },
    { group: "Identificación", name: "description", label: "Descripción", type: "textarea" },
    { group: "Presentación y stock", name: "unit", label: "Unidad de medida", type: "select", resource: "units", required: true },
    { group: "Presentación y stock", name: "presentation", label: "Presentación comercial" },
    { group: "Presentación y stock", name: "units_per_package", label: "Unidades por caja o kit", type: "number", step: "1" },
    { group: "Presentación y stock", name: "tests_per_kit", label: "Determinaciones por kit", type: "number", step: "1" },
    { group: "Presentación y stock", name: "conversions", default: [], label: "Unidades alternativas (para ingresar o consumir por caja, pack, etc.)", type: "custom", render: (v, set, all) => <Conversions value={v} onChange={set} baseUnit={all.unit} /> },
    { group: "Presentación y stock", name: "min_stock", label: "Stock mínimo", type: "number", default: "0", required: true },
    { group: "Presentación y stock", name: "max_stock", label: "Stock máximo", type: "number" },
    { group: "Presentación y stock", name: "reorder_point", label: "Punto de reposición", type: "number" },
    { group: "Presentación y stock", name: "lead_time_days", label: "Tiempo de reposición (días)", type: "number", step: "1" },
    { group: "Presentación y stock", name: "criticality", label: "Criticidad", type: "select", options: CRIT, default: "medium", required: true },
    ...(prices ? [
      { group: "Presentación y stock", name: "reference_price", label: "Precio de referencia", type: "number" } as FieldDef,
      { group: "Presentación y stock", name: "currency", label: "Moneda", type: "select", options: CUR, default: "CLP", required: true } as FieldDef,
    ] : []),
    { group: "Almacenamiento y estabilidad", name: "storage_conditions", label: "Condiciones de almacenamiento" },
    { group: "Almacenamiento y estabilidad", name: "compatible_equipment", label: "Equipos o metodologías compatibles" },
    { group: "Almacenamiento y estabilidad", name: "temp_min", label: "Temperatura mínima (°C)", type: "number" },
    { group: "Almacenamiento y estabilidad", name: "temp_max", label: "Temperatura máxima (°C)", type: "number" },
    { group: "Almacenamiento y estabilidad", name: "stability_after_opening_days", label: "Estabilidad tras apertura (días)", type: "number", step: "1" },
    { group: "Almacenamiento y estabilidad", name: "stability_after_reconstitution_days", label: "Estabilidad tras reconstitución (días)", type: "number", step: "1" },
    { group: "Almacenamiento y estabilidad", name: "expiry_alert_days", label: "Anticipación de alerta de vencimiento (días)", type: "number", step: "1", hint: "Vacío: la de la categoría, la sección o la configuración general." },
    { group: "Almacenamiento y estabilidad", name: "has_expiry", label: "Controla fecha de vencimiento", type: "checkbox", default: true },
    { group: "Almacenamiento y estabilidad", name: "requires_quarantine", label: "Ingresa en cuarentena hasta su liberación", type: "checkbox" },
    { group: "Asociaciones", name: "sections", label: "Secciones autorizadas (vacío = todas)", type: "multiselect", resource: "sections" },
    { group: "Asociaciones", name: "suppliers", label: "Proveedores asociados", type: "multiselect", resource: "suppliers", optionLabel: (s) => s.trade_name || s.legal_name },
    { group: "Asociaciones", name: "notes", label: "Observaciones", type: "textarea" },
    { group: "Asociaciones", ...ACTIVE_FIELD },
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
      managePerm="products.manage" filterKey="products" newLabel="Nuevo producto" wide searchPlaceholder="Nombre, código, referencia o código de barras"
      filterDefaults={{ category: "", is_active: "" }}
      extraFilters={(v, set) => (<>
        <select className="input w-auto" value={v.category} onChange={(e) => set({ category: e.target.value })} aria-label="Categoría">
          <option value="">Todas las categorías</option>
          {categories.map((c: any) => <option key={c.id} value={c.id}>{c.full_name}</option>)}
        </select>
        {activeFilter(v, set)}
      </>)}
      columns={[
        { header: "Código", cell: (r) => <span className="font-mono">{r.internal_code}</span> },
        { header: "Producto", cell: (r) => <div><div className="font-medium">{r.name}</div><div className="text-xs text-slate-500">{[r.manufacturer, r.catalog_number].filter(Boolean).join(" · ")}</div></div> },
        { header: "Categoría", cell: (r) => r.category_name ?? "—" },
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
