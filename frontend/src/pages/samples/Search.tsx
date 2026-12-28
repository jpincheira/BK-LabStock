import { useQuery } from "@tanstack/react-query";
import { Download, ListChecks, MapPin, ScanBarcode, Search as SearchIcon } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { api, ApiError, fmtDate, fmtDateTime } from "../../api";
import { useAuth } from "../../auth";
import { Button, DataTable, ErrorNote, Field, PageHeader, useToast } from "../../ui";
import { GuidedWithdrawal } from "./Verification";
import { download, LocationBlock, SampleStatus, useSamplesOptions } from "./common";

export const locationLink = (s: any) => s?.location ? `/muestras/racks?rack=${s.location.rack.id}&pos=${s.location.position_id}&sample=${encodeURIComponent(s.barcode)}` : "";

/** Buscar muestras: localización inmediata por código (pistola o teclado), búsqueda avanzada y búsqueda múltiple. */
export default function SearchSamples() {
  const [sp, setSp] = useSearchParams();
  const [tab, setTab] = useState<"one" | "many">(sp.get("tab") === "many" ? "many" : "one");
  return (
    <div className="max-w-6xl">
      <PageHeader title="Buscar muestras" subtitle="Digite o escanee un código para obtener su ubicación física exacta." />
      <div className="mb-3 inline-flex rounded-md border border-slate-300 dark:border-slate-700">
        <button type="button" onClick={() => { setTab("one"); setSp({}); }} className={`px-3 py-1.5 text-sm ${tab === "one" ? "bg-primary text-white" : ""}`}><SearchIcon size={14} className="mr-1 inline" />Búsqueda</button>
        <button type="button" onClick={() => { setTab("many"); setSp({ tab: "many" }); }} className={`px-3 py-1.5 text-sm ${tab === "many" ? "bg-primary text-white" : ""}`}><ListChecks size={14} className="mr-1 inline" />Búsqueda múltiple (lista de recuperación)</button>
      </div>
      {tab === "one" ? <Single /> : <Multiple />}
    </div>
  );
}

function Single() {
  const [sp, setSp] = useSearchParams();
  const o = useSamplesOptions();
  const nav = useNavigate();
  const ref = useRef<HTMLInputElement>(null);
  const [code, setCode] = useState(sp.get("code") ?? "");
  const [active, setActive] = useState(sp.get("code") ?? "");
  const [adv, setAdv] = useState({ sample_type: "", section: "", equipment: "", status: "", stored_from: "", stored_to: "", container_type: "" });
  const [showAdv, setShowAdv] = useState(false);
  useEffect(() => { ref.current?.focus(); }, []);
  const lookup = useQuery({
    queryKey: ["samples-lookup", active], enabled: !!active, retry: false,
    queryFn: async () => { try { return await api("/samples/items/lookup/", { params: { code: active } }); } catch (e) { if (e instanceof ApiError && e.status === 404) return e.data; throw e; } },
  });
  const list = useQuery({ queryKey: ["samples-list", adv, showAdv], enabled: showAdv, queryFn: () => api("/samples/items/", { params: { ...adv, limit: 200 } }) });
  const go = () => { const c = code.trim(); setActive(c); setSp(c ? { code: c } : {}); setCode(""); ref.current?.focus(); };
  const r: any = lookup.data;
  const sample = r?.sample;
  return (
    <div className="space-y-4">
      <div className="card p-4">
        <form onSubmit={(e) => { e.preventDefault(); go(); }} className="flex items-center gap-2">
          <ScanBarcode size={28} className="text-primary" aria-hidden />
          <input ref={ref} className="input h-14 flex-1 font-mono text-xl" value={code} onChange={(e) => setCode(e.target.value)} placeholder="Código de muestra, código LIS, alícuota o identificador interno" aria-label="Código de la muestra" data-testid="search-input" />
          <Button type="submit" className="h-14 px-5"><SearchIcon size={18} /> Buscar</Button>
        </form>
        <button className="mt-2 text-xs text-primary underline" onClick={() => setShowAdv(!showAdv)}>{showAdv ? "Ocultar búsqueda avanzada" : "Búsqueda avanzada por tipo, fecha, sección, unidad de almacenamiento, rack o estado"}</button>
      </div>
      {lookup.isLoading && <p className="text-slate-500">Buscando…</p>}
      {lookup.error && <ErrorNote>{(lookup.error as Error).message}</ErrorNote>}
      {r && !r.found && (
        <div className="card p-4">
          <p className="font-semibold">No hay una muestra con el código exacto «{r.code}».</p>
          {!!r.partial?.length && <><p className="mt-2 text-sm text-slate-500">Coincidencias parciales:</p>
            <ul className="mt-1 text-sm">{r.partial.map((s: any) => <li key={s.id}><button className="font-mono text-primary underline" onClick={() => { setActive(s.barcode); setSp({ code: s.barcode }); }}>{s.barcode}</button> · {s.sample_type_name} · {s.status_label}</li>)}</ul></>}
        </div>
      )}
      {sample && (
        <div className="card p-4" data-testid="search-result">
          <div className="mb-3 flex flex-wrap items-start justify-between gap-3">
            <div>
              <div className="text-xs uppercase tracking-wide text-slate-500">Código de muestra</div>
              <div className="font-mono text-3xl font-bold">{sample.barcode}</div>
              <div className="mt-1 flex flex-wrap items-center gap-2 text-sm">
                <SampleStatus s={sample} />
                {sample.sample_type_name && <span>{sample.sample_type_name}</span>}
                {sample.external_code && <span className="text-slate-500">LIS: <span className="font-mono">{sample.external_code}</span></span>}
                {sample.parent_barcode && <span className="text-slate-500">Alícuota de <button className="font-mono text-primary underline" onClick={() => { setActive(sample.parent_barcode); setSp({ code: sample.parent_barcode }); }}>{sample.parent_barcode}</button></span>}
              </div>
            </div>
            {sample.location && <Button className="py-3 text-base" onClick={() => nav(locationLink(sample))} data-testid="view-location"><MapPin size={18} /> Ver ubicación</Button>}
          </div>
          <div className="grid gap-4 lg:grid-cols-2">
            <div>
              {sample.location ? <LocationBlock loc={sample.location} /> : (
                <div className="rounded-md border border-amber-300 bg-amber-50 p-3 text-sm dark:border-amber-800 dark:bg-amber-950/40">
                  <p className="font-semibold">La muestra no está almacenada actualmente ({sample.status_label.toLowerCase()}).</p>
                  {sample.last_known_location && <p className="mt-1">Última ubicación conocida (histórica, {fmtDateTime(sample.last_known_location.at)}): {sample.last_known_location.text}</p>}
                </div>
              )}
            </div>
            <dl className="grid grid-cols-[minmax(0,11rem)_1fr] content-start gap-y-1 text-sm">
              <dt className="text-slate-500">Fecha de almacenamiento</dt><dd>{fmtDateTime(sample.stored_at)}</dd>
              <dt className="text-slate-500">Sección propietaria</dt><dd>{sample.section_name}</dd>
              <dt className="text-slate-500">Recipiente</dt><dd>{sample.container_type_name || "—"}</dd>
              <dt className="text-slate-500">Volumen</dt><dd>{sample.volume_ml ? `${sample.volume_ml} mL` : "—"}</dd>
              <dt className="text-slate-500">Eliminación programada</dt><dd>{sample.discard_due ? fmtDate(sample.discard_due) : "Indefinida"}{sample.on_hold && " · retenida"}</dd>
              <dt className="text-slate-500">Registrada por</dt><dd>{sample.created_by}</dd>
              <dt className="text-slate-500">Identificador interno</dt><dd className="font-mono text-xs">{sample.uid}</dd>
            </dl>
          </div>
          {!!r.aliquots?.length && (
            <div className="mt-4">
              <h3 className="mb-1 text-sm font-semibold">Alícuotas ({r.aliquots.length})</h3>
              <table className="min-w-full text-sm"><thead><tr><th className="th">Código</th><th className="th">Estado</th><th className="th">Ubicación</th><th className="th"></th></tr></thead>
                <tbody>{r.aliquots.map((a: any) => <tr key={a.id}><td className="td font-mono">{a.barcode}</td><td className="td"><SampleStatus s={a} /></td><td className="td text-xs">{a.location?.text ?? a.last_known_location?.text ?? "—"}</td><td className="td">{a.location && <Link className="text-primary underline" to={locationLink(a)}>Ver ubicación</Link>}</td></tr>)}</tbody></table>
            </div>
          )}
          {!!r.others?.length && <div className="mt-3 text-sm">
            <b>Otros tubos con el mismo código</b>
            {r.others.map((x: any) => <div key={x.id}>
              <button className="text-left text-primary underline" onClick={() => { setActive(x.uid); setSp({ code: x.uid }); }}>
                {x.status_label} · {x.location?.text || fmtDate(x.created_at)} · #{x.id}
              </button>
            </div>)}
          </div>}
          <SampleHistory id={sample.id} />
        </div>
      )}
      {showAdv && (
        <div className="card p-4">
          <div className="mb-3 grid gap-2 sm:grid-cols-4">
            <Field label="Tipo de muestra"><select className="input" value={adv.sample_type} onChange={(e) => setAdv({ ...adv, sample_type: e.target.value })}><option value="">Todos</option>{o?.sample_types.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}</select></Field>
            <Field label="Sección"><select className="input" value={adv.section} onChange={(e) => setAdv({ ...adv, section: e.target.value })}><option value="">Todas</option>{o?.sections.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}</select></Field>
            <Field label="Unidad de almacenamiento"><select className="input" value={adv.equipment} onChange={(e) => setAdv({ ...adv, equipment: e.target.value })}><option value="">Todos</option>{o?.equipment.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}</select></Field>
            <Field label="Estado"><select className="input" value={adv.status} onChange={(e) => setAdv({ ...adv, status: e.target.value })}><option value="">Todos</option>{o?.sample_statuses.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></Field>
            <Field label="Recipiente"><select className="input" value={adv.container_type} onChange={(e) => setAdv({ ...adv, container_type: e.target.value })}><option value="">Todos</option>{o?.container_types.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}</select></Field>
            <Field label="Almacenadas desde"><input type="date" className="input" value={adv.stored_from} onChange={(e) => setAdv({ ...adv, stored_from: e.target.value })} /></Field>
            <Field label="Hasta"><input type="date" className="input" value={adv.stored_to} onChange={(e) => setAdv({ ...adv, stored_to: e.target.value })} /></Field>
          </div>
          <DataTable rowKey={(x: any) => x.id} rows={(list.data as any)?.results ?? []} loading={list.isLoading}
            columns={[
              { header: "Código", cell: (x: any) => <button className="font-mono text-primary underline" onClick={() => { setActive(x.barcode); setSp({ code: x.barcode }); window.scrollTo(0, 0); }}>{x.barcode}</button> },
              { header: "Tipo", cell: (x: any) => x.sample_type_name },
              { header: "Estado", cell: (x: any) => <SampleStatus s={x} /> },
              { header: "Rack", cell: (x: any) => x.location?.rack?.display_name ?? "—" },
              { header: "Posición", cell: (x: any) => <span className="font-mono font-semibold">{x.position ?? "—"}</span> },
              { header: "Unidad", cell: (x: any) => x.location?.equipment?.name ?? "—" },
              { header: "Almacenada", cell: (x: any) => fmtDate(x.stored_at) },
            ]} />
        </div>
      )}
    </div>
  );
}

function SampleHistory({ id }: { id: number }) {
  const q = useQuery({ queryKey: ["samples-item", id], queryFn: () => api(`/samples/items/${id}/`) });
  const h: any[] = (q.data as any)?.history ?? [];
  if (!h.length) return null;
  return (
    <details className="mt-4">
      <summary className="cursor-pointer text-sm font-semibold">Historial de la muestra ({h.length})</summary>
      <table className="mt-2 min-w-full text-sm"><thead><tr><th className="th">Fecha</th><th className="th">Acción</th><th className="th">Usuario</th><th className="th">Desde</th><th className="th">Hacia</th><th className="th">Motivo</th></tr></thead>
        <tbody className="divide-y divide-slate-100 dark:divide-slate-800">{h.map((e) => <tr key={e.id}><td className="td whitespace-nowrap">{fmtDateTime(e.created_at)}</td><td className="td">{e.action_label}</td><td className="td">{e.user}</td><td className="td text-xs">{e.from_location}</td><td className="td text-xs">{e.to_location}</td><td className="td">{e.reason}</td></tr>)}</tbody></table>
    </details>
  );
}

function Multiple() {
  const { can } = useAuth();
  const toast = useToast();
  const [text, setText] = useState("");
  const [scan, setScan] = useState("");
  const [result, setResult] = useState<any>(null);
  const inbox = useQuery({queryKey:["lis-recovery"], queryFn:()=>api<any[]>("/lis/recovery/"), refetchInterval:60000});
  const [withdrawn, setWithdrawn] = useState<Set<number>>(new Set());
  const [guided, setGuided] = useState(false);
  const reset = () => { setGuided(false); setWithdrawn(new Set()); setResult(null); };
  const [error, setError] = useState("");
  const codes = () => text.split(/[\n,;\t]+/).map((c) => c.trim()).filter(Boolean);
  const run = async () => {
    setError("");
    reset();
    try { setResult(await api("/samples/items/retrieval/", { method: "POST", body: { codes: codes() } })); }
    catch (e) { setError((e as Error).message); }
  };
  const exp = async (output: string) => { try { await download("/samples/items/retrieval/", {}, "POST", { codes: codes(), output }); } catch (e) { toast("error", (e as Error).message); } };
  return (
    <div className="grid gap-4 lg:grid-cols-[360px_minmax(0,1fr)]">
      <div className="card space-y-3 p-4">
        {!!inbox.data?.length && <details className="rounded border p-2 text-sm">
          <summary className="cursor-pointer">LIS · solicitudes de prueba ({inbox.data.length})</summary>
          {inbox.data.map(row=><div key={row.id} className="mt-2 space-y-1 border-t pt-2">
            <div>{row.control} · {row.code} · {row.status}</div>
            <button className="mr-3 text-primary underline" onClick={()=>{reset();setText(t=>[...new Set([...t.split("\n").filter(Boolean),row.code])].join("\n"));}}>Agregar a la lista</button>
            {can("samples.withdraw") && <button className="text-primary underline" onClick={async()=>{
              try { await api("/lis/recovery/", {method:"POST",body:{id:row.id}}); await inbox.refetch(); toast("ok","Solicitud revisada. La muestra mantiene su estado."); }
              catch(e) { toast("error",(e as Error).message); }
            }}>Marcar revisada</button>}
          </div>)}
        </details>}
        <Field label="Escanee consecutivamente"><input className="input font-mono" value={scan} onChange={(e) => setScan(e.target.value)} placeholder="Código + Enter" autoFocus
          onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); if (scan.trim()) { reset(); setText((t) => (t ? t + "\n" : "") + scan.trim()); } setScan(""); } }} /></Field>
        <Field label={`O pegue una lista de códigos (${codes().length})`}><textarea className="input font-mono" rows={12} value={text} onChange={(e) => { reset(); setText(e.target.value); }} placeholder={"3213401\n3213402\n…"} /></Field>
        <ErrorNote>{error}</ErrorNote>
        <div className="flex gap-2"><Button onClick={run} disabled={!codes().length}>Generar lista de recuperación</Button><Button variant="secondary" onClick={() => { setText(""); reset(); }}>Limpiar</Button></div>
      </div>
      <div className="card p-4">
        {!result ? <p className="text-sm text-slate-500">La lista agrupa las muestras por unidad de almacenamiento, compartimento y rack, para abrir cada refrigerador o congelador una sola vez.</p> : (
          <div className="space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <p className="text-sm">{result.found} de {result.requested} muestras ubicadas · {result.groups.length} rack(s)</p>
              {can("samples.export") && <div className="flex gap-2"><Button variant="secondary" onClick={() => exp("pdf")}><Download size={14} /> PDF</Button><Button variant="secondary" onClick={() => exp("xlsx")}>Excel</Button><Button variant="secondary" onClick={() => exp("csv")}>CSV</Button></div>}
            </div>
            {can("samples.withdraw") && !!result.found && !guided && <Button variant="secondary" onClick={() => setGuided(true)}>Iniciar retiro guiado</Button>}
            {guided && <GuidedWithdrawal items={result.groups.flatMap((g: any) => g.samples).filter((s: any) => !withdrawn.has(s.id))}
              onDone={id => setWithdrawn(old => new Set(old).add(id))} />}
            {result.groups.map((g: any) => (
              <div key={g.rack.id} className="rounded-md border border-slate-200 p-3 dark:border-slate-800">
                <div className="text-sm font-semibold">{g.equipment?.name} {g.temperature && `(${g.temperature})`} {g.compartments.length ? `› ${g.compartments.join(" › ")}` : ""}</div>
                <div className="mb-1 text-xs text-slate-500">Rack {g.rack.display_name} · <Link className="text-primary underline" to={`/muestras/racks?rack=${g.rack.id}`}>ver rack</Link></div>
                <div className="flex flex-wrap gap-1.5">{g.samples.map((s: any) => <span key={s.id} className={"rounded px-2 py-0.5 text-xs " + (withdrawn.has(s.id) ? "bg-emerald-100 text-emerald-900" : "bg-blue-50 dark:bg-blue-950")}>{withdrawn.has(s.id) && "✓ Retirada · "}<b className="font-mono">{s.position}</b> · <span className="font-mono">{s.barcode}</span></span>)}</div>
              </div>
            ))}
            {!!result.not_stored.length && <div className="text-sm text-amber-700 dark:text-amber-400">No almacenadas: {result.not_stored.map((s: any) => `${s.barcode} (${s.status_label})`).join(", ")}</div>}
            {!!result.missing.length && <div className="text-sm text-red-700 dark:text-red-400">No encontradas: {result.missing.join(", ")}</div>}
          </div>
        )}
      </div>
    </div>
  );
}
