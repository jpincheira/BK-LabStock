import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "../api";
import { SearchSelect } from "../components/SearchSelect";
import { Button, ErrorNote, Field, useToast } from "../ui";

const weekdays = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"];
type Rule = { frequency: string; app: boolean; email: boolean; users: number[]; roles: number[] };
type Preferences = { enabled: boolean; time: string; days: number[]; weekly: number; events: Record<string, Rule> };
type Settings = { config: Preferences; labels: Record<string, string>; users: { id: number; username: string }[]; roles: { id: number; name: string }[] };
const endpoint = "/supply/preferences/";

export default function SupplyMessages() {
  const qc = useQueryClient();
  const toast = useToast();
  const { data, error } = useQuery({ queryKey: ["supply-preferences"], queryFn: () => api<Settings>(endpoint) });
  const [draft, set] = useState<Preferences>();
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState("");
  const v = draft ?? data?.config;
  if (!v || !data) return error ? <ErrorNote>{error.message}</ErrorNote> : <p>Cargando…</p>;
  const update = (k: string, patch: Partial<Rule>) => set({ ...v, events: { ...v.events, [k]: { ...v.events[k], ...patch } } });
  const save = async () => {
    setSaving(true); setMessage("");
    try {
      await api(endpoint, { method: "PUT", body: v });
      await qc.invalidateQueries({ queryKey: ["supply-preferences"] });
      set(undefined); toast("ok", "Preferencias guardadas.");
    } catch (e) { setMessage((e as Error).message); } finally { setSaving(false); }
  };
  return <div className="space-y-4">
    <section className="card space-y-4 p-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <label className="flex items-center gap-2 font-semibold"><input type="checkbox" checked={v.enabled} onChange={e => set({ ...v, enabled: e.target.checked })} />Activar avisos de abastecimiento</label>
        <Button disabled={!draft || saving} onClick={save}>Guardar avisos</Button>
      </div>
      <p className="text-sm text-slate-500">Las solicitudes se actualizan durante la jornada. Cada destinatario recibe un único resumen al cierre, solo si hay novedades o tareas pendientes. Se utiliza la hora local del laboratorio.</p>
      <div className="flex flex-wrap items-end gap-4">
        <Field label="Hora de corte"><input type="time" className="input" value={v.time} onChange={e => set({ ...v, time: e.target.value })} /></Field>
        <Field label="Día del resumen semanal"><select className="input" value={v.weekly} onChange={e => set({ ...v, weekly: Number(e.target.value) })}>
          {weekdays.map((d, i) => <option key={d} value={i}>{d}</option>)}</select></Field>
        <div className="flex flex-wrap gap-1">{weekdays.map((d, i) => <Button key={i} aria-pressed={v.days.includes(i)} title={d} variant={v.days.includes(i) ? "primary" : "secondary"}
          onClick={() => set({ ...v, days: v.days.includes(i) ? v.days.filter(n => n !== i) : [...v.days, i] })}>{d.slice(0, 3)}</Button>)}</div>
      </div>
      <ErrorNote>{message}</ErrorNote>
    </section>
    <section className="card divide-y divide-slate-200 dark:divide-slate-800">
      <div className="space-y-1 p-4"><h2 className="text-sm font-semibold">Frecuencia y destinatarios</h2>
        <p className="text-xs text-slate-500">Sin selección, se usan los responsables de la unidad o sección y, si no existen, quienes tengan el permiso correspondiente. Las alertas de compra requieren acceso a planificación. Para enviar correos configure SMTP.</p></div>
      {Object.entries(data.labels).map(([k, label]) => {
        const r = v.events[k];
        return <div key={k} className="grid items-center gap-3 p-3 text-sm md:grid-cols-2 xl:grid-cols-[1.2fr_1fr_1fr_1.4fr_1.4fr]">
          <b className="font-medium">{label}</b>
          <select aria-label={"Frecuencia · " + label} className="input" value={r.frequency} onChange={e => update(k, { frequency: e.target.value })}>
            <option value="off">Desactivado</option><option value="daily">Resumen diario</option>
            {k !== "pending" && <><option value="weekly">Semanal</option><option value="immediate">Inmediato</option></>}</select>
          <div className="flex gap-3">{(["app", "email"] as const).map(c => <label className="flex gap-1" key={c}>
            <input type="checkbox" checked={r[c]} disabled={r.frequency === "off"} onChange={e => update(k, { [c]: e.target.checked })} />{c === "app" ? "App" : "Correo"}</label>)}</div>
          <SearchSelect multiple ariaLabel={"Usuarios · " + label} placeholder="Usuarios" disabled={r.frequency === "off"} options={data.users.map(u => ({ value: String(u.id), label: u.username }))}
            value={r.users.map(String)} onChange={ids => update(k, { users: ids.map(Number) })} />
          <SearchSelect multiple ariaLabel={"Roles · " + label} placeholder="Roles" disabled={r.frequency === "off"} options={data.roles.map(u => ({ value: String(u.id), label: u.name }))}
            value={r.roles.map(String)} onChange={ids => update(k, { roles: ids.map(Number) })} />
        </div>;
      })}
    </section>
  </div>;
}
