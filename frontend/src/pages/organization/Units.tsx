import { useQuery } from "@tanstack/react-query";
import { GitMerge, Pencil, Plus, Printer } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../../api";
import { useAuth } from "../../auth";
import { useFilters, useList } from "../../hooks";
import { Button, DataTable, ErrorNote, Field, Modal, PageHeader, StateBadge, useToast } from "../../ui";
import { download } from "../samples/common";
import { Concept, iconFor, ModeBadge, useInvalidateOrg, useOrgOptions } from "./common";
import { UnitForm } from "./forms";

export default function Units() {
  const { can } = useAuth();
  const options = useOrgOptions();
  const [f, setF] = useFilters("org-units", { search: "", equipment_type: "", usage_mode: "", purpose: "", section: "", is_active: "true" });
  const list = useList<any>("organization/units", { ...f, page_size: 500 });
  const dups = useQuery({ queryKey: ["organization", "duplicates"], queryFn: () => api<any[]>("/organization/duplicates/"), enabled: can("organization.units_manage") });
  const [form, setForm] = useState<{ edit?: any } | null>(null);
  const [review, setReview] = useState(false);
  const [picked, setPicked] = useState<number[]>([]);
  const [error, setError] = useState("");
  const rows = list.data?.results ?? [];
  const labels = () => download("/organization/labels/", {}, "POST", { units: picked }).then(() => setPicked([])).catch((e) => setError((e as Error).message));
  return (
    <div>
      <PageHeader title="Unidades de almacenamiento" subtitle="Refrigeradores, congeladores, bodegas, armarios y estanterías. Cada una se registra una sola vez y la comparten inventario y muestras.">
        {picked.length > 0 && <Button variant="secondary" onClick={labels}><Printer size={16} />Etiquetas ({picked.length})</Button>}
        {can("organization.units_manage") && <Button onClick={() => setForm({})}><Plus size={16} />Nueva unidad</Button>}
      </PageHeader>
      <Concept k="unit" options={options} />
      {!!dups.data?.length && (
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2 rounded-md border border-amber-300 bg-amber-50 px-3 py-2 text-sm dark:border-amber-800 dark:bg-amber-950" role="status">
          <span>Hay {dups.data.length} par(es) de unidades que podrían ser el mismo lugar físico. Nada se fusiona automáticamente: revíselos y decida.</span>
          <Button variant="secondary" onClick={() => setReview(true)}><GitMerge size={15} />Revisar posibles duplicados</Button>
        </div>)}
      <div className="mb-3 flex flex-wrap gap-2">
        <input className="input max-w-xs" placeholder="Nombre o código" aria-label="Buscar" value={f.search} onChange={(e) => setF({ search: e.target.value })} />
        <select className="input w-auto" aria-label="Tipo" value={f.equipment_type} onChange={(e) => setF({ equipment_type: e.target.value })}><option value="">Todos los tipos</option>{options?.unit_types.map((t) => <option key={t.value} value={t.value}>{t.label}</option>)}</select>
        <select className="input w-auto" aria-label="Modalidad de uso" value={f.usage_mode} onChange={(e) => setF({ usage_mode: e.target.value })}><option value="">Todas las modalidades</option>{options?.usage_modes.map((t) => <option key={t.value} value={t.value}>{t.label}</option>)}</select>
        <select className="input w-auto" aria-label="Finalidad" value={f.purpose} onChange={(e) => setF({ purpose: e.target.value })}><option value="">Cualquier finalidad</option>{options?.purposes.map((t) => <option key={t.value} value={t.value}>{t.label}</option>)}</select>
        <select className="input w-auto" aria-label="Sección autorizada" value={f.section} onChange={(e) => setF({ section: e.target.value })}><option value="">Todas las secciones</option>{options?.sections.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}</select>
        <select className="input w-auto" aria-label="Estado" value={f.is_active} onChange={(e) => setF({ is_active: e.target.value })}><option value="true">Activas</option><option value="false">Desactivadas</option><option value="">Todas</option></select>
      </div>
      <ErrorNote>{error || (list.isError ? (list.error as Error).message : "")}</ErrorNote>
      <DataTable rows={rows} loading={list.isLoading} rowKey={(r) => r.id} empty="No hay unidades de almacenamiento que coincidan. Cree la primera con «Nueva unidad»." columns={[
        { header: "", cell: (r) => <input type="checkbox" aria-label={`Seleccionar ${r.name}`} checked={picked.includes(r.id)} onChange={(e) => setPicked(e.target.checked ? [...picked, r.id] : picked.filter((x) => x !== r.id))} /> },
        { header: "Unidad", cell: (r) => { const Icon = iconFor({ type: "unit", unit_type: r.equipment_type }); return <Link to={`/organizacion/ubicaciones?sel=unit:${r.id}`} className="flex items-center gap-2 text-primary hover:underline"><Icon size={16} aria-hidden /><span><span className="font-medium">{r.name}</span><span className="block font-mono text-xs text-slate-500">{r.code}</span></span></Link>; } },
        { header: "Tipo", cell: (r) => r.type_label },
        { header: "Dónde está", cell: (r) => r.node_path || "Sin asignar" },
        { header: "Temperatura", cell: (r) => r.temperature_label || (r.temp_min !== null || r.temp_max !== null ? `${r.temp_min ?? "…"} a ${r.temp_max ?? "…"} °C` : "—") },
        { header: "Uso", cell: (r) => <div className="space-y-0.5"><ModeBadge mode={r.usage_mode} label={r.usage_label} /><div className="text-xs text-slate-500">{r.usage_mode === "general" ? "Todas las secciones" : (r.section_names ?? []).join(", ")}</div></div> },
        { header: "Finalidad", cell: (r) => <>{r.purpose_label}<div className="text-xs text-slate-500">{r.supply_role === "central" ? "Bodega central" : r.supply_role === "satellite" ? "Bodega satélite" : ""}</div></> },
        { header: "Estado", cell: (r) => <StateBadge state={r.is_active ? "active" : "inactive"} label={r.is_active ? r.status_label : "Desactivada"} /> },
        ...(can("organization.units_manage") ? [{ header: "", className: "text-right", cell: (r: any) => <Button variant="ghost" aria-label={`Editar ${r.name}`} onClick={() => setForm({ edit: r })}><Pencil size={15} /></Button> }] : []),
      ]} />
      {form && <UnitForm unit={form.edit} onClose={() => setForm(null)} />}
      {review && <DuplicatesReview pairs={dups.data ?? []} onClose={() => setReview(false)} />}
      {can("settings.manage") && <TemperaturePolicy value={options?.temperature_policy ?? "warn"} />}
    </div>
  );
}

/** Política ante una temperatura nominal que no cumple la requerida por el producto: advertir o bloquear. */
function TemperaturePolicy({ value }: { value: string }) {
  const toast = useToast();
  const invalidate = useInvalidateOrg();
  const change = async (policy: string) => {
    try { await api("/settings/", { method: "PUT", body: { storage_temperature_policy: policy } }); invalidate(); toast("ok", "Política de temperatura guardada."); }
    catch (e) { toast("error", (e as Error).message); }
  };
  return (
    <div className="mt-6 max-w-xl text-sm">
      <Field label="Si la temperatura de la ubicación no cumple la que requiere el producto" hint="La temperatura nominal es una característica declarada de la unidad, no una medición. La confirmación del usuario queda registrada.">
        <select className="input" value={value} onChange={(e) => change(e.target.value)}>
          <option value="warn">Advertir y pedir confirmación</option>
          <option value="block">Impedir el almacenamiento</option>
        </select>
      </Field>
    </div>
  );
}

/** Revisión de posibles duplicados tras la migración: el administrador decide; el sistema nunca fusiona por nombre. */
export function DuplicatesReview({ pairs, onClose }: { pairs: any[]; onClose: () => void }) {
  const { can } = useAuth();
  const toast = useToast();
  const invalidate = useInvalidateOrg();
  const [merge, setMerge] = useState<{ pair: any; target: "a" | "b" } | null>(null);
  const [notes, setNotes] = useState("");
  const [sure, setSure] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const act = async (body: any, ok: string) => {
    setBusy(true); setError("");
    try { await api("/organization/duplicates/", { method: "POST", body }); toast("ok", ok); invalidate(); setMerge(null); setNotes(""); setSure(false); }
    catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  };
  const Side = ({ u }: { u: any }) => (
    <div className="rounded-md border border-slate-200 p-3 text-sm dark:border-slate-800">
      <div className="font-medium">{u.name}</div><div className="font-mono text-xs text-slate-500">{u.code}</div>
      <div className="mt-1 text-slate-600 dark:text-slate-300">{u.type_label} · {u.path}</div>
      <div className="text-xs text-slate-500">{u.purpose_label} · {u.usage_label} · {u.stock_lines} existencia(s) · {u.racks} rack(s)</div>
    </div>
  );
  return (
    <Modal title="Posibles duplicados" onClose={onClose} wide>
      <p className="mb-3 text-sm text-slate-600 dark:text-slate-300">Estas unidades tienen el mismo nombre o un código equivalente. Pueden ser el mismo lugar físico registrado dos veces (por ejemplo, un refrigerador que antes figuraba en dos secciones) o lugares distintos. <b>El sistema no fusiona nada por su cuenta.</b></p>
      <ErrorNote>{error}</ErrorNote>
      {!pairs.length && <p className="text-sm text-slate-500">No quedan pares por revisar.</p>}
      <div className="space-y-4">
        {pairs.map((p) => (
          <div key={`${p.a.id}-${p.b.id}`} className="rounded-md border border-slate-200 p-3 dark:border-slate-800">
            <div className="mb-2 text-xs font-medium uppercase tracking-wide text-slate-500">{p.reasons.join(" · ")}</div>
            <div className="grid gap-2 sm:grid-cols-2"><Side u={p.a} /><Side u={p.b} /></div>
            {merge && merge.pair === p ? (
              <div className="mt-3 space-y-2 rounded-md bg-slate-50 p-3 text-sm dark:bg-slate-900">
                <Field label="Unidad que se conserva">
                  <select className="input" value={merge.target} onChange={(e) => setMerge({ pair: p, target: e.target.value as "a" | "b" })}><option value="a">{p.a.code} · {p.a.name}</option><option value="b">{p.b.code} · {p.b.name}</option></select>
                </Field>
                <p>La otra unidad pasará a ser un compartimento de la que se conserva. Sus existencias, lotes, racks y movimientos se mantienen sin sumar ni alterar cantidades. Esta acción no se deshace automáticamente.</p>
                <Field label="Observaciones"><input className="input" value={notes} onChange={(e) => setNotes(e.target.value)} /></Field>
                <label className="flex items-center gap-2"><input type="checkbox" checked={sure} onChange={(e) => setSure(e.target.checked)} />Confirmo que ambas son el mismo lugar físico.</label>
                <div className="flex justify-end gap-2"><Button variant="secondary" onClick={() => setMerge(null)}>Cancelar</Button>
                  <Button disabled={!sure || busy} onClick={() => act({ action: "consolidate", source: merge.target === "a" ? p.b.id : p.a.id, target: merge.target === "a" ? p.a.id : p.b.id, notes, confirm: true }, "Unidades integradas.")}>Integrar</Button></div>
              </div>
            ) : (
              <div className="mt-3 flex flex-wrap justify-end gap-2">
                <Button variant="secondary" disabled={busy} onClick={() => act({ action: "distinct", unit_a: p.a.id, unit_b: p.b.id }, "Marcadas como lugares distintos.")}>Son lugares distintos</Button>
                {can("organization.restrictions_manage") && <Button variant="secondary" disabled={busy} onClick={() => { setMerge({ pair: p, target: "a" }); setSure(false); }}><GitMerge size={15} />Son el mismo lugar…</Button>}
              </div>
            )}
          </div>
        ))}
      </div>
    </Modal>
  );
}
