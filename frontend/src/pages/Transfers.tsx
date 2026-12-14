import { useQueryClient } from "@tanstack/react-query";
import { Plus, Trash2 } from "lucide-react";
import { FormEvent, useState } from "react";
import { api, fmtDateTime, fmtQty } from "../api";
import { useAuth } from "../auth";
import { useFilters, useList, useOptions } from "../hooks";
import { Button, DataTable, ErrorNote, Field, Modal, PageHeader, Pagination, StateBadge, useToast } from "../ui";

const STATUS: Record<string, [string, string]> = {
  requested: ["pending", "Solicitada"], approved: ["approved", "Aprobada"], in_transit: ["pending", "En tránsito"],
  received: ["available", "Recibida"], rejected: ["rejected", "Rechazada"], cancelled: ["inactive", "Cancelada"], returned: ["warning", "Devuelta al origen"],
};
export const TransferBadge = ({ status }: { status: string }) => <StateBadge state={STATUS[status][0]} label={STATUS[status][1]} />;

function NewTransfer({ onClose, onDone }: { onClose: () => void; onDone: () => void }) {
  const { me } = useAuth();
  const toast = useToast();
  const sections = useOptions("sections", { is_active: true });
  const [origin, setOrigin] = useState(me?.default_section ? String(me.default_section) : "");
  const [dest, setDest] = useState("");
  const [notes, setNotes] = useState("");
  const [items, setItems] = useState([{ key: 1, balance: "", quantity: "" }]);
  const [error, setError] = useState("");
  const stock = useOptions("stock", { section: origin }, !!origin);
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    try {
      const body = { origin_section: origin, dest_section: dest, notes, items: items.map((i) => { const b = stock.find((s: any) => String(s.id) === i.balance); return { lot: b.lot, origin_location: b.location, quantity: i.quantity }; }) };
      const r = await api("/transfers/", { method: "POST", body });
      toast("ok", `Transferencia ${r.number} solicitada.`); onDone(); onClose();
    } catch (err) { setError((err as Error).message); }
  };
  return (
    <Modal title="Nueva transferencia" onClose={onClose} wide>
      <form onSubmit={submit} className="space-y-4">
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Sección de origen" required>
            <select name="origin" className="input" required value={origin} onChange={(e) => { setOrigin(e.target.value); setItems([{ key: Date.now(), balance: "", quantity: "" }]); }}>
              <option value="">— Seleccione —</option>{sections.map((s: any) => <option key={s.id} value={s.id}>{s.name}</option>)}
            </select>
          </Field>
          <Field label="Sección de destino" required hint="Puede ser la misma sección para mover entre ubicaciones.">
            <select name="dest" className="input" required value={dest} onChange={(e) => setDest(e.target.value)}>
              <option value="">— Seleccione —</option>{sections.map((s: any) => <option key={s.id} value={s.id}>{s.name}</option>)}
            </select>
          </Field>
        </div>
        <div className="space-y-2">
          {items.map((it, i) => (
            <div key={it.key} className="flex gap-2" data-item={i}>
              <select className="input" required aria-label="Existencia" value={it.balance} onChange={(e) => setItems((xs) => xs.map((x, j) => (j === i ? { ...x, balance: e.target.value } : x)))}>
                <option value="">{origin ? "— Producto, lote y ubicación —" : "Elija la sección de origen"}</option>
                {stock.map((s: any) => <option key={s.id} value={s.id}>{s.product_name} · lote {s.lot_number} · {s.location_code} (disp. {fmtQty(s.quantity)})</option>)}
              </select>
              <input className="input w-28" type="number" min="0.001" step="any" required placeholder="Cant." aria-label="Cantidad" value={it.quantity} onChange={(e) => setItems((xs) => xs.map((x, j) => (j === i ? { ...x, quantity: e.target.value } : x)))} />
              <button type="button" aria-label="Quitar fila" disabled={items.length === 1} onClick={() => setItems((xs) => xs.filter((_, j) => j !== i))} className="rounded p-2 text-slate-500 hover:bg-slate-100 disabled:opacity-30 dark:hover:bg-slate-800"><Trash2 size={16} /></button>
            </div>
          ))}
          <Button variant="secondary" onClick={() => setItems((xs) => [...xs, { key: Date.now(), balance: "", quantity: "" }])}><Plus size={16} />Agregar ítem</Button>
        </div>
        <Field label="Observaciones"><input className="input" value={notes} onChange={(e) => setNotes(e.target.value)} /></Field>
        <ErrorNote>{error}</ErrorNote>
        <div className="flex justify-end gap-2"><Button variant="secondary" onClick={onClose}>Cancelar</Button><Button type="submit">Solicitar transferencia</Button></div>
      </form>
    </Modal>
  );
}

function Detail({ t, onClose, onDone }: { t: any; onClose: () => void; onDone: () => void }) {
  const { can } = useAuth();
  const toast = useToast();
  const locations = useOptions("locations", { section: t.dest_section, is_active: true });
  const [dest, setDest] = useState<Record<string, string>>(() => Object.fromEntries(t.items.map((i: any) => [i.id, i.dest_location ? String(i.dest_location) : ""])));
  const [notes, setNotes] = useState("");
  const [error, setError] = useState("");
  const act = async (action: string, body: any = {}, msg = "Transferencia actualizada.") => {
    try { await api(`/transfers/${t.id}/${action}/`, { method: "POST", body }); toast("ok", msg); onDone(); onClose(); } catch (e) { setError((e as Error).message); }
  };
  const open = ["requested", "approved"].includes(t.status);
  return (
    <Modal title={`Transferencia ${t.number}`} onClose={onClose} wide>
      <div className="space-y-4 text-sm">
        <div className="flex flex-wrap items-center gap-3"><TransferBadge status={t.status} /><span>{t.origin_name} → {t.dest_name}</span></div>
        <dl className="grid grid-cols-2 gap-x-6 gap-y-1 sm:grid-cols-4">
          {[["Solicitó", t.requested_by_name, t.created_at], ["Aprobó", t.approved_by_name, t.approved_at], ["Entregó", t.dispatched_by_name, t.dispatched_at], ["Recibió", t.received_by_name, t.received_at]].map(([k, who, when]) => (
            <div key={k}><dt className="text-xs text-slate-500">{k}</dt><dd>{who ?? "—"}{when && <span className="block text-xs text-slate-500">{fmtDateTime(when)}</span>}</dd></div>
          ))}
        </dl>
        {(t.notes || t.resolution_notes) && <p className="text-slate-600 dark:text-slate-400">{[t.notes, t.resolution_notes].filter(Boolean).join(" · ")}</p>}
        <DataTable rows={t.items} rowKey={(i: any) => i.id} columns={[
          { header: "Producto", cell: (i: any) => i.product_name },
          { header: "Lote", cell: (i: any) => i.lot_number },
          { header: "Cantidad", className: "text-right", cell: (i: any) => fmtQty(i.quantity) },
          { header: "Origen", cell: (i: any) => i.origin_code },
          { header: "Destino", cell: (i: any) => (t.status === "in_transit" && can("transfers.execute") ? (
            <select className="input" aria-label="Ubicación de destino" value={dest[i.id]} onChange={(e) => setDest({ ...dest, [i.id]: e.target.value })}>
              <option value="">— Ubicación —</option>{locations.filter((l: any) => l.id !== i.origin_location).map((l: any) => <option key={l.id} value={l.id}>{l.code} · {l.physical_path || l.name}</option>)}
            </select>) : i.dest_code ?? "Se define al recibir") },
        ]} />
        {t.status === "in_transit" && can("transfers.execute") && <Field label="Motivo (obligatorio para devolver al origen)"><input name="return_notes" className="input" value={notes} onChange={(e) => setNotes(e.target.value)} placeholder="Ej.: llegó sin cadena de frío" /></Field>}
        {open && (can("transfers.approve") || can("transfers.request")) && <Field label="Motivo (obligatorio para rechazar)"><input name="notes" className="input" value={notes} onChange={(e) => setNotes(e.target.value)} /></Field>}
        <ErrorNote>{error}</ErrorNote>
        <div className="flex flex-wrap justify-end gap-2">
          <Button variant="secondary" onClick={onClose}>Cerrar</Button>
          {open && can("transfers.request") && <Button variant="secondary" onClick={() => act("cancel", { notes }, "Transferencia cancelada.")}>Cancelar transferencia</Button>}
          {t.status === "requested" && can("transfers.approve") && <Button variant="danger" onClick={() => act("reject", { notes }, "Transferencia rechazada.")}>Rechazar</Button>}
          {t.status === "requested" && can("transfers.approve") && <Button onClick={() => act("approve", {}, "Transferencia aprobada.")}>Aprobar</Button>}
          {t.status === "approved" && can("transfers.execute") && <Button onClick={() => act("dispatch", {}, "Despachada: el stock salió del origen y está en tránsito.")}>Despachar</Button>}
          {t.status === "in_transit" && can("transfers.execute") && <Button variant="secondary" onClick={() => act("return", { notes }, "Transferencia devuelta: el stock volvió a las ubicaciones de origen.")}>Devolver al origen</Button>}
          {t.status === "in_transit" && can("transfers.execute") && <Button onClick={() => act("receive", { destinations: dest }, "Transferencia recibida.")}>Confirmar recepción</Button>}
        </div>
      </div>
    </Modal>
  );
}

export default function Transfers() {
  const { can } = useAuth();
  const qc = useQueryClient();
  const [f, setF] = useFilters("transfers", { search: "", status: "", page: "1" });
  const list = useList<any>("transfers", f);
  const [creating, setCreating] = useState(false);
  const [detail, setDetail] = useState<any>(null);
  const refresh = () => ["transfers", "stock", "movements", "dashboard", "unread"].forEach((k) => qc.invalidateQueries({ queryKey: [k] }));
  return (
    <div>
      <PageHeader title="Transferencias" subtitle="El stock sale del origen al despachar y entra al destino al recibir; mientras tanto está en tránsito.">
        {can("transfers.request") && <Button onClick={() => setCreating(true)}><Plus size={16} />Nueva transferencia</Button>}
      </PageHeader>
      <div className="mb-3 flex flex-wrap gap-2">
        <input className="input max-w-xs" placeholder="N.º, producto o lote" value={f.search} onChange={(e) => setF({ search: e.target.value })} aria-label="Buscar" />
        <select className="input w-auto" value={f.status} onChange={(e) => setF({ status: e.target.value })} aria-label="Estado">
          <option value="">Todos los estados</option>{Object.entries(STATUS).map(([k, v]) => <option key={k} value={k}>{v[1]}</option>)}
        </select>
      </div>
      {list.isError && <ErrorNote>{(list.error as Error).message}</ErrorNote>}
      <DataTable rows={list.data?.results ?? []} loading={list.isLoading} rowKey={(r) => r.id} columns={[
        { header: "N.º", cell: (r) => <button className="font-mono text-primary hover:underline" onClick={() => setDetail(r)}>{r.number}</button> },
        { header: "Fecha", cell: (r) => fmtDateTime(r.created_at) },
        { header: "Origen → destino", cell: (r) => `${r.origin_name} → ${r.dest_name}` },
        { header: "Ítems", cell: (r) => r.items.map((i: any) => `${i.product_name} (${fmtQty(i.quantity)})`).join(", ") },
        { header: "Solicitó", cell: (r) => r.requested_by_name },
        { header: "Estado", cell: (r) => <TransferBadge status={r.status} /> },
      ]} />
      <Pagination page={Number(f.page)} count={list.data?.count ?? 0} onPage={(p) => setF({ page: String(p) })} />
      {creating && <NewTransfer onClose={() => setCreating(false)} onDone={refresh} />}
      {detail && <Detail t={detail} onClose={() => setDetail(null)} onDone={refresh} />}
    </div>
  );
}
