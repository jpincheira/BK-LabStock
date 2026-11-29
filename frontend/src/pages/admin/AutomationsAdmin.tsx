/** Automatizaciones sin código: evento → condición → acciones (36.13). */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { FlaskConical, History, Pencil, Plus } from "lucide-react";
import { useState } from "react";
import { api, ApiError, fmtDateTime } from "../../api";
import { useCustomModules } from "../../custom/nav";
import { validate as validateFormula } from "../../formula";
import { useList, useOptions } from "../../hooks";
import { Button, DataTable, ErrorNote, Field, Modal, StateBadge, useToast } from "../../ui";

const ACTION_LABELS: Record<string, string> = {
  notify: "Notificar en el sistema", email: "Enviar correo", purchase_request: "Crear solicitud de compra", webhook: "Llamar a un webhook",
  create_task: "Crear tarea", set_status: "Cambiar estado (módulos)", set_field: "Asignar un campo",
};
const ENTITY_EVENTS = ["field_changed"];
const SCHEDULED = ["daily", "weekly", "stock_below", "expiring"];

function ActionEditor({ a, onChange, onRemove }: { a: any; onChange: (a: any) => void; onRemove: () => void }) {
  const set = (k: string, v: any) => onChange({ ...a, [k]: v });
  const reports = useQuery({ queryKey: ["report-list"], queryFn: () => api<any[]>("/reports/") });
  return (
    <div className="space-y-2 rounded-md border border-slate-200 p-2 dark:border-slate-700">
      <div className="flex items-center gap-2">
        <select className="input w-64" value={a.type} onChange={(e) => onChange({ type: e.target.value })} aria-label="Tipo de acción">{Object.entries(ACTION_LABELS).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select>
        <Button variant="ghost" onClick={onRemove} aria-label="Quitar acción">×</Button>
      </div>
      <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
        {["notify", "email", "create_task"].includes(a.type) && <Field label={a.type === "email" ? "Asunto" : "Título"} hint="Use {campo} para insertar valores, p. ej. {lot_number}."><input className="input" value={a.type === "email" ? a.subject ?? "" : a.title ?? ""} onChange={(e) => set(a.type === "email" ? "subject" : "title", e.target.value)} /></Field>}
        {["notify", "email", "create_task"].includes(a.type) && <Field label="Mensaje"><input className="input" value={a.message ?? ""} onChange={(e) => set("message", e.target.value)} /></Field>}
        {a.type === "notify" && <Field label="Severidad"><select className="input" value={a.severity ?? "info"} onChange={(e) => set("severity", e.target.value)}><option value="info">Informativa</option><option value="warning">Advertencia</option><option value="critical">Crítica</option></select></Field>}
        {["notify", "create_task"].includes(a.type) && <Field label="Enlace (opcional)" hint="Ruta del sistema, p. ej. /lotes"><input className="input" value={a.link ?? ""} onChange={(e) => set("link", e.target.value)} /></Field>}
        {a.type === "email" && <Field label="Adjuntar informe (opcional)"><select className="input" value={a.report ?? ""} onChange={(e) => set("report", e.target.value)}><option value="">— Ninguno —</option>{(reports.data ?? []).map((r) => <option key={r.code} value={r.code}>{r.title}</option>)}</select></Field>}
        {a.type === "purchase_request" && <Field label="Cantidad a solicitar" hint="Vacío: punto de reposición o stock mínimo."><input className="input" type="number" value={a.quantity ?? ""} onChange={(e) => set("quantity", e.target.value)} /></Field>}
        {a.type === "webhook" && <Field label="URL" hint="El host debe estar autorizado en la pestaña Integraciones."><input className="input" value={a.url ?? ""} onChange={(e) => set("url", e.target.value)} /></Field>}
        {a.type === "create_task" && <Field label="Asignar al rol (código)"><input className="input" value={a.role ?? ""} onChange={(e) => set("role", e.target.value)} placeholder="supervisor" /></Field>}
        {a.type === "create_task" && <Field label="Plazo (días)"><input className="input" type="number" value={a.due_days ?? ""} onChange={(e) => set("due_days", e.target.value)} /></Field>}
        {a.type === "set_status" && <Field label="Estado de destino (clave)"><input className="input" value={a.status ?? ""} onChange={(e) => set("status", e.target.value)} /></Field>}
        {a.type === "set_field" && <>
          <Field label="Campo personalizado (identificador)"><input className="input font-mono" value={a.field ?? ""} onChange={(e) => set("field", e.target.value)} /></Field>
          <Field label="Valor"><input className="input" value={a.value ?? ""} onChange={(e) => set("value", e.target.value)} /></Field>
          <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={!!a.formula} onChange={(e) => set("formula", e.target.checked)} />El valor es una fórmula</label>
        </>}
      </div>
    </div>
  );
}

const BLANK = { name: "", description: "", event: "lot_received", module: null, condition: "", params: {}, actions: [{ type: "notify", title: "" }], recipients: { roles: [] }, cooldown_hours: 24, is_active: true };

export default function AutomationsAdmin() {
  const qc = useQueryClient();
  const toast = useToast();
  const list = useList<any>("automations", { page_size: 100 });
  const meta = useQuery({ queryKey: ["automation-events"], queryFn: () => api<{ events: { code: string; label: string }[] }>("/automations/events/") });
  const roles = useOptions("roles");
  const modules = useCustomModules();
  const [edit, setEdit] = useState<any>(null);
  const [reason, setReason] = useState("");
  const [error, setError] = useState("");
  const [log, setLog] = useState<any>(null);
  const save = useMutation({
    mutationFn: () => api(edit.id ? `/automations/${edit.id}/` : "/automations/", { method: edit.id ? "PATCH" : "POST", body: { ...edit, reason } }),
    onSuccess: () => { toast("ok", "Automatización guardada."); qc.invalidateQueries({ queryKey: ["automations"] }); setEdit(null); },
    onError: (e) => setError(e instanceof ApiError ? e.message : "No fue posible guardar."),
  });
  const test = async (r: any) => { const out = await api(`/automations/${r.id}/test/`, { method: "POST", body: {} }); toast(out.status === "ok" ? "ok" : "warn", out.detail); };
  const showLog = async (r: any) => setLog({ rule: r, rows: await api(`/automations/${r.id}/executions/`) });
  const set = (k: string, v: any) => setEdit((s: any) => ({ ...s, [k]: v }));
  const setParam = (k: string, v: any) => setEdit((s: any) => ({ ...s, params: { ...s.params, [k]: v === "" ? undefined : v } }));
  const setRec = (k: string, v: any) => setEdit((s: any) => ({ ...s, recipients: { ...s.recipients, [k]: v } }));
  const condError = edit?.condition?.trim() ? validateFormula(edit.condition) : null;
  const events = meta.data?.events ?? [];
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="max-w-3xl text-sm text-slate-500">Reglas que reaccionan a lo que ocurre en el sistema. Cada regla tiene un período de no repetición por registro y queda registrada cada vez que se ejecuta. Use «Probar» para verificar la condición sin ejecutar acciones.</p>
        <Button onClick={() => { setError(""); setReason(""); setEdit({ ...BLANK }); }}><Plus size={15} />Nueva automatización</Button>
      </div>
      <DataTable rows={list.data?.results ?? []} loading={list.isLoading} rowKey={(r) => r.id} empty="Aún no hay automatizaciones." columns={[
        { header: "Nombre", cell: (r) => <span className="font-medium">{r.name}</span> },
        { header: "Cuándo", cell: (r) => r.event_label },
        { header: "Acciones", cell: (r) => r.actions.map((a: any) => ACTION_LABELS[a.type] ?? a.type).join(", ") },
        { header: "Última ejecución", cell: (r) => (r.last_run ? <span title={r.last_run.detail}>{fmtDateTime(r.last_run.at)} · {r.last_run.status === "ok" ? "correcta" : r.last_run.status === "skipped" ? "omitida" : "falló"}</span> : "—") },
        { header: "Estado", cell: (r) => <StateBadge state={r.is_active ? "active" : "inactive"} /> },
        { header: "", className: "text-right whitespace-nowrap", cell: (r) => <>
          <Button variant="ghost" onClick={() => test(r)} title="Probar"><FlaskConical size={14} /></Button>
          <Button variant="ghost" onClick={() => showLog(r)} title="Registro de ejecuciones"><History size={14} /></Button>
          <Button variant="ghost" onClick={() => { setError(""); setReason(""); setEdit(r); }} aria-label={`Editar ${r.name}`}><Pencil size={14} /></Button>
        </> },
      ]} />
      {edit && (
        <Modal title={edit.id ? `Automatización: ${edit.name}` : "Nueva automatización"} onClose={() => setEdit(null)} wide>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <Field label="Nombre" required><input className="input" value={edit.name} onChange={(e) => set("name", e.target.value)} /></Field>
            <Field label="Cuándo se ejecuta" required><select className="input" value={edit.event} onChange={(e) => set("event", e.target.value)}>{events.map((x) => <option key={x.code} value={x.code}>{x.label}</option>)}</select></Field>
            {["record_created", "record_status", "approved", "rejected"].includes(edit.event) && (
              <Field label="Módulo"><select className="input" value={edit.module ?? ""} onChange={(e) => set("module", e.target.value || null)}><option value="">Todos</option>{modules.map((m) => <option key={m.code} value={m.code}>{m.name}</option>)}</select></Field>
            )}
            {ENTITY_EVENTS.includes(edit.event) && <>
              <Field label="Entidad"><input className="input" value={edit.params.entity ?? ""} onChange={(e) => setParam("entity", e.target.value)} placeholder="product, lot…" /></Field>
              <Field label="Campo (identificador)"><input className="input font-mono" value={edit.params.field ?? ""} onChange={(e) => setParam("field", e.target.value)} /></Field>
            </>}
            {SCHEDULED.includes(edit.event) && <Field label="Hora mínima de ejecución (0–23)"><input className="input" type="number" min={0} max={23} value={edit.params.hour ?? 7} onChange={(e) => setParam("hour", Number(e.target.value))} /></Field>}
            {edit.event === "weekly" && <Field label="Día"><select className="input" value={edit.params.weekday ?? 0} onChange={(e) => setParam("weekday", Number(e.target.value))}>{["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"].map((d, i) => <option key={d} value={i}>{d}</option>)}</select></Field>}
            {edit.event === "stock_below" && <Field label="Umbral" hint="Vacío: punto de reposición o stock mínimo de cada producto."><input className="input" type="number" value={edit.params.threshold ?? ""} onChange={(e) => setParam("threshold", e.target.value)} /></Field>}
            {edit.event === "expiring" && <Field label="Días de anticipación"><input className="input" type="number" value={edit.params.days ?? 30} onChange={(e) => setParam("days", Number(e.target.value))} /></Field>}
            <Field label="Condición (opcional)" hint="Ej.: temperatura > 8 · categoria.name = 'Reactivos' · cantidad >= 10" className="sm:col-span-2">
              <input className="input font-mono" value={edit.condition} onChange={(e) => set("condition", e.target.value)} />
              {condError && <span className="mt-1 block text-xs text-red-600">{condError}</span>}
            </Field>
            <div className="space-y-2 sm:col-span-2">
              <span className="block text-sm font-medium">Acciones</span>
              {edit.actions.map((a: any, i: number) => <ActionEditor key={i} a={a} onChange={(na) => set("actions", edit.actions.map((x: any, j: number) => (j === i ? na : x)))} onRemove={() => set("actions", edit.actions.filter((_: any, j: number) => j !== i))} />)}
              <Button variant="secondary" onClick={() => set("actions", [...edit.actions, { type: "notify" }])}><Plus size={14} />Agregar acción</Button>
            </div>
            <fieldset className="space-y-2 sm:col-span-2">
              <legend className="text-sm font-medium">Destinatarios (notificaciones y correos)</legend>
              <div className="flex flex-wrap gap-x-4 gap-y-1 text-sm">
                {roles.map((r: any) => <label key={r.code} className="flex items-center gap-1.5"><input type="checkbox" checked={(edit.recipients.roles ?? []).includes(r.code)} onChange={(e) => setRec("roles", e.target.checked ? [...(edit.recipients.roles ?? []), r.code] : (edit.recipients.roles ?? []).filter((c: string) => c !== r.code))} />{r.name}</label>)}
              </div>
              <div className="flex flex-wrap gap-4 text-sm">
                <label className="flex items-center gap-1.5"><input type="checkbox" checked={!!edit.recipients.section_responsibles} onChange={(e) => setRec("section_responsibles", e.target.checked)} />Responsables de la sección</label>
                <label className="flex items-center gap-1.5"><input type="checkbox" checked={!!edit.recipients.creator} onChange={(e) => setRec("creator", e.target.checked)} />Quien registró</label>
              </div>
              <input className="input" placeholder="Correos adicionales separados por coma" value={edit.recipients.emails ?? ""} onChange={(e) => setRec("emails", e.target.value)} />
            </fieldset>
            <Field label="No repetir para el mismo registro antes de (horas)"><input className="input" type="number" min={0} value={edit.cooldown_hours} onChange={(e) => set("cooldown_hours", Number(e.target.value))} /></Field>
            <label className="flex items-center gap-2 self-end py-2 text-sm"><input type="checkbox" checked={edit.is_active} onChange={(e) => set("is_active", e.target.checked)} />Activa</label>
            <Field label="Motivo del cambio" className="sm:col-span-2"><input className="input" value={reason} onChange={(e) => setReason(e.target.value)} /></Field>
          </div>
          <ErrorNote>{error}</ErrorNote>
          <div className="mt-4 flex justify-end gap-2"><Button variant="secondary" onClick={() => setEdit(null)}>Cancelar</Button><Button onClick={() => save.mutate()} disabled={!edit.name || !!condError || save.isPending}>Guardar</Button></div>
        </Modal>
      )}
      {log && (
        <Modal title={`Ejecuciones: ${log.rule.name}`} onClose={() => setLog(null)} wide>
          <DataTable rows={log.rows} rowKey={(r: any) => r.id} empty="Sin ejecuciones." columns={[
            { header: "Fecha", cell: (r: any) => fmtDateTime(r.created_at) },
            { header: "Registro", cell: (r: any) => r.object || "—" },
            { header: "Resultado", cell: (r: any) => <StateBadge state={r.status === "ok" ? "approved" : r.status === "skipped" ? "inactive" : "rejected"} label={r.status === "ok" ? "Correcta" : r.status === "skipped" ? "Omitida" : "Falló"} /> },
            { header: "Detalle", cell: (r: any) => r.detail },
          ]} />
        </Modal>
      )}
    </div>
  );
}
