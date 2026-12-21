import csv
import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from apps.organization.models import LisExchange
from apps.samples.models import Sample
from .test_samples import Lab
from .conftest import days

pytestmark = pytest.mark.django_db


def message(op="RECUPERAR", control="P-101", code="001234"):
    return (f"MSH|^~\\&|LIS||BKLABSTOCK||20261217121500||ZRQ^Z01^ZRQ_Z01|{control}|T|2.5.1\r"
            f"ZRQ|{op}|{code}\r").encode()


def test_bidirectional_test_profile_and_no_side_effects(world, tmp_path):
    lab = Lab(world)
    lab.scan(lab.session(lab.rack()), "001234")
    inbox = tmp_path / "entrada"
    inbox.mkdir()
    def exchange(raw):
        (inbox / "input.hl7").write_bytes(raw)
        call_command("lis_exchange", "--folder", str(tmp_path), "--user", world.admin.username)

    exchange(message())
    out = tmp_path / "salida" / "respuesta-P-101.hl7"
    data = out.read_bytes()
    assert b"\rMSA|AA|P-101\rZLO|RECUPERAR|001234|" in data and b"|A1|" in data
    exchange(message())
    assert out.read_bytes() == data and LisExchange.objects.count() == 1
    exchange(message("UBICACION"))
    exchange(message().replace(b"|T|2.5.1", b"|P|2.5.1"))
    exchange(message(code="OTRA", control="P-102"))
    assert len(list((tmp_path / "rechazados").glob("*.hl7"))) == 3
    exchange(message("UBICACION", "P-103"))
    assert b"|A1|" in (tmp_path / "salida" / "respuesta-P-103.hl7").read_bytes()
    call_command("lis_exchange", "--folder", str(tmp_path), "--user", world.admin.username, "--send-location", "001234")
    assert b"ZLO|AVISO|001234" in next((tmp_path / "salida").glob("aviso-*.hl7")).read_bytes()
    c = world.client(world.admin)
    url = "/api/lis/recovery/"
    assert world.client(world.operator_b).get(url).data == []
    rows = c.get(url).data
    assert len(rows) == 1 and rows[0]["code"] == "001234"
    assert c.post(url, {"id":rows[0]["id"]}, format="json").status_code == 200
    assert not c.get(url).data
    assert Sample.objects.get().status == "stored"


def test_review_export_requires_permission_and_never_overwrites(world, tmp_path):
    world.receive("S01", 3)
    file = tmp_path / "review.csv"
    def run(user):
        call_command("softland_review", "--user", user.username, "--output", str(file),
                     "--start", str(days(-1)), "--end", str(days(1)))
    with pytest.raises(CommandError):
        run(world.operator)
    assert not file.exists()
    run(world.admin)
    rows = list(csv.DictReader(file.read_text(encoding="utf-8-sig").splitlines(), delimiter=";"))
    assert len(rows) == 1 and rows[0]["Lote"] == "S01" and float(rows[0]["CantidadFirmada"]) == 3
    with pytest.raises(CommandError):
        run(world.admin)
