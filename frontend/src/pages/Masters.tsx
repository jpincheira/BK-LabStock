import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus } from "lucide-react";
import { useState } from "react";
import { api, fmtDate } from "../api";
import { useAuth } from "../auth";
import { Attachments } from "../components/Attachments";
import { ACTIVE_FIELD, activeFilter, CrudPage } from "../components/CrudPage";
import { useList, useOptions } from "../hooks";
import { MultiFilter, Opt, SearchSelect } from "../components/SearchSelect";
import { ActiveBadge, Button, DataTable, ErrorNote, Field, Modal, useToast } from "../ui";

export function Sections() {
  return (
    <CrudPage<any> title="Secciones" subtitle="Áreas del laboratorio con inventario independiente." resource="sections" managePerm="sections.manage" filterKey="sections" customEntity="section"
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
    <CrudPage<any> title="Ubicaciones" subtitle="Ubicaciones jerárquicas de almacenamiento." resource="locations" managePerm="locations.manage" filterKey="locations" customEntity="location" customScope={(v) => ({ section: v.section })}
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

/** Marcas comercializadas por un proveedor: selección múltiple con buscador y alta de marcas nuevas. */
export function BrandPicker({ value, onChange }: { value: any; onChange: (v: string[]) => void }) {
  const { can } = useAuth();
  const toast = useToast();
  const qc = useQueryClient();
  const brands = useOptions("brands");
  const [error, setError] = useState("");
  const selected = (Array.isArray(value) ? value : []).map(String);
  const opts: Opt[] = brands.filter((b: any) => b.is_active || selected.includes(String(b.id)))
    .map((b: any) => ({ value: String(b.id), label: b.name + (b.is_active ? "" : " (inactiva)"), muted: !b.is_active, hint: b.country || undefined }));
  const create = async (name: string, close: () => void) => {
    try {
      const b = await api("/brands/", { method: "POST", body: { name } });
      qc.invalidateQueries({ queryKey: ["brands"] });
      onChange([...selected, String(b.id)]);
      toast("ok", `Marca «${b.name}» creada.`); setError(""); close();
    } catch (e) { setError((e as Error).message); close(); }
  };
  return (
    <div>
      <SearchSelect multiple name="brands" ariaLabel="Marcas comercializadas" options={opts} value={selected} onChange={onChange} placeholder="— Sin marcas —"
        footer={can("suppliers.manage") ? (q, close) => q.trim() && !brands.some((b: any) => b.name.toLowerCase() === q.trim().toLowerCase())
          ? <button type="button" className="flex items-center gap-1 text-sm text-primary hover:underline" onClick={() => create(q.trim(), close)}><Plus size={14} />Crear la marca «{q.trim()}»</button>
          : <span className="text-xs text-slate-500">Escriba el nombre para crear una marca nueva.</span> : undefined} />
      <ErrorNote>{error}</ErrorNote>
    </div>
  );
}

/** Ficha del proveedor: datos generales, marcas, reactivos, tiempo de entrega y desempeño. */
function SupplierSheet({ s, onClose }: { s: any; onClose: () => void }) {
  const { can } = useAuth();
  const toast = useToast();
  const today = new Date().toLocaleDateString("sv-SE");
  const yearAgo = new Date(Date.now() - 365 * 864e5).toLocaleDateString("sv-SE");
  const [range, setRange] = useState({ date_from: yearAgo, date_to: today });
  const perf = useQuery({ queryKey: ["supplier-performance", s.id, range], queryFn: () => api(`/suppliers/${s.id}/performance/`, { params: range }) });
  const evals = useList<any>("supplier-evaluations", { supplier: s.id });
  const products = useList<any>("products", { suppliers: s.id, page_size: 200 }, can("products.view"));
  const [v, setV] = useState<any>(null);
  const [error, setError] = useState("");
  const m = perf.data?.metrics;
  const pct = (x: number | null) => (x == null ? "—" : `${x.toLocaleString("es-CL")} %`);
  const save = async () => {
    try { await api("/supplier-evaluations/", { method: "POST", body: { ...v, supplier: s.id, ...range } }); toast("ok", "Evaluación registrada."); setV(null); evals.refetch(); }
    catch (e) { setError((e as Error).message); }
  };
  const SCORES: [string, string][] = [["delivery_score", "Cumplimiento de plazos"], ["quality_score", "Calidad de los productos"], ["documentation_score", "Documentación (certificados, facturas)"], ["service_score", "Atención y soporte"]];
  const info: [string, any][] = [["Razón social", s.legal_name], ["Nombre comercial", s.trade_name || "—"], ["RUT", s.tax_id || "—"], ["País", s.country || "—"],
    ["Contacto", [s.contact_name, s.email, s.phone].filter(Boolean).join(" · ") || "—"], ["Sitio web", s.website ? <a className="text-primary hover:underline" href={s.website} target="_blank" rel="noreferrer">{s.website}</a> : "—"],
    ["Tiempo habitual de entrega", s.lead_time_days != null ? `${s.lead_time_days} días` : "No configurado"], ["Estado", <ActiveBadge active={s.is_active} />]];
  return (
    <Modal title={`Ficha del proveedor · ${s.trade_name || s.legal_name}`} onClose={onClose} wide>
      <div className="space-y-5 text-sm">
        <section>
          <h3 className="mb-2 font-semibold">Información general</h3>
          <dl className="grid grid-cols-1 gap-x-6 gap-y-1 sm:grid-cols-2">{info.map(([k, val]) => <div key={k} className="flex gap-2"><dt className="w-44 shrink-0 text-slate-500">{k}</dt><dd>{val}</dd></div>)}</dl>
          {s.address && <p className="mt-1"><span className="text-slate-500">Dirección: </span>{s.address}</p>}
          {s.commercial_terms && <p className="mt-1 whitespace-pre-line"><span className="text-slate-500">Condiciones comerciales: </span>{s.commercial_terms}</p>}
        </section>
        <section>
          <h3 className="mb-2 font-semibold">Marcas comercializadas</h3>
          <div className="flex flex-wrap gap-1">{(s.brand_names ?? []).length ? s.brand_names.map((b: string) => <span key={b} className="rounded bg-slate-100 px-2 py-0.5 dark:bg-slate-800">{b}</span>) : <span className="text-slate-500">Sin marcas asociadas.</span>}</div>
        </section>
        {can("products.view") && (
          <section>
            <h3 className="mb-2 font-semibold">Reactivos asociados ({products.data?.count ?? 0})</h3>
            <DataTable rows={products.data?.results ?? []} rowKey={(r) => r.id} empty="Ningún reactivo tiene asociado este proveedor." columns={[
              { header: "Código", cell: (r) => <span className="font-mono">{r.internal_code}</span> },
              { header: "Reactivo", cell: (r) => r.name },
              { header: "Marca", cell: (r) => r.brand_name ?? "—" },
              { header: "Preferente", cell: (r) => ((r.supplier_details ?? []).some((x: any) => x.id === s.id && x.is_preferred) ? "Sí" : "No") },
              { header: "Estado", cell: (r) => <ActiveBadge active={r.is_active} /> },
            ]} />
          </section>
        )}
        <section className="space-y-3">
          <h3 className="font-semibold">Desempeño</h3>
          <div className="flex flex-wrap items-end gap-2">
            <Field label="Desde"><input type="date" className="input" value={range.date_from} onChange={(e) => setRange({ ...range, date_from: e.target.value })} /></Field>
            <Field label="Hasta"><input type="date" className="input" value={range.date_to} onChange={(e) => setRange({ ...range, date_to: e.target.value })} /></Field>
          </div>
          {m && (
            <dl className="grid grid-cols-2 gap-3 sm:grid-cols-4">
              {[["Órdenes", `${m.orders} (${m.orders_received} recibidas)`], ["Entregas a tiempo", pct(m.on_time_pct)], ["Plazo promedio", m.avg_lead_days == null ? "—" : `${m.avg_lead_days} días`], ["Lotes recibidos", m.lots],
                ["Lotes rechazados o retirados", `${m.lots_rejected} (${pct(m.lots_rejected_pct)})`], ["Recepciones con observaciones", `${m.receipts_with_issues} de ${m.receipts} (${pct(m.receipts_with_issues_pct)})`]].map(([k, val]) => <div key={k as string} className="rounded border border-slate-200 p-2 dark:border-slate-700"><dt className="text-xs text-slate-500">{k}</dt><dd className="font-medium">{val}</dd></div>)}
            </dl>
          )}
          <p className="text-xs text-slate-500">A tiempo: orden recibida completa hasta la fecha de entrega estimada. Observaciones: embalaje dañado o discrepancias anotadas en la recepción.</p>
          <h4 className="font-semibold">Evaluaciones</h4>
          <DataTable rows={evals.data?.results ?? []} rowKey={(r) => r.id} empty="Sin evaluaciones registradas." columns={[
            { header: "Período", cell: (r) => `${fmtDate(r.period_start)} a ${fmtDate(r.period_end)}` },
            ...SCORES.map(([k, l]) => ({ header: l.split(" ")[0], className: "text-right", cell: (r: any) => r[k] })),
            { header: "Promedio", className: "text-right font-semibold", cell: (r) => r.average.toFixed(1) },
            { header: "Evaluó", cell: (r) => r.evaluator_name },
            { header: "Comentarios", cell: (r) => <span className="text-xs">{r.comments}</span> },
          ]} />
          {can("suppliers.manage") && !v && <Button variant="secondary" onClick={() => { setError(""); setV({ delivery_score: 3, quality_score: 3, documentation_score: 3, service_score: 3, comments: "" }); }}>Evaluar el período</Button>}
          {v && (
            <div className="space-y-2 rounded border border-slate-200 p-3 dark:border-slate-700">
              <p className="text-xs text-slate-500">Puntaje de 1 (deficiente) a 5 (excelente) para el período elegido. Los indicadores calculados se guardan junto a la evaluación.</p>
              <div className="grid gap-2 sm:grid-cols-2">{SCORES.map(([k, l]) => <Field key={k} label={l}><select className="input" name={k} value={v[k]} onChange={(e) => setV({ ...v, [k]: Number(e.target.value) })}>{[1, 2, 3, 4, 5].map((n) => <option key={n}>{n}</option>)}</select></Field>)}</div>
              <Field label="Comentarios"><textarea className="input" rows={2} value={v.comments} onChange={(e) => setV({ ...v, comments: e.target.value })} /></Field>
              <ErrorNote>{error}</ErrorNote>
              <div className="flex justify-end gap-2"><Button variant="secondary" onClick={() => setV(null)}>Cancelar</Button><Button onClick={save}>Registrar evaluación</Button></div>
            </div>
          )}
        </section>
        <SupplierContacts supplier={s.id} canManage={can("suppliers.manage")} />
        <Attachments entity="supplier" id={s.id} canManage={can("suppliers.manage")} kinds={["other", "quote", "datasheet"]} title="Documentos del proveedor (contratos, certificaciones)" />
      </div>
    </Modal>
  );
}

export function Suppliers() {
  const [sheet, setSheet] = useState<any>(null);
  const brands = useOptions("brands");
  return (
    <>
    {sheet && <SupplierSheet s={sheet} onClose={() => setSheet(null)} />}
    <CrudPage<any> title="Proveedores" resource="suppliers" managePerm="suppliers.manage" filterKey="suppliers" customEntity="supplier" newLabel="Nuevo proveedor" wide invalidate={["brands"]}
      searchPlaceholder="Razón social, nombre, RUT o marca" filterDefaults={{ brands: "", is_active: "" }}
      extraFilters={(v, set) => (<>
        <MultiFilter label="Marca" options={brands.map((b: any) => ({ value: String(b.id), label: b.name }))} value={v.brands} onChange={(x) => set({ brands: x })} />
        {activeFilter(v, set)}
      </>)}
      columns={[
        { header: "Razón social", cell: (r) => r.legal_name },
        { header: "Nombre comercial", cell: (r) => r.trade_name || "—" },
        { header: "RUT", cell: (r) => r.tax_id || "—" },
        { header: "Marcas comercializadas", cell: (r) => (r.brand_names?.length ? <span className="text-xs">{r.brand_names.join(", ")}</span> : "—") },
        { header: "Contacto", cell: (r) => [r.contact_name, r.email, r.phone].filter(Boolean).join(" · ") || "—" },
        { header: "Entrega habitual", cell: (r) => (r.lead_time_days != null ? `${r.lead_time_days} días` : "No configurado") },
        { header: "Estado", cell: (r) => <ActiveBadge active={r.is_active} /> },
        { header: "", className: "text-right", cell: (r) => <Button variant="ghost" onClick={() => setSheet(r)}>Ficha</Button> },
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
        { name: "lead_time_days", label: "Tiempo habitual de entrega (días)", type: "number", step: "1", hint: "Se usa como tiempo de reposición de los reactivos de este proveedor." },
        { name: "brands", label: "Marcas comercializadas", type: "custom", default: [], render: (v, set) => <BrandPicker value={v} onChange={set} /> },
        { name: "commercial_terms", label: "Condiciones comerciales", type: "textarea" },
        ACTIVE_FIELD,
      ]} />
    </>
  );
}

/** Contactos del proveedor (1.5.0): destinatarios sugeridos de órdenes y avisos de productos pendientes. */
function SupplierContacts({ supplier, canManage }: { supplier: number; canManage: boolean }) {
  const toast = useToast();
  const list = useList<any>("supplier-contacts", { supplier, page_size: 100 });
  const [v, setV] = useState<any>(null);
  const [error, setError] = useState("");
  const save = async () => {
    try {
      await api(v.id ? `/supplier-contacts/${v.id}/` : "/supplier-contacts/", { method: v.id ? "PATCH" : "POST", body: { ...v, supplier } });
      toast("ok", "Contacto guardado."); setV(null); list.refetch();
    } catch (e) { setError((e as Error).message); }
  };
  const rows = list.data?.results ?? [];
  return (
    <section>
      <div className="mb-1 flex items-center justify-between"><h3 className="text-xs font-semibold uppercase tracking-wide text-slate-500">Contactos</h3>
        {canManage && <Button variant="ghost" onClick={() => { setError(""); setV({ name: "", role: "", email: "", phone: "", receives_orders: true, is_active: true, notes: "" }); }}>+ Agregar contacto</Button>}</div>
      {rows.length ? (
        <ul className="divide-y divide-slate-100 rounded border border-slate-200 dark:divide-slate-800 dark:border-slate-700">
          {rows.map((c: any) => (
            <li key={c.id} className={`flex flex-wrap items-center gap-2 px-3 py-1.5 ${c.is_active ? "" : "text-slate-400"}`}>
              <b>{c.name}</b>{c.role && <span className="text-slate-500">{c.role}</span>}{c.email && <span>{c.email}</span>}{c.phone && <span>{c.phone}</span>}
              {c.receives_orders && <span className="rounded bg-primary/10 px-1.5 text-xs text-primary">Recibe órdenes</span>}
              {canManage && <button className="ml-auto text-xs text-primary hover:underline" onClick={() => { setError(""); setV(c); }}>Editar</button>}
            </li>
          ))}
        </ul>
      ) : <p className="text-slate-500">Sin contactos adicionales. Los avisos usan el correo general del proveedor.</p>}
      {v && (
        <Modal title={v.id ? "Editar contacto" : "Nuevo contacto"} onClose={() => setV(null)}>
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label="Nombre" required><input className="input" value={v.name} onChange={(e) => setV({ ...v, name: e.target.value })} /></Field>
            <Field label="Cargo o área"><input className="input" value={v.role} onChange={(e) => setV({ ...v, role: e.target.value })} /></Field>
            <Field label="Correo"><input type="email" className="input" value={v.email} onChange={(e) => setV({ ...v, email: e.target.value })} /></Field>
            <Field label="Teléfono"><input className="input" value={v.phone} onChange={(e) => setV({ ...v, phone: e.target.value })} /></Field>
            <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={v.receives_orders} onChange={(e) => setV({ ...v, receives_orders: e.target.checked })} />Recibe órdenes y avisos de pendientes</label>
            <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={v.is_active} onChange={(e) => setV({ ...v, is_active: e.target.checked })} />Activo</label>
            <Field label="Notas" className="sm:col-span-2"><input className="input" value={v.notes} onChange={(e) => setV({ ...v, notes: e.target.value })} /></Field>
            <div className="sm:col-span-2"><ErrorNote>{error}</ErrorNote></div>
            <div className="flex justify-end gap-2 sm:col-span-2"><Button variant="secondary" onClick={() => setV(null)}>Cancelar</Button><Button disabled={!v.name.trim()} onClick={save}>Guardar</Button></div>
          </div>
        </Modal>
      )}
    </section>
  );
}
