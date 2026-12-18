import pytest

from apps.inventory import availability, ops, services
from apps.inventory.models import Lot, StockBalance, OpenedReagent
from apps.purchasing import services as purchases
from apps.reports import definitions, stats
from .test_organization import Org
from .conftest import days

pytestmark = pytest.mark.django_db


def test_same_available_quantities_across_workflows(world):
    w = world
    w.receive("VIGENTE", 1, expiry=0)
    w.receive("VENCIDO", 2, expiry=-1)
    lot = w.receive("CUARENTENA", 3)
    services.set_quality_status(lot=lot, status="quarantine", user=w.admin)
    early = w.receive("ABIERTO", 4)
    early.opened_at = days(-31)
    early.save()
    d = w.client(w.admin).get("/api/dashboard/").json()
    assert (d["total_units"], d["available_units"], d["blocked_units"]) == (10, 1, 9)
    assert d["expired_lots"] == 2 and d["below_min"] == 1
    s = purchases.suggestions()[0]
    assert s["stock"] == 1 and s["suggested_quantity"] == 3
    assert definitions.below_min(w.admin, {})[1][0][3] == 1
    f = stats.forecast(w.admin, {})["items"][0]
    assert f["stock"] == 1 and f["quarantine"] == 3 and f["recommended_quantity"] == 3
    assert f["needs_order"]
    assert stats.overview(w.admin, {})["products"][0]["stock"] == 1


def test_expiry_inclusive_and_optional(world):
    w = world
    w.product.has_expiry = False
    w.product.stability_after_reconstitution_days = 2
    w.product.save()
    lot = w.receive("SIN-FECHA", 5, expiry=None)
    for age in (None, 2, 3):
        lot.reconstituted_at = days(-age) if age is not None else None
        lot.save()
        assert availability.usable(StockBalance.objects.all()).exists() == (not lot.is_expired)


def test_opened_bottle_follows_current_lot_status(world):
    w = world
    lot = w.receive("ENV", 1)
    opened = ops.open_reagent(user=w.operator, lot=lot, location=w.loc_a, reason=w.reason,
                              initial_amount=10, amount_unit="mL")
    for state in [Lot.Quality.QUARANTINE, Lot.Quality.IN_EVALUATION]:
        services.set_quality_status(lot=lot, status=state, user=w.admin)
        with pytest.raises(services.LotBlocked):
            ops.use_opened_reagent(opened=opened, user=w.operator, amount=1)
    assert not opened.usages.exists()
    services.set_quality_status(lot=lot, status="approved", user=w.admin)
    assert ops.use_opened_reagent(opened=opened, user=w.operator, amount=1).remaining_after == 9


def test_open_shared_bottle_with_explicit_section(world):
    lab = Org(world)
    loc = lab.loc(lab.store)
    lot, _ = lab.receive(lab.tips, loc, 2, lab.bm)
    multi = world.user("multi", "operator", [lab.bm, lab.inm])
    multi.default_section = lab.bm
    multi.save()
    c = world.client(multi)
    body = {"lot": lot.id, "location": loc.id, "reason": lab.reason.id, "initial_amount": 20, "amount_unit": "mL"}
    url = "/api/opened-reagents/"
    assert c.post(url, {**body, "consumer_section": lab.mic.pk}, format="json").status_code == 403
    r = c.post(url, {**body, "consumer_section": lab.inm.pk}, format="json")
    assert r.status_code == 201 and r.data["section"] == lab.inm.pk
    assert OpenedReagent.objects.get().movement.consumer_section_id == lab.inm.pk
    assert StockBalance.objects.get().quantity == 1
