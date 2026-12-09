"""Notificación de productos pendientes al proveedor (1.5.0).

Usa la configuración SMTP existente (apps.core.mailer) y una plantilla editable en Administración → Plantillas de
notificación (evento «supplier_pending_items»). Nunca se envía sola: la persona revisa destinatario, asunto y
contenido y confirma. Cada envío queda en el historial de comunicaciones de la orden y en la auditoría, y un
reenvío idéntico en pocos minutos se bloquea salvo confirmación expresa."""
import datetime
import hashlib
import html as _html
import re

from django.utils import timezone

from apps.core import mailer
from apps.core.audit import audit
from apps.core.exceptions import BusinessError, ConfirmationRequired
from apps.core.models import NotificationTemplate, SystemSetting
from apps.core.notification_templates import items_text, render_text

from .models import PurchaseOrder, SupplierCommunication

EVENT = "supplier_pending_items"
DUPLICATE_MINUTES = 10


def _qty(v):
    return f"{v.normalize():f}".replace(".", ",")


def _date(v):
    return v.strftime("%d-%m-%Y") if v else "—"


def pending_rows(order):
    rows = []
    for i in order.items.select_related("product__brand").order_by("id"):
        rows.append({"product": i.product.name, "code": i.product.internal_code, "reference": i.product.catalog_number,
                     "brand": i.product.brand.name if i.product.brand_id else "", "ordered": i.quantity,
                     "received": i.received_quantity, "cancelled": i.cancelled_quantity,
                     "pending": i.pending_quantity})
    return rows


def last_receipt_date(order):
    r = order.receipts.filter(annulled_at__isnull=True).order_by("-received_at", "-id").first()
    return r.received_at if r else None


def contacts(order):
    """Destinatarios sugeridos: el correo del proveedor y sus contactos activos con correo."""
    s = order.supplier
    out = []
    if s.email:
        out.append({"name": s.contact_name or (s.trade_name or s.legal_name), "email": s.email, "role": "Correo del proveedor",
                    "default": True})
    for c in s.contacts.filter(is_active=True).exclude(email=""):
        if c.email.lower() not in {o["email"].lower() for o in out}:
            out.append({"name": c.name, "email": c.email, "role": c.role, "default": c.receives_orders and not out})
    return out


def template():
    tpl = NotificationTemplate.objects.filter(event=EVENT).first()
    if tpl is None:
        from apps.core.notification_templates import ensure_templates

        ensure_templates()
        tpl = NotificationTemplate.objects.get(event=EVENT)
    return tpl


def variables(order, user):
    lab = SystemSetting.get("institution_name") or SystemSetting.get("lab_name") or "Laboratorio Barnafi Krause"
    s = order.supplier
    pend = [r for r in pending_rows(order) if r["pending"] > 0]
    return {
        "numero_oc": order.number, "fecha_emision": _date(timezone.localtime(order.issued_at).date() if order.issued_at
                                                         else timezone.localtime(order.created_at).date()),
        "proveedor": s.trade_name or s.legal_name, "contacto": s.contact_name or "",
        "ultima_recepcion": _date(last_receipt_date(order)), "productos_pendientes": str(len(pend)),
        "institucion": lab, "usuario": user.get_full_name() or user.username,
        "fecha_entrega_estimada": _date(order.expected_date),
    }


def table(order):
    head = ["Producto", "Código", "Referencia", "Solicitado", "Recibido", "Pendiente"]
    return [head] + [[r["product"], r["code"], r["reference"] or "—", _qty(r["ordered"]), _qty(r["received"]),
                      _qty(r["pending"])] for r in pending_rows(order) if r["pending"] > 0]


def body_html(body, tbl):
    """HTML del aviso: el texto revisado por la persona, con la tabla de pendientes como tabla real."""
    plain = items_text(tbl)
    before, sep, after = body.partition(plain) if plain and plain in body else (body, "", "")

    def paras(text):
        return "".join(f'<p style="margin:0 0 12px">{_html.escape(p).replace(chr(10), "<br>")}</p>'
                       for p in text.strip().split("\n\n") if p.strip())
    head = "".join(f'<th style="text-align:left;padding:6px;border-bottom:2px solid #3368c6">{_html.escape(h)}</th>'
                   for h in tbl[0])
    rows = "".join("<tr>" + "".join(f'<td style="padding:6px;border-bottom:1px solid #e2e8f0">{_html.escape(str(c))}</td>'
                                    for c in r) + "</tr>" for r in tbl[1:])
    table_html = (f'<table style="border-collapse:collapse;width:100%;font-size:13px;margin:8px 0 16px">'
                  f"<thead><tr>{head}</tr></thead><tbody>{rows}</tbody></table>") if sep else ""
    return (f'<div style="font-family:Arial,Helvetica,sans-serif;font-size:14px;color:#1f2937;max-width:720px">'
            f"{paras(before)}{table_html}{paras(after)}</div>")


def preview(order, user):
    if order.status not in PurchaseOrder.RECEIVABLE:
        raise BusinessError(f"La orden está «{order.get_status_display()}»: solo se notifican órdenes emitidas o "
                            "enviadas con productos pendientes.")
    if not order.has_pending:
        raise BusinessError("La orden no tiene productos pendientes de entrega.")
    tpl = template()
    v = variables(order, user)
    tbl = table(order)
    body = render_text(tpl.body, {**v, "tabla": items_text(tbl)})
    if not re.search(r"\{\{\s*tabla\s*\}\}", tpl.body):
        body = body + "\n\n" + items_text(tbl)
    recips = contacts(order)
    return {"to": ", ".join(c["email"] for c in recips if c.get("default")) or (recips[0]["email"] if recips else ""),
            "contacts": recips, "subject": render_text(tpl.subject, v), "body": body, "table": tbl,
            "last_receipt": last_receipt_date(order), "variables": v,
            "history": [_comm(c) for c in order.communications.select_related("sent_by")[:20]]}


def _comm(c):
    return {"id": c.id, "kind": c.kind, "kind_label": c.get_kind_display(), "status": c.status, "to": c.to,
            "cc": c.cc, "subject": c.subject, "attached_pdf": c.attached_pdf, "sent_at": c.sent_at,
            "sent_by": c.sent_by.get_full_name() or c.sent_by.username, "error": c.error, "body": c.body,
            "snapshot": c.snapshot}


def send(order, user, *, to, subject, body, cc="", attach_pdf=True, force=False, request=None):
    """Envía el aviso tal como lo revisó la persona. Devuelve el registro de la comunicación."""
    if not user.has_code("purchasing.notify_suppliers"):
        from apps.inventory.services import Forbidden

        raise Forbidden("No tiene permiso para notificar a los proveedores.")
    preview(order, user)  # valida estado y pendientes
    try:
        recipients = mailer.parse_recipients(to)
        cc_list = mailer.parse_recipients(cc)
    except mailer.MailError as exc:
        raise BusinessError(str(exc))
    if not recipients:
        raise BusinessError("Indique al menos un destinatario.")
    if not subject.strip() or not body.strip():
        raise BusinessError("El asunto y el contenido son obligatorios.")
    fingerprint = hashlib.sha256("|".join([str(order.pk), ",".join(sorted(r.lower() for r in recipients)),
                                           subject.strip(), body.strip()]).encode()).hexdigest()
    recent = order.communications.filter(fingerprint=fingerprint, status=SupplierCommunication.Status.SENT,
                                         sent_at__gte=timezone.now() - datetime.timedelta(minutes=DUPLICATE_MINUTES))
    if recent.exists() and not force:
        last = recent.first()
        raise ConfirmationRequired(
            f"Este mismo aviso se envió a {last.to} el {timezone.localtime(last.sent_at):%d-%m-%Y %H:%M}. "
            "¿Desea enviarlo nuevamente?", confirm="duplicate_notification")
    attachments = []
    if attach_pdf:
        from .views import order_pdf

        attachments.append((f"{order.number}.pdf", order_pdf(order, user), "application/pdf"))
    tbl = table(order)
    html = body_html(body.strip(), tbl)
    comm = SupplierCommunication(order=order, supplier=order.supplier, kind=SupplierCommunication.Kind.PENDING_ITEMS,
                                 to=", ".join(recipients)[:1000], cc=", ".join(cc_list)[:1000],
                                 subject=subject.strip()[:250], body=body.strip(), attached_pdf=bool(attach_pdf),
                                 fingerprint=fingerprint, sent_by=user,
                                 snapshot=[dict(zip(tbl[0], row)) for row in tbl[1:]])
    try:
        mailer.send(kind="supplier_pending_items", to=recipients, cc=cc_list, subject=comm.subject, body=comm.body,
                    html=html, attachments=attachments, user=user)
        comm.status = SupplierCommunication.Status.SENT
    except mailer.MailError as exc:
        comm.status, comm.error = SupplierCommunication.Status.FAILED, str(exc)[:500]
    comm.save()
    audit("supplier_pending_notified" if comm.status == "sent" else "supplier_pending_notify_failed", user=user,
          request=request, obj=order, entity="purchaseorder",
          detail=f"Para: {comm.to}" + (f" · CC: {comm.cc}" if comm.cc else "") + (f" · Error: {comm.error}" if comm.error else ""))
    if comm.status == SupplierCommunication.Status.FAILED:
        raise BusinessError(f"No se pudo enviar el correo: {comm.error}. Quedó registrado en el historial.")
    return comm
