"""Motor de interpretación de códigos de barras: los seis ejemplos reales y los formatos admitidos."""
import datetime

import pytest

from apps.receiving.barcode import gs1, gtin, rules
from apps.receiving.barcode.interpret import interpret

GS = "\x1d"

# Ejemplos reales entregados por el laboratorio (sección 5 de la solicitud), tal como se recibieron.
EX1 = "010880613210152110H731B17270726"
EX2 = "010087519700643810N27951172708311126022524009052011190"
EX3 = "0108053172930011102026I10’H1122028032050"
EX4 = "116470?2500013959"
EX5 = "010404901609317610I260811AL1727081011260811243400089121692"
EX6 = "01042503175230751026251728060124093046"


def cand(result, **expected):
    """Índice de la primera interpretación posible que contiene todos los datos esperados."""
    for c in result["candidates"]:
        if all(c["data"].get(k) == v for k, v in expected.items()):
            return c["index"]
    return None


# ----------------------------------------------------------------------------------------- los seis ejemplos

def test_example_1_gtin_valid_but_lot_ambiguous_without_separator():
    r = interpret(EX1)
    assert r["content"] == "gs1" and r["raw"] == EX1
    assert r["data"]["gtin"] == "08806132101521" and gtin.has_valid_check_digit("08806132101521")
    assert r["ambiguous"] is True and r["complete"] is False
    # No se asume el lote: el dato común solo contiene el GTIN.
    assert "lot" not in r["data"] and "expiry_date" not in r["data"]
    assert r["candidates_total"] == 2
    assert cand(r, lot="H731B", expiry_date="2027-07-26") == 0  # la más plausible se muestra primero
    assert cand(r, lot="H731B17270726") is not None
    assert any(m["code"] == "ambiguous" for m in r["messages"])
    assert r["has"]["gtin"] and not r["has"]["serial"]


def test_example_2_lot_expiry_manufacture_and_catalog_reference():
    r = interpret(EX2)
    assert r["content"] == "gs1" and r["ambiguous"]
    assert r["data"]["gtin"] == "00875197006438"
    top = r["candidates"][0]["data"]
    assert top["lot"] == "N27951"
    assert top["expiry_date"] == "2027-08-31"
    assert top["manufacture_date"] == "2026-02-25"
    assert top["reference"] == "09052011190"  # AI 240: identificación adicional (n.º de catálogo)
    assert any(e["ai"] == "240" for e in top["extra"])


def test_example_3_typographic_quote_is_not_valid_gs1():
    r = interpret(EX3)
    assert r["raw"] == EX3  # el original se conserva intacto
    assert r["data"]["gtin"] == "08053172930011"
    assert r["is_gs1_valid"] is False
    codes = {m["code"] for m in r["messages"]}
    assert {"typographic", "keyboard_layout", "gs1_charset"} <= codes
    # Ninguna interpretación trae un vencimiento: los datos deben completarse a mano.
    assert all("expiry_date" not in c["data"] for c in r["candidates"])


def test_example_4_proprietary_code_with_question_mark():
    r = interpret(EX4)
    assert r["content"] == "text"  # no es GS1: «11» exigiría una fecha AAMMDD válida
    assert r["is_gs1_valid"] is False
    assert not r["has"]["gtin"] and not r["has"]["lot"]
    codes = {m["code"] for m in r["messages"]}
    assert "keyboard_layout" in codes and "not_gs1" in codes


def test_example_5_lot_expiry_manufacture_and_extra_data():
    r = interpret(EX5)
    assert r["content"] == "gs1" and r["ambiguous"]
    assert r["data"]["gtin"] == "04049016093176"
    i = cand(r, lot="I260811AL", expiry_date="2027-08-10", manufacture_date="2026-08-11")
    assert i is not None and i <= 1
    assert any(e["ai"] == "243" for e in r["candidates"][i]["data"]["extra"])


def test_example_6_short_lot_and_additional_id():
    r = interpret(EX6)
    assert r["content"] == "gs1" and r["ambiguous"]
    assert r["data"]["gtin"] == "04250317523075"
    top = r["candidates"][0]["data"]
    assert (top["lot"], top["expiry_date"], top["reference"]) == ("2625", "2028-06-01", "93046")
    assert cand(r, lot="26251728060124093046") is not None  # lote de 20 caracteres: también es posible


@pytest.mark.parametrize("code", [EX1, EX2, EX3, EX4, EX5, EX6])
def test_every_example_keeps_original_and_reports_structure(code):
    r = interpret(code)
    assert r["raw"] == code
    assert set(r["has"]) == {"gtin", "lot", "expiry_date", "manufacture_date", "serial", "reference", "extra"}
    assert r["symbology"]["source"] == "inferred"  # sin prefijo AIM no se conoce la simbología


# ----------------------------------------------------------------------------------------- separadores y formatos

def test_group_separator_removes_ambiguity_and_aim_prefix_gives_symbology():
    r = interpret("]d2" + "010880613210152110H731B" + GS + "17270726")
    assert r["symbology"] == {"code": "gs1_datamatrix", "name": "GS1 DataMatrix", "source": "aim", "aim": "]d2"}
    assert not r["ambiguous"] and r["complete"]
    assert r["data"]["lot"] == "H731B" and r["data"]["expiry_date"] == "2027-07-26"


def test_fnc1_written_as_text_and_any_order_and_parentheses():
    r = interpret("]C1" + "17270726" + "10H731B<GS>" + "0108806132101521")
    assert r["symbology"]["name"] == "GS1-128"
    assert (r["data"]["gtin"], r["data"]["lot"], r["data"]["expiry_date"]) == ("08806132101521", "H731B", "2027-07-26")
    r = interpret("(01)08806132101521(17)270726(10)H731B(21)SN0001")
    assert r["data"]["serial"] == "SN0001" and not r["ambiguous"]


def test_reader_substitute_for_gs_is_configurable():
    r = interpret("010880613210152110H731B~17270726", gs_substitutes=["~"])
    assert r["data"]["lot"] == "H731B" and not r["ambiguous"]


def test_serial_and_internal_company_data():
    r = interpret("0108806132101521" + "21ABC123" + GS + "17270726" + "10L1" + GS + "91XYZ")
    assert r["data"]["serial"] == "ABC123" and r["data"]["lot"] == "L1"
    assert any(e["ai"] == "91" for e in r["data"]["extra"])


def test_quantity_ais_are_reported_but_not_used():
    r = interpret("0208806132101521" + "37" + "10" + GS + "10LOTE")
    assert r["data"]["gtin"] == "08806132101521"  # AI 02 cuando no hay AI 01
    assert any(e["ai"] == "37" and e["value"] == "10" for e in r["data"]["extra"])


def test_invalid_gtin_check_digit_is_error():
    r = interpret("(01)08806132101522(10)X")
    assert any(m["level"] == "error" for m in r["messages"]) and not r["is_gs1_valid"]


def test_duplicate_ai_with_different_values_is_not_a_valid_reading():
    r = gs1.parse("0108806132101521" + "10AB" + "10CD")
    assert all(sum(1 for e in c["elements"] if e["ai"] == "10") == 1 for c in r["candidates"])


def test_plain_gtins_ean_upc_itf():
    assert interpret("7802820005103")["data"]["gtin"] == "07802820005103"
    r = interpret("7802820005103")
    assert r["content"] == "gtin" and r["symbology"]["name"] == "EAN-13"
    assert interpret("036000291452")["symbology"]["name"] == "UPC-A"
    assert interpret("96385074")["data"]["gtin"] == "00000096385074"  # EAN-8
    assert interpret("18806132101528")["symbology"]["name"] == "ITF-14"
    r = interpret("]E0" + "7802820005103")
    assert r["symbology"]["source"] == "aim"


def test_upce_expansion():
    assert gtin.upce_to_upca("04252614") == "042100005264"
    r = interpret("04252614")
    assert r["data"]["gtin"] == "00042100005264" and r["symbology"]["name"] == "UPC-E"


def test_gtin_normalization_keeps_leading_zeros():
    assert gtin.normalize("96385074") == "00000096385074"
    assert gtin.normalize("036000291452") == "00036000291452"
    assert gtin.normalize("7802820005103") == "07802820005103"
    assert gtin.normalize("123") is None
    assert gtin.validate("07802820005104")[1] is not None
    assert gtin.variants("00036000291452") == {"00036000291452", "0036000291452", "036000291452"}


def test_code128_with_plain_text_is_not_gs1():
    r = interpret("]C0" + "ABC-12345")
    assert r["content"] == "text" and r["symbology"]["name"] == "Code 128"
    r = interpret("]d2" + "ABC")
    assert any(m["code"] == "gs1_declared_invalid" for m in r["messages"])


def test_gs1_dates_century_and_day_zero():
    today = datetime.date(2026, 12, 1)
    assert gs1.gs1_date("270700", today) == datetime.date(2027, 7, 31)
    assert gs1.gs1_date("991231", today) == datetime.date(1999, 12, 31)
    assert gs1.gs1_date("761231", today) == datetime.date(2076, 12, 31)
    assert gs1.gs1_date("271301", today) is None
    assert gs1.gs1_date("270230", today) is None


# ----------------------------------------------------------------------------------------- reglas propietarias

RULE_EX4 = {"id": 1, "version": 1, "manufacturer": "Fabricante X", "name": "Lote y vencimiento", "mode": "positions",
            "min_length": 17, "max_length": 17, "regex": r"\d{6}.\d{10}", "lot_start": 1, "lot_end": 6,
            "ref_start": 8, "ref_end": 17, "date_format": "YYMMDD"}


def test_rule_by_positions_interprets_example_4():
    assert rules.validate_rule(RULE_EX4) == []
    r = interpret(EX4, rules=[RULE_EX4])
    assert r["content"] == "rule" and r["rule"]["id"] == 1
    assert r["data"]["lot"] == "116470" and r["data"]["reference"] == "2500013959"


def test_rule_separator_and_regex_modes_and_dates():
    sep = {"mode": "separator", "prefix": "LAB*", "separator": "*", "gtin_start": 1, "lot_start": 2,
           "expiry_start": 3, "date_format": "DD/MM/YYYY"}
    res = rules.apply(sep, "LAB*7802820005103*A12*31/08/2027")
    assert res["data"] == {"gtin": "07802820005103", "lot": "A12", "expiry_date": "2027-08-31"}
    rx = {"mode": "regex", "regex": r"R(?P<ref>\d{5})L(?P<lot>\w+)E(?P<expiry>\d{4})", "date_format": "MMYY"}
    res = rules.apply(rx, "R12345LAB9E0828")
    assert res["data"]["expiry_date"] == "2028-08-31" and res["data"]["lot"] == "AB9"


def test_rule_validation_errors():
    assert rules.validate_rule({"mode": "positions"})  # sin campos
    assert any("superponen" in e for e in rules.validate_rule({"mode": "positions", "lot_start": 1, "lot_end": 5,
                                                               "ref_start": 4, "ref_end": 8}))
    assert rules.validate_rule({"mode": "regex", "regex": "("})
    assert rules.validate_rule({"mode": "regex", "regex": "abc"})  # sin grupos con nombre


def test_rule_resolves_gs1_ambiguity_when_configured():
    rule = {"id": 7, "manufacturer": "Fabricante Y", "name": "Lote de 5", "mode": "regex",
            "regex": r"01(?P<gtin>\d{14})10(?P<lot>\w{5})17(?P<expiry>\d{6})", "date_format": "YYMMDD"}
    r = interpret(EX1, rules=[rule])
    assert r["content"] == "rule" and not r["ambiguous"]
    assert r["data"]["lot"] == "H731B"
    assert any(m["code"] == "rule_over_gs1" for m in r["messages"])
