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
