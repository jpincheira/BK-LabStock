/** Registros de un módulo personalizado: listado, formulario, flujo de estados e historial. */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Pencil, Plus, Search } from "lucide-react";
import { useEffect, useState } from "react";
import { useParams, useSearchParams } from "react-router-dom";
import { api, ApiError, fmtDateTime } from "../api";
import { CustomFieldsForm, CustomFilters, CustomValues, displayValue, filterKeysFor, useCustomFields } from "../custom";
import { useCustomModules } from "../custom/nav";
import { ColumnChooser, SavedViews, useColumnPrefs } from "../custom/views";
import { useFilters, useList, useOptions } from "../hooks";
import { Button, Column, DataTable, ErrorNote, Field, Modal, PageHeader, Pagination, useToast } from "../ui";

const COLOR: Record<string, string> = {
  blue: "bg-blue-100 text-blue-800 dark:bg-blue-950 dark:text-blue-300", green: "bg-green-100 text-green-800 dark:bg-green-950 dark:text-green-300",
  amber: "bg-amber-100 text-amber-800 dark:bg-amber-950 dark:text-amber-300", red: "bg-red-100 text-red-800 dark:bg-red-950 dark:text-red-300",
  violet: "bg-violet-100 text-violet-800 dark:bg-violet-950 dark:text-violet-300", slate: "bg-slate-200 text-slate-700 dark:bg-slate-800 dark:text-slate-300",
};

export default function ModuleRecords() {
  const { code = "" } = useParams();
  const [sp, setSp] = useSearchParams();
  const qc = useQueryClient();
  const toast = useToast();
  const modules = useCustomModules();
  const m = modules.find((x) => x.code === code);
  const entity = `mod:${code}`;
  const defs = useCustomFields(entity);
  const sections = useOptions("sections");
  const [filters, setFilters] = useFilters(`mod-${code}`, { search: "", status: "", section: "", page: "1", ...filterKeysFor(defs) });
  const list = useList<any>("custom-records", { ...filters, module: code }, !!m);
  const [edit, setEdit] = useState<any>(null);
  const [error, setError] = useState("");
  const [comment, setComment] = useState("");
  const openId = sp.get("id");
  const detail = useQuery({ queryKey: ["custom-record", openId], queryFn: () => api(`/custom-records/${openId}/`), enabled: !!openId });
  useEffect(() => { if (detail.data) { setEdit(detail.data); setError(""); } }, [detail.data]);
  const save = useMutation({
    mutationFn: () => api(edit.id ? `/custom-records/${edit.id}/` : `/custom-records/?module=${code}`, { method: edit.id ? "PATCH" : "POST", body: { section: edit.section || null, data: edit.data } }),
    onSuccess: (r: any) => { toast("ok", `Registro ${r.number} guardado.`); qc.invalidateQueries({ queryKey: ["custom-records"] }); close(); },
    onError: (e) => setError(e instanceof ApiError ? e.message : "No fue posible guardar."),
  });
  const transition = async (to: string) => {
    setError("");
    try {
      const r = await api(`/custom-records/${edit.id}/transition/`, { method: "POST", body: { to, comment } });
      setEdit(r); setComment(""); toast("ok", `Estado: ${r.status_label}.`); qc.invalidateQueries({ queryKey: ["custom-records"] });
    } catch (e) { setError((e as Error).message); }
  };
  const close = () => { setEdit(null); if (openId) { sp.delete("id"); setSp(sp, { replace: true }); } };
  const statusBadge = (r: any) => {
    const s = m?.statuses.find((x) => x.key === r.status);
    return <span className={`rounded-full px-2 py-0.5 text-xs font-medium ${COLOR[s?.color ?? "slate"] ?? COLOR.slate}`}>{r.status_label}</span>;
  };
  const columns: Column<any>[] = [
    { header: "Número", cell: (r) => <button className="font-medium text-primary hover:underline" onClick={() => { setSp({ id: String(r.id) }); }}>{r.number}</button> },
    { header: "Estado", cell: statusBadge },
    ...(m?.section_scoped ? [{ header: "Sección", cell: (r: any) => r.section_name ?? "—" }] : []),
    ...defs.filter((d) => d.show_in_list && !d.hidden).map((d) => ({ header: d.label, cell: (r: any) => displayValue(d, r.data?.[d.key]) || "—" })),
    { header: "Creado", cell: (r) => `${fmtDateTime(r.created_at)} · ${r.created_by_name}` },
  ];
  const prefs = useColumnPrefs(`mod-${code}`, columns);
  if (!modules.length) return <p className="text-slate-500">Cargando…</p>;
  if (!m) return <p className="text-slate-500">El módulo no existe o no tiene permiso para verlo.</p>;
  const cols: Column<any>[] = m.can.manage ? [...prefs.visible, { header: "", className: "w-10 text-right", cell: (r) => <button aria-label="Editar" className="rounded p-1.5 text-slate-500 hover:text-primary" onClick={() => setSp({ id: String(r.id) })}><Pencil size={15} /></button> }] : prefs.visible;
  return (
    <div>
      <PageHeader title={m.name} subtitle={m.description}>
        <SavedViews page={`mod-${code}`} filters={filters} apply={(f) => setFilters({ ...Object.fromEntries(Object.keys(filters).map((k) => [k, ""])), ...f } as any)} hidden={prefs.hidden} setHidden={prefs.setHidden} />
        <ColumnChooser columns={columns} hidden={prefs.hidden} setHidden={prefs.setHidden} />
        {m.can.manage && <Button onClick={() => { setError(""); setEdit({ section: m.section_scoped ? sections[0]?.id ?? "" : null, data: {} }); }}><Plus size={16} />Nuevo registro</Button>}
      </PageHeader>
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <div className="relative w-full max-w-xs">
          <Search size={15} className="pointer-events-none absolute left-2.5 top-2.5 text-slate-400" />
          <input className="input pl-8" placeholder="Buscar por número…" value={filters.search} onChange={(e) => setFilters({ search: e.target.value })} aria-label="Buscar" />
        </div>
        <select className="input w-auto" value={filters.status} onChange={(e) => setFilters({ status: e.target.value })} aria-label="Estado"><option value="">Todos los estados</option>{m.statuses.map((s) => <option key={s.key} value={s.key}>{s.label}</option>)}</select>
        {m.section_scoped && <select className="input w-auto" value={filters.section} onChange={(e) => setFilters({ section: e.target.value })} aria-label="Sección"><option value="">Todas las secciones</option>{sections.map((s: any) => <option key={s.id} value={s.id}>{s.name}</option>)}</select>}
        <CustomFilters defs={defs} values={filters} set={setFilters as any} />
      </div>
      <DataTable columns={cols} rows={list.data?.results ?? []} loading={list.isLoading} rowKey={(r) => r.id} empty={defs.length ? "No hay registros." : "No hay registros. Si es administrador, defina los campos del módulo en Personalización."} />
      <Pagination page={Number(filters.page)} count={list.data?.count ?? 0} onPage={(p) => setFilters({ page: String(p) } as any)} />
      {edit && (
        <Modal title={edit.id ? `${m.name} ${edit.number}` : `Nuevo registro: ${m.name}`} onClose={close} wide>
          <div className="space-y-4">
            {edit.id && <div className="flex flex-wrap items-center gap-2 text-sm">{statusBadge(edit)}<span className="text-slate-500">Creado por {edit.created_by_name} el {fmtDateTime(edit.created_at)}</span></div>}
            {m.section_scoped && (
              <Field label="Sección" required className="max-w-xs">
                <select className="input" value={edit.section ?? ""} disabled={!m.can.manage} onChange={(e) => setEdit({ ...edit, section: e.target.value ? Number(e.target.value) : null })}>
                  <option value="">— Seleccione —</option>{sections.map((s: any) => <option key={s.id} value={s.id}>{s.name}</option>)}
                </select>
              </Field>
            )}
            {m.can.manage ? <CustomFieldsForm entity={entity} value={edit.data} onChange={(d) => setEdit({ ...edit, data: d })} scope={{ section: edit.section }} extraContext={{ status: edit.status, estado: edit.status }} attach={edit.id ? { entity: "record", id: edit.id } : undefined} />
              : <CustomValues entity={entity} value={edit.data} />}
            <ErrorNote>{error}</ErrorNote>
            {edit.id && edit.transitions?.length > 0 && (
              <div className="rounded-md border border-slate-200 p-3 dark:border-slate-700">
                <span className="mb-2 block text-sm font-medium">Cambiar estado</span>
                <input className="input mb-2" placeholder="Comentario (obligatorio en algunas transiciones)" value={comment} onChange={(e) => setComment(e.target.value)} aria-label="Comentario" />
                <div className="flex flex-wrap gap-2">{edit.transitions.map((t: any) => <Button key={t.to} variant="secondary" onClick={() => transition(t.to)} disabled={t.require_comment && !comment.trim()}>{t.label}</Button>)}</div>
              </div>
            )}
            {edit.history?.length > 0 && (
              <details className="text-sm"><summary className="cursor-pointer font-medium">Historial de estados</summary>
                <ul className="mt-2 space-y-1">{edit.history.slice().reverse().map((h: any, i: number) => <li key={i}>{fmtDateTime(h.at)} · {h.user}: {m.statuses.find((s) => s.key === h.from)?.label ?? h.from} → {m.statuses.find((s) => s.key === h.to)?.label ?? h.to}{h.comment && ` — «${h.comment}»`}</li>)}</ul>
              </details>
            )}
            <div className="flex justify-end gap-2">
              <Button variant="secondary" onClick={close}>Cancelar</Button>
              {m.can.manage && <Button onClick={() => save.mutate()} disabled={save.isPending}>Guardar</Button>}
            </div>
          </div>
        </Modal>
      )}
    </div>
  );
}
