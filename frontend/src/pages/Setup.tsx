import { FormEvent, useState } from "react";
import { api, ApiError } from "../api";
import { useAuth } from "../auth";
import { Button, ErrorNote, Field } from "../ui";

/** Asistente de primer inicio: crea al administrador principal. No existen credenciales predeterminadas. */
export default function Setup() {
  const { refresh } = useAuth();
  const [v, setV] = useState({ lab_name: "", app_name: "LabStock Manager", first_name: "", last_name: "", username: "", email: "", password: "", password2: "", load_base_catalogs: true });
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const set = (k: string) => (e: any) => setV((s) => ({ ...s, [k]: e.target.type === "checkbox" ? e.target.checked : e.target.value }));
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (v.password !== v.password2) return setError("Las contraseñas no coinciden.");
    setBusy(true);
    setError("");
    try {
      const { password2, ...body } = v; void password2;
      await api("/setup/", { method: "POST", body });
      await refresh();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "No fue posible completar la configuración.");
    } finally { setBusy(false); }
  };
  return (
    <div className="login-bg flex min-h-screen items-center justify-center p-4">
      <form onSubmit={submit} className="card w-full max-w-xl space-y-4 p-6">
        <div>
          <h1 className="text-xl font-semibold text-primary">Configuración inicial</h1>
          <p className="text-sm text-slate-500">Defina el laboratorio y cree la cuenta del administrador principal. Este asistente se muestra una sola vez.</p>
        </div>
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Nombre del laboratorio" required><input className="input" name="lab_name" value={v.lab_name} onChange={set("lab_name")} required autoFocus /></Field>
          <Field label="Nombre del software"><input className="input" name="app_name" value={v.app_name} onChange={set("app_name")} required /></Field>
          <Field label="Nombre"><input className="input" name="first_name" value={v.first_name} onChange={set("first_name")} /></Field>
          <Field label="Apellido"><input className="input" name="last_name" value={v.last_name} onChange={set("last_name")} /></Field>
          <Field label="Usuario administrador" required><input className="input" name="username" autoComplete="username" value={v.username} onChange={set("username")} required /></Field>
          <Field label="Correo electrónico" required><input className="input" name="email" type="email" value={v.email} onChange={set("email")} required /></Field>
          <Field label="Contraseña" required hint="Mínimo 10 caracteres; no puede ser una contraseña común."><input className="input" name="password" type="password" autoComplete="new-password" value={v.password} onChange={set("password")} required /></Field>
          <Field label="Repetir contraseña" required><input className="input" name="password2" type="password" autoComplete="new-password" value={v.password2} onChange={set("password2")} required /></Field>
        </div>
        <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={v.load_base_catalogs} onChange={set("load_base_catalogs")} />Cargar catálogos base (unidades de medida y motivos de egreso)</label>
        <ErrorNote>{error}</ErrorNote>
        <Button type="submit" disabled={busy} className="w-full">{busy ? "Configurando…" : "Crear administrador y comenzar"}</Button>
      </form>
    </div>
  );
}
