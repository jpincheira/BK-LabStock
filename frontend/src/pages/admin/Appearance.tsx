/** Terminología, menú, tema, ajustes por sección e integraciones (36.6, 36.14, 36.16). */
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus } from "lucide-react";
import { useEffect, useState } from "react";
import { api, upload } from "../../api";
import { applyTheme, INSTITUTIONAL_THEME, Personalization } from "../../custom";
import { useOptions } from "../../hooks";
import { LOCKED_ROUTES, NAV } from "../../nav";
import { Button, Field, useToast } from "../../ui";

function useSettings() {
  const qc = useQueryClient();
  const toast = useToast();
  const q = useQuery({ queryKey: ["personalization"], queryFn: () => api<Personalization>("/personalization/") });
  const save = async (patch: Partial<Personalization>, reason = "") => {
    try {
      const r = await api<Personalization>("/personalization/", { method: "PUT", body: { ...patch, reason } });
      qc.setQueryData(["personalization"], r);
      toast("ok", "Cambios guardados.");
      return true;
    } catch (e) { toast("error", (e as Error).message); return false; }
  };
  return { data: q.data, save };
}

const SUGGESTED = ["Producto", "Reactivo", "Lote", "Sección", "Ubicación", "Proveedor", "Consumo", "Ingreso", "Inventario", "Bodega"];

export function Terminology() {
  const { data, save } = useSettings();
  const [rows, setRows] = useState<[string, string][]>([]);
  const [reason, setReason] = useState("");
  useEffect(() => { if (data) setRows(Object.entries(data.terminology ?? {})); }, [data]);
  return (
    <div className="max-w-2xl space-y-3">
      <p className="text-sm text-slate-500">Reemplace los nombres de la interfaz por los que usa su laboratorio (p. ej. «Producto» por «Insumo»). Se aplica al menú, títulos, columnas y etiquetas de los formularios; los plurales simples se ajustan solos.</p>
      {rows.map(([a, b], i) => (
        <div key={i} className="flex gap-2">
          <input className="input" list="terms" placeholder="Término del sistema" value={a} aria-label="Término del sistema" onChange={(e) => setRows(rows.map((r, j) => (j === i ? [e.target.value, r[1]] : r)))} />
          <span className="self-center">→</span>
          <input className="input" placeholder="Término del laboratorio" value={b} aria-label="Término propio" onChange={(e) => setRows(rows.map((r, j) => (j === i ? [r[0], e.target.value] : r)))} />
          <Button variant="ghost" onClick={() => setRows(rows.filter((_, j) => j !== i))} aria-label="Quitar">×</Button>
        </div>
      ))}
      <datalist id="terms">{SUGGESTED.map((s) => <option key={s} value={s} />)}</datalist>
      <Button variant="secondary" onClick={() => setRows([...rows, ["", ""]])}><Plus size={14} />Agregar término</Button>
      <Field label="Motivo del cambio"><input className="input" value={reason} onChange={(e) => setReason(e.target.value)} /></Field>
      <Button onClick={() => save({ terminology: Object.fromEntries(rows.filter(([a, b]) => a.trim() && b.trim())) }, reason)}>Guardar terminología</Button>
    </div>
  );
}

export function MenuModules() {
  const { data, save } = useSettings();
  const roles = useOptions("roles");
  const [cfg, setCfg] = useState<Personalization["modules"]>({});
  const [reason, setReason] = useState("");
  useEffect(() => { if (data) setCfg(data.modules ?? {}); }, [data]);
  const set = (to: string, patch: any) => setCfg((c) => ({ ...c, [to]: { ...(c[to] ?? {}), ...patch } }));
  return (
    <div className="space-y-3">
      <p className="text-sm text-slate-500">Active o desactive módulos, cámbieles el nombre, el orden dentro de su grupo o restrinja quién los ve en el menú (además de los permisos). La configuración y la personalización no pueden desactivarse.</p>
      <div className="card overflow-x-auto">
        <table className="min-w-full text-sm">
          <thead><tr><th className="th">Módulo</th><th className="th">Activo</th><th className="th">Nombre en el menú</th><th className="th">Orden</th><th className="th">Solo para roles</th></tr></thead>
          <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
            {NAV.flatMap((g) => g.items.map((i, idx) => ({ ...i, group: g.group, idx }))).map((i) => {
              const c = cfg[i.to] ?? {};
              const locked = LOCKED_ROUTES.includes(i.to);
              return (
                <tr key={i.to}>
                  <td className="td"><span className="text-xs text-slate-500">{i.group} ›</span> {i.label}</td>
                  <td className="td"><input type="checkbox" disabled={locked} checked={c.enabled !== false} onChange={(e) => set(i.to, { enabled: e.target.checked })} aria-label={`Activar ${i.label}`} /></td>
                  <td className="td"><input className="input" placeholder={i.label} value={c.label ?? ""} onChange={(e) => set(i.to, { label: e.target.value || undefined })} aria-label={`Nombre de ${i.label}`} /></td>
                  <td className="td"><input className="input w-20" type="number" placeholder={String(i.idx * 10)} value={c.position ?? ""} onChange={(e) => set(i.to, { position: e.target.value === "" ? undefined : Number(e.target.value) })} aria-label={`Orden de ${i.label}`} /></td>
                  <td className="td">
                    <select multiple disabled={locked} className="input h-16 w-48" value={c.roles ?? []} onChange={(e) => set(i.to, { roles: [...e.target.selectedOptions].map((o) => o.value) })} aria-label={`Roles de ${i.label}`}>
                      {roles.map((r: any) => <option key={r.code} value={r.code}>{r.name}</option>)}
                    </select>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <Field label="Motivo del cambio"><input className="input max-w-xl" value={reason} onChange={(e) => setReason(e.target.value)} /></Field>
      <Button onClick={() => save({ modules: cfg }, reason)}>Guardar menú</Button>
    </div>
  );
}

function readImage(file: File, max = 300_000): Promise<string> {
  return new Promise((resolve, reject) => {
    if (file.size > max) { reject(new Error("La imagen supera los 300 KB.")); return; }
    const r = new FileReader();
    r.onload = () => resolve(String(r.result));
    r.onerror = () => reject(new Error("No fue posible leer la imagen."));
    r.readAsDataURL(file);
  });
}

type IconInfo = { url: string; mime: string; version: string; source: "custom" | "theme" | "default"; width?: number | null; height?: number | null; filename?: string };
const ICON_ACCEPT = ".png,.ico,.svg,image/png,image/x-icon,image/vnd.microsoft.icon,image/svg+xml";
const ICON_MAX = 512 * 1024;

/** Ícono del sistema: favicon, aplicación instalable, accesos directos y bandeja de Windows (1.5.0). */
export function SystemIcon() {
  const qc = useQueryClient();
  const toast = useToast();
  const q = useQuery({ queryKey: ["branding-icon"], queryFn: () => api<IconInfo>("/branding/icon/?info=1") });
  const [preview, setPreview] = useState<{ file: File; url: string } | null>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => () => { if (preview) URL.revokeObjectURL(preview.url); }, [preview]);
  const pick = (f?: File) => {
    if (!f) return;
    if (f.size > ICON_MAX) { toast("error", "El ícono no puede superar 512 KB."); return; }
    if (!/\.(png|ico|svg)$/i.test(f.name)) { toast("error", "Formato no admitido. Use PNG, ICO o SVG."); return; }
    setPreview({ file: f, url: URL.createObjectURL(f) });
  };
  const refresh = (info: IconInfo) => {
    qc.setQueryData(["branding-icon"], info);
    qc.invalidateQueries({ queryKey: ["public-info"] });
  };
  const saveIcon = async () => {
    if (!preview) return;
    setBusy(true);
    try {
      const form = new FormData();
      form.append("file", preview.file);
      refresh(await upload<IconInfo>("/branding/icon/", form));
      setPreview(null);
      toast("ok", "Ícono actualizado. Los navegadores pueden tardar unos minutos en mostrarlo en las pestañas abiertas.");
    } catch (e) { toast("error", (e as Error).message); } finally { setBusy(false); }
  };
  const restore = async () => {
    if (!window.confirm("¿Restablecer el ícono predeterminado? Se eliminará el ícono personalizado.")) return;
    setBusy(true);
    try { refresh(await api<IconInfo>("/branding/icon/", { method: "DELETE" })); toast("ok", "Ícono predeterminado restablecido."); }
    catch (e) { toast("error", (e as Error).message); } finally { setBusy(false); }
  };
  const info = q.data;
  const src = preview?.url ?? info?.url;
  return (
    <div className="card max-w-3xl space-y-3 p-4">
      <div>
        <h3 className="font-semibold">Ícono del sistema</h3>
        <p className="text-sm text-slate-500">Se usa en la pestaña del navegador, al instalar la aplicación (PWA), en los accesos directos y en la bandeja de Windows. Es independiente del logo. PNG, ICO o SVG con transparencia; cuadrado, entre 16 y 1024 px (recomendado 256 × 256 o SVG) y hasta 512 KB. Los SVG se revisan y se rechazan si contienen scripts o referencias externas.</p>
      </div>
      <div className="flex flex-wrap items-end gap-5">
        {src && [16, 32, 64].map((s) => (
          <div key={s} className="text-center text-xs text-slate-500">
            <div className="flex items-center justify-center rounded border border-dashed border-slate-300 bg-[conic-gradient(#eee_25%,#fff_0_50%,#eee_0_75%,#fff_0)] bg-[length:10px_10px] p-2" style={{ width: s + 18, height: s + 18 }}>
              <img src={src} alt={`Vista previa ${s} px`} width={s} height={s} />
            </div>{s} px
          </div>
        ))}
        {src && (
          <div className="text-xs text-slate-500">
            <div className="flex w-56 items-center gap-2 rounded-t-md border border-b-0 border-slate-300 bg-white px-2 py-1.5 text-slate-700 dark:bg-slate-800 dark:text-slate-200"><img src={src} alt="" width={16} height={16} /><span className="truncate">BK-LabStock</span></div>
            Pestaña del navegador
          </div>
        )}
      </div>
      <p className="text-xs text-slate-500">
        {preview ? <>Vista previa de <b>{preview.file.name}</b> (sin guardar).</>
          : info?.source === "custom" ? <>Ícono personalizado{info.filename ? `: ${info.filename}` : ""}{info.width ? ` (${info.width} × ${info.height})` : ""}.</>
          : info?.source === "theme" ? "Ícono cargado en una versión anterior (favicon del tema)."
          : "Ícono predeterminado de BK-LabStock."}
      </p>
      <div className="flex flex-wrap items-center gap-2">
        <label className="cursor-pointer rounded-md border border-slate-300 px-3 py-1.5 text-sm hover:bg-slate-50 dark:border-slate-700 dark:hover:bg-slate-800">
          {info?.source === "default" ? "Seleccionar ícono…" : "Reemplazar ícono…"}
          <input type="file" className="hidden" accept={ICON_ACCEPT} onChange={(e) => { pick(e.target.files?.[0]); e.target.value = ""; }} />
        </label>
        {preview && <Button onClick={saveIcon} disabled={busy}>Guardar ícono</Button>}
        {preview && <Button variant="ghost" onClick={() => setPreview(null)}>Descartar</Button>}
        {!preview && info && info.source !== "default" && <Button variant="secondary" onClick={restore} disabled={busy}>Eliminar y restablecer predeterminado</Button>}
      </div>
    </div>
  );
}

const DEFAULT_COLORS = { secondary_color: "#1fa0d8", navy_color: "#002e5a", accent_color: "#1fa0d8" };

export function Theme() {
  const { data, save } = useSettings();
  const qc = useQueryClient();
  const toast = useToast();
  const [theme, setTheme] = useState<Personalization["theme"]>({});
  const [tours, setTours] = useState(true);
  useEffect(() => { if (data) { setTheme(data.theme ?? {}); setTours(data.tours_enabled !== false); } }, [data]);
  const set = (k: string, v: any) => setTheme((t) => { const n = { ...t, [k]: v }; applyTheme(n); return n; });
  const img = async (k: "logo", f?: File) => { if (!f) return; try { set(k, await readImage(f)); } catch (e) { toast("error", (e as Error).message); } };
  const institutional = async () => {
    if (!window.confirm("¿Aplicar el tema institucional? Se restablecen el color principal (azul #3368C6), el secundario, la barra lateral azul marino y el acento. El logo, el ícono, la densidad y el tamaño de letra se conservan.")) return;
    try {
      await api("/settings/", { method: "PUT", body: { primary_color: INSTITUTIONAL_THEME.primary_color } });
      document.documentElement.style.setProperty("--primary", "51 104 198");
      const { primary_color: _p, ...rest } = INSTITUTIONAL_THEME;
      const next = { ...theme, ...rest };
      for (const k of ["secondary_color", "navy_color", "accent_color"] as const) delete (next as any)[k];
      setTheme(next); applyTheme(next);
      await save({ theme: next, tours_enabled: tours }, "Aplicar tema institucional");
      ["settings", "public-info"].forEach((k) => qc.invalidateQueries({ queryKey: [k] }));
    } catch (e) { toast("error", (e as Error).message); }
  };
  const color = (k: keyof typeof DEFAULT_COLORS, label: string, hint?: string) => (
    <Field label={label} hint={hint}>
      <div className="flex items-center gap-2">
        <input type="color" className="h-10 w-20" value={(theme as any)[k] || DEFAULT_COLORS[k]} onChange={(e) => set(k, e.target.value)} />
        {(theme as any)[k] && <button type="button" className="text-xs text-slate-500 underline" onClick={() => set(k, "")}>Usar el institucional</button>}
      </div>
    </Field>
  );
  return (
    <div className="space-y-4">
      <SystemIcon />
      <div className="card flex max-w-3xl flex-wrap items-center justify-between gap-3 p-4">
        <div className="flex items-center gap-3">
          <div className="flex overflow-hidden rounded border border-slate-200" aria-hidden>{["#002e5a", "#3368c6", "#1fa0d8", "#f4f8ff"].map((c) => <span key={c} className="h-8 w-6" style={{ background: c }} />)}</div>
          <div><div className="font-medium">Tema institucional BK-Lab</div><p className="text-xs text-slate-500">Azules de bklab.cl. Los colores de estado (verde, ámbar, rojo) no cambian.</p></div>
        </div>
        <Button variant="secondary" onClick={institutional}>Aplicar tema institucional</Button>
      </div>
      <div className="grid max-w-3xl grid-cols-1 gap-4 sm:grid-cols-2">
        <Field label="Logo institucional" hint="PNG, SVG o JPG de hasta 300 KB. Se muestra en el menú y en la pantalla de acceso.">
          <div className="flex items-center gap-3">{theme.logo && <img src={theme.logo} alt="Logo" className="max-h-12 max-w-[160px] object-contain" />}<input type="file" accept="image/*" onChange={(e) => img("logo", e.target.files?.[0])} />{theme.logo && <button className="text-xs text-red-600" onClick={() => set("logo", "")}>Quitar</button>}</div>
        </Field>
        <Field label="Barra lateral">
          <select className="input" value={theme.sidebar_style ?? "institutional"} onChange={(e) => set("sidebar_style", e.target.value)}><option value="institutional">Institucional (azul marino)</option><option value="light">Clara</option></select>
        </Field>
        {color("secondary_color", "Color secundario", "El color principal se define en Configuración.")}
        {color("navy_color", "Azul de la barra lateral")}
        {color("accent_color", "Color de acento", "Marca la opción activa del menú.")}
        <Field label="Densidad de tablas y formularios">
          <select className="input" value={theme.density ?? "normal"} onChange={(e) => set("density", e.target.value)}><option value="compact">Compacta</option><option value="normal">Normal</option><option value="comfortable">Amplia</option></select>
        </Field>
        <Field label={`Tamaño de letra: ${theme.font_scale ?? 100} %`}><input type="range" min={85} max={125} step={5} value={theme.font_scale ?? 100} onChange={(e) => set("font_scale", Number(e.target.value))} className="w-full" /></Field>
        <label className="flex items-center gap-2 self-end py-2 text-sm"><input type="checkbox" checked={!!theme.dark_default} onChange={(e) => set("dark_default", e.target.checked)} />Modo oscuro por defecto</label>
        <label className="flex items-center gap-2 text-sm sm:col-span-2"><input type="checkbox" checked={tours} onChange={(e) => setTours(e.target.checked)} />Ofrecer recorridos guiados a los usuarios nuevos</label>
        <div className="sm:col-span-2"><Button onClick={() => save({ theme, tours_enabled: tours })}>Guardar apariencia</Button></div>
      </div>
    </div>
  );
}

const OVERRIDES = [
  { key: "duplicate_scan_seconds", label: "Bloqueo de lecturas duplicadas (segundos)", type: "number" },
  { key: "auto_deduct_on_scan", label: "Descontar al leer el código", type: "bool" },
  { key: "expiry_alert_days", label: "Anticipación de alerta de vencimiento (días)", type: "number" },
  { key: "rotation_strategy", label: "Estrategia de rotación", type: "select", options: ["FEFO", "FIFO"] },
];

export function SectionSettings() {
  const { data, save } = useSettings();
  const sections = useOptions("sections");
  const [ov, setOv] = useState<Record<string, Record<string, any>>>({});
  useEffect(() => { if (data) setOv(data.section_overrides ?? {}); }, [data]);
  const set = (sid: string, k: string, v: any) => setOv((o) => { const s = { ...(o[sid] ?? {}) }; if (v === "" || v === undefined) delete s[k]; else s[k] = v; return { ...o, [sid]: s }; });
  return (
    <div className="space-y-3">
      <p className="text-sm text-slate-500">Valores propios de cada sección. Vacío: usa el valor institucional de Configuración.</p>
      <div className="card overflow-x-auto">
        <table className="min-w-full text-sm">
          <thead><tr><th className="th">Sección</th>{OVERRIDES.map((o) => <th key={o.key} className="th whitespace-normal">{o.label}</th>)}</tr></thead>
          <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
            {sections.map((s: any) => {
              const sid = String(s.id), v = ov[sid] ?? {};
              return (
                <tr key={s.id}>
                  <td className="td font-medium">{s.name}</td>
                  {OVERRIDES.map((o) => (
                    <td key={o.key} className="td">
                      {o.type === "number" ? <input className="input w-24" type="number" min={0} value={v[o.key] ?? ""} onChange={(e) => set(sid, o.key, e.target.value === "" ? "" : Number(e.target.value))} aria-label={`${o.label} de ${s.name}`} />
                        : o.type === "bool" ? <select className="input w-28" value={v[o.key] === undefined ? "" : String(v[o.key])} onChange={(e) => set(sid, o.key, e.target.value === "" ? "" : e.target.value === "true")} aria-label={`${o.label} de ${s.name}`}><option value="">Institucional</option><option value="true">Sí</option><option value="false">No</option></select>
                        : <select className="input w-28" value={v[o.key] ?? ""} onChange={(e) => set(sid, o.key, e.target.value)} aria-label={`${o.label} de ${s.name}`}><option value="">Institucional</option>{o.options!.map((x) => <option key={x}>{x}</option>)}</select>}
                    </td>
                  ))}
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <Button onClick={() => save({ section_overrides: Object.fromEntries(Object.entries(ov).filter(([, v]) => Object.keys(v).length)) })}>Guardar ajustes por sección</Button>
    </div>
  );
}

export function Integrations() {
  const { data, save } = useSettings();
  const [hosts, setHosts] = useState("");
  useEffect(() => { if (data) setHosts((data.webhook_allowlist ?? []).join("\n")); }, [data]);
  return (
    <div className="max-w-xl space-y-3">
      <Field label="Hosts autorizados para webhooks" hint="Uno por línea, sin http:// ni rutas (p. ej. lis.hospital.cl). Las automatizaciones solo pueden llamar a estos servidores.">
        <textarea className="input font-mono" rows={5} value={hosts} onChange={(e) => setHosts(e.target.value)} />
      </Field>
      <Button onClick={() => save({ webhook_allowlist: hosts.split(/\s+/).map((h) => h.trim()).filter(Boolean) })}>Guardar</Button>
      <p className="text-sm text-slate-500">Para integrar sistemas que consultan LabStock (LIS, ERP), cree un token de API con permisos acotados en Configuración › Tokens de API. La documentación de la API está en /api/docs/.</p>
    </div>
  );
}
