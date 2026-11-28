import { useQuery, useQueryClient } from "@tanstack/react-query";
import { FormEvent, useEffect, useState } from "react";
import { api } from "../api";
import { Button, ErrorNote, Field, PageHeader, useToast } from "../ui";

export default function SettingsPage() {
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
      const body = { ...v, expiry_alert_days: Number(v.expiry_alert_days), duplicate_scan_seconds: Number(v.duplicate_scan_seconds) };
      const saved = await api("/settings/", { method: "PUT", body });
      setV(saved); setError(""); toast("ok", "Configuración guardada.");
      ["settings", "public-info", "dashboard"].forEach((k) => qc.invalidateQueries({ queryKey: [k] }));
    } catch (err) { setError((err as Error).message); }
  };
  return (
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
        </fieldset>
        <ErrorNote>{error}</ErrorNote>
        <div className="flex justify-end"><Button type="submit">Guardar configuración</Button></div>
      </div>
    </form>
  );
}
