import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Check, Plus, RotateCcw } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { api, ApiError, fmtDate, fmtDateTime } from "../api";
import { useAuth } from "../auth";
import { useFilters, useList, useOptions } from "../hooks";
import { Button, DataTable, ErrorNote, Field, Modal, PageHeader, Pagination, StateBadge, useToast } from "../ui";

export default function Tasks() {
  const { me } = useAuth();
  const toast = useToast();
  const qc = useQueryClient();
  const [filters, setFilters] = useFilters("tasks", { status: "open", mine: "1", page: "1" });
  const list = useList<any>("tasks", filters);
  const users = useOptions("users", {}, !!me?.permissions.includes("users.view"));
  const roles = useOptions("roles", {}, !!me?.permissions.includes("users.view"));
  const [edit, setEdit] = useState<any>(null);
  const [error, setError] = useState("");
  const act = async (t: any, action: string) => { await api(`/tasks/${t.id}/${action}/`, { method: "POST" }); qc.invalidateQueries({ queryKey: ["tasks"] }); toast("ok", action === "complete" ? "Tarea completada." : "Tarea reabierta."); };
  const save = useMutation({
    mutationFn: () => api("/tasks/", { method: "POST", body: { ...edit, assignee: edit.assignee || null, role: edit.role || null, due_date: edit.due_date || null } }),
    onSuccess: () => { setEdit(null); qc.invalidateQueries({ queryKey: ["tasks"] }); },
    onError: (e) => setError(e instanceof ApiError ? e.message : "No fue posible guardar."),
  });
  const today = new Date().toISOString().slice(0, 10);
  return (
    <div>
      <PageHeader title="Tareas" subtitle="Pendientes asignados a usted o a su rol, creados por automatizaciones, flujos o por otros usuarios.">
        <Button onClick={() => { setError(""); setEdit({ title: "", detail: "", assignee: "", role: "", due_date: "" }); }}><Plus size={16} />Nueva tarea</Button>
      </PageHeader>
      <div className="mb-3 flex flex-wrap gap-2">
        <select className="input w-auto" value={filters.status} onChange={(e) => setFilters({ status: e.target.value })} aria-label="Estado"><option value="open">Pendientes</option><option value="done">Completadas</option><option value="">Todas</option></select>
        {me?.permissions.includes("custom.manage") && <select className="input w-auto" value={filters.mine} onChange={(e) => setFilters({ mine: e.target.value })} aria-label="Alcance"><option value="1">Mis tareas</option><option value="">Todas las tareas</option></select>}
      </div>
      <DataTable rows={list.data?.results ?? []} loading={list.isLoading} rowKey={(r) => r.id} empty="No hay tareas." columns={[
        { header: "Tarea", cell: (t) => <div><div className="font-medium">{t.link ? <Link className="text-primary hover:underline" to={t.link}>{t.title}</Link> : t.title}</div>{t.detail && <div className="text-xs text-slate-500">{t.detail}</div>}</div> },
        { header: "Asignada a", cell: (t) => t.assignee_name ?? t.role_name ?? "Todos" },
        { header: "Vence", cell: (t) => (t.due_date ? <span className={!t.done_at && t.due_date < today ? "font-medium text-red-700" : ""}>{fmtDate(t.due_date)}</span> : "—") },
        { header: "Origen", cell: (t) => <span className="text-xs text-slate-500">{t.source}</span> },
        { header: "Estado", cell: (t) => (t.done_at ? <span title={`${fmtDateTime(t.done_at)} · ${t.done_by_name}`}><StateBadge state="approved" label="Completada" /></span> : <StateBadge state="pending" label="Pendiente" />) },
        { header: "", className: "text-right", cell: (t) => (t.done_at ? <Button variant="ghost" onClick={() => act(t, "reopen")} title="Reabrir"><RotateCcw size={14} /></Button> : <Button variant="ghost" onClick={() => act(t, "complete")} title="Marcar como completada"><Check size={15} /></Button>) },
      ]} />
      <Pagination page={Number(filters.page)} count={list.data?.count ?? 0} onPage={(p) => setFilters({ page: String(p) })} />
      {edit && (
        <Modal title="Nueva tarea" onClose={() => setEdit(null)}>
          <div className="space-y-3">
            <Field label="Título" required><input className="input" value={edit.title} onChange={(e) => setEdit({ ...edit, title: e.target.value })} /></Field>
            <Field label="Detalle"><textarea className="input" rows={2} value={edit.detail} onChange={(e) => setEdit({ ...edit, detail: e.target.value })} /></Field>
            {users.length > 0 && <Field label="Asignar a"><select className="input" value={edit.assignee} onChange={(e) => setEdit({ ...edit, assignee: e.target.value })}><option value="">— Nadie en particular —</option>{users.map((u: any) => <option key={u.id} value={u.id}>{u.username}</option>)}</select></Field>}
            {roles.length > 0 && <Field label="o al rol"><select className="input" value={edit.role} onChange={(e) => setEdit({ ...edit, role: e.target.value })}><option value="">—</option>{roles.map((r: any) => <option key={r.code} value={r.code}>{r.name}</option>)}</select></Field>}
            {!users.length && <p className="text-xs text-slate-500">La tarea quedará asignada a usted.</p>}
            <Field label="Vence"><input className="input" type="date" value={edit.due_date} onChange={(e) => setEdit({ ...edit, due_date: e.target.value })} /></Field>
            <ErrorNote>{error}</ErrorNote>
            <div className="flex justify-end gap-2"><Button variant="secondary" onClick={() => setEdit(null)}>Cancelar</Button><Button onClick={() => save.mutate()} disabled={!edit.title.trim()}>Guardar</Button></div>
          </div>
        </Modal>
      )}
    </div>
  );
}
