/** Módulos personalizados sin programación: datos, numeración, estados y transiciones (36.7–36.9). */
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Pencil, Plus } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { api, ApiError } from "../../api";
import { CustomModule, MODULE_ICONS, Status, Transition, useCustomModules } from "../../custom/nav";
import { Button, DataTable, ErrorNote, Field, Modal, useToast } from "../../ui";

const COLORS = ["blue", "green", "amber", "red", "slate", "violet"];
const KINDS = [{ v: "", l: "Normal" }, { v: "pending", l: "Pendiente de aprobación" }, { v: "approved", l: "Aprobado" }, { v: "rejected", l: "Rechazado" }];

function StatusesEditor({ value, onChange }: { value: Status[]; onChange: (v: Status[]) => void }) {
  const upd = (i: number, patch: Partial<Status>) => onChange(value.map((s, j) => (j === i ? { ...s, ...patch } : patch.initial ? { ...s, initial: false } : s)));
  return (
    <div className="space-y-1">
      <span className="block text-sm font-medium">Estados</span>
      {value.map((s, i) => (
        <div key={i} className="flex flex-wrap items-center gap-2">
          <input className="input w-40" placeholder="Nombre" value={s.label} aria-label="Nombre del estado" onChange={(e) => upd(i, { label: e.target.value, key: s.key || e.target.value.toLowerCase().normalize("NFD").replace(/[^a-z0-9]+/g, "_") })} />
          <input className="input w-32 font-mono" placeholder="clave" value={s.key} aria-label="Clave" onChange={(e) => upd(i, { key: e.target.value })} />
          <select className="input w-28" value={s.color ?? "slate"} aria-label="Color" onChange={(e) => upd(i, { color: e.target.value })}>{COLORS.map((c) => <option key={c}>{c}</option>)}</select>
          <select className="input w-52" value={s.kind ?? ""} aria-label="Significado" onChange={(e) => upd(i, { kind: e.target.value })}>{KINDS.map((k) => <option key={k.v} value={k.v}>{k.l}</option>)}</select>
          <label className="flex items-center gap-1 text-xs"><input type="radio" checked={!!s.initial} onChange={() => upd(i, { initial: true })} />Inicial</label>
          <label className="flex items-center gap-1 text-xs"><input type="checkbox" checked={!!s.final} onChange={(e) => upd(i, { final: e.target.checked })} />Final</label>
          <Button variant="ghost" onClick={() => onChange(value.filter((_, j) => j !== i))} aria-label="Quitar estado">×</Button>
        </div>
      ))}
      <Button variant="secondary" onClick={() => onChange([...value, { key: "", label: "", color: "slate", initial: !value.length }])}><Plus size={14} />Agregar estado</Button>
    </div>
  );
}

function TransitionsEditor({ value, statuses, onChange }: { value: Transition[]; statuses: Status[]; onChange: (v: Transition[]) => void }) {
  const upd = (i: number, patch: Partial<Transition>) => onChange(value.map((t, j) => (j === i ? { ...t, ...patch } : t)));
  const opts = statuses.filter((s) => s.key);
  return (
    <div className="space-y-1">
      <span className="block text-sm font-medium">Transiciones (flujo de trabajo)</span>
      {value.map((t, i) => (
        <div key={i} className="flex flex-wrap items-center gap-2 rounded-md border border-slate-200 p-2 dark:border-slate-700">
          <select className="input w-36" value={t.from} aria-label="Desde" onChange={(e) => upd(i, { from: e.target.value })}><option value="*">Cualquier estado</option>{opts.map((s) => <option key={s.key} value={s.key}>{s.label}</option>)}</select>
          <span>→</span>
          <select className="input w-36" value={t.to} aria-label="Hacia" onChange={(e) => upd(i, { to: e.target.value })}><option value="">—</option>{opts.map((s) => <option key={s.key} value={s.key}>{s.label}</option>)}</select>
          <input className="input w-36" placeholder="Botón (p. ej. Aprobar)" value={t.label ?? ""} aria-label="Texto del botón" onChange={(e) => upd(i, { label: e.target.value })} />
          <select className="input w-44" value={t.perm ?? "manage"} aria-label="Quién puede" onChange={(e) => upd(i, { perm: e.target.value })}>
            <option value="view">Quien ve el módulo</option><option value="manage">Quien edita registros</option><option value="approve">Quien aprueba</option>
          </select>
          <select className="input w-44" value={t.notify ?? ""} aria-label="Notificar a" onChange={(e) => upd(i, { notify: e.target.value })}>
            <option value="">Sin notificación</option><option value="creator">Notificar al creador</option><option value="managers">Notificar a editores</option><option value="approvers">Notificar a aprobadores</option>
          </select>
          <label className="flex items-center gap-1 text-xs"><input type="checkbox" checked={!!t.require_comment} onChange={(e) => upd(i, { require_comment: e.target.checked })} />Exige comentario</label>
          <input className="input flex-1 font-mono" placeholder="Condición opcional, p. ej. resultado = 'conforme'" value={t.condition ?? ""} aria-label="Condición" onChange={(e) => upd(i, { condition: e.target.value })} />
          <Button variant="ghost" onClick={() => onChange(value.filter((_, j) => j !== i))} aria-label="Quitar transición">×</Button>
        </div>
      ))}
      <Button variant="secondary" onClick={() => onChange([...value, { from: opts[0]?.key ?? "*", to: "", perm: "manage" }])}><Plus size={14} />Agregar transición</Button>
    </div>
  );
}

const BLANK: Partial<CustomModule> = { code: "", name: "", description: "", icon: "Boxes", menu_position: 100, number_prefix: "REG", section_scoped: true, statuses: [], transitions: [], is_active: true };

export default function ModulesAdmin({ onFields }: { onFields: (entity: string) => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const modules = useCustomModules();
  const [edit, setEdit] = useState<Partial<CustomModule> | null>(null);
  const [reason, setReason] = useState("");
  const [error, setError] = useState("");
  const save = useMutation({
    mutationFn: () => api(edit!.id ? `/custom-modules/${edit!.code}/` : "/custom-modules/", { method: edit!.id ? "PATCH" : "POST", body: { ...edit, reason } }),
    onSuccess: () => { toast("ok", "Módulo guardado."); qc.invalidateQueries({ queryKey: ["custom-modules"] }); qc.invalidateQueries({ queryKey: ["permissions"] }); setEdit(null); },
    onError: (e) => setError(e instanceof ApiError ? e.message : "No fue posible guardar."),
  });
  const archive = async (m: CustomModule) => {
    const r = await api(`/custom-modules/${m.code}/`, { method: "DELETE" });
    toast("ok", r?.archived ? "Módulo archivado; sus registros se conservan." : "Módulo eliminado.");
    qc.invalidateQueries({ queryKey: ["custom-modules"] });
  };
  const set = (k: keyof CustomModule, v: any) => setEdit((s) => ({ ...s, [k]: v }));
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="max-w-3xl text-sm text-slate-500">Cree registros propios del laboratorio (mantenciones de equipos, controles de temperatura, no conformidades…) sin programar. Defina sus campos, sus estados y quién puede cambiarlos; luego asigne los permisos «Módulos personalizados» a los roles en Usuarios y permisos.</p>
        <Button onClick={() => { setError(""); setReason(""); setEdit({ ...BLANK }); }}><Plus size={15} />Nuevo módulo</Button>
      </div>
      <DataTable rows={modules} rowKey={(m) => m.id} empty="Aún no hay módulos personalizados." columns={[
        { header: "Módulo", cell: (m) => <Link className="font-medium text-primary hover:underline" to={`/m/${m.code}`}>{m.name}</Link> },
        { header: "Código", cell: (m) => <code className="text-xs">{m.code}</code> },
        { header: "Estados", cell: (m) => m.statuses.map((s) => s.label).join(" → ") },
        { header: "Registros", className: "text-right", cell: (m) => m.record_count },
        { header: "", className: "text-right whitespace-nowrap", cell: (m) => <>
          <Button variant="ghost" onClick={() => onFields(`mod:${m.code}`)}>Campos</Button>
          <Button variant="ghost" onClick={() => { setError(""); setReason(""); setEdit(m); }} aria-label={`Editar ${m.name}`}><Pencil size={14} /></Button>
          <Button variant="ghost" onClick={() => archive(m)}>Archivar</Button>
        </> },
      ]} />
      {edit && (
        <Modal title={edit.id ? `Módulo: ${edit.name}` : "Nuevo módulo"} onClose={() => setEdit(null)} wide>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
            <Field label="Nombre" required><input className="input" value={edit.name} onChange={(e) => setEdit((s) => ({ ...s, name: e.target.value, code: s!.id ? s!.code : e.target.value.toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, "").replace(/[^a-z0-9]+/g, "_").replace(/^_|_$/g, "").slice(0, 40) }))} /></Field>
            <Field label="Código" hint="Se usa en la dirección y en los permisos."><input className="input font-mono" value={edit.code} onChange={(e) => set("code", e.target.value)} /></Field>
            <Field label="Prefijo de numeración"><input className="input" value={edit.number_prefix} onChange={(e) => set("number_prefix", e.target.value)} /></Field>
            <Field label="Descripción" className="sm:col-span-2"><input className="input" value={edit.description} onChange={(e) => set("description", e.target.value)} /></Field>
            <Field label="Ícono"><select className="input" value={edit.icon} onChange={(e) => set("icon", e.target.value)}>{Object.keys(MODULE_ICONS).map((i) => <option key={i}>{i}</option>)}</select></Field>
            <Field label="Posición en el menú"><input className="input" type="number" value={edit.menu_position} onChange={(e) => set("menu_position", Number(e.target.value))} /></Field>
            <label className="flex items-center gap-2 self-end py-2 text-sm"><input type="checkbox" checked={!!edit.section_scoped} onChange={(e) => set("section_scoped", e.target.checked)} />Registros por sección</label>
            <label className="flex items-center gap-2 self-end py-2 text-sm"><input type="checkbox" checked={!!edit.is_active} onChange={(e) => set("is_active", e.target.checked)} />Activo</label>
            <div className="sm:col-span-3"><StatusesEditor value={edit.statuses ?? []} onChange={(v) => set("statuses", v)} /></div>
            <div className="sm:col-span-3"><TransitionsEditor value={edit.transitions ?? []} statuses={edit.statuses ?? []} onChange={(v) => set("transitions", v)} /></div>
            <Field label="Motivo del cambio" className="sm:col-span-3"><input className="input" value={reason} onChange={(e) => setReason(e.target.value)} /></Field>
          </div>
          {!edit.id && <p className="mt-2 text-xs text-slate-500">Si no define estados se crean «Abierto» y «Cerrado». Después de guardar, agregue los campos del módulo con el botón «Campos».</p>}
          <ErrorNote>{error}</ErrorNote>
          <div className="mt-4 flex justify-end gap-2"><Button variant="secondary" onClick={() => setEdit(null)}>Cancelar</Button><Button onClick={() => save.mutate()} disabled={!edit.name || !edit.code || save.isPending}>Guardar</Button></div>
        </Modal>
      )}
    </div>
  );
}
