from decimal import Decimal

import pytest
from django.db.models import Sum

from apps.core.exceptions import BusinessError, ConfirmationRequired
from apps.core.models import Notification
from apps.inventory import ops, services
from apps.inventory.alerts import generate_alerts
from apps.inventory.models import OpenedReagent, StockBalance, StockMovement

from .conftest import days

pytestmark = pytest.mark.django_db


def qty(lot, location):
    return StockBalance.objects.filter(lot=lot, location=location).values_list("quantity", flat=True).first() or 0


# ------------------------------------------------------------------ transferencias

def transfer(w, lot, q=3, dest=None, user=None):
    return ops.request_transfer(user=user or w.operator, origin_section=w.sec_a, dest_section=w.sec_b, items=[
        {"lot": lot, "origin_location": w.loc_a, "dest_location": dest, "quantity": q}])


def test_transfer_full_flow_never_duplicates_stock(world):
    w = world
    lot = w.receive("T1", 10)
    t = transfer(w, lot, 4)
    assert t.number.startswith("TRF-") and qty(lot, w.loc_a) == 10  # solicitar no mueve stock
    with pytest.raises(BusinessError):  # no se despacha sin aprobación
        ops.dispatch_transfer(transfer=t, user=w.supervisor)
    ops.approve_transfer(transfer=t, user=w.supervisor)
    ops.dispatch_transfer(transfer=t, user=w.supervisor)
    assert qty(lot, w.loc_a) == 6 and qty(lot, w.loc_b) == 0  # en tránsito: en ninguna ubicación
    with pytest.raises(BusinessError):  # no se despacha dos veces
        ops.dispatch_transfer(transfer=t, user=w.supervisor)
    with pytest.raises(services.Forbidden):  # el origen no puede recibir en destino
        ops.receive_transfer(transfer=t, user=w.supervisor, destinations={t.items.get().pk: w.loc_b})
    with pytest.raises(BusinessError):  # falta ubicación de destino
        ops.receive_transfer(transfer=t, user=w.admin)
    ops.receive_transfer(transfer=t, user=w.admin, destinations={t.items.get().pk: w.loc_b})
    assert qty(lot, w.loc_a) == 6 and qty(lot, w.loc_b) == 4
    assert StockBalance.objects.filter(lot=lot).aggregate(t=Sum("quantity"))["t"] == 10
    assert list(StockMovement.objects.filter(transfer_item__transfer=t).order_by("id").values_list("type", "quantity")) \
        == [("TRO", Decimal("-4")), ("TRI", Decimal("4"))]
    with pytest.raises(BusinessError):  # una transferencia recibida no se recibe otra vez
        ops.receive_transfer(transfer=t, user=w.admin)


def test_transfer_validations_and_closing(world):
    w = world
    lot = w.receive("T1", 2)
    with pytest.raises(services.InsufficientStock):
        transfer(w, lot, 5)
    with pytest.raises(BusinessError):  # destino de otra sección
        transfer(w, lot, 1, dest=w.loc_a2)
    with pytest.raises(services.Forbidden):  # sin acceso a origen ni destino
        other = w.user("ajeno", "operator", [])
        transfer(w, lot, 1, user=other)
    t = transfer(w, lot, 2)
    with pytest.raises(BusinessError):  # rechazo requiere motivo
        ops.close_transfer(transfer=t, user=w.supervisor, status="rejected")
    ops.close_transfer(transfer=t, user=w.supervisor, status="rejected", notes="Sin stock de respaldo")
    with pytest.raises(BusinessError):
        ops.approve_transfer(transfer=t, user=w.supervisor)
    t2 = transfer(w, lot, 2)
    ops.approve_transfer(transfer=t2, user=w.supervisor)
    services.consume(user=w.operator, lot=lot, location=w.loc_a, quantity=1, reason=w.reason)
    with pytest.raises(services.InsufficientStock):  # el stock cambió entre la solicitud y el despacho
        ops.dispatch_transfer(transfer=t2, user=w.supervisor)
    assert qty(lot, w.loc_a) == 1 and t2.__class__.objects.get(pk=t2.pk).status == "approved"
    ops.close_transfer(transfer=t2, user=w.operator, status="cancelled")
    mv = StockMovement.objects.filter(type="OUT").first()
    assert mv is not None


def test_transfer_movements_cannot_be_reversed(world):
    w = world
    lot = w.receive("T1", 5)
    t = transfer(w, lot, 2, dest=w.loc_b)
    ops.approve_transfer(transfer=t, user=w.supervisor)
    ops.dispatch_transfer(transfer=t, user=w.supervisor)
    with pytest.raises(BusinessError):
        services.reverse_movement(movement=StockMovement.objects.get(type="TRO"), user=w.admin, justification="x")


def test_transfer_api_permissions_and_scope(world):
    w = world
    lot = w.receive("T1", 5)
    op, sup, op_b, adm = w.client(w.operator), w.client(w.supervisor), w.client(w.operator_b), w.client(w.admin)
    body = {"origin_section": w.sec_a.id, "dest_section": w.sec_b.id,
            "items": [{"lot": lot.id, "origin_location": w.loc_a.id, "quantity": "2"}]}
    r = op.post("/api/transfers/", body, format="json")
    assert r.status_code == 201 and r.data["status"] == "requested"
    tid, item = r.data["id"], r.data["items"][0]["id"]
    assert op.post(f"/api/transfers/{tid}/approve/").status_code == 403
    assert op_b.get("/api/transfers/").data["count"] == 1  # la sección destino también la ve
    assert sup.post(f"/api/transfers/{tid}/approve/").data["status"] == "approved"
    assert sup.post(f"/api/transfers/{tid}/dispatch/").data["status"] == "in_transit"
    r = adm.post(f"/api/transfers/{tid}/receive/", {"destinations": {str(item): w.loc_b.id}}, format="json")
    assert r.status_code == 200 and r.data["status"] == "received" and r.data["items"][0]["dest_code"] == "MIC-R1"


# ------------------------------------------------------------------ inventario físico

def test_physical_inventory_adjusts_and_respects_concurrent_movements(world):
    w = world
    a = w.receive("A", 10)
    b = w.receive("B", 5, location=w.loc_a2)
    c = w.receive("C", 3)
    inv = ops.start_inventory(user=w.operator, section=w.sec_a)
    items = {i.lot.lot_number: i for i in inv.items.select_related("lot")}
    assert len(items) == 3 and items["A"].expected_quantity == 10
    with pytest.raises(BusinessError):  # no se envía con ítems sin contar
        ops.submit_inventory(inventory=inv, user=w.operator)
    ops.record_count(item=items["A"], user=w.operator, quantity=8)       # faltan 2
    ops.record_count(item=items["B"], user=w.operator, quantity=5)       # sin diferencia
    ops.record_count(item=items["C"], user=w.operator, quantity=1)
    ops.record_count(item=items["C"], user=w.supervisor, recount=4)      # el segundo conteo prevalece: sobra 1
    with pytest.raises(BusinessError):  # diferencias sin justificar
        ops.submit_inventory(inventory=inv, user=w.operator)
    ops.record_count(item=items["A"], user=w.operator, justification="Dos kits dañados sin registrar")
    ops.record_count(item=items["C"], user=w.operator, justification="Kit no ingresado")
    # Consumo registrado mientras el conteo está en curso: no debe generar una diferencia artificial.
    services.consume(user=w.operator, lot=a, location=w.loc_a, quantity=3, reason=w.reason)
    ops.submit_inventory(inventory=inv, user=w.operator)
    with pytest.raises(BusinessError):  # ya no admite conteos
        ops.record_count(item=items["B"], user=w.operator, quantity=1)
    inv, adjusted = ops.approve_inventory(inventory=inv, user=w.supervisor)
    assert adjusted == 2 and inv.status == "approved"
    assert qty(a, w.loc_a) == 5       # 10 − 3 consumidos − 2 de ajuste
    assert qty(b, w.loc_a2) == 5 and qty(c, w.loc_a) == 4
    adj = StockMovement.objects.filter(type="ADJ").order_by("quantity")
    assert [m.quantity for m in adj] == [-2, 1] and adj[0].authorized_by == w.supervisor
    assert adj[0].justification == "Dos kits dañados sin registrar"
    with pytest.raises(BusinessError):  # no se aprueba dos veces
        ops.approve_inventory(inventory=inv, user=w.supervisor)


def test_inventory_adjustment_cannot_make_stock_negative(world):
    w = world
    a = w.receive("A", 4)
    inv = ops.start_inventory(user=w.operator, section=w.sec_a)
    item = inv.items.get()
    ops.record_count(item=item, user=w.operator, quantity=1, justification="Faltante")
    services.consume(user=w.operator, lot=a, location=w.loc_a, quantity=3, reason=w.reason)
    ops.submit_inventory(inventory=inv, user=w.operator)
    with pytest.raises(BusinessError):
        ops.approve_inventory(inventory=inv, user=w.supervisor)
    assert qty(a, w.loc_a) == 1 and not StockMovement.objects.filter(type="ADJ").exists()


def test_blind_count_hides_expected_stock_and_found_items_can_be_added(world):
    w = world
    w.receive("A", 10)
    other = w.receive("FOUND", 1, location=w.loc_a2)
    op, sup = w.client(w.operator), w.client(w.supervisor)
    r = op.post("/api/physical-inventories/", {"section": w.sec_a.id, "location": w.loc_a.id}, format="json")
    assert r.status_code == 201 and r.data["expected_hidden"] and len(r.data["items"]) == 1
    assert "expected_quantity" not in r.data["items"][0]
    inv_id = r.data["id"]
    assert "expected_quantity" in sup.get(f"/api/physical-inventories/{inv_id}/").data["items"][0]
    r = op.post(f"/api/physical-inventories/{inv_id}/add-item/", {"lot": other.id, "location": w.loc_a.id})
    assert r.status_code == 200 and len(r.data["items"]) == 2
    for item in r.data["items"]:
        found = item["lot_number"] == "FOUND"
        r2 = op.post(f"/api/physical-inventories/{inv_id}/count/", {
            "item": item["id"], "quantity": "1" if found else "10",
            "justification": "Encontrado en ubicación equivocada" if found else ""}, format="json")
        assert r2.status_code == 200
    assert op.post(f"/api/physical-inventories/{inv_id}/submit/").data["status"] == "pending_approval"
    assert op.post(f"/api/physical-inventories/{inv_id}/approve/").status_code == 403
    r = sup.post(f"/api/physical-inventories/{inv_id}/approve/")
    assert r.status_code == 200 and r.data["status"] == "approved"
    assert qty(other, w.loc_a) == 1
    assert w.client(w.operator_b).get(f"/api/physical-inventories/{inv_id}/").status_code == 404


# ------------------------------------------------------------------ reactivos abiertos

def test_opened_reagent_partial_use(world):
    w = world
    w.product.tests_per_kit = 100
    w.product.save()
    lot = w.receive("K1", 2, expiry=200)
    opened = ops.open_reagent(user=w.operator, lot=lot, location=w.loc_a, reason=w.reason)
    assert qty(lot, w.loc_a) == 1 and opened.code.startswith("AB-")
    assert (opened.initial_amount, opened.amount_unit) == (100, "determinaciones")
    assert opened.effective_expiry == days(30)  # apertura + 30 días < vencimiento original
    u = ops.use_opened_reagent(opened=opened, user=w.operator, amount=24)
    assert u.remaining_after == 76
    with pytest.raises(services.InsufficientStock):
        ops.use_opened_reagent(opened=opened, user=w.operator, amount=77)
    with pytest.raises(services.Forbidden):
        ops.use_opened_reagent(opened=opened, user=w.operator_b, amount=1)
    ops.use_opened_reagent(opened=opened, user=w.operator, amount=76)
    opened.refresh_from_db()
    assert opened.status == "finished" and opened.remaining_amount == 0
    with pytest.raises(BusinessError):
        ops.use_opened_reagent(opened=opened, user=w.operator, amount=1)
    with pytest.raises(BusinessError):  # el egreso de apertura no se revierte
        services.reverse_movement(movement=opened.movement, user=w.admin, justification="x")


def test_opened_reagent_expiry_and_blocks(world):
    w = world
    lot = w.receive("K1", 3, expiry=200)
    with pytest.raises(BusinessError):  # sin determinaciones por kit hay que indicar la cantidad
        ops.open_reagent(user=w.operator, lot=lot, location=w.loc_a, reason=w.reason)
    old = ops.open_reagent(user=w.operator, lot=lot, location=w.loc_a, reason=w.reason, initial_amount=50,
                           amount_unit="mL", opened_at=days(-31))
    assert old.is_expired
    with pytest.raises(services.LotBlocked):
        ops.use_opened_reagent(opened=old, user=w.operator, amount=1)
    with pytest.raises(BusinessError):  # descarte requiere motivo
        ops.close_opened_reagent(opened=old, user=w.operator, status="discarded")
    ops.close_opened_reagent(opened=old, user=w.operator, status="discarded", notes="Vencido tras apertura")
    fresh = ops.open_reagent(user=w.operator, lot=lot, location=w.loc_a, reason=w.reason, initial_amount=50,
                             amount_unit="mL")
    services.set_quality_status(lot=lot, status="withdrawn", user=w.admin)
    with pytest.raises(services.LotBlocked):
        ops.use_opened_reagent(opened=fresh, user=w.operator, amount=1)
    assert qty(lot, w.loc_a) == 1


def test_opening_respects_fefo_and_api(world):
    w = world
    w.receive("SOON", 1, expiry=20)
    later = w.receive("LATER", 1, expiry=300)
    with pytest.raises(ConfirmationRequired):
        ops.open_reagent(user=w.operator, lot=later, location=w.loc_a, reason=w.reason, initial_amount=10,
                         amount_unit="mL")
    assert not OpenedReagent.objects.exists() and qty(later, w.loc_a) == 1
    soon = later.product.lots.get(lot_number="SOON")
    op = w.client(w.operator)
    r = op.post("/api/opened-reagents/", {"lot": soon.id, "location": w.loc_a.id, "reason": w.reason.id,
                                          "initial_amount": "10", "amount_unit": "mL"}, format="json")
    assert r.status_code == 201 and r.data["remaining_amount"] == "10.000"
    r = op.post(f"/api/opened-reagents/{r.data['id']}/use/", {"amount": "2.5"}, format="json")
    assert r.data["remaining_amount"] == "7.500" and len(r.data["usages"]) == 1
    assert w.client(w.auditor).post(f"/api/opened-reagents/{r.data['id']}/use/", {"amount": "1"}).status_code == 403


# ------------------------------------------------------------------ alertas

def test_alerts_are_generated_once_and_scoped(world):
    w = world
    w.receive("SOON", 1, expiry=5)                          # por vencer y bajo el mínimo (2)
    w.receive("OLD", 1, expiry=-2, location=w.loc_a2)       # vencido
    w.receive("B-OLD", 1, expiry=-2, location=w.loc_b)      # vencido en otra sección
    created = generate_alerts()
    assert created > 0 and generate_alerts() == 0           # idempotente
    sup = Notification.objects.filter(user=w.supervisor)
    kinds = sorted(sup.values_list("kind", flat=True))
    assert kinds == ["expired", "expiring", "low_stock"]  # queda una sola unidad utilizable
    assert not Notification.objects.filter(user=w.operator).exists()  # el operador no recibe alertas
    assert Notification.objects.filter(user=w.admin, kind="expired").count() == 2
    services.consume(user=w.supervisor, lot=w.product.lots.get(lot_number="OLD"), location=w.loc_a2, quantity=1,
                     reason=w.reason_for("vencimiento"))
    services.consume(user=w.admin, lot=w.product.lots.get(lot_number="B-OLD"), location=w.loc_b, quantity=1,
                     reason=w.reason_for("vencimiento"))
    assert generate_alerts() == 0  # la alerta ya llegó antes de dar de baja los vencidos
    assert Notification.objects.filter(user=w.supervisor, kind="low_stock").count() == 1

    c = w.client(w.supervisor)
    assert c.get("/api/notifications/unread-count/").data["count"] == 3
    first = c.get("/api/notifications/").data["results"][0]
    assert c.post(f"/api/notifications/{first['id']}/read/").data["read_at"]
    assert c.post("/api/notifications/read-all/").status_code == 204
    assert c.get("/api/notifications/unread-count/").data["count"] == 0
    assert w.client(w.operator).get(f"/api/notifications/{first['id']}/").status_code == 404


def test_section_responsible_receives_alerts_without_permission(world):
    w = world
    w.sec_a.responsibles.add(w.operator)
    w.receive("OLD", 1, expiry=-2)
    generate_alerts()
    assert Notification.objects.filter(user=w.operator, kind="expired").count() == 1


# ------------------------------------------------------------------ etiquetas

def test_labels_pdf(world):
    w = world
    a = w.receive("A", 1)
    b = w.receive("B", 1, location=w.loc_b)
    op = w.client(w.operator)
    r = op.get(f"/api/labels/?lots={a.id},{b.id}&copies=2")
    assert r.status_code == 200 and r["Content-Type"] == "application/pdf" and r.content.startswith(b"%PDF")
    assert b"/Count 2" in r.content  # el lote de la otra sección no se incluye
    sheet = op.get(f"/api/labels/?lots={a.id}&locations={w.loc_a.id}&sheet=1&width=70&height=35")
    assert sheet.status_code == 200 and b"/Count 1" in sheet.content
    assert op.get(f"/api/labels/?lots={b.id}").status_code == 400
    assert op.get(f"/api/labels/?lots={a.id}&width=5").status_code == 400
