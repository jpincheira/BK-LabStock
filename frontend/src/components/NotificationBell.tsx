import { useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, Bell, CheckCheck, Info, XCircle } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api, fmtDateTime } from "../api";

const ICON: Record<string, [any, string]> = { info: [Info, "text-blue-600"], warning: [AlertTriangle, "text-orange-600"], critical: [XCircle, "text-red-600"] };
const KIND: Record<string, string> = {
  purchase_request_submitted: "Solicitud pendiente", purchase_request_corrected: "Solicitud corregida",
  purchase_request_approved: "Solicitud aprobada", purchase_request_rejected: "Solicitud rechazada",
  purchase_changes_requested: "Correcciones solicitadas", purchase_request_reassigned: "Solicitud reasignada",
  purchase_order_issued: "Orden de compra emitida", purchase_reception_complete: "Recepción completa",
  purchase_request_overdue: "Recordatorio", purchase_request_escalated: "Escalamiento",
  purchase_request_cancelled: "Solicitud cancelada", purchase_approver_missing: "Sin aprobador",
};

/** Campana de la barra superior: contador de no leídas (círculo rojo) y panel desplegable con las recientes.
 * Se actualiza cada 30 segundos sin recargar la página. */
export default function NotificationBell() {
  const qc = useQueryClient();
  const nav = useNavigate();
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  const unread = useQuery({ queryKey: ["unread"], queryFn: () => api<{ count: number }>("/notifications/unread-count/"), refetchInterval: 30_000 });
  const list = useQuery({ queryKey: ["notifications", "panel"], queryFn: () => api<any>("/notifications/", { params: { page_size: 12 } }), enabled: open, refetchInterval: open ? 30_000 : false });
  useEffect(() => {
    if (!open) return;
    const h = (e: MouseEvent) => { if (box.current && !box.current.contains(e.target as Node)) setOpen(false); };
    const k = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    document.addEventListener("mousedown", h);
    document.addEventListener("keydown", k);
    return () => { document.removeEventListener("mousedown", h); document.removeEventListener("keydown", k); };
  }, [open]);
  const refresh = () => { qc.invalidateQueries({ queryKey: ["unread"] }); qc.invalidateQueries({ queryKey: ["notifications"] }); };
  const read = async (id: number) => { await api(`/notifications/${id}/read/`, { method: "POST" }); refresh(); };
  const readAll = async () => { await api("/notifications/read-all/", { method: "POST" }); refresh(); };
  const go = async (n: any) => { if (!n.read_at) await read(n.id); setOpen(false); if (n.link) nav(n.link); };
  const count = unread.data?.count ?? 0;
  const rows = list.data?.results ?? [];
  return (
    <div className="relative" ref={box}>
      <button data-tour="bell" onClick={() => setOpen(!open)} aria-expanded={open} aria-haspopup="dialog" aria-label={`Notificaciones: ${count} sin leer`} title="Notificaciones" className="relative rounded p-2 hover:bg-slate-100 dark:hover:bg-slate-800">
        <Bell size={17} />
        {!!count && <span className="absolute -right-0.5 -top-0.5 min-w-4 rounded-full bg-red-600 px-1 text-center text-[10px] font-semibold leading-4 text-white">{count > 99 ? "99+" : count}</span>}
      </button>
      {open && (
        <div role="dialog" aria-label="Notificaciones recientes" className="card absolute right-0 z-50 mt-1 w-[26rem] max-w-[calc(100vw-2rem)] overflow-hidden shadow-lg">
          <div className="flex items-center justify-between border-b border-slate-200 px-4 py-2 dark:border-slate-800">
            <span className="text-sm font-semibold">Notificaciones {count ? `(${count} sin leer)` : ""}</span>
            <button onClick={readAll} disabled={!count} className="inline-flex items-center gap-1 text-xs text-primary hover:underline disabled:opacity-40"><CheckCheck size={14} />Marcar todas como leídas</button>
          </div>
          <ul className="max-h-[28rem] divide-y divide-slate-100 overflow-y-auto dark:divide-slate-800">
            {rows.map((n: any) => {
              const [Icon, cls] = ICON[n.severity] ?? ICON.info;
              return (
                <li key={n.id} className={`flex gap-3 px-4 py-2.5 ${n.read_at ? "opacity-60" : "bg-primary/5"}`}>
                  <Icon size={16} className={`mt-0.5 shrink-0 ${cls}`} aria-hidden />
                  <button className="min-w-0 flex-1 text-left text-sm" onClick={() => go(n)}>
                    <div className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">{KIND[n.kind] ?? "Alerta"}</div>
                    <div className="font-medium hover:underline">{n.title}</div>
                    {n.body && <div className="truncate text-xs text-slate-600 dark:text-slate-400">{n.body}</div>}
                    <div className="text-[11px] text-slate-400">{fmtDateTime(n.created_at)}</div>
                  </button>
                  {!n.read_at && <button onClick={() => read(n.id)} title="Marcar como leída" aria-label="Marcar como leída" className="self-start rounded p-1 text-slate-400 hover:bg-slate-100 hover:text-slate-700 dark:hover:bg-slate-800"><CheckCheck size={14} /></button>}
                </li>
              );
            })}
            {!rows.length && <li className="px-4 py-8 text-center text-sm text-slate-500">{list.isLoading ? "Cargando…" : "No hay notificaciones."}</li>}
          </ul>
          <Link to="/notificaciones" onClick={() => setOpen(false)} className="block border-t border-slate-200 px-4 py-2 text-center text-sm text-primary hover:bg-slate-50 dark:border-slate-800 dark:hover:bg-slate-800">Ver todas las notificaciones</Link>
        </div>
      )}
    </div>
  );
}

/** Contadores del menú (solicitudes por aprobar, aprobadas por gestionar, correcciones). Distintos de las
 * notificaciones: leer una notificación no los cambia. */
export function useCounters(enabled: boolean) {
  return useQuery({ queryKey: ["purchase-counters"], queryFn: () => api<{ to_approve: number; purchasing: number; corrections: number }>("/purchase-requests/counters/"), refetchInterval: 30_000, enabled });
}
