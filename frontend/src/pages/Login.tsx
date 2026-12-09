import { FormEvent, useState } from "react";
import { api, ApiError } from "../api";
import { useAuth } from "../auth";
import { Button, ErrorNote, Field } from "../ui";

export default function Login() {
  const { info, refresh } = useAuth();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [needCode, setNeedCode] = useState(false);
  const [code, setCode] = useState("");
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      if (needCode) {
        await api("/auth/2fa/login/", { method: "POST", body: { code } });
      } else {
        const r = await api<any>("/auth/login/", { method: "POST", body: { username, password } });
        if (r?.code === "2fa_required") { setNeedCode(true); setPassword(""); return; }
      }
      await refresh();
    } catch (err) {
      if (err instanceof ApiError && (err.data?.code === "2fa_expired" || err.status === 429)) { setNeedCode(false); setCode(""); }
      setError(err instanceof ApiError ? err.message : "No fue posible iniciar sesión.");
    } finally { setBusy(false); }
  };
  return (
    <div className="login-bg flex min-h-screen items-center justify-center p-4">
      <form onSubmit={submit} className="card w-full max-w-sm space-y-4 p-6">
        <div>
          <h1 className="flex items-center gap-2 text-xl font-semibold text-primary">{info.icon?.url && <img src={info.icon.url} alt="" className="h-8 w-8 rounded" />}{info.app_name}</h1>
          <p className="text-sm text-slate-500">{info.lab_name || "Gestión de inventario de laboratorio clínico"}</p>
        </div>
        {needCode ? (
          <Field label="Código de verificación" hint="El código de 6 dígitos de su aplicación de autenticación, o uno de sus códigos de recuperación.">
            <input className="input font-mono tracking-widest" name="code" autoFocus inputMode="numeric" autoComplete="one-time-code" value={code} onChange={(e) => setCode(e.target.value)} required />
          </Field>
        ) : (<>
          <Field label="Usuario"><input className="input" name="username" autoFocus autoComplete="username" value={username} onChange={(e) => setUsername(e.target.value)} required /></Field>
          <Field label="Contraseña"><input className="input" name="password" type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} required /></Field>
        </>)}
        <ErrorNote>{error}</ErrorNote>
        <Button type="submit" disabled={busy} className="w-full">{busy ? "Ingresando…" : needCode ? "Verificar" : "Ingresar"}</Button>
        {needCode && <button type="button" className="w-full text-center text-sm text-slate-500 hover:underline" onClick={() => { setNeedCode(false); setCode(""); setError(""); }}>Volver</button>}
        <p className="text-center text-xs text-slate-400">Versión {info.version}</p>
      </form>
    </div>
  );
}
