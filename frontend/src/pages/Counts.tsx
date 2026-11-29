import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus } from "lucide-react";
import { FormEvent, useState } from "react";
import { api, fmtDate, fmtDateTime, fmtQty } from "../api";
import { useAuth } from "../auth";
import { useFilters, useList, useOptions } from "../hooks";
import { Button, DataTable, ErrorNote, Field, Modal, PageHeader, Pagination, StateBadge, useToast } from "../ui";

const STATUS: Record<string, [string, string]> = { in_progress: ["pending", "En conteo"], pending_approval: ["warning", "Pendiente de aprobación"], approved: ["approved", "Aprobado"], cancelled: ["inactive", "Cancelado"] };

function CountSheet({ id, onClose }: { id: number; onClose: () => void }) {
  const { can } = useAuth();
  const toast = useToast();
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["physical-inventory", id], queryFn: () => api(`/physical-inventories/${id}/`) });
  const [error, setError] = useState("");
  const [code, setCode] = useState("");
  const [loc, setLoc] = useState("");
  const inv = q.data;
  const locations = useOptions("locations", { section: inv?.section, is_active: true }, !!inv);
  const set = (data: any) => { qc.setQueryData(["physical-inventory", id], data); setError(""); };
  const save = async (item: number, patch: any) => { try { set(await api(`/physical-inventories/${id}/count/`, { method: "POST", body: { item, ...patch } })); } catch (e) { setError((e as Error).message); } };
  const act = async (action: string, msg: string) => {
    try { set(await api(`/physical-inventories/${id}/${action}/`, { method: "POST" })); toast("ok", msg); ["physical-inventories", "stock", "movements", "dashboard"].forEach((k) => qc.invalidateQueries({ queryKey: [k] })); } catch (e) { setError((e as Error).message); }
  };
  const addFound = async () => {
    try {
      const lots = await api("/lots/", { params: { search: code.trim(), in_stock: "0" } });
      const lot = lots.results.find((l: any) => l.internal_code?.toLowerCase() === code.trim().toLowerCase() || l.lot_number.toLowerCase() === code.trim().toLowerCase());
      if (!lot) return setError("No se encontró un lote con ese código o número.");
      set(await api(`/physical-inventories/${id}/add-item/`, { method: "POST", body: { lot: lot.id, location: loc } })); setCode("");
    } catch (e) { setError((e as Error).message); }
  };
  if (!inv) return <Modal title="Inventario físico" onClose={onClose} wide>{q.isError ? <ErrorNote>{(q.error as Error).message}</ErrorNote> : "Cargando…"}</Modal>;
  const counting = inv.status === "in_progress" && can("counts.count");
  const num = (v: any) => (v === null || v === undefined ? "" : String(Number(v)));
  return (
    <Modal title={`Inventario físico ${inv.number} · ${inv.section_name}`} onClose={onClose} wide>
      <div className="space-y-3 text-sm">
        <div className="flex flex-wrap items-center gap-3">
          <StateBadge state={STATUS[inv.status][0]} label={STATUS[inv.status][1]} />
          <span className="text-slate-500">{inv.location_code ? `Ubicación ${inv.location_code}` : "Toda la sección"}{inv.category_name && ` · ${inv.category_name}`} · {inv.blind ? "Conteo ciego" : "Conteo con stock visible"}</span>
        </div>
        {inv.expected_hidden && <p className="text-slate-500">Conteo ciego: el stock teórico se muestra al enviar el conteo a aprobación.</p>}
        <div className="card max-h-[50vh] overflow-auto">
          <table className="min-w-full divide-y divide-slate-200 dark:divide-slate-800">
            <thead className="sticky top-0 bg-slate-50 dark:bg-slate-900"><tr>
              <th className="th">Ubicación</th><th className="th">Producto / lote</th>
              {!inv.expected_hidden && <th className="th text-right">Teórico</th>}
              <th className="th">Conteo</th><th className="th">2.º conteo</th>
              {!inv.expected_hidden && <th className="th text-right">Diferencia</th>}
              <th className="th">Justificación</th>
            </tr></thead>
            <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
              {inv.items.map((i: any) => (
                <tr key={i.id} data-lot={i.lot_number}>
                  <td className="td font-mono">{i.location_code}</td>
                  <td className="td">{i.product_name}<div className="text-xs text-slate-500">Lote {i.lot_number}</div></td>
                  {!inv.expected_hidden && <td className="td text-right tabular-nums">{fmtQty(i.expected_quantity)}</td>}
                  <td className="td">{counting ? <input key={`c${i.counted_quantity}`} aria-label="Conteo" type="number" min="0" step="any" className="input w-24" defaultValue={num(i.counted_quantity)} onBlur={(e) => e.target.value !== num(i.counted_quantity) && e.target.value !== "" && save(i.id, { quantity: e.target.value })} /> : fmtQty(i.counted_quantity)}</td>
                  <td className="td">{counting ? <input key={`r${i.recount_quantity}`} aria-label="Segundo conteo" type="number" min="0" step="any" className="input w-24" disabled={i.counted_quantity === null} defaultValue={num(i.recount_quantity)} onBlur={(e) => e.target.value !== num(i.recount_quantity) && e.target.value !== "" && save(i.id, { recount: e.target.value })} /> : fmtQty(i.recount_quantity)}</td>
                  {!inv.expected_hidden && <td className={`td text-right font-medium tabular-nums ${Number(i.difference) < 0 ? "text-red-600" : Number(i.difference) > 0 ? "text-blue-600" : ""}`}>{i.difference === null ? "—" : `${Number(i.difference) > 0 ? "+" : ""}${fmtQty(i.difference)}`}</td>}
                  <td className="td">{counting ? <input aria-label="Justificación" className="input min-w-40" defaultValue={i.justification} onBlur={(e) => e.target.value !== i.justification && save(i.id, { justification: e.target.value })} /> : i.justification || "—"}</td>
                </tr>
              ))}
              {!inv.items.length && <tr><td colSpan={7} className="td py-6 text-center text-slate-500">No había existencias registradas en el alcance elegido.</td></tr>}
            </tbody>
          </table>
        </div>
        {counting && (
          <div className="flex flex-wrap items-end gap-2">
            <Field label="Agregar lote encontrado (código interno o n.º de lote)"><input className="input w-56" value={code} onChange={(e) => setCode(e.target.value)} /></Field>
            <select className="input w-auto" aria-label="Ubicación del lote encontrado" value={loc} onChange={(e) => setLoc(e.target.value)}><option value="">— Ubicación —</option>{locations.map((l: any) => <option key={l.id} value={l.id}>{l.code}</option>)}</select>
            <Button variant="secondary" disabled={!code.trim() || !loc} onClick={addFound}><Plus size={16} />Agregar</Button>
          </div>
        )}
        <ErrorNote>{error}</ErrorNote>
        <div className="flex flex-wrap justify-end gap-2">
          <Button variant="secondary" onClick={onClose}>Cerrar</Button>
          {["in_progress", "pending_approval"].includes(inv.status) && can("counts.count") && <Button variant="secondary" onClick={() => act("cancel", "Inventario cancelado sin ajustes.")}>Cancelar inventario</Button>}
          {counting && <Button onClick={() => act("submit", "Conteo enviado a aprobación.")}>Enviar a aprobación</Button>}
          {inv.status === "pending_approval" && can("counts.approve") && <Button variant="secondary" onClick={() => act("reopen", "Inventario reabierto para recontar.")}>Reabrir conteo</Button>}
          {inv.status === "pending_approval" && can("counts.approve") && <Button onClick={() => act("approve", "Inventario aprobado: se registraron los ajustes.")}>Aprobar y ajustar</Button>}
        </div>
      </div>
    </Modal>
  );
}

function Schedules() {
  const { can } = useAuth();
  const qc = useQueryClient();
  const toast = useToast();
  const list = useList<any>("count-schedules");
  const sections = useOptions("sections", { is_active: true });
  const categories = useOptions("categories");
  const [v, setV] = useState<any>(null);
  const locations = useOptions("locations", { section: v?.section, is_active: true }, !!v?.section);
  const [error, setError] = useState("");
  const rows = list.data?.results ?? [];
  const manage = can("counts.approve");
  if (!rows.length && !manage) return null;
  const save = async () => {
    try {
      const body = { ...v, location: v.location || null, category: v.category || null, interval_days: Number(v.interval_days) };
      await api(v.id ? `/count-schedules/${v.id}/` : "/count-schedules/", { method: v.id ? "PATCH" : "POST", body });
      toast("ok", "Programación guardada."); setV(null); qc.invalidateQueries({ queryKey: ["count-schedules"] });
    } catch (e) { setError((e as Error).message); }
  };
  return (
    <section className="mt-8">
      <PageHeader title="Conteos cíclicos programados" subtitle="El sistema inicia el inventario en la fecha indicada y avisa a quienes cuentan. Si el anterior sigue abierto, espera a que se cierre.">
        {manage && <Button variant="secondary" onClick={() => { setError(""); setV({ name: "", section: "", location: "", category: "", blind: true, interval_days: "30", next_date: new Date().toISOString().slice(0, 10), is_active: true }); }}><Plus size={16} />Programar conteo</Button>}
      </PageHeader>
      <DataTable rows={rows} loading={list.isLoading} rowKey={(r) => r.id} empty="No hay conteos programados." columns={[
        { header: "Nombre", cell: (r) => r.name },
        { header: "Alcance", cell: (r) => [r.section_name, r.location_code, r.category_name].filter(Boolean).join(" · ") },
        { header: "Frecuencia", cell: (r) => `Cada ${r.interval_days} días` },
        { header: "Próximo", cell: (r) => fmtDate(r.next_date) },
        { header: "Último", cell: (r) => (r.last_inventory_number ? `${r.last_inventory_number} (${r.last_inventory_status})` : "—") },
        { header: "Estado", cell: (r) => <StateBadge state={r.is_active ? "approved" : "inactive"} label={r.is_active ? "Activo" : "Pausado"} /> },
        ...(manage ? [{ header: "", className: "text-right", cell: (r: any) => <Button variant="ghost" onClick={() => { setError(""); setV({ ...r, location: r.location ?? "", category: r.category ?? "" }); }}>Editar</Button> }] : []),
      ]} />
      {v && (
        <Modal title={v.id ? "Editar conteo programado" : "Programar conteo cíclico"} onClose={() => setV(null)}>
          <div className="space-y-3">
            <Field label="Nombre" required><input name="schedule_name" className="input" value={v.name} onChange={(e) => setV({ ...v, name: e.target.value })} placeholder="Ej.: Refrigerador 1, mensual" /></Field>
            <Field label="Sección" required><select name="schedule_section" className="input" value={v.section} onChange={(e) => setV({ ...v, section: e.target.value, location: "" })}><option value="">— Seleccione —</option>{sections.map((s: any) => <option key={s.id} value={s.id}>{s.name}</option>)}</select></Field>
            <Field label="Ubicación" hint="Vacío: toda la sección."><select className="input" value={v.location} onChange={(e) => setV({ ...v, location: e.target.value })}><option value="">Todas</option>{locations.map((l: any) => <option key={l.id} value={l.id}>{l.code} · {l.name}</option>)}</select></Field>
            <Field label="Categoría"><select className="input" value={v.category} onChange={(e) => setV({ ...v, category: e.target.value })}><option value="">Todas</option>{categories.map((c: any) => <option key={c.id} value={c.id}>{c.full_name}</option>)}</select></Field>
            <div className="grid grid-cols-2 gap-3">
              <Field label="Cada (días)" required><input type="number" min="1" className="input" value={v.interval_days} onChange={(e) => setV({ ...v, interval_days: e.target.value })} /></Field>
              <Field label="Próximo conteo" required><input type="date" className="input" value={v.next_date} onChange={(e) => setV({ ...v, next_date: e.target.value })} /></Field>
            </div>
            <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={v.blind} onChange={(e) => setV({ ...v, blind: e.target.checked })} />Conteo ciego</label>
            <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={v.is_active} onChange={(e) => setV({ ...v, is_active: e.target.checked })} />Activo</label>
            <ErrorNote>{error}</ErrorNote>
            <div className="flex justify-end gap-2"><Button variant="secondary" onClick={() => setV(null)}>Cancelar</Button><Button disabled={!v.name || !v.section} onClick={save}>Guardar</Button></div>
          </div>
        </Modal>
      )}
    </section>
  );
}

export default function Counts() {
  const { me, can } = useAuth();
  const qc = useQueryClient();
  const [f, setF] = useFilters("counts", { status: "", section: "", page: "1" });
  const sections = useOptions("sections", { is_active: true });
  const categories = useOptions("categories");
  const list = useList<any>("physical-inventories", f);
  const [openId, setOpenId] = useState<number | null>(null);
  const [creating, setCreating] = useState(false);
  const [v, setV] = useState<any>({ section: me?.default_section ? String(me.default_section) : "", location: "", category: "", blind: true, notes: "" });
  const locations = useOptions("locations", { section: v.section, is_active: true }, !!v.section);
  const [error, setError] = useState("");
  const create = async (e: FormEvent) => {
    e.preventDefault();
    try {
      const r = await api("/physical-inventories/", { method: "POST", body: { ...v, location: v.location || null, category: v.category || null } });
      qc.invalidateQueries({ queryKey: ["physical-inventories"] }); setCreating(false); setOpenId(r.id);
    } catch (err) { setError((err as Error).message); }
  };
  return (
    <div>
      <PageHeader title="Inventario físico" subtitle="Conteo, conciliación y ajustes aprobados. Los ajustes generan movimientos auditables.">
        {can("counts.count") && <Button onClick={() => { setError(""); setCreating(true); }}><Plus size={16} />Nuevo inventario</Button>}
      </PageHeader>
      <div className="mb-3 flex flex-wrap gap-2">
        <select className="input w-auto" value={f.section} onChange={(e) => setF({ section: e.target.value })} aria-label="Sección"><option value="">Todas las secciones</option>{sections.map((s: any) => <option key={s.id} value={s.id}>{s.name}</option>)}</select>
        <select className="input w-auto" value={f.status} onChange={(e) => setF({ status: e.target.value })} aria-label="Estado"><option value="">Todos los estados</option>{Object.entries(STATUS).map(([k, x]) => <option key={k} value={k}>{x[1]}</option>)}</select>
      </div>
      {list.isError && <ErrorNote>{(list.error as Error).message}</ErrorNote>}
      <DataTable rows={list.data?.results ?? []} loading={list.isLoading} rowKey={(r) => r.id} columns={[
        { header: "N.º", cell: (r) => <button className="font-mono text-primary hover:underline" onClick={() => setOpenId(r.id)}>{r.number}</button> },
        { header: "Inicio", cell: (r) => fmtDateTime(r.created_at) },
        { header: "Sección", cell: (r) => r.section_name },
        { header: "Alcance", cell: (r) => [r.location_code, r.category_name].filter(Boolean).join(" · ") || "Toda la sección" },
        { header: "Ítems", className: "text-right", cell: (r) => r.item_count },
        { header: "Responsable", cell: (r) => r.created_by_name },
        { header: "Aprobó", cell: (r) => r.approved_by_name ?? "—" },
        { header: "Estado", cell: (r) => <StateBadge state={STATUS[r.status][0]} label={STATUS[r.status][1]} /> },
      ]} />
      <Pagination page={Number(f.page)} count={list.data?.count ?? 0} onPage={(p) => setF({ page: String(p) })} />
      <Schedules />
      {creating && (
        <Modal title="Nuevo inventario físico" onClose={() => setCreating(false)}>
          <form onSubmit={create} className="space-y-3">
            <Field label="Sección" required><select name="section" className="input" required value={v.section} onChange={(e) => setV({ ...v, section: e.target.value, location: "" })}><option value="">— Seleccione —</option>{sections.map((s: any) => <option key={s.id} value={s.id}>{s.name}</option>)}</select></Field>
            <Field label="Ubicación" hint="Vacío: toda la sección."><select className="input" value={v.location} onChange={(e) => setV({ ...v, location: e.target.value })}><option value="">Todas</option>{locations.map((l: any) => <option key={l.id} value={l.id}>{l.code} · {l.name}</option>)}</select></Field>
            <Field label="Categoría"><select className="input" value={v.category} onChange={(e) => setV({ ...v, category: e.target.value })}><option value="">Todas</option>{categories.map((c: any) => <option key={c.id} value={c.id}>{c.full_name}</option>)}</select></Field>
            <label className="flex items-center gap-2 text-sm"><input type="checkbox" name="blind" checked={v.blind} onChange={(e) => setV({ ...v, blind: e.target.checked })} />Conteo ciego (quien cuenta no ve el stock teórico)</label>
            <p className="text-xs text-slate-500">Se toma una fotografía del stock teórico al iniciar. Los movimientos registrados durante el conteo se conservan al ajustar.</p>
            <ErrorNote>{error}</ErrorNote>
            <div className="flex justify-end gap-2"><Button variant="secondary" onClick={() => setCreating(false)}>Cancelar</Button><Button type="submit">Iniciar conteo</Button></div>
          </form>
        </Modal>
      )}
      {openId && <CountSheet id={openId} onClose={() => { setOpenId(null); qc.invalidateQueries({ queryKey: ["physical-inventories"] }); }} />}
    </div>
  );
}
