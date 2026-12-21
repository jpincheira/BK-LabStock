from decimal import Decimal

import pytest

from apps.catalog.models import Supplier
from apps.core.exceptions import BusinessError, ConfirmationRequired
from apps.inventory import ops, services
from apps.inventory.models import Lot
from apps.purchasing import workflow
from apps.purchasing import services as purchasing
from apps.purchasing.models import PurchaseOrder, PurchaseRequest

from .conftest import days

pytestmark = pytest.mark.django_db


@pytest.fixture
def supplier(db):
    return Supplier.objects.create(legal_name="Proveedor Uno SpA", tax_id="76.111.111-1")


# ------------------------------------------------------------------ evaluación de lotes

def quarantined(w, number="Q1"):
    w.product.requires_quarantine = True
    w.product.save()
    return w.receive(number, 5)


def test_evaluation_flow_releases_lot(world):
    w = world
    old = w.receive("REF", 1)
    lot = quarantined(w)
    ev = ops.start_evaluation(user=w.operator, lot=lot, methodology="PCR en tiempo real", reference_lot=old)
    lot.refresh_from_db()
    assert ev.number.startswith("EV-") and lot.quality_status == "in_evaluation"
    with pytest.raises(BusinessError):  # una sola evaluación abierta por lote
        ops.start_evaluation(user=w.operator, lot=lot)
    with pytest.raises(BusinessError):  # incompleta
        ops.submit_evaluation(evaluation=ev, user=w.operator)
    ops.update_evaluation(evaluation=ev, user=w.operator, obtained_results="Ct 24,1 / 24,3",
                          acceptance_criteria="ΔCt ≤ 1 respecto del lote anterior", conclusion="Cumple")
    # Para evaluar se consume del lote aún no liberado con el motivo específico.
    services.consume(user=w.operator, lot=lot, location=w.loc_a, quantity=1, reason=w.reason_for("evaluacion_reactivo"))
    with pytest.raises(services.LotBlocked):
        services.consume(user=w.operator, lot=lot, location=w.loc_a, quantity=1, reason=w.reason)
    ops.submit_evaluation(evaluation=ev, user=w.operator)
    with pytest.raises(BusinessError):  # ya no se edita
        ops.update_evaluation(evaluation=ev, user=w.operator, conclusion="otra")
    ev = ops.review_evaluation(evaluation=ev, user=w.supervisor, approve=True)
    lot.refresh_from_db()
    assert ev.status == "approved" and ev.reviewed_by == w.supervisor and lot.quality_status == "approved"
    services.consume(user=w.operator, lot=lot, location=w.loc_a, quantity=1, reason=w.reason, confirm_fefo=False)


def test_evaluation_rejection_blocks_lot_and_api(world):
    w = world
    lot = quarantined(w)
    op, sup = w.client(w.operator), w.client(w.supervisor)
    r = op.post("/api/quality-evaluations/", {"lot": lot.id, "methodology": "ELISA"}, format="json")
    assert r.status_code == 201 and r.data["status"] == "draft"
    eid = r.data["id"]
    r = op.patch(f"/api/quality-evaluations/{eid}/", {"obtained_results": "Fuera de rango",
                 "acceptance_criteria": "CV < 10 %", "conclusion": "No cumple"}, format="json")
    assert r.status_code == 200
    assert op.post(f"/api/quality-evaluations/{eid}/submit/").data["status"] == "pending_review"
    assert op.post(f"/api/quality-evaluations/{eid}/reject/", {"notes": "x"}).status_code == 403
    assert sup.post(f"/api/quality-evaluations/{eid}/reject/").status_code == 400  # motivo obligatorio
    r = sup.post(f"/api/quality-evaluations/{eid}/reject/", {"notes": "CV 18 %"})
    assert r.status_code == 200 and r.data["status"] == "rejected"
    lot.refresh_from_db()
    assert lot.quality_status == "rejected"
    pdf = sup.get(f"/api/quality-evaluations/{eid}/pdf/")
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
    assert w.client(w.operator_b).get(f"/api/quality-evaluations/{eid}/").status_code == 404
    approved = w.receive("OK", 1, product=None)
    services.set_quality_status(lot=approved, status="approved", user=w.admin)
    assert op.post("/api/quality-evaluations/", {"lot": approved.id}, format="json").status_code == 400


# ------------------------------------------------------------------ compras

def test_suggestions_consider_stock_and_open_orders(world, supplier):
    w = world
    w.product.min_stock, w.product.max_stock = 4, 10
    w.product.save()
    w.receive("L1", 3)
    s = purchasing.suggestions()
    assert len(s) == 1 and s[0]["suggested_quantity"] == 7 and "stock mínimo" in s[0]["explanation"]
    order = purchasing.create_order(user=w.admin, supplier=supplier, items=[{"product": w.product, "quantity": 7}])
    assert purchasing.suggestions()[0]["planned"] == 7
    assert purchasing.suggestions()[0]["suggested_quantity"] == 7
    order = purchasing.transition_order(order=order, user=w.admin, action="issue")
    assert order.status == PurchaseOrder.Status.PENDING_APPROVAL
    assert purchasing.suggestions()[0]["on_order"] == 0
    order = purchasing.transition_order(order=order, user=w.admin, action="approve")
    assert purchasing.suggestions() == []  # ahora la orden está emitida
    purchasing.transition_order(order=order, user=w.admin, action="cancel")
    assert len(purchasing.suggestions()) == 1


def test_request_to_order_to_partial_and_full_receipt(world, supplier):
    w = world
    req_a = purchasing.create_request(user=w.operator, section=w.sec_a, items=[{"product": w.product, "quantity": 4}])
    req_b = purchasing.create_request(user=w.operator_b, section=w.sec_b, items=[{"product": w.product, "quantity": 2}])
    with pytest.raises(services.Forbidden):
        purchasing.create_request(user=w.operator, section=w.sec_b, items=[{"product": w.product, "quantity": 1}])
    with pytest.raises(BusinessError):  # solo solicitudes aprobadas pasan a una orden
        purchasing.create_order(user=w.admin, supplier=supplier, request_items=list(req_a.items.all()))
    assert req_a.status == req_b.status == "pending"  # se envían a aprobación con el flujo configurado
    for req in (req_a, req_b):
        workflow.approve(req=req, user=w.admin)
    order = purchasing.create_order(user=w.admin, supplier=supplier, currency="CLP",
                                    request_items=list(req_a.items.all()) + list(req_b.items.all()))
    item = order.items.get()
    assert item.quantity == 6 and item.unit_price == Decimal("1000") and order.total == 6000  # consolidada
    assert item.allocations.count() == 2  # trazabilidad individual de cada solicitud
    assert PurchaseRequest.objects.filter(status="in_purchasing").count() == 2  # orden en borrador
    with pytest.raises(BusinessError):  # un ítem de solicitud no se ordena dos veces
        purchasing.create_order(user=w.admin, supplier=supplier, request_items=list(req_a.items.all()))

    def receive(qty, lot, user=None, **kw):
        return services.register_receipt(user=user or w.admin, section=w.sec_a, purchase_order=order, items=[
            {"product": w.product, "location": w.loc_a, "lot_number": lot, "expiry_date": days(90), "quantity": qty}],
            **kw)

    with pytest.raises(BusinessError):  # borrador: aún no admite recepciones
        receive(1, "X")
    with pytest.raises(services.Forbidden):  # el operador no aprueba órdenes
        purchasing.transition_order(order=order, user=w.operator, action="approve")
    # 1.5.0: la orden generada desde solicitudes aprobadas se emite sin segunda aprobación
    for action in ("issue", "mark_sent"):
        order = purchasing.transition_order(order=order, user=w.admin, action=action)
    assert order.status == "sent" and order.issued_by == w.admin and order.sent_by == w.admin
    assert order.approved_by is None
    assert PurchaseRequest.objects.filter(status="ordered").count() == 2  # orden de compra emitida
    receipt, warnings = receive(4, "P1")
    order.refresh_from_db()
    assert order.status == "partially_received" and not warnings
    assert receipt.supplier == supplier and receipt.purchase_order_number == order.number
    assert receipt.items.get().order_item == item
    with pytest.raises(BusinessError):  # con recepciones ya no se cancela
        purchasing.transition_order(order=order, user=w.admin, action="cancel")
    with pytest.raises(ConfirmationRequired):  # 7 de 6: el exceso exige autorización y justificación
        receive(3, "P2")
    inv_admin = w.user("inv_admin", "inventory_admin", [w.sec_a])  # puede recibir, pero no aprobar compras
    with pytest.raises(ConfirmationRequired) as exc:
        receive(3, "P2", user=inv_admin, over_receipt_justification="Bonificación del proveedor")
    assert exc.value.extra["can_authorize"] is False
    assert Lot.objects.filter(lot_number="P2").count() == 0  # todo o nada
    receipt, warnings = receive(3, "P2", over_receipt_justification="Bonificación del proveedor")
    order.refresh_from_db()
    assert order.status == "received" and warnings and "Exceso autorizado" in warnings[0]
    # recepción completa: las solicitudes se finalizan automáticamente (1.5.0)
    assert set(PurchaseRequest.objects.values_list("status", flat=True)) == {"completed"}
    assert all(PurchaseRequest.objects.values_list("completed_automatically", flat=True))
    assert "Bonificación del proveedor" in receipt.notes
    with pytest.raises(BusinessError):  # orden cerrada
        receive(1, "P3")
    assert Lot.objects.filter(lot_number="P3").count() == 0


def test_receipt_against_order_rejects_foreign_products(world, supplier):
    from apps.catalog.models import Product

    w = world
    other = Product.objects.create(internal_code="P-009", name="Otro", unit=w.unit)
    order = purchasing.create_order(user=w.admin, supplier=supplier, items=[{"product": w.product, "quantity": 2}])
    for action in ("submit", "approve"):
        order = purchasing.transition_order(order=order, user=w.admin, action=action)
    with pytest.raises(BusinessError):
        services.register_receipt(user=w.admin, section=w.sec_a, purchase_order=order, items=[
            {"product": other, "location": w.loc_a, "lot_number": "Z", "expiry_date": days(9), "quantity": 1}])
    order.refresh_from_db()
    assert order.status == "approved" and not Lot.objects.exists()


def test_purchasing_api(world, supplier):
    w = world
    w.product.min_stock = 5
    w.product.save()
    op, sup, adm, aud = w.client(w.operator), w.client(w.supervisor), w.client(w.admin), w.client(w.auditor)
    assert op.get("/api/purchase-suggestions/").data[0]["internal_code"] == "P-001"
    r = op.post("/api/purchase-requests/", {"section": w.sec_a.id, "justification": "Bajo stock mínimo", "submit": True,
                                            "items": [{"product": w.product.id, "quantity": "10"}]}, format="json")
    assert r.status_code == 201 and r.data["number"].startswith("SC-") and r.data["status"] == "pending"
    rid, item = r.data["id"], r.data["items"][0]["id"]
    assert op.post(f"/api/purchase-requests/{rid}/approve/").status_code == 403
    assert sup.post(f"/api/purchase-requests/{rid}/approve/").data["status"] == "approved"
    assert sup.post("/api/purchase-orders/", {"supplier": supplier.id, "request_items": [item]}, format="json").status_code == 403
    r = adm.post("/api/purchase-orders/", {"supplier": supplier.id, "request_items": [item], "expected_date": str(days(-1))},
                 format="json")
    assert r.status_code == 201 and r.data["items"][0]["quantity"] == "10.000"
    oid = r.data["id"]
    assert sup.get(f"/api/purchase-requests/{rid}/").data["purchasing"][0]["order_number"] == r.data["number"]
    # 1.5.0: desde una solicitud aprobada la OC queda «Emitida» al generarla, sin segunda aprobación
    r = adm.get(f"/api/purchase-orders/{oid}/")
    assert r.data["status"] == "approved" and r.data["status_label"] == "Emitida" and r.data["is_late"] is True
    assert r.data["origin"] == "request" and r.data["issued_by_name"] == "admin"
    assert aud.post(f"/api/purchase-orders/{oid}/transition/", {"action": "mark_sent"}).status_code == 403
    assert [o["id"] for o in sup.get("/api/purchase-orders/receivable/").data] == [oid]
    body = {"section": w.sec_a.id, "purchase_order": oid, "items": [
        {"product": w.product.id, "location": w.loc_a.id, "lot_number": "PO-1", "expiry_date": str(days(50)), "quantity": "10"}]}
    r = sup.post("/api/receipts/", body, format="json")
    assert r.status_code == 201 and r.data["purchase_order"] == oid and r.data["supplier"] == supplier.id
    assert adm.get(f"/api/purchase-orders/{oid}/").data["status"] == "received"
    pdf = aud.get(f"/api/purchase-orders/{oid}/pdf/")
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
