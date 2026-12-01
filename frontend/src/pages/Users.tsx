import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Pencil, Plus } from "lucide-react";
import { useState } from "react";
import { api, fmtDateTime } from "../api";
import { useAuth } from "../auth";
import { ACTIVE_FIELD, activeFilter, CrudPage } from "../components/CrudPage";
import { useList } from "../hooks";
import { ActiveBadge, Button, ErrorNote, Field, Modal, PageHeader, useToast } from "../ui";

function Roles() {
  const { can } = useAuth();
  const qc = useQueryClient();
  const toast = useToast();
  const roles = useList<any>("roles");
  const catalog = useQuery({ queryKey: ["permissions"], queryFn: () => api<any[]>("/permissions/") });
  const [edit, setEdit] = useState<any>(null);
  const [error, setError] = useState("");
  const manage = can("users.manage");
  const toggle = (code: string) => setEdit((r: any) => ({ ...r, permissions: r.permissions.includes(code) ? r.permissions.filter((c: string) => c !== code) : [...r.permissions, code] }));
  const save = async () => {
    try {
      const body = { name: edit.name, description: edit.description, permissions: edit.permissions, is_active: edit.is_active, ...(edit.id ? {} : { code: edit.code }) };
      await api(edit.id ? `/roles/${edit.id}/` : "/roles/", { method: edit.id ? "PATCH" : "POST", body });
      toast("ok", "Rol guardado."); setEdit(null); qc.invalidateQueries({ queryKey: ["roles"] });
    } catch (e) { setError((e as Error).message); }
  };
  const locked = edit?.code === "superadmin" && !!edit?.id;
  return (
    <section>
      <PageHeader title="Roles y matriz de permisos" subtitle="Cada permiso se valida también en el servidor.">
        {manage && <Button onClick={() => { setError(""); setEdit({ code: "", name: "", description: "", permissions: [], is_active: true }); }}><Plus size={16} />Nuevo rol</Button>}
      </PageHeader>
      <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
        {(roles.data?.results ?? []).map((r: any) => (
          <div key={r.id} className="card p-4">
            <div className="flex items-start justify-between gap-2">
              <div><div className="font-medium">{r.name}</div><div className="text-xs text-slate-500">{r.description}</div></div>
              {manage && <button aria-label={`Editar rol ${r.name}`} onClick={() => { setError(""); setEdit(r); }} className="rounded p-1.5 text-slate-500 hover:bg-slate-100 dark:hover:bg-slate-800"><Pencil size={15} /></button>}
            </div>
            <div className="mt-2 flex items-center gap-2 text-xs text-slate-500"><ActiveBadge active={r.is_active} />{r.permissions.length} permisos · {r.user_count} usuario(s){r.is_system && " · predeterminado"}</div>
          </div>
        ))}
      </div>
      {edit && (
        <Modal title={edit.id ? `Rol: ${edit.name}` : "Nuevo rol"} onClose={() => setEdit(null)} wide>
          <div className="space-y-4">
            <div className="grid gap-3 sm:grid-cols-2">
              {!edit.id && <Field label="Código" required hint="Minúsculas, sin espacios."><input className="input" value={edit.code} onChange={(e) => setEdit({ ...edit, code: e.target.value })} /></Field>}
              <Field label="Nombre" required><input className="input" value={edit.name} onChange={(e) => setEdit({ ...edit, name: e.target.value })} /></Field>
              <Field label="Descripción" className="sm:col-span-2"><input className="input" value={edit.description} onChange={(e) => setEdit({ ...edit, description: e.target.value })} /></Field>
            </div>
            {locked && <p className="text-sm text-slate-500">El rol Superadministrador está protegido: siempre conserva todos los permisos.</p>}
            <div className="grid gap-4 sm:grid-cols-2">
              {(catalog.data ?? []).map((g) => (
                <fieldset key={g.group} disabled={locked}>
                  <legend className="mb-1 text-xs font-semibold uppercase tracking-wide text-slate-500">{g.group}</legend>
                  {g.permissions.map((p: any) => (
                    <label key={p.code} className="flex items-center gap-2 py-0.5 text-sm"><input type="checkbox" checked={edit.permissions.includes(p.code)} onChange={() => toggle(p.code)} />{p.label}</label>
                  ))}
                </fieldset>
              ))}
            </div>
            <ErrorNote>{error}</ErrorNote>
            <div className="flex justify-end gap-2"><Button variant="secondary" onClick={() => setEdit(null)}>Cancelar</Button><Button onClick={save} disabled={!edit.name || (!edit.id && !edit.code)}>Guardar</Button></div>
          </div>
        </Modal>
      )}
    </section>
  );
}

function PermPicker({ value, onChange }: { value: string[]; onChange: (v: string[]) => void }) {
  const catalog = useQuery({ queryKey: ["permissions"], queryFn: () => api<any[]>("/permissions/") });
  const [open, setOpen] = useState(false);
  const labels = Object.fromEntries((catalog.data ?? []).flatMap((g) => g.permissions.map((p: any) => [p.code, p.label])));
  return (
    <div className="text-sm">
      <div className="flex flex-wrap gap-1">
        {value.map((c) => <span key={c} className="rounded bg-slate-100 px-2 py-0.5 text-xs dark:bg-slate-800">{labels[c] ?? c} <button type="button" aria-label={`Quitar ${c}`} onClick={() => onChange(value.filter((x) => x !== c))}>×</button></span>)}
        {!value.length && <span className="text-slate-500">Ninguno.</span>}
        <button type="button" className="text-xs text-primary hover:underline" onClick={() => setOpen(!open)}>{open ? "Cerrar" : "Elegir…"}</button>
      </div>
      {open && (
        <div className="mt-2 grid max-h-56 grid-cols-1 gap-x-4 overflow-y-auto rounded-md border border-slate-300 p-2 sm:grid-cols-2 dark:border-slate-700">
          {(catalog.data ?? []).map((g) => (
            <fieldset key={g.group}><legend className="text-xs font-semibold text-slate-500">{g.group}</legend>
              {g.permissions.map((p: any) => <label key={p.code} className="flex items-center gap-2 py-0.5"><input type="checkbox" checked={value.includes(p.code)} onChange={(e) => onChange(e.target.checked ? [...value, p.code] : value.filter((x) => x !== p.code))} />{p.label}</label>)}
            </fieldset>
          ))}
        </div>
      )}
    </div>
  );
}

function TwoFactorCell({ user }: { user: any }) {
  const { can } = useAuth();
  const qc = useQueryClient();
  const toast = useToast();
  const [confirm, setConfirm] = useState(false);
  if (!user.totp_enabled) return <span className="text-slate-400">No</span>;
  const reset = async () => {
    try { await api(`/users/${user.id}/reset-2fa/`, { method: "POST" }); toast("ok", `Se restableció la verificación en dos pasos de ${user.username}.`); qc.invalidateQueries({ queryKey: ["users"] }); }
    catch (e) { toast("error", (e as Error).message); }
    setConfirm(false);
  };
  return (
    <span className="flex items-center gap-2">Sí
      {can("users.manage") && (confirm
        ? <><Button variant="danger" className="px-2 py-0.5 text-xs" onClick={reset}>Confirmar</Button><button className="text-xs text-slate-500 hover:underline" onClick={() => setConfirm(false)}>No</button></>
        : <button className="text-xs text-primary hover:underline" title="Para quien perdió su teléfono y sus códigos de recuperación" onClick={() => setConfirm(true)}>Restablecer</button>)}
    </span>
  );
}

export default function UsersPage() {
  return (
    <div className="space-y-10">
      <CrudPage<any> title="Usuarios" subtitle="Los usuarios se desactivan, nunca se eliminan, para conservar su historial." resource="users" managePerm="users.manage" filterKey="users" customEntity="user" newLabel="Nuevo usuario" extraFilters={activeFilter} wide
        columns={[
          { header: "Usuario", cell: (r) => <span className="font-medium">{r.username}</span> },
          { header: "Nombre", cell: (r) => `${r.first_name} ${r.last_name}`.trim() || "—" },
          { header: "Roles", cell: (r) => (r.is_superuser ? "Superadministrador" : r.role_names.join(", ") || "—") },
          { header: "Secciones", cell: (r) => (r.is_superuser || r.all_sections ? "Todas" : `${r.sections.length}`) },
          { header: "Último acceso", cell: (r) => fmtDateTime(r.last_login) },
          { header: "2 pasos", cell: (r) => <TwoFactorCell user={r} /> },
          { header: "Estado", cell: (r) => <ActiveBadge active={r.is_active} /> },
        ]}
        fields={[
          { name: "username", label: "Nombre de usuario", required: true },
          { name: "email", label: "Correo electrónico", type: "email" },
          { name: "first_name", label: "Nombre" },
          { name: "last_name", label: "Apellido" },
          { name: "password", label: "Contraseña", type: "password", hint: "Al editar, déjela vacía para no cambiarla. Mínimo 10 caracteres." },
          { name: "default_section", label: "Sección predeterminada", type: "select", resource: "sections" },
          { name: "roles", label: "Roles", type: "multiselect", resource: "roles" },
          { name: "sections", label: "Secciones a las que accede", type: "multiselect", resource: "sections" },
          { name: "all_sections", label: "Acceso a todas las secciones", type: "checkbox" },
          { name: "email_alerts", label: "Alertas por correo", type: "select", default: "off", options: [{ value: "off", label: "No enviar" }, { value: "immediate", label: "Inmediatas" }, { value: "daily", label: "Resumen diario" }], hint: "El usuario también puede cambiarlo en Seguridad de la cuenta." },
          { name: "email_weekly_summary", label: "Resumen semanal de consumo por correo", type: "checkbox" },
          { name: "extra_permissions", label: "Permisos adicionales a los de sus roles", type: "custom", default: [], group: "Ajustes individuales de permisos", render: (v, set) => <PermPicker value={v ?? []} onChange={set} /> },
          { name: "revoked_permissions", label: "Permisos revocados aunque sus roles los otorguen", type: "custom", default: [], group: "Ajustes individuales de permisos", render: (v, set) => <PermPicker value={v ?? []} onChange={set} /> },
          ACTIVE_FIELD,
        ]} />
      <Roles />
    </div>
  );
}
