import { useQuery, useQueryClient } from "@tanstack/react-query";
import { FormEvent, useEffect, useState } from "react";
import { api } from "../api";
import { fmtDate, fmtDateTime } from "../api";
import { useAuth } from "../auth";
import { useList } from "../hooks";
import { ActiveBadge, Button, DataTable, ErrorNote, Field, Modal, PageHeader, StateBadge, useToast } from "../ui";

function Backups() {
  const toast = useToast();
  const qc = useQueryClient();
  const list = useList<any>("backups", { page_size: 10 });
  const cfg = useQuery({ queryKey: ["backups-config"], queryFn: () => api("/backups/config/") });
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
      <PageHeader title="Respaldos" subtitle={`Respaldo automático diario${cfg.data && cfg.data.hour >= 0 ? ` a las ${String(cfg.data.hour).padStart(2, "0")}:00` : ""} en la carpeta «backups» del servidor. Se restaura con scripts/restore.sh.`}>
        <Button onClick={run} disabled={busy}>{busy ? "Respaldando…" : "Respaldar ahora"}</Button>
      </PageHeader>
      {cfg.data && (
        <ul className="mb-3 space-y-1 text-sm">
          <li>{cfg.data.encryption ? <StateBadge state="approved" label="Cifrado activo" /> : <StateBadge state="warning" label="Sin cifrar" />} {cfg.data.encryption ? "AES-256-GCM con la frase BACKUP_PASSPHRASE de .env (guárdela fuera del servidor)." : "Defina BACKUP_PASSPHRASE en .env para cifrar los respaldos."}</li>
          <li>{cfg.data.offsite ? <StateBadge state="approved" label="Copia externa activa" /> : <StateBadge state="warning" label="Sin copia externa" />} {cfg.data.offsite ? "Cada respaldo se copia y verifica en la carpeta externa (BACKUP_OFFSITE_DIR)." : "Defina BACKUP_OFFSITE_DIR en .env (NAS o disco externo montado) o copie la carpeta backups a otro medio."}</li>
        </ul>
      )}
      <DataTable rows={list.data?.results ?? []} loading={list.isLoading} rowKey={(r) => r.id} empty="Aún no se ha generado ningún respaldo." columns={[
        { header: "Fecha", cell: (r) => fmtDateTime(r.created_at) },
        { header: "Tipo", cell: (r) => (r.kind === "scheduled" ? "Automático" : "Manual") },
        { header: "Archivo", cell: (r) => <span className="font-mono text-xs">{r.filename}{r.media_filename && " + adjuntos"}{r.encrypted && " (cifrado)"}</span> },
        { header: "Copia externa", cell: (r) => (r.offsite_status === "ok" ? "Verificada" : r.offsite_status === "failed" ? <span className="text-red-700" title={r.offsite_error}>Falló</span> : "—") },
        { header: "Tamaño", className: "text-right", cell: (r) => (r.size_bytes ? `${(r.size_bytes / 1024).toLocaleString("es-CL", { maximumFractionDigits: 0 })} KiB` : "—") },
        { header: "Estado", cell: (r) => (r.status === "ok" ? <StateBadge state={r.purged ? "inactive" : "approved"} label={r.purged ? "Eliminado por retención" : "Correcto"} /> : <span title={r.error}><StateBadge state={r.status === "failed" ? "rejected" : "pending"} label={r.status_label} /></span>) },
        { header: "", className: "text-right", cell: (r) => (r.status === "ok" && !r.purged ? <Button variant="ghost" onClick={() => verify(r.id)}>Verificar integridad</Button> : null) },
      ]} />
    </section>
  );
}

const MAIL_KINDS: Record<string, string> = { test: "Prueba", alerts: "Alertas", alerts_digest: "Resumen diario", section_alerts: "Alertas de sección", weekly_summary: "Resumen semanal", scheduled_report: "Informe programado", report: "Informe", purchase_order: "Orden de compra" };

function EmailSettings({ digestHour, onDigestHour }: { digestHour: number; onDigestHour: (h: number) => void }) {
  const toast = useToast();
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["email-settings"], queryFn: () => api("/email-settings/") });
  const logs = useList<any>("email-logs", { page_size: 10 });
  const [v, setV] = useState<any>(null);
  const [password, setPassword] = useState("");
  const [testTo, setTestTo] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => { if (q.data && !v) setV(q.data); }, [q.data, v]);
  if (!v) return null;
  const set = (k: string, val: any) => setV((s: any) => ({ ...s, [k]: val }));
  const save = async () => {
    try {
      const saved = await api("/email-settings/", { method: "PUT", body: { ...v, port: Number(v.port), ...(password ? { password } : {}) } });
      await api("/settings/", { method: "PUT", body: { email_digest_hour: Number(digestHour) } });
      setV(saved); setPassword(""); setError(""); toast("ok", "Configuración de correo guardada.");
    } catch (e) { setError((e as Error).message); }
  };
  const test = async () => {
    setBusy(true);
    try { const r = await api("/email-settings/test/", { method: "POST", body: { to: testTo } }); toast("ok", `Correo de prueba enviado a ${r.to}.`); }
    catch (e) { toast("error", (e as Error).message); }
    finally { setBusy(false); qc.invalidateQueries({ queryKey: ["email-logs"] }); }
  };
  const presets: Record<string, [string, number, string]> = { "Google Workspace / Gmail": ["smtp.gmail.com", 587, "starttls"], "Microsoft 365": ["smtp.office365.com", 587, "starttls"], "Otro (SSL)": ["", 465, "ssl"] };
  return (
    <section className="mt-8 max-w-4xl" id="correo">
      <PageHeader title="Correo electrónico" subtitle="Servidor SMTP para alertas, resúmenes, informes programados y envío de órdenes de compra. La contraseña se guarda cifrada y no vuelve a mostrarse." />
      <div className="card space-y-4 p-5">
        <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={!!v.enabled} onChange={(e) => set("enabled", e.target.checked)} />Habilitar el envío de correo</label>
        <div className="flex flex-wrap gap-2 text-xs">
          <span className="text-slate-500">Valores sugeridos:</span>
          {Object.entries(presets).map(([name, [host, port, security]]) => <button type="button" key={name} className="rounded border px-2 py-0.5 hover:bg-slate-50" onClick={() => setV((s: any) => ({ ...s, host: host || s.host, port, security }))}>{name}</button>)}
        </div>
        <div className="grid gap-3 sm:grid-cols-3">
          <Field label="Servidor SMTP"><input name="smtp_host" className="input" value={v.host} onChange={(e) => set("host", e.target.value)} placeholder="smtp.institucion.cl" /></Field>
          <Field label="Puerto"><input name="smtp_port" type="number" className="input" value={v.port} onChange={(e) => set("port", e.target.value)} /></Field>
          <Field label="Cifrado"><select className="input" value={v.security} onChange={(e) => set("security", e.target.value)}><option value="starttls">STARTTLS (587)</option><option value="ssl">SSL/TLS (465)</option><option value="none">Ninguno (solo red interna)</option></select></Field>
          <Field label="Usuario"><input name="smtp_user" className="input" autoComplete="off" value={v.username} onChange={(e) => set("username", e.target.value)} /></Field>
          <Field label="Contraseña" hint={v.has_password ? "Guardada. Escriba solo para cambiarla." : "Para Gmail/Microsoft 365 use una contraseña de aplicación."}><input name="smtp_password" type="password" autoComplete="new-password" className="input" value={password} onChange={(e) => setPassword(e.target.value)} placeholder={v.has_password ? "••••••••" : ""} /></Field>
          <Field label="Hora del resumen diario" hint="Resumen de alertas y, los lunes, resumen semanal."><select className="input" value={digestHour} onChange={(e) => onDigestHour(Number(e.target.value))}>{Array.from({ length: 24 }, (_, h) => <option key={h} value={h}>{String(h).padStart(2, "0")}:05</option>)}</select></Field>
          <Field label="Remitente (correo)"><input name="smtp_from" className="input" value={v.from_email} onChange={(e) => set("from_email", e.target.value)} placeholder="inventario@institucion.cl" /></Field>
          <Field label="Remitente (nombre)"><input className="input" value={v.from_name} onChange={(e) => set("from_name", e.target.value)} placeholder="Inventario del laboratorio" /></Field>
          <Field label="Dirección pública del sistema" hint="Base de los enlaces de los correos, p. ej. https://labstock.institucion.cl. Los enlaces exigen iniciar sesión."><input name="base_url" className="input" value={v.base_url ?? ""} onChange={(e) => set("base_url", e.target.value)} placeholder="https://labstock.institucion.cl" /></Field>
          <Field label="Destinatarios adicionales de compras" hint="Reciben copia de las notificaciones de solicitudes de compra. Separados por comas."><input name="extra_recipients" className="input" value={v.extra_recipients ?? ""} onChange={(e) => set("extra_recipients", e.target.value)} /></Field>
          <label className="flex items-center gap-2 text-sm sm:col-span-2"><input type="checkbox" checked={v.notifications_enabled ?? true} onChange={(e) => set("notifications_enabled", e.target.checked)} />Enviar por correo las notificaciones de solicitudes de compra (las internas se generan siempre)</label>
        </div>
        <ErrorNote>{error}</ErrorNote>
        <div className="flex flex-wrap items-end justify-between gap-3">
          <div className="flex items-end gap-2">
            <Field label="Enviar prueba a"><input name="test_to" className="input" value={testTo} onChange={(e) => setTestTo(e.target.value)} placeholder="Su correo" /></Field>
            <Button variant="secondary" disabled={busy} onClick={test}>{busy ? "Enviando…" : "Enviar correo de prueba"}</Button>
          </div>
          <Button onClick={save}>Guardar correo</Button>
        </div>
      </div>
      <h3 className="mb-2 mt-5 text-sm font-semibold text-slate-600">Últimos envíos</h3>
      <DataTable rows={logs.data?.results ?? []} loading={logs.isLoading} rowKey={(r) => r.id} empty="Aún no se han enviado correos." columns={[
        { header: "Fecha", cell: (r) => fmtDateTime(r.created_at) },
        { header: "Tipo", cell: (r) => MAIL_KINDS[r.kind] ?? r.kind },
        { header: "Para", cell: (r) => <span className="text-xs">{r.to}</span> },
        { header: "Asunto", cell: (r) => r.subject },
        { header: "Estado", cell: (r) => (r.status === "ok" ? <StateBadge state="approved" label="Enviado" /> : <span title={r.error}><StateBadge state="rejected" label="Fallido" /><span className="block text-xs text-red-700">{r.error}</span></span>) },
      ]} />
    </section>
  );
}

function Rates({ main }: { main: string }) {
  const toast = useToast();
  const list = useList<any>("exchange-rates", { page_size: 20 });
  const [v, setV] = useState({ currency: main === "USD" ? "EUR" : "USD", rate: "", valid_from: new Date().toLocaleDateString("sv-SE"), notes: "" });
  const [error, setError] = useState("");
  const add = async () => {
    try { await api("/exchange-rates/", { method: "POST", body: v }); toast("ok", "Tipo de cambio registrado."); setV({ ...v, rate: "", notes: "" }); setError(""); list.refetch(); }
    catch (e) { setError((e as Error).message); }
  };
  const remove = async (id: number) => { await api(`/exchange-rates/${id}/`, { method: "DELETE" }); list.refetch(); };
  return (
    <section className="mt-8 max-w-4xl">
      <PageHeader title="Tipos de cambio" subtitle={`Conversión a la moneda principal (${main}) para comparar cotizaciones y valorizar el inventario. Se usa el vigente a la fecha de cada documento.`} />
      <div className="card mb-3 flex flex-wrap items-end gap-2 p-4">
        <Field label="Moneda"><select className="input" value={v.currency} onChange={(e) => setV({ ...v, currency: e.target.value })}>{["CLP", "USD", "EUR"].filter((c) => c !== main).map((c) => <option key={c}>{c}</option>)}</select></Field>
        <Field label={`1 ${v.currency} = … ${main}`}><input name="rate" type="number" step="any" min="0" className="input w-36" value={v.rate} onChange={(e) => setV({ ...v, rate: e.target.value })} /></Field>
        <Field label="Vigente desde"><input type="date" className="input" value={v.valid_from} onChange={(e) => setV({ ...v, valid_from: e.target.value })} /></Field>
        <Field label="Fuente"><input className="input" placeholder="Ej.: dólar observado" value={v.notes} onChange={(e) => setV({ ...v, notes: e.target.value })} /></Field>
        <Button disabled={!v.rate} onClick={add}>Agregar</Button>
      </div>
      <ErrorNote>{error}</ErrorNote>
      <DataTable rows={list.data?.results ?? []} loading={list.isLoading} rowKey={(r) => r.id} empty="Sin tipos de cambio: las ofertas en otra moneda no se convierten." columns={[
        { header: "Moneda", cell: (r) => r.currency },
        { header: "Valor", className: "text-right", cell: (r) => `${Number(r.rate).toLocaleString("es-CL", { maximumFractionDigits: 6 })} ${main}` },
        { header: "Vigente desde", cell: (r) => fmtDate(r.valid_from) },
        { header: "Fuente", cell: (r) => r.notes || "—" },
        { header: "Registró", cell: (r) => r.created_by_name ?? "—" },
        { header: "", className: "text-right", cell: (r) => <Button variant="ghost" onClick={() => remove(r.id)}>Eliminar</Button> },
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
      const body = { ...v, expiry_alert_days: Number(v.expiry_alert_days), duplicate_scan_seconds: Number(v.duplicate_scan_seconds), reception_duplicate_ms: Number(v.reception_duplicate_ms ?? 700), backup_retention_days: Number(v.backup_retention_days) };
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
          <Field label="Recepción: lectura doble del lector (milisegundos)" hint="Dos lecturas idénticas más seguidas que esto se consideran una sola (el lector repitió el código). 0 lo desactiva."><input type="number" min="0" max="5000" step="100" className="input" name="reception_duplicate_ms" value={v.reception_duplicate_ms ?? 700} onChange={(e) => set("reception_duplicate_ms", e.target.value)} /></Field>
          <Field label="Recepción: carácter que el lector usa como separador GS" hint="Solo si el lector no puede enviar el separador GS1 (ASCII 29) y se configuró para reemplazarlo, por ejemplo por «~». Vacío: no se usa."><input className="input font-mono" maxLength={3} name="reception_gs_substitute" value={v.reception_gs_substitute ?? ""} onChange={(e) => set("reception_gs_substitute", e.target.value)} /></Field>
          <label className="flex items-center gap-2 self-end py-2 text-sm"><input type="checkbox" checked={v.forecast_seasonality !== false} onChange={(e) => set("forecast_seasonality", e.target.checked)} />Considerar estacionalidad en la predicción (requiere un año de historia)</label>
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
    {can("settings.manage") && can("inventory.view") && <div className="card flex items-center justify-between gap-3 p-4">
      <div><h3 className="font-semibold">Avisos de abastecimiento</h3><p className="text-sm text-slate-500">Hora de corte, frecuencia y destinatarios por evento.</p></div>
      <a href="/reposiciones?tab=messages" className="text-sm font-medium text-primary">Configurar avisos</a>
    </div>}
    {can("settings.manage") && <EmailSettings digestHour={v.email_digest_hour ?? 7} onDigestHour={(h) => set("email_digest_hour", h)} />}
    {can("settings.manage") && <Rates main={v.main_currency} />}
    {can("backups.manage") && <Backups />}
    {can("api_tokens.manage") && <Tokens />}
    </div>
  );
}
