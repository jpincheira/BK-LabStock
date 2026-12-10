import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Pencil, Plus, Save, Trash2 } from "lucide-react";
import { FormEvent, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, fmtMoney } from "../../api";
import { SearchSelect } from "../../components/SearchSelect";
import { ActiveBadge, Button, DataTable, ErrorNote, Field, Modal, PageHeader, useConfirm, useToast } from "../../ui";

const PRIORITIES = [["low", "Baja"], ["normal", "Normal"], ["high", "Alta"], ["urgent", "Urgente"]];
const WIDGETS: Record<string, string> = { pending: "Pendientes", urgent: "Urgentes", overdue: "Atrasadas", amount: "Monto pendiente", approved_month: "Aprobadas en el mes", rejected_month: "Rechazadas en el mes" };
const DAYS = ["Lun", "Mar", "Mié", "Jue", "Vie", "Sáb", "Dom"];

const EMPTY = { name: "", is_active: true, position: 100, level: 1, mode: "any", sections: [], cost_centers: [], categories: [], priorities: [], min_amount: "", max_amount: "", amount_currency: "CLP", requester_roles: [], approver_users: [], approver_roles: [], substitute_users: [], escalation_users: [], allow_self_approval: false };

/** «Flujos de aprobación de compras»: reglas que deciden quién aprueba cada solicitud, y opciones generales. */
export default function ApprovalFlows() {
  const qc = useQueryClient();
  const toast = useToast();
  const [confirm, confirmNode] = useConfirm();
  const rules = useQuery({ queryKey: ["approval-rules"], queryFn: () => api<any>("/approval-rules/", { params: { page_size: 500 } }) });
  const people = useQuery({ queryKey: ["purchasing-people"], queryFn: () => api<any>("/purchasing-people/") });
  const [editing, setEditing] = useState<any>(null);
  const rows: any[] = Array.isArray(rules.data) ? rules.data : rules.data?.results ?? [];
  const remove = async (r: any) => {
    if (!(await confirm(`¿Eliminar la regla «${r.name}»? Las solicitudes ya asignadas conservan sus aprobadores.`, "Eliminar"))) return;
    try { await api(`/approval-rules/${r.id}/`, { method: "DELETE" }); toast("ok", "Regla eliminada."); qc.invalidateQueries({ queryKey: ["approval-rules"] }); }
    catch (e) { toast("error", (e as Error).message); }
  };
  return (
    <div className="max-w-6xl">
      <PageHeader title="Flujos de aprobación de compras" subtitle="Para cada nivel se usa la primera regla activa (por orden) que coincide con la solicitud. Sin reglas, aprueban los responsables de la sección.">
        <Button onClick={() => setEditing({ ...EMPTY })}><Plus size={16} />Nueva regla</Button>
      </PageHeader>
      {rules.isError && <ErrorNote>{(rules.error as Error).message}</ErrorNote>}
      <DataTable rows={rows} loading={rules.isLoading} rowKey={(r: any) => r.id} empty="No hay reglas: cada solicitud la aprueban los responsables de su sección (un nivel)." columns={[
        { header: "Orden", className: "text-right", cell: (r: any) => r.position },
        { header: "Nivel", className: "text-right", cell: (r: any) => r.level },
        { header: "Regla", cell: (r: any) => <div><div className="font-medium">{r.name}</div><div className="text-xs text-slate-500">{r.summary}</div></div> },
        { header: "Modo", cell: (r: any) => (r.mode === "all" ? "Todos deben aprobar" : "Basta uno") },
        { header: "Importe", cell: (r: any) => (r.min_amount || r.max_amount ? `${r.min_amount ? fmtMoney(r.min_amount, r.amount_currency) : "0"} – ${r.max_amount ? fmtMoney(r.max_amount, r.amount_currency) : "sin tope"}` : "Cualquiera") },
        { header: "Estado", cell: (r: any) => <ActiveBadge active={r.is_active} /> },
        { header: "", cell: (r: any) => <div className="flex gap-1"><Button variant="ghost" aria-label={`Editar ${r.name}`} onClick={() => setEditing({ ...r, min_amount: r.min_amount ?? "", max_amount: r.max_amount ?? "" })}><Pencil size={15} /></Button><Button variant="ghost" className="text-red-700" aria-label={`Eliminar ${r.name}`} onClick={() => remove(r)}><Trash2 size={15} /></Button></div> },
      ]} />
      <p className="mt-2 text-sm text-slate-500">Los motivos de rechazo se administran en <Link to="/listas" className="text-primary hover:underline">Catálogo → Categorías y listas</Link> («Motivos de rechazo de compras»).</p>
      <FlowSettings />
      {editing && people.data && <RuleForm rule={editing} people={people.data} onClose={() => setEditing(null)} onSaved={() => { setEditing(null); qc.invalidateQueries({ queryKey: ["approval-rules"] }); }} />}
      {confirmNode}
    </div>
  );
}

function RuleForm({ rule, people, onClose, onSaved }: { rule: any; people: any; onClose: () => void; onSaved: () => void }) {
  const toast = useToast();
  const [v, setV] = useState<any>({ ...rule, cost_centers_text: (rule.cost_centers || []).join(", ") });
  const [error, setError] = useState("");
  const set = (k: string, val: any) => setV((x: any) => ({ ...x, [k]: val }));
  const ids = (k: string) => (v[k] || []).map(String);
  const multi = (k: string, opts: any[], label: string, hint?: string) => (
    <Field label={label} hint={hint}><SearchSelect multiple value={ids(k)} onChange={(x: string[]) => set(k, x.map(Number))} options={opts} placeholder="Cualquiera" /></Field>
  );
  const users = people.users.map((u: any) => ({ value: String(u.id), label: u.name, hint: u.approver ? undefined : "sin permiso de aprobar", muted: !u.approver }));
  const roles = people.roles.map((r: any) => ({ value: String(r.id), label: r.name }));
  const submit = async (e: FormEvent) => {
    e.preventDefault(); setError("");
    const { cost_centers_text, summary, updated_at, id, ...body } = v; void summary; void updated_at;
    body.cost_centers = String(cost_centers_text || "").split(",").map((s) => s.trim()).filter(Boolean);
    body.min_amount = body.min_amount === "" ? null : body.min_amount;
    body.max_amount = body.max_amount === "" ? null : body.max_amount;
    try {
      await api(id ? `/approval-rules/${id}/` : "/approval-rules/", { method: id ? "PUT" : "POST", body });
      toast("ok", "Regla guardada."); onSaved();
    } catch (err) { setError((err as Error).message); }
  };
  return (
    <Modal title={rule.id ? `Editar regla «${rule.name}»` : "Nueva regla de aprobación"} onClose={onClose} wide>
      <form onSubmit={submit} className="space-y-4">
        <div className="grid gap-3 sm:grid-cols-4">
          <Field label="Nombre" required className="sm:col-span-2"><input className="input" required value={v.name} onChange={(e) => set("name", e.target.value)} /></Field>
          <Field label="Orden" hint="Menor se evalúa primero."><input type="number" className="input" value={v.position} onChange={(e) => set("position", Number(e.target.value))} /></Field>
          <Field label="Nivel" hint="1 = primer nivel; 2, 3… niveles adicionales."><input type="number" min="1" max="5" className="input" value={v.level} onChange={(e) => set("level", Number(e.target.value))} /></Field>
        </div>
        <fieldset className="rounded-md border border-slate-200 p-3 dark:border-slate-800">
          <legend className="px-1 text-xs font-semibold uppercase tracking-wide text-slate-500">Cuándo se aplica (vacío = cualquiera)</legend>
          <div className="grid gap-3 sm:grid-cols-2">
            {multi("sections", people.sections.map((s: any) => ({ value: String(s.id), label: s.name, hint: s.cost_center || undefined })), "Secciones")}
            <Field label="Centros de costo" hint="Separados por comas."><input className="input" value={v.cost_centers_text} onChange={(e) => set("cost_centers_text", e.target.value)} /></Field>
            {multi("categories", people.categories.map((c: any) => ({ value: String(c.id), label: c.name })), "Categorías de producto", "Coincide si algún producto es de estas categorías.")}
            {multi("requester_roles", roles, "Rol del solicitante")}
            <Field label="Prioridades"><SearchSelect multiple value={v.priorities} onChange={(x: string[]) => set("priorities", x)} options={PRIORITIES.map(([value, label]) => ({ value, label }))} placeholder="Cualquiera" /></Field>
            <div className="grid grid-cols-3 gap-2">
              <Field label="Importe desde"><input type="number" min="0" step="any" className="input" value={v.min_amount} onChange={(e) => set("min_amount", e.target.value)} /></Field>
              <Field label="Hasta"><input type="number" min="0" step="any" className="input" value={v.max_amount} onChange={(e) => set("max_amount", e.target.value)} /></Field>
              <Field label="Moneda" hint="Otras monedas se convierten solo con tipo de cambio."><select className="input" value={v.amount_currency} onChange={(e) => set("amount_currency", e.target.value)}>{["CLP", "USD", "EUR"].map((c) => <option key={c}>{c}</option>)}</select></Field>
            </div>
          </div>
        </fieldset>
        <fieldset className="rounded-md border border-slate-200 p-3 dark:border-slate-800">
          <legend className="px-1 text-xs font-semibold uppercase tracking-wide text-slate-500">Quién aprueba</legend>
          <div className="grid gap-3 sm:grid-cols-2">
            {multi("approver_users", users, "Aprobadores principales", "Deben tener permiso de aprobar y acceso a la sección.")}
            {multi("approver_roles", roles, "O todos los usuarios con estos roles")}
            {multi("substitute_users", users, "Aprobadores sustitutos", "Pueden aprobar si el principal no está disponible.")}
            {multi("escalation_users", users, "Escalar a", "Reciben la solicitud al vencer los recordatorios.")}
            <Field label="Modo"><select className="input" value={v.mode} onChange={(e) => set("mode", e.target.value)}><option value="any">Basta que apruebe uno</option><option value="all">Deben aprobar todos los principales</option></select></Field>
            <div className="space-y-2 pt-6 text-sm">
              <label className="flex items-center gap-2"><input type="checkbox" checked={v.allow_self_approval} onChange={(e) => set("allow_self_approval", e.target.checked)} />Permitir que el solicitante apruebe su propia solicitud</label>
              <label className="flex items-center gap-2"><input type="checkbox" checked={v.is_active} onChange={(e) => set("is_active", e.target.checked)} />Regla activa</label>
            </div>
          </div>
        </fieldset>
        <ErrorNote>{error}</ErrorNote>
        <div className="flex justify-end gap-2"><Button variant="secondary" onClick={onClose}>Cancelar</Button><Button type="submit"><Save size={15} />Guardar regla</Button></div>
      </form>
    </Modal>
  );
}

function FlowSettings() {
  const toast = useToast();
  const q = useQuery({ queryKey: ["purchasing-settings"], queryFn: () => api<any>("/purchasing-settings/") });
  const [v, setV] = useState<any>(null);
  const [error, setError] = useState("");
  useEffect(() => { if (q.data) setV(q.data); }, [q.data]);
  if (!v) return null;
  const rem = v.reminders;
  const setR = (patch: any) => setV({ ...v, reminders: { ...rem, ...patch } });
  const save = async () => {
    setError("");
    try { setV(await api("/purchasing-settings/", { method: "PUT", body: v })); toast("ok", "Configuración guardada."); }
    catch (e) { setError((e as Error).message); }
  };
  return (
    <section className="card mt-6 space-y-4 p-4">
      <h2 className="font-semibold">Opciones generales</h2>
      <div className="grid gap-3 text-sm sm:grid-cols-2">
        <label className="flex items-center gap-2"><input type="checkbox" checked={v.allow_partial_approval} onChange={(e) => setV({ ...v, allow_partial_approval: e.target.checked })} />Permitir aprobación parcial (por producto o cantidad)</label>
        <label className="flex items-center gap-2"><input type="checkbox" checked={v.allow_self_approval} onChange={(e) => setV({ ...v, allow_self_approval: e.target.checked })} />Permitir autoaprobación en todas las reglas</label>
        <Field label="Si ninguna regla coincide"><select className="input" value={v.fallback} onChange={(e) => setV({ ...v, fallback: e.target.value })}><option value="section">Aprueban los responsables de la sección</option><option value="none">No enviar: avisar a quienes configuran flujos</option></select></Field>
        <Field label="Considerar atrasada después de (horas)"><input type="number" min="1" className="input" value={v.dashboard.overdue_hours} onChange={(e) => setV({ ...v, dashboard: { ...v.dashboard, overdue_hours: Number(e.target.value) } })} /></Field>
      </div>
      <div>
        <h3 className="mb-1 text-sm font-semibold">Órdenes de compra</h3>
        <p className="mb-2 text-xs text-slate-500">Las órdenes generadas desde solicitudes aprobadas se emiten sin segunda aprobación. Solo requieren autorización las órdenes directas (según esta opción) y las que superan lo aprobado o el precio estimado.</p>
        <div className="grid gap-3 text-sm sm:grid-cols-3">
          <Field label="Órdenes directas (sin solicitud)"><select className="input" value={v.direct_order_authorization ?? "always"} onChange={(e) => setV({ ...v, direct_order_authorization: e.target.value })}><option value="always">Siempre requieren autorización</option><option value="above_amount">Requieren autorización sobre un monto</option><option value="never">No requieren autorización</option></select></Field>
          {v.direct_order_authorization === "above_amount" && <Field label="Monto desde el que se autoriza"><input type="number" min="0" step="any" className="input" value={v.direct_order_amount ?? ""} onChange={(e) => setV({ ...v, direct_order_amount: e.target.value })} /></Field>}
          <Field label="Tolerancia de precio sobre lo estimado (%)"><input type="number" min="0" step="any" className="input" value={v.price_tolerance_pct ?? 10} onChange={(e) => setV({ ...v, price_tolerance_pct: e.target.value })} /></Field>
        </div>
      </div>
      <ReceptionPolicy />
      <div>
        <h3 className="mb-1 text-sm font-semibold">Panel del aprobador en el inicio</h3>
        <div className="flex flex-wrap gap-3 text-sm">{Object.entries(WIDGETS).map(([k, label]) => (
          <label key={k} className="flex items-center gap-1.5"><input type="checkbox" checked={v.dashboard.widgets.includes(k)} onChange={(e) => setV({ ...v, dashboard: { ...v.dashboard, widgets: e.target.checked ? [...v.dashboard.widgets, k] : v.dashboard.widgets.filter((w: string) => w !== k) } })} />{label}</label>
        ))}</div>
      </div>
      <div>
        <h3 className="mb-1 text-sm font-semibold">Recordatorios y escalamiento</h3>
        <label className="mb-2 flex items-center gap-2 text-sm"><input type="checkbox" checked={rem.enabled} onChange={(e) => setR({ enabled: e.target.checked })} />Enviar recordatorios de solicitudes sin respuesta</label>
        <div className="space-y-2">
          {rem.steps.map((s: any, k: number) => (
            <div key={k} className="flex items-center gap-2 text-sm">
              <span>A las</span><input type="number" min="1" className="input w-24" aria-label="Horas" value={s.hours} onChange={(e) => setR({ steps: rem.steps.map((x: any, j: number) => (j === k ? { ...x, hours: Number(e.target.value) } : x)) })} /><span>horas:</span>
              <select className="input w-auto" value={s.action} onChange={(e) => setR({ steps: rem.steps.map((x: any, j: number) => (j === k ? { ...x, action: e.target.value } : x)) })}><option value="remind">Recordar al aprobador</option><option value="escalate">Escalar</option></select>
              <Button variant="ghost" aria-label="Quitar" onClick={() => setR({ steps: rem.steps.filter((_: any, j: number) => j !== k) })}><Trash2 size={14} /></Button>
            </div>
          ))}
          <Button variant="secondary" onClick={() => setR({ steps: [...rem.steps, { hours: 24, action: "remind" }] })}><Plus size={14} />Agregar recordatorio</Button>
        </div>
        <div className="mt-3 grid gap-3 text-sm sm:grid-cols-4">
          <label className="flex items-center gap-2 sm:col-span-2"><input type="checkbox" checked={rem.business_hours} onChange={(e) => setR({ business_hours: e.target.checked })} />Contar solo horario hábil</label>
          <Field label="Desde (hora)"><input type="number" min="0" max="23" className="input" value={rem.work_start} onChange={(e) => setR({ work_start: Number(e.target.value) })} /></Field>
          <Field label="Hasta (hora)"><input type="number" min="1" max="24" className="input" value={rem.work_end} onChange={(e) => setR({ work_end: Number(e.target.value) })} /></Field>
          <div className="flex flex-wrap gap-2 sm:col-span-3">{DAYS.map((d, i) => <label key={d} className="flex items-center gap-1"><input type="checkbox" checked={rem.workdays.includes(i)} onChange={(e) => setR({ workdays: e.target.checked ? [...rem.workdays, i] : rem.workdays.filter((x: number) => x !== i) })} />{d}</label>)}</div>
          <Field label="Máximo de recordatorios por día"><input type="number" min="1" className="input" value={rem.max_per_day} onChange={(e) => setR({ max_per_day: Number(e.target.value) })} /></Field>
        </div>
      </div>
      <ErrorNote>{error}</ErrorNote>
      <div className="flex justify-end"><Button onClick={save}><Save size={15} />Guardar opciones</Button></div>
    </section>
  );
}

/** Política de ingresos por compra sin orden de compra (recepción por escaneo, 1.5.0). */
function ReceptionPolicy() {
  const toast = useToast();
  const q = useQuery({ queryKey: ["settings"], queryFn: () => api<any>("/settings/") });
  const value = q.data?.reception_purchase_without_order ?? "permission";
  const change = async (policy: string) => {
    try { await api("/settings/", { method: "PUT", body: { reception_purchase_without_order: policy } }); q.refetch(); toast("ok", "Política de recepción guardada."); }
    catch (e) { toast("error", (e as Error).message); }
  };
  return (
    <div className="text-sm">
      <h3 className="mb-1 font-semibold">Recepción de compras</h3>
      <Field label="Ingreso con motivo «Compra» sin orden de compra" hint="Se aplica al confirmar la recepción; el uso queda en la auditoría.">
        <select className="input max-w-md" value={value} onChange={(e) => change(e.target.value)}><option value="permission">Solo usuarios con permiso «Recibir compras sin orden de compra»</option><option value="allow">Permitido para todos los que reciben</option><option value="deny">No permitido: la OC es obligatoria</option></select>
      </Field>
    </div>
  );
}
