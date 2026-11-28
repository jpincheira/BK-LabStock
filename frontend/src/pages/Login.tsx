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
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      await api("/auth/login/", { method: "POST", body: { username, password } });
      await refresh();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "No fue posible iniciar sesión.");
    } finally { setBusy(false); }
  };
  return (
    <div className="flex min-h-screen items-center justify-center p-4">
      <form onSubmit={submit} className="card w-full max-w-sm space-y-4 p-6">
        <div>
          <h1 className="text-xl font-semibold text-primary">{info.app_name}</h1>
          <p className="text-sm text-slate-500">{info.lab_name || "Gestión de inventario de laboratorio clínico"}</p>
        </div>
        <Field label="Usuario"><input className="input" name="username" autoFocus autoComplete="username" value={username} onChange={(e) => setUsername(e.target.value)} required /></Field>
        <Field label="Contraseña"><input className="input" name="password" type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} required /></Field>
        <ErrorNote>{error}</ErrorNote>
        <Button type="submit" disabled={busy} className="w-full">{busy ? "Ingresando…" : "Ingresar"}</Button>
        <p className="text-center text-xs text-slate-400">Versión {info.version}</p>
      </form>
    </div>
  );
}
