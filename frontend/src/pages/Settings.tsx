import { useQuery, useQueryClient } from "@tanstack/react-query";
import { FormEvent, useEffect, useState } from "react";
import { api } from "../api";
import { fmtDateTime } from "../api";
import { useAuth } from "../auth";
import { useList } from "../hooks";
import { ActiveBadge, Button, DataTable, ErrorNote, Field, Modal, PageHeader, StateBadge, useToast } from "../ui";

function Backups() {
  const toast = useToast();
  const qc = useQueryClient();
  const list = useList<any>("backups", { page_size: 10 });
  const [busy, setBusy] = useState(false);
  const run = async () => {
    setBusy(true);
    try { const r = await api("/backups/run/", { method: "POST" }); toast("ok", `Respaldo ${r.filename} creado y verificado.`); }
    catch (e) { toast("error", `El respaldo falló: ${(e as Error).message}`); }
    finally { setBusy(false); qc.invalidateQueries({ queryKey: ["backups"] }); }
  };
  const verify = async (id: number) => { const r = await api(`/backups/${id}/verify/`, { method: "POST" }); toast(r.ok ? "ok" : "error", r.detail); };
  return (
    <section className="mt-8 max-w-4xl">
      <PageHeader title="Respaldos" subtitle="Respaldo automático diario en la carpeta «backups» del servidor. La restauración se realiza con scripts/restore.sh.">
        <Button onClick={run} disabled={busy}>{busy ? "Respaldando…" : "Respaldar ahora"}</Button>
      </PageHeader>
      <DataTable rows={list.data?.results ?? []} loading={list.isLoading} rowKey={(r) => r.id} empty="Aún no se ha generado ningún respaldo." columns={[
        { header: "Fecha", cell: (r) => fmtDateTime(r.created_at) },
        { header: "Tipo", cell: (r) => (r.kind === "scheduled" ? "Automático" : "Manual") },
        { header: "Archivo", cell: (r) => <span className="font-mono text-xs">{r.filename}{r.media_filename && " + adjuntos"}</span> },
        { header: "Tamaño", className: "text-right", cell: (r) => (r.size_bytes ? `${(r.size_bytes / 1024).toLocaleString("es-CL", { maximumFractionDigits: 0 })} KiB` : "—") },
        { header: "Estado", cell: (r) => (r.status === "ok" ? <StateBadge state={r.purged ? "inactive" : "approved"} label={r.purged ? "Eliminado por retención" : "Correcto"} /> : <span title={r.error}><StateBadge state={r.status === "failed" ? "rejected" : "pending"} label={r.status_label} /></span>) },
        { header: "", className: "text-right", cell: (r) => (r.status === "ok" && !r.purged ? <Button variant="ghost" onClick={() => verify(r.id)}>Verificar integridad</Button> : null) },
      ]} />
    </section>
  );
}

function Tokens() {
  const { me } = useAuth();
  const toast = useToast();
  const qc = useQueryClient();
  const list = useList<any>("api-tokens");
  const [form, setForm] = useState<any>(null);
  const [created, setCreated] = useState<any>(null);
  const [error, setError] = useState("");
  const forbidden = ["users.manage", "settings.manage", "api_tokens.manage", "backups.manage", "sections.manage"];
  const scopes = (me?.permissions ?? []).filter((p) => !forbidden.includes(p));
  const refresh = () => qc.invalidateQueries({ queryKey: ["api-tokens"] });
  const create = async () => {
    try { setCreated(await api("/api-tokens/", { method: "POST", body: { name: form.name, scopes: form.scopes, expires_at: form.expires_at ? `${form.expires_at}T23:59:59` : null } })); setForm(null); refresh(); }
    catch (e) { setError((e as Error).message); }
  };
  const toggle = async (t: any) => { await api(`/api-tokens/${t.id}/`, { method: "PATCH", body: { is_active: !t.is_active } }); toast("ok", t.is_active ? "Token revocado." : "Token habilitado."); refresh(); };
  return (
    <section className="mt-8 max-w-4xl">
      <PageHeader title="Tokens de API" subtitle="Para integraciones (LIS, ERP, scripts). Cada token solo alcanza los permisos que se le otorgan. Documentación en /api/docs/.">
        <Button onClick={() => { setError(""); setForm({ name: "", scopes: [], expires_at: "" }); }}>Nuevo token</Button>
      </PageHeader>
      <DataTable rows={list.data?.results ?? []} loading={list.isLoading} rowKey={(r) => r.id} empty="No hay tokens creados." columns={[
        { header: "Nombre", cell: (r) => r.name },
        { header: "Clave", cell: (r) => <span className="font-mono text-xs">{r.prefix}…</span> },
        { header: "Permisos", cell: (r) => <span className="text-xs">{r.scopes.join(", ")}</span> },
        { header: "Vence", cell: (r) => (r.expires_at ? fmtDateTime(r.expires_at) : "No vence") },
        { header: "Último uso", cell: (r) => fmtDateTime(r.last_used_at) },
        { header: "Estado", cell: (r) => <ActiveBadge active={r.is_active} /> },
        { header: "", className: "text-right", cell: (r) => <Button variant="ghost" onClick={() => toggle(r)}>{r.is_active ? "Revocar" : "Habilitar"}</Button> },
      ]} />
      {form && (
        <Modal title="Nuevo token de API" onClose={() => setForm(null)} wide>
          <div className="space-y-3">
            <div className="grid gap-3 sm:grid-cols-2">
              <Field label="Nombre" required><input name="token_name" className="input" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} /></Field>
              <Field label="Fecha de vencimiento" hint="Vacío: no vence."><input type="date" className="input" value={form.expires_at} onChange={(e) => setForm({ ...form, expires_at: e.target.value })} /></Field>
            </div>
            <fieldset><legend className="mb-1 text-sm font-medium">Permisos del token</legend>
              <div className="grid max-h-56 grid-cols-2 gap-x-4 overflow-y-auto sm:grid-cols-3">{scopes.map((p) => <label key={p} className="flex items-center gap-1.5 py-0.5 font-mono text-xs"><input type="checkbox" checked={form.scopes.includes(p)} onChange={(e) => setForm({ ...form, scopes: e.target.checked ? [...form.scopes, p] : form.scopes.filter((x: string) => x !== p) })} />{p}</label>)}</div>
            </fieldset>
            <ErrorNote>{error}</ErrorNote>
            <div className="flex justify-end gap-2"><Button variant="secondary" onClick={() => setForm(null)}>Cancelar</Button><Button disabled={!form.name || !form.scopes.length} onClick={create}>Crear token</Button></div>
          </div>
        </Modal>
      )}
      {created && (
        <Modal title="Token creado" onClose={() => setCreated(null)}>
          <p className="mb-2 text-sm">Copie la clave ahora: <b>no volverá a mostrarse</b>. Úsela en el encabezado <span className="font-mono">Authorization: Bearer …</span></p>
          <textarea readOnly data-testid="token-key" className="input font-mono text-xs" rows={2} value={created.key} onFocus={(e) => e.target.select()} />
          <div className="mt-3 flex justify-end"><Button onClick={() => setCreated(null)}>Ya la copié</Button></div>
        </Modal>
      )}
    </section>
  );
}

export default function SettingsPage() {
  const { can } = useAuth();
  const qc = useQueryClient();
  const toast = useToast();
  const q = useQuery({ queryKey: ["settings"], queryFn: () => api("/settings/") });
  const [v, setV] = useState<any>(null);
  const [error, setError] = useState("");
  useEffect(() => { if (q.data && !v) setV(q.data); }, [q.data, v]);
  if (!v) return <p className="text-slate-500">Cargando…</p>;
  const set = (k: string, val: any) => setV((s: any) => ({ ...s, [k]: val }));
  const save = async (e: FormEvent) => {
    e.preventDefault();
    try {
      const body = { ...v, expiry_alert_days: Number(v.expiry_alert_days), duplicate_scan_seconds: Number(v.duplicate_scan_seconds), backup_retention_days: Number(v.backup_retention_days) };
      const saved = await api("/settings/", { method: "PUT", body });
      setV(saved); setError(""); toast("ok", "Configuración guardada.");
      ["settings", "public-info", "dashboard"].forEach((k) => qc.invalidateQueries({ queryKey: [k] }));
    } catch (err) { setError((err as Error).message); }
  };
  return (
    <div>
    <form onSubmit={save} className="max-w-3xl">
      <PageHeader title="Configuración institucional" subtitle="Los cambios quedan registrados en auditoría." />
      <div className="card space-y-5 p-5">
        <fieldset className="grid gap-3 sm:grid-cols-2">
          <legend className="mb-2 text-xs font-semibold uppercase tracking-wide text-slate-500">Institución</legend>
          <Field label="Nombre del laboratorio"><input className="input" value={v.lab_name} onChange={(e) => set("lab_name", e.target.value)} /></Field>
          <Field label="Nombre del software"><input className="input" name="app_name" value={v.app_name} onChange={(e) => set("app_name", e.target.value)} required /></Field>
          <Field label="Color institucional"><input type="color" className="h-10 w-20" value={v.primary_color} onChange={(e) => set("primary_color", e.target.value)} /></Field>
          <Field label="Moneda principal">
            <select className="input" value={v.main_currency} onChange={(e) => set("main_currency", e.target.value)}>{["CLP", "USD", "EUR"].map((c) => <option key={c}>{c}</option>)}</select>
          </Field>
        </fieldset>
        <fieldset className="grid gap-3 sm:grid-cols-2">
          <legend className="mb-2 text-xs font-semibold uppercase tracking-wide text-slate-500">Reglas de inventario</legend>
          <Field label="Estrategia de rotación" hint="FEFO: primero el que vence antes. FIFO: primero el que ingresó antes.">
            <select className="input" value={v.rotation_strategy} onChange={(e) => set("rotation_strategy", e.target.value)}><option value="FEFO">FEFO</option><option value="FIFO">FIFO</option></select>
          </Field>
          <Field label="Anticipación de alerta de vencimiento (días)"><input type="number" min="1" className="input" value={v.expiry_alert_days} onChange={(e) => set("expiry_alert_days", e.target.value)} /></Field>
          <Field label="Ventana anti-duplicados de escaneo (segundos)" hint="0 desactiva la advertencia."><input type="number" min="0" className="input" value={v.duplicate_scan_seconds} onChange={(e) => set("duplicate_scan_seconds", e.target.value)} /></Field>
          <label className="flex items-center gap-2 self-end py-2 text-sm"><input type="checkbox" checked={!!v.auto_deduct_on_scan} onChange={(e) => set("auto_deduct_on_scan", e.target.checked)} />Descontar automáticamente al escanear</label>
          <Field label="Retención de respaldos (días)" hint="Los respaldos automáticos más antiguos se eliminan. 0: conservar todos."><input type="number" min="0" className="input" value={v.backup_retention_days} onChange={(e) => set("backup_retention_days", e.target.value)} /></Field>
        </fieldset>
        <fieldset className="grid gap-3 sm:grid-cols-2">
          <legend className="mb-2 text-xs font-semibold uppercase tracking-wide text-slate-500">Seguridad</legend>
          <label className="flex items-start gap-2 py-2 text-sm sm:col-span-2"><input type="checkbox" className="mt-0.5" checked={!!v.require_2fa} onChange={(e) => set("require_2fa", e.target.checked)} /><span>Exigir verificación en dos pasos a todos los usuarios<span className="block text-xs text-slate-500">Quien no la tenga deberá configurarla al ingresar, antes de usar el sistema. Active primero la suya desde el icono de escudo.</span></span></label>
        </fieldset>
        <ErrorNote>{error}</ErrorNote>
        <div className="flex justify-end"><Button type="submit">Guardar configuración</Button></div>
      </div>
    </form>
    {can("backups.manage") && <Backups />}
    {can("api_tokens.manage") && <Tokens />}
    </div>
  );
}
