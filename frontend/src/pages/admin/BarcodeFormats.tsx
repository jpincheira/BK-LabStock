import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus } from "lucide-react";
import { useState } from "react";
import { api, fmtDateTime } from "../../api";
import { useList } from "../../hooks";
import { ActiveBadge, Button, DataTable, ErrorNote, Field, Modal, PageHeader, useConfirm, useToast } from "../../ui";

const FIELDS: [string, string][] = [["gtin", "GTIN"], ["ref", "Referencia"], ["lot", "Lote"], ["expiry", "Vencimiento"], ["mfg", "Fabricación"], ["serial", "N.º de serie"]];
const DATE_FORMATS = ["YYMMDD", "YYYYMMDD", "DDMMYY", "DDMMYYYY", "MMYY", "YYMM", "MMYYYY", "YYYYMM", "YYYY-MM-DD", "DD/MM/YYYY", "DD-MM-YYYY", "DD.MM.YYYY", "MM/YYYY", "YYYY/MM/DD"];
const EMPTY: any = { manufacturer: "", name: "", description: "", mode: "positions", prefix: "", suffix: "", min_length: "", max_length: "", separator: "", regex: "", date_format: "YYMMDD", priority: 100, before_gs1: false, samples: [""], is_active: true };
const DATA_LABELS: Record<string, string> = { gtin: "GTIN", reference: "Referencia", lot: "Lote", expiry_date: "Vencimiento", manufacture_date: "Fabricación", serial: "N.º de serie" };

const num = (v: any) => (v === "" || v === null || v === undefined ? null : Number(v));
function clean(v: any) {
  const out: any = { ...v, min_length: num(v.min_length), max_length: num(v.max_length), priority: Number(v.priority) || 100, samples: (v.samples ?? []).filter((x: string) => x.trim()) };
  for (const [f] of FIELDS) { out[`${f}_start`] = num(v[`${f}_start`]); out[`${f}_end`] = num(v[`${f}_end`]); }
  return out;
}

function DataView({ data }: { data: any }) {
  const entries = Object.entries(DATA_LABELS).filter(([k]) => data?.[k]);
  if (!entries.length) return <span className="text-slate-500">Sin datos extraídos</span>;
  return <dl className="grid grid-cols-2 gap-x-4 gap-y-0.5">{entries.map(([k, l]) => <div key={k} className="contents"><dt className="text-slate-500">{l}</dt><dd className="font-mono">{data[k]}</dd></div>)}</dl>;
}

/** Simulador: muestra cómo se interpretaría un código con la regla en edición y con el motor completo. */
function Simulator({ rule }: { rule?: any }) {
  const [code, setCode] = useState("");
  const [res, setRes] = useState<any>(null);
  const [error, setError] = useState("");
  const run = async () => {
    setError("");
    try {
      setRes(rule ? await api("/barcode-rules/simulate/", { method: "POST", body: { rule: clean(rule), code } }) : { engine: await api("/barcode/interpret/", { method: "POST", body: { code } }) });
    } catch (e) { setError((e as Error).message); }
  };
  const e = res?.engine;
  return (
    <div className="space-y-2 rounded-md border border-slate-200 p-3 text-sm dark:border-slate-800">
      <h3 className="font-semibold">Simulador</h3>
      <div className="flex gap-2">
        <input className="input font-mono" aria-label="Código a simular" placeholder="Pegue un código" value={code} onChange={(ev) => setCode(ev.target.value)} onKeyDown={(ev) => { if (ev.key === "Enter") { ev.preventDefault(); run(); } }} />
        <Button variant="secondary" onClick={run} disabled={!code}>Simular</Button>
      </div>
      <ErrorNote>{error}</ErrorNote>
      {res && rule && (
        <div className="rounded bg-slate-50 p-2 dark:bg-slate-900" data-testid="sim-rule">
          <div className="mb-1 font-medium">Con esta regla</div>
          {res.rule_errors?.length ? <ErrorNote>{res.rule_errors.join(" ")}</ErrorNote>
            : res.rule_matches ? <><DataView data={res.rule_result.data} />{res.rule_result.messages.map((m: any, i: number) => <p key={i} className="text-xs text-red-700">• {m.text}</p>)}</>
              : <p className="text-slate-500">El código no cumple los filtros de la regla (prefijo, sufijo, longitud o expresión).</p>}
        </div>
      )}
      {e && (
        <div className="rounded bg-slate-50 p-2 dark:bg-slate-900" data-testid="sim-engine">
          <div className="mb-1 font-medium">Con el motor completo (reglas guardadas y activas)</div>
          <p className="text-xs text-slate-500">{e.content_label} · simbología: {e.symbology?.name}{e.rule ? ` · regla ${e.rule.name} v${e.rule.version}` : ""}{e.match?.products?.length ? ` · producto: ${e.match.products.map((p: any) => p.name).join(", ")}` : " · sin producto en el catálogo"}</p>
          {e.ambiguous ? (
            <div><p className="text-amber-700">Ambiguo: {e.candidates_total} interpretaciones posibles. Las más plausibles:</p>
              <ol className="ml-5 list-decimal">{e.candidates.slice(0, 5).map((c: any) => <li key={c.index}>{c.label}</li>)}</ol></div>
          ) : <DataView data={e.data} />}
          <ul className="mt-1">{e.messages.map((m: any, i: number) => <li key={i} className={`text-xs ${m.level === "error" ? "text-red-700" : m.level === "warning" ? "text-amber-700" : "text-slate-500"}`}>• {m.text}</li>)}</ul>
        </div>
      )}
    </div>
  );
}

function RuleEditor({ rule, onClose }: { rule: any; onClose: () => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [v, setV] = useState<any>(() => ({ ...EMPTY, ...rule, samples: rule?.samples?.length ? rule.samples : [""] }));
  const [errors, setErrors] = useState<string[]>([]);
  const [warnings, setWarnings] = useState<string[]>([]);
  const set = (patch: any) => setV((x: any) => ({ ...x, ...patch }));
  const versions = useQuery({ queryKey: ["barcode-rule-versions", rule?.id], queryFn: () => api<any[]>(`/barcode-rules/${rule.id}/versions/`), enabled: !!rule?.id });
  const check = async () => { const r = await api("/barcode-rules/check/", { method: "POST", body: { rule: { ...clean(v), id: rule?.id } } }); setErrors(r.errors); setWarnings(r.warnings); };
  const save = async () => {
    setErrors([]);
    try {
      const r = rule?.id ? await api(`/barcode-rules/${rule.id}/`, { method: "PUT", body: clean(v) }) : await api("/barcode-rules/", { method: "POST", body: clean(v) });
      toast("ok", `Regla guardada (versión ${r.version}).`);
      (r.warnings ?? []).forEach((w: string) => toast("warn", w));
      qc.invalidateQueries({ queryKey: ["barcode-rules"] }); onClose();
    } catch (e: any) { setErrors(e.data?.errors ?? [e.message]); setWarnings(e.data?.warnings ?? []); }
  };
  const posLabel = v.mode === "separator" ? "N.º de segmento" : "Posición inicial";
  return (
    <Modal title={rule?.id ? `Regla «${rule.name}» · versión ${rule.version}` : "Nueva regla de formato"} onClose={onClose} wide>
      <div className="space-y-4 text-sm">
        <div className="grid gap-3 sm:grid-cols-3">
          <Field label="Fabricante" required><input className="input" name="manufacturer" value={v.manufacturer} onChange={(e) => set({ manufacturer: e.target.value })} /></Field>
          <Field label="Nombre del formato" required><input className="input" name="name" value={v.name} onChange={(e) => set({ name: e.target.value })} /></Field>
          <Field label="Modo de interpretación">
            <select className="input" name="mode" value={v.mode} onChange={(e) => set({ mode: e.target.value })}>
              <option value="positions">Posiciones fijas</option><option value="separator">Campos separados por un carácter</option><option value="regex">Expresión regular con grupos</option>
            </select>
          </Field>
          <Field label="Prefijo"><input className="input font-mono" value={v.prefix} onChange={(e) => set({ prefix: e.target.value })} /></Field>
          <Field label="Sufijo"><input className="input font-mono" value={v.suffix} onChange={(e) => set({ suffix: e.target.value })} /></Field>
          <div className="grid grid-cols-2 gap-2">
            <Field label="Longitud mínima"><input type="number" min="1" className="input" value={v.min_length ?? ""} onChange={(e) => set({ min_length: e.target.value })} /></Field>
            <Field label="Longitud máxima"><input type="number" min="1" className="input" value={v.max_length ?? ""} onChange={(e) => set({ max_length: e.target.value })} /></Field>
          </div>
          {v.mode === "separator" && <Field label="Separador" required><input className="input font-mono" value={v.separator} onChange={(e) => set({ separator: e.target.value })} placeholder="Ej.: | o *" /></Field>}
          <Field label={v.mode === "regex" ? "Expresión regular (con grupos con nombre)" : "Expresión regular (filtro opcional)"} className="sm:col-span-2" hint={v.mode === "regex" ? "Grupos: (?P<gtin>…), (?P<ref>…), (?P<lot>…), (?P<expiry>…), (?P<mfg>…), (?P<serial>…)" : "El código completo debe coincidir con la expresión."}>
            <input className="input font-mono" name="regex" value={v.regex} onChange={(e) => set({ regex: e.target.value })} />
          </Field>
          <Field label="Formato de fechas"><select className="input" value={v.date_format} onChange={(e) => set({ date_format: e.target.value })}>{DATE_FORMATS.map((f) => <option key={f}>{f}</option>)}</select></Field>
          <Field label="Prioridad" hint="Menor número = se prueba antes."><input type="number" min="1" className="input" value={v.priority} onChange={(e) => set({ priority: e.target.value })} /></Field>
          <label className="flex items-center gap-2 self-end py-2"><input type="checkbox" checked={v.before_gs1} onChange={(e) => set({ before_gs1: e.target.checked })} />Aplicar antes que GS1</label>
          <label className="flex items-center gap-2 self-end py-2"><input type="checkbox" checked={v.is_active} onChange={(e) => set({ is_active: e.target.checked })} />Activa</label>
        </div>
        {v.mode !== "regex" && (
          <div>
            <h3 className="mb-1 font-semibold">Datos a extraer</h3>
            <p className="mb-2 text-xs text-slate-500">{v.mode === "separator" ? "Indique el número de segmento (1 = el primero) tras quitar prefijo y sufijo." : "Posiciones de caracteres desde 1, inclusivas, sobre el código completo (prefijo incluido)."}</p>
            <div className="grid gap-2 sm:grid-cols-3">
              {FIELDS.map(([f, label]) => (
                <div key={f} className="flex items-end gap-2">
                  <Field label={`${label}: ${posLabel.toLowerCase()}`} className="flex-1"><input type="number" min="1" className="input" aria-label={`${label} inicio`} value={v[`${f}_start`] ?? ""} onChange={(e) => set({ [`${f}_start`]: e.target.value })} /></Field>
                  {v.mode === "positions" && <Field label="final" className="w-20"><input type="number" min="1" className="input" aria-label={`${label} final`} value={v[`${f}_end`] ?? ""} onChange={(e) => set({ [`${f}_end`]: e.target.value })} /></Field>}
                </div>
              ))}
            </div>
          </div>
        )}
        <div>
          <h3 className="mb-1 font-semibold">Códigos de ejemplo</h3>
          <p className="mb-2 text-xs text-slate-500">Al menos uno. Se usan para validar la regla y para impedir que dos reglas interpreten el mismo código de forma contradictoria.</p>
          {v.samples.map((s: string, i: number) => (
            <div key={i} className="mb-1 flex gap-2">
              <input className="input font-mono" aria-label={`Ejemplo ${i + 1}`} value={s} onChange={(e) => set({ samples: v.samples.map((x: string, j: number) => (j === i ? e.target.value : x)) })} />
              <Button variant="ghost" onClick={() => set({ samples: v.samples.filter((_: string, j: number) => j !== i) })} disabled={v.samples.length === 1}>Quitar</Button>
            </div>
          ))}
          <Button variant="ghost" onClick={() => set({ samples: [...v.samples, ""] })}>+ Agregar ejemplo</Button>
        </div>
        <Field label="Descripción"><textarea className="input" rows={2} value={v.description} onChange={(e) => set({ description: e.target.value })} /></Field>
        <Simulator rule={v} />
        {errors.length > 0 && <ErrorNote><ul className="list-disc pl-4">{errors.map((e, i) => <li key={i}>{e}</li>)}</ul></ErrorNote>}
        {warnings.length > 0 && <div className="rounded border border-amber-300 bg-amber-50 p-2 text-amber-900 dark:border-amber-700 dark:bg-amber-950 dark:text-amber-200"><ul className="list-disc pl-4">{warnings.map((w, i) => <li key={i}>{w}</li>)}</ul></div>}
        {rule?.id && (versions.data ?? []).length > 0 && (
          <details><summary className="cursor-pointer font-semibold">Versiones ({versions.data!.length})</summary>
            <ul className="mt-1 space-y-1 text-xs">{versions.data!.map((x) => <li key={x.id}>v{x.version} · {fmtDateTime(x.created_at)} · {x.username ?? "—"} <Button variant="ghost" className="py-0 text-xs" onClick={() => setV({ ...EMPTY, ...x.data, samples: x.data.samples?.length ? x.data.samples : [""] })}>Cargar en el formulario</Button></li>)}</ul>
          </details>
        )}
        <div className="flex justify-end gap-2"><Button variant="secondary" onClick={check}>Validar</Button><Button variant="secondary" onClick={onClose}>Cancelar</Button><Button onClick={save}>Guardar regla</Button></div>
      </div>
    </Modal>
  );
}

export default function BarcodeFormats() {
  const qc = useQueryClient();
  const toast = useToast();
  const list = useList<any>("barcode-rules", { page_size: 200 });
  const [ask, confirmDialog] = useConfirm();
  const [edit, setEdit] = useState<any>(null);
  const toggle = async (r: any) => {
    try { await api(`/barcode-rules/${r.id}/`, { method: "PATCH", body: { is_active: !r.is_active } }); qc.invalidateQueries({ queryKey: ["barcode-rules"] }); }
    catch (e) { toast("error", (e as Error).message); }
  };
  const remove = async (r: any) => {
    if (!(await ask(`¿Eliminar la regla «${r.name}»? Las recepciones ya registradas conservan la referencia a la versión usada en la auditoría.`))) return;
    await api(`/barcode-rules/${r.id}/`, { method: "DELETE" }); qc.invalidateQueries({ queryKey: ["barcode-rules"] });
  };
  return (
    <div>
      {confirmDialog}
      <PageHeader title="Formatos de códigos de barras" subtitle="Reglas para interpretar códigos propietarios de fabricantes que no siguen el estándar GS1.">
        <Button onClick={() => setEdit({})}><Plus size={16} />Nueva regla</Button>
      </PageHeader>
      <DataTable rows={list.data?.results ?? []} loading={list.isLoading} rowKey={(r) => r.id} empty="Sin reglas. Los códigos GS1, EAN, UPC e ITF-14 se interpretan sin configuración." columns={[
        { header: "Prioridad", className: "text-right", cell: (r) => <span className="tabular-nums">{r.priority}{r.before_gs1 && <span className="block text-xs text-slate-500">antes de GS1</span>}</span> },
        { header: "Fabricante", cell: (r) => r.manufacturer },
        { header: "Formato", cell: (r) => <div><div className="font-medium">{r.name}</div><div className="text-xs text-slate-500">{r.mode_label}{r.prefix && ` · prefijo «${r.prefix}»`}{r.min_length && ` · ${r.min_length}–${r.max_length ?? "…"} caracteres`}</div></div> },
        { header: "Versión", className: "text-right", cell: (r) => <span className="tabular-nums">{r.version}</span> },
        { header: "Modificada", cell: (r) => <span>{fmtDateTime(r.updated_at)}<span className="block text-xs text-slate-500">{r.updated_by_name}</span></span> },
        { header: "Estado", cell: (r) => <ActiveBadge active={r.is_active} /> },
        { header: "", className: "text-right", cell: (r) => <div className="flex justify-end gap-1"><Button variant="ghost" onClick={() => setEdit(r)}>Modificar</Button><Button variant="ghost" onClick={() => toggle(r)}>{r.is_active ? "Desactivar" : "Activar"}</Button><Button variant="ghost" className="text-red-700" onClick={() => remove(r)}>Eliminar</Button></div> },
      ]} />
      <div className="mt-6 max-w-3xl"><Simulator /></div>
      {edit && <RuleEditor rule={edit.id ? edit : null} onClose={() => setEdit(null)} />}
    </div>
  );
}
