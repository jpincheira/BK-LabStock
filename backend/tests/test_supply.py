"""Circuito de abastecimiento y alertas. Todas las cantidades son ficticias."""
import datetime as dt
import uuid
from decimal import Decimal as D
from unittest.mock import patch

import pytest
from django.utils import timezone

from apps.catalog.models import ProductSupplier, Supplier
from apps.core.exceptions import BusinessError
from apps.core.models import Notification, OptionItem, OutgoingEmail, SystemSetting
from apps.inventory import services, supply, supply_messages
from apps.inventory.models import StockBalance, SupplyOrder, SupplyParcel, SupplyPlan, SupplyPolicy
from apps.inventory.planning import planning, project
from apps.organization.services import sync_unit
from apps.purchasing.models import PurchaseOrder, PurchaseOrderItem
from apps.purchasing.services import suggestions
from apps.samples.models import StorageEquipment

URL = "/api/supply/"


def place(code, role, section=None):
    unit = StorageEquipment.objects.create(code=code, name=code, supply_role=role, purpose="reagents",
        usage_mode="exclusive" if section else "general")
    if section:
        unit.sections.add(section)
    return sync_unit(unit)


@pytest.fixture
def lab(world):
    w = world
    w.central = place("CENTRAL", "central")
    w.local = place("LOCAL", "satellite", w.sec_a)
    w.client_admin = w.client(w.admin)
    w.cfg = dict(product=w.product.id, section=w.sec_a.id, source=w.central.id, destination=w.local.id,
                 minimum=3, target=6, automatic=True, enabled=True)
    def receive(loc, qty, lot="L1", days=150):
        receipt, _ = services.register_receipt(user=w.admin, section=w.sec_a, items=[{
            "product": w.product, "quantity": qty, "lot_number": lot, "location": loc,
            "expiry_date": timezone.localdate() + dt.timedelta(days=days)}])
        return receipt.items.first().lot
    w.add = receive
    w.lot = receive(w.central, 30)
    receive(w.local, 3)
    result = w.client_admin.put(URL, w.cfg, format="json")
    assert result.status_code == 200, result.data
    w.policy = SupplyPolicy.objects.get()
    w.use = lambda: services.consume(user=w.operator, lot=w.lot, location=w.local, reason=w.reason,
                                      quantity=1, consumer_section=w.sec_a, confirm_fefo=False)
    return w


def post(w, action, **kwargs):
    return w.client_admin.post(URL, {"action": action, "policy_id": w.policy.pk,
        "order_id": SupplyOrder.objects.first().pk, "key": str(uuid.uuid4()), **kwargs}, format="json")


def test_supply_cycle(lab):
    w = lab
    assert not SupplyOrder.objects.exists()
    w.use()
    assert SupplyOrder.objects.get().requested == 4
    w.use()
    assert SupplyOrder.objects.get().requested == 5
    assert w.client(w.operator_b).get(URL).data == []
    row = w.client_admin.get(URL).data[0]
    assert row["central"] == 30 and row["pending"] == 5
    bal = row["lots"][0]["id"]
    assert post(w, "prepare", balance_id=bal, code="otro", quantity=2).status_code == 400
    k = str(uuid.uuid4())
    for _ in range(2):
        assert post(w, "prepare", balance_id=bal, quantity=2, code=w.lot.internal_code, key=k).status_code == 200
    parcel = SupplyParcel.objects.get()
    assert w.client_admin.get(URL).data[0]["central"] == 28
    with pytest.raises(BusinessError):
        services.consume(user=w.admin, lot=w.lot, location=w.central, quantity=29, reason=w.reason,
                         consumer_section=w.sec_a)
    assert post(w, "dispatch", parcel_id=parcel.pk).status_code == 200
    assert post(w, "dispatch", parcel_id=parcel.pk).status_code == 400
    assert planning()[0]["transit"] == 2 and planning()[0]["total"] == 31
    assert post(w, "receive", parcel_id=parcel.pk, quantity=3).status_code == 400
    for _ in range(2):
        assert post(w, "receive", parcel_id=parcel.pk, quantity=1).status_code == 200
    assert w.client_admin.get(URL).data[0]["pending"] == 3
    post(w, "prepare", balance_id=bal, quantity=3)
    second = SupplyParcel.objects.last()
    post(w, "dispatch", parcel_id=second.pk)
    post(w, "receive", parcel_id=second.pk, quantity=3)
    assert SupplyOrder.objects.get().state == "done"
    assert w.client_admin.get(URL).data == []
    assert StockBalance.objects.get(location=w.local).quantity == 6
    assert StockBalance.objects.get(location=w.central).quantity == 25
    assert planning()[0]["events"] == 2
    assert len(w.client_admin.get(URL, {"id": row["order_id"]}).data["events"]) >= 8


def test_scan_fefo_and_manual_return(lab):
    w = lab
    other = w.add(w.central, 1, "L2", 20)
    assert len(services.resolve_scan(w.product.internal_code, w.operator, w.sec_a)["candidates"]) == 1
    w.use()
    first = w.client_admin.get(URL).data[0]["lots"][0]
    assert first["lot"] == other.lot_number
    post(w, "prepare", balance_id=first["id"], quantity=1)
    parcel = SupplyParcel.objects.get()
    post(w, "dispatch", parcel_id=parcel.pk)
    assert post(w, "return", quantity=1, parcel_id=parcel.pk, notes="Diferencia").status_code == 200
    assert StockBalance.objects.get(lot=other).quantity == 1
    assert w.client_admin.get(URL).data[0]["pending"] == 4
    assert post(w, "cancel", notes="Conteo").status_code == 200
    w.policy.refresh_from_db()
    assert not w.policy.automatic
    assert post(w, "request", quantity=2).status_code == 200


def test_scope(lab):
    w = lab
    w.use()
    op = w.client(w.operator)
    assert op.put(URL, w.cfg, format="json").status_code == 403
    assert op.get(URL + "planning/").status_code == 403
    assert op.get(URL + "preferences/").status_code == 403
    assert op.post(URL, {"action": "dispatch", "key": str(uuid.uuid4()), "policy_id": w.policy.pk},
                   format="json").status_code == 403
    with pytest.raises(BusinessError):
        services.consume(user=w.operator, lot=w.lot, location=w.central, quantity=1, reason=w.reason,
                         consumer_section=w.sec_a)
    with pytest.raises(BusinessError, match="central"):
        services.register_receipt(user=w.admin, section=w.sec_a, reason=OptionItem.objects.get(
                option_list__code="motivos_ingreso", code="compra"),
            items=[{"product": w.product, "quantity": 2, "location": w.local, "lot_number": "C1"}])


@pytest.mark.parametrize("stock,orders,state,slack", [
    (41, [], "normal", 5), (40, [], "yellow", 5), (30, [], "yellow", 0), (29, [], "red", -1),
    (24, [(5, 50)], "ordered", 22), (24, [(14, 50)], "red", -3),
    (24, [(5, 4)], "red", -1), (24, [(5, 8)], "yellow", 1)])
def test_thresholds(stock, orders, state, slack):
    result = project(D(stock), D(2), 15, 5, orders)
    assert (result["state"], result["slack"]) == (state, slack)
    assert result["critical"] == 30 and result["yellow"] == 40


def test_auto_plan_and_pending_orders(lab):
    w = lab
    supplier = Supplier.objects.create(legal_name="Proveedor", lead_time_days=15)
    ProductSupplier.objects.create(product=w.product, supplier=supplier, is_preferred=True)
    endpoint = URL + "planning/"
    assert w.client_admin.put(endpoint, {"product": w.product.pk, "mode": "auto"}, format="json").status_code == 200
    assert not w.client_admin.get(endpoint).data[0]["ready"]
    w.use()
    w.use()
    plan = SupplyPlan.objects.get()
    plan.min_days = plan.min_events = 1
    plan.save()
    row = planning()[0]
    assert row["rate"] == 2 and row["state"] == "yellow" and row["total"] == 31
    assert suggestions()[0]["threshold"] == 40
    order = PurchaseOrder.objects.create(supplier=supplier, created_by=w.admin, status="draft",
        expected_date=timezone.localdate() + dt.timedelta(days=5))
    PurchaseOrderItem.objects.create(order=order, product=w.product, quantity=50)
    assert planning()[0]["state"] == "yellow"
    order.status = PurchaseOrder.Status.SENT
    order.save()
    assert planning()[0]["state"] == "ordered"
    assert not suggestions()
    order.expected_date = timezone.localdate() + dt.timedelta(days=25)
    order.save()
    assert planning()[0]["state"] == "yellow" and not suggestions()
    data = w.client_admin.get(endpoint).json()[0]
    data["mode"] = "suggest"
    saved = w.client_admin.put(endpoint, data, format="json")
    assert not saved.data["predictive"]
    saved = w.client_admin.put(endpoint, {**data, "accept": True}, format="json")
    assert saved.data["predictive"] and saved.data["accepted_min"] == 40


def test_daily_consolidation(lab):
    w = lab
    w.use()
    cfg = supply_messages.preferences()
    cfg.update(enabled=True, time="17:30", days=list(range(7)))
    url = URL + "preferences/"
    assert w.client_admin.put(url, cfg, format="json").status_code == 200
    today = timezone.localtime().replace(hour=17, minute=30)
    with patch("apps.core.mailer.is_enabled", return_value=True):
        assert supply_messages.tick(today - dt.timedelta(minutes=1)) == 0
        assert supply_messages.tick(today) == 1
        assert supply_messages.tick(today + dt.timedelta(minutes=1)) == 0
    assert Notification.objects.filter(kind="supply_digest").count() == 1
    assert "REP-" in OutgoingEmail.objects.get().body
    cfg["events"]["pending"]["frequency"] = "off"
    SystemSetting.put(supply_messages.KEY, cfg)
    assert supply_messages.tick(today + dt.timedelta(days=1)) == 0


def test_reversal_before_preparation(lab):
    w = lab
    move = w.use()
    assert SupplyOrder.objects.get().state == "open"
    services.reverse_movement(movement=move, user=w.admin, justification="Lectura incorrecta")
    assert SupplyOrder.objects.get().state == "done"
    assert planning()[0]["events"] == 0
    assert w.client_admin.get(URL).data == []


def test_configured_channels_and_weekly(lab):
    w = lab
    w.use()
    cfg = supply_messages.preferences()
    now = timezone.localtime().replace(hour=23, minute=59, second=59, microsecond=999999)
    cfg.update(days=list(range(7)), weekly=now.weekday())
    cfg["events"]["pending"].update(users=[w.admin.pk], email=False)
    cfg["events"]["prepare"].update(frequency="weekly", users=[w.admin.pk], email=False)
    SystemSetting.put(supply_messages.KEY, cfg)
    first = w.client_admin.get(URL).data[0]["lots"][0]
    post(w, "prepare", balance_id=first["id"], quantity=1)
    with patch("apps.core.mailer.is_enabled", return_value=True):
        assert supply_messages.tick(now) == 1
        assert supply_messages.tick(now) == 0
        assert not OutgoingEmail.objects.exists()
    digest = Notification.objects.get(kind="supply_digest")
    assert "Pendiente de preparar" in digest.body and "Preparación" in digest.body
    cfg["events"]["pending"]["frequency"] = "immediate"
    assert w.client_admin.put(URL + "preferences/", cfg, format="json").status_code == 400


def test_unrelated_units_and_quality(lab):
    w = lab
    extra = place("OTRA", "independent")
    w.add(extra, 10, "EXTRA")
    supplier = Supplier.objects.create(legal_name="Proveedor", lead_time_days=14)
    ProductSupplier.objects.create(product=w.product, supplier=supplier, is_preferred=True)
    w.use()
    assert planning()[0]["total"] == 42
    SupplyPlan.objects.create(product=w.product, mode="auto", min_days=1, min_events=1)
    row = planning()[0]
    assert row["total"] == 32 and row["other"] == 10
    w.lot.quality_status = w.lot.Quality.QUARANTINE
    w.lot.save()
    assert planning()[0]["total"] == 0
    assert planning()[0]["state"] == "red"


def test_manual_fallback_is_configurable_and_not_duplicated(lab):
    from apps.inventory.alerts import generate_alerts
    w = lab
    w.product.min_stock = 40
    w.product.save()
    cfg = supply_messages.preferences()
    cfg.update(days=list(range(7)))
    cfg["events"]["low"].update(users=[w.admin.pk], email=False)
    SystemSetting.put(supply_messages.KEY, cfg)
    generate_alerts()
    assert not Notification.objects.filter(kind="low_stock").exists()
    now = timezone.localtime().replace(hour=19)
    assert supply_messages.tick(now) == 1
    digest = Notification.objects.get(kind="supply_digest")
    assert digest.severity == "warning" and "Bajo el mínimo manual" in digest.body
    cfg["events"]["low"]["frequency"] = "off"
    SystemSetting.put(supply_messages.KEY, cfg)
    assert supply_messages.tick(now + dt.timedelta(days=1)) == 0
