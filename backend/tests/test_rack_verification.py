import pytest
from apps.core.models import AuditLog
from apps.samples import services
from apps.samples.models import Sample
from .test_samples import Lab

pytestmark = pytest.mark.django_db


def test_guided_retrieval_rechecks_position_and_code(world):
    lab = Lab(world)
    rack = lab.rack()
    session = lab.session(rack)
    lab.scan(session, "AA01")
    services.finish_session(session, lab.store_user)
    c = world.client(lab.store_user)
    r = c.post("/api/samples/items/retrieval/", {"codes": ["AA01"]}, format="json")
    item = r.data["groups"][0]["samples"][0]
    url = f"/api/samples/items/{item['id']}/withdraw/"
    body = {"scanned": "AA01", "expected_position": item["position_id"], "reason": "Revisión"}
    assert c.post(url, {**body, "scanned": "AA02"}, format="json").status_code == 409
    assert c.post(url, {**body, "expected_position": -1}, format="json").status_code == 409
    assert c.post(url, body, format="json").status_code == 200
    assert Sample.objects.get().status == "withdrawn"
    assert c.post(url, body, format="json").status_code == 400


def test_rack_check_is_scoped_and_never_relocates(world):
    lab = Lab(world)
    rack = lab.rack()
    session = lab.session(rack)
    lab.scan(session, "AA01")
    lab.scan(session, "AA02")
    url = f"/api/samples/racks/{rack.pk}/reconcile/"
    c = world.client(world.admin)
    grid = c.get(f"/api/samples/racks/{rack.pk}/grid/").data
    items = {str(p["id"]): {"sample": (p["sample"] or {}).get("id"), "code": ""} for p in grid["positions"] if p["exists"]}
    body = {"positions": items}
    assert c.post(url, body, format="json").status_code == 409
    services.finish_session(session, lab.store_user)
    assert world.client(world.operator).post(url, body, format="json").status_code == 403
    pos = Sample.objects.get(barcode="AA01").position_id
    key = str(pos)
    other = next(k for k in items if items[k]["sample"] is None)
    items[key]["code"] = items[other]["code"] = "AA01"
    assert c.post(url, body, format="json").status_code == 400
    items[other]["code"] = "BB02"
    r = c.post(url, body, format="json")
    assert r.status_code == 200
    assert r.data["counts"] == dict(matched=1, missing=1, unexpected=1, different=0, empty=93)
    assert AuditLog.objects.filter(pk=r.data["audit_id"], action="samples_rack_check").exists()
    assert Sample.objects.get(barcode="AA01").position_id == pos
    items[key]["sample"] = None
    assert c.post(url, body, format="json").status_code == 409
