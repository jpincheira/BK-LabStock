"""Solicitudes de compra, aprobación y notificaciones (versión 1.3.0).

Cubre las 20 pruebas obligatorias de la sección 25 de la especificación. Cada prueba indica entre corchetes
el número del requisito que verifica."""
import datetime
import threading
from decimal import Decimal

import pytest
from django.core import mail
from django.db import connection
from django.utils import timezone

from apps.accounts.models import Role, User
from apps.catalog.models import Supplier
from apps.core import mail_queue
from apps.core.models import AuditLog, Notification, NotificationTemplate, OptionItem, OutgoingEmail, SystemSetting
from apps.inventory import services as inventory
from apps.purchasing import reminders, services as purchasing, workflow
from apps.purchasing.models import (ApprovalRule, PurchaseOrder, PurchaseRequest, PurchaseRequestApproval,
                                    PurchaseRequestEvent, PurchaseRequestVersion)

from .conftest import PASSWORD, World, days


@pytest.fixture
def smtp(settings):
    settings.EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
    settings.EMAIL_QUEUE_SYNC = True
    SystemSetting.put("email", {"enabled": True, "host": "smtp.example.com", "port": 587, "security": "starttls",
                                "username": "", "password_enc": "", "from_email": "inventario@example.com",
                                "from_name": "BK-LabStock", "notifications_enabled": True, "extra_recipients": "",
                                "base_url": "https://labstock.example.com"})


class Purchases:
    """Escenario: solicitante (BM), aprobador de BM (gerente), aprobador de MIC, compras y un usuario sin permisos."""

    def __init__(self, world):
        w = self.w = world
        self.requester = self._user("solicitante", "operator", [w.sec_a], "solicitante@example.com")
        self.manager = self._user("gerente", "supervisor", [w.sec_a], "gerente@example.com")
        self.mic_manager = self._user("jefe_mic", "supervisor", [w.sec_b], "jefemic@example.com")
        self.buyer = self._user("compras", "purchasing", [w.sec_a, w.sec_b], "compras@example.com")
        self.nobody = self._user("visita", "operator", [w.sec_a], "visita@example.com")
        self.supplier = Supplier.objects.create(legal_name="Proveedor SpA", tax_id="76.000.000-1",
                                                email="ventas@proveedor.cl")
        self.rule = ApprovalRule.objects.create(name="Biología Molecular → Gerente", level=1)
        self.rule.sections.set([w.sec_a])
        self.rule.approver_users.set([self.manager])
        mic = ApprovalRule.objects.create(name="Microbiología → Supervisor MIC", level=1)
        mic.sections.set([w.sec_b])
        mic.approver_users.set([self.mic_manager])
        self.reason = OptionItem.objects.get(option_list__code="motivos_rechazo_compra", code="stock_suficiente")

    def _user(self, username, role, sections, email):
        u = self.w.user(username, role, sections)
        u.email, u.first_name = email, username.capitalize()
        u.save()
        return u

    def new(self, user=None, section=None, qty=10, submit=True, **kw):
        return workflow.create_request(
            user=user or self.requester, section=section or self.w.sec_a, submit=submit,
            justification=kw.pop("justification", "Stock bajo el mínimo"),
            items=kw.pop("items", None) or [{"product": self.w.product, "quantity": qty}], **kw)


@pytest.fixture
def p(world, smtp):
    return Purchases(world)


def emails_to(address):
    return [m for m in mail.outbox if address in m.to]


# 1, 2, 3 y 4 -------------------------------------------------------------------------------------------------


def test_requester_creates_and_submits_and_approver_is_notified(p, django_capture_on_commit_callbacks):
    """[1] el solicitante crea y envía · [2] el aprobador correcto recibe el correo · [3] el contador aumenta ·
    [4] el aprobador consulta el detalle con stock, justificación y productos."""
    client = p.w.client(p.requester)
    assert client.get("/api/purchase-requests/counters/").data["to_approve"] == 0
    with django_capture_on_commit_callbacks(execute=True):
        r = client.post("/api/purchase-requests/", {
            "section": p.w.sec_a.id, "priority": "urgent", "justification": "Se agota el kit de PCR",
            "required_date": str(days(7)), "submit": True,
            "items": [{"product": p.w.product.id, "quantity": "10", "unit_price": "1500"}]}, format="json")
    assert r.status_code == 201, r.data
    rid = r.data["id"]
    assert r.data["status"] == "pending" and r.data["number"].startswith(f"SC-{timezone.localdate().year}-")
    assert r.data["items"][0]["stock_at_request"] is not None
    # [2] solo el aprobador de Biología Molecular recibe el correo, con el asunto y el enlace pedidos
    msgs = emails_to("gerente@example.com")
    assert len(msgs) == 1 and not emails_to("jefemic@example.com")
    assert msgs[0].subject == f"BK-LabStock | Nueva solicitud de compra pendiente – {r.data['number']}"
    assert f"https://labstock.example.com/solicitudes/{rid}" in msgs[0].body and "Se agota el kit de PCR" in msgs[0].body
    assert "Revisar solicitud de compra" in msgs[0].alternatives[0][0]
    # [3] contador de solicitudes por aprobar
    approver = p.w.client(p.manager)
    assert approver.get("/api/purchase-requests/counters/").data["to_approve"] == 1
    assert p.w.client(p.mic_manager).get("/api/purchase-requests/counters/").data["to_approve"] == 0
    assert Notification.objects.filter(user=p.manager, kind="purchase_request_submitted").count() == 1
    # [4] detalle completo para el aprobador, con las acciones que le corresponden
    d = approver.get(f"/api/purchase-requests/{rid}/").data
    assert d["justification"] == "Se agota el kit de PCR" and d["items"][0]["name"] == "Kit PCR"
    assert str(p.w.product.id) in d["current_stock"]
    assert {"approve", "reject", "request_changes"} <= set(d["allowed_actions"])
    assert [a["id"] for a in d["approvers"]] == [p.manager.id]
    assert approver.get("/api/purchase-requests/", {"scope": "approvals"}).data["count"] == 1
    assert AuditLog.objects.filter(action="purchase_request_submitted", object_id=str(rid)).exists()


def test_draft_edit_and_delete(p):
    req = p.new(submit=False)
    assert req.status == "draft"
    c = p.w.client(p.requester)
    r = c.patch(f"/api/purchase-requests/{req.id}/", {"items": [{"product": p.w.product.id, "quantity": "3"}]},
                format="json")
    assert r.status_code == 200 and r.data["items"][0]["quantity"] == "3.000"
    assert p.w.client(p.nobody).patch(f"/api/purchase-requests/{req.id}/", {"notes": "x"},
                                      format="json").status_code in (403, 404)
    assert c.delete(f"/api/purchase-requests/{req.id}/").status_code == 204
    assert not PurchaseRequest.objects.filter(pk=req.id).exists()
    assert AuditLog.objects.filter(action="purchase_request_deleted").exists()


def test_new_product_requires_permission(p):
    item = [{"product": None, "new_product_name": "Anticuerpo anti-CD45", "quantity": 2}]
    with pytest.raises(workflow.Forbidden):
        p.new(items=item, submit=False)
    p.requester.extra_permissions = ["purchasing.request_new_product"]
    p.requester.save()
    p.requester = User.objects.get(pk=p.requester.pk)
    req = p.new(items=item, submit=False)
    assert req.items.get().product is None and req.items.get().display_name == "Anticuerpo anti-CD45"


# 5 y 6 --------------------------------------------------------------------------------------------------------


def test_unauthorized_users_cannot_approve_or_reject(p):
    """[5] sin permiso o sin asignación no se aprueba ni rechaza (el backend lo impide, no solo la interfaz)."""
    req = p.new()
    for user in (p.nobody, p.requester, p.mic_manager, p.buyer):
        c = p.w.client(user)
        assert c.post(f"/api/purchase-requests/{req.id}/approve/").status_code in (403, 404)
        assert c.post(f"/api/purchase-requests/{req.id}/reject/", {"reason": p.reason.id}).status_code in (403, 404)
    # Un GET nunca decide
    assert p.w.client(p.manager).get(f"/api/purchase-requests/{req.id}/approve/").status_code in (403, 405)
    req.refresh_from_db()
    assert req.status == "pending"


def test_self_approval_blocked_by_default(p):
    p.rule.approver_users.add(p.requester)
    p.requester.extra_permissions = ["purchasing.approve"]
    p.requester.save()
    req = p.new(user=User.objects.get(pk=p.requester.pk))
    assert not req.approvals.filter(user=p.requester).exists()  # no se le asigna su propia solicitud
    p.rule.allow_self_approval = True
    p.rule.save()
    req2 = p.new(user=User.objects.get(pk=p.requester.pk))
    assert req2.approvals.filter(user=p.requester).exists()  # excepción configurada


def test_reject_requires_reason(p, django_capture_on_commit_callbacks):
    """[6] el rechazo exige motivo · [7] el solicitante recibe el correo · [12] no queda disponible para compra."""
    req = p.new()
    c = p.w.client(p.manager)
    r = c.post(f"/api/purchase-requests/{req.id}/reject/", {"notes": "No corresponde"}, format="json")
    assert r.status_code == 400
    other = OptionItem.objects.get(option_list__code="motivos_rechazo_compra", code="otro")
    assert c.post(f"/api/purchase-requests/{req.id}/reject/", {"reason": other.id}, format="json").status_code == 400
    mail.outbox.clear()
    with django_capture_on_commit_callbacks(execute=True):
        r = c.post(f"/api/purchase-requests/{req.id}/reject/", {"reason": p.reason.id, "notes": "Hay 20 en bodega"},
                   format="json")
    assert r.status_code == 200 and r.data["status"] == "rejected" and r.data["rejection_reason_label"] == "Stock suficiente"
    # [7]
    msgs = emails_to("solicitante@example.com")
    assert len(msgs) == 1 and msgs[0].subject.endswith(f"rechazada – {req.number}")
    assert "Stock suficiente" in msgs[0].body and "Hay 20 en bodega" in msgs[0].body
    assert not emails_to("compras@example.com")  # el rechazo no va a compras
    # [12]
    buyer = p.w.client(p.buyer)
    assert buyer.get("/api/purchase-requests/", {"scope": "purchasing"}).data["count"] == 0
    assert buyer.get("/api/purchase-purchasable-items/").data == []
    with pytest.raises(Exception):
        purchasing.create_order(user=p.buyer, supplier=p.supplier, request_items=list(req.items.all()))
    assert c.get("/api/purchase-requests/counters/").data["to_approve"] == 0


# 8, 9, 10 y 11 ------------------------------------------------------------------------------------------------


def test_approval_notifies_requester_and_purchasing(p, django_capture_on_commit_callbacks):
    """[8] la aprobación avisa al solicitante y a compras · [9] contadores · [10] leer no elimina pendientes ·
    [11] aparece en la bandeja de compras."""
    with django_capture_on_commit_callbacks(execute=True):
        req = p.new()
    approver = p.w.client(p.manager)
    # [10] leer todas las notificaciones no reduce el contador de solicitudes por aprobar
    approver.post("/api/notifications/read-all/")
    assert approver.get("/api/notifications/unread-count/").data["count"] == 0
    assert approver.get("/api/purchase-requests/counters/").data["to_approve"] == 1
    mail.outbox.clear()
    with django_capture_on_commit_callbacks(execute=True):
        r = approver.post(f"/api/purchase-requests/{req.id}/approve/", {"notes": "Autorizado"}, format="json")
    assert r.status_code == 200 and r.data["status"] == "approved"
    # [8]
    assert len(emails_to("solicitante@example.com")) == 1 and len(emails_to("compras@example.com")) == 1
    assert emails_to("compras@example.com")[0].subject.endswith(f"aprobada – {req.number}")
    assert "Aprobado por: Gerente" in emails_to("compras@example.com")[0].body
    # [9]
    assert approver.get("/api/purchase-requests/counters/").data["to_approve"] == 0
    buyer = p.w.client(p.buyer)
    assert buyer.get("/api/purchase-requests/counters/").data["purchasing"] == 1
    # [11]
    inbox = buyer.get("/api/purchase-requests/", {"scope": "purchasing"}).data
    assert inbox["count"] == 1 and inbox["results"][0]["id"] == req.id
    assert buyer.get("/api/purchase-purchasable-items/").data[0]["pending"] == 10
    req.refresh_from_db()
    assert req.resolved_by == p.manager and req.resolved_at is not None
    # Una aprobación no genera ingreso de inventario
    from apps.inventory.models import StockMovement
    assert not StockMovement.objects.exists()


def test_duplicate_decision_is_rejected(p):
    req = p.new()
    c = p.w.client(p.manager)
    assert c.post(f"/api/purchase-requests/{req.id}/approve/").status_code == 200
    r = c.post(f"/api/purchase-requests/{req.id}/approve/")
    assert r.status_code == 400 and "ya fue resuelta" in r.data["detail"]


# 13 -----------------------------------------------------------------------------------------------------------


def test_partial_approval_limits_purchasable_quantity(p, django_capture_on_commit_callbacks):
    """[13] la aprobación parcial respeta las cantidades autorizadas y explica la diferencia al solicitante."""
    from apps.catalog.models import Product
    other = Product.objects.create(internal_code="P-002", name="Buffer", unit=p.w.unit)
    req = p.new(items=[{"product": p.w.product, "quantity": 10}, {"product": other, "quantity": 4}])
    a, b = req.items.order_by("position")
    c = p.w.client(p.manager)
    bad = c.post(f"/api/purchase-requests/{req.id}/approve/", {"items": [
        {"id": a.id, "approved_quantity": "5"}]}, format="json")
    assert bad.status_code == 400  # falta el motivo de la modificación
    assert c.post(f"/api/purchase-requests/{req.id}/approve/", {"items": [
        {"id": a.id, "approved_quantity": "11", "reason": "x"}]}, format="json").status_code == 400
    mail.outbox.clear()
    with django_capture_on_commit_callbacks(execute=True):
        r = c.post(f"/api/purchase-requests/{req.id}/approve/", {"items": [
            {"id": a.id, "approved_quantity": "5", "reason": "Consumo mensual menor"},
            {"id": b.id, "approved_quantity": "0", "reason": "Hay stock en otra sección"}]}, format="json")
    assert r.status_code == 200 and r.data["status"] == "partially_approved"
    items = {i["id"]: i for i in r.data["items"]}
    assert items[a.id]["approved_quantity"] == "5.000" and items[a.id]["rejected_quantity"] == "5.000"
    assert items[b.id]["authorized_quantity"] == "0.000"
    body = emails_to("solicitante@example.com")[0].body
    assert "Consumo mensual menor" in body and "Hay stock en otra sección" in body
    buyer = p.w.client(p.buyer)
    rows = buyer.get("/api/purchase-purchasable-items/").data
    assert [(x["id"], x["pending"]) for x in rows] == [(a.id, 5)]  # solo lo autorizado
    with pytest.raises(Exception):  # no se puede ordenar más de lo autorizado
        purchasing.create_order(user=p.buyer, supplier=p.supplier, request_lines=[{"request_item": a, "quantity": 6}])
    order = purchasing.create_order(user=p.buyer, supplier=p.supplier, request_lines=[{"request_item": a,
                                                                                         "quantity": 3}])
    assert order.items.get().quantity == 3
    req.refresh_from_db()
    assert req.status == "in_purchasing"
    with pytest.raises(Exception):  # la misma cantidad aprobada no se compra dos veces
        purchasing.create_order(user=p.buyer, supplier=p.supplier, request_lines=[{"request_item": a, "quantity": 3}])
    purchasing.create_order(user=p.buyer, supplier=p.supplier, request_lines=[{"request_item": a, "quantity": 2}])
    assert buyer.get("/api/purchase-purchasable-items/").data == []


# 14 y 15 ------------------------------------------------------------------------------------------------------


def test_smtp_errors_do_not_lose_requests(p, settings, django_capture_on_commit_callbacks, monkeypatch):
    """[14] un fallo de SMTP no revierte la solicitud ni la decisión; se reintenta y queda registrado."""
    from apps.core import mailer

    def boom(*a, **k):
        raise mailer.MailError("Conexión rechazada por el servidor SMTP")

    monkeypatch.setattr(mailer, "send", boom)
    with django_capture_on_commit_callbacks(execute=True):
        req = p.new()
    req.refresh_from_db()
    assert req.status == "pending"
    email = OutgoingEmail.objects.get(entity="purchaserequest", object_id=str(req.pk))
    assert email.status == "queued" and email.attempts == 1 and "rechazada" in email.last_error
    assert email.next_attempt_at > timezone.now()
    assert AuditLog.objects.filter(action="email_failed").exists()
    with django_capture_on_commit_callbacks(execute=True):
        workflow.approve(req=req, user=p.manager)
    req.refresh_from_db()
    assert req.status == "approved"
    # Reintentos agotados → fallido, sin afectar la solicitud
    for _ in range(mail_queue.MAX_ATTEMPTS):
        OutgoingEmail.objects.filter(pk=email.pk).update(next_attempt_at=timezone.now())
        mail_queue.process_queue()
    email.refresh_from_db()
    assert email.status == "failed" and email.attempts == mail_queue.MAX_ATTEMPTS
    # Al volver el servidor, el reintento manual lo envía
    monkeypatch.undo()
    settings.EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
    assert mail_queue.retry(email).status == "sent"


def test_notifications_are_not_duplicated(p, django_capture_on_commit_callbacks):
    """[15] repetir un evento no duplica la notificación ni el correo; el envío horario de alertas no lo reenvía."""
    from apps.core import emails as alert_emails
    from apps.purchasing import notify

    with django_capture_on_commit_callbacks(execute=True):
        req = p.new()
    for _ in range(3):
        with django_capture_on_commit_callbacks(execute=True):
            notify.emit("request_submitted", req)
    assert Notification.objects.filter(user=p.manager, kind="purchase_request_submitted").count() == 1
    assert len(emails_to("gerente@example.com")) == 1
    p.manager.email_alerts = "immediate"
    p.manager.save()
    alert_emails.send_user_alerts(digest=False)
    assert len(emails_to("gerente@example.com")) == 1


# 16 -----------------------------------------------------------------------------------------------------------


def test_section_permissions(p):
    """[16] cada aprobador solo ve y resuelve las solicitudes de sus secciones; la visibilidad depende de permisos."""
    req_a = p.new()
    other = p._user("solicitante_mic", "operator", [p.w.sec_b], "smic@example.com")
    req_b = p.new(user=other, section=p.w.sec_b)
    assert list(req_b.approvals.values_list("user", flat=True)) == [p.mic_manager.id]
    assert p.w.client(p.manager).get(f"/api/purchase-requests/{req_b.id}/").status_code == 404
    with pytest.raises(Exception):
        workflow.approve(req=req_b, user=p.manager)
    assert p.w.client(p.mic_manager).get(f"/api/purchase-requests/{req_a.id}/").status_code == 404
    with pytest.raises(workflow.Forbidden):  # no puede solicitar para una sección ajena
        p.new(section=p.w.sec_b)
    # El solicitante ve las suyas; un operador de la misma sección las ve con «ver solicitudes de la sección»
    ids = {r["id"] for r in p.w.client(p.requester).get("/api/purchase-requests/").data["results"]}
    assert ids == {req_a.id}
    role = Role.objects.get(code="operator")
    role.permissions = [x for x in role.permissions if x != "purchasing.view_section"]
    role.save()
    assert p.w.client(User.objects.get(pk=p.nobody.pk)).get("/api/purchase-requests/").data["count"] == 0


def test_no_valid_approver_keeps_draft_and_warns(p, django_capture_on_commit_callbacks):
    ApprovalRule.objects.all().delete()
    SystemSetting.put("purchasing", {"fallback": "none"})
    flows_admin = p._user("admin_flujos", "operator", [p.w.sec_a], "flujos@example.com")
    flows_admin.extra_permissions = ["purchasing.configure_flows"]
    flows_admin.save()
    c = p.w.client(p.requester)
    with django_capture_on_commit_callbacks(execute=True):
        r = c.post("/api/purchase-requests/", {"section": p.w.sec_a.id, "justification": "x", "submit": True,
                                               "items": [{"product": p.w.product.id, "quantity": "1"}]}, format="json")
    assert r.status_code == 400 and r.data["code"] == "no_approver"
    req = PurchaseRequest.objects.get(pk=r.data["id"])
    assert req.status == "draft" and req.approver_missing
    assert Notification.objects.filter(user=flows_admin, kind="purchase_approver_missing").exists()
    assert Notification.objects.filter(user=p.requester, kind="purchase_approver_missing").exists()


# 17 y 18 ------------------------------------------------------------------------------------------------------


def test_request_changes_and_resubmit_keeps_versions(p, django_capture_on_commit_callbacks):
    """[17] devolver para corrección y reenviar · [18] el historial conserva todas las acciones y versiones."""
    req = p.new(qty=10)
    c = p.w.client(p.manager)
    assert c.post(f"/api/purchase-requests/{req.id}/request-changes/", {}, format="json").status_code == 400
    mail.outbox.clear()
    with django_capture_on_commit_callbacks(execute=True):
        r = c.post(f"/api/purchase-requests/{req.id}/request-changes/", {"notes": "Adjunte la cotización"},
                   format="json")
    assert r.data["status"] == "changes_requested"
    assert "Adjunte la cotización" in emails_to("solicitante@example.com")[0].body
    assert c.get("/api/purchase-requests/counters/").data["to_approve"] == 0
    requester = p.w.client(p.requester)
    assert requester.get("/api/purchase-requests/counters/").data["corrections"] == 1
    r = requester.patch(f"/api/purchase-requests/{req.id}/", {
        "items": [{"product": p.w.product.id, "quantity": "6"}]}, format="json")
    assert r.status_code == 200
    mail.outbox.clear()
    with django_capture_on_commit_callbacks(execute=True):
        r = requester.post(f"/api/purchase-requests/{req.id}/submit/")
    assert r.data["status"] == "pending" and r.data["version"] == 2
    assert emails_to("gerente@example.com")[0].subject.startswith("BK-LabStock | Solicitud de compra corregida")
    versions = PurchaseRequestVersion.objects.filter(request=req).order_by("version")
    assert [v.data["items"][0]["quantity"] for v in versions] == ["10.000", "6.000"]
    assert c.post(f"/api/purchase-requests/{req.id}/approve/").data["status"] == "approved"
    # [18] línea de tiempo y auditoría completas; la auditoría no se puede borrar
    actions = list(PurchaseRequestEvent.objects.filter(request=req).values_list("action", flat=True))
    assert actions == ["created", "submitted", "changes_requested", "updated", "resubmitted", "approved"]
    log = list(AuditLog.objects.filter(entity="purchaserequest", object_id=str(req.id)).values_list("action", flat=True))
    for a in ("purchase_request_created", "purchase_request_submitted", "purchase_request_changes_requested",
              "purchase_request_updated", "purchase_request_resubmitted", "purchase_request_approved"):
        assert a in log
    assert "purchase_notification_sent" in log
    upd = AuditLog.objects.get(entity="purchaserequest", object_id=str(req.id), action="purchase_request_updated")
    assert "productos" in upd.changes
    from apps.core.models import ImmutableError
    with pytest.raises(ImmutableError):
        AuditLog.objects.filter(object_id=str(req.id)).delete()
    hist = p.w.client(p.manager).get(f"/api/purchase-requests/{req.id}/audit/")
    assert hist.status_code == 200 and len(hist.data) >= 6
    assert p.w.client(p.requester).get(f"/api/purchase-requests/{req.id}/audit/").status_code == 403
    # Una solicitud aprobada no se modifica libremente
    assert requester.patch(f"/api/purchase-requests/{req.id}/", {"notes": "cambio"}, format="json").status_code == 400


def test_rejected_request_can_be_basis_for_new_one(p):
    req = p.new()
    workflow.reject(req=req, user=p.manager, reason=p.reason)
    r = p.w.client(p.requester).post(f"/api/purchase-requests/{req.id}/duplicate/")
    assert r.status_code == 201 and r.data["status"] == "draft" and r.data["parent_number"] == req.number
    req.refresh_from_db()
    assert req.status == "rejected" and req.items.get().quantity == 10  # el original no cambia


def test_multi_level_and_all_mode(p, django_capture_on_commit_callbacks):
    director = p._user("director", "supervisor", [p.w.sec_a], "director@example.com")
    second = p._user("gerente2", "supervisor", [p.w.sec_a], "gerente2@example.com")
    p.rule.mode = "all"
    p.rule.save()
    p.rule.approver_users.add(second)
    big = ApprovalRule.objects.create(name="Compras > 1.000.000 → Gerencia", level=2, min_amount=1_000_000)
    big.approver_users.set([director])
    cheap = p.new(items=[{"product": p.w.product, "quantity": 1, "unit_price": Decimal(1000)}])
    expensive = p.new(items=[{"product": p.w.product, "quantity": 10, "unit_price": Decimal(200_000)}])
    workflow.approve(req=cheap, user=p.manager)
    cheap.refresh_from_db()
    assert cheap.status == "pending"  # modo «todos»: falta el segundo aprobador
    workflow.approve(req=cheap, user=second)
    cheap.refresh_from_db()
    assert cheap.status == "approved"  # sin segundo nivel por importe
    workflow.approve(req=expensive, user=p.manager)
    workflow.approve(req=expensive, user=second)
    expensive.refresh_from_db()
    assert expensive.status == "pending" and expensive.approval_level == 2
    assert workflow.pending_for_user(director).filter(pk=expensive.pk).exists()
    with django_capture_on_commit_callbacks(execute=True):
        workflow.approve(req=expensive, user=director)
    expensive.refresh_from_db()
    assert expensive.status == "approved" and expensive.resolved_by == director


def test_substitute_and_reassignment(p, django_capture_on_commit_callbacks):
    sub = p._user("reemplazo", "supervisor", [p.w.sec_a], "reemplazo@example.com")
    p.rule.substitute_users.set([sub])
    req = p.new()
    assert PurchaseRequestApproval.objects.get(request=req, user=sub).kind == "substitute"
    admin = p.w.client(p.w.admin)
    other = p._user("gerente_b", "supervisor", [p.w.sec_a], "gerenteb@example.com")
    mail.outbox.clear()
    with django_capture_on_commit_callbacks(execute=True):
        r = admin.post(f"/api/purchase-requests/{req.id}/reassign/", {"from_user": p.manager.id, "to_user": other.id},
                       format="json")
    assert r.status_code == 200
    assert emails_to("gerenteb@example.com")[0].subject.startswith("BK-LabStock | Solicitud de compra reasignada")
    assert workflow.pending_for_user(p.manager).count() == 0 and workflow.pending_for_user(other).count() == 1
    workflow.approve(req=req, user=sub)  # el reemplazante puede resolver
    req.refresh_from_db()
    assert req.status == "approved"


# 19 -----------------------------------------------------------------------------------------------------------


@pytest.mark.django_db(transaction=True)
def test_simultaneous_approvers_do_not_conflict(settings):
    """[19] dos aprobadores que deciden a la vez: uno aprueba, el otro recibe un error; nunca ambos."""
    settings.EMAIL_QUEUE_SYNC = True
    w = World()
    p = Purchases(w)
    p.rule.approver_users.add(p._user("gerente_2", "supervisor", [w.sec_a], "g2@example.com"))
    req = p.new()
    second = User.objects.get(username="gerente_2")
    results, barrier = {}, threading.Barrier(2)

    def act(name, fn):
        try:
            barrier.wait()
            fn()
            results[name] = "ok"
        except Exception as exc:  # noqa: BLE001
            results[name] = type(exc).__name__
        finally:
            connection.close()

    t1 = threading.Thread(target=act, args=("a", lambda: workflow.approve(req=req, user=p.manager)))
    t2 = threading.Thread(target=act, args=("r", lambda: workflow.reject(req=req, user=second, reason=p.reason)))
    t1.start(), t2.start()
    t1.join(), t2.join()
    assert sorted(results.values()) == ["BusinessError", "ok"]
    req.refresh_from_db()
    assert req.status in ("approved", "rejected")
    assert PurchaseRequestApproval.objects.filter(request=req).exclude(decision="").count() == 1


# Recordatorios, cancelación, órdenes y recepción --------------------------------------------------------------


def test_reminders_and_escalation(p, django_capture_on_commit_callbacks):
    boss = p._user("gerencia", "supervisor", [p.w.sec_a], "gerencia@example.com")
    p.rule.escalation_users.set([boss])
    with django_capture_on_commit_callbacks(execute=True):
        req = p.new()
    PurchaseRequestEvent.objects.filter(request=req).update(created_at=timezone.now() - datetime.timedelta(hours=25))
    mail.outbox.clear()
    with django_capture_on_commit_callbacks(execute=True):
        assert reminders.run() == 1
        assert reminders.run() == 0  # el mismo paso no se repite
    assert emails_to("gerente@example.com")[0].subject.startswith("BK-LabStock | Recordatorio")
    PurchaseRequestEvent.objects.filter(request=req).update(created_at=timezone.now() - datetime.timedelta(hours=73))
    for _ in range(2):  # paso 2 (recordatorio) y paso 3 (escalamiento), en ejecuciones distintas
        with django_capture_on_commit_callbacks(execute=True):
            reminders.run()
    req.refresh_from_db()
    assert req.last_reminder_step == 3
    assert workflow.pending_for_user(boss).filter(pk=req.pk).exists()
    assert emails_to("gerencia@example.com")[0].subject.startswith("BK-LabStock | Solicitud de compra escalada")
    workflow.approve(req=req, user=p.manager)
    req.refresh_from_db()
    PurchaseRequest.objects.filter(pk=req.pk).update(last_reminder_step=0)
    assert reminders.run() == 0  # resuelta: no más recordatorios


def test_cancel_and_order_lifecycle_until_completed(p, django_capture_on_commit_callbacks):
    pending = p.new()
    c = p.w.client(p.requester)
    assert c.post(f"/api/purchase-requests/{pending.id}/cancel/", {}, format="json").status_code == 400
    r = c.post(f"/api/purchase-requests/{pending.id}/cancel/", {"notes": "Ya no se necesita"}, format="json")
    assert r.data["status"] == "cancelled"
    assert workflow.pending_for_user(p.manager).count() == 0  # el contador baja al cancelar
    req = p.new(qty=4)
    workflow.approve(req=req, user=p.manager)
    buyer = p.w.client(p.buyer)
    item = req.items.get()
    r = buyer.post("/api/purchase-orders/", {"supplier": p.supplier.id, "request_lines": [
        {"request_item": item.id, "unit_price": "900"}]}, format="json")
    assert r.status_code == 201, r.data
    oid = r.data["id"]
    assert r.data["items"][0]["requests"][0]["number"] == req.number
    assert r.data["status"] == "approved" and r.data["status_label"] == "Emitida"  # sin segunda aprobación (1.5.0)
    mail.outbox.clear()
    with django_capture_on_commit_callbacks(execute=True):
        assert buyer.post(f"/api/purchase-orders/{oid}/transition/", {"action": "mark_sent"}).status_code == 200
    req.refresh_from_db()
    assert req.status == "ordered"
    assert emails_to("solicitante@example.com")[0].subject.startswith("BK-LabStock | Orden de compra emitida")
    order = PurchaseOrder.objects.get(pk=oid)
    with django_capture_on_commit_callbacks(execute=True):
        inventory.register_receipt(user=p.w.admin, section=p.w.sec_a, purchase_order=order, items=[
            {"product": p.w.product, "location": p.w.loc_a, "lot_number": "L1", "expiry_date": days(90), "quantity": 1}])
    req.refresh_from_db()
    assert req.status == "partially_received"
    mail.outbox.clear()
    with django_capture_on_commit_callbacks(execute=True):
        inventory.register_receipt(user=p.w.admin, section=p.w.sec_a, purchase_order=order, items=[
            {"product": p.w.product, "location": p.w.loc_a, "lot_number": "L2", "expiry_date": days(90), "quantity": 3}])
    req.refresh_from_db()
    # 1.5.0: al recibir todo lo aprobado la solicitud se finaliza automáticamente
    assert req.status == "completed" and req.completed_automatically and req.closed_by is None
    assert req.events.filter(action="completed_auto").exists()
    assert emails_to("solicitante@example.com") and emails_to("compras@example.com")
    r = buyer.get(f"/api/purchase-requests/{req.id}/")
    assert r.data["closure"]["kind"] == "auto"


# 20 -----------------------------------------------------------------------------------------------------------


def test_existing_inventory_flows_still_work(p):
    """[20] ingreso, egreso e inventario siguen funcionando junto al flujo de compras."""
    w = p.w
    lot = w.receive("REG-1", 5)
    inventory.consume(user=w.operator, lot=lot, location=w.loc_a, quantity=2, reason=w.reason)
    from apps.inventory.models import StockBalance
    assert StockBalance.objects.get(lot=lot).quantity == 3
    assert w.client(w.operator).get("/api/stock/").status_code == 200
    req = p.new()
    assert req.items.get().stock_at_request == 3  # el stock disponible se muestra al solicitar


def test_templates_are_configurable(p, django_capture_on_commit_callbacks):
    admin = p.w.client(p.w.admin)
    tpls = admin.get("/api/notification-templates/").data
    events = {t["event"] for t in (tpls["results"] if isinstance(tpls, dict) else tpls)}
    assert {"request_submitted", "request_approved", "request_rejected", "changes_requested", "request_corrected",
            "request_reassigned", "order_issued", "reception_complete", "request_overdue"} <= events
    tpl = NotificationTemplate.objects.get(event="request_submitted")
    r = admin.patch(f"/api/notification-templates/{tpl.id}/", {"subject": "Pendiente {{numero}} de {{seccion}}",
                                                               "cc": "jefatura@example.com"}, format="json")
    assert r.status_code == 200
    prev = admin.post(f"/api/notification-templates/{tpl.id}/preview/", {}, format="json").data
    assert prev["subject"] == "Pendiente SC-2026-0001 de [seccion]"
    assert admin.post(f"/api/notification-templates/{tpl.id}/test/", {"to": "prueba@example.com"},
                      format="json").status_code == 200
    mail.outbox.clear()
    with django_capture_on_commit_callbacks(execute=True):
        req = p.new()
    m = emails_to("gerente@example.com")[0]
    assert m.subject == f"Pendiente {req.number} de Biología Molecular" and "jefatura@example.com" in m.cc
    tpl.is_active = False
    tpl.save()
    mail.outbox.clear()
    with django_capture_on_commit_callbacks(execute=True):
        p.new()
    assert not mail.outbox  # regla inactiva: no notifica
    assert p.w.client(p.manager).get("/api/notification-templates/").status_code == 403


def test_stats_and_exports(p):
    req = p.new(items=[{"product": p.w.product, "quantity": 5, "unit_price": Decimal(100)}])
    workflow.approve(req=req, user=p.manager)
    usd = p.new(items=[{"product": p.w.product, "quantity": 1, "unit_price": Decimal(10)}], currency="USD")
    workflow.reject(req=usd, user=p.manager, reason=p.reason)
    c = p.w.client(p.w.admin)
    data = c.get("/api/purchase-stats/").data
    assert data["total"] == 2 and data["approved"] == 1 and data["rejected"] == 1 and data["approval_rate"] == 50.0
    assert {m["currency"] for m in data["requested_amount"]} == {"CLP", "USD"}  # sin mezclar monedas
    assert data["converted"] is None  # sin tipo de cambio configurado
    assert data["rejection_reasons"] == [{"reason": "Stock suficiente", "count": 1}]
    for fmt in ("csv", "xlsx", "pdf"):
        r = c.get("/api/reports/purchase_requests/", {"output": fmt})
        assert r.status_code == 200
    assert c.get("/api/reports/purchase_stats/", {"output": "xlsx"}).status_code == 200


def test_approver_dashboard(p):
    p.new(priority="urgent")
    d = p.w.client(p.manager).get("/api/approver-dashboard/").data
    assert d["enabled"] and d["pending"] == 1 and d["urgent"] == 1
    assert p.w.client(p.requester).get("/api/approver-dashboard/").data == {"enabled": False}


def test_permissions_are_configurable_without_code(p):
    """Un rol nuevo creado por la institución puede aprobar sin cambiar el código."""
    role = Role.objects.create(code="aprobador_hema", name="Aprobador de Hematología",
                               permissions=["purchasing.approve", "purchasing.reject", "purchasing.view_section"])
    u = User.objects.create_user("hema", password=PASSWORD, email="hema@example.com")
    u.roles.add(role)
    u.sections.set([p.w.sec_a])
    p.rule.approver_users.set([])
    p.rule.approver_roles.set([role])
    req = p.new()
    assert list(req.approvals.values_list("user__username", flat=True)) == ["hema"]
    workflow.reject(req=req, user=User.objects.get(pk=u.pk), reason=p.reason)



def test_link_new_product_before_ordering(p, django_capture_on_commit_callbacks):
    """Un producto nuevo autorizado se asocia al catálogo antes de incluirlo en una orden de compra."""
    p.requester.extra_permissions = ["purchasing.request_new_product"]
    p.requester.save()
    p.requester = User.objects.get(pk=p.requester.pk)
    req = p.new(items=[{"product": None, "new_product_name": "Anticuerpo anti-CD45", "quantity": 2}])
    item = req.items.get()
    with django_capture_on_commit_callbacks(execute=True):
        assert p.w.client(p.manager).post(f"/api/purchase-requests/{req.id}/approve/", {}, format="json").status_code == 200
    with pytest.raises(Exception):
        purchasing.create_order(user=p.buyer, supplier=p.supplier, request_lines=[{"request_item": item}])
    buyer = p.w.client(p.buyer)
    assert "link_product" in buyer.get(f"/api/purchase-requests/{req.id}/").data["allowed_actions"]
    assert p.w.client(p.requester).post(f"/api/purchase-requests/{req.id}/link-product/",
                                        {"item": item.id, "product": p.w.product.id}, format="json").status_code == 403
    r = buyer.post(f"/api/purchase-requests/{req.id}/link-product/", {"item": item.id, "product": p.w.product.id},
                   format="json")
    assert r.status_code == 200 and r.data["items"][0]["product"] == p.w.product.id
    item.refresh_from_db()
    order = purchasing.create_order(user=p.buyer, supplier=p.supplier, request_lines=[{"request_item": item}])
    assert order.items.get().quantity == 2
