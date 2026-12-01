import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Mail, ShieldCheck } from "lucide-react";
import { FormEvent, useState } from "react";
import { api } from "../api";
import { useAuth } from "../auth";
import { Button, ErrorNote, Field, PageHeader, useToast } from "../ui";

interface Status { enabled: boolean; recovery_codes_left: number; required: boolean }

function RecoveryCodes({ codes, onDone }: { codes: string[]; onDone: () => void }) {
  const download = () => {
    const blob = new Blob([`Códigos de recuperación (cada uno sirve una sola vez)\n\n${codes.join("\n")}\n`], { type: "text/plain" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = "codigos-recuperacion.txt";
    a.click();
    URL.revokeObjectURL(a.href);
  };
  return (
    <div className="space-y-3">
      <p className="text-sm">Guarde estos códigos en un lugar seguro (impresos o en un gestor de contraseñas). Si pierde el teléfono, cada código permite ingresar <strong>una sola vez</strong>. No se volverán a mostrar.</p>
      <ul className="grid grid-cols-2 gap-2 rounded border border-slate-200 p-3 font-mono text-sm dark:border-slate-700" aria-label="Códigos de recuperación">
        {codes.map((c) => <li key={c}>{c}</li>)}
      </ul>
      <div className="flex gap-2"><Button variant="secondary" type="button" onClick={download}>Descargar</Button><Button type="button" onClick={onDone}>Ya los guardé</Button></div>
    </div>
  );
}

function EmailPreferences() {
  const toast = useToast();
  const q = useQuery({ queryKey: ["preferences"], queryFn: () => api("/auth/preferences/") });
  const [error, setError] = useState("");
  const p = q.data;
  if (!p) return null;
  const save = async (body: any) => {
    setError("");
    try { await api("/auth/preferences/", { method: "PATCH", body }); await q.refetch(); toast("ok", "Preferencias guardadas."); }
    catch (e) { setError((e as Error).message); }
  };
  return (
    <section className="card space-y-3 p-5">
      <h2 className="flex items-center gap-2 font-semibold"><Mail size={18} />Notificaciones por correo</h2>
      <p className="text-sm text-slate-600 dark:text-slate-400">{p.email ? <>Se envían a <strong>{p.email}</strong>.</> : "Su usuario no tiene correo registrado: pida a un administrador que lo agregue."} Requiere que la institución haya configurado el envío de correo.</p>
      <Field label="Alertas (vencimientos, stock bajo, lotes bloqueados…)">
        <select className="input max-w-md" name="email_alerts" value={p.email_alerts} disabled={!p.email} onChange={(e) => save({ email_alerts: e.target.value })}>
          <option value="off">No enviar (solo en la aplicación)</option>
          <option value="immediate">Inmediatas (revisión cada hora)</option>
          <option value="daily">Un resumen diario</option>
        </select>
      </Field>
      <label className="flex items-center gap-2 text-sm"><input type="checkbox" name="email_weekly_summary" checked={p.email_weekly_summary} disabled={!p.email} onChange={(e) => save({ email_weekly_summary: e.target.checked })} />Resumen semanal de consumo (lunes)</label>
      <ErrorNote>{error}</ErrorNote>
    </section>
  );
}

export default function Security() {
  const { me, refresh } = useAuth();
  const qc = useQueryClient();
  const toast = useToast();
  const status = useQuery({ queryKey: ["2fa"], queryFn: () => api<Status>("/auth/2fa/") });
  const [setup, setSetup] = useState<{ secret: string; qr_svg: string } | null>(null);
  const [codes, setCodes] = useState<string[] | null>(null);
  const [code, setCode] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");

  const reload = async () => { await qc.invalidateQueries({ queryKey: ["2fa"] }); };
  const run = async (fn: () => Promise<void>) => { setError(""); try { await fn(); } catch (e) { setError((e as Error).message); } };

  const start = () => run(async () => { setSetup(await api("/auth/2fa/", { method: "POST", body: { action: "start" } })); setCode(""); });
  const confirm = (e: FormEvent) => { e.preventDefault(); run(async () => {
    const r = await api("/auth/2fa/", { method: "POST", body: { action: "confirm", code } });
    setSetup(null); setCode(""); setCodes(r.recovery_codes); await reload();
  }); };
  const regenerate = (e: FormEvent) => { e.preventDefault(); run(async () => {
    const r = await api("/auth/2fa/", { method: "POST", body: { action: "regenerate_codes", code } });
    setCode(""); setCodes(r.recovery_codes); await reload();
  }); };
  const disable = (e: FormEvent) => { e.preventDefault(); run(async () => {
    await api("/auth/2fa/", { method: "DELETE", body: { password, code } });
    setCode(""); setPassword(""); toast("ok", "Verificación en dos pasos desactivada."); await reload(); await refresh();
  }); };
  const finish = async () => { setCodes(null); await refresh(); };

  const s = status.data;
  return (
    <div className="mx-auto max-w-2xl space-y-5">
      <PageHeader title="Seguridad de la cuenta" subtitle={me?.username} />
      {me?.must_setup_2fa && !codes && (
        <div role="status" className="rounded border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900 dark:border-amber-700 dark:bg-amber-950 dark:text-amber-200">
          La institución exige la verificación en dos pasos. Configúrela para poder usar el sistema.
        </div>
      )}
      <section className="card space-y-4 p-5">
        <h2 className="flex items-center gap-2 font-semibold"><ShieldCheck size={18} />Verificación en dos pasos</h2>
        {!s ? <p className="text-sm text-slate-500">Cargando…</p> : codes ? <RecoveryCodes codes={codes} onDone={finish} /> : !s.enabled ? (
          setup ? (
            <form onSubmit={confirm} className="space-y-4">
              <ol className="list-decimal space-y-1 pl-5 text-sm">
                <li>Instale en su teléfono una aplicación de autenticación (Google Authenticator, Microsoft Authenticator, FreeOTP, Aegis…).</li>
                <li>Escanee este código QR o ingrese la clave manualmente.</li>
                <li>Escriba el código de 6 dígitos que muestra la aplicación.</li>
              </ol>
              <div className="flex flex-wrap items-center gap-5">
                <div className="rounded bg-white p-2" aria-label="Código QR de configuración" dangerouslySetInnerHTML={{ __html: setup.qr_svg }} />
                <div className="text-sm"><div className="text-slate-500">Clave manual</div><code className="break-all font-mono" data-testid="totp-secret">{setup.secret}</code></div>
              </div>
              <Field label="Código de 6 dígitos" required><input className="input max-w-40 font-mono tracking-widest" name="code" inputMode="numeric" autoComplete="one-time-code" maxLength={6} value={code} onChange={(e) => setCode(e.target.value)} required autoFocus /></Field>
              <ErrorNote>{error}</ErrorNote>
              <div className="flex gap-2"><Button variant="secondary" type="button" onClick={() => setSetup(null)}>Cancelar</Button><Button type="submit">Activar</Button></div>
            </form>
          ) : (
            <div className="space-y-3">
              <p className="text-sm">Además de la contraseña, se pedirá un código de su teléfono al iniciar sesión. Protege la cuenta aunque alguien conozca su contraseña.</p>
              <ErrorNote>{error}</ErrorNote>
              <Button onClick={start}>Configurar</Button>
            </div>
          )
        ) : (
          <div className="space-y-5">
            <p className="text-sm"><span className="font-medium text-emerald-700 dark:text-emerald-400">Activa.</span> Le quedan {s.recovery_codes_left} códigos de recuperación.</p>
            <form onSubmit={regenerate} className="flex flex-wrap items-end gap-2">
              <Field label="Código actual de la aplicación"><input className="input max-w-40 font-mono" name="regen_code" inputMode="numeric" maxLength={6} value={code} onChange={(e) => setCode(e.target.value)} required /></Field>
              <Button type="submit" variant="secondary">Generar nuevos códigos de recuperación</Button>
            </form>
            {!s.required && (
              <form onSubmit={disable} className="space-y-2 border-t border-slate-200 pt-4 dark:border-slate-700">
                <h3 className="text-sm font-semibold">Desactivar</h3>
                <div className="flex flex-wrap items-end gap-2">
                  <Field label="Contraseña"><input className="input" type="password" name="disable_password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} required /></Field>
                  <Field label="Código o código de recuperación"><input className="input max-w-48 font-mono" name="disable_code" value={code} onChange={(e) => setCode(e.target.value)} required /></Field>
                  <Button type="submit" variant="danger">Desactivar</Button>
                </div>
              </form>
            )}
            <ErrorNote>{error}</ErrorNote>
          </div>
        )}
      </section>
      {!me?.must_setup_2fa && <EmailPreferences />}
    </div>
  );
}
