import { useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, CheckCheck, Info, RefreshCw, XCircle } from "lucide-react";
import { Link } from "react-router-dom";
import { api, fmtDateTime } from "../api";
import { useFilters, useList } from "../hooks";
import { Button, ErrorNote, PageHeader, Pagination, useToast } from "../ui";

const ICON: Record<string, any> = { info: [Info, "text-blue-600"], warning: [AlertTriangle, "text-orange-600"], critical: [XCircle, "text-red-600"] };

export default function Notifications() {
  const qc = useQueryClient();
  const toast = useToast();
  const [f, setF] = useFilters("notifications", { unread: "1", severity: "", page: "1" });
  const list = useList<any>("notifications", f);
  const refresh = () => { qc.invalidateQueries({ queryKey: ["notifications"] }); qc.invalidateQueries({ queryKey: ["unread"] }); };
  const read = async (id: number) => { await api(`/notifications/${id}/read/`, { method: "POST" }); refresh(); };
  const readAll = async () => { await api("/notifications/read-all/", { method: "POST" }); refresh(); };
  const regenerate = async () => { const r = await api("/notifications/refresh/", { method: "POST" }); toast("ok", r.created ? `${r.created} alerta(s) nueva(s).` : "No hay alertas nuevas."); refresh(); };
  return (
    <div className="max-w-4xl">
      <PageHeader title="Notificaciones" subtitle="Alertas de inventario, resúmenes de abastecimiento y avisos de solicitudes de compra.">
        <Button variant="secondary" onClick={regenerate}><RefreshCw size={15} />Actualizar ahora</Button>
        <Button variant="secondary" onClick={readAll}><CheckCheck size={15} />Marcar todas como leídas</Button>
      </PageHeader>
      <div className="mb-3 flex flex-wrap gap-2">
        <select className="input w-auto" value={f.unread} onChange={(e) => setF({ unread: e.target.value })} aria-label="Lectura"><option value="1">No leídas</option><option value="0">Todas</option></select>
        <select className="input w-auto" value={f.severity} onChange={(e) => setF({ severity: e.target.value })} aria-label="Severidad"><option value="">Toda severidad</option><option value="critical">Críticas</option><option value="warning">Advertencias</option><option value="info">Informativas</option></select>
      </div>
      {list.isError && <ErrorNote>{(list.error as Error).message}</ErrorNote>}
      <ul className="card divide-y divide-slate-100 dark:divide-slate-800">
        {(list.data?.results ?? []).map((n: any) => {
          const [Icon, cls] = ICON[n.severity];
          return (
            <li key={n.id} className={`flex items-start gap-3 px-4 py-3 ${n.read_at ? "opacity-60" : ""}`}>
              <Icon size={18} className={`mt-0.5 shrink-0 ${cls}`} aria-label={n.severity} />
              <div className="min-w-0 flex-1 text-sm">
                <div className="font-medium">{n.link ? <Link to={n.link} className="hover:underline">{n.title}</Link> : n.title}</div>
                <div className="whitespace-pre-line text-slate-600 dark:text-slate-400">{n.body}</div>
                <div className="text-xs text-slate-400">{fmtDateTime(n.created_at)}</div>
              </div>
              {!n.read_at && <Button variant="ghost" onClick={() => read(n.id)}>Marcar leída</Button>}
            </li>
          );
        })}
        {!(list.data?.results ?? []).length && <li className="px-4 py-8 text-center text-sm text-slate-500">{list.isLoading ? "Cargando…" : "No hay notificaciones."}</li>}
      </ul>
      <Pagination page={Number(f.page)} count={list.data?.count ?? 0} onPage={(p) => setF({ page: String(p) })} />
    </div>
  );
}
