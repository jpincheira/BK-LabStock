"""1.8.0 — Almacenamiento masivo de muestras desde el CSV de un equipo de extracción (sección 28 de la especificación).

El fixture `fixtures/extractor_96.csv` es una copia anonimizada del archivo de referencia: 96 posiciones ordenadas
por filas (A1, A2 … A12, B1 …), 89 muestras, 7 «No Sample» y notas de preparación «Failed R04».
"""
import json
import pathlib
import threading
import uuid

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connections

from apps.core.exceptions import BusinessError
from apps.core.models import AuditLog
from apps.samples import csv_batch, extractor, services
from apps.samples.models import (Rack, RackTemplate, Sample, SampleEvent, SampleType, StorageImportBatch,
                                 StorageScanEvent, StorageSession)

from .conftest import World
from .test_samples import Lab, lab  # noqa: F401  (fixture)

FIXTURE = pathlib.Path(__file__).parent / "fixtures" / "extractor_96.csv"
HEADER = ["General:Pos", "General:Sample Name", "General:Sample Note", "General:Sample ID", "General:Sample Prep Notes"]
NO_SAMPLE = {"B1", "H3", "D7", "E12", "F12", "G12", "H12"}
ROWS = "ABCDEFGH"


def reference():
    """{posición del extractor: código} del fixture."""
    out = {}
    for line in FIXTURE.read_text(encoding="utf-8-sig").splitlines()[1:]:
        pos, code = [c.strip('"') for c in line.split(";")[:2]]
        out[pos] = code
    return out


def extractor_order(by_pos=None):
    """Códigos en el orden obligatorio: A1, B1 … H1, A2 … (sin los «No Sample»)."""
    by_pos = by_pos or reference()
    return [by_pos[f"{r}{c}"] for c in range(1, 13) for r in ROWS if f"{r}{c}" in by_pos and by_pos[f"{r}{c}"] != "No Sample"]


def make_csv(records, header=None, delimiter=";", quote=True, encoding="utf-8", note="5115_202612140945 Failed R04"):
    """records: [(posición, código)] → bytes con el formato del extractor."""
    q = (lambda v: f'"{v}"') if quote else (lambda v: v)
    lines = [delimiter.join(q(h) for h in (header or HEADER))]
    lines += [delimiter.join(q(v) for v in (pos, code, code, pos, note)) for pos, code in records]
    return ("\r\n".join(lines) + "\r\n").encode(encoding)


def up(data=None, name="2026-12-14 STI - 1.csv"):
    return SimpleUploadedFile(name, FIXTURE.read_bytes() if data is None else data, content_type="text/csv")


def preview(session, data=None, user=None, **kw):
    return csv_batch.run(session=session, user=user or session.user, upload=up(data, kw.pop("name", "2026-12-14 STI - 1.csv")), **kw)


def commit(session, data=None, user=None, prev=None, key=None, **kw):
    prev = prev or preview(session, data, user, **kw)
    return csv_batch.run(session=session, user=user or session.user, upload=up(data), commit=True, preview_id=prev["preview_id"],
                         idempotency_key=key or uuid.uuid4().hex, **kw)


def stored_map(rack):
    return dict(Sample.objects.filter(position__rack=rack).values_list("barcode", "position__label"))


def template(lab, name, rows=8, cols=12, fill_order="rows", **kw):
    return services.save_template(RackTemplate(name=name), {"rows": rows, "cols": cols, "container_type": lab.ct15, "naming": "alpha_num",
                                                            "fill_order": fill_order, "disabled_positions": [], **kw}, user=lab.w.admin)


def snapshot(rack, session):
    rack.refresh_from_db()
    session.refresh_from_db()
    return (Sample.objects.count(), SampleEvent.objects.count(), StorageScanEvent.objects.count(), AuditLog.objects.count(),
            StorageImportBatch.objects.count(), rack.fill_cursor, session.stored_count, session.rejected_count, session.first_label,
            session.last_label, session.next_target_id, session.last_activity_at,
            list(rack.positions.order_by("id").values_list("id", "state", "sample__barcode")))


# ------------------------------------------------------------------ lectura del CSV (1–11)

def test_reference_file_is_read_and_detected(lab):
    s = lab.session(lab.rack())
    p = preview(s)
    sm = p["summary"]
    assert sm["file_name"] == "2026-12-14 STI - 1.csv"
    assert (sm["total_rows"], sm["samples"], sm["no_sample"], sm["ready"], sm["errors"]) == (96, 89, 7, 89, 0)
    assert p["recognized"] and not p["needs_mapping"]
    assert p["mapping"] == {"code": "General:Sample Name", "position": "General:Pos"}  # nunca «General:Sample ID»
    assert sm["available"] == 96 and sm["usable_positions"] == 96 and sm["missing_positions"] == 0
    assert sm["fill_order"] == "rows" and sm["next_position"] == "A1" and sm["rack"]["id"] == s.rack_id
    assert [r["code"] for r in p["rows"]] == extractor_order()
    assert {r["status"] for r in p["rows"]} == {"ready"} and [r["order"] for r in p["rows"]] == list(range(1, 90))


@pytest.mark.parametrize("delimiter,quote,encoding", [(";", True, "utf-8"), (",", True, "utf-8"), (";", False, "utf-8"),
                                                      (",", False, "utf-8-sig"), (";", True, "utf-8-sig"), (";", True, "latin-1")])
def test_delimiters_quotes_and_encodings(lab, delimiter, quote, encoding):
    header = HEADER[:4] + ["General:Sample Prep Notes ñ"]  # encabezados con dos puntos y un carácter no ASCII
    data = make_csv([("A1", "0012345"), ("A2", "X-77"), ("B1", "000900")], header=header, delimiter=delimiter, quote=quote, encoding=encoding)
    p = preview(lab.session(lab.rack()), data)
    assert p["recognized"] and p["summary"]["total_rows"] == 3
    assert [r["code"] for r in p["rows"]] == ["0012345", "000900", "X-77"]  # ceros iniciales intactos, orden A1, B1, A2


def test_leading_zeros_survive_until_storage(lab):
    rack = lab.rack()
    s = lab.session(rack)
    commit(s)
    assert reference()["A5"] == "0090185" and "0090185" in [r["code"] for r in preview(lab.session(lab.rack()))["rows"]]
    sample = Sample.objects.get(barcode="0090185")
    assert sample.status == "stored" and sample.position.rack_id == rack.id and not Sample.objects.filter(barcode="90185").exists()


def test_malformed_and_repeated_coordinates(lab):
    data = make_csv([("A1", "C1"), ("1A", "C2"), ("", "C3"), ("B2", "C4"), ("b02", "C5"), ("A13x", "C6"), ("H12", "No Sample"), ("H12", "No Sample")])
    s = lab.session(lab.rack())
    p = preview(s, data)
    errors = {r["code"]: r["reason"] for r in p["rows"] if r["status"] == "error"}
    assert errors == {"C2": "bad_position", "C3": "bad_position", "C6": "bad_position", "C4": "duplicate_position", "C5": "duplicate_position"}
    assert p["summary"]["ready"] == 1 and p["summary"]["errors"] == 5 and p["summary"]["no_sample"] == 2
    with pytest.raises(BusinessError) as e:  # con errores no se almacena nada
        commit(s, data, prev=p)
    assert e.value.extra["reason"] == "has_errors" and not Sample.objects.exists()
    # El usuario excluye explícitamente las filas inválidas (y una de las repetidas) y vuelve a generar la vista previa.
    rows = [r["row"] for r in p["rows"] if r["status"] == "error" and r["code"] != "C4"]
    p2 = preview(s, data, excluded=rows)
    assert p2["summary"]["errors"] == 0 and p2["summary"]["excluded"] == 4 and [r["code"] for r in p2["rows"]] == ["C1", "C4"]
    commit(s, data, prev=p2, excluded=rows)
    assert stored_map(s.rack) == {"C1": "A1", "C4": "A2"}


def test_manual_mapping_for_other_equipment(lab):
    data = b"Well,Tube,Operator\nB1,T-2,ana\nA1,T-1,ana\nA2,,ana\n"
    s = lab.session(lab.rack())
    p = preview(s, data)  # «Well» se sugiere; el código no se reconoce: se pide el mapeo
    assert not p["recognized"] and p["needs_mapping"] and p["headers"] == ["Well", "Tube", "Operator"] and p["rows"] == []
    assert p["mapping"] == {"code": None, "position": "Well"}
    with pytest.raises(BusinessError):
        csv_batch.run(session=s, user=s.user, upload=up(data), commit=True, preview_id="x", idempotency_key="k")
    with pytest.raises(BusinessError):
        preview(s, data, mapping={"code": "Inexistente", "position": "Well"})
    with pytest.raises(BusinessError):
        preview(s, data, mapping={"code": "Well", "position": "Well"})
    mapping = {"code": "Tube", "position": "Well"}
    p = preview(s, data, mapping=mapping)
    assert [r["code"] for r in p["rows"]] == ["T-1", "T-2"] and p["summary"]["no_sample"] == 1
    commit(s, data, prev=p, mapping=mapping)
    assert stored_map(s.rack) == {"T-1": "A1", "T-2": "A2"}


def test_known_format_wins_over_other_candidate_columns(lab):
    data = make_csv([("A1", "K1")], header=["General:Pos", "General:Sample Name", "Barcode", "Position", "General:Sample Prep Notes"])
    p = preview(lab.session(lab.rack()), data)
    assert p["recognized"] and p["mapping"] == {"code": "General:Sample Name", "position": "General:Pos"}


@pytest.mark.parametrize("name,data", [("vacio.csv", b""), ("solo-encabezado.csv", make_csv([])), ("datos.xlsx", b"PK\x03\x04"),
                                       ("notas.txt", b"hola")])
def test_empty_or_unsupported_files_are_rejected(lab, name, data):
    with pytest.raises(BusinessError):
        preview(lab.session(lab.rack()), data, name=name)


def test_existing_size_and_row_limits_apply(lab, monkeypatch):
    from apps.core import importer
    s = lab.session(lab.rack())
    monkeypatch.setattr(importer, "MAX_ROWS", 3)
    with pytest.raises(BusinessError, match="filas"):
        preview(s, make_csv([(f"A{i}", f"L{i}") for i in range(1, 6)]))
    monkeypatch.setattr(importer, "MAX_BYTES", 10)
    with pytest.raises(BusinessError, match="5 MB"):
        preview(s, make_csv([("A1", "L1")]))


# ------------------------------------------------------------------ ordenamiento (12–16)

def _build(records):
    rows = [dict(zip(HEADER, (pos, code, code, pos, "nota"))) for pos, code in records]
    return extractor.build(HEADER, rows, {"code": HEADER[1], "position": HEADER[0]})


def test_rows_sorted_file_is_reordered_by_extractor_columns():
    by_pos = reference()
    file_order = [by_pos[f"{r}{c}"] for r in ROWS for c in range(1, 13)]  # así viene el archivo: A1, A2 … A12, B1 …
    out = _build([(f"{r}{c}", by_pos[f"{r}{c}"]) for r in ROWS for c in range(1, 13)])
    codes = [e.code for e in out["entries"]]
    assert codes != [c for c in file_order if c != "No Sample"]
    assert [e.source for e in out["entries"]][:9] == ["A1", "C1", "D1", "E1", "F1", "G1", "H1", "A2", "B2"]  # B1 es «No Sample»
    assert codes == extractor_order() and out["total"] == 96 and out["no_sample"] == 7 and not out["problems"]


def test_natural_ordering_of_columns_1_to_12():
    out = _build([(f"A{c}", f"N{c:02d}") for c in (10, 2, 12, 1, 11, 3, 9)] + [("B1", "NB1"), ("AA1", "NAA1")])
    assert [e.source for e in out["entries"]] == ["A1", "B1", "AA1", "A2", "A3", "A9", "A10", "A11", "A12"]


def test_order_does_not_depend_on_file_order_or_on_all_positions_present():
    records = [("H12", "Z"), ("C7", "M"), ("A1", "A"), ("b1", "B"), ("A 02", "C"), ("D2", "No sample"), ("E2", "   "), ("F2", "NO SAMPLE")]
    out = _build(records)
    assert [e.code for e in out["entries"]] == ["A", "B", "C", "M", "Z"] and out["no_sample"] == 3
    assert [e.code for e in _build(list(reversed(records)))["entries"]] == ["A", "B", "C", "M", "Z"]


def test_no_sample_records_leave_no_gap_in_the_rack(lab):
    rack = lab.rack(template=template(lab, "Por columnas", fill_order="cols"))
    s = lab.session(rack)
    commit(s)
    m, by_pos = stored_map(rack), reference()
    # B1 es «No Sample»: C1 ocupa la segunda posición del rack (B1), sin dejar un espacio vacío.
    assert [m[by_pos[p]] for p in ("A1", "C1", "D1", "E1", "F1", "G1", "H1", "A2")] == ["A1", "B1", "C1", "D1", "E1", "F1", "G1", "H1"]
    assert rack.positions.filter(sample__isnull=False).count() == 89 and "No Sample" not in m
    rack.refresh_from_db()
    assert rack.fill_cursor == 89 and StorageSession.objects.get(pk=s.pk).stored_count == 89


# ------------------------------------------------------------------ almacenamiento (17–31)

@pytest.mark.parametrize("fill_order,first10", [
    ("rows", ["A1", "A2", "A3", "A4", "A5", "A6", "A7", "A8", "A9", "A10"]),            # ejemplo 2 de la especificación
    ("cols", ["A1", "B1", "C1", "D1", "E1", "F1", "G1", "H1", "A2", "B2"]),              # ejemplo 1
    ("serpentine_rows", ["A1", "A2", "A3", "A4", "A5", "A6", "A7", "A8", "A9", "A10"]),
    ("serpentine_cols", ["A1", "B1", "C1", "D1", "E1", "F1", "G1", "H1", "H2", "G2"]),
    ("rows_reverse", ["H12", "H11", "H10", "H9", "H8", "H7", "H6", "H5", "H4", "H3"]),
    ("cols_reverse", ["H12", "G12", "F12", "E12", "D12", "C12", "B12", "A12", "H11", "G11"]),
])
def test_rack_fill_order_decides_the_destination(lab, fill_order, first10):
    data = make_csv([(f"{r}{c}", f"S-{r}{c}") for r in ROWS for c in range(1, 13)])  # 96 muestras, archivo por filas
    rack = lab.rack(template=template(lab, f"Orden {fill_order}", fill_order=fill_order))
    s = lab.session(rack)
    p = preview(s, data)
    assert [r["source_position"] for r in p["rows"][:10]] == ["A1", "B1", "C1", "D1", "E1", "F1", "G1", "H1", "A2", "B2"]
    assert [r["target"] for r in p["rows"][:10]] == first10
    commit(s, data, prev=p)
    m = stored_map(rack)
    assert [m[f"S-{pos}"] for pos in ("A1", "B1", "C1", "D1", "E1", "F1", "G1", "H1", "A2", "B2")] == first10
    assert len(m) == 96 and services.next_position(rack)[1] == "full"


@pytest.mark.parametrize("rows,cols,fill_order,mode", [(8, 12, "rows", "sequential"), (10, 10, "cols", "sequential"),
                                                       (5, 20, "serpentine_rows", "reuse"), (12, 9, "cols_reverse", "sequential"),
                                                       (10, 12, "serpentine_cols", "reuse")])
def test_import_equals_scanning_one_by_one_in_extractor_order(lab, rows, cols, fill_order, mode):
    """Principio fundamental: el lote produce exactamente lo mismo que escanear cada muestra en el orden A1, B1 … H1, A2 …"""
    tpl = template(lab, f"{rows}x{cols} {fill_order}", rows=rows, cols=cols, fill_order=fill_order)
    labels = [f"{'ABCDEFGHIJKL'[r]}{c + 1}" for r in range(rows) for c in range(cols)]
    racks = []
    for prefix in ("X", "Y"):
        rack = lab.rack(template=tpl)
        services.set_position_state(rack.positions.get(label=labels[3]), "blocked", user=lab.w.admin, reason="Rota")
        services.set_position_state(rack.positions.get(label=labels[-2]), "reserved", user=lab.w.admin, reason="Control")
        s = lab.session(rack, fill_mode=mode)
        for i in range(4):  # rack parcialmente ocupado, con un hueco por retiro
            lab.scan(s, f"{prefix}PRE{i}")
        services.withdraw(sample=Sample.objects.get(barcode=f"{prefix}PRE1"), user=lab.store_user, reason="Repetir", reserve=False)
        racks.append((rack, StorageSession.objects.get(pk=s.pk), prefix))
    by_pos = {pos: (f"{code}" if code == "No Sample" else code) for pos, code in reference().items()}
    (rack_csv, s_csv, _), (rack_scan, s_scan, _) = racks
    commit(s_csv, make_csv([(pos, code if code == "No Sample" else f"X{code}") for pos, code in by_pos.items()]))
    for code in extractor_order(by_pos):
        assert lab.scan(s_scan, f"Y{code}")["result"] == "stored"
    a = {k[1:]: v for k, v in stored_map(rack_csv).items()}
    b = {k[1:]: v for k, v in stored_map(rack_scan).items()}
    assert a == b and len(a) == 89 + 3
    rack_csv.refresh_from_db(), rack_scan.refresh_from_db()
    assert rack_csv.fill_cursor == rack_scan.fill_cursor
    s_csv.refresh_from_db(), s_scan.refresh_from_db()
    assert (s_csv.stored_count, s_csv.first_label, s_csv.last_label) == (s_scan.stored_count, s_scan.first_label, s_scan.last_label)
    assert services.next_position(rack_csv, mode)[0].label == services.next_position(rack_scan, mode)[0].label


def test_partially_occupied_rack_by_columns_example_3(lab):
    rack = lab.rack(template=template(lab, "Columnas parcial", fill_order="cols"))
    s = lab.session(rack)
    before = [lab.scan(s, f"OLD{i}")["position"] for i in range(4)]
    assert before == ["A1", "B1", "C1", "D1"]
    data = make_csv([(f"{r}{c}", f"N-{r}{c}") for r in ROWS for c in (1, 2)])
    p = preview(s, data)
    assert p["summary"]["next_position"] == "E1"
    assert [(r["source_position"], r["target"]) for r in p["rows"][:10]] == [
        ("A1", "E1"), ("B1", "F1"), ("C1", "G1"), ("D1", "H1"), ("E1", "A2"), ("F1", "B2"), ("G1", "C2"), ("H1", "D2"), ("A2", "E2"), ("B2", "F2")]
    commit(s, data, prev=p)
    m = stored_map(rack)
    assert [m[f"OLD{i}"] for i in range(4)] == before  # las muestras previas no se mueven ni se sobrescriben
    assert m["N-A1"] == "E1" and m["N-B2"] == "F2"


def test_blocked_reserved_and_disabled_positions_are_skipped(lab):
    rack = lab.rack(template=template(lab, "Con deshabilitadas", disabled_positions=[[0, 1]]))  # A2 no existe físicamente
    services.set_position_state(rack.positions.get(label="A3"), "blocked", user=lab.w.admin, reason="Rota")
    services.set_position_state(rack.positions.get(label="A5"), "reserved", user=lab.w.admin, reason="Control")
    s = lab.session(rack)
    data = make_csv([("A1", "P1"), ("B1", "P2"), ("C1", "P3"), ("D1", "P4")])
    p = preview(s, data)
    assert [r["target"] for r in p["rows"]] == ["A1", "A4", "A6", "A7"]
    assert p["summary"]["available"] == 93 == p["summary"]["usable_positions"]
    commit(s, data, prev=p)
    assert stored_map(rack) == {"P1": "A1", "P2": "A4", "P3": "A6", "P4": "A7"}
    assert set(rack.positions.filter(label__in=["A3", "A5"]).values_list("state", flat=True)) == {"blocked", "reserved"}


def test_sequential_cursor_continues_and_reuse_fills_gaps(lab):
    rack = lab.rack()
    s = lab.session(rack)
    for i in range(5):
        lab.scan(s, f"G{i}")  # A1–A5
    services.withdraw(sample=Sample.objects.get(barcode="G1"), user=lab.store_user, reason="Análisis", reserve=False)  # hueco en A2
    data = make_csv([("A1", "Q1"), ("B1", "Q2")])
    p = preview(s, data)
    assert [r["target"] for r in p["rows"]] == ["A6", "A7"]  # secuencial continuo: el cursor no retrocede
    assert p["summary"]["available"] == 92 and p["summary"]["usable_positions"] == 91  # el hueco no es alcanzable
    services.set_session_mode(s, lab.store_user, "reuse")
    s.refresh_from_db()
    p = preview(s, data)
    assert [r["target"] for r in p["rows"]] == ["A2", "A6"] and p["summary"]["usable_positions"] == 92
    commit(s, data, prev=p)
    assert stored_map(rack)["Q1"] == "A2"


def test_insufficient_capacity_blocks_the_whole_batch_and_allows_a_controlled_split(lab):
    small = lab.rack(template=template(lab, "9 × 9", rows=9, cols=9))
    s = lab.session(small)
    for i in range(5):
        lab.scan(s, f"F{i}")
    p = preview(s)
    sm = p["summary"]
    assert (sm["samples"], sm["usable_positions"], sm["missing_positions"], sm["ready"], sm["suggested_limit"]) == (89, 76, 13, 76, 76)
    assert sum(r["reason"] == "rack_full" for r in p["rows"]) == 13
    state = snapshot(small, s)
    with pytest.raises(BusinessError) as e:
        commit(s, prev=p)
    assert e.value.extra["reason"] == "has_errors"
    assert snapshot(small, s) == state  # nada parcial, nada silencioso
    # División controlada y explícita: las primeras 76 en este rack…
    p = preview(s, limit=76)
    assert (p["summary"]["ready"], p["summary"]["deferred"], p["summary"]["errors"]) == (76, 13, 0)
    r = commit(s, prev=p, limit=76)["result"]
    assert (r["stored"], r["deferred"], r["next_position"], r["next_reason"]) == (76, 13, None, "full")
    assert Rack.objects.count() == 1  # no se crean racks automáticamente
    # …y las 13 restantes en otro rack que elige el usuario, excluyendo las ya almacenadas.
    other = lab.rack()
    s2 = lab.session(other)
    p = preview(s2)
    assert p["summary"]["errors"] == 76 and {r["reason"] for r in p["rows"] if r["status"] == "error"} == {"already_stored"}
    rows = [r["row"] for r in p["rows"] if r["status"] == "error"]
    commit(s2, excluded=rows)
    assert list(stored_map(other)) and len(stored_map(other)) == 13 and Sample.objects.filter(status="stored").count() == 94
    assert [Sample.objects.get(barcode=c).position.rack_id for c in extractor_order()] == [small.id] * 76 + [other.id] * 13


def test_sequence_exhausted_is_reported_as_missing_capacity(lab):
    rack = lab.rack(template=template(lab, "2 × 3", rows=2, cols=3))
    s = lab.session(rack)
    for i in range(4):
        lab.scan(s, f"E{i}")
    services.withdraw(sample=Sample.objects.get(barcode="E0"), user=lab.store_user, reason="x", reserve=False)
    p = preview(s, make_csv([("A1", "R1"), ("B1", "R2"), ("C1", "R3")]))
    sm = p["summary"]
    assert (sm["available"], sm["usable_positions"], sm["missing_positions"]) == (3, 2, 1)
    assert p["rows"][2]["reason"] == "sequence_exhausted"


def test_manual_target_is_used_for_the_first_valid_sample(lab):
    rack = lab.rack()
    s = lab.session(rack)
    services.set_next_target(s, lab.store_user, rack.positions.get(label="D7"))
    s.refresh_from_db()
    data = make_csv([("A1", "No Sample"), ("B1", "M1"), ("C1", "M2"), ("D1", "M3")])
    p = preview(s, data)
    assert p["summary"]["manual_target"] == "D7" and [r["target"] for r in p["rows"]] == ["D7", "D8", "D9"]
    s.refresh_from_db()
    assert s.next_target.label == "D7"  # la vista previa no consume la posición elegida
    commit(s, data, prev=p)
    s.refresh_from_db()
    assert s.next_target is None and stored_map(rack) == {"M1": "D7", "M2": "D8", "M3": "D9"}
    assert lab.scan(s, "M4")["position"] == "D10"
    # Igual que al escanear: en modo secuencial, tras la posición manual solo queda alcanzable lo que sigue en el recorrido.
    services.set_next_target(s, lab.store_user, rack.positions.get(label="H6"))
    s.refresh_from_db()
    sm = preview(s)["summary"]
    assert (sm["available"], sm["usable_positions"], sm["ready"], sm["missing_positions"]) == (92, 7, 7, 82)


def test_scans_and_several_imports_share_one_session(lab):
    rack = lab.rack()
    s = lab.session(rack)
    assert [lab.scan(s, f"I{i}")["position"] for i in range(5)] == ["A1", "A2", "A3", "A4", "A5"]
    r1 = commit(s, make_csv([(f"{r}{c}", f"L1-{r}{c}") for c in range(1, 6) for r in ROWS]))["result"]  # 40
    assert (r1["stored"], r1["first_position"], r1["last_position"], r1["next_position"]) == (40, "A6", "D9", "D10")
    assert [lab.scan(s, f"J{i}")["position"] for i in range(3)] == ["D10", "D11", "D12"]
    r2 = commit(s, make_csv([(f"{r}{c}", f"L2-{r}{c}") for c in (1, 2, 3) for r in ROWS[:7]][:20]))["result"]
    assert (r2["stored"], r2["first_position"], r2["last_position"], r2["next_position"]) == (20, "E1", "F8", "F9")
    s.refresh_from_db()
    assert (s.stored_count, s.rejected_count, s.first_label, s.last_label, s.status) == (68, 0, "A1", "F8", "active")
    assert lab.scan(s, "K1")["position"] == "F9"
    summary = services.finish_session(s, lab.store_user)  # la sesión solo termina con el mecanismo existente
    assert summary["stored_count"] == 69 and [i["stored"] for i in summary["imports"]] == [40, 20]
    assert [e.seq for e in s.scans.order_by("seq")] == list(range(1, 70))


# ------------------------------------------------------------------ validaciones y seguridad (32–43)

def test_duplicate_codes_inside_the_file(lab):
    s = lab.session(lab.rack())
    data = make_csv([("A1", "D1"), ("B1", "D2"), ("C1", "D1"), ("D1", "D3")])
    p = preview(s, data)
    bad = [r for r in p["rows"] if r["status"] == "error"]
    assert [(r["code"], r["source_position"], r["reason"]) for r in bad] == [("D1", "C1", "duplicate_code")]
    assert [r["target"] for r in p["rows"] if r["status"] == "ready"] == ["A1", "A2", "A3"]
    with pytest.raises(BusinessError):
        commit(s, data, prev=p)
    commit(s, data, excluded=[bad[0]["row"]])
    assert stored_map(s.rack) == {"D1": "A1", "D2": "A2", "D3": "A3"}


def test_engine_validations_are_reported_per_record(lab):
    w = lab.w
    other = lab.rack()
    so = lab.session(other, user=w.admin)
    lab.scan(so, "V-STORED")
    lab.scan(so, "V-WITHDRAWN")
    services.withdraw(sample=Sample.objects.get(barcode="V-WITHDRAWN"), user=w.admin, reason="Análisis")
    cold = SampleType.objects.create(code="suero-2-8", name="Suero refrigerado", temp_min=2, temp_max=8)
    services.register_sample(user=w.admin, barcode="V-TEMP", section=w.sec_a, sample_type=cold)
    services.register_sample(user=w.admin, barcode="V-CONT", section=w.sec_a, container_type=lab.ct05)
    services.register_sample(user=w.admin, barcode="V-SECTION", section=w.sec_b)
    services.register_sample(user=w.admin, barcode="V-REGISTERED", section=w.sec_a)
    rack = lab.rack()
    s = lab.session(rack)  # supervisor: solo sección A
    codes = ["V-OK", "V-STORED", "V-WITHDRAWN", "V-TEMP", "V-CONT", "V-SECTION", "V-REGISTERED", "x", "Ñandú", rack.barcode, "y" * 70]
    data = make_csv([(f"{ROWS[i % 8]}{i // 8 + 1}", c) for i, c in enumerate(codes)])
    p = preview(s, data)
    got = {r["code"]: (r["status"], r["reason"]) for r in p["rows"]}
    assert got == {"V-OK": ("ready", ""), "V-REGISTERED": ("ready", ""), "V-STORED": ("error", "already_stored"),
                   "V-WITHDRAWN": ("error", "withdrawn"), "V-TEMP": ("error", "temperature"), "V-CONT": ("error", "container"),
                   "V-SECTION": ("error", "forbidden"), "x": ("error", "invalid_format"), "Ñandú": ("error", "invalid_format"),
                   rack.barcode: ("error", "rack_code"), "y" * 70: ("error", "invalid_format")}
    assert all(r["message"] for r in p["rows"] if r["status"] == "error")
    assert [r["target"] for r in p["rows"] if r["status"] == "ready"] == ["A1", "A2"]
    with pytest.raises(BusinessError):
        commit(s, data, prev=p)
    assert Sample.objects.get(barcode="V-STORED").position.rack_id == other.id  # no se traslada desde otro rack
    commit(s, data, excluded=[r["row"] for r in p["rows"] if r["status"] == "error"])
    reg = Sample.objects.get(barcode="V-REGISTERED")  # registrada sin ubicación: se ubica, no se duplica
    assert reg.status == "stored" and reg.position.label == "A2" and Sample.objects.filter(barcode="V-REGISTERED").count() == 1
    assert not Sample.objects.filter(parent__isnull=False).exists()  # no se generan alícuotas


def test_session_defaults_and_retention_apply_to_imported_samples(lab):
    from apps.samples.models import RetentionPolicy
    policy = RetentionPolicy.objects.create(name="Plasma 30 días", sample_type=lab.plasma, days=30)
    rack = lab.rack()
    s = lab.session(rack, defaults={"sample_type": lab.plasma.id, "notes": "Corrida STI", "stored_date": "2026-01-10"})
    commit(s, make_csv([("A1", "DF1")], note="5115 Failed R04"))
    sample = Sample.objects.get(barcode="DF1")
    assert (sample.sample_type, sample.container_type, sample.section, sample.notes) == (lab.plasma, lab.ct15, lab.w.sec_a, "Corrida STI")
    assert sample.retention_policy == policy and str(sample.discard_due) == "2026-02-09" and sample.created_by == lab.store_user


def test_section_ownership_rack_lock_and_closed_session(lab):
    w = lab.w
    rack = lab.rack()
    s = lab.session(rack)
    with pytest.raises(services.PermissionDeniedError):  # la sesión es de otro usuario
        preview(s, user=w.operator)
    p = preview(s)
    services.start_session(user=w.admin, rack=rack, defaults={}, takeover=True)  # otro usuario toma el rack
    for call in (lambda: preview(s), lambda: commit(s, prev=p)):
        with pytest.raises(services.Conflict) as e:
            call()
        assert e.value.extra["reason"] == "session_closed"
    assert not Sample.objects.exists()
    admin_session = StorageSession.objects.get(rack=rack, status="active")
    lab.freezer.status = "maintenance"  # unidad de almacenamiento no operativa: ubicación física no válida
    lab.freezer.save()
    assert {r["reason"] for r in preview(admin_session)["rows"]} == {"rack_unavailable"}


def test_api_permissions_and_full_flow(lab):
    w = lab.w
    rack = lab.rack()
    c = w.client(w.supervisor)
    sid = c.post("/api/samples/sessions/", {"rack": rack.id, "defaults": {}}, format="json").data["id"]
    url = f"/api/samples/sessions/{sid}/csv-"
    assert w.client(w.auditor).post(url + "preview/", {"file": up()}, format="multipart").status_code == 403  # sin «samples.store»
    assert w.client(w.operator_b).post(url + "preview/", {"file": up()}, format="multipart").status_code == 404  # otra sección
    assert c.post(url + "preview/", {}, format="multipart").status_code == 400
    p = c.post(url + "preview/", {"file": up()}, format="multipart")
    assert p.status_code == 200 and p.data["summary"]["ready"] == 89 and not Sample.objects.exists()
    assert c.post(url + "commit/", {"file": up(), "preview_id": "falso", "idempotency_key": "k1"}, format="multipart").status_code == 409
    assert c.post(url + "commit/", {"file": up(), "preview_id": p.data["preview_id"]}, format="multipart").status_code == 400
    body = {"preview_id": p.data["preview_id"], "idempotency_key": "k1", "excluded": "[]"}
    r = c.post(url + "commit/", {"file": up(), **body}, format="multipart")
    assert r.status_code == 201 and r.data["committed"] and r.data["result"]["stored"] == 89
    assert r.data["session"]["stored_count"] == 89 and r.data["session"]["rack_summary"]["next_position"] == "H6"
    assert r.data["session"]["scans"][0]["source"] == "csv" and r.data["session"]["scans"][0]["source_position"] == "D12"
    again = c.post(url + "commit/", {"file": up(), **body}, format="multipart")  # doble clic o reintento HTTP
    assert again.status_code == 200 and again.data["replayed"] and again.data["result"]["batch"] == r.data["result"]["batch"]
    assert Sample.objects.count() == 89 and StorageImportBatch.objects.count() == 1


def test_preview_changes_nothing(lab):
    rack = lab.rack()
    s = lab.session(rack)
    lab.scan(s, "PV1")
    services.set_next_target(s, lab.store_user, rack.positions.get(label="A3"))
    state = snapshot(rack, s)
    for _ in range(2):
        assert preview(s)["summary"]["ready"] == 89
    assert snapshot(rack, s) == state


def test_stale_preview_is_rejected_and_nothing_is_stored(lab):
    rack = lab.rack()
    s = lab.session(rack)
    p = preview(s)
    lab.scan(s, "ENTREMEDIO")  # el rack cambia después de la vista previa
    state = snapshot(rack, s)
    with pytest.raises(services.Conflict) as e:
        commit(s, prev=p)
    assert e.value.extra["reason"] == "preview_stale" and snapshot(rack, s) == state
    with pytest.raises(services.Conflict):  # otro archivo con la vista previa de este
        csv_batch.run(session=s, user=s.user, upload=up(make_csv([("A1", "OTRO")])), commit=True, preview_id=p["preview_id"], idempotency_key="z")
    r = commit(s)["result"]  # nueva revisión: ahora sí
    assert r["stored"] == 89 and r["first_position"] == "A2"


def test_batch_is_rolled_back_completely_on_any_error(lab, monkeypatch):
    rack = lab.rack()
    s = lab.session(rack)
    lab.scan(s, "PREVIA")
    p = preview(s)
    state = snapshot(rack, s)
    real, calls = services.store_read, []

    def flaky(**kw):
        calls.append(kw["code"])
        if len(calls) == 60:
            raise RuntimeError("fallo a mitad del lote")
        return real(**kw)

    monkeypatch.setattr(services, "store_read", flaky)
    with pytest.raises(RuntimeError):
        commit(s, prev=p)
    monkeypatch.setattr(services, "store_read", real)
    assert len(calls) == 60 and snapshot(rack, s) == state
    assert stored_map(rack) == {"PREVIA": "A1"}  # lo almacenado antes no se ve afectado
    assert commit(s, prev=p)["result"]["stored"] == 89


def test_idempotency_key_prevents_duplicate_batches(lab):
    rack = lab.rack()
    s = lab.session(rack)
    p = preview(s)
    first = commit(s, prev=p, key="lote-1")
    state = snapshot(rack, s)
    again = commit(s, prev=p, key="lote-1")
    assert not first["replayed"] and again["replayed"] and again["result"]["batch"] == first["result"]["batch"]
    assert snapshot(rack, s) == state and StorageImportBatch.objects.count() == 1
    with pytest.raises(BusinessError):  # el mismo archivo con otra clave: las muestras ya están almacenadas
        commit(s, key="lote-2")
    assert snapshot(rack, s) == state


@pytest.mark.django_db(transaction=True)
def test_concurrent_commits_and_scans_never_duplicate_or_share_positions():
    lab = Lab(World())
    rack = lab.rack()
    s = lab.session(rack, defaults={})
    data = make_csv([(f"{r}{c}", f"T-{r}{c}") for r in ROWS for c in range(1, 5)])  # 32 muestras
    p = preview(s, data)
    out, barrier = [], threading.Barrier(5)

    def importer():
        try:
            barrier.wait()
            out.append(("csv", commit(s, data, prev=p, key="misma-clave")["replayed"]))
        except services.Conflict as e:
            out.append(("csv", e.extra["reason"]))
        finally:
            connections.close_all()

    def scanner(i):
        try:
            barrier.wait()
            out.append(("scan", lab.scan(s, f"SC{i}")["result"]))
        finally:
            connections.close_all()

    threads = [threading.Thread(target=importer) for _ in range(3)] + [threading.Thread(target=scanner, args=(i,)) for i in range(2)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    csv_results = [r for kind, r in out if kind == "csv"]
    assert len(out) == 5 and [r for kind, r in out if kind == "scan"] == ["stored", "stored"]
    # O se almacenó una sola vez (y los otros envíos recibieron el mismo lote), o un escaneo se adelantó y la vista
    # previa quedó desactualizada para todos. Nunca un lote parcial ni duplicado.
    assert sorted(map(str, csv_results)) in (["False", "True", "True"], ["preview_stale"] * 3), out
    expected = 34 if False in csv_results else 2
    labels = list(Sample.objects.filter(status="stored").values_list("position__label", flat=True))
    assert len(labels) == expected == len(set(labels)) and StorageImportBatch.objects.count() == (1 if expected == 34 else 0)
    rack.refresh_from_db()
    assert rack.fill_cursor == expected and StorageSession.objects.get(pk=s.pk).stored_count == expected


# ------------------------------------------------------------------ estado del extractor (44–48)

@pytest.mark.parametrize("note", ["5115_202612140945 Failed R04", "Error E17: clot detected", "Abort by user", ""])
def test_extraction_notes_are_ignored_completely(lab, note):
    rack = lab.rack()
    s = lab.session(rack)
    data = make_csv([("A1", "EX1"), ("B1", "EX2"), ("C1", "No Sample")], note=note)
    p = preview(s, data)
    text = json.dumps(p, default=str)
    for word in ("Failed", "R04", "Error E17", "Abort", "clot"):  # ni advertencias ni confirmaciones en la vista previa
        assert word not in text
    assert {r["status"] for r in p["rows"]} == {"ready"} and p["summary"]["errors"] == 0
    assert not any(k in p or k in p["summary"] for k in ("warnings", "confirm", "requires_confirmation"))
    result = commit(s, data, prev=p)  # se almacena sin justificación ni autorización adicional
    assert result["result"]["stored"] == 2
    stored = list(Sample.objects.order_by("barcode"))
    assert [x.status for x in stored] == ["stored", "stored"] and all(x.notes == "" and not x.on_hold for x in stored)
    dump = json.dumps([list(Sample.objects.values()), list(SampleEvent.objects.values()), list(StorageScanEvent.objects.values()),
                       list(StorageImportBatch.objects.values()), list(AuditLog.objects.values()), result], default=str)
    for word in ("Failed", "R04", "Error E17", "Abort", "clot"):  # las notas de preparación no se guardan en ninguna parte
        assert word not in dump


# ------------------------------------------------------------------ trazabilidad y regresión (49–53)

def test_traceability_of_imported_samples(lab):
    rack = lab.rack()
    s = lab.session(rack)
    result = commit(s)["result"]
    batch = StorageImportBatch.objects.get()
    assert str(batch.uid) == result["batch"] and batch.file_name == "2026-12-14 STI - 1.csv" and batch.user == lab.store_user
    assert (batch.total_rows, batch.stored_count, batch.no_sample_count, batch.session_id) == (96, 89, 7, s.id)
    code = reference()["C1"]
    sample = Sample.objects.get(barcode=code)
    ev = sample.events.get()
    assert ev.action == "stored" and ev.user == lab.store_user and ev.session_id == s.id and ev.to_position.label == "A2"
    assert "Importación CSV «2026-12-14 STI - 1.csv»" in ev.reason and "posición en el extractor C1" in ev.reason
    assert str(batch.uid)[:8] in ev.reason and "Congelador 01" in ev.to_location and "Posición A2" in ev.to_location
    scan = StorageScanEvent.objects.get(sample=sample)
    assert (scan.batch_id, scan.source_position, scan.position_label, scan.result) == (batch.id, "C1", "A2", "stored")
    assert AuditLog.objects.filter(action="samples_store", object_id=str(sample.id), detail__contains="Importación CSV").exists()
    log = AuditLog.objects.get(action="samples_csv_import")
    assert str(batch.uid) in log.detail and "89 almacenada(s)" in log.detail and log.user == lab.store_user
    lab.scan(s, "MANUAL-1")  # una lectura individual no lleva lote ni posición de extractor
    manual = StorageScanEvent.objects.get(code="MANUAL-1")
    assert manual.batch_id is None and manual.source_position == "" and Sample.objects.get(barcode="MANUAL-1").events.get().reason == ""


def test_imported_samples_are_visible_everywhere_and_history_is_preserved(lab):
    w = lab.w
    rack = lab.rack()
    s = lab.session(rack)
    lab.scan(s, "HIST-1")
    old_events = list(SampleEvent.objects.order_by("id").values())
    old_scans = list(StorageScanEvent.objects.order_by("id").values())
    commit(s)
    assert list(SampleEvent.objects.filter(id__in=[e["id"] for e in old_events]).order_by("id").values()) == old_events
    assert list(StorageScanEvent.objects.filter(id__in=[e["id"] for e in old_scans]).order_by("id").values()) == old_scans
    code = reference()["H12" if reference()["H12"] != "No Sample" else "A12"]
    c = w.client(w.supervisor)
    found = c.get("/api/samples/items/lookup/", {"code": code}).data
    assert found["found"] and found["sample"]["location"]["rack"]["id"] == rack.id and found["sample"]["location"]["position"]
    assert c.get("/api/samples/items/", {"q": code}).data["count"] == 1
    grid = c.get(f"/api/samples/racks/{rack.id}/grid/").data
    assert sum(1 for p in grid["positions"] if p["sample"]) == 90
    assert c.get(f"/api/samples/racks/{rack.id}/").data["summary"]["occupied"] == 90
    assert c.get("/api/samples/dashboard/").status_code == 200
    history = c.get(f"/api/samples/items/{found['sample']['id']}/history/").data
    assert any("Importación CSV" in (e["reason"] or "") for e in history)
    export = c.get("/api/samples/export/inventory/", {"output": "csv"})
    assert export.status_code == 200 and code.encode() in export.content
    # Retiro, devolución y descarte siguen funcionando sobre una muestra importada.
    sample = Sample.objects.get(barcode=code)
    services.withdraw(sample=sample, user=w.supervisor, reason="Repetir PCR")
    sample.refresh_from_db()
    assert sample.status == "withdrawn"
    services.return_sample(sample=sample, user=w.supervisor)
    sample.refresh_from_db()
    assert sample.status == "stored"
    services.discard(samples=[sample], user=w.admin, reason="Plazo cumplido")
    sample.refresh_from_db()
    assert sample.status == "discarded"


def test_single_scan_engine_is_unchanged(lab):
    """Regresión del escaneo individual tras extraer el motor común."""
    rack = lab.rack()
    s = lab.session(rack)
    cid = uuid.uuid4().hex
    first = lab.scan(s, " \x02R-1\r\n", client_id=cid)
    assert (first["result"], first["position"], first["code"], first["created"]) == ("stored", "A1", "R-1", True)
    assert lab.scan(s, "otro", client_id=cid)["replayed"] and Sample.objects.count() == 1
    assert lab.scan(s, "R-1")["result"] == "repeated" and lab.scan(s, "")["result"] == "invalid"
    assert lab.scan(s, "R-2")["position"] == "A2"
    s.refresh_from_db()
    assert (s.stored_count, s.rejected_count) == (2, 2)
    with pytest.raises(services.PermissionDeniedError):
        lab.scan(s, "R-3", user=lab.w.operator)
    with pytest.raises(BusinessError):
        services.scan(session=s, user=s.user, code="R-3", client_id="")


# ------------------------------------------------------------------ 1.9.0: selección gráfica de muestras

def full96():
    """CSV de 96 muestras: la n.º k ocupa la k-ésima posición del recorrido del extractor (A1=1, B1=2 … H12=96)."""
    recs = [(f"{r}{c}", f"M{(c - 1) * 8 + ROWS.index(r) + 1:03d}") for r in ROWS for c in range(1, 13)]  # archivo por filas
    return make_csv(recs)


def rows_of(p, numbers):
    """Filas del CSV de las muestras con esos números de orden canónico (seq)."""
    by_seq = {i["seq"]: i["row"] for i in p["catalog"]}
    return [by_seq[n] for n in numbers]


def test_catalog_and_source_layout_of_a_96_plate(lab):
    p = preview(lab.session(lab.rack()), full96())
    cat = p["catalog"]
    assert len(cat) == 96 and {i["kind"] for i in cat} == {"sample"} and not any(i["stored"] for i in cat)
    assert p["source_layout"] == {"rows": 8, "cols": 12, "row_labels": list(ROWS), "col_labels": [str(i) for i in range(1, 13)],
                                  "reliable": True, "name": "Placa de 96 posiciones (8 × 12)"}
    a1 = next(i for i in cat if i["source_position"] == "A1")
    b1 = next(i for i in cat if i["source_position"] == "B1")
    h12 = next(i for i in cat if i["source_position"] == "H12")
    assert (a1["seq"], a1["r"], a1["c"], a1["code"]) == (1, 0, 0, "M001")
    assert (b1["seq"], h12["seq"]) == (2, 96)  # número de orden canónico: por columnas del extractor
    assert sorted(i["row"] for i in cat) == list(range(2, 98))  # identidad estable: la fila del CSV
    assert p["selection_mode"] is False and p["selected"] is None  # sin `selected`: comportamiento 1.8.0


def test_catalog_reports_no_sample_invalid_and_duplicates(lab):
    data = make_csv([("A1", "C1"), ("1A", "C2"), ("B2", "C4"), ("b02", "C5"), ("C1", "C1"), ("H12", "No Sample")])
    p = preview(lab.session(lab.rack()), data)
    kinds = {(i["source_position"], i["code"]): i["kind"] for i in p["catalog"]}
    assert kinds == {("A1", "C1"): "sample", ("1A", "C2"): "bad_position", ("B2", "C4"): "duplicate_position",
                     ("B2", "C5"): "duplicate_position", ("C1", "C1"): "duplicate_code", ("H12", ""): "no_sample"}
    assert next(i for i in p["catalog"] if i["code"] == "C2")["r"] is None  # imposible de representar en el rack
    # Con la selección gráfica los registros inválidos no se eligen: no bloquean el almacenamiento de los válidos.
    good = [i["row"] for i in p["catalog"] if i["kind"] == "sample"]
    p2 = preview(lab.session(lab.rack()), data, selected=good)
    assert (p2["summary"]["ready"], p2["summary"]["errors"], p2["summary"]["selected"]) == (1, 0, 1)


@pytest.mark.parametrize("coords,expected", [(["A1", "D6"], (4, 6, True)), (["A1", "F8"], (6, 8, True)), (["P24"], (16, 24, True)),
                                             (["A1", "H13"], (16, 24, True)), (["AH50"], (34, 50, False)), ([], (8, 12, True))])
def test_source_layout_adapts_to_the_extractor_geometry(coords, expected):
    items = [{"r": extractor.alpha_index(c.rstrip("0123456789")), "c": int(c.lstrip("ABCDEFGHIJKLMNOPQRSTUVWXYZ")) - 1} for c in coords]
    lay = extractor.layout(items)
    assert (lay["rows"], lay["cols"], lay["reliable"]) == expected and len(lay["row_labels"]) == expected[0]


def test_discontinuous_selection_is_stored_in_canonical_order_whatever_the_click_order(lab):
    rack = lab.rack()
    s = lab.session(rack)
    first = preview(s, full96())
    # El usuario hace clic primero en las muestras 40 a 49 y después en la 1 a 10: el orden enviado no importa.
    clicked = rows_of(first, range(49, 39, -1)) + rows_of(first, range(10, 0, -1))
    p = preview(s, full96(), selected=clicked)
    sm = p["summary"]
    assert (sm["selected"], sm["unselected"], sm["ready"], sm["errors"]) == (20, 76, 20, 0)
    expected = [f"M{n:03d}" for n in [*range(1, 11), *range(40, 50)]]
    assert [r["code"] for r in p["rows"] if r["status"] == "ready"] == expected
    assert [r["order"] for r in p["rows"]] == list(range(1, 21))
    # Sin espacios artificiales: 20 posiciones consecutivas del recorrido del rack (por filas).
    targets = [r["target"] for r in p["rows"]]
    assert targets == [f"A{c}" for c in range(1, 13)] + [f"B{c}" for c in range(1, 9)]
    assert (sm["first_position"], sm["last_position"], sm["next_position_after"]) == ("A1", "B8", "B9")
    assert p["selected"] == sorted(clicked)
    commit(s, full96(), prev=p, selected=list(reversed(clicked)))
    assert stored_map(rack) == dict(zip(expected, targets))
    batch = StorageImportBatch.objects.get()
    assert (batch.stored_count, batch.excluded_count) == (20, 76)


def test_preview_id_matches_the_current_selection_only(lab):
    s = lab.session(lab.rack())
    base = preview(s, full96())
    a = preview(s, full96(), selected=rows_of(base, range(1, 11)))
    b = preview(s, full96(), selected=rows_of(base, range(1, 12)))
    same = preview(s, full96(), selected=list(reversed(rows_of(base, range(1, 11)))))
    assert a["preview_id"] != b["preview_id"] and a["preview_id"] == same["preview_id"]
    with pytest.raises(services.Conflict) as e:  # vista previa de otra selección: no se almacena nada
        commit(s, full96(), prev=a, selected=rows_of(base, range(1, 12)))
    assert e.value.extra["reason"] == "preview_stale" and not Sample.objects.exists()
    with pytest.raises(BusinessError) as e:  # selección vacía
        commit(s, full96(), selected=[])
    assert e.value.extra["reason"] == "empty"


def test_unselected_samples_can_be_reselected_and_stored_later_in_another_rack(lab):
    rack = lab.rack()
    s = lab.session(rack)
    base = preview(s, full96())
    commit(s, full96(), selected=rows_of(base, range(1, 21)))
    # Se vuelve a cargar el mismo CSV en otro rack: las 20 ya almacenadas aparecen como tales (no seleccionables).
    other = lab.rack()
    s2 = lab.session(other)
    p = preview(s2, full96())
    stored = [i for i in p["catalog"] if i["stored"]]
    stored.sort(key=lambda i: i["seq"])
    assert [i["seq"] for i in stored] == list(range(1, 21)) and stored[0]["stored_at"] == f"{rack.display_name} · A1"
    remaining = [i["row"] for i in p["catalog"] if i["kind"] == "sample" and not i["stored"]]
    p2 = preview(s2, full96(), selected=remaining)
    assert (p2["summary"]["ready"], p2["summary"]["errors"]) == (76, 0) and p2["rows"][0]["target"] == "A1"
    # Prevención de duplicados intacta: si se elige una ya almacenada, el motor la rechaza y el lote no procede.
    p3 = preview(s2, full96(), selected=remaining + [stored[0]["row"]])
    assert [r["reason"] for r in p3["rows"] if r["status"] == "error"] == ["already_stored"]
    with pytest.raises(BusinessError):
        commit(s2, full96(), prev=p3, selected=remaining + [stored[0]["row"]])
    commit(s2, full96(), selected=remaining)
    assert len(stored_map(other)) == 76 and Sample.objects.count() == 96


def test_selection_with_occupied_destination_and_insufficient_capacity(lab):
    small = lab.rack(template=template(lab, "4 × 6", rows=4, cols=6))
    s = lab.session(small)
    for i in range(4):
        lab.scan(s, f"OC{i}")  # A1–A4 ocupadas
    base = preview(s, full96())
    p = preview(s, full96(), selected=rows_of(base, range(1, 11)))
    assert [r["target"] for r in p["rows"]] == ["A5", "A6", *[f"B{c}" for c in range(1, 7)], "C1", "C2"]
    p = preview(s, full96(), selected=rows_of(base, range(1, 31)))
    sm = p["summary"]
    assert (sm["ready"], sm["missing_positions"], sm["usable_positions"], sm["suggested_limit"]) == (20, 10, 20, 20)
    p = preview(s, full96(), selected=rows_of(base, range(1, 31)), limit=20)
    assert (p["summary"]["ready"], p["summary"]["deferred"], p["summary"]["errors"]) == (20, 10, 0)
    assert [r["code"] for r in p["rows"] if r["status"] == "deferred"] == [f"M{n:03d}" for n in range(21, 31)]


def test_selection_is_sent_through_the_api_as_json(lab):
    w = lab.w
    rack = lab.rack()
    c = w.client(w.supervisor)
    sid = c.post("/api/samples/sessions/", {"rack": rack.id, "defaults": {}}, format="json").data["id"]
    url = f"/api/samples/sessions/{sid}/csv-"
    base = c.post(url + "preview/", {"file": up(full96())}, format="multipart").data
    sel = json.dumps(rows_of(base, [44, 3, 2]))
    p = c.post(url + "preview/", {"file": up(full96()), "selected": sel}, format="multipart").data
    assert [r["code"] for r in p["rows"]] == ["M002", "M003", "M044"] and p["summary"]["selected"] == 3
    r = c.post(url + "commit/", {"file": up(full96()), "selected": sel, "preview_id": p["preview_id"], "idempotency_key": "k9"}, format="multipart")
    assert r.status_code == 201 and r.data["result"]["stored"] == 3 and r.data["result"]["excluded"] == 93
    assert c.post(url + "preview/", {"file": up(full96()), "selected": "no-json"}, format="multipart").status_code == 400


def test_upgrade_from_1_8_0_needs_no_migration_and_keeps_the_old_contract(lab):
    """1.9.0 no cambia el modelo de datos: una base 1.8.0 se actualiza sin migraciones y el contrato anterior
    (sin `selected`, con `excluded` y `limit`) sigue funcionando igual, junto a los lotes ya guardados."""
    from io import StringIO

    from django.core.management import call_command
    out = StringIO()
    call_command("makemigrations", "samples", "--check", "--dry-run", stdout=out)  # falla si faltara una migración
    rack = lab.rack()
    s = lab.session(rack)
    old = commit(s, full96(), excluded=[2, 3])  # lote guardado «a la 1.8.0»
    assert old["result"]["stored"] == 94 and StorageImportBatch.objects.get().excluded_count == 2
    p = preview(lab.session(lab.rack()), full96())
    assert p["selection_mode"] is False and sum(i["stored"] for i in p["catalog"]) == 94
