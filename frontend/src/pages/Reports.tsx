import { useQuery, useQueryClient } from "@tanstack/react-query";
import { CalendarClock, FileSpreadsheet, FileText, FileType, Mail } from "lucide-react";
import { useState } from "react";
import { api, fmtDateTime } from "../api";
import { useAuth } from "../auth";
import { useFilters, useList, useOptions } from "../hooks";
import { PhysicalFilters } from "./organization/common";
import { ActiveBadge, Button, DataTable, ErrorNote, Field, Modal, PageHeader, StateBadge, useToast } from "../ui";

const WEEKDAYS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"];
const FREQ: Record<string, string> = { daily: "Diario", weekly: "Semanal", monthly: "Mensual" };
const when = (r: any) => `${FREQ[r.frequency]}${r.frequency === "weekly" ? `, ${WEEKDAYS[r.weekday]}` : r.frequency === "monthly" ? `, día ${r.day_of_month}` : ""} a las ${String(r.hour).padStart(2, "0")}:05`;

function EmailModal({ report, title, params, onClose }: { report: string; title: string; params: Record<string, any>; onClose: () => void }) {
  const toast = useToast();
  const { me } = useAuth();
  const [v, setV] = useState({ to: me?.email ?? "", output: "pdf", message: "" });
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const send = async () => {
    setBusy(true); setError("");
    try { const r = await api(`/reports/${report}/email/`, { method: "POST", body: { ...v, filters: params } }); toast("ok", `Informe enviado a ${r.to}.`); onClose(); }
    catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  };
  return (
    <Modal title={`Enviar por correo: ${title}`} onClose={onClose}>
      <div className="space-y-3">
        <Field label="Destinatarios" required hint="Separe varios correos con comas."><input name="email_to" className="input" value={v.to} onChange={(e) => setV({ ...v, to: e.target.value })} /></Field>
        <Field label="Formato"><select className="input" value={v.output} onChange={(e) => setV({ ...v, output: e.target.value })}><option value="pdf">PDF</option><option value="xlsx">Excel</option><option value="csv">CSV</option></select></Field>
        <Field label="Mensaje (opcional)"><textarea className="input" rows={3} value={v.message} onChange={(e) => setV({ ...v, message: e.target.value })} /></Field>
        <ErrorNote>{error}</ErrorNote>
        <div className="flex justify-end gap-2"><Button variant="secondary" onClick={onClose}>Cancelar</Button><Button disabled={busy || !v.to} onClick={send}>{busy ? "Enviando…" : "Enviar"}</Button></div>
      </div>
    </Modal>
  );
}

function ScheduleModal({ initial, onClose, onSaved }: { initial: any; onClose: () => void; onSaved: () => void }) {
  const [v, setV] = useState<any>(initial);
  const [error, setError] = useState("");
  const set = (k: string, val: any) => setV((s: any) => ({ ...s, [k]: val }));
  const save = async () => {
    try {
      const body = { ...v, hour: Number(v.hour), weekday: Number(v.weekday), day_of_month: Number(v.day_of_month), period_days: Number(v.period_days || 0) };
      await api(v.id ? `/report-schedules/${v.id}/` : "/report-schedules/", { method: v.id ? "PATCH" : "POST", body });
      onSaved();
    } catch (e) { setError((e as Error).message); }
  };
  return (
    <Modal title={v.id ? "Editar envío programado" : "Programar envío por correo"} onClose={onClose} wide>
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Nombre" required><input name="schedule_name" className="input" value={v.name} onChange={(e) => set("name", e.target.value)} /></Field>
        <Field label="Informe"><input className="input" value={v.report_title} disabled /></Field>
        <Field label="Frecuencia"><select name="frequency" className="input" value={v.frequency} onChange={(e) => set("frequency", e.target.value)}>{Object.entries(FREQ).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></Field>
        {v.frequency === "weekly" && <Field label="Día"><select className="input" value={v.weekday} onChange={(e) => set("weekday", e.target.value)}>{WEEKDAYS.map((d, i) => <option key={d} value={i}>{d}</option>)}</select></Field>}
        {v.frequency === "monthly" && <Field label="Día del mes" hint="Entre 1 y 28."><input type="number" min="1" max="28" className="input" value={v.day_of_month} onChange={(e) => set("day_of_month", e.target.value)} /></Field>}
        <Field label="Hora"><select className="input" value={v.hour} onChange={(e) => set("hour", e.target.value)}>{Array.from({ length: 24 }, (_, h) => <option key={h} value={h}>{String(h).padStart(2, "0")}:05</option>)}</select></Field>
        <Field label="Formato"><select className="input" value={v.output} onChange={(e) => set("output", e.target.value)}><option value="pdf">PDF</option><option value="xlsx">Excel</option><option value="csv">CSV</option></select></Field>
        <Field label="Período cubierto (días hacia atrás)" hint="Para informes con fechas. 0: sin filtro. Ej.: 7 para la última semana."><input type="number" min="0" className="input" value={v.period_days} onChange={(e) => set("period_days", e.target.value)} /></Field>
        <Field label="Destinatarios" required className="sm:col-span-2" hint="Separe con comas. El informe se genera con sus permisos y secciones."><input name="schedule_recipients" className="input" value={v.recipients} onChange={(e) => set("recipients", e.target.value)} /></Field>
        <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={v.is_active} onChange={(e) => set("is_active", e.target.checked)} />Activo</label>
      </div>
      <ErrorNote>{error}</ErrorNote>
      <div className="mt-3 flex justify-end gap-2"><Button variant="secondary" onClick={onClose}>Cancelar</Button><Button disabled={!v.name || !v.recipients} onClick={save}>Guardar</Button></div>
    </Modal>
  );
}

function Schedules({ onEdit }: { onEdit: (r: any) => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const list = useList<any>("report-schedules");
  const rows = list.data?.results ?? [];
  if (!rows.length) return null;
  const run = async (r: any) => {
    try { await api(`/report-schedules/${r.id}/run/`, { method: "POST" }); toast("ok", `Enviado a ${r.recipients}.`); }
    catch (e) { toast("error", (e as Error).message); }
    qc.invalidateQueries({ queryKey: ["report-schedules"] });
  };
  const remove = async (r: any) => { await api(`/report-schedules/${r.id}/`, { method: "DELETE" }); qc.invalidateQueries({ queryKey: ["report-schedules"] }); };
  return (
    <section className="mt-8">
      <h2 className="mb-2 flex items-center gap-2 font-semibold"><CalendarClock size={18} />Envíos programados</h2>
      <DataTable rows={rows} rowKey={(r) => r.id} columns={[
        { header: "Nombre", cell: (r) => r.name },
        { header: "Informe", cell: (r) => `${r.report_title} (${r.output.toUpperCase()})` },
        { header: "Cuándo", cell: (r) => when(r) },
        { header: "Para", cell: (r) => <span className="text-xs">{r.recipients}</span> },
        { header: "Último envío", cell: (r) => (r.last_run_at ? <span title={r.last_error}>{fmtDateTime(r.last_run_at)} <StateBadge state={r.last_status === "ok" ? "approved" : "rejected"} label={r.last_status === "ok" ? "Enviado" : "Falló"} /></span> : "—") },
        { header: "Estado", cell: (r) => <ActiveBadge active={r.is_active} /> },
        { header: "", className: "text-right whitespace-nowrap", cell: (r) => <><Button variant="ghost" onClick={() => run(r)}>Enviar ahora</Button><Button variant="ghost" onClick={() => onEdit(r)}>Editar</Button><Button variant="ghost" onClick={() => remove(r)}>Eliminar</Button></> },
      ]} />
    </section>
  );
}

export default function Reports() {
  const [f, setF] = useFilters("reports", { report: "inventory", section: "", category: "", date_from: "", date_to: "", days: "", lot: "", brand: "", site: "", building: "", floor: "", unit: "", compartment: "", usage_mode: "" });
  const catalog = useQuery({ queryKey: ["reports"], queryFn: () => api<any[]>("/reports/") });
  const sections = useOptions("sections");
  const categories = useOptions("categories");
  const spec = (catalog.data ?? []).find((r) => r.code === f.report);
  const has = (k: string) => !!spec?.filters.includes(k);
  const lots = useOptions("lots", { in_stock: "0" }, has("lot"));
  const brands = useOptions("brands", {}, has("brand"));
  const physical = ["site", "building", "floor", "unit", "compartment", "usage_mode"].filter(has);
  const params = Object.fromEntries(Object.entries(f).filter(([k, v]) => k !== "report" && v && has(k)));
  const preview = useQuery({ queryKey: ["report", f.report, params], queryFn: () => api(`/reports/${f.report}/`, { params }), enabled: !!spec });
  const download = (output: string) => window.open(`/api/reports/${f.report}/?${new URLSearchParams({ ...params, output })}`, "_blank", "noopener");
  const d = preview.data;
  const { can, me } = useAuth();
  const qc = useQueryClient();
  const [emailing, setEmailing] = useState(false);
  const [schedule, setSchedule] = useState<any>(null);
  const newSchedule = () => setSchedule({ name: spec?.title ?? "", report: f.report, report_title: spec?.title, output: "pdf", filters: Object.fromEntries(Object.entries(params).filter(([k]) => !k.startsWith("date_"))), frequency: "weekly", hour: 7, weekday: 0, day_of_month: 1, period_days: has("date_from") ? 7 : 0, recipients: me?.email ?? "", is_active: true });
  return (
    <div>
      <PageHeader title="Informes" subtitle="Vista previa y exportación a PDF, Excel y CSV. Cada exportación queda registrada en auditoría." />
      <div className="card mb-4 grid gap-3 p-4 sm:grid-cols-2 lg:grid-cols-4">
        <Field label="Informe" className="sm:col-span-2">
          <select name="report" className="input" value={f.report} onChange={(e) => setF({ report: e.target.value })}>
            {(catalog.data ?? []).map((r) => <option key={r.code} value={r.code}>{r.title}</option>)}
          </select>
        </Field>
        {has("section") && <Field label="Sección"><select className="input" value={f.section} onChange={(e) => setF({ section: e.target.value })}><option value="">Todas</option>{sections.map((s: any) => <option key={s.id} value={s.id}>{s.name}</option>)}</select></Field>}
        {has("category") && <Field label="Categoría"><select className="input" value={f.category} onChange={(e) => setF({ category: e.target.value })}><option value="">Todas</option>{categories.map((c: any) => <option key={c.id} value={c.id}>{c.full_name}</option>)}</select></Field>}
        {has("brand") && <Field label="Marca"><select className="input" value={f.brand} onChange={(e) => setF({ brand: e.target.value })}><option value="">Todas</option>{brands.map((b: any) => <option key={b.id} value={b.id}>{b.name}</option>)}</select></Field>}
        {physical.length > 0 && <div className="sm:col-span-2 lg:col-span-4"><span className="mb-1 block text-sm font-medium text-slate-700 dark:text-slate-300">Ubicación física</span><div className="flex flex-wrap gap-2"><PhysicalFilters values={f} set={setF} only={physical} /></div></div>}
        {has("date_from") && <Field label="Desde"><input type="date" className="input" value={f.date_from} onChange={(e) => setF({ date_from: e.target.value })} /></Field>}
        {has("date_to") && <Field label="Hasta"><input type="date" className="input" value={f.date_to} onChange={(e) => setF({ date_to: e.target.value })} /></Field>}
        {has("days") && <Field label="Anticipación (días)"><input type="number" min="1" className="input" placeholder="Valor configurado" value={f.days} onChange={(e) => setF({ days: e.target.value })} /></Field>}
        {has("lot") && <Field label="Lote" className="sm:col-span-2"><select name="lot" className="input" value={f.lot} onChange={(e) => setF({ lot: e.target.value })}><option value="">— Seleccione un lote —</option>{lots.map((l: any) => <option key={l.id} value={l.id}>{l.product_name} · {l.lot_number}</option>)}</select></Field>}
      </div>
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <span className="text-sm text-slate-600 dark:text-slate-400">{d ? `${d.count.toLocaleString("es-CL")} registro(s)${d.count > d.rows.length ? ` · se muestran los primeros ${d.rows.length}` : ""}` : ""}</span>
        <div className="flex gap-2">
          <Button variant="secondary" disabled={!d} onClick={() => download("pdf")}><FileText size={15} />PDF</Button>
          <Button variant="secondary" disabled={!d} onClick={() => download("xlsx")}><FileSpreadsheet size={15} />Excel</Button>
          <Button variant="secondary" disabled={!d} onClick={() => download("csv")}><FileType size={15} />CSV</Button>
          <Button variant="secondary" disabled={!d} onClick={() => setEmailing(true)}><Mail size={15} />Enviar por correo</Button>
          {can("reports.schedule") && <Button variant="secondary" disabled={!spec} onClick={newSchedule}><CalendarClock size={15} />Programar envío</Button>}
        </div>
      </div>
      {(catalog.isError || preview.isError) && <ErrorNote>{((catalog.error || preview.error) as Error).message}</ErrorNote>}
      {d && (
        <div className="card overflow-x-auto">
          <table className="min-w-full divide-y divide-slate-200 dark:divide-slate-800">
            <thead className="bg-slate-50 dark:bg-slate-900/60"><tr>{d.columns.map((c: string) => <th key={c} className="th">{c}</th>)}</tr></thead>
            <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
              {d.rows.map((r: string[], i: number) => <tr key={i} className={r[0] === "TOTAL" ? "font-semibold" : ""}>{r.map((c, j) => <td key={j} className="td whitespace-nowrap">{c}</td>)}</tr>)}
              {!d.rows.length && <tr><td colSpan={d.columns.length} className="td py-8 text-center text-slate-500">{has("lot") && !f.lot ? "Seleccione un lote." : "No hay registros que coincidan con los filtros."}</td></tr>}
            </tbody>
          </table>
        </div>
      )}
      <Schedules onEdit={setSchedule} />
      {emailing && spec && <EmailModal report={f.report} title={spec.title} params={params} onClose={() => setEmailing(false)} />}
      {schedule && <ScheduleModal initial={schedule} onClose={() => setSchedule(null)} onSaved={() => { setSchedule(null); qc.invalidateQueries({ queryKey: ["report-schedules"] }); }} />}
    </div>
  );
}
