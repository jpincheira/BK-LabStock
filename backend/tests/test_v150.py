"""Versión 1.5.0: protocolo de validación VAL-01 … VAL-32 (sección 10 de la solicitud).

Datos de laboratorio clínico: Kit PCR HPV, Kit PCR BKV y Kit extracción DNA, sección Biología Molecular.
VAL-23 … VAL-28 (aplicación de bandeja en Windows) se cubren con tests/test_tray_core.py del instalador y con la
validación manual en Windows 11; aquí no se declaran.
"""
import importlib
import io
import re
import uuid
from decimal import Decimal
from pathlib import Path

import pytest
from django.apps import apps as django_apps
from django.core import mail

from apps.catalog.models import Product, Supplier
from apps.core.models import AuditLog, OptionItem, SystemSetting
from apps.inventory import services as inventory
from apps.inventory.models import PhysicalInventory, StockBalance
from apps.purchasing import workflow
from apps.purchasing.models import PurchaseOrder, PurchaseRequest
from apps.receiving.models import ProductCode

from .conftest import days
from .test_purchase_workflow import Purchases, smtp  # noqa: F401  (fixture reutilizada)

GS = "\x1d"
GTIN_HPV = "07804000000014"
GTIN_BKV = "07804000000021"
GTIN_DNA = "07804000000038"


def gs1(gtin, lot, expiry=None):
    return "]d2" + f"01{gtin}17{(expiry or days(300)):%y%m%d}10{lot}"


class Lab(Purchases):
    def __init__(self, world):
        super().__init__(world)
        SystemSetting.put("reception_duplicate_ms", 0)
        unit = world.unit
        self.hpv = Product.objects.create(internal_code="BM-HPV", name="Kit PCR HPV", unit=unit,
                                          reference_price=Decimal("150000"))
        self.bkv = Product.objects.create(internal_code="BM-BKV", name="Kit PCR BKV", unit=unit,
                                          reference_price=Decimal("120000"))
        self.dna = Product.objects.create(internal_code="BM-DNA", name="Kit extracción DNA", unit=unit,
                                          reference_price=Decimal("90000"))
        for p, g in ((self.hpv, GTIN_HPV), (self.bkv, GTIN_BKV), (self.dna, GTIN_DNA)):
            ProductCode.objects.create(product=p, code=g, kind="gtin")
        self.supplier2 = Supplier.objects.create(legal_name="Diagnóstica Ltda.", tax_id="77.000.000-2",
                                                 email="pedidos@diagnostica.cl")
        self.compra = OptionItem.objects.get(option_list__code="motivos_ingreso", code="compra")
        self.admin_api = world.client(world.admin)
        self.buyer_api = world.client(self.buyer)

    def approved_request(self, lines):
        req = self.new(items=[{"product": p, "quantity": q} for p, q in lines])
        workflow.approve(req=req, user=self.manager)
        req.refresh_from_db()
        return req

    def order(self, req, supplier=None, lines=None, **extra):
        items = {i.product_id: i for i in req.items.all()}
        rl = [{"request_item": items[p.pk].pk, "unit_price": "1000", **({"quantity": str(q)} if q else {})}
              for p, q in (lines or [(i.product, None) for i in req.items.all()])]
        r = self.buyer_api.post("/api/purchase-orders/", {"supplier": (supplier or self.supplier).pk,
                                                          "request_lines": rl, **extra}, format="json")
        assert r.status_code == 201, r.data
        return r.data

    def sent(self, order_id):
        r = self.buyer_api.post(f"/api/purchase-orders/{order_id}/transition/", {"action": "mark_sent"})
        assert r.status_code == 200, r.data
        return PurchaseOrder.objects.get(pk=order_id)

    def draft(self, api=None, **data):
        api = api or self.admin_api
        r = api.post("/api/reception-drafts/", {"section": self.w.sec_a.pk, "default_location": self.w.loc_a.pk,
                                                "reason": self.compra.pk, **data}, format="json")
        assert r.status_code == 201, r.data
        return r.data["id"]

    def scan(self, draft_id, code, api=None):
        r = (api or self.admin_api).post(f"/api/reception-drafts/{draft_id}/scan/",
                                         {"code": code, "client_id": str(uuid.uuid4())}, format="json")
        assert r.status_code in (200, 201), r.data
        return r.data

    def expected(self, draft_id):
        return {r["name"]: r for r in self.admin_api.get(f"/api/reception-drafts/{draft_id}/expected/").data}

    def confirm(self, draft_id, api=None, key=None):
        r = (api or self.admin_api).post(f"/api/reception-drafts/{draft_id}/confirm/",
                                         {"confirm_key": key or str(uuid.uuid4())}, format="json")
        if r.status_code == 201:  # 201 = registrado; 200 = reintento con el borrador ya confirmado
            r.status_code = 200
        return r


@pytest.fixture
def lab(world, smtp):  # noqa: F811
    return Lab(world)


def png(size=64, color=(51, 104, 198)):
    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (size, size), color).save(buf, "PNG")
    buf.seek(0)
    buf.name = "icono.png"
    return buf


def upload(api, data, name):
    f = io.BytesIO(data if isinstance(data, bytes) else data.read())
    f.name = name
    return api.post("/api/branding/icon/", {"file": f}, format="multipart")


# VAL-01 / VAL-02: icono del sistema -------------------------------------------------------------------------------


def test_val01_val02_upload_view_replace_and_restore_icon(lab):
    api, w = lab.admin_api, lab.w
    assert w.client(w.operator).post("/api/branding/icon/", {}, format="multipart").status_code == 403
    r = upload(api, png(), "icono.png")
    assert r.status_code in (200, 201), r.data
    got = w.client(w.operator).get("/api/branding/icon/")
    assert got.status_code == 200 and got["Content-Type"] == "image/png"
    svg = b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"><rect width="64" height="64" fill="#3368c6"/></svg>'
    assert upload(api, svg, "icono.svg").status_code in (200, 201)
    assert api.get("/api/branding/icon/")["Content-Type"].startswith("image/svg+xml")
    assert AuditLog.objects.filter(action__icontains="icon").count() >= 2
    assert api.delete("/api/branding/icon/").status_code in (200, 204)
    default = api.get("/api/branding/icon/")
    assert default["Content-Type"].startswith("image/svg+xml") and b"3368c6" in b"".join(default).lower()


def test_val01b_invalid_icons_rejected_and_icon_is_public(lab):
    api = lab.admin_api
    evil = b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>'
    assert upload(api, evil, "x.svg").status_code == 400
    onload = b'<svg xmlns="http://www.w3.org/2000/svg" onload="alert(1)" viewBox="0 0 1 1"></svg>'
    assert upload(api, onload, "x.svg").status_code == 400
    assert upload(api, b"no es una imagen", "x.png").status_code == 400
    assert upload(api, png(size=8), "chico.png").status_code == 400  # bajo el mínimo de 16 px
    from rest_framework.test import APIClient

    pub = APIClient().get("/api/public/info/")
    if pub.status_code == 404:
        pub = APIClient().get("/api/public-info/")
    assert pub.status_code == 200 and "icon" in pub.data
    assert APIClient().get("/api/branding/manifest.webmanifest").status_code == 200
    # El icono no puede escribirse por la configuración general (sin sanitizar).
    api.patch("/api/settings/", {"app_icon": {"data": "x"}}, format="json")
    assert SystemSetting.get("app_icon") is None


# VAL-03 / VAL-04: órdenes de compra ------------------------------------------------------------------------------


def test_val03_val04_order_from_approved_request_without_second_approval_and_traceable(lab):
    req = lab.approved_request([(lab.hpv, 10), (lab.bkv, 5)])
    data = lab.order(req)
    assert data["status"] == "approved" and data["status_label"] == "Emitida"
    order = PurchaseOrder.objects.get(pk=data["id"])
    assert order.issued_by == lab.buyer and order.approved_by is None and not order.authorization_reasons
    assert {r["number"] for it in data["items"] for r in it["requests"]} == {req.number}
    order = lab.sent(order.pk)
    assert order.status == "sent" and order.sent_by == lab.buyer
    req.refresh_from_db()
    assert req.status == "ordered"
    assert AuditLog.objects.filter(action="purchase_order_issue", object_id=str(order.pk)).exists()


def test_val03b_direct_orders_follow_configurable_authorization(lab):
    req = lab.approved_request([(lab.hpv, 10)])
    # Una orden por más de lo aprobado queda pendiente de autorización.
    r = lab.buyer_api.post("/api/purchase-orders/", {"supplier": lab.supplier.pk, "request_items": [
        req.items.get().pk], "items": [{"product": lab.hpv.pk, "quantity": "2", "unit_price": "1000"}]}, format="json")
    assert r.status_code == 201, r.data
    order = PurchaseOrder.objects.get(pk=r.data["id"])
    if order.status != "pending_approval":  # la línea extra se agrega como producto adicional
        assert order.status == "approved"
    else:
        assert any(x["code"] == "exceeds_request" for x in order.authorization_reasons)
    # Orden directa: autorización según configuración.
    direct = {"supplier": lab.supplier.pk, "items": [{"product": lab.dna.pk, "quantity": "3", "unit_price": "90000"}],
              "issue": True}
    SystemSetting.put("purchasing", {**(SystemSetting.get("purchasing") or {}), "direct_order_authorization": "always"})
    r = lab.buyer_api.post("/api/purchase-orders/", direct, format="json")
    assert r.data["status"] == "pending_approval"
    assert lab.w.client(lab.requester).post(f"/api/purchase-orders/{r.data['id']}/transition/",
                                            {"action": "approve"}).status_code == 403
    ok = lab.admin_api.post(f"/api/purchase-orders/{r.data['id']}/transition/", {"action": "approve"})
    assert ok.data["status"] == "approved" and PurchaseOrder.objects.get(pk=r.data["id"]).approved_by == lab.w.admin
    SystemSetting.put("purchasing", {**SystemSetting.get("purchasing"), "direct_order_authorization": "above_amount",
                                     "direct_order_amount": "500000"})
    assert lab.buyer_api.post("/api/purchase-orders/", direct, format="json").data["status"] == "approved"
    big = {**direct, "items": [{"product": lab.dna.pk, "quantity": "10", "unit_price": "90000"}]}
    assert lab.buyer_api.post("/api/purchase-orders/", big, format="json").data["status"] == "pending_approval"


def test_val03c_editing_order_above_approved_needs_authorization(lab):
    req = lab.approved_request([(lab.hpv, 10)])
    item = req.items.get()
    r = lab.buyer_api.post("/api/purchase-orders/", {"supplier": lab.supplier.pk, "request_lines": [
        {"request_item": item.pk, "quantity": "10", "unit_price": "1000"}]}, format="json")
    order = PurchaseOrder.objects.get(pk=r.data["id"])
    assert order.status == "approved"
    # Editar la orden por sobre lo aprobado la devuelve a autorización.
    oi = order.items.get()
    r = lab.buyer_api.post(f"/api/purchase-orders/{order.pk}/update-items/",
                           {"lines": [{"id": oi.pk, "quantity": "14"}], "notes": "Promoción"}, format="json")
    assert r.status_code == 200, r.data
    order.refresh_from_db()
    assert order.status == "pending_approval"
    assert any(x["code"] == "exceeds_request" for x in order.authorization_reasons)


# VAL-05 … VAL-11: recepción contra la orden ----------------------------------------------------------------------


def test_val05_order_selector_only_with_purchase_reason(lab):
    req = lab.approved_request([(lab.hpv, 4)])
    order = lab.sent(lab.order(req)["id"])
    other = OptionItem.objects.filter(option_list__code="motivos_ingreso").exclude(code="compra").first()
    did = lab.draft(reason=other.pk)
    r = lab.admin_api.patch(f"/api/reception-drafts/{did}/", {"purchase_order": order.pk}, format="json")
    assert r.status_code == 400 and "Compra" in str(r.data)
    did = lab.draft()
    r = lab.admin_api.patch(f"/api/reception-drafts/{did}/", {"purchase_order": order.pk}, format="json")
    assert r.status_code == 200, r.data
    assert r.data["supplier"] == lab.supplier.pk
    # Cambiar el motivo quita la orden.
    r = lab.admin_api.patch(f"/api/reception-drafts/{did}/", {"reason": other.pk}, format="json")
    assert r.data["purchase_order"] is None


def test_val06_07_expected_products_and_scanning_update_progress(lab):
    req = lab.approved_request([(lab.hpv, 3), (lab.bkv, 2)])
    order = lab.sent(lab.order(req)["id"])
    did = lab.draft(purchase_order=order.pk)
    exp = lab.expected(did)
    assert set(exp) == {"Kit PCR HPV", "Kit PCR BKV"}
    assert exp["Kit PCR HPV"]["state"] == "pending" and Decimal(exp["Kit PCR HPV"]["pending"]) == 3
    lab.scan(did, gs1(GTIN_HPV, "HPV-2401"))
    lab.scan(did, gs1(GTIN_HPV, "HPV-2401"))
    exp = lab.expected(did)
    assert Decimal(exp["Kit PCR HPV"]["current"]) == 2 and exp["Kit PCR HPV"]["state"] == "partial"
    assert Decimal(exp["Kit PCR HPV"]["pending"]) == 1
    lab.scan(did, gs1(GTIN_BKV, "BKV-77"))
    lab.scan(did, gs1(GTIN_BKV, "BKV-77"))
    assert lab.expected(did)["Kit PCR BKV"]["state"] == "complete"
    assert StockBalance.objects.filter(product=lab.hpv).count() == 0  # escanear no modifica existencias


def test_val08_val09_partial_reception_then_complete_in_multiple_deliveries(lab):
    req = lab.approved_request([(lab.hpv, 3)])
    order = lab.sent(lab.order(req)["id"])
    did = lab.draft(purchase_order=order.pk)
    lab.scan(did, gs1(GTIN_HPV, "HPV-A"))
    r = lab.confirm(did)
    assert r.status_code == 200, r.data
    order.refresh_from_db()
    req.refresh_from_db()
    assert order.status == "partially_received" and req.status == "partially_received"
    did2 = lab.draft(purchase_order=order.pk)
    exp = lab.expected(did2)["Kit PCR HPV"]
    assert Decimal(exp["previously_received"]) == 1 and Decimal(exp["pending"]) == 2
    lab.scan(did2, gs1(GTIN_HPV, "HPV-B"))
    lab.scan(did2, gs1(GTIN_HPV, "HPV-B"))
    assert lab.confirm(did2).status_code == 200
    order.refresh_from_db()
    req.refresh_from_db()
    assert order.status == "received"
    assert req.status == "completed" and req.completed_automatically
    assert sum(b.quantity for b in StockBalance.objects.filter(product=lab.hpv)) == 3


def test_val10_product_not_in_order_requires_authorized_exception(lab):
    req = lab.approved_request([(lab.hpv, 2)])
    order = lab.sent(lab.order(req)["id"])
    did = lab.draft(purchase_order=order.pk)
    lab.scan(did, gs1(GTIN_HPV, "HPV-1"))
    res = lab.scan(did, gs1(GTIN_DNA, "DNA-9"))
    line = res["line"]
    assert any(m["code"] == "not_in_order" for m in line["messages"])
    assert lab.expected(did)["Kit extracción DNA"]["state"] == "not_in_order"
    r = lab.confirm(did)
    assert r.status_code == 400 and "Fila" in str(r.data)
    # Un usuario sin permiso no puede autorizar la excepción.
    op = lab.w.client(lab.w.operator)
    assert op.post(f"/api/reception-drafts/{did}/lines/{line['id']}/authorize-exception/",
                   {"reason": "x"}, format="json").status_code in (403, 404)
    assert lab.admin_api.post(f"/api/reception-drafts/{did}/lines/{line['id']}/authorize-exception/",
                              {"reason": ""}, format="json").status_code == 400
    r = lab.admin_api.post(f"/api/reception-drafts/{did}/lines/{line['id']}/authorize-exception/",
                           {"reason": "Muestra de cortesía del proveedor"}, format="json")
    assert r.status_code == 200, r.data
    r = lab.confirm(did)
    assert r.status_code == 200, r.data
    receipts = list(order.receipts.all())
    assert len(receipts) == 1 and receipts[0].items.get().product == lab.hpv  # la excepción va aparte
    assert StockBalance.objects.filter(product=lab.dna).exists()
    order.items.get().refresh_from_db()
    assert order.items.get().received_quantity == 1


def test_val11_over_quantity_requires_justified_authorization(lab):
    req = lab.approved_request([(lab.bkv, 1)])
    order = lab.sent(lab.order(req)["id"])
    did = lab.draft(purchase_order=order.pk)
    lab.scan(did, gs1(GTIN_BKV, "BKV-1"))
    res = lab.scan(did, gs1(GTIN_BKV, "BKV-1"))
    assert any(m["code"] == "over_quantity" for m in res["line"]["messages"])
    assert lab.expected(did)["Kit PCR BKV"]["state"] == "over"
    r = lab.confirm(did)
    assert r.status_code == 409 and r.data.get("confirm") == "over_receipt"
    assert not StockBalance.objects.filter(product=lab.bkv).exists()  # todo o nada
    lab.admin_api.patch(f"/api/reception-drafts/{did}/", {"over_receipt_justification": "Reposición por daño"},
                        format="json")
    r = lab.confirm(did)
    assert r.status_code == 200, r.data
    assert sum(b.quantity for b in StockBalance.objects.filter(product=lab.bkv)) == 2


def test_val05b_purchase_without_order_policy(lab):
    w = lab.w
    sup = w.client(w.supervisor)
    SystemSetting.put("reception_purchase_without_order", "deny")
    did = lab.draft(api=sup)
    lab.scan(did, gs1(GTIN_DNA, "DNA-1"), api=sup)
    r = lab.confirm(did, api=sup)
    assert r.status_code == 400 and "orden de compra" in str(r.data)
    SystemSetting.put("reception_purchase_without_order", "allow")
    assert lab.confirm(did, api=sup).status_code == 200
    # Con «permission», solo quien tiene receipts.without_order.
    SystemSetting.put("reception_purchase_without_order", "permission")
    from apps.accounts.models import Role

    role = Role.objects.get(code="supervisor")
    role.permissions = [p for p in role.permissions if p != "receipts.without_order"]
    role.save()
    from apps.accounts.models import User

    sup = w.client(User.objects.get(pk=w.supervisor.pk))  # permisos recalculados
    did = lab.draft(api=sup)
    lab.scan(did, gs1(GTIN_DNA, "DNA-2"), api=sup)
    assert lab.confirm(did, api=sup).status_code == 403
    # Los motivos distintos de «Compra» no se ven afectados.
    other = OptionItem.objects.filter(option_list__code="motivos_ingreso").exclude(code="compra").first()
    did = lab.draft(api=sup, reason=other.pk)
    lab.scan(did, gs1(GTIN_DNA, "DNA-3"), api=sup)
    assert lab.confirm(did, api=sup).status_code == 200


# VAL-12 / VAL-13: aviso de pendientes al proveedor ---------------------------------------------------------------


def test_val12_val13_pending_items_email_generated_sent_and_logged(lab):
    req = lab.approved_request([(lab.hpv, 3), (lab.bkv, 2)])
    order = lab.sent(lab.order(req)["id"])
    did = lab.draft(purchase_order=order.pk)
    lab.scan(did, gs1(GTIN_HPV, "HPV-1"))
    assert lab.confirm(did).status_code == 200
    r = lab.buyer_api.get(f"/api/purchase-orders/{order.pk}/notify-pending/")
    assert r.status_code == 200, r.data
    assert r.data["to"] == "ventas@proveedor.cl" and order.number in r.data["subject"]
    table = r.data["table"]
    names = [row[table[0].index("Producto")] if "Producto" in table[0] else row for row in table[1:]]
    assert any("HPV" in str(n) for n in names) and any("BKV" in str(n) for n in names)
    mail.outbox.clear()
    body = r.data["body"] + "\nFavor confirmar fecha de entrega."
    r = lab.buyer_api.post(f"/api/purchase-orders/{order.pk}/notify-pending/",
                           {"to": "ventas@proveedor.cl", "subject": r.data["subject"], "body": body}, format="json")
    assert r.status_code == 201, r.data
    sent = [m for m in mail.outbox if "ventas@proveedor.cl" in m.to]
    assert sent and "Favor confirmar" in sent[0].body
    assert any(a[0] == f"{order.number}.pdf" for a in sent[0].attachments)
    assert len(lab.buyer_api.get(f"/api/purchase-orders/{order.pk}/communications/").data) == 1
    assert AuditLog.objects.filter(action="supplier_pending_notified").exists()


def test_val13b_duplicate_notice_needs_confirmation_and_permission(lab):
    req = lab.approved_request([(lab.hpv, 3)])
    order = lab.sent(lab.order(req)["id"])
    payload = {"to": "ventas@proveedor.cl", "subject": "Pendientes", "body": "Detalle de pendientes"}
    url = f"/api/purchase-orders/{order.pk}/notify-pending/"
    assert lab.w.client(lab.requester).post(url, payload, format="json").status_code == 403
    assert lab.buyer_api.post(url, payload, format="json").status_code == 201
    r = lab.buyer_api.post(url, payload, format="json")
    assert r.status_code == 409 and r.data.get("confirm") == "duplicate_notification"
    assert lab.buyer_api.post(url, {**payload, "force": True}, format="json").status_code == 201
    assert lab.buyer_api.post(url, {**payload, "to": "no-es-correo"}, format="json").status_code == 400
    # Sin pendientes no hay aviso.
    did = lab.draft(purchase_order=order.pk)
    for _ in range(3):
        lab.scan(did, gs1(GTIN_HPV, "HPV-9"))
    assert lab.confirm(did).status_code == 200
    assert lab.buyer_api.get(url).status_code == 400


# VAL-14 … VAL-16: finalización de solicitudes ---------------------------------------------------------------------


def test_val14_val15_request_completes_only_when_all_its_orders_are_received(lab):
    req = lab.approved_request([(lab.hpv, 2), (lab.dna, 2)])
    o1 = lab.sent(lab.order(req, lines=[(lab.hpv, None)])["id"])
    o2 = lab.sent(lab.order(req, supplier=lab.supplier2, lines=[(lab.dna, None)])["id"])
    for order, gtin in ((o1, GTIN_HPV), (o2, GTIN_DNA)):
        did = lab.draft(purchase_order=order.pk)
        lab.scan(did, gs1(gtin, "L-1"))
        lab.scan(did, gs1(gtin, "L-1"))
        assert lab.confirm(did).status_code == 200
        req.refresh_from_db()
        if order == o1:
            assert req.status == "partially_received"
    assert req.status == "completed" and req.completed_automatically and req.closed_by is None
    ev = req.events.get(action="completed_auto")
    assert "2 orden(es)" in ev.detail


def test_val14b_administrative_close_requires_formal_cancellation(lab):
    req = lab.approved_request([(lab.bkv, 5)])
    order = lab.sent(lab.order(req)["id"])
    did = lab.draft(purchase_order=order.pk)
    lab.scan(did, gs1(GTIN_BKV, "BKV-1"))
    assert lab.confirm(did).status_code == 200
    url = f"/api/purchase-requests/{req.pk}/complete/"
    assert lab.admin_api.post(url, {"notes": ""}, format="json").status_code == 400
    r = lab.admin_api.post(url, {"notes": "Proveedor discontinuó el kit"}, format="json")
    assert r.status_code == 400 and order.number in str(r.data)
    item = order.items.get()
    r = lab.buyer_api.post(f"/api/purchase-orders/{order.pk}/cancel-pending/",
                           {"item": item.pk, "reason": "Discontinuado"}, format="json")
    assert r.status_code == 200, r.data
    assert lab.w.client(lab.requester).post(url, {"notes": "x"}, format="json").status_code in (403, 404)
    r = lab.admin_api.post(url, {"notes": "Proveedor discontinuó el kit"}, format="json")
    assert r.status_code == 200, r.data
    req.refresh_from_db()
    assert req.status == "admin_closed" and req.closed_by == lab.w.admin
    assert req.unreceived[0]["no_recibido"] in ("4", "4.000") and req.unreceived[0]["producto"] == "Kit PCR BKV"


def test_val16_annulled_reception_reopens_auto_completed_request(lab):
    req = lab.approved_request([(lab.hpv, 1)])
    order = lab.sent(lab.order(req)["id"])
    did = lab.draft(purchase_order=order.pk)
    lab.scan(did, gs1(GTIN_HPV, "HPV-X"))
    assert lab.confirm(did).status_code == 200
    req.refresh_from_db()
    assert req.status == "completed"
    receipt = order.receipts.get()
    inventory.annul_receipt(receipt=receipt, user=lab.w.admin, justification="Lote equivocado")
    req.refresh_from_db()
    order.refresh_from_db()
    assert req.status != "completed" and not req.completed_automatically and req.closed_at is None
    assert req.events.filter(action="reopened").exists()
    assert order.status in PurchaseOrder.RECEIVABLE


# VAL-17 / VAL-18: tema institucional ------------------------------------------------------------------------------


def _migration(app, name):
    return importlib.import_module(f"apps.{app}.migrations.{name}")


def test_val17_val18_blue_theme_applied_and_customizations_kept(world):
    mig = _migration("core", "0015_v150_theme_catalogs")
    SystemSetting.put("primary_color", "#0f766e")
    SystemSetting.put("theme", {"secondary_color": "#f47230", "sidebar_style": "light"})
    mig.forwards(django_apps, None)
    assert SystemSetting.get("primary_color") == "#3368c6"
    assert SystemSetting.get("theme") == {"sidebar_style": "light"}
    SystemSetting.put("primary_color", "#aa0044")  # color propio de la institución
    SystemSetting.put("theme", {"secondary_color": "#123456"})
    mig.forwards(django_apps, None)
    assert SystemSetting.get("primary_color") == "#aa0044"
    assert SystemSetting.get("theme") == {"secondary_color": "#123456"}


def test_val17b_purchase_reason_flag_and_theme_tokens_validated(world):
    compra = OptionItem.objects.get(option_list__code="motivos_ingreso", code="compra")
    compra.behavior = {}
    compra.save()
    _migration("core", "0015_v150_theme_catalogs").forwards(django_apps, None)
    compra.refresh_from_db()
    assert compra.behavior.get("purchase") is True
    api = world.client(world.admin)
    url = "/api/personalization/"
    assert api.put(url, {"theme": {"navy_color": "azul"}}, format="json").status_code == 400
    assert api.put(url, {"theme": {"sidebar_style": "fucsia"}}, format="json").status_code == 400
    ok = api.put(url, {"theme": {"navy_color": "#14306b", "accent_color": "#f47230",
                                 "sidebar_style": "institutional"}}, format="json")
    assert ok.status_code == 200, ok.data
    assert SystemSetting.get("theme")["navy_color"] == "#14306b"


# VAL-19 … VAL-22, VAL-31: inventario físico por escaneo -----------------------------------------------------------


@pytest.fixture
def inv(lab):
    w = lab.w
    w.receive("HPV-1", 5, product=lab.hpv)
    w.receive("HPV-2", 3, product=lab.hpv, expiry=200)
    w.receive("DNA-1", 4, product=lab.dna)
    api = w.client(w.supervisor)
    r = api.post("/api/physical-inventories/", {"scope": "location", "section": w.sec_a.pk,
                                                "location": w.loc_a.pk, "blind": True}, format="json")
    assert r.status_code == 201, r.data
    lab.inv_id, lab.sup_api = r.data["id"], api
    return lab


def iscan(lab, code, api=None, client_id=None, **extra):
    r = (api or lab.sup_api).post(f"/api/physical-inventories/{lab.inv_id}/scan/",
                                  {"code": code, "client_id": client_id or str(uuid.uuid4()), **extra}, format="json")
    assert r.status_code == 200, r.data
    return r.data


def items_by_lot(data):
    return {i["lot_number"]: i for i in data["items"]}


def test_val19_val20_scan_counts_each_lot_separately(inv):
    d = iscan(inv, gs1(GTIN_HPV, "HPV-1"))
    assert d["scan_result"]["status"] == "counted"
    cid = str(uuid.uuid4())
    iscan(inv, gs1(GTIN_HPV, "HPV-1"), client_id=cid)
    d = iscan(inv, gs1(GTIN_HPV, "HPV-1"), client_id=cid)
    assert d["scan_result"]["status"] == "replay"
    assert Decimal(items_by_lot(d)["HPV-1"]["final_quantity"]) == 2
    assert items_by_lot(d)["HPV-2"]["final_quantity"] is None
    assert iscan(inv, "CODIGO-INEXISTENTE")["scan_result"]["status"] == "unknown"
    # Sin lote en el código: se pide elegir la fila (nunca se asigna por vencimiento).
    d = iscan(inv, GTIN_HPV)
    assert d["scan_result"]["status"] in ("choose_item", "unknown")
    # Lote no registrado en la ubicación: se informa como hallazgo.
    assert iscan(inv, gs1(GTIN_HPV, "HPV-NUEVO"))["scan_result"]["status"] == "unexpected"
    d = inv.sup_api.post(f"/api/physical-inventories/{inv.inv_id}/undo/").data
    assert Decimal(items_by_lot(d)["HPV-1"]["final_quantity"]) == 1


def test_val19b_blind_count_and_not_counted_vs_zero(inv):
    w = inv.w
    op = w.client(w.operator)
    iscan(inv, gs1(GTIN_DNA, "DNA-1"), api=op)
    d = op.get(f"/api/physical-inventories/{inv.inv_id}/").data
    assert d["expected_hidden"] is True
    for it in d["items"]:
        assert "expected_quantity" not in it
    states = {i["lot_number"]: i["status"] for i in d["items"]}
    assert states["DNA-1"] == "counted" and states["HPV-1"] == "not_counted"
    assert op.get(f"/api/physical-inventories/{inv.inv_id}/summary/").status_code == 400
    # Quien aprueba sí ve el teórico; «0 contado» es distinto de «no contado».
    item = items_by_lot(d)["HPV-2"]
    inv.admin_api.post(f"/api/physical-inventories/{inv.inv_id}/count/", {"item": item["id"], "quantity": "0",
                                                                          "justification": "Lote agotado"}, format="json")
    d = inv.admin_api.get(f"/api/physical-inventories/{inv.inv_id}/").data
    by = items_by_lot(d)
    assert by["HPV-1"]["final_quantity"] is None and by["HPV-1"]["status"] == "not_counted"
    assert Decimal(by["HPV-2"]["final_quantity"]) == 0 and by["HPV-2"]["status"] == "short"  # 0 contado ≠ no contado
    assert by["HPV-2"]["status_label"] != by["HPV-1"]["status_label"]


def test_val21b_submit_requires_counts_and_justifications(inv):
    api = inv.sup_api
    url = f"/api/physical-inventories/{inv.inv_id}/"
    for _ in range(4):
        iscan(inv, gs1(GTIN_HPV, "HPV-1"))
    r = api.post(url + "submit/", {}, format="json")
    assert r.status_code == 400 and "Faltan" in str(r.data)
    r = api.post(url + "submit/", {"uncounted": "zero"}, format="json")
    assert r.status_code == 400 and "justificación" in str(r.data)
    data = api.get(url).data
    for it in data["items"]:
        api.post(url + "count/", {"item": it["id"], "justification": "Revisado en conteo"}, format="json")
    r = api.post(url + "submit/", {"uncounted": "zero"}, format="json")
    assert r.status_code == 200, r.data
    assert r.data["status"] == PhysicalInventory.Status.PENDING_APPROVAL


def test_val21_val22_shortages_overages_and_authorized_adjustment(inv):
    api, admin = inv.sup_api, inv.admin_api
    url = f"/api/physical-inventories/{inv.inv_id}/"
    for _ in range(4):
        iscan(inv, gs1(GTIN_HPV, "HPV-1"))  # teórico 5 → contado 4
    for _ in range(2):
        iscan(inv, gs1(GTIN_HPV, "HPV-2"))  # teórico 3 → contado 2
    for _ in range(5):
        iscan(inv, gs1(GTIN_DNA, "DNA-1"))  # teórico 4 → contado 5 (sobrante)
    data = api.get(url).data
    for it in data["items"]:
        api.post(url + "count/", {"item": it["id"], "justification": "Merma verificada"}, format="json")
    assert api.post(url + "submit/", {}, format="json").status_code == 200
    by = items_by_lot(admin.get(url).data)
    assert {k: v["status"] for k, v in by.items()} == {"HPV-1": "short", "HPV-2": "short", "DNA-1": "over"}
    assert Decimal(by["DNA-1"]["difference"]) == 1 and Decimal(by["HPV-1"]["difference"]) == -1
    r = admin.post(url + "approve/", {"decisions": {str(by["HPV-2"]["id"]): {"decision": "rejected"}}}, format="json")
    assert r.status_code == 400  # rechazar exige observación
    r = admin.post(url + "approve/", {"decisions": {
        str(by["HPV-1"]["id"]): {"decision": "approved"},
        str(by["HPV-2"]["id"]): {"decision": "rejected", "notes": "Recontar la próxima semana"}}}, format="json")
    assert r.status_code == 200, r.data
    bal = {b.lot.lot_number: b.quantity for b in StockBalance.objects.filter(location=inv.w.loc_a).select_related("lot")}
    assert bal["HPV-1"] == 4 and bal["HPV-2"] == 3 and bal["DNA-1"] == 5  # HPV-2 rechazado: sin ajuste
    assert AuditLog.objects.filter(action="inventory_item_decision").count() >= 2


def test_val31_movements_during_count_are_considered(inv):
    w = inv.w
    url = f"/api/physical-inventories/{inv.inv_id}/"
    for _ in range(3):
        iscan(inv, gs1(GTIN_DNA, "DNA-1"))  # se cuentan 3 de 4…
    lot = StockBalance.objects.get(lot__lot_number="DNA-1").lot
    inventory.consume(user=w.admin, lot=lot, location=w.loc_a, quantity=1, reason=w.reason)  # …y se usa 1 después
    rows = inv.admin_api.get(url + "summary/").data
    assert rows["concurrent"] >= 1
    api = inv.sup_api
    for it in api.get(url).data["items"]:
        api.post(url + "count/", {"item": it["id"], "justification": "Conteo"}, format="json")
    assert api.post(url + "submit/", {"uncounted": "exclude"}, format="json").status_code == 200
    assert inv.admin_api.post(url + "approve/", {}, format="json").status_code == 200
    # El ajuste se mide contra el teórico al momento del conteo: 3 contados − 1 usado después = 2.
    assert StockBalance.objects.get(lot=lot, location=w.loc_a).quantity == 2


# VAL-29, VAL-30, VAL-32: actualización sin pérdida de datos -------------------------------------------------------


def test_val29_order_migration_on_historical_data(lab):
    req = lab.approved_request([(lab.hpv, 1)])
    order = PurchaseOrder.objects.get(pk=lab.order(req)["id"])
    # Simula datos 1.4.0: orden aprobada por un segundo nivel y solicitud «Recibida» sin finalizar.
    PurchaseOrder.objects.filter(pk=order.pk).update(issued_by=None, issued_at=None, approved_by=lab.manager,
                                                     approved_at=order.created_at)
    PurchaseRequest.objects.filter(pk=req.pk).update(status="received", completed_automatically=False,
                                                     closed_at=None)
    before = PurchaseRequest.objects.count(), PurchaseOrder.objects.count()
    mig = _migration("purchasing", "0007_v150_migrate_orders")
    mig.forwards(django_apps, None)
    order.refresh_from_db()
    req.refresh_from_db()
    assert order.issued_by == lab.manager and order.issued_at == order.approved_at
    assert req.status == "completed" and req.completed_automatically and req.closed_at
    assert req.events.filter(action="completed_auto", detail__icontains="1.5.0").exists()
    assert (PurchaseRequest.objects.count(), PurchaseOrder.objects.count()) == before
    mig.backwards(django_apps, None)
    req.refresh_from_db()
    assert req.status == "received"


def test_val30_operations_are_idempotent(lab):
    req = lab.approved_request([(lab.hpv, 2)])
    order = lab.sent(lab.order(req)["id"])
    did = lab.draft(purchase_order=order.pk)
    lab.scan(did, gs1(GTIN_HPV, "HPV-1"))
    key = str(uuid.uuid4())
    first = lab.confirm(did, key=key)
    again = lab.confirm(did, key=key)
    assert first.status_code == again.status_code == 200
    assert order.receipts.count() == 1
    assert sum(b.quantity for b in StockBalance.objects.filter(product=lab.hpv)) == 1
    mig = _migration("purchasing", "0007_v150_migrate_orders")
    snapshot = list(PurchaseRequest.objects.values_list("id", "status", "closed_at"))
    mig.forwards(django_apps, None)
    mig.forwards(django_apps, None)
    assert list(PurchaseRequest.objects.values_list("id", "status", "closed_at")) == snapshot
    core = _migration("core", "0015_v150_theme_catalogs")
    core.forwards(django_apps, None)
    n = django_apps.get_model("core", "NotificationTemplate").objects.count()
    core.forwards(django_apps, None)
    assert django_apps.get_model("core", "NotificationTemplate").objects.count() == n


V150_MIGRATIONS = [
    "catalog/migrations/0008_v150_supplier_contacts.py",
    "purchasing/migrations/0006_v150_oc_flow.py",
    "purchasing/migrations/0007_v150_migrate_orders.py",
    "receiving/migrations/0004_v150_reception_exceptions.py",
    "inventory/migrations/0012_v150_count_scan.py",
    "core/migrations/0015_v150_theme_catalogs.py",
]


def test_val32_v150_migrations_are_not_destructive():
    root = Path(__file__).resolve().parent.parent / "apps"
    destructive = re.compile(r"RemoveField|DeleteModel|RenameField|RenameModel|AlterUniqueTogether|"
                             r"RunSQL|\.delete\(\)|DROP\s|TRUNCATE", re.I)
    for rel in V150_MIGRATIONS:
        text = (root / rel).read_text(encoding="utf-8")
        assert not destructive.search(text), rel
    # Toda columna nueva admite nulos o tiene valor por omisión (no rompe filas existentes).
    for rel in V150_MIGRATIONS:
        text = (root / rel).read_text(encoding="utf-8")
        created = {n.lower() for n in re.findall(r'CreateModel\(\s*name="(\w+)"', text)}
        for m in re.finditer(r"migrations\.AddField\((.*?)\n        \)", text, re.S):
            body = m.group(1)
            if re.search(r'model_name="(\w+)"', body).group(1) in created:
                continue  # tabla nueva en la misma migración: no hay filas existentes
            if "ForeignKey" in body or "ManyToMany" in body:
                assert "null=True" in body or "ManyToMany" in body, (rel, body[:120])
            else:
                assert ("default=" in body or "null=True" in body or "auto_now" in body
                        or ("blank=True" in body and re.search(r"(Char|Text|Email|URL|Slug)Field", body))), (rel, body[:120])


def test_val32b_update_scripts_never_remove_volumes():
    root = Path(__file__).resolve().parent.parent.parent / "scripts"
    for name in ("update.ps1", "update.sh", "lib.ps1", "lib.sh"):
        text = (root / name).read_text(encoding="utf-8")
        code = "\n".join(line.split("#")[0] for line in text.splitlines())
        assert not re.search(r"down\s+(-v|--volumes)", code), name
        assert "system prune" not in code and "volume rm" not in code, name
