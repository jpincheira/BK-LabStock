import pytest
from django.utils import timezone
from apps.organization.models import Instrument
from .conftest import days

pytestmark = pytest.mark.django_db


def test_instrument_scope_history_and_deadlines(world):
    c = world.client(world.admin)
    base = "/api/instruments/"
    row = {"section": world.sec_a.pk, "name": "Lector", "code": "L-01", "place": "Sala 1"}
    r = c.post(base, row, format="json")
    assert r.status_code == 201, r.content
    url = base + str(r.data["id"]) + "/"
    assert c.get(url + "label/").content.startswith(b"%PDF")
    assert world.client(world.operator_b).get(url).status_code in (403, 404)
    event = {"date": timezone.localdate(), "kind": "calibration", "details": "Registro demo",
             "cost_clp": 99000, "next_date": days(20)}
    assert c.post(url + "intervene/", {**event, "next_date": days(-3)}, format="json").status_code == 400
    assert c.post(url + "intervene/", event, format="json").status_code == 201
    assert c.get(base, {"due": 1}).data["count"] == 1
    assert Instrument.objects.get().calibration_due == days(20)
    assert c.get(url + "history/").data[0]["cost_clp"] == 99000
    assert c.delete(url).status_code in (403, 405)


def test_temperature_records_freeze_limits_and_content(world):
    from .test_organization import Org
    from apps.core.models import Notification
    lab = Org(world)
    c = world.client(world.admin)
    unit = lab.fridge
    unit.responsibles.add(world.admin)
    lot, _ = lab.receive(lab.tips, lab.loc(unit), 1, lab.bm)
    base = "/api/temperatures/"
    data = {"unit": unit.id, "measured": "8.0"}
    assert world.client(world.operator).post(base, data, format="json").status_code == 403
    assert not c.post(base, data, format="json").data["deviation"]
    r = c.post(base, {**data, "measured": "8.1"}, format="json")
    assert r.data["deviation"] and Notification.objects.filter(kind="temperature_deviation").exists()
    url = base + str(r.data["id"]) + "/"
    unit.temp_max = 10
    unit.save()
    assert c.get(base, {"open": 1}).data["results"][0]["maximum"] == "8.0"
    assert c.get(url + "affected/").json()["lots"] == [[lab.tips.name, lot.lot_number]]
    assert world.client(world.operator_b).get(url + "affected/").status_code in (403, 404)
    for status in (200, 400):
        assert c.post(url + "resolve/", {"action": "Acción registrada"}, format="json").status_code == status
    assert c.get(base, {"open": 1}).data["count"] == 0


def test_cost_by_reported_exam_and_snapshot(world):
    p = world.product
    p.tests_per_kit = 100
    p.save()
    c = world.client(world.admin)
    base = "/api/cost-sheets/"
    data = {"name": "Prestación de prueba", "section": world.sec_a.pk, "outputs": 10, "sale_price": 30,
            "inputs": [{"product": p.id, "quantity": 12, "per_kit": True}]}
    assert c.post(base, {**data, "outputs": 0}, format="json").status_code == 400
    assert world.client(world.operator).get(base).status_code == 403
    result = c.post(base, data, format="json")
    assert result.status_code == 201, result.content
    assert result.data["unit_cost"] == 12 and result.data["margin"] == 18
    p.currency = "EUR"
    p.reference_price = 5000
    p.save()
    assert c.post(base, data, format="json").status_code == 400
    assert c.get(base).data["results"][0]["unit_cost"] == 12


def test_run_links_and_lot_recall_do_not_change_stock(world):
    from apps.inventory.models import StockBalance
    from apps.inventory.services import set_quality_status
    from .test_samples import Lab
    lab = Lab(world)
    lab.scan(lab.session(lab.rack()), "M001")
    lot = world.receive("DEMO-1", 3)
    inst = Instrument.objects.create(code="INS", name="Instrumento", section=world.sec_a, place="Sala 1")
    c = world.client(world.admin)
    base = "/api/lab-runs/"
    body = {"code": "RUN01", "instrument": inst.id, "performed_on": days(0), "outputs": 1,
            "sample_codes": ["M001"], "inputs": [{"code": lot.internal_code, "quantity": "0.2"}]}
    assert c.post(base, {**body, "sample_codes": ["M001", "M001"]}, format="json").status_code == 400
    costs = c.post("/api/cost-sheets/", {"name": "Control", "outputs": 2, "section": world.sec_a.pk,
                   "inputs": [{"product": world.product.pk, "quantity": 1}]}, format="json")
    body["sheet"] = costs.data["id"]
    res = c.post(base, body, format="json")
    assert res.status_code == 201, res.content
    assert c.post(base, body, format="json").status_code == 400
    assert StockBalance.objects.get().quantity == 3
    c.patch(f"/api/cost-sheets/{body['sheet']}/", {"outputs": 5}, format="json")
    set_quality_status(user=world.admin, lot=lot, status="withdrawn")
    for term in ["RUN01", "M001", "DEMO-1", lot.internal_code]:
        r = c.get(base, {"search": term})
        assert r.data["count"] == 1
        assert r.data["results"][0]["materials"][0]["warning"]
        assert r.data["results"][0]["reference"] == 500
    assert world.client(world.operator_b).get(base).data["count"] == 0


def test_cost_edit_history_and_permissions(world):
    from apps.core.models import AuditLog
    from apps.inventory.models import StockBalance, StockMovement
    from apps.organization.models import CostSheet

    world.receive("STOCK", 3)
    moves = StockMovement.objects.count()
    p = world.product
    p.tests_per_kit = 1
    p.save()
    c = world.client(world.supervisor)
    reader = world.client(world.auditor)
    base = "/api/cost-sheets/"
    data = {"name": "Test", "section": world.sec_a.pk, "outputs": 2, "sale_price": 2000,
            "inputs": [{"product": p.pk, "quantity": 1, "per_kit": True}]}
    assert reader.post(base, data, format="json").status_code == 403
    result = c.post(base, data, format="json")
    assert result.status_code == 201, result.content
    sheet = CostSheet.objects.get()
    url = f"{base}{sheet.pk}/"
    assert reader.get(url).status_code == 200
    assert reader.patch(url, data, format="json").status_code == 403
    assert c.patch(url, {"section": world.sec_b.pk}, format="json").status_code == 403
    assert c.patch(url, {"inputs": [{}]}, format="json").status_code == 400
    sheet.lines[0].pop("per_kit")
    sheet.save()
    p.reference_price = 3000
    p.tests_per_kit = 10
    p.save()
    edit = c.patch(url, {"inputs": [{"product": p.pk, "quantity": 3, "price": 1}]}, format="json")
    assert edit.status_code == 200, edit.content
    assert edit.data["unit_cost"] == 1500 and edit.data["margin"] == 500
    assert edit.data["lines"][0]["per_kit"] and edit.data["lines"][0]["unit"] == "determinaciones"
    log = AuditLog.objects.get(action="cost_sheet_updated")
    assert log.user == world.supervisor and log.changes["total"] == ["1000.0000", "3000.0000"]
    assert c.post(url + "preview/", {"refresh_prices": True}, format="json").data["unit_cost"] == 450
    assert c.patch(url, {"name": "Otro"}, format="json").data["unit_cost"] == 1500
    assert c.patch(url, {"refresh_prices": True}, format="json").data["unit_cost"] == 450
    assert CostSheet.objects.get().pk == sheet.pk
    assert StockBalance.objects.get().quantity == 3 and StockMovement.objects.count() == moves
    audit_url = "/api/audit-logs/?action=cost_sheet_updated"
    assert reader.get(audit_url).data["count"] == 3
    other = world.user("other", "auditor", [world.sec_b])
    assert world.client(other).get(audit_url).data["count"] == 0
    other.sections.add(world.sec_a)
    other.revoked_permissions = ["products.view_prices"]
    other.save()
    assert world.client(other).get(audit_url).data["count"] == 0


def test_cost_replace_lines_and_rollback(world, monkeypatch):
    from apps.catalog.models import Product
    from apps.organization.models import CostSheet

    c = world.client(world.admin)
    base = "/api/cost-sheets/"
    original = {"product": world.product.pk, "quantity": 1}
    result = c.post(base, {"name": "Original", "section": world.sec_a.pk, "outputs": 1,
                           "inputs": [original]}, format="json")
    url = f"{base}{result.data['id']}/"
    new = Product.objects.create(internal_code="P-2", name="Control", unit=world.unit, reference_price=5)
    added = {"product": new.pk, "quantity": 2}
    assert c.patch(url, {"inputs": [original, added]}, format="json").data["unit_cost"] == 1010
    new.sections.add(world.sec_b)
    assert c.patch(url, {"inputs": [added]}, format="json").status_code == 400
    changed = c.patch(url, {"inputs": [added], "section": world.sec_b.pk}, format="json")
    assert changed.data["unit_cost"] == 10 and len(changed.data["lines"]) == 1
    new.is_active = False
    new.save()
    assert c.patch(url, {"outputs": 2}, format="json").data["unit_cost"] == 5

    def fail(*args, **kwargs):
        raise RuntimeError("Fallo de auditoría")
    monkeypatch.setattr("apps.organization.costs.audit", fail)
    with pytest.raises(RuntimeError):
        c.patch(url, {"name": "Cambio"}, format="json")
    assert CostSheet.objects.get().name == "Original"
