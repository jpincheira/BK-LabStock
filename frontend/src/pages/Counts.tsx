import { useQuery, useQueryClient } from "@tanstack/react-query";
import { History, Plus, RotateCcw, Save, ScanBarcode, Trash2 } from "lucide-react";
import { FormEvent, KeyboardEvent, useEffect, useRef, useState } from "react";
import { api, fmtDate, fmtDateTime, fmtQty } from "../api";
import { useAuth } from "../auth";
import { useFilters, useList, useOptions } from "../hooks";
import { Button, DataTable, ErrorNote, Field, Modal, PageHeader, Pagination, StateBadge, useToast } from "../ui";

const STATUS: Record<string, [string, string]> = { in_progress: ["pending", "En conteo"], pending_approval: ["warning", "Pendiente de aprobación"], approved: ["approved", "Aprobado"], cancelled: ["inactive", "Cancelado"] };

const ITEM_STATE: Record<string, [string, string]> = {
  not_counted: ["inactive", "No contado"], counted: ["pending", "Contado"], zero: ["approved", "Cero confirmado"],
  ok: ["available", "Conforme"], short: ["expired", "Faltante"], over: ["expiring", "Sobrante"],
};
const SCOPES: [string, string][] = [["general", "General (todas las secciones)"], ["section", "Sección"], ["category", "Categoría"], ["location", "Ubicación"], ["equipment", "Equipo"], ["product", "Producto"], ["lot", "Lote"]];

function beepCount(ok: boolean) {
  try {
    const ctx = new AudioContext(); const o = ctx.createOscillator(); const g = ctx.createGain();
    o.frequency.value = ok ? 1100 : 320; g.gain.value = 0.08; o.connect(g); g.connect(ctx.destination); o.start(); o.stop(ctx.currentTime + (ok ? 0.08 : 0.25));
  } catch { /* sin audio */ }
}

function ScanHistoryDialog({ id, onClose, onChanged, editable }: { id: number; onClose: () => void; onChanged: (d: any) => void; editable: boolean }) {
  const q = useQuery({ queryKey: ["count-scans", id], queryFn: () => api<any[]>(`/physical-inventories/${id}/scans/`) });
  const [error, setError] = useState("");
  const remove = async (sc: any) => {
    if (!window.confirm(`¿Eliminar la lectura #${sc.seq} (${sc.product_name ?? sc.raw_code})? Se restará del conteo.`)) return;
    try { onChanged(await api(`/physical-inventories/${id}/scans/${sc.id}/delete/`, { method: "POST" })); q.refetch(); } catch (e) { setError((e as Error).message); }
  };
  return (
    <Modal title="Historial de escaneos" onClose={onClose} wide>
      <ErrorNote>{error}</ErrorNote>
      <DataTable rows={q.data ?? []} loading={q.isLoading} rowKey={(r: any) => r.id} empty="Aún no hay escaneos." columns={[
        { header: "#", cell: (r: any) => r.seq },
        { header: "Hora", cell: (r: any) => fmtDateTime(r.scanned_at) },
        { header: "Código", cell: (r: any) => <span className="font-mono text-xs">{r.raw_code || "(manual)"}</span> },
        { header: "Producto", cell: (r: any) => r.product_name ?? "—" },
        { header: "Lote", cell: (r: any) => r.lot ?? r.lot_number ?? "—" },
        { header: "Ubicación", cell: (r: any) => r.location_code ?? "—" },
        { header: "Cant.", className: "text-right", cell: (r: any) => fmtQty(r.quantity) },
        { header: "Usuario", cell: (r: any) => r.username },
        { header: "Estado", cell: (r: any) => <span className={r.status === "counted" ? "" : "text-slate-400"}>{r.status_label}</span> },
        ...(editable ? [{ header: "", cell: (r: any) => r.status === "counted" && <button className="text-xs text-red-600 hover:underline" onClick={() => remove(r)}>Eliminar</button> }] : []),
      ]} />
    </Modal>
  );
}

function FoundDialog({ inv, data, onClose, onDone }: { inv: any; data: any; onClose: () => void; onDone: (d: any) => void }) {
  const locations = useOptions("locations", { ...(inv.section ? { section: inv.section } : {}), is_active: true });
  const products = useOptions("products", { is_active: true }, !data?.product);
  const [v, setV] = useState<any>({ product: data?.product?.id ?? "", lot_number: data?.lot_number ?? "", expiry_date: data?.expiry_date ?? "", location: inv.location ?? "", quantity: "1", notes: "" });
  const [error, setError] = useState("");
  const save = async () => {
    try { onDone(await api(`/physical-inventories/${inv.id}/add-item/`, { method: "POST", body: { ...v, lot: data?.existing_lot ?? null, expiry_date: v.expiry_date || null } })); }
    catch (e) { setError((e as Error).message); }
  };
  return (
    <Modal title="Registrar producto encontrado" onClose={onClose}>
      <div className="space-y-3 text-sm">
        <p className="text-slate-500">Producto físicamente presente que no figuraba en el stock registrado del alcance. Se incluirá como sobrante y solo generará stock si se aprueba el ajuste.</p>
        {data?.product ? <p><b>{data.product.name}</b></p> : (
          <Field label="Producto" required><select className="input" value={v.product} onChange={(e) => setV({ ...v, product: e.target.value })}><option value="">— Seleccione —</option>{products.map((p: any) => <option key={p.id} value={p.id}>{p.internal_code} · {p.name}</option>)}</select></Field>
        )}
        <div className="grid grid-cols-2 gap-3">
          <Field label="Lote" required><input className="input" value={v.lot_number} onChange={(e) => setV({ ...v, lot_number: e.target.value })} disabled={!!data?.existing_lot} /></Field>
          <Field label="Vencimiento"><input type="date" className="input" value={v.expiry_date ?? ""} onChange={(e) => setV({ ...v, expiry_date: e.target.value })} disabled={!!data?.existing_lot} /></Field>
          <Field label="Ubicación" required><select className="input" value={v.location} onChange={(e) => setV({ ...v, location: e.target.value })}><option value="">— Seleccione —</option>{locations.map((l: any) => <option key={l.id} value={l.id}>{l.code} · {l.physical_path || l.name}</option>)}</select></Field>
          <Field label="Cantidad contada" required><input type="number" min="0" step="any" className="input" value={v.quantity} onChange={(e) => setV({ ...v, quantity: e.target.value })} /></Field>
        </div>
        <Field label="Observación"><input className="input" value={v.notes} onChange={(e) => setV({ ...v, notes: e.target.value })} /></Field>
        <ErrorNote>{error}</ErrorNote>
        <div className="flex justify-end gap-2"><Button variant="secondary" onClick={onClose}>Cancelar</Button><Button disabled={!v.location || !(v.product || data?.product) || !v.lot_number} onClick={save}>Registrar</Button></div>
      </div>
    </Modal>
  );
}

function ApproveDialog({ inv, onClose, onDone }: { inv: any; onClose: () => void; onDone: (d: any) => void }) {
  const q = useQuery({ queryKey: ["count-summary", inv.id], queryFn: () => api<any>(`/physical-inventories/${inv.id}/summary/`) });
  const [dec, setDec] = useState<Record<string, { decision: string; notes: string }>>({});
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const rows: any[] = (q.data?.rows ?? []).filter((r: any) => r.difference !== null && Number(r.difference) !== 0 && r.decision !== "excluded");
  const approve = async () => {
    setBusy(true);
    try { onDone(await api(`/physical-inventories/${inv.id}/approve/`, { method: "POST", body: { decisions: dec } })); }
    catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  };
  const t = q.data?.tally ?? {};
  return (
    <Modal title={`Aprobar inventario ${inv.number}`} onClose={onClose} wide>
      <div className="space-y-3 text-sm">
        <div className="flex flex-wrap gap-2">{Object.entries(ITEM_STATE).map(([k, [st, label]]) => t[k] ? <StateBadge key={k} state={st} label={`${label}: ${t[k]}`} /> : null)}</div>
        {q.data?.concurrent > 0 && <p className="rounded bg-blue-50 px-3 py-2 text-blue-900 dark:bg-blue-950/40 dark:text-blue-200">{q.data.concurrent} ítem(s) tuvieron movimientos mientras se contaba. La diferencia se calcula contra el stock teórico al momento del conteo, por lo que esos movimientos se conservan.</p>}
        {!rows.length ? <p>No hay diferencias: al aprobar se cierra el inventario sin ajustes.</p> : (
          <DataTable rows={rows} rowKey={(r: any) => r.item} columns={[
            { header: "Producto / lote", cell: (r: any) => <span>{r.product}<span className="block text-xs text-slate-500">Lote {r.lot} · {r.location}{r.is_unexpected ? " · encontrado" : ""}</span></span> },
            { header: "Teórico al contar", className: "text-right", cell: (r: any) => <span title={`Inicio ${fmtQty(r.expected)} · movimientos ${fmtQty(r.moved_before_count)}`}>{fmtQty(r.theoretical)}</span> },
            { header: "Físico", className: "text-right", cell: (r: any) => fmtQty(r.counted) },
            { header: "Diferencia", className: "text-right", cell: (r: any) => <b className={Number(r.difference) < 0 ? "text-red-600" : "text-blue-600"}>{Number(r.difference) > 0 ? "+" : ""}{fmtQty(r.difference)}</b> },
            { header: "Justificación", cell: (r: any) => r.justification || "—" },
            { header: "Decisión", cell: (r: any) => {
              const d = dec[r.item] ?? { decision: "approved", notes: "" };
              return (<div className="flex flex-col gap-1">
                <select className="input py-1" value={d.decision} onChange={(e) => setDec({ ...dec, [r.item]: { ...d, decision: e.target.value } })}><option value="approved">Aprobar ajuste</option><option value="rejected">Rechazar ajuste</option></select>
                {d.decision === "rejected" && <input className="input py-1" placeholder="Motivo del rechazo" value={d.notes} onChange={(e) => setDec({ ...dec, [r.item]: { ...d, notes: e.target.value } })} />}
              </div>);
            } },
          ]} />
        )}
        <ErrorNote>{error}</ErrorNote>
        <div className="flex justify-end gap-2"><Button variant="secondary" onClick={onClose}>Volver</Button><Button disabled={busy} onClick={() => { if (window.confirm("¿Aprobar? Se generarán los movimientos de ajuste aprobados; esta acción queda auditada.")) approve(); }}>Aprobar y generar ajustes</Button></div>
      </div>
    </Modal>
  );
}

function CountSheet({ id, onClose }: { id: number; onClose: () => void }) {
  const { can } = useAuth();
  const toast = useToast();
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["physical-inventory", id], queryFn: () => api(`/physical-inventories/${id}/`) });
  const [error, setError] = useState("");
  const [code, setCode] = useState("");
  const [filter, setFilter] = useState<"all" | "pending" | "diff">("all");
  const [feedback, setFeedback] = useState<{ ok: boolean; text: string } | null>(null);
  const [dialog, setDialog] = useState<null | { kind: "choose" | "found" | "history" | "approve" | "submit"; data?: any }>(null);
  const [lastItem, setLastItem] = useState<number | null>(null);
  const input = useRef<HTMLInputElement>(null);
  const inv = q.data;
  const set = (data: any) => { qc.setQueryData(["physical-inventory", id], data); setError(""); };
  const refocus = () => setTimeout(() => input.current?.focus(), 30);
  const counting = inv?.status === "in_progress" && can("counts.count");
  useEffect(() => { if (counting && !dialog) refocus(); }, [counting, dialog]);
  const save = async (item: number, patch: any) => { try { set(await api(`/physical-inventories/${id}/count/`, { method: "POST", body: { item, ...patch } })); } catch (e) { setError((e as Error).message); } };
  const act = async (action: string, msg: string, body?: any) => {
    try { set(await api(`/physical-inventories/${id}/${action}/`, { method: "POST", body })); toast("ok", msg); ["physical-inventories", "stock", "movements", "dashboard"].forEach((k) => qc.invalidateQueries({ queryKey: [k] })); return true; } catch (e) { setError((e as Error).message); return false; }
  };
  const scan = async (body: any) => {
    try {
      const r = await api(`/physical-inventories/${id}/scan/`, { method: "POST", body: { client_id: crypto.randomUUID(), ...body } });
      const res = r.scan_result; set(r);
      if (res.status === "counted" || res.status === "replay") { setFeedback({ ok: true, text: res.message }); setLastItem(res.item); beepCount(true); }
      else {
        beepCount(false); setFeedback({ ok: false, text: res.message });
        if (res.status === "choose_item" || res.status === "choose_product") setDialog({ kind: "choose", data: { ...res, code: body.code } });
        if (res.status === "unexpected") setDialog({ kind: "found", data: res });
      }
    } catch (e) { beepCount(false); setFeedback({ ok: false, text: (e as Error).message }); }
    refocus();
  };
  const onKey = (e: KeyboardEvent<HTMLInputElement>) => {
    if (e.ctrlKey && (e.key === "]" || e.code === "BracketRight")) { e.preventDefault(); setCode((c) => c + "\x1d"); return; }
    if (e.key === "Enter") { e.preventDefault(); const v = code; setCode(""); if (v.trim()) scan({ code: v }); }
  };
  if (!inv) return <Modal title="Inventario físico" onClose={onClose} wide>{q.isError ? <ErrorNote>{(q.error as Error).message}</ErrorNote> : "Cargando…"}</Modal>;
  const num = (v: any) => (v === null || v === undefined ? "" : String(Number(v)));
  const items: any[] = inv.items.filter((i: any) => filter === "all" || (filter === "pending" ? i.final_quantity === null : !inv.expected_hidden && i.difference !== null && Number(i.difference) !== 0));
  const scope = [inv.scope_label, inv.section_name, inv.location_code, inv.category_name, inv.equipment_name, inv.product_name, inv.lot_number && `Lote ${inv.lot_number}`].filter(Boolean).join(" · ");
  return (
    <Modal title={`Inventario físico ${inv.number}`} onClose={onClose} wide>
      <div className="space-y-3 text-sm">
        <div className="flex flex-wrap items-center gap-3">
          <StateBadge state={STATUS[inv.status][0]} label={STATUS[inv.status][1]} />
          <span className="text-slate-500">{scope} · {inv.blind ? "Conteo ciego" : "Conteo con stock visible"}</span>
          <span className="ml-auto text-slate-500">{inv.progress.counted} de {inv.progress.total} contados</span>
        </div>
        <div className="h-2 rounded bg-slate-200 dark:bg-slate-800"><div className="h-2 rounded bg-primary" style={{ width: `${inv.progress.total ? (inv.progress.counted / inv.progress.total) * 100 : 0}%` }} /></div>
        {inv.expected_hidden && <p className="text-slate-500">Conteo ciego: el stock registrado se muestra al finalizar el conteo.</p>}
        {counting && (
          <div className="space-y-2">
            <div className="relative">
              <ScanBarcode size={24} className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-slate-400" />
              <input ref={input} aria-label="Campo de escaneo del inventario" autoComplete="off" spellCheck={false} className="input h-14 pl-12 font-mono text-lg" placeholder="Escanee el producto (GS1, DataMatrix, EAN-13, Code128 o código interno) y presione Enter" value={code} onChange={(e) => setCode(e.target.value)} onKeyDown={onKey} />
            </div>
            {feedback && <div role="status" className={`rounded px-3 py-2 font-medium ${feedback.ok ? "bg-green-100 text-green-900 dark:bg-green-950 dark:text-green-200" : "bg-amber-100 text-amber-900 dark:bg-amber-950 dark:text-amber-200"}`}>{feedback.text}</div>}
            <div className="flex flex-wrap gap-2">
              <Button variant="secondary" onClick={async () => { try { const r = await api(`/physical-inventories/${id}/undo/`, { method: "POST" }); set(r); setFeedback({ ok: true, text: r.message }); } catch (e) { setFeedback({ ok: false, text: (e as Error).message }); } refocus(); }}><RotateCcw size={15} />Deshacer último</Button>
              <Button variant="secondary" onClick={() => setDialog({ kind: "found" })}><Plus size={15} />Producto encontrado</Button>
              <Button variant="secondary" onClick={() => setDialog({ kind: "history" })}><History size={15} />Historial de escaneos</Button>
              <Button variant="secondary" onClick={() => { toast("ok", "Avance guardado. Puede retomarlo desde Inventario físico."); refocus(); }}><Save size={15} />Guardar y continuar después</Button>
            </div>
          </div>
        )}
        <div className="flex flex-wrap items-center gap-2">
          {([["all", "Todos"], ["pending", "No contados"], ...(!inv.expected_hidden ? [["diff", "Con diferencia"]] : [])] as [typeof filter, string][]).map(([k, label]) => <button key={k} onClick={() => setFilter(k)} className={`rounded-full px-3 py-1 text-xs ${filter === k ? "bg-primary text-white" : "bg-slate-100 dark:bg-slate-800"}`}>{label}</button>)}
          <span className="flex-1" />
          <a className="text-xs text-primary underline" href={`/api/physical-inventories/${id}/export/?type=xlsx`}>Excel</a>
          <a className="text-xs text-primary underline" href={`/api/physical-inventories/${id}/export/?type=pdf`} target="_blank" rel="noreferrer">PDF</a>
        </div>
        <div className="card max-h-[45vh] overflow-auto">
          <table className="min-w-full divide-y divide-slate-200 dark:divide-slate-800">
            <thead className="sticky top-0 bg-slate-50 dark:bg-slate-900"><tr>
              <th className="th">Ubicación</th><th className="th">Producto / lote</th>
              {!inv.expected_hidden && <th className="th text-right">Registrado</th>}
              <th className="th">Físico</th><th className="th">2.º conteo</th>
              {!inv.expected_hidden && <th className="th text-right">Diferencia</th>}
              <th className="th">Estado</th><th className="th">Justificación / nota</th>
            </tr></thead>
            <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
              {items.map((i: any) => {
                const st = ITEM_STATE[i.status] ?? ["inactive", i.status_label];
                return (
                  <tr key={i.id} data-lot={i.lot_number} className={i.id === lastItem ? "outline outline-2 -outline-offset-2 outline-primary" : ""}>
                    <td className="td font-mono">{i.location_code}</td>
                    <td className="td">{i.product_name}<div className="text-xs text-slate-500">Lote {i.lot_number}{i.expiry_date && ` · vence ${fmtDate(i.expiry_date)}`}{i.is_unexpected && " · encontrado"}{i.scan_count > 0 && ` · ${i.scan_count} lectura(s)`}</div></td>
                    {!inv.expected_hidden && <td className="td text-right tabular-nums">{fmtQty(i.expected_quantity)}</td>}
                    <td className="td">{counting ? <div className="flex items-center gap-1"><input key={`c${i.counted_quantity}`} aria-label="Conteo" type="number" min="0" step="any" className="input w-24" defaultValue={num(i.counted_quantity)} onBlur={(e) => e.target.value !== num(i.counted_quantity) && e.target.value !== "" && save(i.id, { quantity: e.target.value })} />{i.counted_quantity === null && <button className="whitespace-nowrap text-xs text-slate-500 underline" onClick={() => save(i.id, { quantity: 0 })} title="Registrar que no hay unidades (cero confirmado)">Confirmar 0</button>}</div> : fmtQty(i.counted_quantity)}</td>
                    <td className="td">{counting ? <input key={`r${i.recount_quantity}`} aria-label="Segundo conteo" type="number" min="0" step="any" className="input w-24" disabled={i.counted_quantity === null} defaultValue={num(i.recount_quantity)} onBlur={(e) => e.target.value !== num(i.recount_quantity) && e.target.value !== "" && save(i.id, { recount: e.target.value })} /> : fmtQty(i.recount_quantity)}</td>
                    {!inv.expected_hidden && <td className={`td text-right font-medium tabular-nums ${Number(i.difference) < 0 ? "text-red-600" : Number(i.difference) > 0 ? "text-blue-600" : ""}`}>{i.difference === null ? "—" : `${Number(i.difference) > 0 ? "+" : ""}${fmtQty(i.difference)}`}</td>}
                    <td className="td"><StateBadge state={st[0]} label={i.status_label ?? st[1]} />{i.decision === "rejected" && <span className="block text-xs text-slate-500">Ajuste rechazado</span>}</td>
                    <td className="td">{counting ? <div className="flex items-center gap-1"><input aria-label="Justificación" className="input min-w-40" defaultValue={i.justification} onBlur={(e) => e.target.value !== i.justification && save(i.id, { justification: e.target.value })} />{i.is_unexpected && <button className="text-xs text-red-600" title="Eliminar registro" onClick={async () => { if (window.confirm("¿Eliminar este producto encontrado del conteo?")) { try { set(await api(`/physical-inventories/${id}/items/${i.id}/delete/`, { method: "POST" })); } catch (e) { setError((e as Error).message); } } }}><Trash2 size={14} /></button>}</div> : i.justification || "—"}</td>
                  </tr>
                );
              })}
              {!items.length && <tr><td colSpan={8} className="td py-6 text-center text-slate-500">{inv.items.length ? "Ningún ítem coincide con el filtro." : "No había existencias registradas en el alcance elegido. Escanee lo que encuentre."}</td></tr>}
            </tbody>
          </table>
        </div>
        {counting && <Field label="Observaciones del inventario"><input className="input" defaultValue={inv.notes} onBlur={(e) => e.target.value !== inv.notes && api(`/physical-inventories/${id}/notes/`, { method: "POST", body: { notes: e.target.value } }).then(set).catch((err) => setError(err.message))} /></Field>}
        <ErrorNote>{error}</ErrorNote>
        <div className="flex flex-wrap justify-end gap-2">
          <Button variant="secondary" onClick={onClose}>Cerrar</Button>
          {["in_progress", "pending_approval"].includes(inv.status) && can("counts.count") && <Button variant="secondary" onClick={() => { if (window.confirm("¿Cancelar el inventario? No se registrará ningún ajuste.")) act("cancel", "Inventario cancelado sin ajustes."); }}>Cancelar inventario</Button>}
          {counting && <Button onClick={() => inv.progress.pending ? setDialog({ kind: "submit" }) : act("submit", "Conteo finalizado y enviado a aprobación.")}>Finalizar conteo</Button>}
          {inv.status === "pending_approval" && can("counts.approve") && <Button variant="secondary" onClick={() => act("reopen", "Inventario reabierto para recontar.")}>Reabrir conteo</Button>}
          {inv.status === "pending_approval" && can("counts.approve") && <Button onClick={() => setDialog({ kind: "approve" })}>Revisar y aprobar</Button>}
        </div>
      </div>
      {dialog?.kind === "history" && <ScanHistoryDialog id={id} editable={counting} onClose={() => setDialog(null)} onChanged={set} />}
      {dialog?.kind === "found" && <FoundDialog inv={inv} data={dialog.data} onClose={() => setDialog(null)} onDone={(d) => { set(d); setDialog(null); toast("ok", "Producto encontrado registrado."); }} />}
      {dialog?.kind === "approve" && <ApproveDialog inv={inv} onClose={() => setDialog(null)} onDone={(d) => { set(d); setDialog(null); toast("ok", "Inventario aprobado: se registraron los ajustes aprobados."); ["physical-inventories", "stock", "movements"].forEach((k) => qc.invalidateQueries({ queryKey: [k] })); }} />}
      {dialog?.kind === "submit" && (
        <Modal title="Ítems sin contar" onClose={() => setDialog(null)}>
          <div className="space-y-3 text-sm">
            <p>Quedan <b>{inv.progress.pending}</b> ítem(s) sin contar. ¿Qué desea hacer con ellos?</p>
            <div className="flex flex-col gap-2">
              <Button variant="secondary" onClick={async () => { if (await act("submit", "Conteo finalizado: los no contados se registraron en cero.", { uncounted: "zero" })) setDialog(null); }}>Confirmarlos en cero (faltantes)</Button>
              <Button variant="secondary" onClick={async () => { if (await act("submit", "Conteo finalizado: los no contados se excluyeron del ajuste.", { uncounted: "exclude" })) setDialog(null); }}>Excluirlos del ajuste (quedan «No contado»)</Button>
              <Button variant="ghost" onClick={() => setDialog(null)}>Seguir contando</Button>
            </div>
            <ErrorNote>{error}</ErrorNote>
          </div>
        </Modal>
      )}
      {dialog?.kind === "choose" && (
        <Modal title="Elija a qué corresponde la lectura" onClose={() => { setDialog(null); }}>
          <div className="space-y-2 text-sm">
            <p>{dialog.data.message}</p>
            {dialog.data.status === "choose_product" && dialog.data.products.map((p: any) => <Button key={p.id} variant="secondary" className="w-full justify-start" onClick={() => { setDialog(null); scan({ code: dialog.data.code, product: p.id }); }}>{p.internal_code} · {p.name}</Button>)}
            {dialog.data.status === "choose_item" && dialog.data.choices.map((c: any) => <Button key={c.item} variant="secondary" className="w-full justify-start" onClick={() => { setDialog(null); scan({ code: dialog.data.code, item: c.item }); }}>Lote {c.lot} · {c.location}{c.expiry_date && ` · vence ${fmtDate(c.expiry_date)}`}{c.expected !== undefined && ` · registrado ${fmtQty(c.expected)}`}</Button>)}
            <p className="text-xs text-slate-500">El sistema no elige el lote por su vencimiento: confirme el que tiene en la mano.</p>
          </div>
        </Modal>
      )}
    </Modal>
  );
}

function Schedules() {
  const { can } = useAuth();
  const qc = useQueryClient();
  const toast = useToast();
  const list = useList<any>("count-schedules");
  const sections = useOptions("sections", { is_active: true });
  const categories = useOptions("categories");
  const [v, setV] = useState<any>(null);
  const locations = useOptions("locations", { section: v?.section, is_active: true }, !!v?.section);
  const [error, setError] = useState("");
  const rows = list.data?.results ?? [];
  const manage = can("counts.approve");
  if (!rows.length && !manage) return null;
  const save = async () => {
    try {
      const body = { ...v, location: v.location || null, category: v.category || null, interval_days: Number(v.interval_days) };
      await api(v.id ? `/count-schedules/${v.id}/` : "/count-schedules/", { method: v.id ? "PATCH" : "POST", body });
      toast("ok", "Programación guardada."); setV(null); qc.invalidateQueries({ queryKey: ["count-schedules"] });
    } catch (e) { setError((e as Error).message); }
  };
  return (
    <section className="mt-8">
      <PageHeader title="Conteos cíclicos programados" subtitle="El sistema inicia el inventario en la fecha indicada y avisa a quienes cuentan. Si el anterior sigue abierto, espera a que se cierre.">
        {manage && <Button variant="secondary" onClick={() => { setError(""); setV({ name: "", section: "", location: "", category: "", blind: true, interval_days: "30", next_date: new Date().toISOString().slice(0, 10), is_active: true }); }}><Plus size={16} />Programar conteo</Button>}
      </PageHeader>
      <DataTable rows={rows} loading={list.isLoading} rowKey={(r) => r.id} empty="No hay conteos programados." columns={[
        { header: "Nombre", cell: (r) => r.name },
        { header: "Alcance", cell: (r) => [r.section_name, r.location_code, r.category_name].filter(Boolean).join(" · ") },
        { header: "Frecuencia", cell: (r) => `Cada ${r.interval_days} días` },
        { header: "Próximo", cell: (r) => fmtDate(r.next_date) },
        { header: "Último", cell: (r) => (r.last_inventory_number ? `${r.last_inventory_number} (${r.last_inventory_status})` : "—") },
        { header: "Estado", cell: (r) => <StateBadge state={r.is_active ? "approved" : "inactive"} label={r.is_active ? "Activo" : "Pausado"} /> },
        ...(manage ? [{ header: "", className: "text-right", cell: (r: any) => <Button variant="ghost" onClick={() => { setError(""); setV({ ...r, location: r.location ?? "", category: r.category ?? "" }); }}>Editar</Button> }] : []),
      ]} />
      {v && (
        <Modal title={v.id ? "Editar conteo programado" : "Programar conteo cíclico"} onClose={() => setV(null)}>
          <div className="space-y-3">
            <Field label="Nombre" required><input name="schedule_name" className="input" value={v.name} onChange={(e) => setV({ ...v, name: e.target.value })} placeholder="Ej.: Refrigerador 1, mensual" /></Field>
            <Field label="Sección" required><select name="schedule_section" className="input" value={v.section} onChange={(e) => setV({ ...v, section: e.target.value, location: "" })}><option value="">— Seleccione —</option>{sections.map((s: any) => <option key={s.id} value={s.id}>{s.name}</option>)}</select></Field>
            <Field label="Ubicación" hint="Vacío: toda la sección."><select className="input" value={v.location} onChange={(e) => setV({ ...v, location: e.target.value })}><option value="">Todas</option>{locations.map((l: any) => <option key={l.id} value={l.id}>{l.code} · {l.physical_path || l.name}</option>)}</select></Field>
            <Field label="Categoría"><select className="input" value={v.category} onChange={(e) => setV({ ...v, category: e.target.value })}><option value="">Todas</option>{categories.map((c: any) => <option key={c.id} value={c.id}>{c.full_name}</option>)}</select></Field>
            <div className="grid grid-cols-2 gap-3">
              <Field label="Cada (días)" required><input type="number" min="1" className="input" value={v.interval_days} onChange={(e) => setV({ ...v, interval_days: e.target.value })} /></Field>
              <Field label="Próximo conteo" required><input type="date" className="input" value={v.next_date} onChange={(e) => setV({ ...v, next_date: e.target.value })} /></Field>
            </div>
            <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={v.blind} onChange={(e) => setV({ ...v, blind: e.target.checked })} />Conteo ciego</label>
            <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={v.is_active} onChange={(e) => setV({ ...v, is_active: e.target.checked })} />Activo</label>
            <ErrorNote>{error}</ErrorNote>
            <div className="flex justify-end gap-2"><Button variant="secondary" onClick={() => setV(null)}>Cancelar</Button><Button disabled={!v.name || !v.section} onClick={save}>Guardar</Button></div>
          </div>
        </Modal>
      )}
    </section>
  );
}

export default function Counts() {
  const { me, can } = useAuth();
  const qc = useQueryClient();
  const [f, setF] = useFilters("counts", { status: "", section: "", page: "1" });
  const sections = useOptions("sections", { is_active: true });
  const categories = useOptions("categories");
  const list = useList<any>("physical-inventories", f);
  const [openId, setOpenId] = useState<number | null>(null);
  const [creating, setCreating] = useState(false);
  const [v, setV] = useState<any>({ scope: "section", section: me?.default_section ? String(me.default_section) : "", location: "", category: "", equipment: "", product: "", lot: "", blind: true, notes: "" });
  const locations = useOptions("locations", { section: v.section, is_active: true }, !!v.section);
  const equipment = useOptions("option-items", { option_list__code: "equipos", is_active: true }, v.scope === "equipment");
  const products = useOptions("products", { is_active: true }, v.scope === "product" || v.scope === "lot");
  const lots = useOptions("lots", { product: v.product, in_stock: "1" }, v.scope === "lot" && !!v.product);
  const [error, setError] = useState("");
  const create = async (e: FormEvent) => {
    e.preventDefault();
    try {
      const nz = (k: string) => v[k] || null;
      const r = await api("/physical-inventories/", { method: "POST", body: { scope: v.scope, section: v.scope === "general" ? null : nz("section"), location: nz("location"), category: nz("category"), equipment: nz("equipment"), product: nz("product"), lot: nz("lot"), blind: v.blind, notes: v.notes } });
      qc.invalidateQueries({ queryKey: ["physical-inventories"] }); setCreating(false); setOpenId(r.id);
    } catch (err) { setError((err as Error).message); }
  };
  return (
    <div>
      <PageHeader title="Inventario físico" subtitle="Conteo por escaneo, conciliación y ajustes aprobados. El escaneo no mueve stock: los ajustes se generan solo al aprobar y quedan auditados.">
        {can("counts.count") && <Button onClick={() => { setError(""); setCreating(true); }}><Plus size={16} />Nuevo inventario</Button>}
      </PageHeader>
      <div className="mb-3 flex flex-wrap gap-2">
        <select className="input w-auto" value={f.section} onChange={(e) => setF({ section: e.target.value })} aria-label="Sección"><option value="">Todas las secciones</option>{sections.map((s: any) => <option key={s.id} value={s.id}>{s.name}</option>)}</select>
        <select className="input w-auto" value={f.status} onChange={(e) => setF({ status: e.target.value })} aria-label="Estado"><option value="">Todos los estados</option>{Object.entries(STATUS).map(([k, x]) => <option key={k} value={k}>{x[1]}</option>)}</select>
      </div>
      {list.isError && <ErrorNote>{(list.error as Error).message}</ErrorNote>}
      <DataTable rows={list.data?.results ?? []} loading={list.isLoading} rowKey={(r) => r.id} columns={[
        { header: "N.º", cell: (r) => <button className="font-mono text-primary hover:underline" onClick={() => setOpenId(r.id)}>{r.number}</button> },
        { header: "Inicio", cell: (r) => fmtDateTime(r.created_at) },
        { header: "Sección", cell: (r) => r.section_name },
        { header: "Alcance", cell: (r) => [r.scope_label, r.location_code, r.category_name, r.equipment_name, r.product_name, r.lot_number && `Lote ${r.lot_number}`].filter(Boolean).join(" · ") },
        { header: "Ítems", className: "text-right", cell: (r) => r.item_count },
        { header: "Responsable", cell: (r) => r.created_by_name },
        { header: "Aprobó", cell: (r) => r.approved_by_name ?? "—" },
        { header: "Estado", cell: (r) => <StateBadge state={STATUS[r.status][0]} label={STATUS[r.status][1]} /> },
      ]} />
      <Pagination page={Number(f.page)} count={list.data?.count ?? 0} onPage={(p) => setF({ page: String(p) })} />
      <Schedules />
      {creating && (
        <Modal title="Nuevo inventario físico" onClose={() => setCreating(false)}>
          <form onSubmit={create} className="space-y-3">
            <Field label="Alcance" required><select name="scope" className="input" value={v.scope} onChange={(e) => setV({ ...v, scope: e.target.value })}>{SCOPES.map(([k, label]) => <option key={k} value={k}>{label}</option>)}</select></Field>
            {v.scope !== "general" && <Field label="Sección" required={!["product", "lot"].includes(v.scope)} hint={["product", "lot"].includes(v.scope) ? "Vacío: todas las secciones a las que tiene acceso." : undefined}><select name="section" className="input" required={!["product", "lot"].includes(v.scope)} value={v.section} onChange={(e) => setV({ ...v, section: e.target.value, location: "" })}><option value="">— Seleccione —</option>{sections.map((s: any) => <option key={s.id} value={s.id}>{s.name}</option>)}</select></Field>}
            {v.scope === "location" && <Field label="Ubicación" required><select className="input" required value={v.location} onChange={(e) => setV({ ...v, location: e.target.value })}><option value="">— Seleccione —</option>{locations.map((l: any) => <option key={l.id} value={l.id}>{l.code} · {l.physical_path || l.name}</option>)}</select></Field>}
            {v.scope === "category" && <Field label="Categoría" required><select className="input" required value={v.category} onChange={(e) => setV({ ...v, category: e.target.value })}><option value="">— Seleccione —</option>{categories.map((c: any) => <option key={c.id} value={c.id}>{c.full_name}</option>)}</select></Field>}
            {v.scope === "equipment" && <Field label="Equipo" required><select className="input" required value={v.equipment} onChange={(e) => setV({ ...v, equipment: e.target.value })}><option value="">— Seleccione —</option>{equipment.map((x: any) => <option key={x.id} value={x.id}>{x.label}</option>)}</select></Field>}
            {(v.scope === "product" || v.scope === "lot") && <Field label="Producto" required><select className="input" required value={v.product} onChange={(e) => setV({ ...v, product: e.target.value, lot: "" })}><option value="">— Seleccione —</option>{products.map((p: any) => <option key={p.id} value={p.id}>{p.internal_code} · {p.name}</option>)}</select></Field>}
            {v.scope === "lot" && <Field label="Lote" required><select className="input" required value={v.lot} onChange={(e) => setV({ ...v, lot: e.target.value })}><option value="">— Seleccione —</option>{lots.map((l: any) => <option key={l.id} value={l.id}>{l.lot_number}{l.expiry_date ? ` · vence ${fmtDate(l.expiry_date)}` : ""}</option>)}</select></Field>}
            <label className="flex items-center gap-2 text-sm"><input type="checkbox" name="blind" checked={v.blind} onChange={(e) => setV({ ...v, blind: e.target.checked })} />Conteo ciego (quien cuenta no ve el stock teórico)</label>
            <p className="text-xs text-slate-500">Se toma una fotografía del stock teórico al iniciar. Los movimientos registrados durante el conteo se conservan al ajustar.</p>
            <ErrorNote>{error}</ErrorNote>
            <div className="flex justify-end gap-2"><Button variant="secondary" onClick={() => setCreating(false)}>Cancelar</Button><Button type="submit">Iniciar conteo</Button></div>
          </form>
        </Modal>
      )}
      {openId && <CountSheet id={openId} onClose={() => { setOpenId(null); qc.invalidateQueries({ queryKey: ["physical-inventories"] }); }} />}
    </div>
  );
}
