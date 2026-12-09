import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "../api";
import { useAuth } from "../auth";
import { ACTIVE_FIELD, activeFilter, CrudPage } from "../components/CrudPage";
import { MultiFilter } from "../components/SearchSelect";
import { useList, useOptions } from "../hooks";
import { ActiveBadge, Button, DataTable, ErrorNote, Modal, useConfirm, useToast } from "../ui";

const supName = (s: any) => s.trade_name || s.legal_name;

/** Ficha de la marca: proveedores que la comercializan y reactivos asociados. */
function BrandSheet({ b, onClose }: { b: any; onClose: () => void }) {
  const { can } = useAuth();
  const suppliers = useOptions("suppliers", { brands: b.id }, can("suppliers.view"));
  const products = useList<any>("products", { brand: b.id, page_size: 200 }, can("products.view"));
  const usage = useQuery({ queryKey: ["brand-usage", b.id], queryFn: () => api(`/brands/${b.id}/usage/`) });
  return (
    <Modal title={`Marca · ${b.name}`} onClose={onClose} wide>
      <div className="space-y-5 text-sm">
        <dl className="grid grid-cols-1 gap-x-6 gap-y-1 sm:grid-cols-2">
          {([["País de origen", b.country || "—"], ["Sitio web", b.website ? <a className="text-primary hover:underline" href={b.website} target="_blank" rel="noreferrer">{b.website}</a> : "—"],
            ["Descripción", b.description || "—"], ["Observaciones", b.notes || "—"], ["Estado", <ActiveBadge active={b.is_active} />]] as [string, any][])
            .map(([k, v]) => <div key={k} className="flex gap-2"><dt className="w-36 shrink-0 text-slate-500">{k}</dt><dd className="whitespace-pre-line">{v}</dd></div>)}
        </dl>
        <section>
          <h3 className="mb-2 font-semibold">Proveedores que la comercializan ({suppliers.length})</h3>
          <DataTable rows={suppliers} rowKey={(r) => r.id} empty="Ningún proveedor tiene asociada esta marca." columns={[
            { header: "Proveedor", cell: (r) => supName(r) },
            { header: "RUT", cell: (r) => r.tax_id || "—" },
            { header: "Entrega habitual", cell: (r) => (r.lead_time_days != null ? `${r.lead_time_days} días` : "No configurado") },
            { header: "Estado", cell: (r) => <ActiveBadge active={r.is_active} /> },
          ]} />
        </section>
        {can("products.view") && (
          <section>
            <h3 className="mb-2 font-semibold">Reactivos de la marca ({products.data?.count ?? 0})</h3>
            <DataTable rows={products.data?.results ?? []} rowKey={(r) => r.id} empty="Ningún reactivo usa esta marca." columns={[
              { header: "Código", cell: (r) => <span className="font-mono">{r.internal_code}</span> },
              { header: "Reactivo", cell: (r) => r.name },
              { header: "Proveedores", cell: (r) => (r.supplier_details ?? []).map((s: any) => s.name + (s.is_preferred ? " (preferente)" : "")).join(", ") || "—" },
              { header: "Estado", cell: (r) => <ActiveBadge active={r.is_active} /> },
            ]} />
          </section>
        )}
        {usage.data && <p className="text-xs text-slate-500">{usage.data.total ? `Registros asociados: ${usage.data.relations.map((r: any) => `${r.label} (${r.count})`).join(", ")}. No puede eliminarse; puede desactivarse.` : "Sin registros asociados: puede eliminarse."}</p>}
      </div>
    </Modal>
  );
}

export default function Brands() {
  const { can } = useAuth();
  const toast = useToast();
  const qc = useQueryClient();
  const [confirm, confirmNode] = useConfirm();
  const [sheet, setSheet] = useState<any>(null);
  const [error, setError] = useState("");
  const suppliers = useOptions("suppliers", {}, can("suppliers.view"));
  const manage = can("suppliers.manage");
  const refresh = () => ["brands", "suppliers"].forEach((k) => qc.invalidateQueries({ queryKey: [k] }));
  const setActive = async (b: any, active: boolean) => {
    try { await api(`/brands/${b.id}/`, { method: "PATCH", body: { is_active: active } }); toast("ok", active ? "Marca reactivada." : "Marca desactivada: ya no se ofrece en asignaciones nuevas."); refresh(); setError(""); }
    catch (e) { setError((e as Error).message); }
  };
  const remove = async (b: any) => {
    if (!(await confirm(`¿Eliminar definitivamente la marca «${b.name}»? Solo es posible si no tiene registros asociados.`, "Eliminar"))) return;
    try { await api(`/brands/${b.id}/`, { method: "DELETE" }); toast("ok", "Marca eliminada."); refresh(); setError(""); }
    catch (e) { setError((e as Error).message); }
  };
  return (
    <>
      {confirmNode}
      {sheet && <BrandSheet b={sheet} onClose={() => setSheet(null)} />}
      <div className="mb-2"><ErrorNote>{error}</ErrorNote></div>
      <CrudPage<any> title="Marcas" subtitle="Registro maestro de marcas de reactivos e insumos. Un proveedor puede comercializar varias marcas y una marca puede tener varios proveedores."
        resource="brands" managePerm="suppliers.manage" filterKey="brands" newLabel="Nueva marca" wide invalidate={["suppliers"]}
        searchPlaceholder="Marca, país o proveedor" filterDefaults={{ suppliers: "", is_active: "" }}
        extraFilters={(v, set) => (<>
          <MultiFilter label="Proveedor" options={suppliers.map((s: any) => ({ value: String(s.id), label: supName(s) }))} value={v.suppliers} onChange={(x) => set({ suppliers: x })} />
          {activeFilter(v, set)}
        </>)}
        columns={[
          { header: "Marca", cell: (r) => <span className="font-medium">{r.name}</span> },
          { header: "País de origen", cell: (r) => r.country || "—" },
          { header: "Proveedores", cell: (r) => (r.supplier_names?.length ? <span className="text-xs">{r.supplier_names.join(", ")}</span> : "—") },
          { header: "Reactivos", className: "text-right", cell: (r) => <span className="tabular-nums">{r.product_count ?? 0}</span> },
          { header: "Estado", cell: (r) => <ActiveBadge active={r.is_active} /> },
          { header: "", className: "text-right", cell: (r) => (
            <div className="flex justify-end">
              <Button variant="ghost" onClick={() => setSheet(r)}>Ficha</Button>
              {manage && <Button variant="ghost" onClick={() => setActive(r, !r.is_active)}>{r.is_active ? "Desactivar" : "Reactivar"}</Button>}
              {manage && <Button variant="ghost" className="text-red-700" onClick={() => remove(r)}>Eliminar</Button>}
            </div>
          ) },
        ]}
        fields={[
          { name: "name", label: "Nombre de la marca", required: true, hint: "No se permiten duplicados (sin distinguir mayúsculas, tildes ni espacios)." },
          { name: "country", label: "País de origen" },
          { name: "website", label: "Sitio web", hint: "Incluya https://" },
          { name: "suppliers", label: "Proveedores asociados", type: "multicombo", resource: "suppliers", optionLabel: supName },
          { name: "description", label: "Descripción", type: "textarea" },
          { name: "notes", label: "Observaciones", type: "textarea" },
          ACTIVE_FIELD,
        ]} />
    </>
  );
}
