"""Comandos de mantenimiento usados por BK-LabStock Manager: configuración inicial, verificación del
administrador y reseteos con análisis de dependencias."""
import io
import json

import pytest
from django.core.management import CommandError, call_command

from apps.accounts.models import Role, User
from apps.catalog.models import Product, Supplier
from apps.core.maintenance import apply_reset, plan_reset, reset_preferences
from apps.core.models import AuditLog, SystemSetting
from apps.custom.models import UserPreference
from apps.inventory.models import Lot, StockBalance, StockMovement

from .conftest import PASSWORD


def run(cmd, *args, stdin=None, monkeypatch=None):
    out = io.StringIO()
    if stdin is not None:
        monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps(stdin)))
    call_command(cmd, *args, stdout=out)
    return json.loads(out.getvalue())


SETUP = {
    "username": "jefa", "password": "Una-clave-segura-2026", "email": "jefa@example.com",
    "first_name": "Ana", "last_name": "Pérez", "lab_name": "Laboratorio Clínico BKLAB",
    "institution_name": "BKLAB", "country": "CL", "timezone": "America/Santiago", "main_currency": "CLP",
    "secondary_currencies": ["USD", "EUR"], "date_format": "DD-MM-YYYY", "time_format": "24h",
    "server_name": "inventario",
}


@pytest.mark.django_db
def test_setup_crea_administrador_y_ajustes(monkeypatch):
    result = run("labstock_setup", stdin=SETUP, monkeypatch=monkeypatch)
    assert result == {"created": True, "admin_exists": True}
    user = User.objects.get(username="jefa")
    assert user.is_superuser and user.check_password(SETUP["password"])
    assert user.roles.filter(code="superadmin").exists()
    assert SystemSetting.get("lab_name") == "Laboratorio Clínico BKLAB"
    assert SystemSetting.get("institution_name") == "BKLAB"
    assert SystemSetting.get("setup_completed") is True
    # Idempotente: una segunda ejecución no crea otro usuario.
    again = run("labstock_setup", stdin=SETUP, monkeypatch=monkeypatch)
    assert again == {"created": False, "admin_exists": True}
    assert User.objects.count() == 1


@pytest.mark.django_db
def test_setup_rechaza_clave_debil(monkeypatch):
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps({**SETUP, "password": "12345678"})))
    with pytest.raises(CommandError):
        call_command("labstock_setup", stdout=io.StringIO())
    assert not User.objects.exists()


def test_admin_check(world, monkeypatch):
    assert run("labstock_admin_check", stdin={"username": "admin", "password": PASSWORD}, monkeypatch=monkeypatch)["ok"]
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps({"username": "admin", "password": "mala"})))
    with pytest.raises(CommandError):
        call_command("labstock_admin_check", stdout=io.StringIO())
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps({"username": "operador", "password": PASSWORD})))
    with pytest.raises(CommandError):
        call_command("labstock_admin_check", stdout=io.StringIO())
    assert AuditLog.objects.filter(action="manager_admin_check_failed").count() == 2


def test_preferencias_se_resetean_sin_tocar_datos(world):
    SystemSetting.put("primary_color", "#ff0000")
    SystemSetting.put("lab_name", "Lab")
    UserPreference.objects.create(user=world.admin, key="tabla", value={"x": 1})
    world.receive("L1", 5)
    plan = reset_preferences(apply=False)
    assert sum(plan["counts"].values()) >= 2
    reset_preferences(apply=True)
    assert SystemSetting.get("primary_color") == SystemSetting.DEFAULTS["primary_color"]
    assert SystemSetting.get("lab_name") == "Lab"
    assert not UserPreference.objects.exists()
    assert StockMovement.objects.count() == 1


def test_catalogo_bloqueado_si_hay_lotes_que_se_conservan(world):
    world.receive("L1", 5)
    plan = plan_reset(["catalogo"])
    assert not plan["allowed"]
    assert any(b["model"] == "inventory.Lot" for b in plan["blockers"])
    with pytest.raises(Exception):
        apply_reset(["catalogo"])
    assert Product.objects.count() == 1


def test_movimientos_arrastra_inventario_y_elimina_juntos(world):
    lot = world.receive("L1", 5)
    plan = plan_reset(["movimientos"])
    assert set(plan["groups"]) == {"movimientos", "inventario"}
    assert plan["notes"]
    assert plan["allowed"], plan["blockers"]
    apply_reset(["movimientos"])
    assert not StockMovement._base_manager.exists()
    assert not StockBalance.objects.exists()
    assert Lot.objects.filter(pk=lot.pk).exists()  # los lotes se conservan
    assert AuditLog.objects.filter(action="reset_data").exists()
    # El disparador de inmutabilidad vuelve a quedar activo.
    world.receive("L2", 1)
    with pytest.raises(Exception):
        StockMovement._base_manager.all().delete()


def test_reseteo_completo_de_operacion_y_catalogo(world):
    world.receive("L1", 5)
    Supplier.objects.create(legal_name="Proveedor X")
    plan = plan_reset(["movimientos", "lotes", "catalogo", "proveedores", "solicitudes", "ordenes", "notificaciones"])
    assert plan["allowed"], plan["blockers"]
    apply_reset(plan["groups"])
    assert not Product.objects.exists() and not Lot.objects.exists() and not Supplier.objects.exists()
    assert User.objects.filter(username="admin").exists()


def test_usuarios_con_historial_se_conservan(world):
    world.receive("L1", 5)  # el administrador queda en el historial
    nuevo = User.objects.create_user("temporal", password=PASSWORD)
    plan = plan_reset(["usuarios"])
    assert plan["counts"]["accounts.User"] >= 1
    apply_reset(["usuarios"])
    assert not User.objects.filter(pk=nuevo.pk).exists()
    assert User.objects.filter(username="admin").exists()


def test_roles_del_sistema_se_conservan(world):
    Role.objects.create(code="propio", name="Rol propio")
    apply_reset(["roles"])
    assert not Role.objects.filter(code="propio").exists()
    assert Role.objects.filter(code="superadmin").exists()


def test_comando_reset_lista_y_plan(world, capsys):
    out = io.StringIO()
    call_command("labstock_reset", "--list-groups", stdout=out)
    assert "catalogo" in json.loads(out.getvalue())
    out = io.StringIO()
    call_command("labstock_reset", "--level", "3", "--groups", "notificaciones", stdout=out)
    assert json.loads(out.getvalue())["allowed"] is True
