import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api, fmtDate, fmtDateTime, fmtQty } from "../api";
import { Attachments } from "../components/Attachments";
import { useAuth } from "../auth";
import { useFilters, useList, useOptions } from "../hooks";
import { Button, DataTable, ErrorNote, Modal, PageHeader, Pagination, useConfirm, useToast } from "../ui";

/** Inicia una recepción (borrador) y abre la pantalla de escaneo. */
export function useStartReception() {
  const { me } = useAuth();
  const navigate = useNavigate();
  const toast = useToast();
  return async () => {
    try {
      const d = await api("/reception-drafts/", { method: "POST", body: { section: me?.default_section ?? null } });
      navigate(`/ingresos/recepcion/${d.id}`);
    } catch (e) { toast("error", (e as Error).message); }
  };
}

function PendingReceptions() {
  const { can } = useAuth();
  const qc = useQueryClient();
  const toast = useToast();
  const list = useList<any>("reception-drafts", { status: "open", page_size: 50 });
  const [ask, confirmDialog] = useConfirm();
  const rows = list.data?.results ?? [];
  if (!rows.length) return null;
  const discard = async (d: any) => {
    if (!(await ask(`¿Descartar el borrador ${d.number}? No se registrará ningún ingreso.`))) return;
    try { await api(`/reception-drafts/${d.id}/discard/`, { method: "POST" }); qc.invalidateQueries({ queryKey: ["reception-drafts"] }); }
    catch (e) { toast("error", (e as Error).message); }
  };
  return (
    <section className="mb-5" data-testid="pending-receptions">
      {confirmDialog}
      <h2 className="mb-2 text-sm font-semibold">Recepciones pendientes (borradores sin confirmar)</h2>
      <DataTable rows={rows} rowKey={(r) => r.id} columns={[
        { header: "Recepción", cell: (r) => <Link className="font-mono text-primary hover:underline" to={`/ingresos/recepcion/${r.id}`}>{r.number}</Link> },
        { header: "Responsable", cell: (r) => r.user_full_name },
        { header: "Sección", cell: (r) => r.section_name ?? "—" },
        { header: "Filas", className: "text-right", cell: (r) => r.line_count },
        { header: "Última actividad", cell: (r) => fmtDateTime(r.updated_at) },
        { header: "", className: "text-right", cell: (r) => (
          <div className="flex justify-end gap-2">
            <Link className="rounded-md bg-primary px-3 py-1.5 text-sm font-medium text-white hover:bg-primary/90" to={`/ingresos/recepcion/${r.id}`}>Continuar recepción</Link>
            {can("receipts.create") && <Button variant="ghost" className="text-red-700" onClick={() => discard(r)}>Descartar</Button>}
          </div>) },
      ]} />
    </section>
  );
}

/** Códigos originales escaneados de un ítem de ingreso (si se registró por escaneo). */
export function ScannedCodes({ receiptItem, movement }: { receiptItem?: number; movement?: number }) {
  const q = useQuery({ queryKey: ["reception-trace", receiptItem, movement], queryFn: () => api("/reception-trace/", { params: { receipt_item: receiptItem, movement } }) });
  if (q.isLoading) return <p className="text-xs text-slate-500">Cargando…</p>;
  if (q.isError) return <ErrorNote>{(q.error as Error).message}</ErrorNote>;
  const t: any = q.data;
  if (!t.found) return <p className="text-xs text-slate-500">{t.detail}</p>;
  return (
    <div className="space-y-2 text-xs">
      <p>Recepción <b>{t.draft.number}</b> · responsable {t.draft.user} · confirmada por {t.draft.confirmed_by} el {fmtDateTime(t.draft.confirmed_at)} (<a className="text-primary hover:underline" href={`/api/reception-drafts/${t.draft.id}/voucher/`} target="_blank" rel="noreferrer">comprobante</a>). Formato: {t.line.interpretation?.content_label ?? "ingreso manual"}{t.line.interpretation?.rule ? ` (regla ${t.line.interpretation.rule.name} v${t.line.interpretation.rule.version})` : ""}.</p>
      {t.scans.length > 0 && <table className="w-full"><thead><tr className="text-left text-slate-500"><th>#</th><th>Fecha</th><th>Usuario</th><th>Código original</th><th>Estado</th></tr></thead><tbody>
        {t.scans.map((s: any) => <tr key={s.id} className="border-t border-slate-100 dark:border-slate-800"><td className="py-1">{s.seq}</td><td>{fmtDateTime(s.scanned_at)}</td><td>{s.username}</td><td className="break-all font-mono">{s.raw_code.replace(/\x1d/g, "⟨GS⟩")}</td><td>{s.status_label}</td></tr>)}
      </tbody></table>}
      {t.log.length > 0 && <details><summary className="cursor-pointer">Correcciones y eventos ({t.log.length})</summary><ul className="mt-1 space-y-0.5">
        {t.log.map((l: any) => <li key={l.id}>{fmtDateTime(l.created_at)} · {l.username} · {l.action}{Object.keys(l.changes ?? {}).length ? `: ${Object.entries(l.changes).map(([k, v]: any) => `${k} «${v[0] ?? "—"}» → «${v[1] ?? "—"}»`).join(", ")}` : ""}{l.detail ? ` · ${l.detail}` : ""}</li>)}
      </ul></details>}
    </div>
  );
}

export default function Receipts() {
  const { can } = useAuth();
  const [f, setF] = useFilters("receipts", { search: "", section: "", page: "1" });
  const sections = useOptions("sections");
  const list = useList<any>("receipts", f);
  const start = useStartReception();
  const [detail, setDetail] = useState<any>(null);
  const [trace, setTrace] = useState<number | null>(null);
  return (
    <div>
      <PageHeader title="Ingresos" subtitle="Recepción de reactivos e insumos por escaneo de códigos de barras o ingreso manual.">
        {can("receipts.create") && <Button onClick={start}><Plus size={16} />Registrar ingreso</Button>}
      </PageHeader>
      {can("receipts.create") && <PendingReceptions />}
      <div className="mb-3 flex flex-wrap gap-2">
        <input className="input max-w-xs" placeholder="N.º de ingreso, documento o lote" value={f.search} onChange={(e) => setF({ search: e.target.value })} aria-label="Buscar" />
        <select className="input w-auto" value={f.section} onChange={(e) => setF({ section: e.target.value })} aria-label="Sección">
          <option value="">Todas las secciones</option>{sections.map((s: any) => <option key={s.id} value={s.id}>{s.name}</option>)}
        </select>
      </div>
      {list.isError && <ErrorNote>{(list.error as Error).message}</ErrorNote>}
      <DataTable rows={list.data?.results ?? []} loading={list.isLoading} rowKey={(r) => r.id} columns={[
        { header: "N.º", cell: (r) => <button className="font-mono text-primary hover:underline" onClick={() => setDetail(r)}>{r.number}</button> },
        { header: "Fecha", cell: (r) => fmtDate(r.received_at) },
        { header: "Sección", cell: (r) => r.section_name },
        { header: "Proveedor", cell: (r) => r.supplier_name ?? "—" },
        { header: "Documento", cell: (r) => r.document_number || "—" },
        { header: "Ítems", className: "text-right", cell: (r) => r.items.length },
        { header: "Recibió", cell: (r) => r.received_by_name },
      ]} />
      <Pagination page={Number(f.page)} count={list.data?.count ?? 0} onPage={(p) => setF({ page: String(p) })} />
      {detail && (
        <Modal title={`Ingreso ${detail.number}`} onClose={() => { setDetail(null); setTrace(null); }} wide>
          <dl className="mb-3 grid grid-cols-2 gap-x-6 gap-y-1 text-sm sm:grid-cols-3">
            {[["Fecha", fmtDate(detail.received_at)], ["Sección", detail.section_name], ["Proveedor", detail.supplier_name ?? "—"], ["Motivo", detail.reason_label ?? "—"], ["Documento", detail.document_number || "—"], ["Orden de compra", detail.purchase_order_number || "—"],
              ["Temperatura", detail.reception_temperature ? `${detail.reception_temperature} °C` : "—"], ["Embalaje", detail.packaging_ok ? "Íntegro" : "Con daños"], ["Recibió", detail.received_by_name], ["Discrepancias", detail.discrepancies || "—"]]
              .map(([k, v]) => <div key={k}><dt className="text-xs text-slate-500">{k}</dt><dd>{v}</dd></div>)}
          </dl>
          <DataTable rows={detail.items} rowKey={(i: any) => i.id} columns={[
            { header: "Producto", cell: (i: any) => i.product_name },
            { header: "Lote", cell: (i: any) => <span>{i.lot_number} <span className="font-mono text-xs text-slate-500">{i.lot_code}</span></span> },
            { header: "Vencimiento", cell: (i: any) => fmtDate(i.expiry_date) },
            { header: "Ubicación", cell: (i: any) => i.location_path ?? i.location_code },
            { header: "Cantidad", className: "text-right", cell: (i: any) => fmtQty(i.quantity) },
            { header: "", className: "text-right", cell: (i: any) => <Button variant="ghost" className="py-1 text-xs" onClick={() => setTrace(trace === i.id ? null : i.id)}>Código escaneado</Button> },
          ]} />
          {trace && <div className="mt-2 rounded-md border border-slate-200 p-3 dark:border-slate-800"><ScannedCodes receiptItem={trace} /></div>}
          {detail.notes && <p className="mt-2 whitespace-pre-line text-sm text-slate-600 dark:text-slate-400">{detail.notes}</p>}
          <div className="mt-4"><Attachments entity="receipt" id={detail.id} canManage={can("receipts.create")} kinds={["invoice", "delivery_note", "coa", "image", "other"]} /></div>
        </Modal>
      )}
    </div>
  );
}
