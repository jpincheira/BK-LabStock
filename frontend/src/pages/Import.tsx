import { useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, Download, Upload } from "lucide-react";
import { useState } from "react";
import { useSearchParams } from "react-router-dom";
import { api, upload } from "../api";
import { Button, ErrorNote, Field, PageHeader, useToast } from "../ui";

export default function ImportPage() {
  const toast = useToast();
  const qc = useQueryClient();
  const catalog = useQuery({ queryKey: ["imports"], queryFn: () => api<any[]>("/imports/") });
  const [sp] = useSearchParams();
  const [entity, setEntity] = useState(sp.get("entity") || "products");
  const [file, setFile] = useState<File | null>(null);
  const [mapping, setMapping] = useState<Record<string, string>>({});
  const [update, setUpdate] = useState(false);
  const [result, setResult] = useState<any>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const spec = (catalog.data ?? []).find((e) => e.code === entity);

  const send = async (commit: boolean, map?: Record<string, string>, f: File | null = file) => {
    if (!f) return;
    setBusy(true); setError("");
    try {
      const form = new FormData();
      form.append("file", f);
      if (map) form.append("mapping", JSON.stringify(map));
      if (commit) form.append("commit", "1");
      if (update) form.append("update_existing", "1");
      const r = await upload(`/imports/${entity}/`, form);
      setResult(r); setMapping(r.mapping);
      if (r.committed) { toast("ok", `Importación completada: ${r.created} creado(s), ${r.updated} actualizado(s).`); qc.invalidateQueries(); }
    } catch (e) { setError((e as Error).message); setResult(null); } finally { setBusy(false); }
  };
  const reset = (code = entity) => { setEntity(code); setFile(null); setResult(null); setMapping({}); setError(""); };
  const ready = result && !result.missing_columns.length && !result.errors.length && !result.committed;

  return (
    <div className="max-w-5xl">
      <PageHeader title="Importación masiva" subtitle="Desde Excel (.xlsx) o CSV. Primero se valida todo el archivo; si hay errores no se guarda nada." />
      <div className="card space-y-4 p-4">
        <div className="grid gap-3 sm:grid-cols-3">
          <Field label="1. Tipo de datos">
            <select name="entity" className="input" value={entity} onChange={(e) => reset(e.target.value)}>{(catalog.data ?? []).map((e) => <option key={e.code} value={e.code}>{e.title}</option>)}</select>
          </Field>
          <Field label="2. Plantilla">
            <div className="flex gap-2">
              <Button variant="secondary" onClick={() => window.open(`/api/imports/${entity}/?output=xlsx`)}><Download size={15} />Excel</Button>
              <Button variant="secondary" onClick={() => window.open(`/api/imports/${entity}/?output=csv`)}><Download size={15} />CSV</Button>
            </div>
          </Field>
          <Field label="3. Archivo con los datos">
            <input name="file" type="file" accept=".xlsx,.csv" className="input" onChange={(e) => { const f = e.target.files?.[0] ?? null; setFile(f); setResult(null); if (f) send(false, undefined, f); }} />
          </Field>
        </div>
        {entity === "products" && (
          <div className="space-y-1 text-sm">
            <p><strong>Secciones</strong> · Use códigos o nombres separados por punto y coma (Biología Molecular; Inmunología) o escriba Todas.</p>
            <p><strong>Ubicaciones</strong> · Indique códigos o nombres de equipos centrales o satélites (REF-C01; CONG-S02). La primera será la predeterminada. Esto no registra existencias.</p>
            <p>Al actualizar, cada lista reemplaza la anterior. Deje la celda vacía para conservarla. En productos nuevos, el valor vacío significa todas las secciones o ninguna ubicación.</p>
          </div>
        )}
        {spec?.supports_update && <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={update} onChange={(e) => { setUpdate(e.target.checked); setResult(null); }} />Actualizar los registros que ya existen (si no, se informan como duplicados)</label>}
        <ErrorNote>{error}</ErrorNote>

        {result && !result.committed && (<>
          <fieldset>
            <legend className="mb-2 text-sm font-semibold">4. Asignación de columnas</legend>
            <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
              {spec?.fields.map((fl: any) => (
                <label key={fl.key} className="text-sm"><span className="mb-0.5 block text-slate-600 dark:text-slate-400">{fl.label}{fl.required && <span className="text-red-600"> *</span>}</span>
                  <select className="input" value={mapping[fl.key] ?? ""} onChange={(e) => setMapping({ ...mapping, [fl.key]: e.target.value })}>
                    <option value="">— No importar —</option>{result.headers.filter(Boolean).map((h: string) => <option key={h} value={h}>{h}</option>)}
                  </select>
                </label>
              ))}
            </div>
            <Button variant="secondary" className="mt-2" disabled={busy} onClick={() => send(false, mapping)}>Validar nuevamente</Button>
          </fieldset>
          {result.missing_columns.length > 0 && <ErrorNote>Faltan columnas obligatorias: {result.missing_columns.join(", ")}. Asígnelas arriba o corrija el archivo.</ErrorNote>}
          {!result.missing_columns.length && (
            <div>
              <h3 className="mb-1 text-sm font-semibold">5. Resultado de la validación</h3>
              <p className="text-sm">{result.total} fila(s): <b className="text-green-700 dark:text-green-400">{result.valid} válida(s)</b>{result.errors.length > 0 && <>, <b className="text-red-700 dark:text-red-400">{result.errors.length} con errores</b></>}. Se crearían {result.created} y se actualizarían {result.updated}.</p>
              {result.errors.length > 0 && (
                <ul className="mt-2 max-h-56 overflow-y-auto rounded-md border border-red-200 bg-red-50 p-3 text-sm text-red-900 dark:border-red-900 dark:bg-red-950 dark:text-red-200">
                  {result.errors.map((e: any, i: number) => <li key={i}>{e.row ? <b>Fila {e.row}: </b> : <b>General: </b>}{e.message}</li>)}
                </ul>
              )}
              {result.preview.length > 0 && (
                <div className="mt-3 overflow-x-auto rounded-md border border-slate-200 dark:border-slate-800">
                  <table className="min-w-full text-xs"><thead className="bg-slate-50 dark:bg-slate-900"><tr>{Object.keys(result.preview[0]).map((k) => <th key={k} className="px-2 py-1 text-left">{spec?.fields.find((x: any) => x.key === k)?.label ?? k}</th>)}</tr></thead>
                    <tbody>{result.preview.map((r: any, i: number) => <tr key={i} className="border-t border-slate-100 dark:border-slate-800">{Object.values(r).map((v: any, j) => <td key={j} className="whitespace-nowrap px-2 py-1">{v}</td>)}</tr>)}</tbody></table>
                </div>
              )}
            </div>
          )}
          <div className="flex justify-end gap-2">
            <Button variant="secondary" onClick={() => reset()}>Cancelar</Button>
            <Button disabled={!ready || busy} onClick={() => send(true, mapping)}><Upload size={15} />{busy ? "Procesando…" : `Importar ${result.total} fila(s)`}</Button>
          </div>
        </>)}
        {result?.committed && (
          <div className="flex items-center justify-between rounded-md bg-green-100 p-3 text-sm text-green-900 dark:bg-green-950 dark:text-green-200">
            <span className="flex items-center gap-2"><CheckCircle2 size={18} />Importación completada: {result.created} registro(s) creado(s), {result.updated} actualizado(s).</span>
            <Button variant="secondary" onClick={() => reset()}>Importar otro archivo</Button>
          </div>
        )}
      </div>
    </div>
  );
}
