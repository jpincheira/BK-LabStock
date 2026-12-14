import { Pencil, Plus } from "lucide-react";
import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../../api";
import { useAuth } from "../../auth";
import { Button, DataTable, ErrorNote, PageHeader, StateBadge } from "../../ui";
import { Concept, countsText, flatten, iconFor, useOrgOptions, useOrgTree } from "./common";
import { NodeForm } from "./forms";

/** Sedes, edificios, pisos, áreas, salas y bodegas: dónde están instaladas las unidades. Todos los niveles son opcionales. */
export default function Infrastructure() {
  const { can } = useAuth();
  const options = useOrgOptions();
  const tree = useOrgTree();
  const [inactive, setInactive] = useState(false);
  const [form, setForm] = useState<{ edit?: any; parent?: number | null } | null>(null);
  const [error, setError] = useState("");
  const rows = useMemo(() => flatten(tree.data ?? []).filter((x) => x.node.type === "node" && x.node.id !== 0 && (inactive || x.node.is_active)), [tree.data, inactive]);
  const manage = can("organization.infrastructure_manage");
  const edit = async (id: number) => { try { setForm({ edit: await api(`/organization/nodes/${id}/`) }); } catch (e) { setError((e as Error).message); } };
  return (
    <div>
      <PageHeader title="Infraestructura física" subtitle="Sedes, edificios, pisos, áreas, salas y bodegas donde se instalan las unidades de almacenamiento.">
        <label className="flex items-center gap-1.5 text-sm"><input type="checkbox" checked={inactive} onChange={(e) => setInactive(e.target.checked)} />Ver desactivados</label>
        {manage && <Button onClick={() => setForm({})}><Plus size={16} />Nuevo nivel</Button>}
      </PageHeader>
      <Concept k="infrastructure" options={options} />
      <ErrorNote>{error || (tree.isError ? (tree.error as Error).message : "")}</ErrorNote>
      <DataTable rows={rows} loading={tree.isLoading} rowKey={(r) => r.node.id} empty="Aún no hay infraestructura registrada. Es opcional: puede crear unidades de almacenamiento sin asignarlas a una sede o piso." columns={[
        { header: "Nombre", cell: ({ node, trail }) => { const Icon = iconFor(node); return <span className="flex items-center gap-2" style={{ paddingLeft: trail.length * 18 }}><Icon size={16} aria-hidden className="text-slate-500" /><Link className="font-medium text-primary hover:underline" to={`/organizacion/ubicaciones?sel=node:${node.id}`}>{node.name}</Link></span>; } },
        { header: "Tipo", cell: ({ node }) => node.kind_label },
        { header: "Código", cell: ({ node }) => <span className="font-mono text-xs">{node.code}</span> },
        { header: "Unidades", className: "text-right", cell: ({ node }) => flatten(node.children).filter((x) => x.node.type === "unit").length },
        { header: "Contenido", cell: ({ node }) => countsText(node.total) },
        { header: "Estado", cell: ({ node }) => <StateBadge state={node.is_active ? "active" : "inactive"} /> },
        ...(manage ? [{ header: "", className: "text-right", cell: ({ node }: any) => <span className="flex justify-end gap-1"><Button variant="ghost" title="Agregar un nivel interior" aria-label={`Agregar nivel dentro de ${node.name}`} onClick={() => setForm({ parent: node.id })}><Plus size={15} /></Button><Button variant="ghost" aria-label={`Editar ${node.name}`} onClick={() => edit(node.id)}><Pencil size={15} /></Button></span> }] : []),
      ]} />
      {form && <NodeForm node={form.edit} parent={form.parent} onClose={() => setForm(null)} />}
    </div>
  );
}
