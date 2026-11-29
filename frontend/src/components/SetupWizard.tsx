/** Asistente de puesta en marcha (37.7): se muestra al administrador hasta completarlo u omitirlo. */
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, Plus } from "lucide-react";
import { useEffect, useState } from "react";
import { api } from "../api";
import { useAuth } from "../auth";
import { useOptions } from "../hooks";
import { Button, ErrorNote, Field, StateBadge, useToast } from "../ui";

const STEPS = ["Institución", "Secciones", "Correo", "Respaldos", "Datos iniciales", "Listo"];

export default function SetupWizard({ onDone }: { onDone: () => void }) {
  const { refresh } = useAuth();
  const qc = useQueryClient();
  const toast = useToast();
  const [step, setStep] = useState(0);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const settings = useQuery({ queryKey: ["settings"], queryFn: () => api("/settings/") });
  const [inst, setInst] = useState<any>(null);
  const [logo, setLogo] = useState("");
  useEffect(() => { if (settings.data && !inst) setInst({ lab_name: settings.data.lab_name, app_name: settings.data.app_name, primary_color: settings.data.primary_color, main_currency: settings.data.main_currency, timezone: settings.data.timezone, language: settings.data.language ?? "es" }); }, [settings.data, inst]);
  const sections = useOptions("sections");
  const [newSec, setNewSec] = useState({ code: "", name: "" });
  const [mail, setMail] = useState<any>({ enabled: true, host: "", port: 587, security: "starttls", username: "", password: "", from_email: "", from_name: "" });
  const backups = useQuery({ queryKey: ["backups-config"], queryFn: () => api("/backups/config/"), enabled: step === 3 });

  const guard = async (fn: () => Promise<void>) => {
    setBusy(true); setError("");
    try { await fn(); } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  };
  const saveInst = () => guard(async () => {
    await api("/settings/", { method: "PUT", body: inst });
    if (logo) { const p = await api("/personalization/"); await api("/personalization/", { method: "PUT", body: { theme: { ...p.theme, logo }, reason: "Asistente de puesta en marcha" } }); }
    await refresh(); qc.invalidateQueries({ queryKey: ["personalization"] }); setStep(1);
  });
  const addSection = () => guard(async () => {
    await api("/sections/", { method: "POST", body: { ...newSec, is_active: true } });
    setNewSec({ code: "", name: "" }); qc.invalidateQueries({ queryKey: ["sections"] });
  });
  const saveMail = () => guard(async () => {
    await api("/email-settings/", { method: "PUT", body: mail });
    const r = await api("/email-settings/test/", { method: "POST", body: {} });
    toast("ok", r?.detail ?? "Correo de prueba enviado."); setStep(3);
  });
  const backupNow = () => guard(async () => { const r = await api("/backups/run/", { method: "POST" }); toast("ok", `Respaldo ${r.filename} creado y verificado.`); });
  const demo = () => guard(async () => { await api("/setup/demo/", { method: "POST" }); toast("ok", "Datos de demostración cargados."); qc.invalidateQueries(); setStep(5); });
  const finish = async (tour: boolean) => {
    await api("/settings/", { method: "PUT", body: { setup_wizard_done: true } });
    qc.invalidateQueries({ queryKey: ["settings"] });
    onDone();
    if (tour) setTimeout(() => window.dispatchEvent(new Event("labstock:tour")), 300);
  };
  const readLogo = (f?: File) => {
    if (!f) return;
    if (f.size > 300_000) { setError("El logo supera los 300 KB."); return; }
    const r = new FileReader(); r.onload = () => setLogo(String(r.result)); r.readAsDataURL(f);
  };
  return (
    <div className="fixed inset-0 z-40 flex items-start justify-center overflow-y-auto bg-slate-900/50 p-4" role="dialog" aria-modal="true" aria-label="Asistente de puesta en marcha">
      <div className="card my-8 w-full max-w-2xl p-6">
        <h1 className="text-xl font-semibold text-primary">Puesta en marcha</h1>
        <ol className="mb-5 mt-3 flex flex-wrap gap-2 text-xs">
          {STEPS.map((s, i) => <li key={s} className={`rounded-full px-2.5 py-1 ${i === step ? "bg-primary text-white" : i < step ? "bg-primary/15 text-primary" : "bg-slate-100 text-slate-500 dark:bg-slate-800"}`}>{i < step && <Check size={11} className="mr-1 inline" />}{i + 1}. {s}</li>)}
        </ol>
        {step === 0 && inst && (
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <Field label="Nombre del laboratorio" required><input className="input" value={inst.lab_name} onChange={(e) => setInst({ ...inst, lab_name: e.target.value })} /></Field>
            <Field label="Nombre del software"><input className="input" value={inst.app_name} onChange={(e) => setInst({ ...inst, app_name: e.target.value })} /></Field>
            <Field label="Logo" hint="Opcional, hasta 300 KB."><div className="flex items-center gap-2">{logo && <img src={logo} alt="Logo" className="max-h-10" />}<input type="file" accept="image/*" onChange={(e) => readLogo(e.target.files?.[0])} /></div></Field>
            <Field label="Color institucional"><input type="color" className="h-10 w-20" value={inst.primary_color} onChange={(e) => setInst({ ...inst, primary_color: e.target.value })} /></Field>
            <Field label="Idioma" hint="La interfaz y los manuales están en español."><select className="input" value={inst.language} onChange={(e) => setInst({ ...inst, language: e.target.value })}><option value="es">Español</option></select></Field>
            <Field label="Moneda principal"><select className="input" value={inst.main_currency} onChange={(e) => setInst({ ...inst, main_currency: e.target.value })}><option>CLP</option><option>USD</option><option>EUR</option></select></Field>
            <Field label="Zona horaria"><input className="input" value={inst.timezone} onChange={(e) => setInst({ ...inst, timezone: e.target.value })} /></Field>
          </div>
        )}
        {step === 1 && (
          <div className="space-y-3">
            <p className="text-sm text-slate-500">Las secciones son las áreas con inventario propio (p. ej. Biología Molecular, Microbiología, Bodega central). Puede agregar más después en Catálogo › Secciones.</p>
            <ul className="space-y-1 text-sm">{sections.map((s: any) => <li key={s.id}><Check size={13} className="mr-1 inline text-green-700" />{s.code} · {s.name}</li>)}{!sections.length && <li className="text-slate-500">Aún no hay secciones.</li>}</ul>
            <div className="flex gap-2">
              <input className="input w-28" placeholder="Código" value={newSec.code} onChange={(e) => setNewSec({ ...newSec, code: e.target.value.toUpperCase() })} aria-label="Código de la sección" />
              <input className="input" placeholder="Nombre" value={newSec.name} onChange={(e) => setNewSec({ ...newSec, name: e.target.value })} aria-label="Nombre de la sección" />
              <Button variant="secondary" onClick={addSection} disabled={!newSec.code || !newSec.name || busy}><Plus size={14} />Agregar</Button>
            </div>
          </div>
        )}
        {step === 2 && (
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <p className="text-sm text-slate-500 sm:col-span-2">El correo permite enviar alertas, resúmenes, informes y órdenes de compra. Si no tiene los datos del servidor ahora, omita este paso y configúrelo después en Configuración.</p>
            <Field label="Servidor SMTP"><input className="input" value={mail.host} onChange={(e) => setMail({ ...mail, host: e.target.value })} placeholder="smtp.institucion.cl" /></Field>
            <Field label="Puerto"><input className="input" type="number" value={mail.port} onChange={(e) => setMail({ ...mail, port: Number(e.target.value) })} /></Field>
            <Field label="Seguridad"><select className="input" value={mail.security} onChange={(e) => setMail({ ...mail, security: e.target.value })}><option value="starttls">STARTTLS</option><option value="ssl">SSL/TLS</option><option value="none">Ninguna</option></select></Field>
            <Field label="Usuario"><input className="input" value={mail.username} onChange={(e) => setMail({ ...mail, username: e.target.value })} autoComplete="off" /></Field>
            <Field label="Contraseña"><input className="input" type="password" value={mail.password} onChange={(e) => setMail({ ...mail, password: e.target.value })} autoComplete="new-password" /></Field>
            <Field label="Remitente"><input className="input" type="email" value={mail.from_email} onChange={(e) => setMail({ ...mail, from_email: e.target.value })} /></Field>
          </div>
        )}
        {step === 3 && (
          <div className="space-y-3 text-sm">
            <p>El sistema hace un respaldo automático diario y conserva los de los últimos días. Revise el estado:</p>
            {backups.data && <ul className="space-y-1">
              <li>{backups.data.encryption ? <StateBadge state="approved" label="Cifrado activo" /> : <StateBadge state="warning" label="Sin cifrar" />} Defina BACKUP_PASSPHRASE en el archivo .env del servidor para cifrarlos.</li>
              <li>{backups.data.offsite ? <StateBadge state="approved" label="Copia externa activa" /> : <StateBadge state="warning" label="Sin copia externa" />} Defina BACKUP_OFFSITE_DIR (disco externo o NAS) para guardar una segunda copia.</li>
            </ul>}
            <Button variant="secondary" onClick={backupNow} disabled={busy}>{busy ? "Respaldando…" : "Hacer un respaldo de prueba ahora"}</Button>
          </div>
        )}
        {step === 4 && (
          <div className="space-y-3 text-sm">
            <p>Para cargar su inventario real use <b>Administración › Importación masiva</b> (plantillas Excel de proveedores, ubicaciones, productos, lotes y existencias).</p>
            <p>Si prefiere explorar primero, cargue datos ficticios de demostración: secciones, productos, lotes y movimientos de ejemplo identificados con el prefijo DEMO-.</p>
            <Button variant="secondary" onClick={demo} disabled={busy}>Cargar datos de demostración</Button>
          </div>
        )}
        {step === 5 && <p className="text-sm">Todo listo. Puede volver a cualquier ajuste desde Configuración y Personalización. ¿Desea un recorrido guiado por la interfaz?</p>}
        <ErrorNote>{error}</ErrorNote>
        <div className="mt-5 flex justify-between gap-2">
          <Button variant="ghost" onClick={() => finish(false)}>Omitir asistente</Button>
          <div className="flex gap-2">
            {step > 0 && <Button variant="secondary" onClick={() => setStep(step - 1)}>Anterior</Button>}
            {step === 0 && <Button onClick={saveInst} disabled={busy || !inst?.lab_name}>Guardar y continuar</Button>}
            {step === 1 && <Button onClick={() => setStep(2)} disabled={!sections.length}>Continuar</Button>}
            {step === 2 && <><Button variant="secondary" onClick={() => setStep(3)}>Omitir</Button><Button onClick={saveMail} disabled={busy || !mail.host || !mail.from_email}>Guardar y enviar prueba</Button></>}
            {step === 3 && <Button onClick={() => setStep(4)}>Continuar</Button>}
            {step === 4 && <Button onClick={() => setStep(5)}>Continuar</Button>}
            {step === 5 && <><Button variant="secondary" onClick={() => finish(false)}>Terminar</Button><Button onClick={() => finish(true)}>Terminar y ver recorrido</Button></>}
          </div>
        </div>
      </div>
    </div>
  );
}
