import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Download } from "lucide-react";
import { useState } from "react";
import { api, fmtDateTime } from "../api";
import { useFilters, useList } from "../hooks";
import { Button, DataTable, ErrorNote, Field, Modal, PageHeader, Pagination, StateBadge, useToast } from "../ui";

const FIELDS: Record<string, string> = {
  brand: "Marca", manufacturer: "Fabricante", temperature: "Temperatura", compatible_equipment: "Equipos o metodologías",
  lead_time_days: "Tiempo de reposición", reorder_point: "Punto de reposición", criticality: "Criticidad", preferred_supplier: "Proveedor preferente",
};

/** Registro de la migración del catálogo a la versión 1.2.0: valores anteriores y revisión manual pendiente. */
export default function MigrationReview() {
  const qc = useQueryClient();
  const toast = useToast();
  const [f, setF] = useFilters("catalog-migration", { search: "", pending: "true", field: "", page: "1" });
  const list = useList<any>("catalog-migration", f);
  const summary = useQuery({ queryKey: ["catalog-migration", "summary"], queryFn: () => api("/catalog-migration/summary/") });
  const [rec, setRec] = useState<any>(null);
  const [notes, setNotes] = useState("");
  const [error, setError] = useState("");
  const save = async () => {
    try {
      await api(`/catalog-migration/${rec.id}/`, { method: "PATCH", body: { review_notes: notes } });
      toast("ok", "Marcado como revisado."); setRec(null); qc.invalidateQueries({ queryKey: ["catalog-migration"] });
    } catch (e) { setError((e as Error).message); }
  };
  const exportUrl = `/api/catalog-migration/export/?${new URLSearchParams(Object.entries(f).filter(([k, v]) => v && k !== "page") as any)}`;
  const s = summary.data;
  return (
    <div>
      <PageHeader title="Revisión de migración del catálogo" subtitle="Valores de los campos retirados en la versión 1.2.0 (fabricante, temperaturas mínima y máxima, punto y tiempo de reposición, criticidad, equipos en texto libre) y lo que requiere revisión manual.">
        <a href={exportUrl} className="inline-flex items-center gap-1.5 rounded-md border border-slate-300 px-3 py-2 text-sm font-medium hover:bg-slate-50 dark:border-slate-700 dark:hover:bg-slate-800"><Download size={15} />Informe Excel</a>
      </PageHeader>
      {s && <p className="mb-3 text-sm">{s.total ? <>{s.total} registros · {s.needs_review} requerían revisión · <b>{s.pending} pendientes</b></> : "No hay registros de migración: esta instalación se creó con la versión 1.2.0 o posterior."}</p>}
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <input className="input max-w-xs" placeholder="Reactivo, valor o motivo" aria-label="Buscar" value={f.search} onChange={(e) => setF({ search: e.target.value })} />
        <select className="input w-auto" aria-label="Revisión" value={f.pending} onChange={(e) => setF({ pending: e.target.value })}>
          <option value="true">Pendientes de revisión</option><option value="false">Sin revisión pendiente</option><option value="">Todos</option>
        </select>
        <select className="input w-auto" aria-label="Campo" value={f.field} onChange={(e) => setF({ field: e.target.value })}>
          <option value="">Todos los campos</option>{Object.entries(FIELDS).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
        </select>
      </div>
      <DataTable rows={list.data?.results ?? []} loading={list.isLoading} rowKey={(r) => r.id} empty="Sin registros con estos filtros." columns={[
        { header: "Registro", cell: (r) => <span className="font-medium">{r.object_repr}</span> },
        { header: "Campo", cell: (r) => FIELDS[r.field] ?? r.field },
        { header: "Valor anterior", cell: (r) => <span className="text-xs">{r.old_value || "—"}</span> },
        { header: "Valor nuevo", cell: (r) => <span className="text-xs">{r.new_value || "—"}</span> },
        { header: "Motivo / acción", cell: (r) => <span className="text-xs">{r.review_reason || r.action}</span> },
        { header: "Revisión", cell: (r) => (r.reviewed_at ? <span className="text-xs">Revisado por {r.reviewed_by_name} el {fmtDateTime(r.reviewed_at)}{r.review_notes ? `: ${r.review_notes}` : ""}</span>
          : r.needs_review ? <StateBadge state="warning" label="Pendiente" /> : <span className="text-xs text-slate-500">No requiere</span>) },
        { header: "", className: "text-right", cell: (r) => (r.needs_review && !r.reviewed_at ? <Button variant="ghost" onClick={() => { setRec(r); setNotes(""); setError(""); }}>Marcar revisado</Button> : null) },
      ]} />
      <Pagination page={Number(f.page)} count={list.data?.count ?? 0} onPage={(p) => setF({ page: String(p) })} />
      {rec && (
        <Modal title="Marcar como revisado" onClose={() => setRec(null)}>
          <div className="space-y-3 text-sm">
            <p><b>{rec.object_repr}</b> · {FIELDS[rec.field] ?? rec.field}</p>
            <p className="text-slate-600 dark:text-slate-300">{rec.review_reason}</p>
            <p className="text-xs text-slate-500">Haga primero la corrección que corresponda (en el catálogo, el proveedor o Categorías y listas). Esta marca solo deja constancia de la revisión.</p>
            <Field label="Observación de la revisión"><textarea className="input" rows={2} value={notes} onChange={(e) => setNotes(e.target.value)} /></Field>
            <ErrorNote>{error}</ErrorNote>
            <div className="flex justify-end gap-2"><Button variant="secondary" onClick={() => setRec(null)}>Cancelar</Button><Button onClick={save}>Marcar revisado</Button></div>
          </div>
        </Modal>
      )}
    </div>
  );
}
