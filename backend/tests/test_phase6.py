import time

import pytest
from django.core.cache import cache
from rest_framework.test import APIClient

from apps.accounts import totp
from apps.core.models import AuditLog, SystemSetting

from .conftest import PASSWORD

pytestmark = pytest.mark.django_db


def test_totp_matches_rfc6238_vectors():
    # RFC 6238, apéndice B (SHA-1, clave "12345678901234567890"), truncado a 6 dígitos.
    secret = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"
    assert totp.code_at(secret, 59) == "287082"
    assert totp.code_at(secret, 1111111109) == "081804"
    assert totp.code_at(secret, 2000000000) == "279037"


def test_verify_window_and_replay():
    secret = totp.new_secret()
    now = time.time()
    step = totp.verify(secret, totp.code_at(secret, now - 30), now=now)
    assert step == totp.current_step(now) - 1  # tolera un paso de desfase
    assert totp.verify(secret, totp.code_at(secret, now - 30), last_step=step, now=now) is None  # no se reutiliza
    assert totp.verify(secret, totp.code_at(secret, now - 90), now=now) is None
    assert totp.verify(secret, "abc123") is None


def _wrong(secret):
    valid = {totp.code_at(secret, time.time() + d) for d in (-30, 0, 30, 60)}
    return next(c for c in ("000000", "111111", "222222", "333333", "444444") if c not in valid)


def _enroll(c):
    r = c.post("/api/auth/2fa/", {"action": "start"}, format="json")
    assert r.status_code == 200 and r.data["qr_svg"].startswith("<svg") and r.data["uri"].startswith("otpauth://totp/")
    secret = r.data["secret"]
    assert c.post("/api/auth/2fa/", {"action": "confirm", "code": _wrong(secret)}, format="json").status_code == 400
    r = c.post("/api/auth/2fa/", {"action": "confirm", "code": totp.code_at(secret)}, format="json")
    assert r.status_code == 200 and len(r.data["recovery_codes"]) == 10
    return secret, r.data["recovery_codes"]


def _login(username):
    c = APIClient()
    r = c.post("/api/auth/login/", {"username": username, "password": PASSWORD}, format="json")
    return c, r


def test_enrollment_and_login_with_second_factor(world):
    cache.clear()
    c, r = _login("operador")
    assert r.status_code == 200
    secret, codes = _enroll(c)
    world.operator.refresh_from_db()
    assert world.operator.totp_enabled and AuditLog.objects.filter(action="2fa_enabled").exists()
    # La clave no se expone en ningún listado
    admin = world.client(world.admin)
    row = admin.get(f"/api/users/{world.operator.pk}/").data
    assert row["totp_enabled"] is True and "totp_secret" not in row

    c, r = _login("operador")
    assert r.status_code == 202 and r.data["code"] == "2fa_required"
    assert c.get("/api/auth/me/").status_code in (401, 403)  # aún sin sesión
    assert c.post("/api/auth/2fa/login/", {"code": "12345"}, format="json").status_code == 400
    world.operator.refresh_from_db()
    # El código del paso ya usado al activar no sirve; se usa el siguiente paso.
    code = totp.code_at(secret, time.time() + 30)
    r = c.post("/api/auth/2fa/login/", {"code": code}, format="json")
    assert r.status_code == 200 and r.data["username"] == "operador"
    assert c.get("/api/auth/me/").status_code == 200
    # Repetir el mismo código en otra sesión falla (anti-repetición)
    c2, _ = _login("operador")
    assert c2.post("/api/auth/2fa/login/", {"code": code}, format="json").status_code == 400

    if True:
        c3, _ = _login("operador")
        r = c3.post("/api/auth/2fa/login/", {"code": codes[0].lower()}, format="json")
        assert r.status_code == 200
        assert AuditLog.objects.filter(action="2fa_recovery_code_used").exists()
        c4, _ = _login("operador")
        assert c4.post("/api/auth/2fa/login/", {"code": codes[0]}, format="json").status_code == 400  # un solo uso


def test_second_factor_attempts_lock_the_account(world, settings):
    cache.clear()
    settings.LOGIN_MAX_ATTEMPTS = 3
    c, _ = _login("operador")
    secret, _ = _enroll(c)
    c, r = _login("operador")
    assert r.status_code == 202
    for _ in range(3):
        assert c.post("/api/auth/2fa/login/", {"code": _wrong(secret)}, format="json").status_code == 400
    assert c.post("/api/auth/2fa/login/", {"code": _wrong(secret)}, format="json").status_code == 429
    c, r = _login("operador")
    assert r.status_code == 429
    assert AuditLog.objects.filter(action="2fa_failed").count() >= 3


def test_required_2fa_blocks_everything_until_configured(world):
    cache.clear()
    admin = world.client(world.admin)
    r = admin.put("/api/settings/", {"require_2fa": True}, format="json")
    assert r.status_code == 400  # el administrador aún no tiene 2FA
    world.admin.totp_enabled = True
    world.admin.save()
    assert admin.put("/api/settings/", {"require_2fa": True}, format="json").status_code == 200

    op = world.client(world.operator)
    me = op.get("/api/auth/me/").data
    assert me["must_setup_2fa"] is True
    assert op.get("/api/products/").status_code == 403
    _enroll(op)
    assert op.get("/api/auth/me/").data["must_setup_2fa"] is False
    assert op.get("/api/products/").status_code == 200
    assert op.delete("/api/auth/2fa/", {"password": PASSWORD, "code": "1"}, format="json").status_code == 400


def test_disable_and_admin_reset(world):
    cache.clear()
    c, _ = _login("operador")
    secret, _ = _enroll(c)
    assert c.delete("/api/auth/2fa/", {"password": "mala", "code": totp.code_at(secret, time.time() + 30)},
                    format="json").status_code == 400
    world.operator.refresh_from_db()
    assert world.operator.totp_enabled

    sup = world.client(world.supervisor)
    assert sup.post(f"/api/users/{world.operator.pk}/reset-2fa/").status_code == 403  # sin users.manage
    admin = world.client(world.admin)
    assert admin.post(f"/api/users/{world.operator.pk}/reset-2fa/").status_code == 204
    world.operator.refresh_from_db()
    assert not world.operator.totp_enabled and world.operator.totp_secret == ""
    assert AuditLog.objects.filter(action="2fa_reset").exists()
    _, r = _login("operador")
    assert r.status_code == 200


def test_help_articles_managed_by_admin_and_read_by_everyone(world):
    admin, op = world.client(world.admin), world.client(world.operator)
    body = {"title": "Recepción de reactivos refrigerados", "kind": "procedure", "module": "Ingresos",
            "body": "1. Verificar la temperatura.\n2. Registrar el ingreso."}
    assert op.post("/api/help-articles/", body, format="json").status_code == 403
    r = admin.post("/api/help-articles/", body, format="json")
    assert r.status_code == 201 and r.data["updated_by_name"] == "admin"
    art = r.data["id"]
    hidden = admin.post("/api/help-articles/", {**body, "title": "Borrador", "is_active": False}, format="json").data["id"]
    titles = [a["title"] for a in op.get("/api/help-articles/").data]
    assert titles == ["Recepción de reactivos refrigerados"]  # el inactivo no se muestra
    assert op.delete(f"/api/help-articles/{art}/").status_code == 403
    assert admin.delete(f"/api/help-articles/{hidden}/").status_code == 204
    assert AuditLog.objects.filter(action="create", entity__icontains="help").exists()
