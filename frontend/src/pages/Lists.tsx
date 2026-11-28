import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus } from "lucide-react";
import { useState } from "react";
import { api } from "../api";
import { ACTIVE_FIELD, activeFilter, CrudPage } from "../components/CrudPage";
import { ActiveBadge, Button, ErrorNote, PageHeader, useToast } from "../ui";

function ExitReasons() {
  const qc = useQueryClient();
  const toast = useToast();
  const q = useQuery({ queryKey: ["option-lists", "motivos_egreso"], queryFn: () => api("/option-lists/motivos_egreso/") });
  const [label, setLabel] = useState("");
  const [disposal, setDisposal] = useState(false);
  const [error, setError] = useState("");
  const refresh = () => qc.invalidateQueries({ queryKey: ["option-lists"] });
  const add = async () => {
    try {
      const code = label.trim().toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, "").replace(/[^a-z0-9]+/g, "_").replace(/^_|_$/g, "");
      await api("/option-items/", { method: "POST", body: { option_list: q.data.id, code, label: label.trim(), position: q.data.items.length, behavior: disposal ? { disposal: true } : {} } });
      setLabel(""); setDisposal(false); setError(""); refresh(); toast("ok", "Motivo agregado.");
    } catch (e) { setError((e as Error).message); }
  };
  const toggle = async (item: any) => { await api(`/option-items/${item.id}/`, { method: "PATCH", body: { is_active: !item.is_active } }); refresh(); };
  if (q.isError) return <ErrorNote>Primero cargue los catálogos base desde Configuración.</ErrorNote>;
  return (
    <section>
      <PageHeader title="Motivos de egreso" subtitle="Los motivos usados en movimientos históricos se desactivan; no se eliminan." />
      <div className="card divide-y divide-slate-100 dark:divide-slate-800">
        {(q.data?.items ?? []).map((i: any) => (
          <div key={i.id} className="flex items-center justify-between px-4 py-2 text-sm">
            <span>{i.label}{i.behavior?.disposal && <span className="ml-2 text-xs text-slate-500">(baja de inventario: requiere permiso)</span>}</span>
            <span className="flex items-center gap-3"><ActiveBadge active={i.is_active} /><Button variant="ghost" onClick={() => toggle(i)}>{i.is_active ? "Desactivar" : "Activar"}</Button></span>
          </div>
        ))}
        <div className="flex flex-wrap items-center gap-2 px-4 py-3">
          <input className="input max-w-xs" placeholder="Nuevo motivo" aria-label="Nuevo motivo" value={label} onChange={(e) => setLabel(e.target.value)} />
          <label className="flex items-center gap-1.5 text-sm"><input type="checkbox" checked={disposal} onChange={(e) => setDisposal(e.target.checked)} />Es una baja de inventario</label>
          <Button disabled={!label.trim()} onClick={add}><Plus size={16} />Agregar</Button>
        </div>
      </div>
      <div className="mt-2"><ErrorNote>{error}</ErrorNote></div>
    </section>
  );
}

export default function Lists() {
  return (
    <div className="space-y-10">
      <CrudPage<any> title="Categorías" subtitle="Categorías y subcategorías de productos." resource="categories" managePerm="catalogs.manage" filterKey="categories" newLabel="Nueva categoría" extraFilters={activeFilter}
        columns={[{ header: "Categoría", cell: (r) => r.full_name }, { header: "Estado", cell: (r) => <ActiveBadge active={r.is_active} /> }]}
        fields={[{ name: "name", label: "Nombre", required: true }, { name: "parent", label: "Categoría superior", type: "select", resource: "categories", optionLabel: (c) => c.full_name }, ACTIVE_FIELD]} />
      <CrudPage<any> title="Unidades de medida" resource="units" managePerm="catalogs.manage" filterKey="units" newLabel="Nueva unidad"
        columns={[{ header: "Código", cell: (r) => <span className="font-mono">{r.code}</span> }, { header: "Nombre", cell: (r) => r.name }, { header: "Estado", cell: (r) => <ActiveBadge active={r.is_active} /> }]}
        fields={[{ name: "code", label: "Código", required: true }, { name: "name", label: "Nombre", required: true }, ACTIVE_FIELD]} />
      <ExitReasons />
    </div>
  );
}
