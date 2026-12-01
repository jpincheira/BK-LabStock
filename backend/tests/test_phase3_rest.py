import datetime
from decimal import Decimal
from unittest import mock

import pytest
from django.utils import timezone

from apps.catalog.models import Category, ProductUnit, UnitOfMeasure
from apps.core.exceptions import BusinessError
from apps.core.models import Notification
from apps.inventory import ops, services
from apps.inventory.alerts import AlertDays, generate_alerts, unusual_consumption
from apps.inventory.models import CountSchedule, PhysicalInventory, StockBalance

pytestmark = pytest.mark.django_db


def qty(lot, location):
    return StockBalance.objects.filter(lot=lot, location=location).values_list("quantity", flat=True).first() or 0


def test_expiry_anticipation_product_category_section(world):
    w = world
    lot = w.receive("L45", 1, expiry=45)  # configuración global: 30 días → aún no alerta
    generate_alerts()
    assert not Notification.objects.filter(kind="expiring").exists()
    w.sec_a.expiry_alert_days = 60
    w.sec_a.save()
    days = AlertDays()
    assert days.for_product(w.product, w.sec_a.id) == 60
    parent = Category.objects.create(name="Biología molecular", expiry_alert_days=20)
    child = Category.objects.create(name="Kits PCR", parent=parent)
    w.product.category = child
    w.product.save()
    assert AlertDays().for_product(w.product, w.sec_a.id) == 20  # la categoría (heredada) prima sobre la sección
    w.product.expiry_alert_days = 90
    w.product.save()
    assert AlertDays().for_product(w.product, w.sec_a.id) == 90  # el producto prima sobre todo
    generate_alerts()
    assert Notification.objects.filter(kind="expiring", dedupe_key__startswith=f"expiring:{lot.pk}:").exists()
    c = w.client(w.admin)
    assert c.get("/api/stock/", {"state": "expiring"}).data["count"] == 1


def test_unusual_consumption_alert(world):
    w = world
    lot = w.receive("U1", 200)
    now = timezone.now()
    for week in range(2, 12):  # historial: 2 unidades por semana
        with mock.patch("django.utils.timezone.now", return_value=now - datetime.timedelta(weeks=week)):
            services.consume(user=w.operator, lot=lot, location=w.loc_a, quantity=2, reason=w.reason)
    services.consume(user=w.operator, lot=lot, location=w.loc_a, quantity=3, reason=w.reason)
    assert unusual_consumption(timezone.localdate()) == []  # 3 no es inusual
    services.consume(user=w.operator, lot=lot, location=w.loc_a, quantity=9, reason=w.reason)
    found = unusual_consumption(timezone.localdate())
    assert len(found) == 1 and found[0][3] == 12
    generate_alerts()
    assert Notification.objects.filter(kind="unusual_consumption", section=w.sec_a).exists()


def test_unit_conversion_in_receipt_and_consumption(world):
    w = world
    box = UnitOfMeasure.objects.create(code="caja10", name="Caja x10")
    c = w.client(w.admin)
    r = c.patch(f"/api/products/{w.product.id}/", {"conversions": [{"unit": box.id, "factor": "10"}]}, format="json")
    assert r.status_code == 200, r.data
    assert r.data["conversions"][0]["unit_name"] == "Caja x10"
    r = c.post("/api/receipts/", {"section": w.sec_a.id, "items": [
        {"product": w.product.id, "location": w.loc_a.id, "lot_number": "CJ1", "expiry_date": "2030-01-01",
         "quantity": "2", "unit": box.id, "unit_price": "50000"}]}, format="json")
    assert r.status_code == 201, r.data
    lot = w.product.lots.get(lot_number="CJ1")
    assert qty(lot, w.loc_a) == 20 and lot.unit_price == Decimal("5000.00")
    r = w.client(w.operator).post("/api/consume/", {"lot": lot.id, "location": w.loc_a.id, "quantity": "1",
                                                   "unit": box.id, "reason": w.reason.id}, format="json")
    assert r.status_code in (200, 201), r.data
    assert qty(lot, w.loc_a) == 10
    other = UnitOfMeasure.objects.create(code="x", name="Otra")
    r = w.client(w.operator).post("/api/consume/", {"lot": lot.id, "location": w.loc_a.id, "quantity": "1",
                                                   "unit": other.id, "reason": w.reason.id}, format="json")
    assert r.status_code == 400
    # Quitar la conversión
    c.patch(f"/api/products/{w.product.id}/", {"conversions": []}, format="json")
    assert not ProductUnit.objects.exists()


def test_return_in_transit_transfer(world):
    w = world
    lot = w.receive("RT", 10)
    t = ops.request_transfer(user=w.operator, origin_section=w.sec_a, dest_section=w.sec_b,
                             items=[{"lot": lot, "origin_location": w.loc_a, "quantity": 4}])
    ops.approve_transfer(transfer=t, user=w.supervisor)
    ops.dispatch_transfer(transfer=t, user=w.supervisor)
    assert qty(lot, w.loc_a) == 6
    with pytest.raises(BusinessError):
        ops.return_transfer(transfer=t, user=w.supervisor, notes="")
    r = w.client(w.supervisor).post(f"/api/transfers/{t.id}/return/", {"notes": "Llegó sin cadena de frío"}, format="json")
    assert r.status_code == 200, r.data
    assert r.data["status"] == "returned" and qty(lot, w.loc_a) == 10 and qty(lot, w.loc_b) == 0
    with pytest.raises(BusinessError):
        ops.receive_transfer(transfer=t, user=w.admin)


def test_count_schedule_creates_inventory_once(world):
    w = world
    w.receive("C1", 5)
    c = w.client(w.supervisor)
    today = timezone.localdate()
    r = c.post("/api/count-schedules/", {"name": "Refrigerador 1 mensual", "section": w.sec_a.id,
                                         "location": w.loc_a.id, "interval_days": 30, "next_date": str(today)},
               format="json")
    assert r.status_code == 201, r.data
    assert w.client(w.operator).post("/api/count-schedules/", {}, format="json").status_code == 403
    bad = c.post("/api/count-schedules/", {"name": "x", "section": w.sec_a.id, "location": w.loc_b.id,
                                           "next_date": str(today)}, format="json")
    assert bad.status_code == 400
    created = ops.run_count_schedules(today)
    assert len(created) == 1 and created[0].items.count() == 1
    sched = CountSchedule.objects.get()
    assert sched.next_date == today + datetime.timedelta(days=30)
    assert Notification.objects.filter(kind="count_due", user=w.operator).exists()
    # Si el conteo anterior sigue abierto, no se crea otro
    assert ops.run_count_schedules(today + datetime.timedelta(days=31)) == []
    assert PhysicalInventory.objects.count() == 1


def test_label_templates(world):
    w = world
    lot = w.receive("LB", 2)
    c = w.client(w.admin)
    r = c.post("/api/label-templates/", {"name": "Tubo pequeño", "kind": "lot", "width_mm": 30, "height_mm": 15,
                                         "show_barcode": False, "fields": ["lot_number", "expiry", "quality"],
                                         "is_default": True, "header": "BK Lab"}, format="json")
    assert r.status_code == 201, r.data
    bad = c.post("/api/label-templates/", {"name": "x", "kind": "lot", "fields": ["section"]}, format="json")
    assert bad.status_code == 400
    assert w.client(w.operator).post("/api/label-templates/", {"name": "y"}, format="json").status_code == 403
    pdf = c.get("/api/labels/", {"lots": lot.id})
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
    assert b"/MediaBox [ 0 0 85.03937 42.51969 ]" in pdf.content  # 30 × 15 mm de la plantilla predeterminada
    from apps.inventory import labels
    data = labels.lot_label_data(lot, ["lot_number", "quality", "internal_code"])
    assert data["lines"] == ["Lote: LB", lot.get_quality_status_display(), "Cód.: P-001"]
    assert c.get("/api/label-templates/fields/").data["location"][0]["value"] == "section"
