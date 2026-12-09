/** Historial versionado de la configuración, comparación, restauración, exportación e importación (36.18). */
import { useQueryClient } from "@tanstack/react-query";
import { Download, GitCompare, RotateCcw, Upload } from "lucide-react";
import { useState } from "react";
import { api, fmtDateTime } from "../../api";
import { useAuth } from "../../auth";
import { useFilters, useList } from "../../hooks";
import { Button, DataTable, ErrorNote, Field, Modal, PageHeader, Pagination, useToast } from "../../ui";

const KINDS: Record<string, string> = { field: "Campo", "layout-order": "Orden de campos", layout: "Diseño de formulario", module: "Módulo", automation: "Automatización", dashboard: "Tablero", report: "Informe", setting: "Ajuste" };
const ACTIONS: Record<string, string> = { create: "Creación", update: "Modificación", delete: "Eliminación", restore: "Restauración", import: "Importación" };
const PLAN_KINDS: Record<string, string> = { fields: "Campos", layouts: "Formularios", modules: "Módulos", automations: "Automatizaciones", dashboards: "Tableros", reports: "Informes", settings: "Ajustes" };

const show = (v: any) => (v === null || v === undefined ? "—" : typeof v === "object" ? JSON.stringify(v) : String(v));

export default function ConfigHistory() {
  const { can } = useAuth();
  const toast = useToast();
  const qc = useQueryClient();
  const [filters, setFilters] = useFilters("config-history", { kind: "", page: "1" });
  const list = useList<any>("config-versions", filters);
  const [cmp, setCmp] = useState<any>(null);
  const [restore, setRestore] = useState<any>(null);
  const [reason, setReason] = useState("");
  const [imp, setImp] = useState<any>(null);
  const [error, setError] = useState("");
  const compare = async (v: any) => setCmp({ v, ...(await api(`/config-versions/${v.id}/compare/`)) });
  const doRestore = async () => {
    setError("");
    try { await api(`/config-versions/${restore.id}/restore/`, { method: "POST", body: { reason } }); toast("ok", "Versión restaurada."); setRestore(null); qc.invalidateQueries(); }
    catch (e) { setError((e as Error).message); }
  };
  const exportConfig = async () => {
    const data = await api("/config/export/");
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: "application/json" }));
    a.download = `labstock-configuracion-${new Date().toISOString().slice(0, 10)}.json`;
    a.click();
  };
  const readFile = async (f?: File) => {
    if (!f) return;
    setError("");
    try {
      const data = JSON.parse(await f.text());
      const r = await api("/config/import/", { method: "POST", body: { data } });
      setImp({ data, plan: r.plan, name: f.name });
    } catch (e) { toast("error", e instanceof SyntaxError ? "El archivo no es JSON válido." : (e as Error).message); }
  };
  const apply = async () => {
    setError("");
    try { await api("/config/import/", { method: "POST", body: { data: imp.data, apply: true, reason } }); toast("ok", "Configuración importada."); setImp(null); qc.invalidateQueries(); }
    catch (e) { setError((e as Error).message); }
  };
  return (
    <div>
      <PageHeader title="Historial de configuración" subtitle="Cada cambio de campos, formularios, módulos, automatizaciones, informes, tableros y ajustes queda guardado con su autor y motivo.">
        {can("custom.manage") && <>
          <Button variant="secondary" onClick={exportConfig}><Download size={15} />Exportar configuración</Button>
          <label className="inline-flex cursor-pointer items-center gap-1.5 rounded-md border border-slate-300 bg-white px-3 py-2 text-sm font-medium hover:bg-slate-50 dark:border-slate-700 dark:bg-slate-900">
            <Upload size={15} />Importar<input type="file" accept="application/json,.json" className="hidden" onChange={(e) => { readFile(e.target.files?.[0]); e.target.value = ""; }} />
          </label>
        </>}
      </PageHeader>
      <div className="mb-3">
        <select className="input w-auto" value={filters.kind} onChange={(e) => setFilters({ kind: e.target.value })} aria-label="Tipo">
          <option value="">Todos los tipos</option>{Object.entries(KINDS).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
        </select>
      </div>
      <DataTable rows={list.data?.results ?? []} loading={list.isLoading} rowKey={(r) => r.id} empty="Aún no hay cambios registrados." columns={[
        { header: "Fecha", cell: (r) => fmtDateTime(r.created_at) },
        { header: "Tipo", cell: (r) => KINDS[r.kind] ?? r.kind },
        { header: "Elemento", cell: (r) => <span>{r.data?.label ?? r.data?.name ?? r.object_key} <span className="text-xs text-slate-500">v{r.version}</span></span> },
        { header: "Acción", cell: (r) => ACTIONS[r.action] ?? r.action },
        { header: "Usuario", cell: (r) => r.username ?? "—" },
        { header: "Motivo", cell: (r) => r.reason || "—" },
        { header: "", className: "text-right whitespace-nowrap", cell: (r) => <>
          <Button variant="ghost" onClick={() => compare(r)} title="Comparar con la versión anterior"><GitCompare size={14} /></Button>
          {can("custom.manage") && r.action !== "delete" && <Button variant="ghost" onClick={() => { setReason(""); setError(""); setRestore(r); }} title="Restaurar esta versión"><RotateCcw size={14} /></Button>}
        </> },
      ]} />
      <Pagination page={Number(filters.page)} count={list.data?.count ?? 0} onPage={(p) => setFilters({ page: String(p) })} />
      {cmp && (
        <Modal title={`Cambios ${cmp.from ? `v${cmp.from} → ` : ""}v${cmp.to}`} onClose={() => setCmp(null)} wide>
          <DataTable rows={cmp.changes} rowKey={(c: any) => c.path} empty="Sin diferencias." columns={[
            { header: "Propiedad", cell: (c: any) => <code className="text-xs">{c.path}</code> },
            { header: "Antes", cell: (c: any) => <span className="text-red-700 dark:text-red-400">{show(c.before)}</span> },
            { header: "Después", cell: (c: any) => <span className="text-green-700 dark:text-green-400">{show(c.after)}</span> },
          ]} />
        </Modal>
      )}
      {restore && (
        <Modal title={`Restaurar v${restore.version}`} onClose={() => setRestore(null)}>
          <p className="mb-3 text-sm">Se aplicará la configuración de esta versión. La versión actual queda en el historial y puede volver a restaurarse.</p>
          <Field label="Motivo" required><input className="input" value={reason} onChange={(e) => setReason(e.target.value)} /></Field>
          <ErrorNote>{error}</ErrorNote>
          <div className="mt-4 flex justify-end gap-2"><Button variant="secondary" onClick={() => setRestore(null)}>Cancelar</Button><Button onClick={doRestore} disabled={!reason.trim()}>Restaurar</Button></div>
        </Modal>
      )}
      {imp && (
        <Modal title={`Importar ${imp.name}`} onClose={() => setImp(null)} wide>
          <p className="mb-3 text-sm">Vista previa de los cambios. Nada se elimina: los elementos que no vienen en el archivo se conservan.</p>
          <table className="min-w-full text-sm"><thead><tr><th className="th">Tipo</th><th className="th">Nuevos</th><th className="th">Modificados</th><th className="th">Sin cambios</th></tr></thead>
            <tbody>{Object.entries(imp.plan).map(([k, p]: any) => (
              <tr key={k}><td className="td">{PLAN_KINDS[k] ?? k}</td><td className="td" title={p.create.join(", ")}>{p.create.length}</td><td className="td" title={p.update.join(", ")}>{p.update.length}</td><td className="td">{p.unchanged.length}</td></tr>
            ))}</tbody></table>
          <Field label="Motivo" required className="mt-3"><input className="input" value={reason} onChange={(e) => setReason(e.target.value)} /></Field>
          <ErrorNote>{error}</ErrorNote>
          <div className="mt-4 flex justify-end gap-2"><Button variant="secondary" onClick={() => setImp(null)}>Cancelar</Button><Button onClick={apply} disabled={!reason.trim()}>Aplicar importación</Button></div>
        </Modal>
      )}
    </div>
  );
}
