import { useQueryClient } from "@tanstack/react-query";
import { Download, ScanBarcode, Undo2 } from "lucide-react";
import { ScannedCodes } from "./Receipts";
import { useState } from "react";
import { api, downloadCsv, fmtDateTime, fmtQty, Page } from "../api";
import { useAuth } from "../auth";
import { useFilters, useList, useOptions } from "../hooks";
import { Button, DataTable, ErrorNote, Field, Modal, PageHeader, Pagination, StateBadge, useToast } from "../ui";

export default function Movements() {
  const { can } = useAuth();
  const toast = useToast();
  const qc = useQueryClient();
  const [f, setF] = useFilters("movements", { search: "", type: "", section: "", consumer_section: "", session: "", created_at__date__gte: "", created_at__date__lte: "", page: "1" });
  const sections = useOptions("sections");
  const list = useList<any>("movements", f);
  const [target, setTarget] = useState<any>(null);
  const [scanned, setScanned] = useState<any>(null);
  const [just, setJust] = useState("");
  const [error, setError] = useState("");

  const reverse = async () => {
    try {
      await api(`/movements/${target.id}/reverse/`, { method: "POST", body: { justification: just } });
      toast("ok", "Movimiento revertido mediante un movimiento compensatorio.");
      setTarget(null);
      ["movements", "stock", "lots", "dashboard", "products"].forEach((k) => qc.invalidateQueries({ queryKey: [k] }));
    } catch (e) { setError((e as Error).message); }
  };
  const exportCsv = async () => {
    try {
      const { page, ...params } = f; void page;
      const all = await api<Page<any>>("/movements/", { params: { ...params, page_size: 500 } });
      downloadCsv("movimientos.csv", [
        ["ID", "Fecha", "Tipo", "Código", "Producto", "Lote", "Sección consumidora", "Reserva del stock", "Ubicación física", "Cantidad", "Stock anterior", "Stock posterior", "Motivo", "Justificación", "Usuario"],
        ...all.results.map((m) => [m.uid, fmtDateTime(m.created_at), m.type_label, m.product_code, m.product_name, m.lot_number, m.consumer_section_name ?? (m.type === "OUT" ? "No determinada" : ""), m.section_name ?? "Compartido", m.location_path || m.location_code, m.quantity, m.balance_before, m.balance_after, m.reason_label, m.justification, m.username]),
      ]);
      if (all.count > all.results.length) toast("warn", `Se exportaron los primeros ${all.results.length} de ${all.count} registros.`);
    } catch (e) { toast("error", (e as Error).message); }
  };

  return (
    <div>
      <PageHeader title="Movimientos" subtitle="Libro de inventario. Los registros son permanentes; los errores se corrigen con una reversión.">
        <Button variant="secondary" onClick={exportCsv}><Download size={16} />Exportar CSV</Button>
      </PageHeader>
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <input className="input max-w-xs" placeholder="Producto, lote u observación" value={f.search} onChange={(e) => setF({ search: e.target.value })} aria-label="Buscar" />
        <select className="input w-auto" value={f.type} onChange={(e) => setF({ type: e.target.value })} aria-label="Tipo">
          <option value="">Todos los tipos</option><option value="IN">Ingresos</option><option value="OUT">Egresos</option><option value="REV">Reversiones</option><option value="TRO">Transferencias y traslados (salida)</option><option value="TRI">Transferencias y traslados (entrada)</option>
        </select>
        <select className="input w-auto" value={f.section} onChange={(e) => setF({ section: e.target.value })} aria-label="Sección">
          <option value="">Stock de cualquier sección</option>{sections.map((s: any) => <option key={s.id} value={s.id}>Stock de: {s.name}</option>)}
        </select>
        <select className="input w-auto" value={f.consumer_section} onChange={(e) => setF({ consumer_section: e.target.value })} aria-label="Sección consumidora">
          <option value="">Cualquier sección consumidora</option>{sections.map((s: any) => <option key={s.id} value={s.id}>Consumió: {s.name}</option>)}
        </select>
        <label className="flex items-center gap-1 text-sm">Desde <input type="date" className="input w-auto" value={f.created_at__date__gte} onChange={(e) => setF({ created_at__date__gte: e.target.value })} /></label>
        <label className="flex items-center gap-1 text-sm">Hasta <input type="date" className="input w-auto" value={f.created_at__date__lte} onChange={(e) => setF({ created_at__date__lte: e.target.value })} /></label>
        {f.session && <Button variant="secondary" onClick={() => setF({ session: "" })}>Sesión de consumo n.º {f.session} ✕</Button>}
      </div>
      {list.isError && <ErrorNote>{(list.error as Error).message}</ErrorNote>}
      <DataTable rows={list.data?.results ?? []} loading={list.isLoading} rowKey={(m) => m.id} columns={[
        { header: "Fecha", cell: (m) => <span className="whitespace-nowrap">{fmtDateTime(m.created_at)}</span> },
        { header: "Tipo", cell: (m) => <StateBadge state={m.type === "IN" ? "approved" : m.type === "OUT" ? "pending" : "warning"} label={m.type_label} /> },
        { header: "Producto", cell: (m) => <div><div className="font-medium">{m.product_name}</div><div className="text-xs text-slate-500">Lote {m.lot_number}</div></div> },
        { header: "Ubicación física", cell: (m) => <div>{m.location_path || m.location_code}<div className="text-xs text-slate-500">{m.section_name ? `Stock reservado a ${m.section_name}` : "Stock compartido"}</div></div> },
        { header: "Sección consumidora", cell: (m) => m.consumer_section_name ?? (m.type === "OUT" ? <span className="text-slate-500" title="Movimiento anterior a la versión 1.7.0 o sin sección identificable">No determinada</span> : "—") },
        { header: "Cantidad", className: "text-right", cell: (m) => <span className="font-medium tabular-nums">{Number(m.quantity) > 0 ? "+" : ""}{fmtQty(m.quantity)}</span> },
        { header: "Stock ant. → post.", className: "text-right", cell: (m) => <span className="whitespace-nowrap tabular-nums text-slate-600 dark:text-slate-400">{fmtQty(m.balance_before)} → {fmtQty(m.balance_after)}</span> },
        { header: "Motivo", cell: (m) => <div>{m.reason_label || "—"}{(m.justification || m.notes) && <div className="max-w-xs truncate text-xs text-slate-500" title={m.justification || m.notes}>{m.justification || m.notes}</div>}</div> },
        { header: "Usuario", cell: (m) => m.username },
        { header: "", className: "text-right", cell: (m) => (<div className="flex items-center justify-end gap-1">
          {m.type === "IN" && <button title="Código original escaneado" aria-label="Código original escaneado" onClick={() => setScanned(m)} className="rounded p-1.5 text-slate-500 hover:bg-slate-100 dark:hover:bg-slate-800"><ScanBarcode size={15} /></button>}
          {m.is_reversed ? <StateBadge state="inactive" label="Revertido" />
          : m.type !== "REV" && can("movements.reverse") ? <button title="Revertir movimiento" aria-label="Revertir movimiento" onClick={() => { setJust(""); setError(""); setTarget(m); }} className="rounded p-1.5 text-slate-500 hover:bg-slate-100 dark:hover:bg-slate-800"><Undo2 size={15} /></button> : null}</div>) },
      ]} />
      <Pagination page={Number(f.page)} count={list.data?.count ?? 0} onPage={(p) => setF({ page: String(p) })} />
      {scanned && (
        <Modal title={`Código escaneado · ${scanned.product_name} · lote ${scanned.lot_number}`} onClose={() => setScanned(null)} wide>
          <ScannedCodes movement={scanned.id} />
        </Modal>
      )}
      {target && (
        <Modal title="Revertir movimiento" onClose={() => setTarget(null)}>
          <div className="space-y-3 text-sm">
            <p>Se registrará un movimiento compensatorio de <b>{fmtQty(-target.quantity)}</b> para {target.product_name}, lote {target.lot_number}. El movimiento original se conserva.</p>
            <Field label="Motivo de la reversión" required><textarea name="justification" className="input" rows={2} value={just} onChange={(e) => setJust(e.target.value)} /></Field>
            <ErrorNote>{error}</ErrorNote>
            <div className="flex justify-end gap-2"><Button variant="secondary" onClick={() => setTarget(null)}>Cancelar</Button><Button variant="danger" disabled={!just.trim()} onClick={reverse}>Revertir</Button></div>
          </div>
        </Modal>
      )}
    </div>
  );
}
