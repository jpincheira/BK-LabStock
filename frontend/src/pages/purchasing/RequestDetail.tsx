import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Ban, Check, CheckCheck, ClipboardCheck, Copy, History, Pencil, RotateCcw, Send, Trash2, UserCog, X } from "lucide-react";
import { useEffect, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { api, fmtDate, fmtDateTime, fmtMoney, fmtQty } from "../../api";
import { useAuth } from "../../auth";
import { Attachments } from "../../components/Attachments";
import { Button, DataTable, ErrorNote, Field, Modal, PageHeader, StateBadge, useToast } from "../../ui";
import { PriorityBadge, StatusPill, useMeta, Wait } from "./common";
import RequestForm from "./RequestForm";

type Dialog = null | "approve" | "partial" | "reject" | "changes" | "cancel" | "reassign" | "complete" | "delete" | "audit";

/** Detalle de una solicitud: productos con stock, cotizaciones, historial visual, versiones y acciones.
 * Es la página a la que apuntan los enlaces de los correos; exige sesión iniciada y permisos. */
export default function RequestDetail() {
  const { id } = useParams();
  const { can } = useAuth();
  const toast = useToast();
  const qc = useQueryClient();
  const nav = useNavigate();
  const meta = useMeta();
  const q = useQuery({ queryKey: ["purchase-request", id], queryFn: () => api(`/purchase-requests/${id}/`), retry: false });
  const [dialog, setDialog] = useState<Dialog>(null);
  const [editing, setEditing] = useState(false);
  const [notes, setNotes] = useState("");
  const [reason, setReason] = useState("");
  const [partial, setPartial] = useState<Record<number, { qty: string; reason: string }>>({});
  const [reassign, setReassign] = useState({ from_user: "", to_user: "" });
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const r = q.data;
  const [sp, setSp] = useSearchParams();
  // Desde la bandeja «Rechazar» abre directamente el diálogo de rechazo.
  useEffect(() => {
    if (r && sp.get("accion") === "rechazar") {
      if (r.allowed_actions.includes("reject")) { setNotes(""); setReason(""); setError(""); setDialog("reject"); }
      sp.delete("accion"); setSp(sp, { replace: true });
    }
  }, [r, sp, setSp]);
  const candidates = useQuery({ queryKey: ["approver-candidates", id], queryFn: () => api<any[]>(`/purchase-requests/${id}/approver-candidates/`), enabled: dialog === "reassign" });
  const audit = useQuery({ queryKey: ["purchase-request-audit", id], queryFn: () => api<any[]>(`/purchase-requests/${id}/audit/`), enabled: dialog === "audit" });

  if (q.isError) return <div><PageHeader title="Solicitud de compra" /><ErrorNote>{(q.error as any)?.status === 404 ? "La solicitud no existe o no tiene permiso para verla." : (q.error as Error).message}</ErrorNote></div>;
  if (!r) return <p className="text-slate-500">Cargando…</p>;
  const A = new Set<string>(r.allowed_actions);
  const open = (d: Dialog) => {
    setNotes(""); setReason(""); setError("");
    if (d === "partial") setPartial(Object.fromEntries(r.items.map((i: any) => [i.id, { qty: String(Number(i.approved_quantity ?? i.quantity)), reason: "" }])));
    setDialog(d);
  };
  const refresh = (data?: any) => {
    if (data) qc.setQueryData(["purchase-request", id], data);
    ["purchase-requests", "purchase-counters", "unread", "approver-dashboard"].forEach((k) => qc.invalidateQueries({ queryKey: [k] }));
  };
  const act = async (path: string, body: any, msg: string) => {
    setBusy(true); setError("");
    try {
      const data = await api(`/purchase-requests/${r.id}/${path}/`, { method: "POST", body });
      refresh(data); setDialog(null); toast("ok", msg);
      return data;
    } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  };
  const remove = async () => {
    try { await api(`/purchase-requests/${r.id}/`, { method: "DELETE" }); refresh(); toast("ok", "Borrador eliminado."); nav("/mis-solicitudes"); }
    catch (e) { setError((e as Error).message); }
  };
  const duplicate = async () => {
    try { const n = await api(`/purchase-requests/${r.id}/duplicate/`, { method: "POST" }); refresh(); toast("ok", `Se creó ${n.number} a partir de esta solicitud.`); nav(`/solicitudes/${n.id}`); }
    catch (e) { toast("error", (e as Error).message); }
  };
  const review = async () => { if (r.status === "pending" && A.has("review")) { try { refresh(await api(`/purchase-requests/${r.id}/review/`, { method: "POST" })); } catch { /* opcional */ } } };
  const stock = (i: any) => r.current_stock?.[String(i.product)];
  const orders = (i: any) => r.purchasing.filter((o: any) => o.item === i.id);
  const decided = r.items.some((i: any) => i.approved_quantity !== null) || ["approved", "partially_approved"].includes(r.status);
  const reasonObj = meta?.rejection_reasons.find((x) => String(x.id) === reason);

  return (
    <div className="max-w-6xl">
      <Link to={-1 as any} onClick={(e) => { e.preventDefault(); nav(-1); }} className="mb-2 inline-flex items-center gap-1 text-sm text-slate-500 hover:text-slate-800"><ArrowLeft size={14} />Volver</Link>
      <PageHeader title={`Solicitud de compra ${r.number}`} subtitle={`${r.section_name}${r.cost_center ? ` · Centro de costo ${r.cost_center}` : ""} · Solicitada por ${r.requested_by_name}`}>
        <StatusPill color={r.color} label={r.status_label} />
        <PriorityBadge value={r.priority} label={r.priority_label} />
      </PageHeader>

      {r.approver_missing && r.status === "draft" && <ErrorNote>No hay un aprobador válido configurado para esta solicitud. Se avisó a los responsables de los flujos de aprobación; vuelva a enviarla cuando lo configuren.</ErrorNote>}
      {r.status === "changes_requested" && <div className="mb-3 rounded-md bg-orange-50 p-3 text-sm text-orange-900 dark:bg-orange-950 dark:text-orange-200"><b>Correcciones solicitadas:</b> {r.resolution_notes}</div>}
      {r.status === "rejected" && <div className="mb-3 rounded-md bg-red-50 p-3 text-sm text-red-900 dark:bg-red-950 dark:text-red-200"><b>Rechazada</b> por {r.resolved_by_name} el {fmtDateTime(r.resolved_at)}. Motivo: {r.rejection_reason_label}{r.resolution_notes && ` — ${r.resolution_notes}`}</div>}

      {/* Acciones disponibles según permisos y estado (el servidor vuelve a validarlas). */}
      <div className="mb-4 flex flex-wrap gap-2" onMouseEnter={review}>
        {A.has("approve") && <Button onClick={() => open("approve")} className="bg-green-600 hover:bg-green-700"><Check size={15} />Aprobar solicitud</Button>}
        {A.has("approve_partial") && <Button variant="secondary" onClick={() => open("partial")}><CheckCheck size={15} />Aprobar parcialmente</Button>}
        {A.has("request_changes") && <Button variant="secondary" onClick={() => open("changes")} className="border-orange-400 text-orange-700"><RotateCcw size={15} />Solicitar correcciones</Button>}
        {A.has("reject") && <Button variant="danger" onClick={() => open("reject")}><X size={15} />Rechazar solicitud</Button>}
        {A.has("edit") && <Button variant="secondary" onClick={() => setEditing(true)}><Pencil size={15} />Editar</Button>}
        {A.has("submit") && <Button onClick={() => act("submit", {}, "Solicitud enviada a aprobación.")} disabled={busy}><Send size={15} />{r.status === "changes_requested" ? "Reenviar para aprobación" : "Enviar para aprobación"}</Button>}
        {A.has("start_management") && <Button variant="secondary" onClick={() => act("start-management", {}, "Solicitud en gestión de compras.")}><ClipboardCheck size={15} />Tomar en gestión</Button>}
        {A.has("start_management") || ["in_purchasing", "partially_approved", "approved"].includes(r.status) ? (can("purchasing.manage") && <Link to={`/solicitudes-aprobadas?orden=${r.id}`} className="inline-flex items-center gap-1.5 rounded-md border border-slate-300 px-3 py-2 text-sm font-medium hover:bg-slate-50 dark:border-slate-700">Generar orden de compra</Link>) : null}
        {A.has("complete") && <Button variant="secondary" onClick={() => open("complete")}><ClipboardCheck size={15} />{r.status === "received" ? "Finalizar" : "Cerrar con productos no recibidos"}</Button>}
        {A.has("reassign") && <Button variant="secondary" onClick={() => open("reassign")}><UserCog size={15} />Reasignar aprobador</Button>}
        {A.has("duplicate") && <Button variant="secondary" onClick={duplicate}><Copy size={15} />Crear nueva a partir de esta</Button>}
        {A.has("cancel") && <Button variant="secondary" onClick={() => open("cancel")}><Ban size={15} />Cancelar solicitud</Button>}
        {A.has("delete") && <Button variant="ghost" onClick={() => open("delete")} className="text-red-700"><Trash2 size={15} />Eliminar borrador</Button>}
        {can("purchasing.history") && <Button variant="ghost" onClick={() => open("audit")}><History size={15} />Auditoría</Button>}
      </div>
      <ErrorNote>{!dialog && error}</ErrorNote>

      <div className="grid gap-4 lg:grid-cols-3">
        <div className="space-y-4 lg:col-span-2">
          <section className="card p-4">
            <dl className="grid grid-cols-2 gap-x-6 gap-y-2 text-sm sm:grid-cols-3">
              {[["Creada", fmtDateTime(r.created_at)], ["Enviada", fmtDateTime(r.submitted_at)], ["Fecha requerida", fmtDate(r.required_date)],
                ["Importe estimado", fmtMoney(r.estimated_total, r.currency)], ...(decided ? [["Importe aprobado", fmtMoney(r.approved_total, r.currency)]] : []),
                ["Versión", r.version], ...(r.parent_number ? [["Basada en", <Link key="p" className="text-primary hover:underline" to={`/solicitudes/${r.parent}`}>{r.parent_number}</Link>]] : []),
                ...(r.status === "pending" || r.status === "in_review" ? [["En espera", <Wait key="w" hours={r.waiting_hours} limit={meta?.dashboard.overdue_hours} />]] : []),
              ].map(([k, val]) => <div key={String(k)}><dt className="text-xs text-slate-500">{k}</dt><dd>{val as any}</dd></div>)}
            </dl>
            <div className="mt-3 text-sm"><div className="text-xs text-slate-500">Justificación</div><p className="whitespace-pre-wrap">{r.justification || "—"}</p></div>
            {r.notes && <div className="mt-2 text-sm"><div className="text-xs text-slate-500">Observaciones</div><p className="whitespace-pre-wrap">{r.notes}</p></div>}
            {r.derived.length > 0 && <p className="mt-2 text-sm">Solicitudes creadas a partir de esta: {r.derived.map((d: any) => <Link key={d.id} className="mr-2 text-primary hover:underline" to={`/solicitudes/${d.id}`}>{d.number}</Link>)}</p>}
          </section>

          <DataTable rows={r.items} rowKey={(i: any) => i.id} columns={[
            { header: "Producto", cell: (i: any) => <div><span className="font-mono text-xs text-slate-500">{i.product_code ?? "Nuevo"}</span> {i.name}<div className="text-xs text-slate-500">{[i.catalog_number && `Ref. ${i.catalog_number}`, i.brand_name, i.supplier_name && `Prov. sugerido: ${i.supplier_name}`].filter(Boolean).join(" · ")}</div>{i.notes && <div className="text-xs italic text-slate-500">{i.notes}</div>}</div> },
            { header: "Solicitado", className: "text-right", cell: (i: any) => `${fmtQty(i.quantity)} ${i.unit ?? ""}` },
            ...(decided ? [{ header: "Aprobado", className: "text-right", cell: (i: any) => <span className={i.approved_quantity !== null && Number(i.approved_quantity) < Number(i.quantity) ? "font-semibold text-orange-700" : ""} title={i.modification_reason}>{fmtQty(i.authorized_quantity)}{i.modification_reason && <span className="block text-xs font-normal text-slate-500">{i.modification_reason}</span>}</span> }] : []),
            { header: "Stock actual", className: "text-right", cell: (i: any) => { const s = stock(i); if (!s) return "—"; const low = i.min_stock_at_request !== null && Number(s.total) < Number(i.min_stock_at_request); return <span className={low ? "font-semibold text-orange-700" : ""} title={`Sección: ${fmtQty(s.section)} · Al solicitar: ${fmtQty(i.stock_at_request)}`}>{fmtQty(s.total)}</span>; } },
            { header: "Stock mínimo", className: "text-right", cell: (i: any) => fmtQty(i.min_stock_at_request) },
            ...(r.items.some((i: any) => i.unit_price !== null) ? [{ header: "Precio est.", className: "text-right", cell: (i: any) => fmtMoney(i.unit_price, r.currency) }, { header: "Subtotal", className: "text-right", cell: (i: any) => fmtMoney(i.unit_price !== null ? Number(i.unit_price) * Number(decided ? i.authorized_quantity : i.quantity) : null, r.currency) }] : []),
            ...(r.purchasing.length ? [{ header: "Compra", cell: (i: any) => orders(i).map((o: any) => <div key={o.order} className="text-xs"><span className="font-mono">{o.order_number}</span> · {fmtQty(o.quantity)} · recibido {fmtQty(o.received)} · {o.order_status_label}</div>) }] : []),
          ]} />

          {r.closure && (
            <section className={`card p-4 text-sm ${r.closure.kind === "admin" ? "border-amber-300 bg-amber-50/60 dark:bg-amber-950/30" : "border-green-300 bg-green-50/60 dark:bg-green-950/30"}`}>
              <h3 className="font-semibold">{r.closure.label}</h3>
              <p className="text-slate-600 dark:text-slate-300">{fmtDateTime(r.closure.at)} · {r.closure.by ?? "Sistema (automático)"}</p>
              {r.closure.notes && <p className="mt-1 whitespace-pre-wrap">Justificación: {r.closure.notes}</p>}
              {r.closure.unreceived?.length > 0 && <ul className="mt-1 ml-5 list-disc">{r.closure.unreceived.map((u: any, k: number) => <li key={k}>{u.producto}: {fmtQty(u.no_recibido)} no recibido(s) de {fmtQty(u.autorizado)} autorizado(s)</li>)}</ul>}
            </section>
          )}
          {r.reception_progress?.length > 0 && r.purchasing.length > 0 && (
            <section className="card p-4 text-sm">
              <h3 className="mb-2 text-xs font-semibold uppercase tracking-wide text-slate-500">Avance de recepción (todas las órdenes de compra)</h3>
              {r.reception_progress.map((p: any) => {
                const pct = Number(p.authorized) ? Math.min(100, (Number(p.received) / Number(p.authorized)) * 100) : 0;
                return (
                  <div key={p.item} className="mb-2">
                    <div className="flex justify-between text-xs"><span>{p.product}</span><span>{fmtQty(p.received)} de {fmtQty(p.authorized)} recibido(s){Number(p.pending) > 0 && <b className="ml-1 text-amber-700">· pendiente {fmtQty(p.pending)}</b>}</span></div>
                    <div className="mt-1 h-2 rounded bg-slate-200 dark:bg-slate-800"><div className={`h-2 rounded ${pct >= 100 ? "bg-green-600" : "bg-primary"}`} style={{ width: `${pct}%` }} /></div>
                  </div>
                );
              })}
            </section>
          )}

          <Attachments entity="purchase_request" id={r.id} canManage={A.has("edit") || can("purchasing.manage_approved")} kinds={["quote", "datasheet", "other"]} title="Cotizaciones y documentos" />

          {r.versions.length > 1 && (
            <section className="card p-4">
              <h3 className="mb-2 text-sm font-semibold">Versiones enviadas</h3>
              <ul className="space-y-1 text-sm">{r.versions.map((v: any) => <li key={v.version}><b>Versión {v.version}</b> · {fmtDateTime(v.created_at)} · {v.created_by}: {v.data.items.map((i: any) => `${i.name} × ${fmtQty(i.quantity)}`).join(", ")}</li>)}</ul>
            </section>
          )}
        </div>

        <aside className="space-y-4">
          <section className="card p-4">
            <h3 className="mb-2 text-sm font-semibold">Aprobación</h3>
            {r.approvals_history.length === 0 && <p className="text-sm text-slate-500">Aún no se envía a aprobación.</p>}
            <ul className="space-y-2 text-sm">
              {r.approvals_history.filter((a: any) => a.is_active || a.decision).map((a: any, k: number) => (
                <li key={k} className="flex items-start justify-between gap-2">
                  <div><div className="font-medium">{a.user}</div><div className="text-xs text-slate-500">Ronda {a.round} · nivel {a.level} · {a.kind_label}{a.mode === "all" ? " · requiere todos" : ""}{a.rule ? ` · ${a.rule}` : ""}</div>{a.notes && <div className="text-xs italic">{a.notes}</div>}</div>
                  <span className="text-right text-xs">{a.decision ? <StateBadge state={a.decision === "rejected" ? "rejected" : a.decision === "changes" ? "warning" : "approved"} label={a.decision_label} /> : <StateBadge state="pending" label="Pendiente" />}<div className="text-slate-500">{a.decided_at && fmtDateTime(a.decided_at)}</div></span>
                </li>
              ))}
            </ul>
          </section>
          <section className="card p-4">
            <h3 className="mb-2 text-sm font-semibold">Historial de estados</h3>
            <ol className="relative ml-2 space-y-3 border-l border-slate-200 pl-4 text-sm dark:border-slate-700">
              {r.timeline.map((e: any, k: number) => {
                const st = meta?.statuses.find((s) => s.value === e.to);
                return (
                  <li key={k}>
                    <span className="absolute -left-[5px] mt-1.5 h-2.5 w-2.5 rounded-full bg-primary" aria-hidden />
                    <div className="flex flex-wrap items-center gap-2">{st && e.from !== e.to ? <StatusPill color={st.color} label={st.label} /> : <span className="font-medium">{EVENT_LABELS[e.action] ?? e.action}</span>}</div>
                    <div className="text-xs text-slate-500">{fmtDateTime(e.at)} · {e.user}</div>
                    {e.detail && <div className="text-xs text-slate-700 dark:text-slate-300">{e.detail}</div>}
                  </li>
                );
              })}
            </ol>
          </section>
        </aside>
      </div>

      {editing && <RequestForm request={r} onClose={() => { setEditing(false); q.refetch(); }} />}

      {dialog === "approve" && (
        <Modal title={`Aprobar ${r.number}`} onClose={() => setDialog(null)}>
          <div className="space-y-3 text-sm">
            <p>Se aprobará la totalidad de lo solicitado ({fmtMoney(r.estimated_total, r.currency)}). {r.approval_level > 0 && "Si hay otro nivel de aprobación, la solicitud pasará a ese nivel."}</p>
            <Field label="Observaciones (opcional)"><textarea className="input" rows={3} value={notes} onChange={(e) => setNotes(e.target.value)} /></Field>
            <ErrorNote>{error}</ErrorNote>
            <div className="flex justify-end gap-2"><Button variant="secondary" onClick={() => setDialog(null)}>Volver</Button><Button className="bg-green-600 hover:bg-green-700" disabled={busy} onClick={() => act("approve", { notes }, "Solicitud aprobada.")}><Check size={15} />Confirmar aprobación</Button></div>
          </div>
        </Modal>
      )}
      {dialog === "partial" && (
        <Modal title={`Aprobar parcialmente ${r.number}`} onClose={() => setDialog(null)} wide>
          <div className="space-y-3 text-sm">
            <p>Indique la cantidad autorizada de cada producto. Con 0 se rechaza ese producto. Toda reducción exige un motivo, que verá el solicitante.</p>
            <table className="min-w-full text-sm"><thead><tr><th className="th">Producto</th><th className="th text-right">Solicitado</th><th className="th">Aprobado</th><th className="th">Motivo de la modificación</th></tr></thead>
              <tbody>{r.items.map((i: any) => (
                <tr key={i.id}><td className="td">{i.name}</td><td className="td text-right">{fmtQty(i.quantity)}</td>
                  <td className="td"><input type="number" min="0" max={Number(i.quantity)} step="any" className="input w-28" aria-label={`Cantidad aprobada de ${i.name}`} value={partial[i.id]?.qty ?? ""} onChange={(e) => setPartial({ ...partial, [i.id]: { ...partial[i.id], qty: e.target.value } })} /></td>
                  <td className="td"><input className="input" aria-label={`Motivo para ${i.name}`} value={partial[i.id]?.reason ?? ""} onChange={(e) => setPartial({ ...partial, [i.id]: { ...partial[i.id], reason: e.target.value } })} /></td></tr>
              ))}</tbody></table>
            <Field label="Observaciones generales (opcional)"><textarea className="input" rows={2} value={notes} onChange={(e) => setNotes(e.target.value)} /></Field>
            <ErrorNote>{error}</ErrorNote>
            <div className="flex justify-end gap-2"><Button variant="secondary" onClick={() => setDialog(null)}>Volver</Button><Button disabled={busy} onClick={() => act("approve", { notes, items: r.items.map((i: any) => ({ id: i.id, approved_quantity: partial[i.id]?.qty || "0", reason: partial[i.id]?.reason || "" })) }, "Solicitud aprobada parcialmente.")}><CheckCheck size={15} />Confirmar aprobación parcial</Button></div>
          </div>
        </Modal>
      )}
      {dialog === "reject" && (
        <Modal title={`Rechazar ${r.number}`} onClose={() => setDialog(null)}>
          <div className="space-y-3 text-sm">
            <p>El rechazo es definitivo: la solicitud se conserva con su historial y no pasa a compras. El solicitante podrá crear una nueva a partir de ella.</p>
            <Field label="Motivo del rechazo" required><select className="input" value={reason} onChange={(e) => setReason(e.target.value)}><option value="">— Seleccione —</option>{meta?.rejection_reasons.map((m) => <option key={m.id} value={m.id}>{m.label}</option>)}</select></Field>
            <Field label={reasonObj?.requires_notes ? "Observaciones (obligatorias para este motivo)" : "Observaciones"}><textarea className="input" rows={3} value={notes} onChange={(e) => setNotes(e.target.value)} /></Field>
            <ErrorNote>{error}</ErrorNote>
            <div className="flex justify-end gap-2"><Button variant="secondary" onClick={() => setDialog(null)}>Volver</Button><Button variant="danger" disabled={busy || !reason || (reasonObj?.requires_notes && !notes.trim())} onClick={() => act("reject", { reason: Number(reason), notes }, "Solicitud rechazada.")}><X size={15} />Confirmar rechazo</Button></div>
          </div>
        </Modal>
      )}
      {dialog === "changes" && (
        <Modal title={`Solicitar correcciones en ${r.number}`} onClose={() => setDialog(null)}>
          <div className="space-y-3 text-sm">
            <p>La solicitud vuelve al solicitante sin rechazarla. Al reenviarla se conserva la versión anterior.</p>
            <Field label="Qué debe corregirse" required><textarea className="input" rows={4} value={notes} onChange={(e) => setNotes(e.target.value)} /></Field>
            <ErrorNote>{error}</ErrorNote>
            <div className="flex justify-end gap-2"><Button variant="secondary" onClick={() => setDialog(null)}>Volver</Button><Button disabled={busy || !notes.trim()} onClick={() => act("request-changes", { notes }, "Se solicitaron correcciones.")}><RotateCcw size={15} />Devolver al solicitante</Button></div>
          </div>
        </Modal>
      )}
      {dialog === "cancel" && (
        <Modal title={`Cancelar ${r.number}`} onClose={() => setDialog(null)}>
          <div className="space-y-3 text-sm">
            <Field label="Motivo de la cancelación" required={r.status !== "draft"}><textarea className="input" rows={3} value={notes} onChange={(e) => setNotes(e.target.value)} /></Field>
            <ErrorNote>{error}</ErrorNote>
            <div className="flex justify-end gap-2"><Button variant="secondary" onClick={() => setDialog(null)}>Volver</Button><Button variant="danger" disabled={busy} onClick={() => act("cancel", { notes }, "Solicitud cancelada.")}>Confirmar cancelación</Button></div>
          </div>
        </Modal>
      )}
      {dialog === "complete" && (
        <Modal title={r.status === "received" ? `Finalizar ${r.number}` : `Cerrar ${r.number} con productos no recibidos`} onClose={() => setDialog(null)}>
          <div className="space-y-3 text-sm">
            {r.status !== "received" && <>
              <p className="text-orange-700">Cierre administrativo: la solicitud quedará como «Cerrada con productos no recibidos», distinta de una recepción completa. Antes cancele en cada orden de compra las cantidades que el proveedor no entregará.</p>
              {r.reception_progress?.some((p: any) => Number(p.pending) > 0) && <ul className="ml-5 list-disc">{r.reception_progress.filter((p: any) => Number(p.pending) > 0).map((p: any) => <li key={p.item}>{p.product}: {fmtQty(p.pending)} sin recibir</li>)}</ul>}
            </>}
            <Field label={r.status === "received" ? "Observaciones" : "Justificación"} required={r.status !== "received"}><textarea className="input" rows={3} value={notes} onChange={(e) => setNotes(e.target.value)} /></Field>
            <ErrorNote>{error}</ErrorNote>
            <div className="flex justify-end gap-2"><Button variant="secondary" onClick={() => setDialog(null)}>Volver</Button><Button disabled={busy || (r.status !== "received" && !notes.trim())} onClick={() => act("complete", { notes }, r.status === "received" ? "Solicitud finalizada." : "Solicitud cerrada con productos no recibidos.")}>{r.status === "received" ? "Finalizar" : "Cerrar solicitud"}</Button></div>
          </div>
        </Modal>
      )}
      {dialog === "reassign" && (
        <Modal title={`Reasignar aprobación de ${r.number}`} onClose={() => setDialog(null)}>
          <div className="space-y-3 text-sm">
            <Field label="Aprobador actual" required><select className="input" value={reassign.from_user} onChange={(e) => setReassign({ ...reassign, from_user: e.target.value })}><option value="">— Seleccione —</option>{r.approvers.filter((a: any) => !a.decision).map((a: any) => <option key={a.id} value={a.id}>{a.name}</option>)}</select></Field>
            <Field label="Nuevo aprobador" required hint="Solo usuarios con permiso de aprobar y acceso a la sección."><select className="input" value={reassign.to_user} onChange={(e) => setReassign({ ...reassign, to_user: e.target.value })}><option value="">— Seleccione —</option>{(candidates.data ?? []).map((u: any) => <option key={u.id} value={u.id}>{u.name}</option>)}</select></Field>
            <Field label="Observaciones"><input className="input" value={notes} onChange={(e) => setNotes(e.target.value)} /></Field>
            <ErrorNote>{error}</ErrorNote>
            <div className="flex justify-end gap-2"><Button variant="secondary" onClick={() => setDialog(null)}>Volver</Button><Button disabled={busy || !reassign.from_user || !reassign.to_user} onClick={() => act("reassign", { ...reassign, notes }, "Aprobación reasignada.")}>Reasignar</Button></div>
          </div>
        </Modal>
      )}
      {dialog === "delete" && (
        <Modal title={`Eliminar borrador ${r.number}`} onClose={() => setDialog(null)}>
          <p className="mb-4 text-sm">El borrador se elimina; queda constancia en la auditoría.</p>
          <ErrorNote>{error}</ErrorNote>
          <div className="flex justify-end gap-2"><Button variant="secondary" onClick={() => setDialog(null)}>Volver</Button><Button variant="danger" onClick={remove}><Trash2 size={15} />Eliminar</Button></div>
        </Modal>
      )}
      {dialog === "audit" && (
        <Modal title={`Auditoría de ${r.number}`} onClose={() => setDialog(null)} wide>
          <DataTable rows={audit.data ?? []} loading={audit.isLoading} rowKey={(a: any) => `${a.at}-${a.action}`} columns={[
            { header: "Fecha", cell: (a: any) => fmtDateTime(a.at) },
            { header: "Usuario", cell: (a: any) => a.user || "Sistema" },
            { header: "Acción", cell: (a: any) => a.action.replace("purchase_request_", "").replace(/_/g, " ") },
            { header: "Cambios", cell: (a: any) => <span className="text-xs">{Object.entries(a.changes || {}).map(([k, v]: any) => `${k}: ${JSON.stringify(v[0])} → ${JSON.stringify(v[1])}`).join("; ")}</span> },
            { header: "Detalle", cell: (a: any) => <span className="text-xs">{a.detail}</span> },
          ]} />
        </Modal>
      )}
    </div>
  );
}

const EVENT_LABELS: Record<string, string> = {
  created: "Creada", updated: "Modificada", submitted: "Enviada a aprobación", resubmitted: "Corregida y reenviada", reminder: "Recordatorio enviado",
  escalated: "Escalada", reassigned: "Reasignada", approval_recorded: "Aprobación registrada", level_approved: "Nivel aprobado", order_created: "Incluida en orden de compra",
  no_approver: "Sin aprobador configurado", derived: "Nueva solicitud creada a partir de esta", migrated: "Registrada antes de la versión 1.3.0",
};
