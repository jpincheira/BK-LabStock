import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Eye, RefreshCw, RotateCcw, Save, Send } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { api, fmtDateTime } from "../../api";
import { useAuth } from "../../auth";
import { SearchSelect } from "../../components/SearchSelect";
import { useFilters, useList } from "../../hooks";
import { ActiveBadge, Button, DataTable, ErrorNote, Field, Modal, PageHeader, Pagination, StateBadge, useConfirm, useToast } from "../../ui";
import { Tabs } from "../purchasing/common";

/** Plantillas y reglas de notificación de compras, firma de los correos y cola de envíos. */
export default function NotificationTemplates() {
  const [tab, setTab] = useState("templates");
  return (
    <div className="max-w-6xl">
      <PageHeader title="Plantillas de notificación" subtitle="Qué eventos avisan, a quién, por qué canal y con qué texto. El servidor de correo se configura en Configuración → Correo." />
      <Tabs value={tab} onChange={setTab} tabs={[{ key: "templates", label: "Plantillas y destinatarios" }, { key: "branding", label: "Logo y firma" }, { key: "queue", label: "Cola de correo" }]} />
      {tab === "templates" && <Templates />}
      {tab === "branding" && <Branding />}
      {tab === "queue" && <Queue />}
    </div>
  );
}

function Templates() {
  const q = useQuery({ queryKey: ["notification-templates"], queryFn: () => api<any>("/notification-templates/", { params: { page_size: 100 } }) });
  const catalog = useQuery({ queryKey: ["notification-catalog"], queryFn: () => api<any>("/notification-templates/catalog/") });
  const people = useQuery({ queryKey: ["purchasing-people"], queryFn: () => api<any>("/purchasing-people/") });
  const [editing, setEditing] = useState<any>(null);
  const rows: any[] = Array.isArray(q.data) ? q.data : q.data?.results ?? [];
  return (
    <>
      {q.isError && <ErrorNote>{(q.error as Error).message}</ErrorNote>}
      <DataTable rows={rows} loading={q.isLoading} rowKey={(t: any) => t.id} columns={[
        { header: "Evento", cell: (t: any) => <button className="text-left text-primary hover:underline" onClick={() => setEditing(t)}>{t.event_label}</button> },
        { header: "Destinatarios", cell: (t: any) => <span className="text-xs">{t.recipient_types.map((r: string) => catalog.data?.recipient_types[r] ?? r).join(", ")}{(t.users.length || t.roles.length) ? ` + ${t.users.length + t.roles.length} adicionales` : ""}</span> },
        { header: "Canales", cell: (t: any) => [t.send_internal && "Interna", t.send_email && "Correo"].filter(Boolean).join(" + ") || "—" },
        { header: "Asunto", cell: (t: any) => <span className="text-xs">{t.subject}</span> },
        { header: "Estado", cell: (t: any) => <ActiveBadge active={t.is_active} /> },
      ]} />
      {editing && catalog.data && people.data && <TemplateForm tpl={editing} catalog={catalog.data} people={people.data} onClose={() => setEditing(null)} />}
    </>
  );
}

function TemplateForm({ tpl, catalog, people, onClose }: { tpl: any; catalog: any; people: any; onClose: () => void }) {
  const toast = useToast();
  const qc = useQueryClient();
  const { me } = useAuth();
  const [confirm, confirmNode] = useConfirm();
  const [v, setV] = useState<any>({ ...tpl });
  const [preview, setPreview] = useState<any>(null);
  const [testTo, setTestTo] = useState(me?.email ?? "");
  const [sample, setSample] = useState("");
  const [error, setError] = useState("");
  const body = useRef<HTMLTextAreaElement>(null);
  const requests = useList<any>("purchase-requests", { page_size: 50 });
  const set = (k: string, val: any) => setV((x: any) => ({ ...x, [k]: val }));
  const insert = (name: string) => {
    const el = body.current; const token = `{{${name}}}`;
    if (!el) return set("body", v.body + token);
    const s = el.selectionStart, e = el.selectionEnd;
    set("body", v.body.slice(0, s) + token + v.body.slice(e));
    requestAnimationFrame(() => { el.focus(); el.selectionStart = el.selectionEnd = s + token.length; });
  };
  const draft = () => ({ subject: v.subject, body: v.body, include_items: v.include_items, request: sample || undefined });
  const doPreview = async () => { setError(""); try { setPreview(await api(`/notification-templates/${tpl.id}/preview/`, { method: "POST", body: draft() })); } catch (e) { setError((e as Error).message); } };
  const doTest = async () => { setError(""); try { const r = await api(`/notification-templates/${tpl.id}/test/`, { method: "POST", body: { ...draft(), to: testTo } }); toast("ok", `Correo de prueba enviado a ${r.to}.`); } catch (e) { setError((e as Error).message); } };
  const save = async () => {
    setError("");
    try {
      const { id, event, event_label, updated_at, ...data } = v; void id; void event; void event_label; void updated_at;
      await api(`/notification-templates/${tpl.id}/`, { method: "PUT", body: data });
      toast("ok", "Plantilla guardada."); qc.invalidateQueries({ queryKey: ["notification-templates"] }); onClose();
    } catch (e) { setError((e as Error).message); }
  };
  const restore = async () => {
    if (!(await confirm("¿Restablecer el asunto, el texto y los destinatarios originales de este evento?", "Restablecer"))) return;
    try { setV(await api(`/notification-templates/${tpl.id}/restore/`, { method: "POST" })); toast("ok", "Plantilla restablecida."); qc.invalidateQueries({ queryKey: ["notification-templates"] }); }
    catch (e) { setError((e as Error).message); }
  };
  const users = people.users.map((u: any) => ({ value: String(u.id), label: u.name, hint: u.email ? undefined : "sin correo" }));
  return (
    <Modal title={`Plantilla: ${tpl.event_label}`} onClose={onClose} wide>
      <div className="space-y-4 text-sm">
        <div className="flex flex-wrap gap-4">
          <label className="flex items-center gap-2"><input type="checkbox" checked={v.is_active} onChange={(e) => set("is_active", e.target.checked)} />Activa</label>
          <label className="flex items-center gap-2"><input type="checkbox" checked={v.send_internal} onChange={(e) => set("send_internal", e.target.checked)} />Notificación interna (campana)</label>
          <label className="flex items-center gap-2"><input type="checkbox" checked={v.send_email} onChange={(e) => set("send_email", e.target.checked)} />Correo electrónico</label>
          <label className="flex items-center gap-2"><input type="checkbox" checked={v.include_items} onChange={(e) => set("include_items", e.target.checked)} />Incluir tabla de productos</label>
          <label className="flex items-center gap-2">Importancia<select className="input w-auto" value={v.severity} onChange={(e) => set("severity", e.target.value)}><option value="info">Informativa</option><option value="warning">Advertencia</option><option value="critical">Crítica</option></select></label>
        </div>
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Destinatarios por función"><SearchSelect multiple value={v.recipient_types} onChange={(x: string[]) => set("recipient_types", x)} options={Object.entries(catalog.recipient_types).map(([value, label]) => ({ value, label: String(label) }))} /></Field>
          <Field label="Además, estos usuarios"><SearchSelect multiple value={v.users.map(String)} onChange={(x: string[]) => set("users", x.map(Number))} options={users} placeholder="Ninguno" /></Field>
          <Field label="Además, usuarios con estos roles"><SearchSelect multiple value={v.roles.map(String)} onChange={(x: string[]) => set("roles", x.map(Number))} options={people.roles.map((r: any) => ({ value: String(r.id), label: r.name }))} placeholder="Ninguno" /></Field>
          <div className="grid grid-cols-2 gap-2">
            <Field label="CC" hint="Correos separados por comas."><input className="input" value={v.cc} onChange={(e) => set("cc", e.target.value)} /></Field>
            <Field label="CCO"><input className="input" value={v.bcc} onChange={(e) => set("bcc", e.target.value)} /></Field>
          </div>
        </div>
        <Field label="Asunto"><input className="input" value={v.subject} onChange={(e) => set("subject", e.target.value)} /></Field>
        <div className="grid gap-3 lg:grid-cols-[1fr_14rem]">
          <Field label="Contenido"><textarea ref={body} className="input font-mono text-xs" rows={14} value={v.body} onChange={(e) => set("body", e.target.value)} /></Field>
          <div><div className="mb-1 text-xs font-medium text-slate-500">Variables (clic para insertar)</div>
            <div className="max-h-72 space-y-0.5 overflow-auto">{Object.entries(catalog.variables).map(([k, label]) => <button key={k} type="button" title={String(label)} onClick={() => insert(k)} className="block w-full truncate rounded px-1.5 py-0.5 text-left font-mono text-xs hover:bg-slate-100 dark:hover:bg-slate-800">{`{{${k}}}`}<span className="ml-1 font-sans text-slate-500">{String(label)}</span></button>)}</div>
          </div>
        </div>
        <div className="flex flex-wrap items-end gap-2 rounded-md bg-slate-50 p-3 dark:bg-slate-900">
          <Field label="Solicitud de ejemplo"><select className="input w-auto" value={sample} onChange={(e) => setSample(e.target.value)}><option value="">Datos de ejemplo</option>{(requests.data?.results ?? []).map((r: any) => <option key={r.id} value={r.id}>{r.number} · {r.section_name}</option>)}</select></Field>
          <Button variant="secondary" onClick={doPreview}><Eye size={15} />Vista previa</Button>
          <Field label="Enviar prueba a"><input className="input w-64" type="email" value={testTo} onChange={(e) => setTestTo(e.target.value)} /></Field>
          <Button variant="secondary" disabled={!testTo} onClick={doTest}><Send size={15} />Enviar prueba</Button>
        </div>
        {preview && (
          <div className="rounded-md border border-slate-200 dark:border-slate-800">
            <div className="border-b border-slate-200 px-3 py-2 text-sm dark:border-slate-800"><b>Asunto:</b> {preview.subject}</div>
            {/* Vista previa aislada: sin scripts ni acceso a la sesión. */}
            <iframe title="Vista previa del correo" sandbox="" srcDoc={preview.html} className="h-96 w-full bg-white" />
          </div>
        )}
        <ErrorNote>{error}</ErrorNote>
        <div className="flex flex-wrap justify-between gap-2">
          <Button variant="ghost" onClick={restore}><RotateCcw size={15} />Restablecer original</Button>
          <div className="flex gap-2"><Button variant="secondary" onClick={onClose}>Cancelar</Button><Button onClick={save}><Save size={15} />Guardar</Button></div>
        </div>
      </div>
      {confirmNode}
    </Modal>
  );
}

function Branding() {
  const toast = useToast();
  const q = useQuery({ queryKey: ["notification-branding"], queryFn: () => api<any>("/notification-templates/branding/") });
  const [v, setV] = useState({ logo: "", signature: "" });
  const [error, setError] = useState("");
  useEffect(() => { if (q.data) setV(q.data); }, [q.data]);
  const save = async () => { setError(""); try { setV(await api("/notification-templates/branding/", { method: "PUT", body: v })); toast("ok", "Logo y firma guardados."); } catch (e) { setError((e as Error).message); } };
  return (
    <section className="card max-w-2xl space-y-3 p-4">
      <Field label="Logo (dirección web)" hint="Imagen accesible desde internet (https://…); se muestra en la cabecera de los correos."><input className="input" value={v.logo} onChange={(e) => setV({ ...v, logo: e.target.value })} /></Field>
      {v.logo && <img src={v.logo} alt="Logo" className="max-h-16" />}
      <Field label="Firma" hint="Se agrega al pie de todos los correos de compras."><textarea className="input" rows={4} value={v.signature} onChange={(e) => setV({ ...v, signature: e.target.value })} /></Field>
      <ErrorNote>{error}</ErrorNote>
      <div className="flex justify-end"><Button onClick={save}><Save size={15} />Guardar</Button></div>
    </section>
  );
}

const QSTATE: Record<string, string> = { queued: "pending", sent: "available", failed: "expired", cancelled: "inactive" };

function Queue() {
  const toast = useToast();
  const [f, setF] = useFilters("email-queue", { status: "", page: "1" });
  const list = useList<any>("email-queue", Object.fromEntries(Object.entries(f).filter(([, x]) => x)));
  const retry = async (e: any) => { try { await api(`/email-queue/${e.id}/retry/`, { method: "POST" }); toast("ok", "Reintento programado."); list.refetch(); } catch (err) { toast("error", (err as Error).message); } };
  return (
    <>
      <div className="mb-3 flex gap-2">
        <select className="input w-auto" aria-label="Estado" value={f.status} onChange={(e) => setF({ status: e.target.value })}><option value="">Todos los estados</option><option value="queued">En cola</option><option value="sent">Enviados</option><option value="failed">Fallidos</option></select>
        <Button variant="secondary" onClick={() => list.refetch()}><RefreshCw size={15} />Actualizar</Button>
      </div>
      <DataTable rows={list.data?.results ?? []} loading={list.isLoading} rowKey={(e: any) => e.id} empty="La cola está vacía." columns={[
        { header: "Creado", cell: (e: any) => fmtDateTime(e.created_at) },
        { header: "Para", cell: (e: any) => <span className="text-xs">{e.to}</span> },
        { header: "Asunto", cell: (e: any) => <span className="text-xs">{e.subject}</span> },
        { header: "Estado", cell: (e: any) => <StateBadge state={QSTATE[e.status] ?? "inactive"} label={e.status_label} /> },
        { header: "Intentos", className: "text-right", cell: (e: any) => e.attempts },
        { header: "Detalle", cell: (e: any) => <span className="text-xs">{e.status === "sent" ? `Enviado ${fmtDateTime(e.sent_at)}` : e.last_error || (e.next_attempt_at ? `Próximo intento ${fmtDateTime(e.next_attempt_at)}` : "")}</span> },
        { header: "", cell: (e: any) => (e.status === "failed" || (e.status === "queued" && e.attempts > 0)) && <Button variant="ghost" onClick={() => retry(e)}><RotateCcw size={14} />Reintentar</Button> },
      ]} />
      <Pagination page={Number(f.page)} count={list.data?.count ?? 0} onPage={(p) => setF({ page: String(p) })} />
    </>
  );
}
