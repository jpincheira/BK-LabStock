import { useQuery } from "@tanstack/react-query";
import { Archive, ArrowLeftRight, Download, FileText, History, Pencil, Plus, Printer, Ruler, Search } from "lucide-react";
import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api, ApiError, fmtDate, fmtDateTime } from "../../api";
import { useAuth } from "../../auth";
import { Button, DataTable, ErrorNote, Field, Modal, PageHeader, useToast } from "../../ui";
import { CreateRackForm, download, EquipmentCompartmentSelect, GridPos, LocationBlock, ModalForm, PositionPanel, RackGrid, RackStatus, useInvalidateSamples, useRackGrid, useSamplesOptions } from "./common";
import { VerifyRack } from "./Verification";
import { FILL_ORDERS, NAMINGS } from "./geometry";

export default function Racks() {
  const [sp, setSp] = useSearchParams();
  const o = useSamplesOptions();
  const { can } = useAuth();
  const [f, setF] = useState({ q: sp.get("q") ?? "", section: "", equipment: "", state: "", occupancy: "", container_type: "", include_archived: "" });
  const query = sp.get("q") ?? "";
  useEffect(() => { setF(old => ({ ...old, q: query })); }, [query]);
  const [creating, setCreating] = useState(sp.get("new") === "1");
  const racks = useQuery({ queryKey: ["samples-racks", f], queryFn: () => api<any[]>("/samples/racks/", { params: f }) });
  const selected = sp.get("rack") ? Number(sp.get("rack")) : null;
  if (selected) return <RackDetail rackId={selected} highlight={sp.get("pos") ? Number(sp.get("pos")) : null} onBack={() => setSp({})} />;
  return (
    <div>
      <PageHeader title="Racks" subtitle="Racks físicos creados a partir de plantillas, con su identificador permanente y su ubicación actual.">
        {can("organization.view") && <Link className="text-sm text-primary hover:underline" to="/organizacion/unidades">Unidades de almacenamiento</Link>}
        {can("samples.racks_create") && <Button onClick={() => setCreating(true)}><Plus size={15} /> Nuevo rack</Button>}
      </PageHeader>
      <div className="card mb-3 flex flex-wrap items-end gap-2 p-3">
        <Field label="Buscar o escanear" className="min-w-[260px] flex-1"><div className="relative"><Search size={14} className="absolute left-2.5 top-3 text-slate-400" /><input className="input pl-8" value={f.q} onChange={(e) => setF({ ...f, q: e.target.value })} placeholder="Identificador o código de barras" /></div></Field>
        <Field label="Sección"><select className="input" value={f.section} onChange={(e) => setF({ ...f, section: e.target.value })}><option value="">Todas</option>{o?.sections.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}</select></Field>
        <Field label="Unidad de almacenamiento"><select className="input" value={f.equipment} onChange={(e) => setF({ ...f, equipment: e.target.value })}><option value="">Todos</option>{o?.equipment.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}</select></Field>
        <Field label="Ocupación"><select className="input" value={f.occupancy} onChange={(e) => setF({ ...f, occupancy: e.target.value })}><option value="">Todas</option><option value="empty">Vacíos</option><option value="partial">Parcialmente ocupados</option><option value="full">Completos</option></select></Field>
        <Field label="Estado"><select className="input" value={f.state} onChange={(e) => setF({ ...f, state: e.target.value })}><option value="">Todos (sin archivados)</option>{o?.rack_states.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></Field>
      </div>
      <DataTable rowKey={(r: any) => r.id} rows={racks.data ?? []} loading={racks.isLoading}
        columns={[
          { header: "Rack", cell: (r: any) => <button className="text-left" onClick={() => setSp({ rack: String(r.id) })}><div className="font-semibold text-primary">{r.display_name}</div><div className="font-mono text-xs text-slate-500">{r.barcode}</div></button> },
          { header: "Sección propietaria", cell: (r: any) => r.section_name },
          { header: "Ubicación", cell: (r: any) => <span className="text-xs">{r.location?.text}</span> },
          { header: "Temperatura", cell: (r: any) => r.temperature || "—" },
          { header: "Dimensiones", cell: (r: any) => `${r.rows} × ${r.cols}` },
          { header: "Ocupación", cell: (r: any) => <div className="w-28"><div className="mb-0.5 text-xs">{r.summary.occupied} / {r.summary.capacity}</div><div className="h-1.5 rounded bg-slate-200 dark:bg-slate-700"><div className="h-1.5 rounded bg-blue-600" style={{ width: `${r.summary.capacity ? (r.summary.occupied * 100) / r.summary.capacity : 0}%` }} /></div></div> },
          { header: "Próxima", cell: (r: any) => <span className="font-mono">{r.summary.next_position ?? "—"}</span> },
          { header: "Estado", cell: (r: any) => <RackStatus r={r} /> },
        ]} />
      {creating && <Modal title="Nuevo rack" onClose={() => setCreating(false)} wide><CreateRackForm defaultTemplate={sp.get("template") ? Number(sp.get("template")) : undefined} onCancel={() => setCreating(false)} onCreated={(r) => { setCreating(false); setSp({ rack: String(r.id) }); }} /></Modal>}
    </div>
  );
}

/** Detalle de un rack: datos, ubicación, cuadrícula interactiva y acciones administrativas. */
export function RackDetail({ rackId, highlight, onBack, embedded }: { rackId: number; highlight?: number | null; onBack?: () => void; embedded?: boolean }) {
  const { can } = useAuth();
  const toast = useToast();
  const inv = useInvalidateSamples();
  const grid = useRackGrid(rackId);
  const [sel, setSel] = useState<GridPos | null>(null);
  const [modal, setModal] = useState<string | null>(null);
  useEffect(() => {
    if (highlight && grid.data) { const p = grid.data.positions.find((x) => x.id === highlight); if (p) setSel(p); }
  }, [highlight, grid.data]);
  const g = grid.data;
  if (!g) return <p className="text-slate-500">Cargando rack…</p>;
  const r = g.rack;
  const refresh = () => { grid.refetch(); inv(); };
  const exp = async (kind: string, output: string) => { try { await download(`/samples/export/${kind}/`, { rack: r.id, output }); } catch (e) { toast("error", (e as Error).message); } };
  const label = async () => { try { await download("/samples/labels/", {}, "POST", { kind: "rack", ids: [r.id], width_mm: 70, height_mm: 35 }); } catch (e) { toast("error", (e as Error).message); } };
  const selNow = sel ? g.positions.find((p) => p.id === sel.id) ?? null : null;
  return (
    <div>
      {!embedded && (
        <PageHeader title={r.display_name} subtitle={`${r.barcode} · ${r.section_name}`}>
          {onBack && <Button variant="secondary" onClick={onBack}>Volver</Button>}
        </PageHeader>
      )}
      {embedded && <div className="mb-2"><div className="text-lg font-semibold">{r.display_name}</div><div className="font-mono text-xs text-slate-500">{r.barcode} · {r.section_name}</div></div>}
      <div className="mb-3 flex flex-wrap gap-2">
        {can("samples.store") && r.state === "active" && r.equipment && <Link to={`/muestras/almacenar?rack=${r.id}`} className="inline-flex items-center gap-1.5 rounded-md bg-primary px-3 py-2 text-sm font-medium text-white">Almacenar muestras aquí</Link>}
        {can("samples.racks_move") && <Button variant="secondary" onClick={() => setModal("move")}><ArrowLeftRight size={14} /> {r.equipment ? "Trasladar rack" : "Asignar ubicación"}</Button>}
        {can("samples.locations_manage") && <Button variant="secondary" onClick={() => setModal("state")}><Archive size={14} /> Estado</Button>}
        {can("samples.locations_manage") && <Button variant="secondary" onClick={() => setModal("edit")}><Pencil size={14} /> Editar datos</Button>}
        {can("samples.locations_manage") && <Button variant="secondary" onClick={() => setModal("geometry")}><Ruler size={14} /> Geometría</Button>}
        {!embedded && can("samples.locations_manage") && (!r.summary.occupied || can("samples.discard")) &&
          <Button variant="danger" onClick={() => setModal("remove")}>Eliminar rack</Button>}
        {can("samples.export") && <Button variant="secondary" onClick={label}><Printer size={14} /> Etiqueta</Button>}
        {can("samples.export") && <Button variant="secondary" onClick={() => exp("map", "pdf")}><FileText size={14} /> Mapa PDF</Button>}
        {can("samples.export") && <Button variant="secondary" onClick={() => exp("rack", "xlsx")}><Download size={14} /> Contenido (Excel)</Button>}
        {can("samples.audit") && <Button variant="secondary" disabled={!!g.session} title={g.session ? "Finalice la sesión de almacenamiento" : undefined} onClick={() => setModal("check")}>Cotejo físico</Button>}
        {can("samples.audit") && <Button variant="secondary" onClick={() => setModal("history")}><History size={14} /> Historial</Button>}
      </div>
      <div className="grid gap-4 xl:grid-cols-[minmax(0,1fr)_340px]">
        <div className="card p-3">
          <RackGrid grid={g} selectedId={selNow?.id} highlightId={highlight} onSelect={setSel} />
        </div>
        <div className="space-y-3">
          <div className="card p-3 text-sm">
            <div className="mb-2 flex items-center justify-between"><RackStatus r={r} /><span className="text-xs text-slate-500">{r.fill_mode_label}</span></div>
            <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1">
              <dt className="text-slate-500">Capacidad</dt><dd>{r.summary.capacity} ({r.rows} × {r.cols})</dd>
              <dt className="text-slate-500">Ocupadas</dt><dd>{r.summary.occupied}</dd>
              <dt className="text-slate-500">Disponibles</dt><dd>{r.summary.available}</dd>
              <dt className="text-slate-500">Reservadas / bloqueadas</dt><dd>{r.summary.reserved} / {r.summary.blocked}</dd>
              <dt className="text-slate-500">Creado</dt><dd>{fmtDate(r.created_date)}</dd>
              <dt className="text-slate-500">Plantilla</dt><dd>{r.template_name ?? "—"}{r.template_version ? ` (v${r.template_version})` : ""}</dd>
              <dt className="text-slate-500">Recipiente</dt><dd>{r.container_type_name ?? "—"}</dd>
              {r.notes && <><dt className="text-slate-500">Observaciones</dt><dd>{r.notes}</dd></>}
            </dl>
            {g.session && <p className="mt-2 rounded bg-amber-50 p-2 text-xs dark:bg-amber-950/40">Sesión de almacenamiento en curso de {g.session.user} (desde {fmtDateTime(g.session.started_at)}).</p>}
          </div>
          <div className="card p-3"><LocationBlock loc={r.location} compact={false} /></div>
          {selNow && <div className="card p-3"><PositionPanel grid={g} pos={selNow} onChanged={refresh} /></div>}
        </div>
      </div>
      {modal === "move" && <MoveRackModal rack={r} onClose={() => setModal(null)} onDone={() => { setModal(null); refresh(); }} />}
      {modal === "state" && <StateModal rack={r} onClose={() => setModal(null)} onDone={() => { setModal(null); refresh(); }} />}
      {modal === "remove" && <RemoveRackModal rack={r} onClose={() => setModal(null)} onDone={() => { onBack?.(); inv(); toast("ok", "Rack eliminado."); }} />}
      {modal === "edit" && <EditRackModal rack={r} onClose={() => setModal(null)} onDone={() => { setModal(null); refresh(); }} />}
      {modal === "geometry" && <GeometryModal rack={r} geometry={g} onClose={() => setModal(null)} onDone={() => { setModal(null); refresh(); }} />}
      {modal === "check" && <VerifyRack grid={g} onClose={() => { setModal(null); refresh(); }} />}
      {modal === "history" && <RackHistory rackId={r.id} onClose={() => setModal(null)} />}
    </div>
  );
}

function MoveRackModal({ rack, onClose, onDone }: { rack: any; onClose: () => void; onDone: () => void }) {
  const toast = useToast();
  const [eq, setEq] = useState<number | null>(null);
  const [comp, setComp] = useState<number | null>(null);
  const [reason, setReason] = useState("");
  const [error, setError] = useState("");
  const [confirmTemp, setConfirmTemp] = useState<string[] | null>(null);
  const submit = async (confirm = false) => {
    setError("");
    try {
      const res = await api(`/samples/racks/${rack.id}/move/`, { method: "POST", body: { equipment: eq, compartment: comp, reason, confirm_temperature: confirm } });
      toast("ok", `Rack trasladado. ${res.movement.sample_count} muestra(s) actualizadas sin cambiar sus posiciones.`); onDone();
    } catch (e) {
      if (e instanceof ApiError && e.status === 409 && e.data?.conflicts) setConfirmTemp(e.data.conflicts);
      else setError((e as Error).message);
    }
  };
  return (
    <ModalForm title={rack.equipment ? "Trasladar rack completo" : "Asignar ubicación al rack"} onClose={onClose} onSubmit={() => submit(false)} submitLabel="Trasladar" error={error} wide>
      {rack.equipment && <p className="text-sm">Desde: <b>{rack.location.text}</b></p>}
      <EquipmentCompartmentSelect equipment={eq} compartment={comp} onChange={(a, b) => { setEq(a); setComp(b); }} />
      <Field label="Motivo" required><input className="input" value={reason} onChange={(e) => setReason(e.target.value)} required /></Field>
      <p className="text-xs text-slate-500">El identificador del rack, las posiciones de las muestras, sus fechas de almacenamiento y su historial no cambian. La ubicación consultable de todas las muestras se actualiza automáticamente.</p>
      {confirmTemp && (
        <div className="rounded-md border border-amber-300 bg-amber-50 p-3 text-sm dark:border-amber-800 dark:bg-amber-950/40">
          <p className="font-semibold">Temperatura incompatible con muestras del rack:</p>
          <ul className="list-disc pl-5">{confirmTemp.map((c) => <li key={c}>{c}</li>)}</ul>
          <Button variant="danger" className="mt-2" onClick={() => submit(true)}>Trasladar de todos modos</Button>
        </div>
      )}
    </ModalForm>
  );
}

function StateModal({ rack, onClose, onDone }: { rack: any; onClose: () => void; onDone: () => void }) {
  const o = useSamplesOptions();
  const [state, setState] = useState(rack.state === "active" ? "closed" : "active");
  const [reason, setReason] = useState("");
  const [error, setError] = useState("");
  const submit = async () => {
    try { await api(`/samples/racks/${rack.id}/state/`, { method: "POST", body: { state, reason } }); onDone(); }
    catch (e) { setError((e as Error).message); }
  };
  return (
    <ModalForm title="Cambiar estado del rack" onClose={onClose} onSubmit={submit} error={error}>
      <Field label="Nuevo estado"><select className="input" value={state} onChange={(e) => setState(e.target.value)}>{o?.rack_states.map(([k, l]) => <option key={k} value={k}>{k === "active" ? "Activo (admite nuevas muestras)" : l}</option>)}</select></Field>
      <p className="text-xs text-slate-500">«Cerrado» es una decisión voluntaria aunque queden posiciones libres; «Completo» se calcula solo. Un rack solo se archiva vacío.</p>
      <Field label="Motivo"><input className="input" value={reason} onChange={(e) => setReason(e.target.value)} /></Field>
    </ModalForm>
  );
}

function RemoveRackModal({ rack, onClose, onDone }: { rack: any; onClose: () => void; onDone: () => void }) {
  const [barcode, setBarcode] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [count] = useState(rack.summary.occupied);
  const submit = async () => {
    setBusy(true);
    try {
      await api(`/samples/racks/${rack.id}/remove/`, { method: "POST", body: { barcode: barcode.trim(), count } });
      onDone();
    } catch (e) { setError((e as Error).message); setBusy(false); }
  };
  return (
    <ModalForm title="Eliminar rack" onClose={onClose} onSubmit={submit} danger busy={busy} error={error} submitLabel="Eliminar rack y muestras">
      <p>Se eliminará <b>{rack.display_name}</b> y se marcarán como descartadas sus <b>{count} muestras</b>. Se conservará el historial. Esta acción no se puede deshacer.</p>
      <Field label={`Escriba o escanee ${rack.barcode} para confirmar`} required>
        <input className="input" required value={barcode} onChange={e => setBarcode(e.target.value)} />
      </Field>
    </ModalForm>
  );
}

function EditRackModal({ rack, onClose, onDone }: { rack: any; onClose: () => void; onDone: () => void }) {
  const [v, setV] = useState({ display_name: rack.display_name, notes: rack.notes ?? "", temperature_label: rack.temperature_label ?? "", temp_min: rack.temp_min ?? "", temp_max: rack.temp_max ?? "", fill_mode: rack.fill_mode });
  const [error, setError] = useState("");
  const submit = async () => {
    try { await api(`/samples/racks/${rack.id}/`, { method: "PATCH", body: v }); onDone(); }
    catch (e) { setError((e as Error).message); }
  };
  return (
    <ModalForm title="Datos administrativos del rack" onClose={onClose} onSubmit={submit} error={error}>
      <Field label="Nombre del rack" hint="El código de barras se conserva." required>
        <input className="input" required maxLength={160} value={v.display_name} onChange={e => setV({ ...v, display_name: e.target.value })} />
      </Field>
      <Field label="Temperatura propia del rack" hint="Vacío: se hereda del compartimento o de la unidad."><input className="input" value={v.temperature_label} onChange={(e) => setV({ ...v, temperature_label: e.target.value })} /></Field>
      <div className="grid grid-cols-2 gap-3">
        <Field label="Mínima (°C)"><input type="number" step="0.1" className="input" value={v.temp_min} onChange={(e) => setV({ ...v, temp_min: e.target.value })} /></Field>
        <Field label="Máxima (°C)"><input type="number" step="0.1" className="input" value={v.temp_max} onChange={(e) => setV({ ...v, temp_max: e.target.value })} /></Field>
      </div>
      <Field label="Estrategia de llenado"><select className="input" value={v.fill_mode} onChange={(e) => setV({ ...v, fill_mode: e.target.value })}><option value="sequential">Secuencial continuo</option><option value="reuse">Reutilización de espacios</option></select></Field>
      <Field label="Observaciones"><textarea className="input" rows={2} value={v.notes} onChange={(e) => setV({ ...v, notes: e.target.value })} /></Field>
    </ModalForm>
  );
}

function GeometryModal({ rack, geometry, onClose, onDone }: { rack: any; geometry: any; onClose: () => void; onDone: () => void }) {
  const toast = useToast();
  const cfg = { rows: rack.rows, cols: rack.cols, naming: geometry.naming, fill_order: geometry.fill_order };
  const [v, setV] = useState<any>(cfg);
  const [reason, setReason] = useState("");
  const [plan, setPlan] = useState<any>(null);
  const [error, setError] = useState("");
  const check = async () => {
    setError("");
    try { setPlan(await api(`/samples/racks/${rack.id}/geometry-plan/`, { method: "POST", body: v })); } catch (e) { setError((e as Error).message); }
  };
  const apply = async () => {
    setError("");
    try { await api(`/samples/racks/${rack.id}/geometry/`, { method: "POST", body: { ...v, reason, confirm: true } }); toast("ok", "Geometría actualizada. Las muestras conservan su fila y columna."); onDone(); }
    catch (e) { setError((e as Error).message); }
  };
  return (
    <Modal title="Migración controlada de geometría" onClose={onClose} wide>
      <div className="space-y-3">
        <p className="text-sm text-slate-600 dark:text-slate-400">No se eliminan posiciones ocupadas ni se mueven muestras: cada muestra conserva su fila y columna física. Primero revise el impacto.</p>
        <div className="grid gap-3 sm:grid-cols-4">
          <Field label="Filas"><input type="number" min={1} max={60} className="input" value={v.rows} onChange={(e) => { setV({ ...v, rows: Number(e.target.value) }); setPlan(null); }} /></Field>
          <Field label="Columnas"><input type="number" min={1} max={60} className="input" value={v.cols} onChange={(e) => { setV({ ...v, cols: Number(e.target.value) }); setPlan(null); }} /></Field>
          <Field label="Nomenclatura"><select className="input" value={v.naming} onChange={(e) => { setV({ ...v, naming: e.target.value }); setPlan(null); }}>{NAMINGS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></Field>
          <Field label="Orden de llenado"><select className="input" value={v.fill_order} onChange={(e) => { setV({ ...v, fill_order: e.target.value }); setPlan(null); }}>{FILL_ORDERS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></Field>
        </div>
        <Button variant="secondary" onClick={check}>Revisar posiciones afectadas</Button>
        {plan && (
          <div className="rounded-md border border-slate-200 p-3 text-sm dark:border-slate-800">
            <p>Capacidad: {plan.capacity_before} → <b>{plan.capacity_after}</b> · posiciones nuevas: {plan.added} · libres que se retiran: {plan.removed_free.length}</p>
            {!!plan.relabeled.length && <p className="mt-1">Cambian de nombre {plan.relabeled.length} posiciones ocupadas o reservadas (p. ej. {plan.relabeled.slice(0, 4).map((x: any) => `${x.from} → ${x.to}`).join(", ")}).</p>}
            {plan.compatible ? <p className="mt-1 font-semibold text-green-700 dark:text-green-400">Cambio compatible: ninguna muestra queda sin posición.</p> : (
              <div className="mt-1 text-red-700 dark:text-red-400"><p className="font-semibold">Incompatible. Traslade primero estas muestras:</p><ul className="list-disc pl-5">{plan.blocking.map((b: any) => <li key={b.label}>{b.label}: {b.problem}</li>)}</ul></div>
            )}
          </div>
        )}
        <Field label="Motivo del cambio" required><input className="input" value={reason} onChange={(e) => setReason(e.target.value)} /></Field>
        <ErrorNote>{error}</ErrorNote>
        <div className="flex justify-end gap-2"><Button variant="secondary" onClick={onClose}>Cancelar</Button><Button variant="danger" disabled={!plan?.compatible || !reason.trim()} onClick={apply}>Confirmar cambio</Button></div>
      </div>
    </Modal>
  );
}

function RackHistory({ rackId, onClose }: { rackId: number; onClose: () => void }) {
  const q = useQuery({ queryKey: ["samples-rack-history", rackId], queryFn: () => api<any[]>(`/samples/racks/${rackId}/history/`) });
  return (
    <Modal title="Historial del rack" onClose={onClose} wide>
      <DataTable rowKey={(m: any) => m.id} rows={q.data ?? []} loading={q.isLoading}
        columns={[
          { header: "Fecha", cell: (m: any) => fmtDateTime(m.created_at) },
          { header: "Acción", cell: (m: any) => m.action_label },
          { header: "Usuario", cell: (m: any) => m.user ?? "—" },
          { header: "Desde", cell: (m: any) => <span className="text-xs">{m.from_location || (m.data?.from ?? "")}</span> },
          { header: "Hacia", cell: (m: any) => <span className="text-xs">{m.to_location || (m.data?.to ?? "")}{m.data?.position ? ` · ${m.data.position}` : ""}</span> },
          { header: "Motivo", cell: (m: any) => m.reason },
          { header: "Muestras", cell: (m: any) => m.sample_count || "" },
        ]} />
    </Modal>
  );
}
