import { useQuery } from "@tanstack/react-query";
import { Copy, History, Pencil, Plus, Power } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { api, fmtDateTime } from "../../api";
import { useAuth } from "../../auth";
import { Button, DataTable, Modal, PageHeader, StateBadge, useToast } from "../../ui";
import { fillLabel, NAMINGS } from "./geometry";
import { useInvalidateSamples } from "./common";

/** Plantillas de racks: configuraciones reutilizables, versionadas e independientes de los racks físicos. */
export default function Templates() {
  const { can } = useAuth();
  const toast = useToast();
  const inv = useInvalidateSamples();
  const [showInactive, setShowInactive] = useState(false);
  const [versions, setVersions] = useState<any | null>(null);
  const q = useQuery({ queryKey: ["samples-templates", showInactive], queryFn: () => api<any[]>("/samples/templates/", { params: showInactive ? {} : { is_active: true } }) });
  const manage = can("samples.templates_manage");
  const act = async (fn: () => Promise<any>, ok: string) => { try { await fn(); toast("ok", ok); inv(); } catch (e) { toast("error", (e as Error).message); } };
  return (
    <div>
      <PageHeader title="Plantillas de racks" subtitle="Cada rack físico guarda una copia de la versión con que se creó: modificar una plantilla no altera racks existentes.">
        {manage && <Link to="/muestras/disenador"><Button><Plus size={14} /> Nueva plantilla</Button></Link>}
      </PageHeader>
      <label className="mb-3 flex items-center gap-2 text-sm"><input type="checkbox" checked={showInactive} onChange={(e) => setShowInactive(e.target.checked)} /> Mostrar inactivas</label>
      <DataTable rows={q.data ?? []} loading={q.isLoading} rowKey={(t) => t.id} empty="No hay plantillas."
        columns={[
          { header: "Nombre", cell: (t) => <div><div className="font-medium">{t.name}</div><div className="text-xs text-slate-500">{t.rack_type}</div></div> },
          { header: "Tamaño", cell: (t) => `${t.rows} × ${t.cols}` },
          { header: "Útiles", cell: (t) => t.capacity },
          { header: "Contenedor", cell: (t) => t.container_type_name ?? "—" },
          { header: "Nomenclatura / llenado", cell: (t) => <div className="text-xs"><div>{NAMINGS.find(([k]) => k === t.naming)?.[1]}</div><div className="text-slate-500">{fillLabel(t.fill_order)}</div></div> },
          { header: "Versión", cell: (t) => `v${t.version}` },
          { header: "Racks", cell: (t) => t.rack_count },
          { header: "Estado", cell: (t) => <StateBadge state={t.is_active ? "active" : "inactive"} /> },
          { header: "", cell: (t) => (
            <div className="flex flex-wrap justify-end gap-1">
              {can("samples.racks_create") && t.is_active && <Link to={`/muestras/racks?new=1&template=${t.id}`}><Button variant="secondary" className="!px-2 !py-1 text-xs">Crear rack</Button></Link>}
              {manage && <Link to={`/muestras/disenador?template=${t.id}`} title="Editar"><Button variant="ghost" className="!px-2 !py-1"><Pencil size={14} /></Button></Link>}
              {manage && <Button variant="ghost" className="!px-2 !py-1" title="Duplicar" onClick={() => act(() => api(`/samples/templates/${t.id}/duplicate/`, { method: "POST", body: {} }), "Plantilla duplicada.")}><Copy size={14} /></Button>}
              {manage && <Button variant="ghost" className="!px-2 !py-1" title={t.is_active ? "Desactivar" : "Activar"} onClick={() => act(() => api(`/samples/templates/${t.id}/`, { method: "PATCH", body: { is_active: !t.is_active } }), t.is_active ? "Plantilla desactivada." : "Plantilla activada.")}><Power size={14} /></Button>}
              <Button variant="ghost" className="!px-2 !py-1" title="Versiones" onClick={() => setVersions(t)}><History size={14} /></Button>
            </div>
          ) },
        ]} />
      {versions && <Versions t={versions} onClose={() => setVersions(null)} />}
    </div>
  );
}

function Versions({ t, onClose }: { t: any; onClose: () => void }) {
  const q = useQuery({ queryKey: ["samples-template-versions", t.id], queryFn: () => api<any[]>(`/samples/templates/${t.id}/versions/`) });
  return (
    <Modal title={`Versiones de «${t.name}»`} onClose={onClose} wide>
      <table className="w-full text-sm">
        <thead className="text-left text-xs text-slate-500"><tr><th>Versión</th><th>Fecha</th><th>Usuario</th><th>Configuración</th><th className="text-right">Racks</th></tr></thead>
        <tbody>{(q.data ?? []).map((v) => (
          <tr key={v.version} className="border-b border-slate-100 dark:border-slate-800">
            <td className="py-1">v{v.version}</td><td>{fmtDateTime(v.created_at)}</td><td>{v.created_by ?? "—"}</td>
            <td className="text-xs">{v.config.rows} × {v.config.cols} · {fillLabel(v.config.fill_order)}{v.config.disabled_positions?.length ? ` · ${v.config.disabled_positions.length} deshabilitadas` : ""}</td>
            <td className="text-right">{v.racks}</td>
          </tr>
        ))}</tbody>
      </table>
    </Modal>
  );
}
