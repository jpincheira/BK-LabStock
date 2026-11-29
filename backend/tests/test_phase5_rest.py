import datetime
import io
import shutil
from decimal import Decimal
from pathlib import Path
from unittest import mock

import pytest
from django.utils import timezone
from openpyxl import Workbook

from apps.accounts.models import User
from apps.core import backups, importer
from apps.core.models import BackupRecord, OptionItem, OptionList
from apps.inventory import services
from apps.inventory.models import Lot
from apps.reports.stats import forecast

pytestmark = pytest.mark.django_db


def upload(rows, name="datos.xlsx"):
    wb = Workbook()
    ws = wb.active
    for r in rows:
        ws.append(r)
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    buf.name = name
    buf.size = len(buf.getvalue())
    return buf


def test_import_users(world):
    w = world
    rows = [["Usuario", "Correo", "Nombre", "Apellido", "Roles", "Secciones", "Contraseña inicial"],
            ["mperez", "mperez@lab.cl", "María", "Pérez", "Usuario operador", "BM", "Clave-segura-2026"],
            ["jsoto", "jsoto@lab.cl", "Juan", "Soto", "Jefe de sección o supervisor", "BM, MIC", ""],
            ["malo", "no-es-correo", "", "", "", "", ""],
            ["root2", "", "", "", "Superadministrador", "", ""]]
    preview = importer.run("users", upload(rows), user=w.supervisor)
    assert {e["row"] for e in preview["errors"]} == {4, 5}  # correo inválido; superadmin solo por superusuario
    assert not User.objects.filter(username="mperez").exists()  # la vista previa no guarda
    ok = importer.run("users", upload(rows[:3]), user=w.admin, commit=True)
    assert ok["created"] == 2 and not ok["errors"]
    m = User.objects.get(username="mperez")
    assert m.check_password("Clave-segura-2026") and m.roles.get().code == "operator" and m.default_section == w.sec_a
    j = User.objects.get(username="jsoto")
    assert not j.has_usable_password() and j.sections.count() == 2
    weak = importer.run("users", upload([rows[0], ["x1", "", "", "", "", "", "123"]]), user=w.admin)
    assert "Contraseña" in weak["errors"][0]["message"]
    assert "••••" in str(importer.run("users", upload(rows[:2]), user=w.admin).get("preview", ""))


def test_import_lots_without_stock(world):
    w = world
    rows = [["Producto", "Lote", "Vencimiento", "Estado"],
            ["P-001", "PRE-1", "31-12-2030", "En cuarentena"],
            ["P-001", "PRE-2", "31-12-2030", ""],
            ["P-999", "X", "31-12-2030", ""]]
    preview = importer.run("lots", upload(rows), user=w.admin)
    assert [e["row"] for e in preview["errors"]] == [4]
    importer.run("lots", upload(rows[:3]), user=w.admin, commit=True)
    lot = Lot.objects.get(lot_number="PRE-1")
    assert lot.quality_status == "quarantine" and lot.internal_code.startswith("L") and not lot.balances.exists()
    assert Lot.objects.get(lot_number="PRE-2").quality_status == "approved"


def test_consumption_by_equipment(world):
    w = world
    lst = OptionList.objects.get(code="equipos")
    eq = OptionItem.objects.create(option_list=lst, code="cobas", label="Cobas 6800")
    lot = w.receive("EQ", 10)
    r = w.client(w.operator).post("/api/consume/", {"lot": lot.id, "location": w.loc_a.id, "quantity": "2",
                                                   "reason": w.reason.id, "equipment": eq.id}, format="json")
    assert r.status_code in (200, 201), r.data
    assert r.data["equipment_label"] == "Cobas 6800"
    bad = w.client(w.operator).post("/api/consume/", {"lot": lot.id, "location": w.loc_a.id, "quantity": "1",
                                                     "reason": w.reason.id, "equipment": w.reason.id}, format="json")
    assert bad.status_code == 400
    rep = w.client(w.admin).get("/api/reports/consumption_by_equipment/").data
    assert rep["rows"][0][:2] == ["Cobas 6800", "Biología Molecular"] and rep["rows"][0][3] == "2"
    stats = w.client(w.admin).get("/api/stats/").data
    assert stats["by_equipment"][0]["equipment"] == "Cobas 6800"


def test_forecast_seasonality(world):
    w = world
    lot = w.receive("SE", 5000, expiry=900)
    now = timezone.now()
    # Un año de historia: 1 unidad diaria salvo un pico de 5 diarias en el período equivalente del año pasado.
    for days_ago in range(400, 1, -3):
        qty = 15 if 365 - 44 <= days_ago <= 365 else 3
        with mock.patch("django.utils.timezone.now", return_value=now - datetime.timedelta(days=days_ago)):
            services.consume(user=w.admin, lot=lot, location=w.loc_a, quantity=qty, reason=w.reason)
    item = next(i for i in forecast(w.admin, {})["items"] if i["product"] == w.product.id)
    assert item["seasonal_factor"] > 1.5 and "Estacionalidad" in item["explanation"]


@pytest.mark.skipif(shutil.which("pg_dump") is None, reason="requiere pg_dump")
def test_encrypted_backup_with_offsite_copy(world, settings, tmp_path):
    settings.BACKUP_DIR = str(tmp_path / "backups")
    settings.BACKUP_OFFSITE_PATH = str(tmp_path / "offsite")
    settings.BACKUP_PASSPHRASE = "frase-de-prueba-larga-2026"
    settings.MEDIA_ROOT = tmp_path / "media"
    (tmp_path / "offsite").mkdir()
    record = backups.run_backup(kind="manual")
    assert record.status == "ok", record.error
    assert record.encrypted and record.filename.endswith(".dump.enc") and record.offsite_status == "ok"
    local = Path(settings.BACKUP_DIR) / record.filename
    assert (tmp_path / "offsite" / record.filename).read_bytes() == local.read_bytes()
    assert not (Path(settings.BACKUP_DIR) / record.filename[:-4]).exists()  # no queda el archivo sin cifrar
    assert backups.verify(record)[0]
    out = io.BytesIO()
    with open(local, "rb") as fh:
        backups.decrypt_stream(fh, out, settings.BACKUP_PASSPHRASE)
    assert out.getvalue().startswith(b"PGDMP")
    settings.BACKUP_PASSPHRASE = "otra-frase-distinta-123"
    ok, msg = backups.verify(record)
    assert not ok and "descifrar" in msg
    # Carpeta externa no disponible: el respaldo local es válido y se notifica el fallo de la copia
    settings.BACKUP_PASSPHRASE = ""
    settings.BACKUP_OFFSITE_PATH = str(tmp_path / "no-existe")
    r2 = backups.run_backup(kind="manual")
    assert r2.status == "ok" and r2.offsite_status == "failed" and not r2.encrypted
