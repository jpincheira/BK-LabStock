import datetime
import io
from decimal import Decimal

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from openpyxl import Workbook, load_workbook

from apps.accounts.models import ApiToken
from apps.catalog.models import Category, Product
from apps.core import backups
from apps.core.models import AuditLog, BackupRecord, Notification
from apps.inventory import services
from apps.inventory.models import Lot, StockBalance, StockMovement
from apps.reports import stats

from .conftest import days

pytestmark = pytest.mark.django_db


def csv_file(text, name="datos.csv"):
    return SimpleUploadedFile(name, text.encode("utf-8"), content_type="text/csv")


def xlsx_file(rows, name="datos.xlsx"):
    wb = Workbook()
    for row in rows:
        wb.active.append(row)
    buf = io.BytesIO()
    wb.save(buf)
    return SimpleUploadedFile(name, buf.getvalue())


# ------------------------------------------------------------------ importación

def test_product_import_preview_then_commit(world):
    w = world
    Category.objects.create(name="Reactivos")
    c = w.client(w.admin)
    text = ("Código;Nombre;Unidad;Categoría;Stock mínimo;Precio;Controla vencimiento (sí/no)\n"
            "RX-1;Glucosa;kit;Reactivos;3;12.500,50;sí\n"
            "RX-2;Puntas 200 µL;Caja;;10;;no\n")
    r = c.post("/api/imports/products/", {"file": csv_file(text)}, format="multipart")
    assert r.status_code == 200 and r.data["errors"] == [] and r.data["valid"] == 2 and not r.data["committed"]
    assert r.data["mapping"]["internal_code"] == "Código" and r.data["mapping"]["reference_price"] == "Precio"
    assert not Product.objects.filter(internal_code="RX-1").exists()          # la vista previa no guarda
    r = c.post("/api/imports/products/", {"file": csv_file(text), "commit": "1"}, format="multipart")
    assert r.data["committed"] and r.data["created"] == 2
    p = Product.objects.get(internal_code="RX-1")
    assert p.reference_price == Decimal("12500.50") and p.min_stock == 3 and p.category.name == "Reactivos"
    assert Product.objects.get(internal_code="RX-2").has_expiry is False
    assert AuditLog.objects.filter(action="import").count() == 1
    # Duplicados: se rechazan salvo que se pida actualizar.
    r = c.post("/api/imports/products/", {"file": csv_file(text), "commit": "1"}, format="multipart")
    assert not r.data["committed"] and len(r.data["errors"]) == 2 and r.data["errors"][0]["row"] == 2
    update = text.replace("Glucosa", "Glucosa oxidasa")
    r = c.post("/api/imports/products/", {"file": csv_file(update), "commit": "1", "update_existing": "1"}, format="multipart")
    assert r.data["committed"] and r.data["updated"] == 2
    assert Product.objects.get(internal_code="RX-1").name == "Glucosa oxidasa"


def test_import_with_errors_saves_nothing(world):
    c = world.client(world.admin)
    text = ("Identificador interno;Nombre;Unidad de medida;Stock mínimo\n"
            "A-1;Bueno;kit;1\n"
            "A-2;Sin unidad;inexistente;1\n"
            "A-1;Repetido;kit;1\n"
            "A-4;Número malo;kit;abc\n")
    r = c.post("/api/imports/products/", {"file": csv_file(text), "commit": "1"}, format="multipart")
    assert not r.data["committed"] and [e["row"] for e in r.data["errors"]] == [3, 4, 5]
    assert "no existe" in r.data["errors"][0]["message"] and "repetido" in r.data["errors"][1]["message"]
    assert not Product.objects.filter(internal_code__startswith="A-").exists()   # todo o nada
    r = c.post("/api/imports/products/", {"file": csv_file("Nombre;Otra\nx;y\n")}, format="multipart")
    assert r.data["missing_columns"] == ["Identificador interno", "Unidad de medida"]
    assert c.post("/api/imports/products/", {"file": csv_file("x", "datos.txt")}, format="multipart").status_code == 400


def test_initial_stock_import_from_excel_uses_inventory_service(world):
    w = world
    rows = [["Producto", "Lote", "Vencimiento", "Cantidad", "Ubicación", "Precio"],
            ["P-001", "INI-1", datetime.datetime(2030, 5, 31), 4, "BM-R1", 1500],
            ["P-001", "INI-1", "31-05-2030", 2, "BM-R2", None],
            ["P-001", "INI-2", "2031-01-15", 3.5, "MIC-R1", None]]
    c = w.client(w.admin)
    r = c.post("/api/imports/stock/", {"file": xlsx_file(rows), "commit": "1"}, format="multipart")
    assert r.status_code == 200 and r.data["committed"], r.data
    lot = Lot.objects.get(lot_number="INI-1")
    assert lot.expiry_date == datetime.date(2030, 5, 31) and lot.unit_price == 1500
    assert StockBalance.objects.get(lot=lot, location=w.loc_a).quantity == 4
    assert StockMovement.objects.filter(type="IN").count() == 3                 # libro de movimientos consistente
    bad = [rows[0], ["P-001", "INI-1", "01-01-2029", 1, "BM-R1", None], ["NOPE", "X", "", 1, "BM-R1", None],
           ["P-001", "Y", "", 1, "BM-R1", None]]
    r = c.post("/api/imports/stock/", {"file": xlsx_file(bad), "commit": "1"}, format="multipart")
    assert [e["row"] for e in r.data["errors"]] == [2, 3, 4] and StockMovement.objects.count() == 3
    # Restricción por sección y por permiso.
    sup = w.client(w.supervisor)
    assert sup.get("/api/imports/").status_code == 403
    w.supervisor.roles.first().permissions.append("imports.run")
    w.supervisor.roles.first().save()


def test_import_templates_and_other_entities(world):
    w = world
    c = w.client(w.admin)
    r = c.get("/api/imports/products/?output=xlsx")
    ws = load_workbook(io.BytesIO(r.content)).active
    assert r.status_code == 200 and ws["A1"].value == "Identificador interno"
    assert c.get("/api/imports/stock/?output=csv").content.decode("utf-8-sig").startswith("Identificador interno del producto;")
    r = c.post("/api/imports/suppliers/", {"file": csv_file("Razón social,RUT,Correo\nLab Sur SpA,76.222.222-2,x@sur.cl\n"), "commit": "1"}, format="multipart")
    assert r.data["committed"] and r.data["created"] == 1
    r = c.post("/api/imports/locations/", {"file": csv_file("Código;Nombre;Sección;Tipo;Código de ubicación superior\nBM-X;Estante X;BM;Estantería;\nBM-X1;Bandeja 1;BM;Bandeja;BM-X\n"), "commit": "1"}, format="multipart")
    assert r.data["committed"] and r.data["created"] == 2, r.data
    r = c.post("/api/imports/prices/", {"file": csv_file("Código;Precio;Moneda\nP-001;99;USD\n"), "commit": "1"}, format="multipart")
    w.product.refresh_from_db()
    assert r.data["updated"] == 1 and (w.product.reference_price, w.product.currency) == (99, "USD")
    assert [e["code"] for e in w.client(w.admin).get("/api/imports/").data][:2] == ["categories", "brands"]


# ------------------------------------------------------------------ informes

def test_reports_formats_scope_and_permissions(world):
    w = world
    w.receive("A1", 5, expiry=10)
    w.receive("B1", 2, expiry=-3, location=w.loc_b)
    services.consume(user=w.admin, lot=Lot.objects.get(lot_number="B1"), location=w.loc_b, quantity=1,
                     reason=w.reason_for("vencimiento"))
    adm, sup, op = w.client(w.admin), w.client(w.supervisor), w.client(w.operator)
    assert op.get("/api/reports/").status_code == 403                      # el operador no tiene reports.view
    codes = [r["code"] for r in sup.get("/api/reports/").data]
    assert "inventory" in codes and "user_audit" not in codes and "inventory_valued" in codes
    assert sup.get("/api/reports/user_audit/").status_code == 404
    r = sup.get("/api/reports/inventory/")
    assert r.data["count"] == 1 and r.data["rows"][0][3] == "A1"            # solo su sección
    assert adm.get("/api/reports/inventory/").data["count"] == 2
    assert adm.get(f"/api/reports/inventory/?section={w.sec_b.id}").data["rows"][0][5] == "Vencido"
    assert adm.get("/api/reports/expiring/?days=30").data["count"] == 1
    assert adm.get("/api/reports/expired/").data["rows"][0][-1] == "3"
    losses = adm.get("/api/reports/losses/").data
    assert losses["rows"][0][4] == "Vencimiento" and losses["count"] == 1   # sin precio no hay fila de total
    assert adm.get("/api/reports/inventory/?section=abc").status_code == 400

    x = adm.get("/api/reports/inventory/?output=xlsx")
    ws = load_workbook(io.BytesIO(x.content)).active
    values = [[c.value for c in row] for row in ws.iter_rows()]
    assert values[0][0] == "Inventario general" and ["Sección", "Código"] == values[5][:2] and values[6][7] == 5
    csv = adm.get("/api/reports/issues/?output=csv").content.decode("utf-8-sig")
    assert csv.splitlines()[0].startswith("Fecha;Tipo;Sección") and "'-1" in csv   # sin inyección de fórmulas
    pdf = adm.get(f"/api/reports/lot_traceability/?output=pdf&lot={Lot.objects.get(lot_number='A1').id}")
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
    assert AuditLog.objects.filter(action="export", entity="report").count() == 3


def test_every_report_runs_in_every_format(world):
    from apps.reports.definitions import REPORTS

    w = world
    lot = w.receive("A1", 5)
    services.consume(user=w.admin, lot=lot, location=w.loc_a, quantity=1, reason=w.reason)
    adm = w.client(w.admin)
    for code in REPORTS:
        for fmt in ("json", "csv", "xlsx", "pdf"):
            r = adm.get(f"/api/reports/{code}/?output={fmt}&lot={lot.id}")
            assert r.status_code == 200, (code, fmt)


# ------------------------------------------------------------------ estadísticas y predicción

def consume_ago(days_ago, **kwargs):
    """Registra un consumo fechado en el pasado (las pruebas necesitan historia)."""
    from unittest import mock

    from django.utils import timezone

    moment = timezone.now() - datetime.timedelta(days=days_ago)
    with mock.patch("django.utils.timezone.now", return_value=moment):
        return services.consume(confirm_duplicate=True, **kwargs)


def test_statistics_are_exact(world):
    w = world
    lot = w.receive("A1", 100, expiry=400)
    lot.unit_price = Decimal("10")
    lot.save()
    for ago, qty in ((40, 6), (35, 4), (5, 10)):
        consume_ago(ago, user=w.operator, lot=lot, location=w.loc_a, quantity=qty, reason=w.reason)
    mistake = services.consume(user=w.operator, lot=lot, location=w.loc_a, quantity=7, reason=w.reason)
    services.reverse_movement(movement=mistake, user=w.admin, justification="error")   # no cuenta como consumo
    services.consume(user=w.supervisor, lot=lot, location=w.loc_a, quantity=2, reason=w.reason_for("deterioro"))
    today = datetime.date.today()
    data = stats.overview(w.admin, {"date_from": str(today - datetime.timedelta(days=59)), "date_to": str(today)})
    assert data["total_consumption"] == 22 and data["days"] == 60
    row = data["products"][0]
    assert row["consumption"] == 22 and row["stock"] == 78 and row["abc"] == "A"
    assert row["daily_average"] == Decimal("0.367") and row["coverage_days"] == 212 and row["turnover"] == Decimal("0.28")
    assert sum(s["quantity"] for s in data["series"]) == 22
    assert {r["user"]: r["quantity"] for r in data["by_user"]} == {"operador": 20, "supervisor": 2}
    assert data["losses"] == [{"reason": "Deterioro", "quantity": 2}]
    assert "rotacion" in data["formulas"]
    assert "consumption_value" not in stats.overview(w.auditor.__class__.objects.get(username="operador"),
                                                     {})["products"][0]
    c = w.client(w.admin)
    assert c.get("/api/stats/?group=week").status_code == 200
    assert w.client(w.operator).get("/api/stats/").status_code == 403


def test_forecast_is_explainable_and_flags_limited_history(world):
    w = world
    from apps.catalog.models import ProductSupplier, Supplier
    sup = Supplier.objects.create(legal_name="Proveedor Plazo", lead_time_days=20)
    ProductSupplier.objects.create(product=w.product, supplier=sup, is_preferred=True)
    soon = w.receive("SOON", 45, expiry=20)
    w.receive("LATER", 10, expiry=300)
    for ago in range(1, 41):                                             # 1 unidad diaria durante 40 días
        consume_ago(ago, user=w.operator, lot=soon, location=w.loc_a, quantity=1, reason=w.reason)
    item = stats.forecast(w.admin, {})["items"][0]
    assert item["daily_average"] == pytest.approx(1.0, abs=0.03) and item["reliability"] == "normal"
    assert item["lead_time_days"] == 20 and item["stock"] == 15 and item["coverage_days"] in (15, 16)
    data = w.client(w.admin).get("/api/forecast/").data["items"][0]
    assert data["coverage_days"] is not None and data["depletion_date"] and "Consumo promedio" in data["explanation"]
    assert data["recommended_quantity"] > 0 and data["needs_order"] is True

    from apps.catalog.models import Product
    new = Product.objects.create(internal_code="P-NEW", name="Nuevo", unit=w.unit)
    fresh = w.receive("N1", 50, expiry=30, product=new)
    services.consume(user=w.operator, lot=fresh, location=w.loc_a, quantity=1, reason=w.reason)
    item = next(i for i in stats.forecast(w.admin, {})["items"] if i["internal_code"] == "P-NEW")
    assert item["reliability"] == "limitada" and "No configurado" in item["explanation"]
    assert item["expiry_risk_quantity"] > 15                              # 49 unidades, 30 días, 1/día


# ------------------------------------------------------------------ tokens de API

def test_api_tokens_are_scoped_hashed_and_revocable(world):
    from rest_framework.test import APIClient

    w = world
    w.receive("A1", 3)
    adm = w.client(w.admin)
    assert adm.post("/api/api-tokens/", {"name": "x", "scopes": ["users.manage"]}, format="json").status_code == 400
    assert adm.post("/api/api-tokens/", {"name": "x", "scopes": []}, format="json").status_code == 400
    r = adm.post("/api/api-tokens/", {"name": "LIS", "scopes": ["inventory.view", "products.view"]}, format="json")
    assert r.status_code == 201 and r.data["key"].startswith("lsk_")
    key = r.data["key"]
    token = ApiToken.objects.get()
    assert key not in (token.key_hash, token.prefix) and "key" not in adm.get("/api/api-tokens/").data[0]

    api = APIClient()
    api.credentials(HTTP_AUTHORIZATION=f"Bearer {key}")
    assert api.get("/api/stock/").data["count"] == 1
    assert api.get("/api/products/").status_code == 200
    assert api.get("/api/movements/").status_code == 403                  # permiso no otorgado al token
    assert api.post("/api/products/", {"internal_code": "Z", "name": "Z", "unit": w.unit.id}, format="json").status_code == 403
    assert api.get("/api/users/").status_code == 403 and api.get("/api/api-tokens/").status_code == 403
    bad = APIClient()
    bad.credentials(HTTP_AUTHORIZATION="Bearer lsk_falso")
    assert bad.get("/api/stock/").status_code == 401
    assert adm.patch(f"/api/api-tokens/{token.id}/", {"is_active": False}, format="json").status_code == 200
    assert api.get("/api/stock/").status_code == 401
    assert w.client(w.supervisor).get("/api/api-tokens/").status_code == 403


# ------------------------------------------------------------------ respaldos

def test_backup_is_created_verified_and_restorable(world, settings, tmp_path):
    import subprocess

    w = world
    settings.BACKUP_DIR = str(tmp_path)
    w.receive("A1", 3)
    c = w.client(w.admin)
    r = c.post("/api/backups/run/")
    assert r.status_code == 201 and r.data["status"] == "ok" and len(r.data["sha256"]) == 64
    dump = tmp_path / r.data["filename"]
    assert dump.stat().st_size == r.data["size_bytes"] > 0 and (tmp_path / (r.data["filename"] + ".sha256")).exists()
    listing = subprocess.run(["pg_restore", "--list", str(dump)], capture_output=True, check=True).stdout.decode()
    assert "TABLE DATA public inventory_stockmovement" in listing
    assert c.post(f"/api/backups/{r.data['id']}/verify/").data["ok"] is True
    dump.write_bytes(dump.read_bytes()[:-20] + b"x" * 20)
    assert c.post(f"/api/backups/{r.data['id']}/verify/").data["ok"] is False
    assert w.client(w.supervisor).get("/api/backups/").status_code == 403


def test_failed_backup_is_recorded_and_notified(world, settings):
    settings.BACKUP_DIR = "/proc/no-se-puede-escribir"
    record = backups.run_backup(kind="scheduled")
    assert record.status == "failed" and record.error
    assert Notification.objects.filter(user=world.admin, kind="backup_failed").count() == 1


def test_backup_retention(world, settings, tmp_path):
    from django.utils import timezone

    from apps.core.models import SystemSetting

    settings.BACKUP_DIR = str(tmp_path)
    SystemSetting.put("backup_retention_days", 7)
    old = backups.run_backup()
    BackupRecord.objects.filter(pk=old.pk).update(created_at=timezone.now() - datetime.timedelta(days=8))
    new = backups.run_backup()
    old.refresh_from_db()
    assert old.purged and not (tmp_path / old.filename).exists() and (tmp_path / new.filename).exists()
