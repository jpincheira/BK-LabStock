import { useQuery } from "@tanstack/react-query";
import { ArrowRightLeft, ChevronDown, ChevronRight, ChevronsDownUp, ChevronsUpDown, Pencil, Plus, Power, Printer, Search, Unlock } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api, fmtDate, fmtDateTime, fmtQty } from "../../api";
import { useAuth } from "../../auth";
import { Button, DataTable, ErrorNote, Field, PageHeader, StateBadge, useConfirm, useToast } from "../../ui";
import { download, ModalForm } from "../samples/common";
import { BANDS, Concept, countsText, filterTree, flatten, iconFor, keyOf, ModeBadge, NO_FILTERS, pathText, SectionNames, Stat, TreeFilters, TreeNode, useInvalidateOrg, useOrgOptions, useOrgTree } from "./common";
import { CompartmentForm, NodeForm, UnitForm } from "./forms";
import { RelocateDialog } from "./Relocate";

const KIND_LABEL: Record<string, string> = { reagents: "Reactivos e insumos", samples: "Muestras", other: "Otros materiales" };

function Row({ n, depth, open, toggle, selected, select, forced }: { n: TreeNode; depth: number; open: Set<string>; toggle: (k: string) => void; selected: string; select: (n: TreeNode) => void; forced: boolean }) {
  const Icon = iconFor(n);
  const k = keyOf(n);
  const expanded = forced || open.has(k);
  const has = n.children.length > 0;
  return (
    <li role="treeitem" aria-expanded={has ? expanded : undefined} aria-selected={selected === k}>
      <div className={`group flex items-center gap-1 rounded-md pr-2 text-sm ${selected === k ? "bg-primary/10 text-primary" : "hover:bg-slate-100 dark:hover:bg-slate-800"} ${n.is_active ? "" : "opacity-60"}`} style={{ paddingLeft: depth * 16 + 4 }}>
        <button type="button" className="rounded p-1 disabled:invisible" disabled={!has} aria-label={expanded ? `Contraer ${n.name}` : `Expandir ${n.name}`} onClick={() => toggle(k)}>
          {expanded ? <ChevronDown size={15} /> : <ChevronRight size={15} />}
        </button>
        <button type="button" className="flex min-w-0 flex-1 items-center gap-2 py-1.5 text-left" onClick={() => select(n)} data-testid={`tree-${k}`}>
          <Icon size={16} className="shrink-0" aria-hidden />
          <span className="truncate font-medium">{n.name}</span>
          {n.type !== "node" && n.temperature && <span className="hidden shrink-0 text-xs text-slate-500 sm:inline">{n.temperature}</span>}
          {n.type === "unit" && <ModeBadge mode={n.usage_mode} label={n.usage_label} />}
          {!n.is_active && <span className="shrink-0 text-xs">(desactivada)</span>}
          <span className={`ml-auto shrink-0 text-xs ${n.occupied ? "text-slate-600 dark:text-slate-300" : "text-slate-400"}`}>{n.type === "node" && !n.occupied ? "" : countsText(n.total)}</span>
        </button>
      </div>
      {has && expanded && <ul role="group">{n.children.map((c) => <Row key={keyOf(c)} n={c} depth={depth + 1} open={open} toggle={toggle} selected={selected} select={select} forced={forced} />)}</ul>}
    </li>
  );
}

export default function Explorer() {
  const { can } = useAuth();
  const options = useOrgOptions();
  const tree = useOrgTree();
  const [sp, setSp] = useSearchParams();
  const [f, setFilters] = useState<TreeFilters>(NO_FILTERS);
  const [open, setOpen] = useState<Set<string>>(() => new Set(JSON.parse(localStorage.getItem("labstock:org-open") || "[]")));
  const [form, setForm] = useState<{ kind: "node" | "unit" | "compartment"; edit?: any; unit?: TreeNode; parent?: TreeNode | null; node?: number | null } | null>(null);
  const selected = sp.get("sel") ?? "";
  const setF = (p: Partial<TreeFilters>) => setFilters((o) => ({ ...o, ...p }));
  const all = useMemo(() => flatten(tree.data ?? []), [tree.data]);
  const shown = useMemo(() => filterTree(tree.data ?? [], f), [tree.data, f]);
  const filtering = !!(f.q || f.unitType || f.band || f.section || f.purpose || f.occupancy);
  const current = all.find((x) => keyOf(x.node) === selected);
  const persist = (s: Set<string>) => { localStorage.setItem("labstock:org-open", JSON.stringify([...s])); setOpen(s); };
  const toggle = (k: string) => { const s = new Set(open); if (s.has(k)) s.delete(k); else s.add(k); persist(s); };
  const select = (n: TreeNode) => setSp({ sel: keyOf(n) }, { replace: true });
  // Al llegar con una selección (p. ej. desde la búsqueda), se abren sus ancestros.
  useEffect(() => {
    if (!current) return;
    const s = new Set(open); let changed = false;
    for (const t of current.trail) if (!s.has(keyOf(t))) { s.add(keyOf(t)); changed = true; }
    if (changed) persist(s);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selected, all.length]);
  useEffect(() => { if (!tree.data || localStorage.getItem("labstock:org-open")) return; persist(new Set(all.filter((x) => x.node.type === "node").map((x) => keyOf(x.node)))); /* primera visita: infraestructura abierta */
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tree.data]);

  const unitOf = (x: typeof current) => (x?.node.type === "unit" ? x.node : x?.trail.find((t) => t.type === "unit"));
  return (
    <div>
      <PageHeader title="Ubicaciones y compartimentos" subtitle="Estructura física del laboratorio: dónde está cada cosa. Las secciones indican quién la usa.">
        {can("organization.infrastructure_manage") && <Button variant="secondary" onClick={() => setForm({ kind: "node" })}><Plus size={16} />Infraestructura</Button>}
        {can("organization.units_manage") && <Button onClick={() => setForm({ kind: "unit" })}><Plus size={16} />Unidad de almacenamiento</Button>}
      </PageHeader>
      <div className="mb-3 flex flex-wrap gap-2">
        <div className="relative"><Search size={16} className="pointer-events-none absolute left-2.5 top-2.5 text-slate-400" /><input className="input w-64 pl-8" placeholder="Buscar por nombre o código" aria-label="Buscar ubicación" value={f.q} onChange={(e) => setF({ q: e.target.value })} /></div>
        <select className="input w-auto" aria-label="Tipo de unidad" value={f.unitType} onChange={(e) => setF({ unitType: e.target.value })}><option value="">Todos los tipos</option>{options?.unit_types.map((t) => <option key={t.value} value={t.value}>{t.label}</option>)}</select>
        <select className="input w-auto" aria-label="Temperatura" value={f.band} onChange={(e) => setF({ band: e.target.value })}><option value="">Cualquier temperatura</option>{BANDS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select>
        <select className="input w-auto" aria-label="Sección autorizada" value={f.section} onChange={(e) => setF({ section: e.target.value })}><option value="">Todas las secciones</option>{options?.sections.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}</select>
        <select className="input w-auto" aria-label="Finalidad" value={f.purpose} onChange={(e) => setF({ purpose: e.target.value })}><option value="">Cualquier finalidad</option><option value="reagents">Reactivos e insumos</option><option value="samples">Muestras</option><option value="other">Otros materiales</option></select>
        <select className="input w-auto" aria-label="Ocupación" value={f.occupancy} onChange={(e) => setF({ occupancy: e.target.value })}><option value="">Vacías y ocupadas</option><option value="occupied">Ocupadas</option><option value="empty">Vacías</option></select>
        <label className="flex items-center gap-1.5 text-sm"><input type="checkbox" checked={f.inactive} onChange={(e) => setF({ inactive: e.target.checked })} />Ver desactivadas</label>
        {filtering && <Button variant="ghost" onClick={() => setFilters({ ...NO_FILTERS, inactive: f.inactive })}>Quitar filtros</Button>}
      </div>
      {tree.isError && <ErrorNote>{(tree.error as Error).message}</ErrorNote>}
      <div className="grid gap-4 lg:grid-cols-5">
        <section className="card p-2 lg:col-span-2" aria-label="Árbol de ubicaciones">
          <div className="flex justify-end gap-1 px-1 pb-1">
            <button type="button" className="rounded p-1 text-slate-500 hover:bg-slate-100 dark:hover:bg-slate-800" title="Expandir todo" aria-label="Expandir todo" onClick={() => persist(new Set(all.map((x) => keyOf(x.node))))}><ChevronsUpDown size={15} /></button>
            <button type="button" className="rounded p-1 text-slate-500 hover:bg-slate-100 dark:hover:bg-slate-800" title="Contraer todo" aria-label="Contraer todo" onClick={() => persist(new Set())}><ChevronsDownUp size={15} /></button>
          </div>
          {tree.isLoading ? <p className="p-4 text-sm text-slate-500">Cargando…</p>
            : shown.length ? <ul role="tree">{shown.map((n) => <Row key={keyOf(n)} n={n} depth={0} open={open} toggle={toggle} selected={selected} select={select} forced={filtering} />)}</ul>
            : <p className="p-4 text-sm text-slate-500">{filtering ? "Ninguna ubicación coincide con los filtros." : "Aún no hay ubicaciones. Cree primero una unidad de almacenamiento (por ejemplo, un refrigerador o una bodega)."}</p>}
        </section>
        <section className="lg:col-span-3">
          {current ? <Detail key={selected} node={current.node} trail={current.trail} unit={unitOf(current)} onForm={setForm} />
            : <div className="card p-6 text-sm text-slate-600 dark:text-slate-300"><Concept k="unit" options={options} /><Concept k="compartment" options={options} /><p>Seleccione un elemento del árbol para ver su ruta completa, sus restricciones y su contenido.</p></div>}
        </section>
      </div>
      {form?.kind === "node" && <NodeForm node={form.edit} parent={form.node} onClose={() => setForm(null)} />}
      {form?.kind === "unit" && <UnitForm unit={form.edit} node={form.node} onClose={() => setForm(null)} onSaved={(u) => setSp({ sel: `unit:${u.id}` }, { replace: true })} />}
      {form?.kind === "compartment" && form.unit && <CompartmentForm compartment={form.edit} unit={form.unit} parent={form.parent} onClose={() => setForm(null)} onSaved={(c) => setSp({ sel: `compartment:${c.id}` }, { replace: true })} />}
    </div>
  );
}

const TABS = [["summary", "Resumen"], ["products", "Reactivos e insumos"], ["lots", "Lotes y existencias"], ["racks", "Racks"], ["samples", "Muestras"], ["compartments", "Compartimentos"], ["history", "Historial"]] as const;

function Detail({ node, trail, unit, onForm }: { node: TreeNode; trail: TreeNode[]; unit?: TreeNode; onForm: (f: any) => void }) {
  const { can } = useAuth();
  const options = useOrgOptions();
  const toast = useToast();
  const invalidate = useInvalidateOrg();
  const [confirm, confirmNode] = useConfirm();
  const [tab, setTab] = useState<string>("summary");
  const [relocate, setRelocate] = useState<any>(null);
  const [release, setRelease] = useState(false);
  const [error, setError] = useState("");
  const Icon = iconFor(node);
  const isNode = node.type === "node";
  const param: Record<string, number> = node.type === "unit" ? { unit: node.id } : { compartment: node.id };
  const contents = useQuery({ queryKey: ["organization", "contents", node.type, node.id], queryFn: () => api("/organization/contents/", { params: param }), enabled: !isNode });
  const d = contents.data;
  // El servidor entrega las condiciones como lista (unidad y compartimentos); se acepta también un texto.
  const conditions = [d?.rules.conditions ?? []].flat().map((c: unknown) => String(c).trim()).filter(Boolean).join(" · ");
  const resource = isNode ? "nodes" : node.type === "unit" ? "units" : "compartments";
  const managePerm = isNode ? "organization.infrastructure_manage" : node.type === "unit" ? "organization.units_manage" : "organization.compartments_manage";
  const edit = async () => {
    try { const full = await api(`/organization/${resource}/${node.id}/`); onForm({ kind: node.type, edit: full, unit, parent: trail[trail.length - 1]?.type === "compartment" ? trail[trail.length - 1] : null }); }
    catch (e) { setError((e as Error).message); }
  };
  const setActive = async (active: boolean) => {
    if (!active && !(await confirm(`¿Desactivar «${node.name}»? Seguirá visible en el historial, pero no admitirá nuevos almacenamientos.`, "Desactivar"))) return;
    setError("");
    try { await api(`/organization/${resource}/${node.id}/`, { method: "PATCH", body: { is_active: active } }); toast("ok", active ? "Reactivada." : "Desactivada."); invalidate(); }
    catch (e) { setError((e as Error).message); }
  };
  const label = () => download("/organization/labels/", {}, "POST", node.type === "unit" ? { units: [node.id] } : { compartments: [node.id] }).then(invalidate).catch((e) => setError((e as Error).message));
  const tabs = TABS.filter(([k]) => !d || k === "summary" || k === "history" || (k === "compartments" ? true : ["products", "lots"].includes(k) ? d.tabs.reagents && can("inventory.view") : d.tabs.samples));
  const reserved = (d?.lots ?? []).filter((l: any) => l.reserved_section).length;

  return (
    <div className="card p-4">
      {confirmNode}
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <div className="flex items-center gap-2"><Icon size={20} className="shrink-0 text-primary" aria-hidden /><h2 className="truncate text-lg font-semibold">{node.name}</h2>{!node.is_active && <StateBadge state="inactive" label="Desactivada" />}</div>
          <p className="mt-0.5 text-sm text-slate-600 dark:text-slate-300" data-testid="full-path">{pathText(trail, node)}</p>
          <p className="text-xs text-slate-500">{isNode ? node.kind_label : node.type === "unit" ? node.type_label : node.kind_label}{node.code ? ` · ${node.code}` : ""}{node.barcode ? ` · ${node.barcode}` : ""}</p>
        </div>
        {node.id !== 0 && <div className="flex flex-wrap gap-2">
          {isNode && can("organization.infrastructure_manage") && <Button variant="secondary" onClick={() => onForm({ kind: "node", node: node.id })}><Plus size={15} />Nivel interior</Button>}
          {isNode && can("organization.units_manage") && <Button variant="secondary" onClick={() => onForm({ kind: "unit", node: node.id })}><Plus size={15} />Unidad aquí</Button>}
          {!isNode && unit && can("organization.compartments_manage") && node.is_active && <Button variant="secondary" onClick={() => onForm({ kind: "compartment", unit, parent: node.type === "compartment" ? node : null })}><Plus size={15} />Ubicación interior</Button>}
          {!isNode && <Button variant="secondary" onClick={label} title="Etiqueta identificativa con código de barras"><Printer size={15} />Etiqueta</Button>}
          {can(managePerm) && <Button variant="secondary" onClick={edit}><Pencil size={15} />Editar</Button>}
          {can("organization.deactivate") && <Button variant="secondary" onClick={() => setActive(!node.is_active)}><Power size={15} />{node.is_active ? "Desactivar" : "Reactivar"}</Button>}
        </div>}
      </div>
      <ErrorNote>{error}</ErrorNote>
      {isNode ? (
        <div className="mt-4 grid grid-cols-3 gap-3"><Stat label="Existencias" value={node.total.stock} /><Stat label="Racks" value={node.total.racks} /><Stat label="Muestras" value={node.total.samples} /></div>
      ) : (<>
        <dl className="mt-4 grid gap-x-6 gap-y-2 text-sm sm:grid-cols-2">
          <div><dt className="text-xs uppercase tracking-wide text-slate-500">Modalidad de uso</dt><dd className="flex flex-wrap items-center gap-2"><ModeBadge mode={node.usage_mode} label={node.usage_label} /><span><SectionNames ids={node.sections} options={options} /></span></dd></div>
          <div><dt className="text-xs uppercase tracking-wide text-slate-500">Puede almacenar</dt><dd>{(node.kinds ?? []).map((k) => KIND_LABEL[k] ?? k).join(" y ") || "—"}</dd></div>
          <div><dt className="text-xs uppercase tracking-wide text-slate-500">Temperatura nominal</dt><dd>{node.temperature || "Sin temperatura declarada"}</dd></div>
          {conditions && <div><dt className="text-xs uppercase tracking-wide text-slate-500">Condiciones</dt><dd>{conditions}</dd></div>}
        </dl>
        {d && !d.rules.active && d.rules.inactive_reason && <p className="mt-2 rounded-md bg-yellow-50 px-3 py-2 text-sm text-yellow-900 dark:bg-yellow-950 dark:text-yellow-200">{d.rules.inactive_reason}</p>}
        <div className="mt-4 flex flex-wrap gap-1 border-b border-slate-200 dark:border-slate-800" role="tablist">
          {tabs.map(([k, l]) => <button key={k} role="tab" aria-selected={tab === k} type="button" onClick={() => setTab(k)} className={`-mb-px border-b-2 px-3 py-2 text-sm ${tab === k ? "border-primary font-medium text-primary" : "border-transparent text-slate-600 hover:text-slate-900 dark:text-slate-400"}`}>{l}</button>)}
        </div>
        <div className="pt-3" role="tabpanel">
          {contents.isLoading && <p className="text-sm text-slate-500">Cargando…</p>}
          {contents.isError && <ErrorNote>{(contents.error as Error).message}</ErrorNote>}
          {d && tab === "summary" && (
            <div className="space-y-3">
              <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
                {d.tabs.reagents && <Stat label="Productos" value={d.summary.products} />}
                {d.tabs.reagents && <Stat label="Lotes con existencias" value={d.summary.lots} />}
                {d.tabs.samples && <Stat label="Racks" value={d.summary.racks} hint={d.summary.rack_capacity ? `${d.summary.rack_occupied} de ${d.summary.rack_capacity} posiciones` : undefined} />}
                {d.tabs.samples && <Stat label="Muestras" value={d.summary.samples} />}
                <Stat label="Compartimentos" value={d.summary.compartments} />
                {d.summary.capacity && <Stat label="Capacidad" value={`${d.summary.capacity.used ?? "—"} / ${d.summary.capacity.capacity}`} hint={d.summary.capacity.unit} />}
              </div>
              <p className="text-xs text-slate-500">Solo se cuenta lo que su usuario está autorizado a ver. Las cantidades se muestran por producto, cada una en su unidad de medida.</p>
              {reserved > 0 && can("organization.restrictions_manage") && (
                <div className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-amber-300 bg-amber-50 px-3 py-2 text-sm dark:border-amber-800 dark:bg-amber-950">
                  <span>{reserved} existencia(s) aquí están reservadas a una sección (así venían de la versión anterior o ingresaron a una ubicación exclusiva).</span>
                  <Button variant="secondary" onClick={() => setRelease(true)}><Unlock size={15} />Liberar como stock compartido</Button>
                </div>)}
            </div>)}
          {d && tab === "products" && <DataTable rows={d.products} rowKey={(r: any) => r.product_id} empty="Sin reactivos ni insumos visibles aquí." columns={[
            { header: "Código", cell: (r: any) => <span className="font-mono text-xs">{r.internal_code}</span> },
            { header: "Producto", cell: (r: any) => r.product },
            { header: "Lotes", className: "text-right", cell: (r: any) => r.lots },
            { header: "Cantidad", className: "text-right", cell: (r: any) => <span className="tabular-nums">{fmtQty(r.quantity)} <span className="text-slate-500">{r.unit}</span></span> },
          ]} />}
          {d && tab === "lots" && <DataTable rows={d.lots} rowKey={(r: any) => r.balance_id} empty="Sin existencias visibles aquí." columns={[
            { header: "Producto", cell: (r: any) => r.product },
            { header: "Lote", cell: (r: any) => r.lot_number },
            { header: "Vence", cell: (r: any) => fmtDate(r.expiry_date) },
            { header: "Ubicación", cell: (r: any) => r.location },
            { header: "Uso", cell: (r: any) => r.reserved_section ? <span title="Stock reservado a una sección">Reservado: {r.reserved_section}</span> : "Compartido" },
            { header: "Cantidad", className: "text-right", cell: (r: any) => <span className="tabular-nums">{fmtQty(r.quantity)} <span className="text-slate-500">{r.unit}</span></span> },
            ...(can("inventory.relocate") ? [{ header: "", className: "text-right", cell: (r: any) => <Button variant="ghost" title="Trasladar a otra ubicación física" onClick={() => setRelocate(r)}><ArrowRightLeft size={15} />Trasladar</Button> }] : []),
          ]} />}
          {d && tab === "racks" && <DataTable rows={d.racks} rowKey={(r: any) => r.id} empty="Sin racks visibles aquí." columns={[
            { header: "Rack", cell: (r: any) => can("samples.locations_view") ? <Link className="text-primary hover:underline" to={`/muestras/racks?rack=${r.id}`}>{r.display_name}</Link> : r.display_name },
            { header: "Sección responsable", cell: (r: any) => r.section },
            { header: "Ubicación", cell: (r: any) => r.location },
            { header: "Ocupación", className: "text-right", cell: (r: any) => `${r.occupied} / ${r.capacity}` },
          ]} />}
          {d && tab === "samples" && <DataTable rows={d.samples} rowKey={(r: any) => r.id} empty="Sin muestras visibles aquí." columns={[
            { header: "Muestra", cell: (r: any) => <span className="font-mono">{r.barcode}</span> },
            { header: "Tipo", cell: (r: any) => r.sample_type || "—" },
            { header: "Sección", cell: (r: any) => r.section },
            { header: "Rack", cell: (r: any) => r.rack },
            { header: "Posición", cell: (r: any) => r.position },
          ]} />}
          {d && tab === "compartments" && <DataTable rows={d.compartments} rowKey={(r: any) => r.id} empty="Sin compartimentos interiores." columns={[
            { header: "Código", cell: (r: any) => <span className="font-mono text-xs">{r.code}</span> },
            { header: "Nombre", cell: (r: any) => <Link className="text-primary hover:underline" to={`?sel=compartment:${r.id}`}>{r.name}</Link> },
            { header: "Tipo", cell: (r: any) => r.kind_label },
            { header: "Estado", cell: (r: any) => <StateBadge state={r.is_active ? "active" : "inactive"} /> },
          ]} />}
          {d && tab === "history" && (<>
            <DataTable rows={d.history} rowKey={(r: any) => `${r.kind}-${r.at}-${r.product}-${r.quantity}`} empty="Sin movimientos registrados aquí." columns={[
              { header: "Fecha", cell: (r: any) => <span className="whitespace-nowrap">{fmtDateTime(r.at)}</span> },
              { header: "Movimiento", cell: (r: any) => r.type },
              { header: "Elemento", cell: (r: any) => <>{r.product}{r.lot && <span className="text-slate-500"> · lote {r.lot}</span>}</> },
              { header: "Cantidad", className: "text-right", cell: (r: any) => fmtQty(r.quantity) },
              { header: "Sección consumidora", cell: (r: any) => r.consumer_section ?? "—" },
              { header: "Usuario", cell: (r: any) => r.user },
            ]} />
            {d.relocations.length > 0 && <><h3 className="mb-1 mt-4 text-sm font-semibold">Traslados físicos</h3>
              <DataTable rows={d.relocations} rowKey={(r: any) => `${r.at}-${r.lot}`} columns={[
                { header: "Fecha", cell: (r: any) => <span className="whitespace-nowrap">{fmtDateTime(r.at)}</span> },
                { header: "Producto", cell: (r: any) => `${r.product} · lote ${r.lot}` },
                { header: "Cantidad", className: "text-right", cell: (r: any) => fmtQty(r.quantity) },
                { header: "Desde", cell: (r: any) => r.from }, { header: "Hacia", cell: (r: any) => r.to },
                { header: "Motivo", cell: (r: any) => r.reason }, { header: "Usuario", cell: (r: any) => r.user },
              ]} /></>}
          </>)}
        </div>
      </>)}
      {relocate && <RelocateDialog balance={{ lot: relocate.lot_id, location: relocate.location_id, product: relocate.product_id, product_name: relocate.product, lot_number: relocate.lot_number, quantity: relocate.quantity, unit: relocate.unit, location_path: relocate.location }} onClose={() => setRelocate(null)} />}
      {release && <ReleaseDialog param={param} name={node.name} onClose={() => setRelease(false)} />}
    </div>
  );
}

function ReleaseDialog({ param, name, onClose }: { param: Record<string, number>; name: string; onClose: () => void }) {
  const toast = useToast();
  const invalidate = useInvalidateOrg();
  const list = useQuery({ queryKey: ["organization", "release", param], queryFn: () => api<any[]>("/organization/release-reservations/", { params: param }) });
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const submit = async () => {
    setBusy(true); setError("");
    try { const r = await api("/organization/release-reservations/", { method: "POST", body: { ...param, reason } }); toast("ok", `${r.released} existencia(s) pasaron a stock compartido.`); invalidate(); onClose(); }
    catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  };
  return (
    <ModalForm title={`Liberar reservas en ${name}`} onClose={onClose} onSubmit={submit} busy={busy} error={error} submitLabel="Liberar como stock compartido" wide>
      <p className="text-sm">Estas existencias dejarán de estar reservadas a una sección y podrán consumirlas todas las secciones <b>autorizadas para cada producto</b>. No cambia cantidades, lotes ni ubicaciones, y queda registrado en la auditoría.</p>
      <DataTable rows={list.data ?? []} loading={list.isLoading} rowKey={(r: any) => `${r.product}-${r.lot}-${r.location}`} columns={[
        { header: "Producto", cell: (r: any) => r.product }, { header: "Lote", cell: (r: any) => r.lot },
        { header: "Reservado a", cell: (r: any) => r.section }, { header: "Cantidad", className: "text-right", cell: (r: any) => fmtQty(r.quantity) },
      ]} />
      <Field label="Motivo" required><input className="input" required value={reason} onChange={(e) => setReason(e.target.value)} placeholder="p. ej. El refrigerador pasa a ser de uso compartido" /></Field>
    </ModalForm>
  );
}
