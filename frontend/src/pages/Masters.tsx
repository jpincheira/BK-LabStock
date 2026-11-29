import { ACTIVE_FIELD, activeFilter, CrudPage } from "../components/CrudPage";
import { useOptions } from "../hooks";
import { ActiveBadge } from "../ui";

export function Sections() {
  return (
    <CrudPage<any> title="Secciones" subtitle="Áreas del laboratorio con inventario independiente." resource="sections" managePerm="sections.manage" filterKey="sections"
      extraFilters={activeFilter} newLabel="Nueva sección" invalidate={["locations"]}
      columns={[
        { header: "Código", cell: (r) => <span className="font-mono">{r.code}</span> },
        { header: "Nombre", cell: (r) => r.name },
        { header: "Depende de", cell: (r) => r.parent_name ?? "—" },
        { header: "Centro de costos", cell: (r) => r.cost_center || "—" },
        { header: "Estado", cell: (r) => <ActiveBadge active={r.is_active} /> },
      ]}
      fields={[
        { name: "code", label: "Código", required: true },
        { name: "name", label: "Nombre", required: true },
        { name: "parent", label: "Sección superior", type: "select", resource: "sections" },
        { name: "cost_center", label: "Centro de costos" },
        { name: "responsibles", label: "Responsables", type: "multiselect", resource: "users", optionLabel: (u) => u.username },
        { name: "expiry_alert_days", label: "Anticipación de alerta de vencimiento (días)", type: "number", step: "1", hint: "Vacío: la de la configuración general. El producto y la categoría tienen prioridad." },
        { name: "alert_emails", label: "Correos de alerta del grupo", hint: "Opcional. Reciben las alertas de esta sección (p. ej. biologia.molecular@institucion.cl). Separe con comas." },
        ACTIVE_FIELD,
      ]} />
  );
}

const LOCATION_TYPES = [["warehouse", "Bodega"], ["fridge", "Refrigerador"], ["freezer", "Congelador"], ["ult_freezer", "Ultracongelador"], ["shelf", "Estantería"], ["cabinet", "Gabinete"], ["drawer", "Cajón"], ["tray", "Bandeja"], ["equipment", "Equipo"], ["quarantine", "Área de cuarentena"], ["other", "Otra"]].map(([value, label]) => ({ value, label }));

export function Locations() {
  const sections = useOptions("sections");
  return (
    <CrudPage<any> title="Ubicaciones" subtitle="Ubicaciones jerárquicas de almacenamiento." resource="locations" managePerm="locations.manage" filterKey="locations"
      newLabel="Nueva ubicación" filterDefaults={{ section: "", is_active: "" }}
      extraFilters={(v, set) => (<>
        <select className="input w-auto" value={v.section} onChange={(e) => set({ section: e.target.value })} aria-label="Sección">
          <option value="">Todas las secciones</option>
          {sections.map((s: any) => <option key={s.id} value={s.id}>{s.name}</option>)}
        </select>
        {activeFilter(v, set)}
      </>)}
      columns={[
        { header: "Código", cell: (r) => <span className="font-mono">{r.code}</span> },
        { header: "Ubicación", cell: (r) => r.path },
        { header: "Tipo", cell: (r) => r.type_label },
        { header: "Sección", cell: (r) => r.section_name },
        { header: "Temperatura", cell: (r) => (r.temp_min !== null || r.temp_max !== null ? `${r.temp_min ?? "…"} a ${r.temp_max ?? "…"} °C` : "—") },
        { header: "Estado", cell: (r) => <ActiveBadge active={r.is_active} /> },
      ]}
      fields={[
        { name: "code", label: "Código único", required: true },
        { name: "name", label: "Nombre", required: true },
        { name: "type", label: "Tipo", type: "select", options: LOCATION_TYPES, required: true, default: "shelf" },
        { name: "section", label: "Sección", type: "select", resource: "sections", required: true },
        { name: "parent", label: "Ubicación superior", type: "select", resource: "locations", optionLabel: (l) => `${l.code} · ${l.path}` },
        { name: "capacity", label: "Capacidad" },
        { name: "temp_min", label: "Temperatura mínima (°C)", type: "number" },
        { name: "temp_max", label: "Temperatura máxima (°C)", type: "number" },
        ACTIVE_FIELD,
      ]} />
  );
}

export function Suppliers() {
  return (
    <CrudPage<any> title="Proveedores" resource="suppliers" managePerm="suppliers.manage" filterKey="suppliers" newLabel="Nuevo proveedor" extraFilters={activeFilter} wide
      columns={[
        { header: "Razón social", cell: (r) => r.legal_name },
        { header: "Nombre comercial", cell: (r) => r.trade_name || "—" },
        { header: "RUT", cell: (r) => r.tax_id || "—" },
        { header: "Contacto", cell: (r) => [r.contact_name, r.email, r.phone].filter(Boolean).join(" · ") || "—" },
        { header: "Entrega habitual", cell: (r) => (r.lead_time_days ? `${r.lead_time_days} días` : "—") },
        { header: "Estado", cell: (r) => <ActiveBadge active={r.is_active} /> },
      ]}
      fields={[
        { name: "legal_name", label: "Razón social", required: true },
        { name: "trade_name", label: "Nombre comercial" },
        { name: "tax_id", label: "RUT" },
        { name: "country", label: "País", default: "Chile" },
        { name: "address", label: "Dirección", full: true },
        { name: "contact_name", label: "Persona de contacto" },
        { name: "email", label: "Correo electrónico", type: "email" },
        { name: "phone", label: "Teléfono" },
        { name: "website", label: "Sitio web", hint: "Incluya https://" },
        { name: "lead_time_days", label: "Tiempo habitual de entrega (días)", type: "number", step: "1" },
        { name: "commercial_terms", label: "Condiciones comerciales", type: "textarea" },
        ACTIVE_FIELD,
      ]} />
  );
}
