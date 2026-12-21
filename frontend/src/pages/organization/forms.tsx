import { useMemo, useState } from "react";
import { api } from "../../api";
import { useAuth } from "../../auth";
import { useOptions } from "../../hooks";
import { SearchSelect } from "../../components/SearchSelect";
import { Field, useToast } from "../../ui";
import { ModalForm } from "../samples/common";
import { Concept, flatten, OrgOptions, pathText, TreeNode, useInvalidateOrg, useOrgOptions, useOrgTree } from "./common";

const num = (v: any) => (v === "" || v === null || v === undefined ? null : v);

/** Modalidad de uso + secciones autorizadas, con la regla visible: general = todas; compartida ≥ 2; exclusiva = 1. */
function UsageFields({ v, set, options, inherit, allowed, disabled }: { v: any; set: (p: any) => void; options: OrgOptions; inherit?: boolean; allowed?: number[] | null; disabled?: boolean }) {
  const sections = options.sections.filter((s) => !allowed || allowed.includes(s.id));
  const hint = v.usage_mode === "general" ? "Cualquier sección autorizada puede usarla."
    : v.usage_mode === "shared" ? "Seleccione dos o más secciones."
    : v.usage_mode === "exclusive" ? "Seleccione exactamente una sección."
    : "Usa las mismas secciones que el nivel superior.";
  return (<>
    <Field label="Modalidad de uso" required hint={hint}>
      <select className="input" name="usage_mode" value={v.usage_mode} disabled={disabled} onChange={(e) => set({ usage_mode: e.target.value, sections: e.target.value === "general" || e.target.value === "inherit" ? [] : v.sections })}>
        {inherit && <option value="inherit">Heredar del nivel superior</option>}
        {options.usage_modes.filter((m) => m.value !== "inherit").map((m) => <option key={m.value} value={m.value}>{m.label}</option>)}
      </select>
    </Field>
    {(v.usage_mode === "shared" || v.usage_mode === "exclusive") && (
      <Field label="Secciones autorizadas" required>
        <SearchSelect multiple={v.usage_mode === "shared"} name="sections" ariaLabel="Secciones autorizadas" disabled={disabled}
          options={sections.map((s) => ({ value: String(s.id), label: s.name }))}
          value={v.usage_mode === "shared" ? (v.sections ?? []).map(String) : String(v.sections?.[0] ?? "")}
          onChange={(x: any) => set({ sections: (Array.isArray(x) ? x : x ? [x] : []).map(Number) })} />
      </Field>
    )}
  </>);
}

export function NodeForm({ node, parent, onClose }: { node?: any; parent?: number | null; onClose: () => void }) {
  const options = useOrgOptions();
  const tree = useOrgTree();
  const invalidate = useInvalidateOrg();
  const toast = useToast();
  const [v, setV] = useState<any>(() => node ? { ...node } : { code: "", name: "", kind: parent ? "floor" : "site", parent: parent ?? null, notes: "", is_active: true });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const set = (p: any) => setV((o: any) => ({ ...o, ...p }));
  const parents = useMemo(() => flatten(tree.data ?? []).filter((x) => x.node.type === "node" && x.node.id !== 0 && x.node.id !== node?.id), [tree.data, node?.id]);
  const save = async () => {
    setBusy(true); setError("");
    try {
      const body = { code: v.code, name: v.name, kind: v.kind, parent: num(v.parent), notes: v.notes ?? "", is_active: v.is_active };
      await api(node ? `/organization/nodes/${node.id}/` : "/organization/nodes/", { method: node ? "PATCH" : "POST", body });
      toast("ok", node ? "Infraestructura actualizada." : "Nivel de infraestructura creado."); invalidate(); onClose();
    } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  };
  if (!options) return null;
  return (
    <ModalForm title={node ? `Editar ${node.name}` : "Nuevo nivel de infraestructura"} onClose={onClose} onSubmit={save} busy={busy} error={error}>
      <Concept k="infrastructure" options={options} />
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Tipo" required><select className="input" name="kind" value={v.kind} onChange={(e) => set({ kind: e.target.value })}>{options.node_kinds.map((k) => <option key={k.value} value={k.value}>{k.label}</option>)}</select></Field>
        <Field label="Código" required><input className="input" name="code" value={v.code} onChange={(e) => set({ code: e.target.value })} /></Field>
        <Field label="Nombre" required className="sm:col-span-2"><input className="input" name="name" value={v.name} onChange={(e) => set({ name: e.target.value })} placeholder="p. ej. Laboratorio Central, Primer piso" /></Field>
        <Field label="Dentro de" className="sm:col-span-2" hint="Opcional. Ningún nivel es obligatorio: use solo los que su institución necesite.">
          <select className="input" name="parent" value={v.parent ?? ""} onChange={(e) => set({ parent: e.target.value })}>
            <option value="">— Nivel superior —</option>
            {parents.map(({ node: n, trail }) => <option key={n.id} value={n.id}>{pathText(trail, n)}</option>)}
          </select>
        </Field>
        <Field label="Observaciones" className="sm:col-span-2"><textarea className="input" rows={2} value={v.notes ?? ""} onChange={(e) => set({ notes: e.target.value })} /></Field>
        {node && <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={v.is_active} onChange={(e) => set({ is_active: e.target.checked })} />Activo</label>}
      </div>
    </ModalForm>
  );
}

export function UnitForm({ unit, node, onClose, onSaved }: { unit?: any; node?: number | null; onClose: () => void; onSaved?: (u: any) => void }) {
  const { can } = useAuth();
  const options = useOrgOptions();
  const tree = useOrgTree();
  const users = useOptions("users", {}, can("users.view"));
  const invalidate = useInvalidateOrg();
  const toast = useToast();
  const [v, setV] = useState<any>(() => unit ? { ...unit, sections: unit.sections ?? [], responsibles: unit.responsibles ?? [] } : {
    code: "", name: "", equipment_type: "fridge", type_detail: "", node: node ?? null, usage_mode: "general", sections: [], purpose: "both",
    temperature_label: "", temp_min: "", temp_max: "", conditions: "", manufacturer: "", model: "", serial_number: "", description: "", notes: "",
    status: "operational", responsibles: [], is_active: true });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const set = (p: any) => setV((o: any) => ({ ...o, ...p }));
  const nodes = useMemo(() => flatten(tree.data ?? []).filter((x) => x.node.type === "node" && x.node.id !== 0), [tree.data]);
  const canRestrict = !unit || can("organization.restrictions_manage");
  const save = async () => {
    setBusy(true); setError("");
    try {
      const body: any = {
        code: v.code, name: v.name, equipment_type: v.equipment_type, type_detail: v.type_detail ?? "", node: num(v.node),
        manufacturer: v.manufacturer ?? "", model: v.model ?? "", serial_number: v.serial_number ?? "", description: v.description ?? "", notes: v.notes ?? "",
        status: v.status, is_active: v.is_active,
      };
      if (canRestrict) Object.assign(body, { supply_role: v.supply_role ?? "independent", usage_mode: v.usage_mode, sections: v.usage_mode === "general" ? [] : v.sections, purpose: v.purpose,
        temperature_label: v.temperature_label ?? "", temp_min: num(v.temp_min), temp_max: num(v.temp_max), conditions: v.conditions ?? "" });
      if (can("users.view")) body.responsibles = v.responsibles;
      const saved = await api(unit ? `/organization/units/${unit.id}/` : "/organization/units/", { method: unit ? "PATCH" : "POST", body });
      toast("ok", unit ? "Unidad de almacenamiento actualizada." : "Unidad de almacenamiento creada."); invalidate(); onSaved?.(saved); onClose();
    } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  };
  if (!options) return null;
  const ambient = options.unit_types.find((t) => t.value === v.equipment_type)?.ambient;
  return (
    <ModalForm title={unit ? `Editar ${unit.name}` : "Nueva unidad de almacenamiento"} onClose={onClose} onSubmit={save} busy={busy} error={error} wide>
      <Concept k="unit" options={options} />
      <div className="grid gap-3 sm:grid-cols-3">
        <Field label="Tipo" required><select className="input" name="equipment_type" value={v.equipment_type} onChange={(e) => set({ equipment_type: e.target.value })}>{options.unit_types.map((t) => <option key={t.value} value={t.value}>{t.label}</option>)}</select></Field>
        <Field label="Código" required><input className="input" name="code" value={v.code} onChange={(e) => set({ code: e.target.value })} placeholder="REF-01" /></Field>
        <Field label="Nombre" required><input className="input" name="name" value={v.name} onChange={(e) => set({ name: e.target.value })} placeholder="Refrigerador 01" /></Field>
        {v.equipment_type === "other" && <Field label="Detalle del tipo"><input className="input" value={v.type_detail ?? ""} onChange={(e) => set({ type_detail: e.target.value })} /></Field>}
        <Field label="Ubicación en la infraestructura" className="sm:col-span-2" hint="Opcional: sede, edificio, piso, sala o bodega donde está instalada.">
          <select className="input" name="node" value={v.node ?? ""} onChange={(e) => set({ node: e.target.value })}>
            <option value="">— Sin asignar —</option>
            {nodes.map(({ node: n, trail }) => <option key={n.id} value={n.id}>{pathText(trail, n)}</option>)}
          </select>
        </Field>
        <Field label="Estado operativo"><select className="input" value={v.status} onChange={(e) => set({ status: e.target.value })}>{options.unit_statuses.map((s) => <option key={s.value} value={s.value}>{s.label}</option>)}</select></Field>
      </div>

      <h3 className="mb-2 mt-5 text-sm font-semibold">Quién puede usarla y para qué</h3>
      {!canRestrict && <p className="mb-2 text-xs text-slate-500">Su rol no permite modificar las restricciones (secciones, finalidad y temperatura).</p>}
      <div className="grid gap-3 sm:grid-cols-3">
        <UsageFields v={v} set={set} options={options} disabled={!canRestrict} />
        <Field label="Función de abastecimiento" hint="Se aplica también a los compartimentos.">
          <select className="input" disabled={!canRestrict} value={v.supply_role ?? "independent"} onChange={(e) => set({ supply_role: e.target.value })}>
            <option value="independent">Independiente</option><option value="central">Bodega central</option><option value="satellite">Bodega satélite</option>
          </select>
        </Field>
        <Field label="Finalidad" required hint="Define qué puede almacenarse: reactivos e insumos, muestras, ambos u otros materiales.">
          <select className="input" name="purpose" value={v.purpose} disabled={!canRestrict} onChange={(e) => set({ purpose: e.target.value })}>{options.purposes.filter((p) => p.value !== "inherit").map((p) => <option key={p.value} value={p.value}>{p.label}</option>)}</select>
        </Field>
      </div>

      <h3 className="mb-2 mt-5 text-sm font-semibold">Condiciones de almacenamiento</h3>
      <p className="mb-2 text-xs text-slate-500">{ambient ? "Para bodegas, armarios y estanterías la temperatura es opcional." : "Opcional."} La temperatura nominal es una característica declarada de la unidad, no una medición.</p>
      <div className="grid gap-3 sm:grid-cols-4">
        <Field label="Temperatura nominal"><input className="input" name="temperature_label" value={v.temperature_label ?? ""} disabled={!canRestrict} onChange={(e) => set({ temperature_label: e.target.value })} placeholder="2–8 °C" /></Field>
        <Field label="Mínima (°C)"><input className="input" type="number" step="any" name="temp_min" value={v.temp_min ?? ""} disabled={!canRestrict} onChange={(e) => set({ temp_min: e.target.value })} /></Field>
        <Field label="Máxima (°C)"><input className="input" type="number" step="any" name="temp_max" value={v.temp_max ?? ""} disabled={!canRestrict} onChange={(e) => set({ temp_max: e.target.value })} /></Field>
        <Field label="Otras condiciones"><input className="input" value={v.conditions ?? ""} disabled={!canRestrict} onChange={(e) => set({ conditions: e.target.value })} placeholder="Protegido de la luz" /></Field>
      </div>

      <h3 className="mb-2 mt-5 text-sm font-semibold">Identificación</h3>
      <div className="grid gap-3 sm:grid-cols-3">
        <Field label="Marca"><input className="input" value={v.manufacturer ?? ""} onChange={(e) => set({ manufacturer: e.target.value })} /></Field>
        <Field label="Modelo"><input className="input" value={v.model ?? ""} onChange={(e) => set({ model: e.target.value })} /></Field>
        <Field label="Número de serie"><input className="input" value={v.serial_number ?? ""} onChange={(e) => set({ serial_number: e.target.value })} /></Field>
        {can("users.view") && <Field label="Responsables" className="sm:col-span-3"><SearchSelect multiple name="responsibles" ariaLabel="Responsables" options={users.map((u: any) => ({ value: String(u.id), label: u.username }))} value={(v.responsibles ?? []).map(String)} onChange={(x: any) => set({ responsibles: x.map(Number) })} placeholder="— Sin responsables —" /></Field>}
        <Field label="Descripción" className="sm:col-span-3"><textarea className="input" rows={2} value={v.description ?? ""} onChange={(e) => set({ description: e.target.value })} /></Field>
        <Field label="Observaciones" className="sm:col-span-3"><textarea className="input" rows={2} value={v.notes ?? ""} onChange={(e) => set({ notes: e.target.value })} /></Field>
      </div>
      <p className="mt-3 text-xs text-slate-500">El código de barras o QR de la unidad se genera al imprimir su etiqueta.</p>
    </ModalForm>
  );
}

export function CompartmentForm({ compartment, unit, parent, onClose, onSaved }: { compartment?: any; unit: TreeNode; parent?: TreeNode | null; onClose: () => void; onSaved?: (c: any) => void }) {
  const { can } = useAuth();
  const options = useOrgOptions();
  const invalidate = useInvalidateOrg();
  const toast = useToast();
  const [v, setV] = useState<any>(() => compartment ? { ...compartment, sections: compartment.sections ?? [] } : {
    code: "", name: "", kind: parent ? "tray" : "shelf", kind_detail: "", usage_mode: "inherit", sections: [], purpose: "inherit", temperature_label: "", temp_min: "", temp_max: "",
    conditions: "", capacity: "", capacity_unit: "", description: "", notes: "", is_active: true });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const set = (p: any) => setV((o: any) => ({ ...o, ...p }));
  const canRestrict = !compartment || can("organization.restrictions_manage");
  const above = parent ?? unit;
  const save = async () => {
    setBusy(true); setError("");
    try {
      const body: any = { code: v.code, name: v.name, kind: v.kind, kind_detail: v.kind_detail ?? "", capacity: num(v.capacity), capacity_unit: v.capacity_unit ?? "",
        description: v.description ?? "", notes: v.notes ?? "", is_active: v.is_active };
      if (!compartment) Object.assign(body, { equipment: unit.id, parent: parent?.id ?? null });
      if (canRestrict) Object.assign(body, { usage_mode: v.usage_mode, sections: v.usage_mode === "shared" || v.usage_mode === "exclusive" ? v.sections : [], purpose: v.purpose,
        temperature_label: v.temperature_label ?? "", temp_min: num(v.temp_min), temp_max: num(v.temp_max), conditions: v.conditions ?? "" });
      const saved = await api(compartment ? `/organization/compartments/${compartment.id}/` : "/organization/compartments/", { method: compartment ? "PATCH" : "POST", body });
      toast("ok", compartment ? "Ubicación actualizada." : "Ubicación creada."); invalidate(); onSaved?.(saved); onClose();
    } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  };
  if (!options) return null;
  const purposeOpts = options.purposes.filter((p) => p.value === "inherit" || (above.kinds ?? []).includes(p.value) || (p.value === "both" && (above.kinds ?? []).length > 1));
  return (
    <ModalForm title={compartment ? `Editar ${compartment.name}` : `Nueva ubicación dentro de ${above.name}`} onClose={onClose} onSubmit={save} busy={busy} error={error} wide>
      <Concept k="compartment" options={options} />
      <div className="grid gap-3 sm:grid-cols-3">
        <Field label="Tipo" required><select className="input" name="kind" value={v.kind} onChange={(e) => set({ kind: e.target.value })}>{options.compartment_kinds.map((k) => <option key={k.value} value={k.value}>{k.label}</option>)}</select></Field>
        <Field label="Código" required><input className="input" name="code" value={v.code} onChange={(e) => set({ code: e.target.value })} placeholder="EST-02" /></Field>
        <Field label="Nombre" required><input className="input" name="name" value={v.name} onChange={(e) => set({ name: e.target.value })} placeholder="Estante 02" /></Field>
        <Field label="Capacidad" hint="Opcional."><input className="input" type="number" min="0" value={v.capacity ?? ""} onChange={(e) => set({ capacity: e.target.value })} /></Field>
        <Field label="Unidad de la capacidad"><input className="input" value={v.capacity_unit ?? ""} onChange={(e) => set({ capacity_unit: e.target.value })} placeholder="racks, cajas…" /></Field>
      </div>
      <h3 className="mb-2 mt-5 text-sm font-semibold">Restricciones propias</h3>
      <p className="mb-2 text-xs text-slate-500">Hereda las de {above.name}. Aquí solo puede restringirlas más; nunca ampliarlas.</p>
      <div className="grid gap-3 sm:grid-cols-3">
        <UsageFields v={v} set={set} options={{ ...options, usage_modes: options.usage_modes.filter((m) => m.value !== "general" || above.usage_mode === "general") }} inherit allowed={above.sections ?? null} disabled={!canRestrict} />
        <Field label="Finalidad"><select className="input" name="purpose" value={v.purpose} disabled={!canRestrict} onChange={(e) => set({ purpose: e.target.value })}>{purposeOpts.map((p) => <option key={p.value} value={p.value}>{p.value === "inherit" ? "Heredar del nivel superior" : p.label}</option>)}</select></Field>
        <Field label="Temperatura nominal"><input className="input" value={v.temperature_label ?? ""} disabled={!canRestrict} onChange={(e) => set({ temperature_label: e.target.value })} placeholder={above.temperature || "Hereda"} /></Field>
        <Field label="Mínima (°C)"><input className="input" type="number" step="any" value={v.temp_min ?? ""} disabled={!canRestrict} onChange={(e) => set({ temp_min: e.target.value })} /></Field>
        <Field label="Máxima (°C)"><input className="input" type="number" step="any" value={v.temp_max ?? ""} disabled={!canRestrict} onChange={(e) => set({ temp_max: e.target.value })} /></Field>
        <Field label="Otras condiciones" className="sm:col-span-3"><input className="input" value={v.conditions ?? ""} disabled={!canRestrict} onChange={(e) => set({ conditions: e.target.value })} /></Field>
        <Field label="Descripción" className="sm:col-span-3"><textarea className="input" rows={2} value={v.description ?? ""} onChange={(e) => set({ description: e.target.value })} /></Field>
      </div>
    </ModalForm>
  );
}
