import { useQuery, useQueryClient } from "@tanstack/react-query";
import { PackageOpen } from "lucide-react";
import { FormEvent, useState } from "react";
import { api, ApiError, fmtDate, fmtDateTime, fmtQty } from "../api";
import { useAuth } from "../auth";
import { useFilters, useList, useOptions } from "../hooks";
import { Button, DataTable, ErrorNote, Field, Modal, PageHeader, Pagination, StateBadge, useToast } from "../ui";

const today = () => new Date().toLocaleDateString("sv-SE");
const blocked = (o: any) => o.lot_status && o.lot_status !== "approved";
const stateOf = (o: any) => (o.status === "finished" ? ["inactive", "Terminado"] : o.status === "discarded" ? ["inactive", "Descartado"] : blocked(o) ? ["inactive", o.lot_status_label] : o.is_expired ? ["expired", "Vencido"] : o.days_to_expiry !== null && o.days_to_expiry <= 7 ? ["expiring", "Próximo a vencer"] : ["available", "En uso"]);

function OpenForm({ onClose, onDone }: { onClose: () => void; onDone: () => void }) {
  const { me } = useAuth();
  const toast = useToast();
  const sections = useOptions("sections", { is_active: true });
  const reasons = useQuery({ queryKey: ["option-lists", "motivos_egreso"], queryFn: () => api("/option-lists/motivos_egreso/") });
  const [section, setSection] = useState(me?.default_section ? String(me.default_section) : "");
  const stock = useOptions("stock", { section, for: "consumption", ordering: "lot__expiry_date" }, !!section);
  const [v, setV] = useState<any>({ balance: "", initial_amount: "", amount_unit: "", opened_at: today(), notes: "", justification: "" });
  const [fefo, setFefo] = useState<any>(null);
  const [error, setError] = useState("");
  const submit = async (e: FormEvent, confirm = false) => {
    e.preventDefault();
    const b = stock.find((s: any) => String(s.id) === v.balance);
    const reason = (reasons.data?.items ?? []).find((r: any) => r.code === "consumo_rutinario") ?? (reasons.data?.items ?? []).find((r: any) => r.is_active && !r.behavior?.disposal);
    try {
      const r = await api("/opened-reagents/", { method: "POST", body: { consumer_section: Number(section), lot: b.lot, location: b.location, reason: reason?.id, initial_amount: v.initial_amount === "" ? null : v.initial_amount, amount_unit: v.amount_unit, opened_at: v.opened_at, notes: v.notes, confirm_fefo: confirm, justification: v.justification } });
      toast("ok", `Reactivo abierto registrado como ${r.code}; se descontó 1 unidad del stock.`); onDone(); onClose();
    } catch (err) {
      if (err instanceof ApiError && err.data?.confirm === "fefo") { setFefo(err.data); setError(""); } else setError((err as Error).message);
    }
  };
  return (
    <Modal title="Registrar apertura de reactivo" onClose={onClose}>
      <form onSubmit={submit} className="space-y-3">
        <Field label="Sección" required><select className="input" required value={section} onChange={(e) => { setSection(e.target.value); setV({ ...v, balance: "" }); }}><option value="">— Seleccione —</option>{sections.map((s: any) => <option key={s.id} value={s.id}>{s.name}</option>)}</select></Field>
        <Field label="Unidad que se abre" required hint="Se descuenta 1 unidad del stock cerrado.">
          <select name="balance" className="input" required value={v.balance} onChange={(e) => { setV({ ...v, balance: e.target.value }); setFefo(null); }}>
            <option value="">— Producto, lote y ubicación —</option>
            {stock.map((s: any) => <option key={s.id} value={s.id}>{s.product_name} · lote {s.lot_number} · vence {fmtDate(s.expiry_date)} · {s.location_code}</option>)}
          </select>
        </Field>
        <div className="grid grid-cols-2 gap-3">
          <Field label="Contenido inicial" hint="Vacío: determinaciones por kit del producto."><input name="initial_amount" type="number" min="0.001" step="any" className="input" value={v.initial_amount} onChange={(e) => setV({ ...v, initial_amount: e.target.value })} /></Field>
          <Field label="Unidad del contenido"><input name="amount_unit" className="input" placeholder="mL, determinaciones…" value={v.amount_unit} onChange={(e) => setV({ ...v, amount_unit: e.target.value })} /></Field>
        </div>
        <Field label="Fecha de apertura" required><input type="date" className="input" required max={today()} value={v.opened_at} onChange={(e) => setV({ ...v, opened_at: e.target.value })} /></Field>
        <Field label="Observaciones"><input className="input" value={v.notes} onChange={(e) => setV({ ...v, notes: e.target.value })} /></Field>
        {fefo && (
          <div className="rounded-md border border-orange-300 bg-orange-50 p-3 text-sm dark:border-orange-800 dark:bg-orange-950">
            <p>Advertencia de rotación: el lote <b>{fefo.fefo.recommended_lot}</b> vence antes ({fmtDate(fefo.fefo.recommended_expiry)}) y está en {fefo.fefo.recommended_location}.</p>
            {fefo.can_override ? <Field label="Justificación para abrir el lote elegido" className="mt-2"><input className="input" value={v.justification} onChange={(e) => setV({ ...v, justification: e.target.value })} /></Field> : <p className="mt-1">Su rol no permite continuar: elija el lote recomendado.</p>}
          </div>
        )}
        <ErrorNote>{error}</ErrorNote>
        <div className="flex justify-end gap-2">
          <Button variant="secondary" onClick={onClose}>Cancelar</Button>
          {fefo?.can_override ? <Button disabled={!v.justification.trim()} onClick={(e) => submit(e as any, true)}>Abrir de todos modos</Button> : <Button type="submit">Registrar apertura</Button>}
        </div>
      </form>
    </Modal>
  );
}

function UseForm({ o, onClose, onDone }: { o: any; onClose: () => void; onDone: () => void }) {
  const { can } = useAuth();
  const toast = useToast();
  const [amount, setAmount] = useState("");
  const [notes, setNotes] = useState("");
  const [error, setError] = useState("");
  const active = o.status === "in_use" && can("opened.use");
  const post = async (action: string, body: any, msg: string) => { try { await api(`/opened-reagents/${o.id}/${action}/`, { method: "POST", body }); toast("ok", msg); onDone(); onClose(); } catch (e) { setError((e as Error).message); } };
  return (
    <Modal title={`${o.code} · ${o.product_name}`} onClose={onClose} wide>
      <div className="space-y-4 text-sm">
        <dl className="grid grid-cols-2 gap-x-6 gap-y-1 sm:grid-cols-4">
          {[["Lote", o.lot_number], ["Sección", o.section_name], ["Ubicación", o.location_code], ["Apertura", fmtDate(o.opened_at)], ["Reconstitución", fmtDate(o.reconstituted_at)], ["Vencimiento efectivo", fmtDate(o.effective_expiry)], ["Remanente", `${fmtQty(o.remaining_amount)} de ${fmtQty(o.initial_amount)} ${o.amount_unit}`], ["Abrió", o.opened_by_name], ["Estado", stateOf(o)[1]]]
            .map(([k, val]) => <div key={k}><dt className="text-xs text-slate-500">{k}</dt><dd>{val}</dd></div>)}
        </dl>
        {active && (blocked(o) || o.is_expired) && <ErrorNote>Uso bloqueado · {stateOf(o)[1]}</ErrorNote>}
        {active && !blocked(o) && !o.is_expired && (
          <div className="flex flex-wrap items-end gap-2 rounded-md border border-slate-200 p-3 dark:border-slate-800">
            <Field label={`Cantidad utilizada (${o.amount_unit})`}><input name="amount" type="number" min="0.001" step="any" autoFocus className="input w-36" value={amount} onChange={(e) => setAmount(e.target.value)} /></Field>
            <Field label="Observaciones / motivo" className="min-w-48 flex-1"><input name="notes" className="input" value={notes} onChange={(e) => setNotes(e.target.value)} /></Field>
            <Button disabled={!amount} onClick={() => post("use", { amount, notes }, "Uso registrado.")}>Registrar uso</Button>
          </div>
        )}
        <div>
          <h3 className="mb-1 font-semibold">Historial de utilización</h3>
          <DataTable rows={o.usages} rowKey={(u: any) => u.id} empty="Sin usos registrados." columns={[
            { header: "Fecha", cell: (u: any) => fmtDateTime(u.created_at) },
            { header: "Cantidad", className: "text-right", cell: (u: any) => fmtQty(u.amount) },
            { header: "Remanente", className: "text-right", cell: (u: any) => fmtQty(u.remaining_after) },
            { header: "Usuario", cell: (u: any) => u.username },
            { header: "Observaciones", cell: (u: any) => u.notes || "—" },
          ]} />
        </div>
        <ErrorNote>{error}</ErrorNote>
        <div className="flex flex-wrap justify-end gap-2">
          <Button variant="secondary" onClick={onClose}>Cerrar</Button>
          {active && !o.reconstituted_at && <Button variant="secondary" onClick={() => post("reconstitute", {}, "Reconstitución registrada con fecha de hoy.")}>Registrar reconstitución hoy</Button>}
          {active && <Button variant="secondary" onClick={() => post("close", { status: "finished", notes }, "Reactivo marcado como terminado.")}>Marcar terminado</Button>}
          {active && <Button variant="danger" disabled={!notes.trim()} title="Indique el motivo en Observaciones" onClick={() => post("close", { status: "discarded", notes }, "Reactivo descartado.")}>Descartar</Button>}
        </div>
      </div>
    </Modal>
  );
}

export default function Opened() {
  const { can } = useAuth();
  const qc = useQueryClient();
  const [f, setF] = useFilters("opened", { search: "", status: "in_use", page: "1" });
  const list = useList<any>("opened-reagents", f);
  const [creating, setCreating] = useState(false);
  const [detail, setDetail] = useState<any>(null);
  const refresh = () => ["opened-reagents", "stock", "movements", "dashboard", "lots"].forEach((k) => qc.invalidateQueries({ queryKey: [k] }));
  return (
    <div>
      <PageHeader title="Reactivos abiertos" subtitle="Control del contenido remanente y del vencimiento después de apertura.">
        {can("opened.use") && <Button onClick={() => setCreating(true)}><PackageOpen size={16} />Registrar apertura</Button>}
      </PageHeader>
      <div className="mb-3 flex flex-wrap gap-2">
        <input className="input max-w-xs" placeholder="Código, producto o lote" value={f.search} onChange={(e) => setF({ search: e.target.value })} aria-label="Buscar" />
        <select className="input w-auto" value={f.status} onChange={(e) => setF({ status: e.target.value })} aria-label="Estado"><option value="in_use">En uso</option><option value="finished">Terminados</option><option value="discarded">Descartados</option><option value="">Todos</option></select>
      </div>
      {list.isError && <ErrorNote>{(list.error as Error).message}</ErrorNote>}
      <DataTable rows={list.data?.results ?? []} loading={list.isLoading} rowKey={(r) => r.id} empty="No hay reactivos abiertos con ese filtro." columns={[
        { header: "Código", cell: (r) => <button className="font-mono text-primary hover:underline" onClick={() => setDetail(r)}>{r.code}</button> },
        { header: "Producto", cell: (r) => <div><div className="font-medium">{r.product_name}</div><div className="text-xs text-slate-500">Lote {r.lot_number} · {r.location_code}</div></div> },
        { header: "Apertura", cell: (r) => fmtDate(r.opened_at) },
        { header: "Vence", cell: (r) => fmtDate(r.effective_expiry) },
        { header: "Remanente", cell: (r) => (
          <div className="w-44"><div className="h-2 rounded-full bg-slate-200 dark:bg-slate-700"><div className="h-2 rounded-full bg-primary" style={{ width: `${(100 * Number(r.remaining_amount)) / Number(r.initial_amount)}%` }} /></div>
            <div className="mt-0.5 text-xs tabular-nums text-slate-600 dark:text-slate-400">{fmtQty(r.remaining_amount)} / {fmtQty(r.initial_amount)} {r.amount_unit}</div></div>) },
        { header: "Estado", cell: (r) => <StateBadge state={stateOf(r)[0]} label={stateOf(r)[1]} /> },
        { header: "", className: "text-right", cell: (r) => (r.status === "in_use" && can("opened.use") ? <Button variant="secondary" onClick={() => setDetail(r)}>Registrar uso</Button> : null) },
      ]} />
      <Pagination page={Number(f.page)} count={list.data?.count ?? 0} onPage={(p) => setF({ page: String(p) })} />
      {creating && <OpenForm onClose={() => setCreating(false)} onDone={refresh} />}
      {detail && <UseForm o={detail} onClose={() => setDetail(null)} onDone={refresh} />}
    </div>
  );
}
