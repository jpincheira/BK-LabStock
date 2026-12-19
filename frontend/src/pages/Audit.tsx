import { fmtDateTime } from "../api";
import { useFilters, useList } from "../hooks";
import { DataTable, ErrorNote, PageHeader, Pagination } from "../ui";

const ACTIONS: Record<string, string> = {
  cost_sheet_created: "Ficha de costos creada", cost_sheet_updated: "Ficha de costos modificada",
  login: "Inicio de sesión", logout: "Cierre de sesión", login_failed: "Intento fallido de acceso", login_blocked: "Acceso bloqueado",
  create: "Creación", update: "Modificación", password_reset: "Cambio de contraseña", settings_update: "Cambio de configuración",
  setup_completed: "Configuración inicial", lot_status_change: "Cambio de estado de lote", expiry_change: "Cambio de vencimiento",
  receipt_created: "Ingreso registrado", movement_reversed: "Movimiento revertido",
};
const ENTITIES: Record<string, string> = { costsheet: "Ficha de costos", product: "Producto", user: "Usuario", role: "Rol", section: "Sección", location: "Ubicación", supplier: "Proveedor", lot: "Lote", session: "Sesión", systemsetting: "Configuración", receipt: "Ingreso", stockmovement: "Movimiento", category: "Categoría", unitofmeasure: "Unidad", optionitem: "Opción de lista" };

export default function Audit() {
  const [f, setF] = useFilters("audit", { search: "", action: "", object_id: "", created_at__gte: "", created_at__lte: "", page: "1" });
  const list = useList<any>("audit-logs", f);
  return (
    <div>
      <PageHeader title="Auditoría" subtitle="Registro permanente de accesos y cambios. No puede modificarse ni eliminarse." />
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <input className="input max-w-xs" placeholder="Usuario, registro o detalle" value={f.search} onChange={(e) => setF({ search: e.target.value })} aria-label="Buscar" />
        <select className="input w-auto" value={f.action} onChange={(e) => setF({ action: e.target.value, object_id: "" })} aria-label="Acción">
          <option value="">Todas las acciones</option>{Object.entries(ACTIONS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
        </select>
        {f.action.startsWith("cost_sheet_") && <input className="input w-36" placeholder="ID de ficha" aria-label="ID de ficha" value={f.object_id} onChange={e=>setF({object_id:e.target.value})} />}
        <label className="flex items-center gap-1 text-sm">Desde <input type="date" className="input w-auto" value={f.created_at__gte} onChange={(e) => setF({ created_at__gte: e.target.value })} /></label>
        <label className="flex items-center gap-1 text-sm">Hasta <input type="date" className="input w-auto" value={f.created_at__lte} onChange={(e) => setF({ created_at__lte: e.target.value })} /></label>
      </div>
      {list.isError && <ErrorNote>{(list.error as Error).message}</ErrorNote>}
      <DataTable rows={list.data?.results ?? []} loading={list.isLoading} rowKey={(r) => r.id} columns={[
        { header: "Fecha", cell: (r) => <span className="whitespace-nowrap">{fmtDateTime(r.created_at)}</span> },
        { header: "Usuario", cell: (r) => r.username || "—" },
        { header: "Acción", cell: (r) => ACTIONS[r.action] ?? r.action },
        { header: "Registro", cell: (r) => (r.entity ? <span>{ENTITIES[r.entity] ?? r.entity}{r.object_repr && <span className="text-slate-500"> · {r.object_repr}</span>}</span> : "—") },
        { header: "Cambios (anterior → nuevo)", cell: (r) => (
          <div className="max-w-md space-y-0.5 text-xs">
            {Object.entries(r.changes as Record<string, [any, any]>).map(([k, [a, b]]) => <div key={k}><span className="font-medium">{k}:</span> <span className="text-slate-500">{JSON.stringify(a) ?? "∅"}</span> → {JSON.stringify(b)}</div>)}
            {r.detail && <div className="text-slate-600 dark:text-slate-400">{r.detail}</div>}
          </div>) },
        { header: "IP", cell: (r) => r.ip_address ?? "—" },
      ]} />
      <Pagination page={Number(f.page)} count={list.data?.count ?? 0} onPage={(p) => setF({ page: String(p) })} />
    </div>
  );
}
