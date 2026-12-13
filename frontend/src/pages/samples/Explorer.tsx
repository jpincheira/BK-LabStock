import { useQuery } from "@tanstack/react-query";
import { Box, Building2, ChevronDown, ChevronRight, Grid3x3, Layers, Pencil, Plus, Printer, Snowflake, Thermometer } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { api, fmtQty } from "../../api";
import { useAuth } from "../../auth";
import { Button, Field, PageHeader, StateBadge, useToast } from "../../ui";
import { download, ModalForm, useInvalidateSamples, useSamplesOptions } from "./common";
import { RackDetail } from "./Racks";

type Node = { type: "node" | "equipment" | "compartment" | "rack" | "unplaced"; id: number; name: string; children?: Node[]; [k: string]: any };
const key = (n: Node) => `${n.type}:${n.id}`;

function findPath(nodes: Node[], target: string, trail: string[] = []): string[] | null {
  for (const n of nodes) {
    const here = [...trail, key(n)];
    if (key(n) === target) return here;
    const sub = n.children ? findPath(n.children, target, here) : null;
    if (sub) return sub;
  }
  return null;
}

/** Equipos y ubicaciones: navegación jerárquica, tarjetas de equipos y cuadrícula del rack con la posición resaltada. */
export default function Explorer() {
  const [sp, setSp] = useSearchParams();
  const { can } = useAuth();
  const tree = useQuery({ queryKey: ["samples-tree"], queryFn: () => api<Node[]>("/samples/tree/") });
  const cards = useQuery({ queryKey: ["samples-cards"], queryFn: () => api<any[]>("/samples/equipment/cards/") });
  const [open, setOpen] = useState<Set<string>>(() => new Set(JSON.parse(localStorage.getItem("labstock:samples-tree") || "[]")));
  const [modal, setModal] = useState<{ kind: string; data?: any } | null>(null);
  const sel = sp.get("rack") ? `rack:${sp.get("rack")}` : sp.get("equipment") ? `equipment:${sp.get("equipment")}` : sp.get("compartment") ? `compartment:${sp.get("compartment")}` : null;
  const highlight = sp.get("pos") ? Number(sp.get("pos")) : null;
  const toggle = (k: string, force?: boolean) => setOpen((s) => { const n = new Set(s); (force ?? !n.has(k)) ? n.add(k) : n.delete(k); localStorage.setItem("labstock:samples-tree", JSON.stringify([...n])); return n; });
  // «Ver ubicación»: abre el equipo, expande el compartimento y selecciona el rack.
  useEffect(() => {
    if (!sel || !tree.data) return;
    const path = findPath(tree.data, sel);
    if (path) setOpen((s) => { const n = new Set(s); path.slice(0, -1).forEach((p) => n.add(p)); return n; });
  }, [sel, tree.data]);
  const selected = useMemo(() => { if (!sel || !tree.data) return null; let found: Node | null = null; const walk = (ns: Node[]) => ns.forEach((n) => { if (key(n) === sel) found = n; if (n.children) walk(n.children); }); walk(tree.data); return found as Node | null; }, [sel, tree.data]);
  const select = (n: Node) => { if (n.type === "rack") setSp({ rack: String(n.id) }); else if (n.type === "equipment") setSp({ equipment: String(n.id) }); else if (n.type === "compartment") setSp({ compartment: String(n.id) }); toggle(key(n), true); };
  const manage = can("samples.equipment_manage");
  return (
    <div>
      <PageHeader title="Equipos y ubicaciones" subtitle="Sede, pisos, secciones, equipos, compartimentos y racks. Seleccione un rack para ver su cuadrícula.">
        {manage && <>
          <Button variant="secondary" onClick={() => setModal({ kind: "node" })}><Plus size={14} /> Nivel (sede, piso, área…)</Button>
          <Button variant="secondary" onClick={() => setModal({ kind: "equipment" })}><Plus size={14} /> Equipo</Button>
          <Button variant="secondary" onClick={() => setModal({ kind: "compartment", data: selected?.type === "equipment" ? { equipment: selected.id } : selected?.type === "compartment" ? { equipment: selected.equipment_id, parent: selected.id } : {} })}><Plus size={14} /> Compartimento</Button>
        </>}
      </PageHeader>
      <div className="grid gap-4 lg:grid-cols-[300px_minmax(0,1fr)]">
        <aside className="card max-h-[78vh] overflow-auto p-2 text-sm" aria-label="Jerarquía física">
          <button className="mb-1 w-full rounded px-2 py-1 text-left text-xs text-primary hover:bg-slate-100 dark:hover:bg-slate-800" onClick={() => setSp({})}>Ver todos los equipos</button>
          {(tree.data ?? []).map((n) => <TreeNode key={key(n)} n={n} depth={0} open={open} toggle={toggle} sel={sel} onSelect={select} />)}
          {tree.data && !tree.data.length && <p className="p-2 text-slate-500">Aún no hay ubicaciones. {manage ? "Cree una sede o un equipo." : ""}</p>}
        </aside>
        <section className="min-w-0">
          {!selected && <EquipmentCards cards={cards.data ?? []} onOpen={(id) => setSp({ equipment: String(id) })} />}
          {selected?.type === "rack" && <div className="card p-3"><RackDetail rackId={selected.id} highlight={highlight} embedded /></div>}
          {selected && (selected.type === "equipment" || selected.type === "compartment") && (
            <ContainerView n={selected} card={selected.type === "equipment" ? cards.data?.find((c) => c.id === selected.id) : null} manage={manage}
              onEdit={async () => {
                const data = await api(`/samples/${selected.type === "equipment" ? "equipment" : "compartments"}/${selected.id}/`);
                setModal({ kind: selected.type, data });
              }} onOpen={select} onNewCompartment={() => setModal({ kind: "compartment", data: selected.type === "equipment" ? { equipment: selected.id } : { equipment: selected.equipment_id, parent: selected.id } })} />
          )}
        </section>
      </div>
      {modal?.kind === "node" && <NodeForm data={modal.data} onClose={() => setModal(null)} />}
      {modal?.kind === "equipment" && <EquipmentForm data={modal.data} onClose={() => setModal(null)} />}
      {modal?.kind === "compartment" && <CompartmentForm data={modal.data} onClose={() => setModal(null)} />}
    </div>
  );
}

const ICON: Record<string, any> = { node: Building2, equipment: Snowflake, compartment: Layers, rack: Grid3x3, unplaced: Box };

function TreeNode({ n, depth, open, toggle, sel, onSelect }: { n: Node; depth: number; open: Set<string>; toggle: (k: string) => void; sel: string | null; onSelect: (n: Node) => void }) {
  const k = key(n);
  const has = !!n.children?.length;
  const isOpen = open.has(k);
  const I = ICON[n.type];
  return (
    <div>
      <div className={`flex items-center gap-1 rounded px-1 py-0.5 ${sel === k ? "bg-primary/10 font-semibold text-primary" : "hover:bg-slate-100 dark:hover:bg-slate-800"}`} style={{ paddingLeft: depth * 12 + 4 }}>
        <button className="w-4 shrink-0 text-slate-400" onClick={() => toggle(k)} aria-label={isOpen ? "Contraer" : "Expandir"} disabled={!has}>{has ? (isOpen ? <ChevronDown size={14} /> : <ChevronRight size={14} />) : null}</button>
        <button className="flex min-w-0 flex-1 items-center gap-1.5 text-left" onClick={() => (n.type === "node" || n.type === "unplaced" ? toggle(k) : onSelect(n))} data-tree={k}>
          <I size={14} className="shrink-0 text-slate-500" />
          <span className="truncate">{n.name}</span>
          {n.temperature && <span className="shrink-0 text-xs text-slate-500">({n.temperature})</span>}
          {n.type === "rack" && <span className="ml-auto shrink-0 text-[11px] text-slate-500">{n.occupied}/{n.capacity}</span>}
        </button>
      </div>
      {has && isOpen && n.children!.map((c) => <TreeNode key={key(c)} n={c} depth={depth + 1} open={open} toggle={toggle} sel={sel} onSelect={onSelect} />)}
    </div>
  );
}

function Occ({ pct }: { pct: number }) {
  return <div className="h-1.5 rounded bg-slate-200 dark:bg-slate-700"><div className={`h-1.5 rounded ${pct >= 95 ? "bg-red-600" : pct >= 80 ? "bg-amber-500" : "bg-blue-600"}`} style={{ width: `${Math.min(100, pct)}%` }} /></div>;
}

function EquipmentCards({ cards, onOpen }: { cards: any[]; onOpen: (id: number) => void }) {
  if (!cards.length) return <div className="card p-6 text-sm text-slate-500">No hay equipos registrados.</div>;
  return (
    <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
      {cards.map((c) => (
        <button key={c.id} onClick={() => onOpen(c.id)} className="card p-4 text-left transition hover:border-primary">
          <div className="mb-1 flex items-start justify-between gap-2">
            <div><div className="font-semibold">{c.name}</div><div className="text-xs text-slate-500">{c.type_label} · {c.code}</div></div>
            {c.status !== "operational" && <StateBadge state="rejected" label={c.status_label} />}
          </div>
          <div className="mb-2 flex items-center gap-1 text-sm"><Thermometer size={14} className="text-primary" />{c.temperature || "Sin temperatura nominal"}</div>
          <div className="mb-2 truncate text-xs text-slate-500" title={c.location}>{c.location}</div>
          <div className="mb-1 flex justify-between text-xs"><span>{c.rack_count} rack(s) · {c.occupied}/{c.capacity}</span><span className="font-semibold">{fmtQty(c.occupancy_pct)} %</span></div>
          <Occ pct={c.occupancy_pct} />
        </button>
      ))}
    </div>
  );
}

function ContainerView({ n, card, manage, onEdit, onOpen, onNewCompartment }: { n: Node; card: any; manage: boolean; onEdit: () => void; onOpen: (n: Node) => void; onNewCompartment: () => void }) {
  const toast = useToast();
  const { can } = useAuth();
  const comps = (n.children ?? []).filter((c) => c.type === "compartment");
  const racks = (n.children ?? []).filter((c) => c.type === "rack");
  const label = async () => { try { await download("/samples/labels/", {}, "POST", { kind: n.type === "equipment" ? "equipment" : "compartment", ids: [n.id] }); } catch (e) { toast("error", (e as Error).message); } };
  return (
    <div className="space-y-3">
      <div className="card p-4">
        <div className="flex flex-wrap items-start justify-between gap-2">
          <div>
            <div className="text-xs uppercase tracking-wide text-slate-500">{n.type === "equipment" ? "Equipo" : n.kind}</div>
            <div className="text-xl font-semibold">{n.name}</div>
            {n.temperature && <div className="flex items-center gap-1 text-sm"><Thermometer size={14} className="text-primary" />Temperatura nominal: {n.temperature} <span className="text-xs text-slate-500">(configurada, no es una medición)</span></div>}
            {card && <div className="mt-1 text-xs text-slate-500">{card.location}</div>}
          </div>
          <div className="flex gap-2">
            {manage && <Button variant="secondary" onClick={onEdit}><Pencil size={14} /> Editar</Button>}
            {manage && <Button variant="secondary" onClick={onNewCompartment}><Plus size={14} /> División interna</Button>}
            {can("samples.export") && <Button variant="secondary" onClick={label}><Printer size={14} /> Etiqueta</Button>}
          </div>
        </div>
        {card && <div className="mt-3 grid grid-cols-2 gap-2 text-center text-sm sm:grid-cols-4">
          <div className="rounded bg-slate-50 p-2 dark:bg-slate-800/50"><div className="text-xs text-slate-500">Racks</div><b>{card.rack_count}</b></div>
          <div className="rounded bg-slate-50 p-2 dark:bg-slate-800/50"><div className="text-xs text-slate-500">Capacidad</div><b>{card.capacity}</b></div>
          <div className="rounded bg-slate-50 p-2 dark:bg-slate-800/50"><div className="text-xs text-slate-500">Ocupadas</div><b>{card.occupied}</b></div>
          <div className="rounded bg-slate-50 p-2 dark:bg-slate-800/50"><div className="text-xs text-slate-500">Ocupación</div><b>{fmtQty(card.occupancy_pct)} %</b></div>
        </div>}
      </div>
      {!!comps.length && <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
        {comps.map((c) => {
          const rs = (c.children ?? []).filter((x) => x.type === "rack");
          return (
            <button key={c.id} onClick={() => onOpen(c)} className="card p-3 text-left hover:border-primary">
              <div className="flex items-center gap-1.5 font-semibold"><Layers size={14} />{c.name}</div>
              <div className="text-xs text-slate-500">{c.kind}{c.temperature ? ` · ${c.temperature}` : ""} · {rs.length} rack(s)</div>
            </button>
          );
        })}
      </div>}
      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
        {racks.map((r) => {
          const pct = r.capacity ? Math.round((r.occupied * 100) / r.capacity) : 0;
          return (
            <button key={r.id} onClick={() => onOpen(r)} className="card p-3 text-left hover:border-primary">
              <div className="flex items-center gap-1.5 font-semibold"><Grid3x3 size={14} />{r.name}</div>
              <div className="mb-1 font-mono text-xs text-slate-500">{r.barcode}</div>
              <div className="mb-1 flex justify-between text-xs"><span>{r.status}</span><span>{r.occupied}/{r.capacity}</span></div>
              <Occ pct={pct} />
            </button>
          );
        })}
      </div>
      {!comps.length && !racks.length && <p className="text-sm text-slate-500">Sin divisiones internas ni racks.</p>}
    </div>
  );
}

// ------------------------------------------------------------------ formularios de administración

// Claves (relaciones y números) que se envían como null cuando están vacías; los textos se envían vacíos.
const NULLABLE = new Set(["parent", "section", "node", "equipment", "temp_min", "temp_max"]);

function useSave(resource: string, data: any, onClose: () => void) {
  const toast = useToast();
  const inv = useInvalidateSamples();
  const [error, setError] = useState("");
  const save = async (values: any) => {
    setError("");
    try {
      const body = Object.fromEntries(Object.entries(values).map(([k, v]) => [k, v === "" && NULLABLE.has(k) ? null : v]));
      await api(data?.id ? `/samples/${resource}/${data.id}/` : `/samples/${resource}/`, { method: data?.id ? "PATCH" : "POST", body });
      toast("ok", "Guardado."); inv(); onClose();
    } catch (e) { setError((e as Error).message); }
  };
  return { save, error };
}

function NodeForm({ data, onClose }: { data?: any; onClose: () => void }) {
  const o = useSamplesOptions();
  const [v, setV] = useState<any>({ code: data?.code ?? "", name: data?.name ?? "", kind: data?.kind ?? "site", parent: data?.parent ?? "", section: data?.section ?? "", notes: data?.notes ?? "", is_active: data?.is_active ?? true });
  const { save, error } = useSave("nodes", data, onClose);
  return (
    <ModalForm title={data?.id ? "Editar nivel" : "Nuevo nivel de ubicación"} onClose={onClose} onSubmit={() => save(v)} error={error}>
      <p className="text-xs text-slate-500">Cree tantos niveles como necesite (ninguno es obligatorio): sede, edificio, piso, sección o área, sala u otros.</p>
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Tipo de nivel"><select className="input" value={v.kind} onChange={(e) => setV({ ...v, kind: e.target.value })}>{o?.node_kinds.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></Field>
        <Field label="Dentro de"><select className="input" value={v.parent ?? ""} onChange={(e) => setV({ ...v, parent: e.target.value })}><option value="">— Nivel superior —</option>{o?.nodes.filter((n) => n.id !== data?.id).map((n) => <option key={n.id} value={n.id}>{n.kind_label}: {n.name}</option>)}</select></Field>
        <Field label="Código" required><input className="input" value={v.code} onChange={(e) => setV({ ...v, code: e.target.value })} required /></Field>
        <Field label="Nombre" required><input className="input" value={v.name} onChange={(e) => setV({ ...v, name: e.target.value })} required /></Field>
        <Field label="Sección del laboratorio (catálogo existente)"><select className="input" value={v.section ?? ""} onChange={(e) => setV({ ...v, section: e.target.value })}><option value="">—</option>{o?.all_sections.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}</select></Field>
        <label className="flex items-center gap-2 self-end py-2 text-sm"><input type="checkbox" checked={v.is_active} onChange={(e) => setV({ ...v, is_active: e.target.checked })} /> Activo</label>
      </div>
    </ModalForm>
  );
}

function EquipmentForm({ data, onClose }: { data?: any; onClose: () => void }) {
  const o = useSamplesOptions();
  const init = { code: "", name: "", equipment_type: "freezer", type_detail: "", manufacturer: "", model: "", serial_number: "", node: "", section: "", location_detail: "", temperature_label: "", temp_min: "", temp_max: "", status: "operational", notes: "", is_active: true };
  const [v, setV] = useState<any>({ ...init, ...Object.fromEntries(Object.keys(init).map((k) => [k, data?.[k] ?? (init as any)[k]])) });
  const { save, error } = useSave("equipment", data, onClose);
  const set = (k: string) => (e: any) => setV({ ...v, [k]: e.target.value });
  return (
    <ModalForm title={data?.id ? "Editar equipo" : "Nuevo equipo de almacenamiento"} onClose={onClose} onSubmit={() => save(v)} error={error} wide>
      <div className="grid gap-3 sm:grid-cols-3">
        <Field label="Código" required><input className="input" value={v.code} onChange={set("code")} required /></Field>
        <Field label="Nombre" required><input className="input" value={v.name} onChange={set("name")} required /></Field>
        <Field label="Tipo de equipo"><select className="input" value={v.equipment_type} onChange={set("equipment_type")}>{o?.equipment_types.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></Field>
        {v.equipment_type === "other" && <Field label="Tipo (detalle)"><input className="input" value={v.type_detail} onChange={set("type_detail")} /></Field>}
        <Field label="Fabricante"><input className="input" value={v.manufacturer} onChange={set("manufacturer")} /></Field>
        <Field label="Modelo"><input className="input" value={v.model} onChange={set("model")} /></Field>
        <Field label="Número de serie"><input className="input" value={v.serial_number} onChange={set("serial_number")} /></Field>
        <Field label="Ubicación física (sede / piso / área)"><select className="input" value={v.node ?? ""} onChange={set("node")}><option value="">—</option>{o?.nodes.map((n) => <option key={n.id} value={n.id}>{n.kind_label}: {n.name}</option>)}</select></Field>
        <Field label="Sección del laboratorio"><select className="input" value={v.section ?? ""} onChange={set("section")}><option value="">—</option>{o?.sections.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}</select></Field>
        <Field label="Detalle de ubicación"><input className="input" value={v.location_detail} onChange={set("location_detail")} placeholder="Junto a la puerta norte" /></Field>
        <Field label="Temperatura nominal" hint="Texto libre: Ambiente, 4 °C, 2–8 °C, −20 °C, −80 °C…"><input className="input" value={v.temperature_label} onChange={set("temperature_label")} /></Field>
        <Field label="Mínima permitida (°C)"><input type="number" step="0.1" className="input" value={v.temp_min ?? ""} onChange={set("temp_min")} /></Field>
        <Field label="Máxima permitida (°C)"><input type="number" step="0.1" className="input" value={v.temp_max ?? ""} onChange={set("temp_max")} /></Field>
        <Field label="Estado operativo"><select className="input" value={v.status} onChange={set("status")}>{o?.equipment_statuses.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></Field>
        <label className="flex items-center gap-2 self-end py-2 text-sm"><input type="checkbox" checked={v.is_active} onChange={(e) => setV({ ...v, is_active: e.target.checked })} /> Activo</label>
      </div>
      <Field label="Observaciones"><textarea className="input" rows={2} value={v.notes} onChange={set("notes")} /></Field>
      <p className="text-xs text-slate-500">La temperatura nominal es la configurada para el equipo; BK-LabStock no la presenta como una medición de sensor.</p>
    </ModalForm>
  );
}

function CompartmentForm({ data, onClose }: { data?: any; onClose: () => void }) {
  const o = useSamplesOptions();
  const [v, setV] = useState<any>({ equipment: data?.equipment ?? "", parent: data?.parent ?? "", code: data?.code ?? "", name: data?.name ?? "", kind: data?.kind ?? "drawer", temperature_label: data?.temperature_label ?? "", position: data?.position ?? 0, is_active: data?.is_active ?? true });
  const { save, error } = useSave("compartments", data, onClose);
  const set = (k: string) => (e: any) => setV({ ...v, [k]: e.target.value });
  return (
    <ModalForm title={data?.id ? "Editar división" : "Nueva división interna"} onClose={onClose} onSubmit={() => save(v)} error={error}>
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Equipo" required><select className="input" value={v.equipment} onChange={(e) => setV({ ...v, equipment: Number(e.target.value), parent: "" })} disabled={!!data?.id} required><option value="">—</option>{o?.equipment.map((e) => <option key={e.id} value={e.id}>{e.name}</option>)}</select></Field>
        <Field label="Dentro de"><select className="input" value={v.parent ?? ""} onChange={set("parent")}><option value="">— Directamente en el equipo —</option>{o?.compartments.filter((c) => c.equipment === Number(v.equipment) && c.id !== data?.id).map((c) => <option key={c.id} value={c.id}>{c.path}</option>)}</select></Field>
        <Field label="Tipo"><select className="input" value={v.kind} onChange={set("kind")}>{o?.compartment_kinds.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></Field>
        <Field label="Orden"><input type="number" className="input" value={v.position} onChange={set("position")} /></Field>
        <Field label="Código" required><input className="input" value={v.code} onChange={set("code")} required placeholder="CAJ-02" /></Field>
        <Field label="Nombre" required><input className="input" value={v.name} onChange={set("name")} required placeholder="Cajón 02" /></Field>
        <Field label="Temperatura propia" hint="Vacío: la del equipo."><input className="input" value={v.temperature_label} onChange={set("temperature_label")} /></Field>
        <label className="flex items-center gap-2 self-end py-2 text-sm"><input type="checkbox" checked={v.is_active} onChange={(e) => setV({ ...v, is_active: e.target.checked })} /> Activo</label>
      </div>
    </ModalForm>
  );
}
