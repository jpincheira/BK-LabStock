"""Recepción por escaneo: los 26 criterios de aceptación de la solicitud (sección 19)."""
import uuid
from decimal import Decimal

import pytest

from apps.catalog.models import Brand, Product, ProductUnit, UnitOfMeasure
from apps.core.models import AuditLog, SystemSetting
from apps.inventory.models import Lot, StockBalance, StockMovement
from apps.receiving.models import BarcodeFormatRule, ProductCode, ReceptionDraft, ReceptionLog, ScanEvent

from .conftest import days

GS = "\x1d"
GTIN = "08806132101521"  # GTIN del ejemplo 1 (dígito de control válido)


def gs1(lot="H731B", expiry=None, mfg=None, serial=None, gtin=GTIN):
    """Código GS1 con separadores, como lo envía un lector configurado correctamente."""
    exp = (expiry or days(300)).strftime("%y%m%d")
    code = "]d2" + f"01{gtin}17{exp}"
    if mfg:
        code += f"11{mfg.strftime('%y%m%d')}"
    code += f"10{lot}"
    if serial:
        code += f"{GS}21{serial}"
    return code


@pytest.fixture
def rx(world):
    SystemSetting.put("reception_duplicate_ms", 0)
    ProductCode.objects.create(product=world.product, code=GTIN, kind="gtin")
    world.product.catalog_number = "REF-PCR"
    world.product.brand = Brand.objects.create(name="Marca A")
    world.product.save()
    world.api = world.client(world.supervisor)
    return world


def new_draft(api, **data):
    r = api.post("/api/reception-drafts/", data, format="json")
    assert r.status_code == 201, r.data
    return r.data


def scan(api, draft, code, **extra):
    r = api.post(f"/api/reception-drafts/{draft['id']}/scan/", {"code": code, "client_id": str(uuid.uuid4()), **extra},
                 format="json")
    assert r.status_code in (200, 201), r.data
    return r.data


def detail(api, draft):
    return api.get(f"/api/reception-drafts/{draft['id']}/").data


def stock(world):
    return sum((b.quantity for b in StockBalance.objects.filter(product=world.product)), Decimal(0))


# 1–6 ------------------------------------------------------------------------------------------------------------

def test_01_06_valid_gs1_extracts_data_and_recognizes_product(rx):
    d = new_draft(rx.api, section=rx.sec_a.pk, default_location=rx.loc_a.pk)
    mfg = days(-30)
    r = scan(rx.api, d, gs1(lot="L-100", expiry=days(400), mfg=mfg))
    assert r["status"] == "counted" and r["feedback"] == "ok"
    ln = r["line"]
    assert ln["product"] == rx.product.pk and ln["match_method"] == "gtin"
    assert ln["gtin"] == GTIN and ln["lot_number"] == "L-100"
    assert ln["expiry_date"] == days(400).isoformat() and ln["manufacture_date"] == mfg.isoformat()
    assert ln["brand"] == "Marca A" and ln["catalog_number"] == "REF-PCR"
    assert ln["location"] == rx.loc_a.pk and ln["quantity"] == "1.000" and ln["state"] == "ok"
    assert r["scan"]["symbology"] == "GS1 DataMatrix"


def test_legacy_manufacturer_barcode_is_still_recognized(rx):
    d = new_draft(rx.api, default_location=rx.loc_a.pk)
    ProductCode.objects.all().delete()
    rx.product.manufacturer_barcode = "8806132101521"  # GTIN-13 guardado sin el cero inicial
    rx.product.save()
    assert scan(rx.api, d, gs1())["line"]["product"] == rx.product.pk


# 7–8 ------------------------------------------------------------------------------------------------------------

def test_07_ten_scans_same_lot_one_row_quantity_ten(rx):
    d = new_draft(rx.api, default_location=rx.loc_a.pk)
    for _ in range(10):
        scan(rx.api, d, gs1(lot="A1"))
    data = detail(rx.api, d)
    assert len(data["lines"]) == 1 and Decimal(data["lines"][0]["quantity"]) == 10
    assert data["summary"]["scans"] == 10 and data["summary"]["units"] == "10"
    assert stock(rx) == 0  # escanear no modifica las existencias
    # Al recargar: sin proveedor no aparece texto basura y se conoce la fila del último escaneo.
    assert data["supplier_name"] is None
    assert data["last_scan"]["line"] == data["lines"][0]["id"]


def test_08_same_product_different_lots_new_rows(rx):
    d = new_draft(rx.api, default_location=rx.loc_a.pk)
    scan(rx.api, d, gs1(lot="A1"))
    scan(rx.api, d, gs1(lot="B2"))
    scan(rx.api, d, gs1(lot="A1"))
    scan(rx.api, d, gs1(lot="A1", expiry=days(500)))
    lines = detail(rx.api, d)["lines"]
    assert [(ln["lot_number"], Decimal(ln["quantity"])) for ln in lines] == [("A1", 2), ("B2", 1), ("A1", 1)]


def test_quantity_ais_do_not_multiply_units(rx):
    d = new_draft(rx.api, default_location=rx.loc_a.pk)
    rx.product.tests_per_kit = 96
    rx.product.save()
    r = scan(rx.api, d, f"]C1010880613210152117{days(300):%y%m%d}3720{GS}10LX")
    assert Decimal(r["line"]["quantity"]) == 1


# 9–11 -----------------------------------------------------------------------------------------------------------

def test_09_11_unknown_product_associate_and_recognize_later(rx):
    d = new_draft(rx.api, default_location=rx.loc_a.pk)
    other = "07802820005103"
    r = scan(rx.api, d, gs1(gtin=other, lot="Z9"))
    ln = r["line"]
    assert ln["state"] == "unknown_product" and ln["product"] is None and r["feedback"] == "error"
    assert ln["lot_number"] == "Z9"  # lo extraído se conserva
    s = rx.api.get(f"/api/reception-drafts/{d['id']}/summary/").data
    assert s["can_confirm"] is False
    # Operador sin permiso de catálogo no puede asociar permanentemente.
    r = rx.api.post(f"/api/reception-drafts/{d['id']}/lines/{ln['id']}/identify/",
                    {"product": rx.product.pk, "associate": True}, format="json")
    assert r.status_code == 403
    admin = rx.client(rx.admin)
    d2 = new_draft(admin, default_location=rx.loc_a.pk)
    ln2 = scan(admin, d2, gs1(gtin=other, lot="Z9"))["line"]
    r = admin.post(f"/api/reception-drafts/{d2['id']}/lines/{ln2['id']}/identify/",
                   {"product": rx.product.pk, "associate": True, "kind": "gtin_alt", "packaging": "box"}, format="json")
    assert r.status_code == 200, r.data
    assert r.data["line"]["product"] == rx.product.pk and r.data["line"]["state"] == "ok"
    code = ProductCode.objects.get(normalized=other)
    assert code.product == rx.product and code.kind == "gtin_alt" and code.packaging == "box"
    # 11: un ingreso posterior lo reconoce automáticamente.
    d3 = new_draft(rx.api, default_location=rx.loc_a.pk)
    assert scan(rx.api, d3, gs1(gtin=other, lot="Z9"))["line"]["product"] == rx.product.pk


def test_unknown_code_pending_identification_blocks_confirmation(rx):
    d = new_draft(rx.api, default_location=rx.loc_a.pk)
    ln = scan(rx.api, d, "XYZ-NO-EXISTE")["line"]
    assert ln["state"] == "unknown_code"
    r = rx.api.post(f"/api/reception-drafts/{d['id']}/lines/{ln['id']}/pending/")
    assert r.data["line"]["pending_identification"] is True
    r = rx.api.post(f"/api/reception-drafts/{d['id']}/confirm/", {"confirm_key": "k1"}, format="json")
    assert r.status_code == 400 and "Fila 1" in r.data["detail"]
    # Cancelar la lectura la quita de la lista.
    sc = rx.api.get(f"/api/reception-drafts/{d['id']}/scans/").data[0]
    rx.api.post(f"/api/reception-drafts/{d['id']}/scans/{sc['id']}/delete/", {"cancel": True}, format="json")
    assert detail(rx.api, d)["lines"] == []
    assert ScanEvent.objects.get(pk=sc["id"]).status == "cancelled"


def test_same_code_cannot_be_active_in_two_products(rx):
    other = Product.objects.create(internal_code="P-002", name="Otro", unit=rx.unit)
    admin = rx.client(rx.admin)
    r = admin.post("/api/product-codes/", {"product": other.pk, "code": GTIN, "kind": "gtin_alt"}, format="json")
    assert r.status_code == 400 and "ya está asociado" in r.data["detail"]
    r = admin.post("/api/product-codes/", {"product": other.pk, "code": "08806132101522", "kind": "gtin_alt"},
                   format="json")
    assert r.status_code == 400 and "Dígito de control" in r.data["detail"]
    code = ProductCode.objects.get(normalized=GTIN)
    r = admin.patch(f"/api/product-codes/{code.pk}/", {"is_active": False}, format="json")
    assert r.status_code == 200 and r.data["is_active"] is False
    r = admin.post("/api/product-codes/", {"product": other.pk, "code": GTIN, "kind": "gtin"}, format="json")
    assert r.status_code == 201
    r = admin.delete(f"/api/product-codes/{code.pk}/")
    assert r.status_code == 204
    assert AuditLog.objects.filter(action="product_code_deleted").exists()


# 12–16 ----------------------------------------------------------------------------------------------------------

def test_12_14_corrections_are_logged_with_original_and_new_values(rx):
    d = new_draft(rx.api, default_location=rx.loc_a.pk)
    ln = scan(rx.api, d, gs1(lot="MAL", expiry=days(300)))["line"]
    url = f"/api/reception-drafts/{d['id']}/lines/{ln['id']}/"
    r = rx.api.patch(url, {"lot_number": "BIEN", "expiry_date": days(350).isoformat(), "quantity": "4",
                           "observations": "Caja golpeada"}, format="json")
    assert r.status_code == 200
    assert r.data["line"]["lot_number"] == "BIEN" and Decimal(r.data["line"]["quantity"]) == 4
    entry = ReceptionLog.objects.get(draft_id=d["id"], action="edit")
    assert entry.changes["lot_number"] == ["MAL", "BIEN"]
    assert entry.changes["expiry_date"] == [days(300).isoformat(), days(350).isoformat()]
    r = rx.api.post(url + "adjust/", {"delta": 1}, format="json")
    assert Decimal(r.data["line"]["quantity"]) == 5
    r = rx.api.post(url + "adjust/", {"delta": -1}, format="json")
    assert Decimal(r.data["line"]["quantity"]) == 4
    assert not ProductCode.objects.filter(code="BIEN").exists()  # el catálogo no se toca
    assert Product.objects.get(pk=rx.product.pk).catalog_number == "REF-PCR"


def test_15_16_delete_row_and_undo_last_scan(rx):
    d = new_draft(rx.api, default_location=rx.loc_a.pk)
    scan(rx.api, d, gs1(lot="A1"))
    scan(rx.api, d, gs1(lot="A1"))
    scan(rx.api, d, gs1(lot="B2"))
    r = rx.api.post(f"/api/reception-drafts/{d['id']}/undo/")
    assert r.data["line"] is None  # la fila B2 quedó en cero y se quitó
    r = rx.api.post(f"/api/reception-drafts/{d['id']}/undo/")
    assert Decimal(r.data["line"]["quantity"]) == 1
    lines = detail(rx.api, d)["lines"]
    assert [(x["lot_number"], Decimal(x["quantity"])) for x in lines] == [("A1", 1)]
    rx.api.delete(f"/api/reception-drafts/{d['id']}/lines/{lines[0]['id']}/")
    assert detail(rx.api, d)["lines"] == []
    statuses = list(ScanEvent.objects.filter(draft_id=d["id"]).order_by("seq").values_list("status", flat=True))
    assert statuses == ["deleted", "undone", "undone"]  # el historial individual se conserva


def test_delete_individual_scan_and_clear(rx):
    d = new_draft(rx.api, default_location=rx.loc_a.pk)
    first = scan(rx.api, d, gs1(lot="A1"))["scan"]
    scan(rx.api, d, gs1(lot="A1"))
    rx.api.post(f"/api/reception-drafts/{d['id']}/scans/{first['id']}/delete/")
    assert Decimal(detail(rx.api, d)["lines"][0]["quantity"]) == 1
    rx.api.post(f"/api/reception-drafts/{d['id']}/clear/")
    assert detail(rx.api, d)["lines"] == []


# 17 -------------------------------------------------------------------------------------------------------------

def test_17_duplicate_serial_is_blocked_until_authorized(rx):
    d = new_draft(rx.api, default_location=rx.loc_a.pk)
    code = gs1(lot="S1", serial="SN-0001")
    assert scan(rx.api, d, code)["status"] == "counted"
    r = scan(rx.api, d, code)
    assert r["status"] == "serial_duplicate" and r["feedback"] == "error" and r["can_authorize"] is True
    assert Decimal(detail(rx.api, d)["lines"][0]["quantity"]) == 1
    # Otra unidad con otro número de serie sí se cuenta, en su propia fila.
    scan(rx.api, d, gs1(lot="S1", serial="SN-0002"))
    assert len(detail(rx.api, d)["lines"]) == 2
    # Operador sin permiso no puede autorizar.
    op = rx.client(rx.operator)
    r = op.post(f"/api/reception-drafts/{d['id']}/scan/", {"code": code, "authorize_serial": True}, format="json")
    assert r.status_code == 403
    r = scan(rx.api, d, code, authorize_serial=True, justification="Etiqueta duplicada por el fabricante")
    assert r["status"] == "counted"
    assert ScanEvent.objects.filter(draft_id=d["id"], status="blocked").count() == 1


def test_serial_received_in_previous_confirmed_reception_is_detected(rx):
    d = new_draft(rx.api, default_location=rx.loc_a.pk)
    scan(rx.api, d, gs1(lot="S1", serial="SN-9"))
    assert rx.api.post(f"/api/reception-drafts/{d['id']}/confirm/", {"confirm_key": "a"}, format="json").status_code == 201
    d2 = new_draft(rx.api, default_location=rx.loc_a.pk)
    r = scan(rx.api, d2, gs1(lot="S1", serial="SN-9"))
    assert r["status"] == "serial_duplicate" and "ya ingresado" in r["message"]


def test_reader_double_read_is_ignored_but_recorded(rx):
    SystemSetting.put("reception_duplicate_ms", 5000)
    d = new_draft(rx.api, default_location=rx.loc_a.pk)
    scan(rx.api, d, gs1(lot="A1"))
    r = scan(rx.api, d, gs1(lot="A1"))
    assert r["status"] == "ignored_duplicate"
    assert Decimal(detail(rx.api, d)["lines"][0]["quantity"]) == 1
    r = scan(rx.api, d, gs1(lot="A1"), force_duplicate=True)  # «Contar de todos modos»
    assert Decimal(r["line"]["quantity"]) == 2


def test_repeated_request_from_frontend_is_idempotent(rx):
    d = new_draft(rx.api, default_location=rx.loc_a.pk)
    body = {"code": gs1(lot="A1"), "client_id": "abc-123"}
    rx.api.post(f"/api/reception-drafts/{d['id']}/scan/", body, format="json")
    r = rx.api.post(f"/api/reception-drafts/{d['id']}/scan/", body, format="json")
    assert r.data["status"] == "replay"
    assert Decimal(detail(rx.api, d)["lines"][0]["quantity"]) == 1


# 18–20 ----------------------------------------------------------------------------------------------------------

def test_18_proprietary_rule_from_settings(rx):
    admin = rx.client(rx.admin)
    rule = {"manufacturer": "Fabricante X", "name": "Lote + referencia", "mode": "positions", "min_length": 17,
            "max_length": 17, "regex": r"\d{6}.\d{10}", "lot_start": 1, "lot_end": 6, "ref_start": 8, "ref_end": 17,
            "priority": 10, "samples": ["116470?2500013959"]}
    sim = admin.post("/api/barcode-rules/simulate/", {"rule": rule, "code": "116470?2500013959"}, format="json").data
    assert sim["rule_matches"] and sim["rule_result"]["data"]["lot"] == "116470"
    assert rx.api.post("/api/barcode-rules/", rule, format="json").status_code == 403  # requiere barcodes.manage
    r = admin.post("/api/barcode-rules/", rule, format="json")
    assert r.status_code == 201 and r.data["version"] == 1
    rx.product.catalog_number = "2500013959"
    rx.product.save()
    d = new_draft(rx.api, default_location=rx.loc_a.pk)
    ln = scan(rx.api, d, "116470?2500013959")["line"]
    assert ln["interpretation"]["content"] == "rule" and ln["lot_number"] == "116470"
    assert ln["product"] == rx.product.pk and ln["match_method"] == "reference"
    ev = ScanEvent.objects.get(draft_id=d["id"])
    assert ev.rule_id == r.data["id"] and ev.rule_version == 1
    # Versiones y contradicciones.
    r2 = admin.patch(f"/api/barcode-rules/{r.data['id']}/", {"priority": 20}, format="json")
    assert r2.data["version"] == 2
    assert len(admin.get(f"/api/barcode-rules/{r.data['id']}/versions/").data) == 2
    clash = {**rule, "name": "Otra", "priority": 20, "lot_start": 1, "lot_end": 5}
    r3 = admin.post("/api/barcode-rules/", clash, format="json")
    assert r3.status_code == 400 and "Contradicción" in r3.data["detail"]
    assert BarcodeFormatRule.objects.count() == 1


def test_19_separators_are_processed(rx):
    d = new_draft(rx.api, default_location=rx.loc_a.pk)
    code = f"]C1010880613210152110LOT{GS}17{days(300):%y%m%d}21S{GS}91INFO"
    ln = scan(rx.api, d, code)["line"]
    assert (ln["lot_number"], ln["serial_number"], ln["state"]) == ("LOT", "S", "ok")
    assert any(e["ai"] == "91" for e in ln["extra"])


def test_20_ambiguous_code_requires_review_and_can_be_resolved(rx):
    d = new_draft(rx.api, default_location=rx.loc_a.pk)
    r = scan(rx.api, d, "010880613210152110H731B17270726")  # ejemplo 1, sin separadores
    ln = r["line"]
    assert ln["state"] == "review" and ln["lot_number"] == "" and r["feedback"] == "warning"
    assert ln["product"] == rx.product.pk  # el GTIN es inequívoco
    assert len(ln["interpretation"]["candidates"]) == 2
    # Una segunda lectura idéntica va a la misma fila.
    ln = scan(rx.api, d, "010880613210152110H731B17270726")["line"]
    assert Decimal(ln["quantity"]) == 2
    r = rx.api.post(f"/api/reception-drafts/{d['id']}/lines/{ln['id']}/resolve/", {"index": 0}, format="json")
    ln = r.data["line"]
    assert (ln["lot_number"], ln["expiry_date"], ln["state"]) == ("H731B", "2027-07-26", "ok")
    # Las lecturas siguientes del mismo código heredan la interpretación elegida.
    ln = scan(rx.api, d, "010880613210152110H731B17270726")["line"]
    assert Decimal(ln["quantity"]) == 3 and ln["lot_number"] == "H731B"


def test_remembered_interpretation_applies_to_future_receptions(rx):
    admin = rx.client(rx.admin)
    d = new_draft(admin, default_location=rx.loc_a.pk)
    ln = scan(admin, d, "010880613210152110H731B17270726")["line"]
    admin.post(f"/api/reception-drafts/{d['id']}/lines/{ln['id']}/resolve/", {"index": 0, "remember": True},
               format="json")
    d2 = new_draft(rx.api, default_location=rx.loc_a.pk)
    ln = scan(rx.api, d2, "010880613210152110H731B17270726")["line"]
    assert ln["lot_number"] == "H731B" and ln["state"] == "ok"
    assert any(m["code"] == "remembered" for m in ln["messages"])


def test_reinterpret_corrected_code_keeps_original(rx):
    d = new_draft(rx.api, default_location=rx.loc_a.pk)
    bad = "0108053172930011102026I10’H1122028032050"  # ejemplo 3
    ln = scan(rx.api, d, bad)["line"]
    assert ln["state"] in ("unknown_product", "review")
    r = rx.api.post(f"/api/reception-drafts/{d['id']}/lines/{ln['id']}/reinterpret/", {"code": gs1(lot="OK1")},
                    format="json")
    ln = r.data["line"]
    assert ln["raw_code"] == bad and ln["interpretation"]["corrected_from"] == bad
    assert ln["lot_number"] == "OK1" and ln["product"] == rx.product.pk
    assert ReceptionLog.objects.filter(draft_id=d["id"], action="correct_code").exists()


# 21 -------------------------------------------------------------------------------------------------------------

def test_21_draft_survives_reload_and_is_private(rx):
    d = new_draft(rx.api, default_location=rx.loc_a.pk, document_number="GD-1")
    scan(rx.api, d, gs1(lot="A1"))
    fresh = rx.client(rx.supervisor)  # otra sesión del navegador
    pending = fresh.get("/api/reception-drafts/", {"status": "open"}).data["results"]
    assert [x["number"] for x in pending] == [d["number"]]
    again = detail(fresh, d)
    assert again["document_number"] == "GD-1" and len(again["lines"]) == 1
    # Otro usuario sin el permiso de gestionar borradores no lo ve ni lo modifica.
    from apps.accounts.models import Role
    role = Role.objects.create(code="receptor", name="Receptor", permissions=["receipts.create"])
    u = rx.user("receptor", "operator", [rx.sec_a])
    u.roles.set([role])
    other = rx.client(u)
    assert other.get(f"/api/reception-drafts/{d['id']}/").status_code == 404
    assert other.post(f"/api/reception-drafts/{d['id']}/scan/", {"code": gs1()}, format="json").status_code == 404
    assert other.get("/api/reception-drafts/").data["results"] == []
    assert rx.client(rx.operator).get(f"/api/reception-drafts/{d['id']}/").status_code == 403  # sin receipts.create


# 22–25 ----------------------------------------------------------------------------------------------------------

def test_22_25_confirm_updates_inventory_once_with_traceability(rx):
    rx.product.requires_quarantine = True
    rx.product.save()
    existing = rx.receive("EXIST", 3, expiry=200)
    d = new_draft(rx.api, default_location=rx.loc_a.pk, document_number="FAC-77")
    for _ in range(3):
        scan(rx.api, d, gs1(lot="NUEVO", expiry=days(400)))
    scan(rx.api, d, gs1(lot="EXIST", expiry=existing.expiry_date))
    before = stock(rx)
    s = rx.api.get(f"/api/reception-drafts/{d['id']}/summary/").data
    assert (s["scans"], s["products"], s["lots"], s["units"], s["can_confirm"]) == (4, 1, 2, "4", True)
    r = rx.api.post(f"/api/reception-drafts/{d['id']}/confirm/", {"confirm_key": "K-1"}, format="json")
    assert r.status_code == 201, r.data
    assert r.data["status"] == "confirmed" and len(r.data["receipt_numbers"]) == 1
    assert stock(rx) == before + 4
    new_lot = Lot.objects.get(product=rx.product, lot_number="NUEVO")
    assert new_lot.quality_status == "quarantine"  # reglas de cuarentena vigentes
    assert StockBalance.objects.get(lot=existing).quantity == 4
    mv = StockMovement.objects.filter(lot=new_lot, type="IN").get()
    assert mv.quantity == 3
    # 24: doble clic / reintento: no duplica.
    r2 = rx.api.post(f"/api/reception-drafts/{d['id']}/confirm/", {"confirm_key": "K-1"}, format="json")
    assert r2.status_code == 200 and r2.data["replay"] is True
    assert stock(rx) == before + 4 and StockMovement.objects.filter(lot=new_lot).count() == 1
    assert rx.api.post(f"/api/reception-drafts/{d['id']}/scan/", {"code": gs1()}, format="json").status_code == 400
    # 25: trazabilidad desde el movimiento hasta el código original.
    t = rx.client(rx.auditor).get("/api/reception-trace/", {"movement": mv.pk}).data
    assert t["found"] and t["draft"]["number"] == d["number"]
    assert len(t["scans"]) == 3 and t["scans"][0]["raw_code"] == gs1(lot="NUEVO", expiry=days(400))
    assert AuditLog.objects.filter(action="reception_confirmed").exists()
    assert AuditLog.objects.filter(action="receipt_created").exists()
    assert ReceptionLog.objects.filter(draft_id=d["id"], action="confirm").exists()
    pdf = rx.api.get(f"/api/reception-drafts/{d['id']}/voucher/")
    assert pdf.status_code == 200 and pdf.content[:4] == b"%PDF"


def test_nothing_is_registered_if_any_item_fails(rx):
    d = new_draft(rx.api, default_location=rx.loc_a.pk)
    scan(rx.api, d, gs1(lot="OK"))
    ln = scan(rx.api, d, gs1(lot="SINUBIC"))["line"]
    rx.api.patch(f"/api/reception-drafts/{d['id']}/lines/{ln['id']}/", {"location": None}, format="json")
    r = rx.api.post(f"/api/reception-drafts/{d['id']}/confirm/", {"confirm_key": "x"}, format="json")
    assert r.status_code == 400 and "ubicación" in r.data["detail"]
    assert stock(rx) == 0 and not Lot.objects.filter(lot_number="OK").exists()


def test_multi_section_reception_creates_one_receipt_per_section_atomically(rx):
    admin = rx.client(rx.admin)
    d = new_draft(admin, default_location=rx.loc_a.pk)
    ln = scan(admin, d, gs1(lot="A1"))["line"]
    scan(admin, d, gs1(lot="B1"))
    admin.patch(f"/api/reception-drafts/{d['id']}/lines/{ln['id']}/", {"location": rx.loc_b.pk}, format="json")
    r = admin.post(f"/api/reception-drafts/{d['id']}/confirm/", {"confirm_key": "ms"}, format="json")
    assert r.status_code == 201 and len(r.data["receipt_numbers"]) == 2


def test_expired_and_withdrawn_lots_warn_and_stay_blocked(rx):
    old = rx.receive("RET", 1, expiry=100)
    old.quality_status = "withdrawn"
    old.save()
    d = new_draft(rx.api, default_location=rx.loc_a.pk)
    ln = scan(rx.api, d, gs1(lot="RET", expiry=old.expiry_date))["line"]
    assert ln["state"] == "warning" and any(m["code"] == "lot_blocked" for m in ln["messages"])
    ln = scan(rx.api, d, gs1(lot="VENC", expiry=days(-5)))["line"]
    assert any(m["code"] == "expired" for m in ln["messages"])
    ln = scan(rx.api, d, gs1(lot="CERCA", expiry=days(10)))["line"]
    assert any(m["code"] == "expiring" for m in ln["messages"])
    ln = scan(rx.api, d, gs1(lot="RARO", expiry=days(10), mfg=days(20)))["line"]
    assert ln["state"] == "error" and any(m["code"] == "dates_incoherent" for m in ln["messages"])
    ln = scan(rx.api, d, gs1(lot="RET", expiry=days(999)))["line"]
    assert any(m["code"] == "lot_expiry_mismatch" for m in ln["messages"])


def test_inactive_product_and_presentation_conversion(rx):
    box = UnitOfMeasure.objects.create(code="caja10", name="Caja x10")
    ProductUnit.objects.create(product=rx.product, unit=box, factor=10)
    admin = rx.client(rx.admin)
    r = admin.post("/api/product-codes/", {"product": rx.product.pk, "code": "18806132101528", "kind": "gtin_alt",
                                           "packaging": "box", "unit": box.pk}, format="json")
    assert r.status_code == 201, r.data
    d = new_draft(rx.api, default_location=rx.loc_a.pk)
    ln = scan(rx.api, d, gs1(gtin="18806132101528", lot="CJ"))["line"]
    assert ln["unit_name"] == "Caja x10" and Decimal(ln["quantity"]) == 1
    rx.api.post(f"/api/reception-drafts/{d['id']}/confirm/", {"confirm_key": "c"}, format="json")
    assert StockBalance.objects.get(lot__lot_number="CJ").quantity == 10  # conversión configurada y autorizada
    rx.product.is_active = False
    rx.product.save()
    d2 = new_draft(rx.api, default_location=rx.loc_a.pk)
    ln = scan(rx.api, d2, gs1(lot="IN"))["line"]
    assert ln["state"] == "error" and any(m["code"] == "product_inactive" for m in ln["messages"])


# 26 -------------------------------------------------------------------------------------------------------------

def test_26_manual_entry_still_works(rx):
    d = new_draft(rx.api)
    r = rx.api.post(f"/api/reception-drafts/{d['id']}/lines/", {
        "product": rx.product.pk, "lot_number": "MAN-1", "expiry_date": days(200).isoformat(), "quantity": "5",
        "location": rx.loc_a.pk}, format="json")
    assert r.status_code == 201 and r.data["line"]["state"] == "ok" and r.data["line"]["source"] == "manual"
    r = rx.api.post(f"/api/reception-drafts/{d['id']}/confirm/", {"confirm_key": "m"}, format="json")
    assert r.status_code == 201
    assert stock(rx) == 5
    # El registro manual clásico por API también sigue disponible.
    r = rx.api.post("/api/receipts/", {"section": rx.sec_a.pk, "items": [
        {"product": rx.product.pk, "location": rx.loc_a.pk, "lot_number": "MAN-2", "expiry_date": days(200).isoformat(),
         "quantity": "2"}]}, format="json")
    assert r.status_code == 201 and stock(rx) == 7


def test_discard_and_permissions(rx):
    d = new_draft(rx.api, default_location=rx.loc_a.pk)
    scan(rx.api, d, gs1())
    r = rx.api.post(f"/api/reception-drafts/{d['id']}/discard/", {"reason": "error"}, format="json")
    assert r.data["status"] == "discarded"
    assert ReceptionDraft.objects.get(pk=d["id"]).status == "discarded" and stock(rx) == 0
    r = rx.api.post(f"/api/reception-drafts/{d['id']}/confirm/", {"confirm_key": "z"}, format="json")
    assert r.status_code == 400
    assert rx.client(rx.operator).post("/api/reception-drafts/", {}, format="json").status_code == 403
