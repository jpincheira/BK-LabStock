"""Notificaciones de solicitudes de compra: interna (campana) y correo (cola con reintentos).

Los destinatarios salen de las asignaciones de aprobación, de las cuentas de usuario y de la plantilla del
evento (Administración → Plantillas de notificación). Cada aviso lleva una clave única: repetir el mismo
evento (doble clic, tarea repetida) no duplica la notificación ni el correo.
"""
import logging

from django.db.models import Q
from django.utils import timezone

from apps.accounts.models import User
from apps.core import mailer
from apps.core.audit import audit
from apps.core.mail_queue import enqueue
from apps.core.models import Notification, NotificationTemplate, SystemSetting
from apps.core.notification_templates import items_text, render_html, render_text

from .models import PurchaseOrderAllocation, PurchaseRequest, PurchaseRequestApproval

log = logging.getLogger(__name__)
S = PurchaseRequest.Status


def fmt_money(value, currency):
    if value is None:
        return "—"
    decimals = 0 if currency == "CLP" else 2
    text = f"{value:,.{decimals}f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"{currency} {text}"


def _qty(v):
    return "—" if v is None else f"{v.normalize():f}".replace(".", ",")


def _name(u):
    return (u.get_full_name() or u.username) if u else ""


def request_link(req):
    base = mailer.base_url()
    return f"{base}/solicitudes/{req.pk}" if base else f"/solicitudes/{req.pk}"


def variables(req, recipient=None, **extra):
    current = req.approvals.filter(round=req.approval_round, level=req.approval_level, is_active=True)
    last = req.approvals.exclude(decision="").order_by("-decided_at").first()
    orders = sorted({a.order_item.order.number for a in PurchaseOrderAllocation.objects.filter(
        request_item__request=req).select_related("order_item__order")})
    lab = SystemSetting.get("lab_name") or ""
    app = SystemSetting.get("app_name") or "BK-LabStock"
    return {
        "numero": req.number, "destinatario": _name(recipient), "solicitante": _name(req.requested_by),
        "seccion": req.section.name, "centro_costo": req.cost_center or "—",
        "fecha": timezone.localtime(req.submitted_at or req.created_at).strftime("%d-%m-%Y %H:%M"),
        "prioridad": req.get_priority_display(),
        "fecha_requerida": req.required_date.strftime("%d-%m-%Y") if req.required_date else "—",
        "cantidad_productos": req.items.count(), "importe": fmt_money(req.estimated_total, req.currency),
        "importe_aprobado": fmt_money(req.approved_total, req.currency),
        "justificacion": req.justification or "—", "observaciones": req.resolution_notes or "—",
        "motivo": req.rejection_reason.label if req.rejection_reason_id else "—",
        "aprobado_por": _name(req.resolved_by), "revisado_por": _name(last.user) if last else "",
        "fecha_decision": timezone.localtime(last.decided_at).strftime("%d-%m-%Y %H:%M") if last else "",
        "aprobadores": ", ".join(_name(a.user) for a in current) or "—", "estado": req.get_status_display(),
        "horas_espera": extra.get("hours", ""), "ordenes": ", ".join(orders) or "—",
        "enlace": request_link(req), "institucion": f"{app} – Sistema de Gestión de Inventario"
        + (f"\n{lab}" if lab else ""),
    }


def items_table(req, show_prices=True):
    decided = req.items.exclude(approved_quantity__isnull=True).exists() or req.status in (
        S.APPROVED, S.PARTIALLY_APPROVED)
    head = ["Código", "Producto", "Referencia", "Solicitado"] + (["Aprobado", "Diferencia / motivo"] if decided else [])
    if show_prices:
        head += ["Precio unit. est.", "Subtotal est."]
    rows = [head]
    for i in req.items.select_related("product"):
        row = [i.product.internal_code if i.product_id else "Nuevo", i.display_name, i.catalog_number or "—",
               _qty(i.quantity)]
        if decided:
            approved = i.quantity if i.approved_quantity is None else i.approved_quantity
            diff = i.quantity - approved
            row += [_qty(approved), (f"-{_qty(diff)}: {i.modification_reason}" if diff else "Sin cambios")]
        if show_prices:
            qty = (i.quantity if i.approved_quantity is None else i.approved_quantity) if decided else i.quantity
            row += [fmt_money(i.unit_price, req.currency),
                    fmt_money(qty * i.unit_price if i.unit_price is not None else None, req.currency)]
        rows.append(row)
    return rows


def _purchasing_users(req):
    return [u for u in User.objects.filter(is_active=True) if u.has_code("purchasing.manage_approved")
            and u.can_access_section(req.section_id)]


def _flow_admins():
    return [u for u in User.objects.filter(is_active=True) if u.has_code("purchasing.configure_flows")]


def recipients(tpl, req, *, round=None, level=None, new_approver_id=None, escalation=(), notify_approvers=False):
    out = []
    types = set(tpl.recipient_types or [])
    if notify_approvers:
        types.add("approvers")
    rnd = round or req.approval_round
    lvl = level or req.approval_level
    if "approvers" in types:
        out += [a.user for a in PurchaseRequestApproval.objects.filter(
            request=req, round=rnd, level=lvl, is_active=True, decision="").exclude(
            kind=PurchaseRequestApproval.Kind.SUBSTITUTE).select_related("user")]
    if "requester" in types:
        out.append(req.requested_by)
    if "purchasing" in types:
        out += _purchasing_users(req)
    if "section_responsibles" in types:
        out += list(req.section.responsibles.filter(is_active=True))
    if "new_approver" in types and new_approver_id:
        out += list(User.objects.filter(pk=new_approver_id, is_active=True))
    if "escalation" in types:
        out += list(escalation)
    if "flow_admins" in types:
        out += _flow_admins()
    out += list(tpl.users.filter(is_active=True))
    role_ids = list(tpl.roles.values_list("pk", flat=True))
    if role_ids:
        out += list(User.objects.filter(is_active=True, roles__in=role_ids).distinct())
    unique = []
    for u in out:
        if u.is_active and u not in unique:
            unique.append(u)
    return unique


def branding():
    stored = SystemSetting.get("notification_branding") or {}
    theme = SystemSetting.get("theme") or {}
    logo = stored.get("logo") or theme.get("logo") or ""
    return {"logo": logo if str(logo).startswith("http") else "", "signature": stored.get("signature") or ""}


def compose(tpl, req, recipient, **extra):
    """(asunto, texto, html) de una plantilla para un destinatario."""
    v = variables(req, recipient, **extra)
    show_prices = recipient is None or recipient.has_code("products.view_prices") or recipient.pk == req.requested_by_id
    items = items_table(req, show_prices) if tpl.include_items else None
    subject = render_text(tpl.subject, v).replace("\n", " ")
    text = render_text(tpl.body, v)
    if items:
        table = items_text(items)
        marker = "Para revisar"
        text = text.replace(marker, f"{table}\n\n{marker}", 1) if marker in text else f"{text}\n\n{table}"
    signature = branding().get("signature")
    if signature:
        text += f"\n\n{signature}"
    return subject, text, render_html(tpl.body, v, items, branding())


def emit(event, req, *, round=None, level=None, new_approver_id=None, escalation=(), notify_approvers=False,
         key_suffix="", hours=""):
    tpl = NotificationTemplate.objects.filter(event=event, is_active=True).first()
    if tpl is None:
        return []
    people = recipients(tpl, req, round=round, level=level, new_approver_id=new_approver_id, escalation=escalation,
                        notify_approvers=notify_approvers)
    if not people:
        return []
    key = f"pr:{req.pk}:{event}:{round or req.approval_round}:{level or req.approval_level}:{req.version}{key_suffix}"
    cfg = mailer.config()
    email_on = tpl.send_email and cfg.get("notifications_enabled", True)
    now = timezone.now()
    notified, emailed = [], []
    for user in people:
        subject, text, html = compose(tpl, req, user, hours=hours)
        if tpl.send_internal:
            # emailed_at se marca para que el envío horario de alertas no repita este aviso por correo.
            _, created = Notification.objects.get_or_create(
                user=user, dedupe_key=key[:120], defaults={
                    "kind": f"purchase_{event}", "severity": tpl.severity, "title": subject[:200],
                    "body": f"{req.section.name} · {req.get_status_display()} · {_name(req.requested_by)}", "link": f"/solicitudes/{req.pk}",
                    "section": req.section, "emailed_at": now})
            if created:
                notified.append(user.username)
        if email_on and user.email:
            if enqueue(kind=f"purchase_{event}", to=[user.email], cc=tpl.cc, bcc=", ".join(
                    filter(None, [tpl.bcc, cfg.get("extra_recipients", "")])), subject=subject, body=text, html=html,
                    dedupe_key=f"{key}:{user.pk}"[:160], entity="purchaserequest", object_id=req.pk, user=user):
                emailed.append(user.email)
    if notified or emailed:
        audit("purchase_notification_sent", obj=req, entity="purchaserequest", username="sistema",
              changes={"evento": [None, tpl.name]},
              detail=f"Internas: {', '.join(notified) or '—'}. Correos encolados: {', '.join(emailed) or '—'}.")
    return people


def missing_approver(req, user):
    emit("approver_missing", req, key_suffix=f":{timezone.now():%Y%m%d%H%M}")


def preview(tpl, req=None):
    """Vista previa de una plantilla: con una solicitud real si se indica, si no con datos de ejemplo."""
    if req is not None:
        return compose(tpl, req, req.requested_by)
    sample = {k: f"[{k}]" for k in ("numero", "destinatario", "solicitante", "seccion", "centro_costo", "fecha",
                                     "prioridad", "fecha_requerida", "cantidad_productos", "importe",
                                     "importe_aprobado", "justificacion", "observaciones", "motivo", "aprobado_por",
                                     "revisado_por", "fecha_decision", "aprobadores", "estado", "horas_espera",
                                     "ordenes", "enlace", "institucion")}
    sample.update({"numero": "SC-2026-0001", "enlace": (mailer.base_url() or "https://labstock") + "/solicitudes/1"})
    items = [["Código", "Producto", "Referencia", "Solicitado"], ["P-001", "Producto de ejemplo", "REF-1", "10"]] \
        if tpl.include_items else None
    text = render_text(tpl.body, sample) + (f"\n\n{items_text(items)}" if items else "")
    return render_text(tpl.subject, sample), text, render_html(tpl.body, sample, items, branding())


def flow_visible_users(q=""):
    qs = User.objects.filter(is_active=True)
    if q:
        qs = qs.filter(Q(username__icontains=q) | Q(first_name__icontains=q) | Q(last_name__icontains=q))
    return qs
