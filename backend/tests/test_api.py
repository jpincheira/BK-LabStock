import pytest
from django.core.cache import cache
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.core.models import AuditLog, SystemSetting
from apps.inventory.models import StockMovement

from .conftest import PASSWORD, days

pytestmark = pytest.mark.django_db


def test_setup_creates_first_admin_only_once():
    c = APIClient()
    assert c.get("/api/public-info/").data["needs_setup"] is True
    body = {"lab_name": "BK Lab", "username": "jefe", "email": "jefe@example.com", "password": "123"}
    assert c.post("/api/setup/", body, format="json").status_code == 400  # contraseña débil
    body["password"] = PASSWORD
    assert c.post("/api/setup/", body, format="json").status_code == 201
    assert User.objects.get().is_superuser and SystemSetting.get("lab_name") == "BK Lab"
    assert c.get("/api/auth/me/").data["username"] == "jefe"  # queda con sesión iniciada
    body["username"] = "intruso"
    assert APIClient().post("/api/setup/", body, format="json").status_code == 400
    assert User.objects.count() == 1


def test_login_requires_csrf_and_locks_after_failed_attempts(world, settings):
    cache.clear()
    settings.LOGIN_MAX_ATTEMPTS = 3
    c = APIClient(enforce_csrf_checks=True)
    assert c.post("/api/auth/login/", {"username": "admin", "password": PASSWORD}).status_code == 403
    token = c.get("/api/auth/csrf/").data["csrfToken"]
    for _ in range(3):
        r = c.post("/api/auth/login/", {"username": "admin", "password": "mala"}, HTTP_X_CSRFTOKEN=token)
        assert r.status_code == 400
    r = c.post("/api/auth/login/", {"username": "admin", "password": PASSWORD}, HTTP_X_CSRFTOKEN=token)
    assert r.status_code == 429
    assert AuditLog.objects.filter(action="login_failed").count() == 3
    cache.clear()
    r = c.post("/api/auth/login/", {"username": "admin", "password": PASSWORD}, HTTP_X_CSRFTOKEN=token)
    assert r.status_code == 200 and "products.manage" in r.data["permissions"]
    assert AuditLog.objects.filter(action="login").exists()


def test_anonymous_requests_are_rejected(world):
    c = APIClient()
    for url in ("/api/products/", "/api/stock/", "/api/movements/", "/api/users/", "/api/audit-logs/",
                "/api/dashboard/", "/api/settings/"):
        assert c.get(url).status_code == 403, url


def test_role_permissions_are_enforced_in_backend(world):
    w = world
    op, aud = w.client(w.operator), w.client(w.auditor)
    new = {"internal_code": "P-002", "name": "Agar", "unit": w.unit.id}
    assert op.post("/api/products/", new, format="json").status_code == 403
    assert aud.post("/api/products/", new, format="json").status_code == 403
    assert op.get("/api/users/").status_code == 403
    assert op.get("/api/audit-logs/").status_code == 403
    assert aud.get("/api/audit-logs/").status_code == 200
    assert op.delete(f"/api/products/{w.product.id}/").status_code in (403, 405)
    assert w.client(w.admin).delete(f"/api/products/{w.product.id}/").status_code in (403, 405)
    # El operador no ve precios; el auditor sí.
    assert "reference_price" not in op.get(f"/api/products/{w.product.id}/").data
    assert aud.get(f"/api/products/{w.product.id}/").data["reference_price"] == "1000.00"


def test_product_crud_is_audited_with_old_and_new_values(world):
    w = world
    c = w.client(w.admin)
    r = c.post("/api/products/", {"internal_code": "P-002", "name": "Agar", "unit": w.unit.id, "min_stock": "5"},
               format="json")
    assert r.status_code == 201, r.data
    r = c.patch(f"/api/products/{r.data['id']}/", {"min_stock": "8", "name": "Agar sangre"}, format="json")
    assert r.status_code == 200
    log = AuditLog.objects.filter(action="update", entity="product").latest("id")
    assert log.changes["name"] == ["Agar", "Agar sangre"] and log.username == "admin"
    assert c.post("/api/products/", {"internal_code": "P-002", "name": "Dup", "unit": w.unit.id},
                  format="json").status_code == 400


def test_receipt_scan_consume_and_reverse_flow(world):
    w = world
    sup, op = w.client(w.supervisor), w.client(w.operator)
    body = {"section": w.sec_a.id, "document_number": "F-100", "items": [
        {"product": w.product.id, "location": w.loc_a.id, "lot_number": "24A77", "expiry_date": str(days(40)),
         "quantity": "3", "unit_price": "1000"}]}
    assert op.post("/api/receipts/", body, format="json").status_code == 403
    r = sup.post("/api/receipts/", body, format="json")
    assert r.status_code == 201, r.data
    lot_code = r.data["items"][0]["lot_code"]

    scan = op.post("/api/scan/", {"code": lot_code}, format="json")
    assert scan.status_code == 200 and scan.data["unambiguous"] is True
    cand = scan.data["candidates"][0]
    assert "unit_price" not in cand
    payload = {"lot": cand["lot"], "location": cand["location"], "quantity": "1", "reason": w.reason.id,
               "idempotency_key": "k-1"}
    first = op.post("/api/consume/", payload, format="json")
    assert first.status_code == 201 and first.data["balance_after"] == "2.000"
    assert op.post("/api/consume/", payload, format="json").data["id"] == first.data["id"]
    payload.update(quantity="5", idempotency_key="k-2")
    r = op.post("/api/consume/", payload, format="json")
    assert r.status_code == 400 and r.data["code"] == "insufficient_stock"

    current = op.get("/api/consumption-sessions/current/").data
    assert len(current["movements"]) == 1
    assert op.post(f"/api/consumption-sessions/{current['session']['id']}/close/").status_code == 200
    assert op.get("/api/consumption-sessions/current/").data["session"] is None
    assert StockMovement.objects.filter(type="OUT").count() == 1  # limpiar la lista no borra movimientos

    assert op.post(f"/api/movements/{first.data['id']}/reverse/", {"justification": "x"}).status_code == 403
    r = sup.post(f"/api/movements/{first.data['id']}/reverse/", {"justification": "Escaneo erróneo"})
    assert r.status_code == 201 and r.data["balance_after"] == "3.000"
    assert sup.get(f"/api/movements/{first.data['id']}/").data["is_reversed"] is True
    assert sup.patch(f"/api/movements/{first.data['id']}/", {"quantity": 9}).status_code in (403, 405)


def test_fefo_conflict_is_reported_through_api(world):
    w = world
    w.receive("SOON", 2, expiry=10)
    later = w.receive("LATER", 2, expiry=100)
    r = w.client(w.operator).post("/api/consume/", {"lot": later.id, "location": w.loc_a.id, "reason": w.reason.id},
                                  format="json")
    assert r.status_code == 409 and r.data["confirm"] == "fefo" and r.data["can_override"] is False
    assert r.data["fefo"]["recommended_lot"] == "SOON"


def test_section_scoping_of_lists(world):
    w = world
    w.receive("A1", 2)
    w.receive("B1", 4, location=w.loc_b)
    a, b, adm = w.client(w.operator), w.client(w.operator_b), w.client(w.admin)
    assert [x["lot_number"] for x in a.get("/api/stock/").data["results"]] == ["A1"]
    assert [x["lot_number"] for x in b.get("/api/stock/").data["results"]] == ["B1"]
    assert adm.get("/api/stock/").data["count"] == 2
    assert a.get("/api/movements/").data["count"] == 1
    assert a.get(f"/api/products/{w.product.id}/").data["stock_total"] == "2.000"
    assert adm.get(f"/api/products/{w.product.id}/").data["stock_total"] == "6.000"
    assert [s["code"] for s in a.get("/api/sections/").data["results"]] == ["BM"]


def test_expiry_change_needs_permission_and_is_audited(world):
    w = world
    lot = w.receive("L1", 2, expiry=30)
    new = str(days(60))
    assert w.client(w.operator).patch(f"/api/lots/{lot.id}/", {"expiry_date": new}).status_code == 403
    assert w.client(w.supervisor).patch(f"/api/lots/{lot.id}/", {"expiry_date": new}).status_code == 400
    assert w.client(w.admin).patch(f"/api/lots/{lot.id}/", {"expiry_date": new}).status_code == 200
    log = AuditLog.objects.get(action="expiry_change")
    assert log.changes["expiry_date"] == [str(days(30)), new]


def test_lot_release_and_traceability(world):
    w = world
    lot = w.receive("L1", 2)
    op, sup = w.client(w.operator), w.client(w.supervisor)
    assert op.post(f"/api/lots/{lot.id}/set-status/", {"status": "withdrawn"}).status_code == 403
    r = sup.post(f"/api/lots/{lot.id}/set-status/", {"status": "withdrawn", "notes": "Alerta del fabricante"})
    assert r.status_code == 200 and r.data["state"] == "withdrawn"
    r = op.post("/api/consume/", {"lot": lot.id, "location": w.loc_a.id, "reason": w.reason.id}, format="json")
    assert r.status_code == 400 and r.data["code"] == "lot_blocked"
    trace = sup.get(f"/api/lots/{lot.id}/trace/").data
    assert len(trace["movements"]) == 1 and trace["balances"][0]["quantity"] == "2.000"


def test_dashboard_reflects_real_data(world):
    w = world
    w.receive("OK", 5, expiry=200)
    w.receive("SOON", 1, expiry=10)
    w.receive("OLD", 1, expiry=-2, location=w.loc_a2)
    from apps.inventory import services
    services.consume(user=w.operator, lot=w.product.lots.get(lot_number="SOON"), location=w.loc_a, quantity=1,
                     reason=w.reason)
    d = w.client(w.admin).get("/api/dashboard/").data
    assert d["total_units"] == 6 and d["expired_lots"] == 1 and d["expiring_lots"] == 0
    assert d["month_in"] == 7 and d["month_out"] == 1
    assert d["monthly"][-1]["out"] == 1 and d["inventory_value"] == {}
    assert d["top_consumed"] == [{"product": "Kit PCR", "out": 1}]
    assert "inventory_value" not in w.client(w.operator).get("/api/dashboard/").data


def test_user_management_rules(world):
    w = world
    adm = w.client(w.admin)
    r = adm.post("/api/users/", {"username": "nuevo", "password": "corta"}, format="json")
    assert r.status_code == 400 and "password" in r.data
    r = adm.post("/api/users/", {"username": "nuevo", "password": PASSWORD, "sections": [w.sec_a.id]}, format="json")
    assert r.status_code == 201 and "password" not in r.data
    log = AuditLog.objects.filter(entity="user", action="create").latest("id")
    assert "password" not in log.changes
    assert adm.patch(f"/api/users/{w.admin.id}/", {"is_active": False}, format="json").status_code == 400
    assert adm.delete(f"/api/users/{r.data['id']}/").status_code in (403, 405)  # se desactiva, no se elimina
    assert User.objects.filter(username="nuevo").exists()
    assert adm.patch(f"/api/roles/{w.admin.roles.model.objects.get(code='superadmin').id}/",
                     {"permissions": []}, format="json").status_code == 400


def test_openapi_schema_is_generated(world):
    assert APIClient().get("/api/schema/").status_code == 403
    r = world.client(world.operator).get("/api/schema/?format=json")
    assert r.status_code == 200 and "/api/consume/" in r.data["paths"]
