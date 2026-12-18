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
