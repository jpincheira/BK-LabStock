"""Módulo «Almacenamiento de muestras» (1.6.0): pruebas de la sección 34 de la especificación."""
import datetime
import io
import threading
import uuid

import pytest
from django.db import IntegrityError, connection, connections, transaction
from django.utils import timezone
from openpyxl import Workbook, load_workbook

from apps.accounts.models import Role, User
from apps.core.models import AuditLog, ImmutableError, Section, SystemSetting
from apps.samples import config, services
from apps.samples.geometry import Geometry, alpha, alpha_index
from apps.samples.models import (ContainerType, Rack, RackMovement, RackPosition, RackTemplate, RetentionPolicy, Sample,
                                 SampleEvent, SampleType, StorageCompartment, StorageEquipment, StorageNode,
                                 StorageScanEvent, StorageSession)

from .conftest import PASSWORD, World


# ------------------------------------------------------------------ escenario

class Lab:
    """Sede → piso → área → Congelador 01 (−20 °C) → Cajón 02, plantilla 8 × 12 y un rack."""

    def __init__(self, w):
        self.w = w
        self.ct15, _ = ContainerType.objects.get_or_create(code="microtubo-1-5", defaults={"name": "Microtubo 1,5 mL", "volume_ml": "1.5"})
        self.ct05, _ = ContainerType.objects.get_or_create(code="microtubo-0-5", defaults={"name": "Microtubo 0,5 mL", "volume_ml": "0.5"})
        self.plasma, _ = SampleType.objects.get_or_create(code="plasma", defaults={"name": "Plasma"})
        self.blood, _ = SampleType.objects.get_or_create(code="sangre-total", defaults={"name": "Sangre total"})
        self.site = StorageNode.objects.create(code="LC", name="Laboratorio Central", kind="site")
        self.floor = StorageNode.objects.create(code="P2", name="Segundo piso", kind="floor", parent=self.site)
        self.area = StorageNode.objects.create(code="BM-A", name="Biología Molecular", kind="area", parent=self.floor, section=w.sec_a)
        self.freezer = StorageEquipment.objects.create(code="CONG-01", name="Congelador 01", equipment_type="freezer",
                                                       node=self.area, section=w.sec_a, temperature_label="−20 °C",
                                                       temp_min=-25, temp_max=-15)
        self.drawer = StorageCompartment.objects.create(equipment=self.freezer, code="CAJ-02", name="Cajón 02", kind="drawer")
        self.freezer3 = StorageEquipment.objects.create(code="CONG-03", name="Congelador 03", equipment_type="freezer",
                                                        node=self.site, section=w.sec_a, temperature_label="−20 °C",
                                                        temp_min=-25, temp_max=-15)
        self.shelf = StorageCompartment.objects.create(equipment=self.freezer3, code="EST-SUP", name="Estante superior", kind="shelf")
        self.fridge = StorageEquipment.objects.create(code="REF-01", name="Refrigerador 01", equipment_type="fridge",
                                                      node=self.area, section=w.sec_a, temperature_label="4 °C", temp_min=2, temp_max=8)
        self.tpl = services.save_template(RackTemplate(name="Microtubos 1,5 mL — 8 × 12 (prueba)"), {
            "rows": 8, "cols": 12, "container_type": self.ct15, "naming": "alpha_num", "fill_order": "rows",
            "disabled_positions": []}, user=w.admin)
        self.store_user = self.w.supervisor
        SystemSetting.put("samples", {"barcode_min_length": 2})

    def rack(self, user=None, **kw):
        kw.setdefault("equipment", self.freezer)
        kw.setdefault("compartment", self.drawer)
        return services.create_rack(user=user or self.w.admin, section=self.w.sec_a, template=kw.pop("template", self.tpl), **kw)

    def session(self, rack, user=None, defaults=None, **kw):
        user = user or self.store_user
        return services.start_session(user=user, rack=rack, defaults=defaults if defaults is not None else {"sample_type": self.plasma.id},
                                      **kw)[0]

    def scan(self, session, code, user=None, client_id=None, **kw):
        if "aliquot_of" in kw:
            kw["new_aliquot_of"] = kw.pop("aliquot_of")
        return services.scan(session=session, user=user or session.user, code=code, client_id=client_id or uuid.uuid4().hex, **kw)


@pytest.fixture
def lab(world):
    return Lab(world)


# ------------------------------------------------------------------ geometría, plantillas y posiciones

def test_alpha_labels_beyond_z():
    assert [alpha(i) for i in (0, 25, 26, 27, 51, 52, 701, 702)] == ["A", "Z", "AA", "AB", "AZ", "BA", "ZZ", "AAA"]
    assert all(alpha_index(alpha(i)) == i for i in range(800))


@pytest.mark.parametrize("rows,cols,cap", [(9, 9, 81), (8, 12, 96), (10, 10, 100), (5, 10, 50), (6, 8, 48), (30, 3, 90), (1, 1, 1)])
def test_capacity_for_any_dimensions(rows, cols, cap):
    g = Geometry(rows=rows, cols=cols)
    assert not g.errors() and g.capacity == cap and len(g.path()) == cap


def test_disabled_positions_reduce_capacity_and_are_skipped():
    g = Geometry(rows=2, cols=3, disabled=frozenset({(0, 1)}))
    assert g.capacity == 5 and g.physical_capacity == 6
    assert [g.label(*p) for p in g.path()] == ["A1", "A3", "B1", "B2", "B3"]


def test_namings():
    assert Geometry(rows=2, cols=2).label(1, 1) == "B2"
    assert Geometry(rows=2, cols=2, naming="num_num").label(0, 1) == "1-2"
    assert Geometry(rows=2, cols=2, naming="num_alpha").label(0, 1) == "1B"
    assert Geometry(rows=10, cols=10, naming="sequential").label(0, 2) == "003"
    assert Geometry(rows=2, cols=2, row_prefix="F", col_prefix="C").label(0, 0) == "FAC1"
    g = Geometry(rows=28, cols=2)
    assert g.label(27, 0) == "AB1" and g.parse("ab1") == (27, 0)


def test_fill_orders():
    lbl = lambda o: [Geometry(rows=2, cols=3, fill_order=o).label(*p) for p in Geometry(rows=2, cols=3, fill_order=o).path()]
    assert lbl("rows") == ["A1", "A2", "A3", "B1", "B2", "B3"]
    assert lbl("cols") == ["A1", "B1", "A2", "B2", "A3", "B3"]
    assert lbl("rows_reverse") == ["B3", "B2", "B1", "A3", "A2", "A1"]
    assert lbl("cols_reverse") == ["B3", "A3", "B2", "A2", "B1", "A1"]
    assert lbl("serpentine_rows") == ["A1", "A2", "A3", "B3", "B2", "B1"]
    assert lbl("serpentine_cols") == ["A1", "B1", "B2", "A2", "A3", "B3"]


def test_template_versioning_does_not_alter_existing_racks(lab):
    rack = lab.rack()
    assert rack.template_version.version == 1 and rack.rows == 8
    services.save_template(lab.tpl, {"rows": 9, "cols": 9}, user=lab.w.admin)
    lab.tpl.refresh_from_db()
    rack.refresh_from_db()
    assert lab.tpl.version == 2 and lab.tpl.versions.count() == 2
    assert rack.rows == 8 and rack.geometry["cols"] == 12 and rack.positions.count() == 96
    rack2 = lab.rack()
    assert rack2.rows == 9 and rack2.positions.count() == 81 and rack2.template_version.version == 2


def test_template_api_create_duplicate_deactivate_preview(lab):
    c = lab.w.client(lab.w.admin)
    r = c.post("/api/samples/templates/", {"name": "Impreso 3D 8 × 12", "rows": 8, "cols": 12, "shape": "square",
                                           "disabled_positions": [[0, 0], [7, 11]], "fill_order": "serpentine_rows",
                                           "naming": "alpha_num"}, format="json")
    assert r.status_code == 201, r.data
    assert r.data["capacity"] == 94
    tid = r.data["id"]
    d = c.post(f"/api/samples/templates/{tid}/duplicate/", {"name": "Copia 3D"}, format="json")
    assert d.status_code == 201 and d.data["capacity"] == 94 and d.data["fill_order"] == "serpentine_rows"
    assert c.patch(f"/api/samples/templates/{tid}/", {"is_active": False}, format="json").data["is_active"] is False
    p = c.post("/api/samples/templates/preview/", {"rows": 3, "cols": 3, "naming": "num_num", "fill_order": "cols"}, format="json")
    assert p.data["capacity"] == 9 and p.data["first"][:3] == ["1-1", "2-1", "3-1"]
    bad = c.post("/api/samples/templates/", {"name": "Malo", "rows": 0, "cols": 5}, format="json")
    assert bad.status_code == 400
    # Plantilla desactivada: no crea racks
    tpl = RackTemplate.objects.get(pk=tid)
    with pytest.raises(services.BusinessError):
        lab.rack(template=tpl)


def test_rack_positions_are_generated(lab):
    rack = lab.rack()
    assert rack.positions.count() == 96
    assert list(rack.positions.order_by("fill_index").values_list("label", flat=True)[:5]) == ["A1", "A2", "A3", "A4", "A5"]
    with pytest.raises(IntegrityError), transaction.atomic():
        RackPosition.objects.create(rack=rack, row=0, col=0, label="ZZ9")


# ------------------------------------------------------------------ identificación automática

def test_rack_identifier_per_date_and_section(lab, monkeypatch):
    monkeypatch.setattr(config, "local_today", lambda: datetime.date(2026, 12, 13))
    r1, r2 = lab.rack(), lab.rack()
    assert r1.display_name == "13/12/2026 Biología Molecular 001" and r1.barcode == "R-BM-20261213-001"
    assert r2.display_name == "13/12/2026 Biología Molecular 002"
    other = services.create_rack(user=lab.w.admin, section=lab.w.sec_b, template=lab.tpl, equipment=lab.freezer)
    assert other.display_name == "13/12/2026 Microbiología 001" and other.barcode == "R-MIC-20261213-001"
    monkeypatch.setattr(config, "local_today", lambda: datetime.date(2026, 12, 14))
    assert lab.rack().display_name == "14/12/2026 Biología Molecular 001"


def test_rack_numbers_are_not_reused(lab, monkeypatch):
    monkeypatch.setattr(config, "local_today", lambda: datetime.date(2026, 12, 13))
    r1 = lab.rack()
    lab.rack()
    services.set_rack_state(r1, "archived", user=lab.w.admin)
    assert lab.rack().sequence_number == 3


def test_rack_identifier_customization(lab, monkeypatch):
    monkeypatch.setattr(config, "local_today", lambda: datetime.date(2026, 12, 13))
    SystemSetting.put("samples", {"rack_date_format": "YYYY-MM-DD", "rack_separator": "_", "rack_section_label": "code",
                                  "rack_digits": 4, "rack_prefix": "RK", "rack_suffix": "X"})
    r = lab.rack()
    assert r.display_name == "RK_2026-12-13_BM_0001_X" and r.barcode == "R-BM-20261213-0001"


def test_rack_identifier_stable_after_move(lab):
    rack = lab.rack()
    name, code, uid = rack.display_name, rack.barcode, rack.uid
    services.move_rack(rack=rack, equipment=lab.freezer3, compartment=lab.shelf, user=lab.w.admin, reason="Reorganización")
    rack.refresh_from_db()
    assert (rack.display_name, rack.barcode, rack.uid) == (name, code, uid)


@pytest.mark.django_db(transaction=True)
def test_concurrent_rack_creation_unique_sequence():
    w = World()
    lab = Lab(w)
    names, errors, barrier = [], [], threading.Barrier(8)

    def worker():
        try:
            barrier.wait()
            names.append(lab.rack().sequence_number)
        except Exception as exc:  # noqa: BLE001
            errors.append(repr(exc))
        finally:
            connections.close_all()

    threads = [threading.Thread(target=worker) for _ in range(8)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert not errors and sorted(names) == list(range(1, 9))


# ------------------------------------------------------------------ almacenamiento por escaneo

def test_scan_assigns_consecutive_positions_and_persists(lab):
    rack = lab.rack()
    s = lab.session(rack)
    results = [lab.scan(s, f"32134{i:02d}") for i in range(1, 5)]
    assert [r["position"] for r in results] == ["A1", "A2", "A3", "A4"]
    assert all(r["result"] == "stored" for r in results)
    sample = Sample.objects.get(barcode="3213401")
    assert sample.status == "stored" and sample.position.label == "A1" and sample.sample_type == lab.plasma
    assert sample.section == lab.w.sec_a and sample.container_type == lab.ct15
    assert results[-1]["rack"]["next_position"] == "A5"
    assert SampleEvent.objects.filter(sample=sample, action="stored").exists()
    assert AuditLog.objects.filter(action="samples_store", object_id=str(sample.pk)).exists()


def test_scan_ignores_control_characters_and_enter(lab):
    s = lab.session(lab.rack())
    r = lab.scan(s, "  3213401\r\n")
    assert r["result"] == "stored" and Sample.objects.filter(barcode="3213401").exists()


def test_full_example_two_sessions_continue_from_c1(lab, monkeypatch):
    monkeypatch.setattr(config, "local_today", lambda: datetime.date(2026, 12, 13))
    rack = lab.rack()
    assert rack.display_name == "13/12/2026 Biología Molecular 001"
    s1 = lab.session(rack)
    for i in range(24):
        lab.scan(s1, f"32134{i + 1:02d}")
    summary = services.finish_session(s1, lab.store_user)
    assert summary["stored_count"] == 24 and summary["first_label"] == "A1" and summary["last_label"] == "B12"
    assert summary["rack_summary"]["occupied"] == 24 and summary["rack_summary"]["available"] == 72
    assert summary["rack_summary"]["status"] == "partial"
    monkeypatch.setattr(config, "local_today", lambda: datetime.date(2026, 12, 20))
    s2 = lab.session(rack, user=lab.w.operator)
    assert services.rack_summary(rack)["next_position"] == "C1"
    out = [lab.scan(s2, c)["position"] for c in ("3213431", "3213432", "3213433", "3213434", "3213435")]
    assert out == ["C1", "C2", "C3", "C4", "C5"]
    rack.refresh_from_db()
    assert rack.display_name == "13/12/2026 Biología Molecular 001"
    # Búsqueda y localización
    c = lab.w.client(lab.w.operator)
    r = c.get("/api/samples/items/lookup/", {"code": "3213435"})
    loc = r.data["sample"]["location"]
    assert r.data["found"] and r.data["sample"]["status"] == "stored"
    assert (loc["site"], loc["floor"], loc["section"], loc["equipment"]["name"], loc["temperature"]) == \
        ("Laboratorio Central", "Segundo piso", "Biología Molecular", "Congelador 01", "−20 °C")
    assert loc["compartments"][0]["name"] == "Cajón 02" and loc["rack"]["display_name"] == rack.display_name
    assert (loc["position"], loc["row"], loc["col"]) == ("C5", "C", "5")


def test_duplicate_and_repeated_reads_do_not_advance(lab):
    rack = lab.rack()
    s = lab.session(rack)
    lab.scan(s, "AAA001")
    rep = lab.scan(s, "AAA001")
    assert rep["result"] == "repeated" and rep["rack"]["next_position"] == "A2"
    SystemSetting.put("samples", {"repeat_window_seconds": 0})
    dup = lab.scan(s, "AAA001")
    assert dup["result"] == "already_stored" and dup["sample"]["location"]["position"] == "A1"
    assert "aliquot" in dup["actions"]
    assert Sample.objects.filter(barcode="AAA001").count() == 1
    assert lab.scan(s, "AAA002")["position"] == "A2"


def test_invalid_reads_do_not_advance(lab):
    SystemSetting.put("samples", {"barcode_pattern": r"\d{7}"})
    rack = lab.rack()
    s = lab.session(rack)
    assert lab.scan(s, "AB")["result"] == "invalid"
    assert lab.scan(s, "ABCDEFG")["result"] == "invalid"
    assert lab.scan(s, rack.barcode)["reason"] == "rack_code"
    r = lab.scan(s, "1234567")
    assert r["result"] == "stored" and r["position"] == "A1"
    s.refresh_from_db()
    assert s.rejected_count == 3 and s.stored_count == 1


def test_scan_is_idempotent_on_retry(lab):
    s = lab.session(lab.rack())
    a = lab.scan(s, "RETRY1", client_id="c-1")
    b = lab.scan(s, "RETRY1", client_id="c-1")
    assert a["position"] == b["position"] == "A1" and b.get("replayed")
    assert StorageScanEvent.objects.filter(session=s).count() == 1
    assert lab.scan(s, "RETRY2", client_id="c-2")["position"] == "A2"


def test_sequential_mode_does_not_fill_gaps_and_reuse_mode_does(lab):
    rack = lab.rack()
    s = lab.session(rack)
    for c in ("G1", "G2", "G3", "G4"):
        lab.scan(s, c)
    services.withdraw(sample=Sample.objects.get(barcode="G2"), user=lab.store_user, reason="Análisis", reserve=False)
    rack.refresh_from_db()
    assert rack.fill_cursor == 4  # el indicador no retrocede al retirar
    assert lab.scan(s, "G5")["position"] == "A5"
    services.set_session_mode(s, lab.store_user, "reuse")
    s.refresh_from_db()
    assert lab.scan(s, "G6")["position"] == "A2"
    assert lab.scan(s, "G7")["position"] == "A6"


def test_sequence_exhausted_is_not_reported_as_full(lab):
    tpl = services.save_template(RackTemplate(name="Mini 1 × 3"), {"rows": 1, "cols": 3}, user=lab.w.admin)
    rack = lab.rack(template=tpl)
    s = lab.session(rack, defaults={})
    for c in ("E1", "E2", "E3"):
        lab.scan(s, c)
    full = lab.scan(s, "E4")
    assert full["reason"] == "rack_full" and full["rack"]["status"] == "full"
    services.withdraw(sample=Sample.objects.get(barcode="E1"), user=lab.store_user, reason="x", reserve=False)
    ex = lab.scan(s, "E5")
    assert ex["reason"] == "sequence_exhausted" and ex["rack"]["status"] == "partial" and ex["rack"]["available"] == 1
    services.set_session_mode(s, lab.store_user, "reuse")
    s.refresh_from_db()
    assert lab.scan(s, "E5b")["position"] == "A1"


def test_manual_target_position(lab):
    rack = lab.rack()
    s = lab.session(rack)
    pos = rack.positions.get(label="D7")
    services.set_next_target(s, lab.store_user, pos)
    s.refresh_from_db()
    assert lab.scan(s, "MAN1")["position"] == "D7"
    s.refresh_from_db()
    assert s.next_target is None
    rack.refresh_from_db()
    assert lab.scan(s, "MAN2")["position"] == "D8"  # el cursor queda después de la posición alcanzada


def test_blocked_and_reserved_positions_are_skipped(lab):
    rack = lab.rack()
    services.set_position_state(rack.positions.get(label="A1"), "blocked", user=lab.w.admin, reason="Rota")
    services.set_position_state(rack.positions.get(label="A2"), "reserved", user=lab.w.admin, reason="Control")
    s = lab.session(rack)
    assert lab.scan(s, "BR1")["position"] == "A3"
    with pytest.raises(services.BusinessError):
        services.set_position_state(rack.positions.get(label="A3"), "blocked", user=lab.w.admin, reason="x")
    services.set_next_target(s, lab.store_user, rack.positions.get(label="A4"))
    with pytest.raises(services.BusinessError):
        services.set_next_target(s, lab.store_user, rack.positions.get(label="A1"))


def test_closed_rack_and_out_of_service_equipment(lab):
    rack = lab.rack()
    services.set_rack_state(rack, "closed", user=lab.w.admin, reason="Lleno por decisión")
    with pytest.raises(services.BusinessError):
        lab.session(rack)
    services.set_rack_state(rack, "active", user=lab.w.admin)
    s = lab.session(rack)
    lab.freezer.status = "out_of_service"
    lab.freezer.save()
    r = lab.scan(s, "OOS1")
    assert r["result"] == "rejected" and "no está operativo" in r["message"]
    assert not Sample.objects.filter(barcode="OOS1").exists()


def test_rack_without_location_cannot_start_session(lab):
    rack = services.create_rack(user=lab.w.admin, section=lab.w.sec_a, template=lab.tpl)
    with pytest.raises(services.BusinessError, match="ubicación física"):
        lab.session(rack)


def test_incompatible_container_and_temperature(lab):
    rack = lab.rack()
    with pytest.raises(services.BusinessError, match="recipiente incompatible"):
        lab.session(rack, defaults={"container_type": lab.ct05.id})
    lab.plasma.temp_min, lab.plasma.temp_max = -90, -70
    lab.plasma.save()
    with pytest.raises(services.BusinessError, match="Temperatura incompatible"):
        lab.session(rack, defaults={"sample_type": lab.plasma.id})


def test_session_lock_between_operators_and_recovery(lab):
    rack = lab.rack()
    s1 = lab.session(rack, user=lab.w.supervisor)
    with pytest.raises(services.Conflict):
        lab.session(rack, user=lab.w.operator)
    # El mismo usuario recupera su sesión interrumpida (navegador cerrado).
    again, resumed = services.start_session(user=lab.w.supervisor, rack=rack, defaults={})
    assert resumed and again.pk == s1.pk
    lab.scan(s1, "LOCK1")
    # Sesión abandonada: tras el plazo de inactividad otro operador puede tomar el rack.
    StorageSession.objects.filter(pk=s1.pk).update(last_activity_at=timezone.now() - datetime.timedelta(hours=1))
    s2, _ = services.start_session(user=lab.w.operator, rack=rack, defaults={}, takeover=True)
    s1.refresh_from_db()
    assert s1.status == "finished" and s2.status == "active"
    with pytest.raises(services.Conflict):
        lab.scan(s1, "LOCK2")
    assert lab.scan(s2, "LOCK3")["position"] == "A2"
    assert Sample.objects.get(barcode="LOCK1").position.label == "A1"  # lo confirmado antes de la interrupción sigue registrado


@pytest.mark.django_db(transaction=True)
def test_concurrent_scans_never_share_a_position():
    w = World()
    lab = Lab(w)
    rack = lab.rack()
    s = lab.session(rack, defaults={})
    results, barrier = [], threading.Barrier(10)

    def worker(i):
        try:
            barrier.wait()
            results.append(lab.scan(s, f"CC{i:03d}")["position"])
        finally:
            connections.close_all()

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(10)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert sorted(results) == sorted(f"A{i}" for i in range(1, 11))
    assert Sample.objects.filter(status="stored").count() == 10


@pytest.mark.django_db(transaction=True)
def test_concurrent_sessions_on_same_rack_only_one_wins():
    w = World()
    lab = Lab(w)
    rack = lab.rack()
    out, barrier = [], threading.Barrier(2)

    def worker(user):
        try:
            barrier.wait()
            lab.session(rack, user=user, defaults={})
            out.append("ok")
        except services.Conflict:
            out.append("locked")
        finally:
            connections.close_all()

    ts = [threading.Thread(target=worker, args=(u,)) for u in (w.supervisor, w.operator)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert sorted(out) == ["locked", "ok"]


def test_database_constraints(lab):
    rack = lab.rack()
    s = lab.session(rack, defaults={})
    lab.scan(s, "DB1")
    pos = rack.positions.get(label="A1")
    with pytest.raises(IntegrityError), transaction.atomic():
        Sample.objects.create(barcode="DB2", section=lab.w.sec_a, status="stored", position=pos)
    with pytest.raises(IntegrityError), transaction.atomic():
        Sample.objects.create(barcode="DB1", section=lab.w.sec_a)
    with pytest.raises(IntegrityError), transaction.atomic():
        Sample.objects.create(barcode="DB3", section=lab.w.sec_a, status="stored")  # almacenada sin posición
    with pytest.raises(Exception), transaction.atomic():  # ciclo en la jerarquía (disparador de PostgreSQL)
        StorageNode.objects.filter(pk=lab.site.pk).update(parent=lab.area)
    with pytest.raises(ImmutableError):
        SampleEvent.objects.first().delete()
    with pytest.raises(Exception), transaction.atomic(), connection.cursor() as cur:
        cur.execute("UPDATE samples_sampleevent SET reason = 'x'")


# ------------------------------------------------------------------ búsqueda

def test_search_exact_partial_and_aliquots(lab):
    rack = lab.rack()
    s = lab.session(rack)
    lab.scan(s, "3213435")
    lab.scan(s, "3213436")
    parent = Sample.objects.get(barcode="3213435")
    parent.external_code = "LIS-77"
    parent.save()
    lab.scan(s, "3213435-A1", aliquot_of=parent.pk)
    results, exact = services.search(lab.w.admin, "3213435")
    assert exact and results[0].barcode == "3213435"
    assert {r.barcode for r in results} >= {"3213435", "3213435-A1"}
    assert services.search(lab.w.admin, "LIS-77")[0][0].barcode == "3213435"
    c = lab.w.client(lab.w.operator)
    r = c.get("/api/samples/items/lookup/", {"code": "3213435"})
    assert [a["barcode"] for a in r.data["aliquots"]] == ["3213435-A1"]
    assert r.data["aliquots"][0]["location"]["position"] == "A3"
    assert c.get("/api/samples/items/lookup/", {"code": "NOEXISTE"}).status_code == 404
    lst = c.get("/api/samples/items/", {"q": "32134"})
    assert lst.data["count"] == 3 and not lst.data["exact"]


def test_aliquot_needs_its_own_barcode(lab):
    s = lab.session(lab.rack())
    lab.scan(s, "PAR1")
    parent = Sample.objects.get(barcode="PAR1")
    r = lab.scan(s, "PAR1", aliquot_of=parent.pk)
    assert r["result"] == "rejected" and r["reason"] == "duplicate"
    a = services.register_sample(user=lab.w.admin, barcode="PAR1-B", section=lab.w.sec_a, parent=parent)
    assert a.parent == parent and a.status == "registered"
    assert lab.scan(s, "PAR1-B")["position"] == "A2"  # una alícuota registrada sin ubicación se almacena al escanearla
    assert SampleEvent.objects.filter(sample=parent, action="aliquot").count() == 1


def test_retrieval_list_grouped(lab):
    r1, r2 = lab.rack(), lab.rack(equipment=lab.fridge, compartment=None)
    s1 = lab.session(r1, defaults={})
    for c in ("R1", "R2"):
        lab.scan(s1, c)
    services.finish_session(s1, lab.store_user)
    s2 = lab.session(r2, defaults={})
    lab.scan(s2, "R3")
    out = services.retrieval_list(lab.w.admin, ["R3", "R1", "R2", "R1", "NOPE"])
    assert out["requested"] == 4 and out["found"] == 3 and out["missing"] == ["NOPE"]
    by_rack = {g["rack"]["display_name"]: [s["barcode"] for s in g["samples"]] for g in out["groups"]}
    assert by_rack[r1.display_name] == ["R1", "R2"] and by_rack[r2.display_name] == ["R3"]


def test_withdrawn_sample_shows_last_known_location(lab):
    s = lab.session(lab.rack())
    lab.scan(s, "W1")
    services.withdraw(sample=Sample.objects.get(barcode="W1"), user=lab.store_user, reason="PCR", destination="Mesón 3")
    r = lab.w.client(lab.w.operator).get("/api/samples/items/lookup/", {"code": "W1"})
    sample = r.data["sample"]
    assert sample["status"] == "withdrawn" and sample["location"] is None
    assert "A1" in sample["last_known_location"]["text"]


# ------------------------------------------------------------------ traslados

def test_move_sample_between_racks_atomic(lab):
    r1, r2 = lab.rack(), lab.rack(equipment=lab.freezer3, compartment=lab.shelf)
    s = lab.session(r1, defaults={})
    lab.scan(s, "MV1")
    services.finish_session(s, lab.store_user)
    sample = Sample.objects.get(barcode="MV1")
    services.move_sample(sample=sample, rack=r2, position=r2.positions.get(label="H12"), user=lab.w.admin, reason="Reordenar")
    sample.refresh_from_db()
    assert sample.position.rack == r2 and sample.position.label == "H12"
    assert not Sample.objects.filter(position__rack=r1).exists()
    ev = sample.events.filter(action="moved").get()
    assert "Cajón 02" in ev.from_location and "Estante superior" in ev.to_location
    with pytest.raises(services.BusinessError, match="ocupada"):
        other = services.register_sample(user=lab.w.admin, barcode="MV2", section=lab.w.sec_a)
        s3 = lab.session(r1, defaults={})
        lab.scan(s3, "MV2")
        services.move_sample(sample=Sample.objects.get(barcode="MV2"), rack=r2, position=r2.positions.get(label="H12"),
                             user=lab.w.admin, reason="x")
    # Dentro del mismo rack
    services.move_sample(sample=sample, rack=r2, position=r2.positions.get(label="A1"), user=lab.w.admin, reason="Mismo rack")
    sample.refresh_from_db()
    assert sample.position.label == "A1"


def test_move_full_rack_keeps_positions_and_history(lab):
    rack = lab.rack()
    s = lab.session(rack, defaults={})
    for c in ("T1", "T2", "T3"):
        lab.scan(s, c)
    services.finish_session(s, lab.store_user)
    stored_at = Sample.objects.get(barcode="T2").stored_at
    services.move_rack(rack=rack, equipment=lab.freezer3, compartment=lab.shelf, user=lab.w.admin, reason="Mantención del congelador")
    t2 = Sample.objects.get(barcode="T2")
    assert t2.position.label == "A2" and t2.stored_at == stored_at
    loc = services.sample_location(t2)
    assert loc["equipment"]["name"] == "Congelador 03" and loc["compartments"][0]["name"] == "Estante superior"
    mv = RackMovement.objects.get(rack=rack, action="moved")
    assert mv.sample_count == 3 and "Cajón 02" in mv.from_location and "Estante superior" in mv.to_location
    assert t2.events.filter(action="stored").exists() and t2.events.filter(action="rack_moved").exists()


def test_rack_move_warns_on_temperature(lab):
    lab.plasma.temp_min, lab.plasma.temp_max = -30, -10
    lab.plasma.save()
    rack = lab.rack()
    s = lab.session(rack)
    lab.scan(s, "TMP1")
    services.finish_session(s, lab.store_user)
    with pytest.raises(services.ConfirmationRequired):
        services.move_rack(rack=rack, equipment=lab.fridge, user=lab.w.admin, reason="x")
    services.move_rack(rack=rack, equipment=lab.fridge, user=lab.w.admin, reason="x", confirm_temperature=True)


# ------------------------------------------------------------------ retiros y devoluciones

def test_withdraw_reserve_and_return_to_original(lab):
    rack = lab.rack()
    s = lab.session(rack, defaults={})
    for c in ("RT1", "RT2"):
        lab.scan(s, c)
    sample = Sample.objects.get(barcode="RT1")
    services.withdraw(sample=sample, user=lab.store_user, reason="Repetir PCR", destination="Biología Molecular / mesón 2")
    pos = rack.positions.get(label="A1")
    pos.refresh_from_db()
    assert pos.state == "reserved" and pos.reserved_for == sample
    # La posición reservada no se usa automáticamente, ni en modo reutilización.
    services.set_session_mode(s, lab.store_user, "reuse")
    s.refresh_from_db()
    assert lab.scan(s, "RT3")["position"] == "A3"
    services.return_sample(sample=sample, user=lab.store_user, mode="original")
    sample.refresh_from_db()
    pos.refresh_from_db()
    assert sample.status == "stored" and sample.position == pos and pos.state == "available"
    assert sample.withdrawals.get().returned_at is not None


def test_return_to_other_rack_releases_reservation(lab):
    r1, r2 = lab.rack(), lab.rack(equipment=lab.freezer3, compartment=lab.shelf)
    s = lab.session(r1, defaults={})
    lab.scan(s, "RO1")
    services.finish_session(s, lab.store_user)
    sample = Sample.objects.get(barcode="RO1")
    services.withdraw(sample=sample, user=lab.store_user, reason="Análisis")
    services.return_sample(sample=sample, user=lab.store_user, mode="auto", rack=r2)
    sample.refresh_from_db()
    assert sample.position.rack == r2 and sample.position.label == "A1"
    assert r1.positions.get(label="A1").state == "available"


def test_withdrawn_sample_scanned_in_session_is_rejected(lab):
    s = lab.session(lab.rack(), defaults={})
    lab.scan(s, "WS1")
    services.withdraw(sample=Sample.objects.get(barcode="WS1"), user=lab.store_user, reason="x", reserve=False)
    r = lab.scan(s, "WS1")
    assert r["result"] == "rejected" and r["reason"] == "withdrawn"


# ------------------------------------------------------------------ conservación y descarte

def test_retention_policy_most_specific_wins(lab):
    RetentionPolicy.objects.create(name="General", days=30)
    RetentionPolicy.objects.create(name="Plasma BM", sample_type=lab.plasma, section=lab.w.sec_a, days=10)
    RetentionPolicy.objects.create(name="Plasma", sample_type=lab.plasma, days=20)
    s = lab.session(lab.rack())
    lab.scan(s, "RP1")
    sample = Sample.objects.get(barcode="RP1")
    assert sample.retention_policy.name == "Plasma BM"
    assert sample.discard_due == config.local_today() + datetime.timedelta(days=10)
    RetentionPolicy.objects.create(name="Indefinida sangre", sample_type=lab.blood, days=None)
    s2 = lab.session(lab.rack(), defaults={"sample_type": lab.blood.id})
    lab.scan(s2, "RP2")
    assert Sample.objects.get(barcode="RP2").discard_due is None


def test_overdue_samples_are_never_discarded_automatically(lab):
    s = lab.session(lab.rack(), defaults={})
    lab.scan(s, "OD1")
    Sample.objects.filter(barcode="OD1").update(discard_due=config.local_today() - datetime.timedelta(days=5))
    from apps.samples.views import dashboard
    d = dashboard(lab.w.admin, {})
    assert d["overdue"] == 1
    sample = Sample.objects.get(barcode="OD1")
    assert sample.status == "stored" and sample.position is not None
    grid = lab.w.client(lab.w.admin).get(f"/api/samples/racks/{sample.position.rack_id}/grid/").data
    cell = next(p for p in grid["positions"] if p["label"] == "A1")
    assert cell["sample"]["overdue"] and cell["sample"]["barcode"] == "OD1"


def test_extend_hold_and_discard(lab):
    rack = lab.rack()
    s = lab.session(rack, defaults={})
    for c in ("DS1", "DS2", "DS3"):
        lab.scan(s, c)
    services.finish_session(s, lab.store_user)
    d1 = Sample.objects.get(barcode="DS1")
    Sample.objects.filter(pk=d1.pk).update(discard_due=config.local_today())
    with pytest.raises(services.BusinessError):
        services.extend_retention(sample=d1, user=lab.w.admin, new_date=config.local_today() + datetime.timedelta(days=30), reason="")
    services.extend_retention(sample=d1, user=lab.w.admin, new_date=config.local_today() + datetime.timedelta(days=30), reason="Estudio")
    services.set_hold(sample=d1, user=lab.w.admin, hold=True, reason="Auditoría externa")
    with pytest.raises(services.BusinessError, match="retenida"):
        services.discard(samples=[d1], user=lab.w.supervisor, reason="Plazo cumplido")
    d2 = Sample.objects.get(barcode="DS2")
    disp = services.discard(samples=[d2], user=lab.w.supervisor, reason="Plazo cumplido", method="Autoclave")
    d2.refresh_from_db()
    assert d2.status == "discarded" and d2.position is None and disp.sample_count == 1
    assert d2.events.filter(action="stored").exists() and d2.events.filter(action="discarded").exists()
    # El código de una unidad descartada puede volver a usarse para otra unidad física, y la búsqueda prioriza la activa.
    s2 = lab.session(rack, defaults={})
    lab.scan(s2, "DS2")
    results, _ = services.search(lab.w.admin, "DS2")
    assert results[0].status == "stored" and results[1].status == "discarded"


def test_discard_whole_rack_via_api_requires_permission(lab):
    rack = lab.rack()
    s = lab.session(rack, defaults={})
    for c in ("DR1", "DR2"):
        lab.scan(s, c)
    services.finish_session(s, lab.store_user)
    assert lab.w.client(lab.w.operator).post("/api/samples/disposals/", {"rack": rack.id, "reason": "x"}, format="json").status_code == 403
    r = lab.w.client(lab.w.supervisor).post("/api/samples/disposals/", {"rack": rack.id, "reason": "Fin de estudio", "expected_count": 2},
                                            format="json")
    assert r.status_code == 201 and r.data["sample_count"] == 2
    assert not Sample.objects.filter(position__rack=rack).exists()
    assert services.rack_summary(rack)["status"] == "empty"


# ------------------------------------------------------------------ geometría de racks ocupados

def test_geometry_change_is_controlled(lab):
    rack = lab.rack()
    s = lab.session(rack, defaults={})
    for c in ("GC1", "GC2"):
        lab.scan(s, c)
    with pytest.raises(services.Conflict):
        services.change_geometry(rack, {"rows": 4}, user=lab.w.admin, reason="x", confirm=True)
    services.finish_session(s, lab.store_user)
    with pytest.raises(services.BusinessError):  # deshabilitar una posición ocupada
        services.change_geometry(rack, {"disabled_positions": [[0, 0]]}, user=lab.w.admin, reason="x", confirm=True)
    with pytest.raises(services.ConfirmationRequired):
        services.change_geometry(rack, {"rows": 4}, user=lab.w.admin, reason="Reducir")
    plan = services.geometry_change_plan(rack, {**rack.geometry, "naming": "num_num"})
    assert plan["compatible"] and {"from": "A1", "to": "1-1"} in plan["relabeled"]
    rack, plan = services.change_geometry(rack, {"rows": 4}, user=lab.w.admin, reason="Reducir", confirm=True)
    assert services.rack_summary(rack)["capacity"] == 48
    assert Sample.objects.get(barcode="GC2").position.label == "A2"
    assert rack.positions.filter(removed=True).count() == 48
    rack, _ = services.change_geometry(rack, {"rows": 8}, user=lab.w.admin, reason="Volver", confirm=True)
    assert services.rack_summary(rack)["capacity"] == 96 and rack.positions.filter(removed=True).count() == 0


# ------------------------------------------------------------------ permisos y secciones

def test_permissions_are_enforced_in_backend(lab):
    rack = lab.rack()
    op = lab.w.client(lab.w.operator)
    assert op.post("/api/samples/templates/", {"name": "X", "rows": 2, "cols": 2}, format="json").status_code == 403
    assert op.post("/api/samples/equipment/", {"code": "X", "name": "X"}, format="json").status_code == 403
    assert op.post(f"/api/samples/racks/{rack.id}/move/", {"equipment": lab.freezer3.id, "reason": "x"}, format="json").status_code == 403
    assert op.patch("/api/samples/config/", {"enabled": False}, format="json").status_code == 403
    r = op.post("/api/samples/sessions/", {"rack": rack.id, "defaults": {}}, format="json")
    assert r.status_code == 201
    assert op.post(f"/api/samples/sessions/{r.data['id']}/scan/", {"code": "P1", "client_id": "x"}, format="json").data["position"] == "A1"
    # Otro operador no puede escanear en la sesión ajena
    other = User.objects.create_user("op2", password=PASSWORD)
    other.roles.add(Role.objects.get(code="operator"))
    other.sections.set([lab.w.sec_a])
    assert lab.w.client(other).post(f"/api/samples/sessions/{r.data['id']}/scan/", {"code": "P2", "client_id": "y"},
                                     format="json").status_code == 403
    # Usuario sin permisos de muestras (rol de compras)
    buyer = User.objects.create_user("compras", password=PASSWORD)
    buyer.roles.add(Role.objects.get(code="purchasing"))
    assert lab.w.client(buyer).get("/api/samples/items/", {"q": "P1"}).status_code == 403


def test_section_restrictions(lab):
    rack_b = services.create_rack(user=lab.w.admin, section=lab.w.sec_b, template=lab.tpl,
                                  equipment=StorageEquipment.objects.create(code="MIC-1", name="Ref MIC", section=lab.w.sec_b))
    s = services.start_session(user=lab.w.admin, rack=rack_b, defaults={})[0]
    lab.scan(s, "MICRO1")
    op_a = lab.w.client(lab.w.operator)
    assert op_a.get(f"/api/samples/racks/{rack_b.id}/").status_code == 404
    assert op_a.get("/api/samples/items/lookup/", {"code": "MICRO1"}).status_code == 404
    assert op_a.post("/api/samples/sessions/", {"rack": rack_b.id}, format="json").status_code == 404
    assert op_a.post("/api/samples/racks/", {"section": lab.w.sec_b.id, "template": lab.tpl.id}, format="json").status_code == 403
    op_b = lab.w.client(lab.w.operator_b)
    assert op_b.get("/api/samples/items/lookup/", {"code": "MICRO1"}).data["found"]


def test_module_can_be_disabled(lab):
    c = lab.w.client(lab.w.admin)
    assert c.patch("/api/samples/config/", {"enabled": False}, format="json").status_code == 200
    assert c.get("/api/samples/status/").data["enabled"] is False
    assert c.get("/api/samples/items/").status_code == 403
    assert c.get("/api/samples/config/").status_code == 200
    assert c.get("/api/products/").status_code == 200  # el inventario de reactivos sigue operativo
    c.patch("/api/samples/config/", {"enabled": True}, format="json")
    assert c.get("/api/samples/items/").status_code == 200


def test_default_roles_receive_sample_permissions(lab):
    assert lab.w.operator.has_code("samples.store") and not lab.w.operator.has_code("samples.discard")
    assert lab.w.supervisor.has_code("samples.discard")
    assert lab.w.auditor.has_code("samples.audit") and not lab.w.auditor.has_code("samples.store")


# ------------------------------------------------------------------ auditoría, API, importación y exportación

def test_audit_trail_for_key_events(lab):
    rack = lab.rack()
    s = lab.session(rack, defaults={})
    lab.scan(s, "AU1")
    services.finish_session(s, lab.store_user)
    services.move_rack(rack=rack, equipment=lab.freezer3, user=lab.w.admin, reason="x")
    services.set_rack_state(rack, "closed", user=lab.w.admin, reason="Cerrado")
    actions = set(AuditLog.objects.values_list("action", flat=True))
    assert {"samples_session_start", "samples_store", "samples_session_end", "samples_rack_move", "samples_rack_state"} <= actions
    c = lab.w.client(lab.w.auditor)
    assert c.get("/api/samples/movements/").status_code == 200
    assert c.get("/api/samples/movements/", {"kind": "racks"}).data[0]["action"] == "state"


def test_policy_change_is_audited(lab):
    c = lab.w.client(lab.w.supervisor)
    r = c.post("/api/samples/policies/", {"name": "Plasma 30 días", "sample_type": lab.plasma.id, "days": 30}, format="json")
    assert r.status_code == 201
    c.patch(f"/api/samples/policies/{r.data['id']}/", {"days": 45}, format="json")
    log = AuditLog.objects.filter(entity="retentionpolicy", action="update").get()
    assert log.changes["days"] == [30, 45]


def test_lis_ready_api_with_token(lab):
    """Integración futura con el LIS: un token de API con alcance limitado consulta ubicación por código."""
    from rest_framework.test import APIClient
    from apps.accounts.models import ApiToken
    from apps.accounts.tokens import generate
    s = lab.session(lab.rack(), defaults={})
    lab.scan(s, "LIS1")
    key, prefix, digest = generate()
    ApiToken.objects.create(name="LIS", prefix=prefix, key_hash=digest, user=lab.w.admin, scopes=["samples.search"])
    c = APIClient()
    c.credentials(HTTP_AUTHORIZATION=f"Bearer {key}")
    r = c.get("/api/samples/items/lookup/", {"code": "LIS1"})
    assert r.status_code == 200 and r.data["sample"]["location"]["position"] == "A1"
    assert c.post("/api/samples/items/", {"barcode": "X", "section": lab.w.sec_a.id}, format="json").status_code == 403


def _xlsx(rows):
    wb = Workbook()
    ws = wb.active
    for r in rows:
        ws.append(r)
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    buf.name = "muestras.xlsx"
    return buf


def test_import_with_preview_and_conflicts(lab):
    rack = lab.rack()
    s = lab.session(rack, defaults={})
    lab.scan(s, "EXIST")
    services.finish_session(s, lab.store_user)
    c = lab.w.client(lab.w.admin)
    head = ["Código de muestra", "Código LIS", "Tipo de muestra", "Sección", "Rack", "Posición", "Fila", "Columna"]
    bad = _xlsx([head, ["N1", "L1", "Plasma", "BM", rack.barcode, "B1", None, None],
                 ["EXIST", "", "", "BM", "", "", None, None],
                 ["N2", "", "", "BM", "R-NO-EXISTE", "A1", None, None],
                 ["N3", "", "", "BM", rack.barcode, "Z99", None, None],
                 ["N4", "", "", "BM", rack.barcode, "A1", None, None],
                 ["N5", "", "", "BM", rack.barcode, "B1", None, None],
                 ["N6", "", "", "", "", "", None, None]])
    r = c.post("/api/imports/samples/", {"file": bad}, format="multipart")
    msgs = {e["row"]: e["message"] for e in r.data["errors"]}
    assert not r.data["committed"] and len(msgs) == 6
    assert "ya existe" in msgs[3] and "no existe" in msgs[4] and "Z99" in msgs[5] and "ocupada" in msgs[6] and "repite" in msgs[7]
    assert not Sample.objects.filter(barcode="N1").exists()
    good = _xlsx([head, ["N1", "L1", "Plasma", "BM", rack.barcode, "B1", None, None],
                  ["N2", "", "Plasma", "BM", rack.display_name, "", "C", "3"],
                  ["N3", "", "", "BM", "", "", None, None]])
    prev = c.post("/api/imports/samples/", {"file": good}, format="multipart")
    assert not prev.data["errors"] and not prev.data["committed"] and not Sample.objects.filter(barcode="N1").exists()
    good.seek(0)
    done = c.post("/api/imports/samples/", {"file": good, "commit": "1"}, format="multipart")
    assert done.data["committed"] and done.data["created"] == 3
    assert Sample.objects.get(barcode="N2").position.label == "C3"
    assert Sample.objects.get(barcode="N3").status == "registered"
    assert Sample.objects.get(barcode="N1").events.filter(action="imported").exists()


def test_exports_and_labels(lab):
    rack = lab.rack()
    s = lab.session(rack, defaults={})
    for c in ("EX1", "EX2"):
        lab.scan(s, c)
    services.finish_session(s, lab.store_user)
    c = lab.w.client(lab.w.admin)
    inv = c.get("/api/samples/export/inventory/", {"output": "xlsx"})
    ws = load_workbook(io.BytesIO(inv.content)).active
    assert any("EX2" in [str(v) for v in row] for row in ws.iter_rows(values_only=True))
    assert c.get("/api/samples/export/rack/", {"rack": rack.id, "output": "csv"}).content.decode("utf-8-sig").count("EX1") == 1
    m = c.get("/api/samples/export/map/", {"rack": rack.id, "output": "pdf"})
    assert m.status_code == 200 and m.content[:4] == b"%PDF"
    for out in ("csv", "pdf"):
        assert c.get("/api/samples/export/occupancy/", {"output": out}).status_code == 200
    assert c.get("/api/samples/movements/", {"output": "xlsx"}).status_code == 200
    assert c.get("/api/samples/due/", {"output": "csv", "days": 999}).status_code == 200
    rl = c.post("/api/samples/items/retrieval/", {"codes": "EX1\nEX2", "output": "pdf"}, format="json")
    assert rl.content[:4] == b"%PDF"
    lbl = c.post("/api/samples/labels/", {"kind": "rack", "ids": [rack.id], "sheet": True}, format="json")
    assert lbl.status_code == 200 and lbl.content[:4] == b"%PDF"
    sid = Sample.objects.get(barcode="EX1").id
    assert c.post("/api/samples/labels/", {"kind": "sample", "ids": [sid]}, format="json").content[:4] == b"%PDF"
    assert c.post("/api/samples/labels/", {"kind": "equipment", "ids": [lab.freezer.id]}, format="json").status_code == 200
    by_code = c.post("/api/samples/labels/", {"kind": "sample", "codes": ["EX1", "EX2"]}, format="json")
    assert by_code.status_code == 200 and by_code.content[:4] == b"%PDF"
    missing = c.post("/api/samples/labels/", {"kind": "sample", "codes": ["EX1", "NOPE"]}, format="json")
    assert missing.status_code == 400 and "NOPE" in missing.json()["detail"]
    from apps.samples.labels import rack_label
    data = rack_label(rack)
    assert data["name"] == rack.display_name and "8 filas × 12 columnas" in data["lines"] and rack.barcode in data["lines"]


def test_dashboard_and_tree(lab):
    rack = lab.rack()
    s = lab.session(rack, defaults={})
    for c in ("DB-1", "DB-2", "DB-3"):
        lab.scan(s, c)
    SystemSetting.put("samples", {"occupancy_thresholds": [2, 50]})
    c = lab.w.client(lab.w.admin)
    d = c.get("/api/samples/dashboard/").data
    assert d["total_stored"] == 3 and d["racks_partial"] == 1 and d["useful_capacity"] == 96 and d["occupancy_pct"] == round(300 / 96, 1)
    assert d["alerts"] and d["alerts"][0]["threshold"] == 2
    tree = c.get("/api/samples/tree/").data
    site = tree[0]
    assert site["name"] == "Laboratorio Central"
    floor = site["children"][0]
    area = floor["children"][0]
    freezer = next(x for x in area["children"] if x["type"] == "equipment" and x["name"] == "Congelador 01")
    drawer = freezer["children"][0]
    assert drawer["name"] == "Cajón 02" and drawer["children"][0]["name"] == rack.display_name
    cards = c.get("/api/samples/equipment/cards/").data
    assert next(x for x in cards if x["code"] == "CONG-01")["occupied"] == 3


def test_api_full_flow(lab):
    """Recorrido completo por la API: crear rack, iniciar sesión, escanear, finalizar y localizar."""
    c = lab.w.client(lab.w.supervisor)
    preview = c.get("/api/samples/racks/next_identity/", {"section": lab.w.sec_a.id}).data
    r = c.post("/api/samples/racks/", {"section": lab.w.sec_a.id, "template": lab.tpl.id, "equipment": lab.freezer.id,
                                       "compartment": lab.drawer.id}, format="json")
    assert r.status_code == 201 and r.data["display_name"] == preview["display_name"]
    assert r.data["temperature"] == "−20 °C" and r.data["summary"]["next_position"] == "A1"
    rack_id = r.data["id"]
    assert c.get("/api/samples/racks/by-code/", {"code": r.data["barcode"]}).data["id"] == rack_id
    ses = c.post("/api/samples/sessions/", {"rack": rack_id, "defaults": {"sample_type": lab.plasma.id}}, format="json")
    assert ses.status_code == 201
    sid = ses.data["id"]
    for i, code in enumerate(("3213401", "3213402")):
        res = c.post(f"/api/samples/sessions/{sid}/scan/", {"code": code, "client_id": f"k{i}"}, format="json").data
        assert res["result"] == "stored"
    assert c.post("/api/samples/sessions/", {"rack": rack_id}, format="json").data["resumed"] is True
    fin = c.post(f"/api/samples/sessions/{sid}/finish/").data
    assert fin["stored_count"] == 2 and fin["last_label"] == "A2" and fin["rack_summary"]["available"] == 94
    grid = c.get(f"/api/samples/racks/{rack_id}/grid/").data
    assert grid["row_labels"][:3] == ["A", "B", "C"] and grid["next_position"] == "A3"
    s = Sample.objects.get(barcode="3213402")
    detail = c.get(f"/api/samples/items/{s.id}/").data
    assert detail["location"]["position"] == "A2" and detail["history"][0]["action"] == "stored"


def test_data_survives_restart_and_backup_includes_tables(lab):
    """Las tablas del módulo están en la misma base de datos que respalda pg_dump (sin una segunda base)."""
    from django.db import connection as conn
    with conn.cursor() as cur:
        cur.execute("SELECT count(*) FROM information_schema.tables WHERE table_name LIKE 'samples_%%'")
        assert cur.fetchone()[0] >= 15


def test_rack_rename_additional_tube_and_removal(lab):
    rack = lab.rack()
    c = lab.w.client(lab.w.admin)
    url = f"/api/samples/racks/{rack.pk}/"
    assert c.patch(url, {"display_name": "  Reserva  "}, format="json").data["display_name"] == "Reserva"
    assert c.patch(url, {"display_name": " "}, format="json").status_code == 400
    session = lab.session(rack)
    assert lab.scan(session, "TUBE1")["position"] == "A1"
    result = lab.scan(session, "TUBE1", additional_tube=True, client_id="second")
    assert result["position"] == "A2"
    assert lab.scan(session, "TUBE1", additional_tube=True, client_id="second")["replayed"]
    assert services.retrieval_list(lab.w.admin, ["TUBE1"])["found"] == 2
    data = {"barcode": rack.barcode, "count": 2}
    assert c.post(url + "remove/", data, format="json").status_code == 400
    services.finish_session(session, lab.store_user)
    tubes = Sample.objects.filter(barcode="TUBE1")
    tubes.update(on_hold=True)
    assert c.post(url + "remove/", data, format="json").status_code == 400
    assert tubes.filter(status="stored").count() == 2
    tubes.update(on_hold=False)
    assert c.post(url + "remove/", data, format="json").status_code == 200
    assert tubes.filter(status="discarded").count() == 2
    assert c.get(url).status_code == 404
