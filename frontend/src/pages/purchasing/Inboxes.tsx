import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, Eye, Link2, Plus, ShoppingCart, X } from "lucide-react";
import { FormEvent, useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { api, fmtMoney, fmtQty } from "../../api";
import { useAuth } from "../../auth";
import { useCounters } from "../../components/NotificationBell";
import { SearchSelect } from "../../components/SearchSelect";
import { useFilters, useList, useOptions } from "../../hooks";
import { Button, DataTable, ErrorNote, Field, Modal, PageHeader, Pagination, useConfirm, useToast } from "../../ui";
import { FILTER_DEFAULTS, numberLink, PriorityBadge, RequestFilters, requestColumns, Tabs, useMeta } from "./common";
import RequestForm from "./RequestForm";

const MINE_TABS = [
  { key: "draft", label: "Borradores", status: "draft" },
  { key: "pending", label: "Pendientes", status: "pending,in_review" },
  { key: "changes", label: "Correcciones solicitadas", status: "changes_requested" },
  { key: "approved", label: "Aprobadas", status: "approved,partially_approved" },
  { key: "rejected", label: "Rechazadas", status: "rejected" },
  { key: "purchasing", label: "En compra", status: "in_purchasing,ordered,partially_received" },
  { key: "received", label: "Recibidas", status: "received,completed" },
  { key: "cancelled", label: "Canceladas", status: "cancelled" },
  { key: "all", label: "Todas", status: "" },
];

function useRequestList(scope: string, f: Record<string, string>, status: string, extra: Record<string, string> = {}) {
  const params: Record<string, string> = { scope, page: f.page, ...extra };
  for (const [k, v] of Object.entries(f)) if (v && k !== "page") params[k] = v;
  if (status && !f.status) params.status = status;
  return useList<any>("purchase-requests", params);
}

/** «Mis solicitudes de compra»: lo que creó el usuario, por estado. */
export function MyRequests() {
  const { can } = useAuth();
  const meta = useMeta();
  const counters = useCounters(true).data;
  const [sp] = useSearchParams();
  const [f, setF] = useFilters("my-purchase-requests", { ...FILTER_DEFAULTS, tab: "pending" });
  const tab = MINE_TABS.find((t) => t.key === f.tab) ?? MINE_TABS[1];
  const { tab: _t, ...rest } = f; void _t;
  const list = useRequestList("mine", rest, tab.status);
  const [creating, setCreating] = useState(sp.get("nueva") === "1");
  return (
    <div>
      <PageHeader title="Mis solicitudes de compra" subtitle="Cree solicitudes, guárdelas como borrador y siga su aprobación, compra y recepción.">
        {can("purchasing.request") && <Button onClick={() => setCreating(true)}><Plus size={16} />Nueva solicitud</Button>}
      </PageHeader>
      <Tabs value={tab.key} onChange={(k) => setF({ tab: k })} tabs={MINE_TABS.map((t) => ({ key: t.key, label: t.label, count: t.key === "changes" ? counters?.corrections : undefined }))} />
      <RequestFilters f={f} setF={setF} meta={meta} fields={["section", "priority", "date"]} />
      {list.isError && <ErrorNote>{(list.error as Error).message}</ErrorNote>}
      <DataTable rows={list.data?.results ?? []} loading={list.isLoading} rowKey={(r) => r.id} empty="No tiene solicitudes en este estado."
        columns={requestColumns({ requester: false, wait: tab.key === "pending", limit: meta?.dashboard.overdue_hours })} />
      <Pagination page={Number(f.page)} count={list.data?.count ?? 0} onPage={(p) => setF({ page: String(p) })} />
      {creating && <RequestForm initialProduct={sp.get("producto") || ""} onClose={() => setCreating(false)} />}
    </div>
  );
}

/** «Solicitudes por aprobar»: las que esperan una decisión del usuario, más su historial de decisiones. */
export function ApprovalInbox() {
  const meta = useMeta();
  const toast = useToast();
  const qc = useQueryClient();
  const nav = useNavigate();
  const [confirm, confirmNode] = useConfirm();
  const [f, setF] = useFilters("approval-inbox", { ...FILTER_DEFAULTS, tab: "pending" });
  const { tab, ...rest } = f;
  const list = useRequestList("approvals", rest, "", tab === "history" ? { history: "1" } : {});
  const quickApprove = async (r: any) => {
    if (!(await confirm(`¿Aprobar la totalidad de ${r.number} (${fmtMoney(r.total_estimated, r.currency)})?`, "Aprobar"))) return;
    try {
      await api(`/purchase-requests/${r.id}/approve/`, { method: "POST", body: {} });
      toast("ok", `${r.number} aprobada.`);
      ["purchase-requests", "purchase-counters", "unread", "approver-dashboard"].forEach((k) => qc.invalidateQueries({ queryKey: [k] }));
    } catch (e) { toast("error", (e as Error).message); }
  };
  return (
    <div>
      <PageHeader title="Solicitudes por aprobar" subtitle="Solicitudes que esperan su decisión. Para rechazar, aprobar parcialmente o pedir correcciones, abra la solicitud." />
      <Tabs value={tab} onChange={(k) => setF({ tab: k })} tabs={[{ key: "pending", label: "Pendientes de mi decisión" }, { key: "history", label: "Ya decididas por mí" }]} />
      <RequestFilters f={f} setF={setF} meta={meta} fields={["section", "requested_by", "priority", "supplier", "date", "amount", ...(tab === "history" ? ["status"] : [])]} />
      {list.isError && <ErrorNote>{(list.error as Error).message}</ErrorNote>}
      <DataTable rows={list.data?.results ?? []} loading={list.isLoading} rowKey={(r) => r.id}
        empty={tab === "pending" ? "No tiene solicitudes pendientes de aprobación." : "Aún no ha decidido solicitudes."}
        columns={requestColumns({ wait: tab === "pending", limit: meta?.dashboard.overdue_hours, actions: (r) => (
          <div className="flex gap-1">
            <Button variant="ghost" onClick={() => nav(`/solicitudes/${r.id}`)} aria-label={`Revisar ${r.number}`}><Eye size={15} />Revisar</Button>
            {tab === "pending" && <Button variant="ghost" className="text-green-700" onClick={() => quickApprove(r)} aria-label={`Aprobar ${r.number}`}><Check size={15} />Aprobar</Button>}
            {tab === "pending" && <Button variant="ghost" className="text-red-700" onClick={() => nav(`/solicitudes/${r.id}?accion=rechazar`)} aria-label={`Rechazar ${r.number}`}><X size={15} />Rechazar</Button>}
          </div>
        ) })} />
      <Pagination page={Number(f.page)} count={list.data?.count ?? 0} onPage={(p) => setF({ page: String(p) })} />
      {confirmNode}
    </div>
  );
}

const PURCHASE_TABS = [
  { key: "new", label: "Por gestionar", status: "approved,partially_approved" },
  { key: "management", label: "En gestión", status: "in_purchasing" },
  { key: "ordered", label: "Ordenadas", status: "ordered" },
  { key: "partial", label: "Recepción parcial", status: "partially_received" },
  { key: "received", label: "Recibidas", status: "received" },
  { key: "completed", label: "Finalizadas", status: "completed" },
];

/** «Solicitudes aprobadas»: bandeja de compras para generar órdenes y seguir la recepción. */
export function ApprovedInbox() {
  const meta = useMeta();
  const { can } = useAuth();
  const counters = useCounters(true).data;
  const [sp, setSp] = useSearchParams();
  const [f, setF] = useFilters("approved-inbox", { ...FILTER_DEFAULTS, tab: "new" });
  const tab = PURCHASE_TABS.find((t) => t.key === f.tab) ?? PURCHASE_TABS[0];
  const { tab: _t, ...rest } = f; void _t;
  const list = useRequestList("purchasing", rest, tab.status);
  const [ordering, setOrdering] = useState<number | "all" | null>(sp.get("orden") ? Number(sp.get("orden")) : null);
  useEffect(() => { if (sp.get("orden")) { sp.delete("orden"); setSp(sp, { replace: true }); } }, [sp, setSp]);
  return (
    <div>
      <PageHeader title="Solicitudes aprobadas" subtitle="Genere órdenes de compra con lo autorizado (puede consolidar varias solicitudes) y siga la recepción.">
        {can("purchasing.manage") && <Button onClick={() => setOrdering("all")}><ShoppingCart size={16} />Generar orden de compra</Button>}
      </PageHeader>
      <Tabs value={tab.key} onChange={(k) => setF({ tab: k })} tabs={PURCHASE_TABS.map((t) => ({ key: t.key, label: t.label, count: t.key === "new" ? counters?.purchasing : undefined }))} />
      <RequestFilters f={f} setF={setF} meta={meta} fields={["section", "requested_by", "priority", "supplier", "date", "amount"]} />
      {list.isError && <ErrorNote>{(list.error as Error).message}</ErrorNote>}
      <DataTable rows={list.data?.results ?? []} loading={list.isLoading} rowKey={(r) => r.id} empty="No hay solicitudes en este estado."
        columns={requestColumns({ actions: (r) => (
          <div className="flex gap-1">
            <Link className="rounded px-2 py-1 text-sm text-primary hover:bg-slate-100 dark:hover:bg-slate-800" to={`/solicitudes/${r.id}`}>Ver</Link>
            {can("purchasing.manage") && ["approved", "partially_approved", "in_purchasing", "ordered", "partially_received"].includes(r.status) &&
              <Button variant="ghost" onClick={() => setOrdering(r.id)}><ShoppingCart size={15} />Generar OC</Button>}
          </div>
        ) })} />
      <Pagination page={Number(f.page)} count={list.data?.count ?? 0} onPage={(p) => setF({ page: String(p) })} />
      {ordering !== null && <GenerateOrder requestId={ordering === "all" ? undefined : ordering} onClose={() => setOrdering(null)} />}
    </div>
  );
}

/** Genera una orden de compra con cantidades autorizadas pendientes, de una o varias solicitudes. */
export function GenerateOrder({ requestId, onClose }: { requestId?: number; onClose: () => void }) {
  const toast = useToast();
  const qc = useQueryClient();
  const { can } = useAuth();
  const suppliers = useOptions("suppliers", { is_active: true });
  const items = useQuery({ queryKey: ["purchasable-items"], queryFn: () => api<any[]>("/purchase-purchasable-items/") });
  const [v, setV] = useState({ supplier: "", currency: "CLP", expected_date: "", quotation_reference: "", notes: "" });
  const [picked, setPicked] = useState<Record<number, { on: boolean; qty: string; price: string }>>({});
  const [linking, setLinking] = useState<any>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const rows = items.data ?? [];
  useEffect(() => {
    if (!items.data) return;
    setPicked((prev) => {
      const next = { ...prev };
      for (const i of items.data) if (!next[i.id]) next[i.id] = { on: requestId ? i.request === requestId && i.in_catalog : false, qty: String(Number(i.pending)), price: i.unit_price ?? "" };
      return next;
    });
  }, [items.data, requestId]);
  useEffect(() => {
    // Proveedor sugerido común de lo seleccionado, si lo hay.
    if (v.supplier) return;
    const sel = rows.filter((i) => picked[i.id]?.on && i.supplier);
    if (sel.length && sel.every((i) => i.supplier === sel[0].supplier)) setV((x) => ({ ...x, supplier: String(sel[0].supplier) }));
  }, [picked, rows, v.supplier]);
  const selected = rows.filter((i) => picked[i.id]?.on);
  const currencies = useMemo(() => new Set(selected.map((i) => i.currency)), [selected]);
  const submit = async (e: FormEvent) => {
    e.preventDefault(); setBusy(true); setError("");
    try {
      const o = await api("/purchase-orders/", { method: "POST", body: {
        ...v, expected_date: v.expected_date || null,
        request_lines: selected.map((i) => ({ request_item: i.id, quantity: picked[i.id].qty, unit_price: picked[i.id].price === "" ? null : picked[i.id].price })),
      } });
      toast("ok", `Orden ${o.number} creada en borrador. Continúe su aprobación y envío en «Órdenes de compra».`);
      ["purchase-requests", "purchase-orders", "purchasable-items", "purchase-counters"].forEach((k) => qc.invalidateQueries({ queryKey: [k] }));
      onClose();
    } catch (err) { setError((err as Error).message); } finally { setBusy(false); }
  };
  return (
    <Modal title="Generar orden de compra" onClose={onClose} wide>
      <form onSubmit={submit} className="space-y-3">
        <p className="text-sm text-slate-600 dark:text-slate-400">Solo se muestran cantidades autorizadas que aún no están en otra orden. Puede consolidar productos de varias solicitudes y secciones; cada orden queda vinculada a sus solicitudes.</p>
        <div className="max-h-80 overflow-auto rounded-md border border-slate-200 dark:border-slate-800">
          <table className="min-w-full text-sm">
            <thead><tr><th className="th" /><th className="th">Solicitud</th><th className="th">Producto</th><th className="th text-right">Pendiente</th><th className="th">Cantidad a ordenar</th><th className="th">Precio unit.</th></tr></thead>
            <tbody>
              {rows.map((i) => (
                <tr key={i.id} className={requestId && i.request === requestId ? "bg-primary/5" : ""}>
                  <td className="td"><input type="checkbox" disabled={!i.in_catalog} aria-label={`Incluir ${i.name}`} checked={!!picked[i.id]?.on} onChange={(e) => setPicked({ ...picked, [i.id]: { ...picked[i.id], on: e.target.checked } })} /></td>
                  <td className="td">{numberLink({ id: i.request, number: i.request_number })}<div className="text-xs text-slate-500">{i.section} · <PriorityBadge value={i.priority} label={meta(i.priority)} /></div></td>
                  <td className="td">{i.product_code ? <span className="font-mono text-xs text-slate-500">{i.product_code} </span> : null}{i.name}
                    {!i.in_catalog && <div className="text-xs text-orange-700">Producto nuevo: asócielo al catálogo para ordenarlo. {can("purchasing.manage_approved") && <button type="button" className="inline-flex items-center gap-0.5 text-primary hover:underline" onClick={() => setLinking(i)}><Link2 size={12} />Asociar</button>}</div>}
                    {i.supplier_name && <div className="text-xs text-slate-500">Prov. sugerido: {i.supplier_name}</div>}</td>
                  <td className="td text-right">{fmtQty(i.pending)}</td>
                  <td className="td"><input type="number" min="0.001" max={Number(i.pending)} step="any" className="input w-28" aria-label={`Cantidad de ${i.name}`} disabled={!picked[i.id]?.on} value={picked[i.id]?.qty ?? ""} onChange={(e) => setPicked({ ...picked, [i.id]: { ...picked[i.id], qty: e.target.value } })} /></td>
                  <td className="td"><input type="number" min="0" step="any" className="input w-28" aria-label={`Precio de ${i.name}`} disabled={!picked[i.id]?.on} value={picked[i.id]?.price ?? ""} onChange={(e) => setPicked({ ...picked, [i.id]: { ...picked[i.id], price: e.target.value } })} /><span className="ml-1 text-xs text-slate-500">{i.currency}</span></td>
                </tr>
              ))}
              {!items.isLoading && rows.length === 0 && <tr><td className="td text-slate-500" colSpan={6}>No hay cantidades autorizadas pendientes de ordenar.</td></tr>}
            </tbody>
          </table>
        </div>
        {currencies.size > 1 && <p className="text-sm text-orange-700">Los precios estimados de lo seleccionado están en monedas distintas ({[...currencies].join(", ")}). Indique los precios en la moneda de la orden; no se convierten automáticamente.</p>}
        <div className="grid gap-3 sm:grid-cols-4">
          <Field label="Proveedor" required className="sm:col-span-2"><select name="supplier" className="input" required value={v.supplier} onChange={(e) => setV({ ...v, supplier: e.target.value })}><option value="">— Seleccione —</option>{suppliers.map((s: any) => <option key={s.id} value={s.id}>{s.trade_name || s.legal_name}</option>)}</select></Field>
          <Field label="Moneda"><select className="input" value={v.currency} onChange={(e) => setV({ ...v, currency: e.target.value })}>{["CLP", "USD", "EUR"].map((c) => <option key={c}>{c}</option>)}</select></Field>
          <Field label="Entrega estimada"><input type="date" className="input" value={v.expected_date} onChange={(e) => setV({ ...v, expected_date: e.target.value })} /></Field>
          <Field label="Cotización" className="sm:col-span-2"><input className="input" value={v.quotation_reference} onChange={(e) => setV({ ...v, quotation_reference: e.target.value })} /></Field>
          <Field label="Observaciones" className="sm:col-span-2"><input className="input" value={v.notes} onChange={(e) => setV({ ...v, notes: e.target.value })} /></Field>
        </div>
        <ErrorNote>{error}</ErrorNote>
        <div className="flex justify-end gap-2"><Button variant="secondary" onClick={onClose}>Cancelar</Button><Button type="submit" disabled={busy || selected.length === 0}><ShoppingCart size={15} />Crear orden con {selected.length} producto(s)</Button></div>
      </form>
      {linking && <LinkProduct item={linking} onClose={() => setLinking(null)} onDone={() => { setLinking(null); items.refetch(); }} />}
    </Modal>
  );
}

function meta(priority: string) { return ({ low: "Baja", normal: "Normal", high: "Alta", urgent: "Urgente" } as Record<string, string>)[priority] ?? priority; }

function LinkProduct({ item, onClose, onDone }: { item: any; onClose: () => void; onDone: () => void }) {
  const toast = useToast();
  const products = useOptions("products", { is_active: true });
  const [product, setProduct] = useState("");
  const [error, setError] = useState("");
  const save = async () => {
    try {
      await api(`/purchase-requests/${item.request}/link-product/`, { method: "POST", body: { item: item.id, product: Number(product) } });
      toast("ok", `«${item.name}» quedó asociado al catálogo.`); onDone();
    } catch (e) { setError((e as Error).message); }
  };
  return (
    <Modal title={`Asociar «${item.name}» al catálogo`} onClose={onClose}>
      <div className="space-y-3 text-sm">
        <p>Elija el producto del catálogo que corresponde. Si no existe, créelo primero en <Link className="text-primary hover:underline" to="/productos">Productos</Link>.</p>
        <Field label="Producto del catálogo" required>
          <SearchSelect value={product} onChange={setProduct} options={products.map((p: any) => ({ value: String(p.id), label: `${p.internal_code} · ${p.name}` }))} placeholder="Buscar producto…" />
        </Field>
        <ErrorNote>{error}</ErrorNote>
        <div className="flex justify-end gap-2"><Button variant="secondary" onClick={onClose}>Cancelar</Button><Button disabled={!product} onClick={save}>Asociar</Button></div>
      </div>
    </Modal>
  );
}

/** «Solicitudes de compra»: todas las visibles para el usuario (su sección o todas, según permiso). */
export function RequestsAll() {
  const meta = useMeta();
  const [f, setF] = useFilters("purchase-requests-all", FILTER_DEFAULTS);
  const list = useRequestList("", f, "");
  return (
    <div>
      <PageHeader title="Solicitudes de compra" subtitle="Consulta de todas las solicitudes que su permiso le permite ver." />
      <RequestFilters f={f} setF={setF} meta={meta} fields={["section", "requested_by", "priority", "supplier", "status", "date", "amount"]} />
      {list.isError && <ErrorNote>{(list.error as Error).message}</ErrorNote>}
      <DataTable rows={list.data?.results ?? []} loading={list.isLoading} rowKey={(r) => r.id} columns={requestColumns({})} />
      <Pagination page={Number(f.page)} count={list.data?.count ?? 0} onPage={(p) => setF({ page: String(p) })} />
    </div>
  );
}
