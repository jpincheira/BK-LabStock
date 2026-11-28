import { useQuery } from "@tanstack/react-query";
import { FileSpreadsheet, FileText, FileType } from "lucide-react";
import { api } from "../api";
import { useFilters, useOptions } from "../hooks";
import { Button, ErrorNote, Field, PageHeader } from "../ui";

export default function Reports() {
  const [f, setF] = useFilters("reports", { report: "inventory", section: "", category: "", date_from: "", date_to: "", days: "", lot: "" });
  const catalog = useQuery({ queryKey: ["reports"], queryFn: () => api<any[]>("/reports/") });
  const sections = useOptions("sections");
  const categories = useOptions("categories");
  const spec = (catalog.data ?? []).find((r) => r.code === f.report);
  const has = (k: string) => !!spec?.filters.includes(k);
  const lots = useOptions("lots", { in_stock: "0" }, has("lot"));
  const params = Object.fromEntries(Object.entries(f).filter(([k, v]) => k !== "report" && v && has(k)));
  const preview = useQuery({ queryKey: ["report", f.report, params], queryFn: () => api(`/reports/${f.report}/`, { params }), enabled: !!spec });
  const download = (output: string) => window.open(`/api/reports/${f.report}/?${new URLSearchParams({ ...params, output })}`, "_blank", "noopener");
  const d = preview.data;
  return (
    <div>
      <PageHeader title="Informes" subtitle="Vista previa y exportación a PDF, Excel y CSV. Cada exportación queda registrada en auditoría." />
      <div className="card mb-4 grid gap-3 p-4 sm:grid-cols-2 lg:grid-cols-4">
        <Field label="Informe" className="sm:col-span-2">
          <select name="report" className="input" value={f.report} onChange={(e) => setF({ report: e.target.value })}>
            {(catalog.data ?? []).map((r) => <option key={r.code} value={r.code}>{r.title}</option>)}
          </select>
        </Field>
        {has("section") && <Field label="Sección"><select className="input" value={f.section} onChange={(e) => setF({ section: e.target.value })}><option value="">Todas</option>{sections.map((s: any) => <option key={s.id} value={s.id}>{s.name}</option>)}</select></Field>}
        {has("category") && <Field label="Categoría"><select className="input" value={f.category} onChange={(e) => setF({ category: e.target.value })}><option value="">Todas</option>{categories.map((c: any) => <option key={c.id} value={c.id}>{c.full_name}</option>)}</select></Field>}
        {has("date_from") && <Field label="Desde"><input type="date" className="input" value={f.date_from} onChange={(e) => setF({ date_from: e.target.value })} /></Field>}
        {has("date_to") && <Field label="Hasta"><input type="date" className="input" value={f.date_to} onChange={(e) => setF({ date_to: e.target.value })} /></Field>}
        {has("days") && <Field label="Anticipación (días)"><input type="number" min="1" className="input" placeholder="Valor configurado" value={f.days} onChange={(e) => setF({ days: e.target.value })} /></Field>}
        {has("lot") && <Field label="Lote" className="sm:col-span-2"><select name="lot" className="input" value={f.lot} onChange={(e) => setF({ lot: e.target.value })}><option value="">— Seleccione un lote —</option>{lots.map((l: any) => <option key={l.id} value={l.id}>{l.product_name} · {l.lot_number}</option>)}</select></Field>}
      </div>
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <span className="text-sm text-slate-600 dark:text-slate-400">{d ? `${d.count.toLocaleString("es-CL")} registro(s)${d.count > d.rows.length ? ` · se muestran los primeros ${d.rows.length}` : ""}` : ""}</span>
        <div className="flex gap-2">
          <Button variant="secondary" disabled={!d} onClick={() => download("pdf")}><FileText size={15} />PDF</Button>
          <Button variant="secondary" disabled={!d} onClick={() => download("xlsx")}><FileSpreadsheet size={15} />Excel</Button>
          <Button variant="secondary" disabled={!d} onClick={() => download("csv")}><FileType size={15} />CSV</Button>
        </div>
      </div>
      {(catalog.isError || preview.isError) && <ErrorNote>{((catalog.error || preview.error) as Error).message}</ErrorNote>}
      {d && (
        <div className="card overflow-x-auto">
          <table className="min-w-full divide-y divide-slate-200 dark:divide-slate-800">
            <thead className="bg-slate-50 dark:bg-slate-900/60"><tr>{d.columns.map((c: string) => <th key={c} className="th">{c}</th>)}</tr></thead>
            <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
              {d.rows.map((r: string[], i: number) => <tr key={i} className={r[0] === "TOTAL" ? "font-semibold" : ""}>{r.map((c, j) => <td key={j} className="td whitespace-nowrap">{c}</td>)}</tr>)}
              {!d.rows.length && <tr><td colSpan={d.columns.length} className="td py-8 text-center text-slate-500">{has("lot") && !f.lot ? "Seleccione un lote." : "No hay registros que coincidan con los filtros."}</td></tr>}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
