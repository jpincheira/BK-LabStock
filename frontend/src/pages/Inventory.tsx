import { ArrowRightLeft, Download } from "lucide-react";
import { useMemo, useState } from "react";
import { flatten, ModeBadge, pathText, useOrgTree } from "./organization/common";
import { RelocateDialog } from "./organization/Relocate";
import { api, downloadCsv, fmtDate, fmtMoney, fmtQty, Page } from "../api";
import { useAuth } from "../auth";
import { useFilters, useList, useOptions } from "../hooks";
import { Button, DataTable, ErrorNote, PageHeader, Pagination, StateBadge, stockState, useToast } from "../ui";

export default function Inventory() {
  const { can } = useAuth();
  const toast = useToast();
  const prices = can("products.view_prices");
  const [f, setF] = useFilters("inventory", { search: "", section: "", location: "", unit: "", reservation: "", state: "", page: "1", ordering: "product__name" });
  const tree = useOrgTree(can("organization.view"));
  const units = useMemo(() => flatten(tree.data ?? []).filter((x) => x.node.type === "unit" && (x.node.kinds ?? []).includes("reagents")), [tree.data]);
  const [relocate, setRelocate] = useState<any>(null);
  const sections = useOptions("sections");
  const locations = useOptions("locations", f.section ? { section: f.section } : {});
  const list = useList<any>("stock", f);

  const exportCsv = async () => {
    try {
      const { page, ...params } = f; void page;
      const all = await api<Page<any>>("/stock/", { params: { ...params, page_size: 500 } });
      downloadCsv("inventario.csv", [
        ["Código", "Producto", "Lote", "Vencimiento", "Estado", "Secciones autorizadas", "Reserva", "Ubicación física", "Temperatura", "Código de ubicación", "Cantidad", "Unidad"],
        ...all.results.map((r) => [r.product_code, r.product_name, r.lot_number, fmtDate(r.expiry_date), r.state, (r.authorized_sections ?? []).join(", ") || "Todas", r.reservation === "reserved" ? `Reservado a ${r.section_name}` : "Compartido", r.location_path, r.physical?.temperature ?? "", r.location_code, r.quantity, r.unit]),
      ]);
      if (all.count > all.results.length) toast("warn", `Se exportaron los primeros ${all.results.length} de ${all.count} registros. Acote los filtros para exportar el resto.`);
    } catch (e) { toast("error", (e as Error).message); }
  };

  return (
    <div>
      <PageHeader title="Inventario" subtitle="Existencias por lote y ubicación física. Cada existencia es un único stock: las secciones autorizadas lo comparten, no se duplica.">
        <Button variant="secondary" onClick={exportCsv}><Download size={16} />Exportar CSV</Button>
      </PageHeader>
      <div className="mb-3 flex flex-wrap gap-2">
        <input className="input max-w-xs" placeholder="Producto, lote, código o ubicación" value={f.search} onChange={(e) => setF({ search: e.target.value })} aria-label="Buscar" />
        <select className="input w-auto" value={f.section} onChange={(e) => setF({ section: e.target.value, location: "" })} aria-label="Sección">
          <option value="">Todas las secciones</option>
          {sections.map((s: any) => <option key={s.id} value={s.id}>{s.name}</option>)}
        </select>
        <select className="input w-auto" value={f.location} onChange={(e) => setF({ location: e.target.value })} aria-label="Ubicación">
          <option value="">Todas las ubicaciones</option>
          {locations.map((l: any) => <option key={l.id} value={l.id}>{l.code} · {l.physical_path || l.name}</option>)}
        </select>
        {units.length > 0 && <select className="input w-auto max-w-xs" value={f.unit} onChange={(e) => setF({ unit: e.target.value })} aria-label="Unidad de almacenamiento">
          <option value="">Todas las unidades de almacenamiento</option>
          {units.map(({ node, trail }) => <option key={node.id} value={node.id}>{pathText(trail, node)}</option>)}
        </select>}
        <select className="input w-auto" value={f.reservation} onChange={(e) => setF({ reservation: e.target.value })} aria-label="Tipo de stock">
          <option value="">Compartido y reservado</option>
          <option value="shared">Solo stock compartido</option>
          <option value="reserved">Solo reservado a una sección</option>
        </select>
        <select className="input w-auto" value={f.state} onChange={(e) => setF({ state: e.target.value })} aria-label="Estado">
          <option value="">Todos los estados</option>
          <option value="expiring">Próximos a vencer</option>
          <option value="expired">Vencidos</option>
          <option value="unreleased">Por liberar</option>
          <option value="blocked">No liberados o bloqueados</option>
        </select>
        <select className="input w-auto" value={f.ordering} onChange={(e) => setF({ ordering: e.target.value })} aria-label="Orden">
          <option value="product__name">Ordenar por producto</option>
          <option value="lot__expiry_date">Vencimiento más próximo</option>
          <option value="-quantity">Mayor cantidad</option>
          <option value="location__code">Ubicación</option>
        </select>
      </div>
      {list.isError && <ErrorNote>{(list.error as Error).message}</ErrorNote>}
      <DataTable rows={list.data?.results ?? []} loading={list.isLoading} rowKey={(r) => r.id} columns={[
        { header: "Producto", cell: (r) => <div><div className="font-medium">{r.product_name}</div><div className="font-mono text-xs text-slate-500">{r.product_code}</div></div> },
        { header: "Lote", cell: (r) => <div>{r.lot_number}<div className="font-mono text-xs text-slate-500">{r.lot_code}</div></div> },
        { header: "Vencimiento", cell: (r) => <div className="whitespace-nowrap">{fmtDate(r.expiry_date)}{r.days_to_expiry !== null && <div className="text-xs text-slate-500">{r.days_to_expiry < 0 ? `hace ${-r.days_to_expiry} días` : `en ${r.days_to_expiry} días`}</div>}</div> },
        { header: "Estado", cell: (r) => <StateBadge state={stockState(r.state, r.days_to_expiry)} /> },
        { header: "Quién lo usa", cell: (r) => <div className="max-w-[14rem]">{(r.authorized_sections ?? []).length ? r.authorized_sections.join(", ") : "Todas las secciones"}{r.reservation === "reserved" && <div className="text-xs text-amber-700 dark:text-amber-400">Reservado a {r.section_name}</div>}</div> },
        { header: "Dónde está", cell: (r) => <div>{r.location_path}<div className="flex flex-wrap items-center gap-1.5 text-xs text-slate-500">{r.physical?.temperature}{r.physical?.usage_mode && <ModeBadge mode={r.physical.usage_mode} label={r.physical.usage_label} />}</div></div> },
        { header: "Cantidad", className: "text-right", cell: (r) => <span className="font-medium tabular-nums">{fmtQty(r.quantity)} <span className="font-normal text-slate-500">{r.unit}</span></span> },
        ...(prices ? [{ header: "Valor", className: "text-right", cell: (r: any) => (r.unit_price ? fmtMoney(Number(r.unit_price) * Number(r.quantity), r.currency) : "—") }] : []),
        ...(can("inventory.relocate") ? [{ header: "", className: "text-right", cell: (r: any) => <Button variant="ghost" title="Trasladar a otra ubicación física" aria-label={`Trasladar ${r.product_name} lote ${r.lot_number}`} onClick={() => setRelocate(r)}><ArrowRightLeft size={15} /></Button> }] : []),
      ]} />
      {relocate && <RelocateDialog balance={relocate} onClose={() => setRelocate(null)} />}
      <Pagination page={Number(f.page)} count={list.data?.count ?? 0} onPage={(p) => setF({ page: String(p) })} />
    </div>
  );
}
