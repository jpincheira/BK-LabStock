import { Download } from "lucide-react";
import { api, downloadCsv, fmtDate, fmtMoney, fmtQty, Page } from "../api";
import { useAuth } from "../auth";
import { useFilters, useList, useOptions } from "../hooks";
import { Button, DataTable, ErrorNote, PageHeader, Pagination, StateBadge, stockState, useToast } from "../ui";

export default function Inventory() {
  const { can } = useAuth();
  const toast = useToast();
  const prices = can("products.view_prices");
  const [f, setF] = useFilters("inventory", { search: "", section: "", location: "", state: "", page: "1", ordering: "product__name" });
  const sections = useOptions("sections");
  const locations = useOptions("locations", f.section ? { section: f.section } : {});
  const list = useList<any>("stock", f);

  const exportCsv = async () => {
    try {
      const { page, ...params } = f; void page;
      const all = await api<Page<any>>("/stock/", { params: { ...params, page_size: 500 } });
      downloadCsv("inventario.csv", [
        ["Código", "Producto", "Lote", "Vencimiento", "Estado", "Sección", "Ubicación", "Cantidad", "Unidad"],
        ...all.results.map((r) => [r.product_code, r.product_name, r.lot_number, fmtDate(r.expiry_date), r.state, r.section_name, r.location_code, r.quantity, r.unit]),
      ]);
      if (all.count > all.results.length) toast("warn", `Se exportaron los primeros ${all.results.length} de ${all.count} registros. Acote los filtros para exportar el resto.`);
    } catch (e) { toast("error", (e as Error).message); }
  };

  return (
    <div>
      <PageHeader title="Inventario" subtitle="Existencias por lote y ubicación.">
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
          {locations.map((l: any) => <option key={l.id} value={l.id}>{l.code} · {l.name}</option>)}
        </select>
        <select className="input w-auto" value={f.state} onChange={(e) => setF({ state: e.target.value })} aria-label="Estado">
          <option value="">Todos los estados</option>
          <option value="expiring">Próximos a vencer</option>
          <option value="expired">Vencidos</option>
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
        { header: "Sección", cell: (r) => r.section_name },
        { header: "Ubicación", cell: (r) => <span title={r.location_path}>{r.location_code}</span> },
        { header: "Cantidad", className: "text-right", cell: (r) => <span className="font-medium tabular-nums">{fmtQty(r.quantity)} <span className="font-normal text-slate-500">{r.unit}</span></span> },
        ...(prices ? [{ header: "Valor", className: "text-right", cell: (r: any) => (r.unit_price ? fmtMoney(Number(r.unit_price) * Number(r.quantity), r.currency) : "—") }] : []),
      ]} />
      <Pagination page={Number(f.page)} count={list.data?.count ?? 0} onPage={(p) => setF({ page: String(p) })} />
    </div>
  );
}
