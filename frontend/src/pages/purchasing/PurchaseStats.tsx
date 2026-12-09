import { useQuery } from "@tanstack/react-query";
import { Download } from "lucide-react";
import { api, fmtMoney, fmtQty } from "../../api";
import { useFilters, useOptions } from "../../hooks";
import { Button, DataTable, ErrorNote, PageHeader } from "../../ui";
import { waitLabel } from "./common";

const DEFAULTS = { date_from: "", date_to: "", section: "", user: "", supplier: "", category: "" };

/** Estadísticas de solicitudes de compra. Los montos se muestran por moneda; solo se suman en la moneda principal
 * cuando hay tipos de cambio configurados para todas. */
export default function PurchaseStats() {
  const [f, setF] = useFilters("purchase-stats", DEFAULTS);
  const sections = useOptions("sections", { is_active: true });
  const suppliers = useOptions("suppliers", { is_active: true });
  const categories = useOptions("categories", { is_active: true });
  // Solicitantes de las solicitudes visibles (no exige permiso de administración de usuarios).
  const people = useQuery({ queryKey: ["purchase-requesters"], queryFn: () => api<any>("/purchase-requests/", { params: { page_size: 500 } }), staleTime: 60_000 });
  const users = Array.from(new Map((people.data?.results ?? []).map((r: any) => [r.requested_by, r.requested_by_name])).entries()).map(([id, name]) => ({ id, name }));
  const params = Object.fromEntries(Object.entries(f).filter(([, v]) => v));
  const q = useQuery({ queryKey: ["purchase-stats", params], queryFn: () => api<any>("/purchase-stats/", { params }) });
  const d = q.data;
  const download = (report: string, output: string) => window.open(`/api/reports/${report}/?${new URLSearchParams({ ...params, output })}`, "_blank", "noopener");
  const kpi = (label: string, value: any, hint?: string) => (
    <div className="card p-3"><div className="text-xs text-slate-500">{label}</div><div className="text-xl font-semibold">{value}</div>{hint && <div className="text-xs text-slate-500">{hint}</div>}</div>
  );
  const money = (rows: any[]) => (rows?.length ? rows.map((m) => <div key={m.currency}>{fmtMoney(m.amount, m.currency)}</div>) : "—");
  return (
    <div>
      <PageHeader title="Estadísticas de compras" subtitle="Solicitudes, aprobación, tiempos y diferencias entre lo solicitado, aprobado y recibido.">
        {[["purchase_stats", "Resumen"], ["purchase_requests", "Detalle"]].map(([code, label]) => (
          <div key={code} className="flex items-center gap-1 text-sm"><span className="text-slate-500">{label}:</span>
            {["xlsx", "csv", "pdf"].map((o) => <Button key={o} variant="secondary" onClick={() => download(code, o)}><Download size={14} />{o === "xlsx" ? "Excel" : o.toUpperCase()}</Button>)}
          </div>
        ))}
      </PageHeader>
      <div className="mb-4 flex flex-wrap items-end gap-2">
        <label className="text-xs text-slate-500">Desde<input type="date" className="input" value={f.date_from} onChange={(e) => setF({ date_from: e.target.value })} /></label>
        <label className="text-xs text-slate-500">Hasta<input type="date" className="input" value={f.date_to} onChange={(e) => setF({ date_to: e.target.value })} /></label>
        <select className="input w-auto" aria-label="Sección" value={f.section} onChange={(e) => setF({ section: e.target.value })}><option value="">Todas las secciones</option>{sections.map((s: any) => <option key={s.id} value={s.id}>{s.name}</option>)}</select>
        <select className="input w-auto" aria-label="Solicitante" value={f.user} onChange={(e) => setF({ user: e.target.value })}><option value="">Todos los usuarios</option>{users.map((u: any) => <option key={String(u.id)} value={String(u.id)}>{String(u.name)}</option>)}</select>
        <select className="input w-auto max-w-[12rem]" aria-label="Proveedor" value={f.supplier} onChange={(e) => setF({ supplier: e.target.value })}><option value="">Todo proveedor</option>{suppliers.map((s: any) => <option key={s.id} value={s.id}>{s.trade_name || s.legal_name}</option>)}</select>
        <select className="input w-auto" aria-label="Categoría" value={f.category} onChange={(e) => setF({ category: e.target.value })}><option value="">Toda categoría</option>{categories.map((c: any) => <option key={c.id} value={c.id}>{c.name}</option>)}</select>
      </div>
      {q.isError && <ErrorNote>{(q.error as Error).message}</ErrorNote>}
      {!d ? <p className="text-slate-500">Cargando…</p> : (
        <div className="space-y-4">
          <div className="grid grid-cols-2 gap-3 md:grid-cols-4 xl:grid-cols-6">
            {kpi("Solicitudes", d.total)}
            {kpi("Aprobadas", d.approved)}
            {kpi("Rechazadas", d.rejected)}
            {kpi("Pendientes", d.pending, `${d.overdue} sobre ${d.overdue_hours} h`)}
            {kpi("Tasa de aprobación", d.approval_rate === null ? "—" : `${d.approval_rate} %`)}
            {kpi("Urgentes", d.urgent)}
            {kpi("Tiempo medio de aprobación", waitLabel(d.avg_approval_hours))}
            {kpi("Tiempo medio hasta la orden", waitLabel(d.avg_purchase_hours))}
            <div className="card p-3 md:col-span-2"><div className="text-xs text-slate-500">Monto solicitado (por moneda)</div><div className="font-semibold">{money(d.requested_amount)}</div></div>
            <div className="card p-3 md:col-span-2"><div className="text-xs text-slate-500">Monto aprobado (por moneda)</div><div className="font-semibold">{money(d.approved_amount)}</div>
              {d.converted ? <div className="text-xs text-slate-500">Convertido a {d.converted.currency}: solicitado {fmtMoney(d.converted.requested, d.converted.currency)}, aprobado {fmtMoney(d.converted.approved, d.converted.currency)}</div>
                : d.requested_amount.length > 1 && <div className="text-xs text-slate-500">Sin tipos de cambio configurados para todas las monedas: no se suman.</div>}</div>
          </div>
          <div className="grid gap-4 lg:grid-cols-2">
            <section><h3 className="mb-2 text-sm font-semibold">Por sección</h3><DataTable rows={d.by_section} rowKey={(r: any) => r.name} columns={countCols("Sección")} /></section>
            <section><h3 className="mb-2 text-sm font-semibold">Por solicitante</h3><DataTable rows={d.by_user} rowKey={(r: any) => r.name} columns={countCols("Usuario")} /></section>
            <section><h3 className="mb-2 text-sm font-semibold">Productos más solicitados</h3><DataTable rows={d.top_products} rowKey={(r: any) => `${r.code}-${r.name}`} columns={productCols} /></section>
            <section><h3 className="mb-2 text-sm font-semibold">Motivos de rechazo</h3><DataTable rows={d.rejection_reasons} rowKey={(r: any) => r.reason} empty="Sin rechazos en el período." columns={[{ header: "Motivo", cell: (r: any) => r.reason }, { header: "Solicitudes", className: "text-right", cell: (r: any) => r.count }]} /></section>
          </div>
          <section><h3 className="mb-2 text-sm font-semibold">Diferencias entre solicitado, aprobado y recibido</h3><DataTable rows={d.differences} rowKey={(r: any) => `${r.code}-${r.name}`} empty="Sin diferencias." columns={productCols} /></section>
        </div>
      )}
    </div>
  );
}

const countCols = (label: string) => [
  { header: label, cell: (r: any) => r.name },
  { header: "Total", className: "text-right", cell: (r: any) => r.total },
  { header: "Aprobadas", className: "text-right", cell: (r: any) => r.approved },
  { header: "Rechazadas", className: "text-right", cell: (r: any) => r.rejected },
  { header: "Pendientes", className: "text-right", cell: (r: any) => r.pending },
];
const productCols = [
  { header: "Producto", cell: (r: any) => <span><span className="font-mono text-xs text-slate-500">{r.code}</span> {r.name}</span> },
  { header: "Solicitudes", className: "text-right", cell: (r: any) => r.requests },
  { header: "Solicitado", className: "text-right", cell: (r: any) => fmtQty(r.requested) },
  { header: "Aprobado", className: "text-right", cell: (r: any) => fmtQty(r.approved) },
  { header: "Recibido", className: "text-right", cell: (r: any) => fmtQty(r.received) },
];
