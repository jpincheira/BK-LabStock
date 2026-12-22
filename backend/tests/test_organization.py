"""Organización del laboratorio (1.7.0): casos funcionales obligatorios de la sección 29 de la especificación.

Regla que verifican: la SECCIÓN identifica quién usa o administra; la UBICACIÓN identifica dónde está. Son
independientes, pero relacionables."""
import threading
from decimal import Decimal

import pytest
from django.db import connections
from django.db.models import Sum

from apps.accounts.models import Role, User
from apps.catalog.models import Product
from apps.core.exceptions import BusinessError, ConfirmationRequired
from apps.core.models import AuditLog, ImmutableError, OptionItem, OptionList, Section, SystemSetting
from apps.inventory import services as inv
from apps.inventory.models import Location, StockBalance, StockMovement, StockRelocation
from apps.organization import rules as R
from apps.organization import services as org
from apps.reports.definitions import get_report
from apps.samples import services as smp
from apps.samples.models import (ContainerType, Rack, RackTemplate, Sample, SampleType, StorageCompartment,
                                 StorageEquipment, StorageNode)

from .conftest import PASSWORD, World, days


class Org:
    """Laboratorio Central → Primer piso → Refrigerador 01 (2–8 °C, compartido BM + INM) con estantes 02 y 03,
    y Bodega de plásticos (uso general). Tres secciones y un operador por sección."""

    def __init__(self, w=None):
        self.w = w or World()
        w = self.w
        self.bm, self.mic = w.sec_a, w.sec_b
        self.inm = Section.objects.create(code="INM", name="Inmunología")
        self.site = StorageNode.objects.create(code="LC", name="Laboratorio Central", kind="site")
        self.floor1 = StorageNode.objects.create(code="P1", name="Primer piso", kind="floor", parent=self.site)
        self.floor2 = StorageNode.objects.create(code="P2", name="Segundo piso", kind="floor", parent=self.site)
        self.fridge = self.unit("REF-01", "Refrigerador 01", "fridge", self.floor1, mode="shared", sections=[self.bm, self.inm],
                                purpose="reagents", temp=(2, 8), label="2–8 °C")
        self.shelf2 = self.comp(self.fridge, "EST-02", "Estante 02", "shelf")
        self.shelf3 = self.comp(self.fridge, "EST-03", "Estante 03", "shelf")
        self.store = self.unit("BOD-PL", "Bodega de plásticos", "warehouse", self.floor1, purpose="reagents")
        self.op_bm, self.op_mic = w.operator, w.operator_b
        self.op_inm = w.user("operador_inm", "operator", [self.inm])
        for u, s in ((self.op_bm, self.bm), (self.op_mic, self.mic), (self.op_inm, self.inm)):
            u.default_section = s
            u.save(update_fields=["default_section"])
        self.reason = w.reason
        self.tips = Product.objects.create(internal_code="PL-200", name="Puntas de micropipeta 200 µL", unit=w.unit,
                                           has_expiry=False)

    def unit(self, code, name, kind, node=None, mode="general", sections=(), purpose="both", temp=(None, None), label=""):
        u = StorageEquipment.objects.create(code=code, name=name, equipment_type=kind, node=node, usage_mode=mode,
                                            purpose=purpose, temp_min=temp[0], temp_max=temp[1], temperature_label=label)
        u.sections.set(sections)
        org.sync_unit(u)
        return u

    def comp(self, unit, code, name, kind="shelf", parent=None, **kw):
        c = StorageCompartment.objects.create(equipment=unit, code=code, name=name, kind=kind, parent=parent, **kw)
        org.sync_compartment(c)
        return c

    def loc(self, unit, comp=None):
        return Location.objects.get(compartment=comp) if comp else Location.objects.get(storage_unit=unit, compartment__isnull=True)

    def product(self, code, name, sections=(), temperature=None):
        p = Product.objects.create(internal_code=code, name=name, unit=self.w.unit, storage_temperature=temperature)
        p.sections.set(sections)
        return p

    def receive(self, product, location, qty, section, lot="L1", expiry=200, user=None):
        receipt, warnings = inv.register_receipt(user=user or self.w.admin, section=section, items=[{
            "product": product, "location": location, "lot_number": lot,
            "expiry_date": days(expiry) if product.has_expiry else None, "quantity": qty}])
        return receipt.items.get().lot, warnings

    def temperature(self, code, lo, hi):
        lst = OptionList.objects.get(code="temperaturas_almacenamiento")
        return OptionItem.objects.create(option_list=lst, code=code, label=f"{lo} a {hi} °C",
                                         behavior={"temp_min": lo, "temp_max": hi})


@pytest.fixture
def lab(db):
    return Org()


def stock_ids(client, **params):
    resp = client.get("/api/stock/", params)
    assert resp.status_code == 200, resp.content
    return [r["product"] for r in resp.json()["results"]]


# ------------------------------------------------------------------ Caso 1: refrigerador compartido

def test_case01_shared_fridge_single_record_two_sections(lab):
    euro = lab.product("EA-HPV", "EuroArray HPV", [lab.bm])
    dsdna = lab.product("DSDNA", "Anti-dsDNA ELISA", [lab.inm])
    lab.receive(euro, lab.loc(lab.fridge, lab.shelf2), 4, lab.bm, user=lab.w.admin)
    lab.receive(dsdna, lab.loc(lab.fridge, lab.shelf3), 6, lab.inm, user=lab.w.admin)

    # Un único refrigerador: no se duplicó la unidad ni sus direcciones de stock.
    assert StorageEquipment.objects.filter(name="Refrigerador 01").count() == 1
    assert Location.objects.filter(storage_unit=lab.fridge).count() == 3  # unidad completa + 2 estantes
    # Stock compartido: sin sección propietaria.
    assert set(StockBalance.objects.values_list("section_id", flat=True)) == {None}

    bm, inm, mic = (lab.w.client(u) for u in (lab.op_bm, lab.op_inm, lab.op_mic))
    assert stock_ids(bm) == [euro.id]
    assert stock_ids(inm) == [dsdna.id]
    assert stock_ids(mic) == []
    row = bm.get("/api/stock/").json()["results"][0]
    assert row["physical"]["unit"] == "Refrigerador 01" and row["physical"]["compartment"] == "Estante 02"
    assert row["location_path"] == "Laboratorio Central → Primer piso → Refrigerador 01 → Estante 02"
    assert row["physical"]["temperature"] == "2–8 °C" and row["reservation"] == "shared"
    # Ambas secciones ven el mismo refrigerador en el árbol, una sola vez, y solo cuentan lo propio.
    for client in (bm, inm):
        tree = client.get("/api/organization/tree/").json()
        units = [u for u in tree[0]["children"][0]["children"] if u["name"] == "Refrigerador 01"]
        assert len(units) == 1 and units[0]["total"]["stock"] == 1 and units[0]["usage_mode"] == "shared"


# ------------------------------------------------------------------ Caso 2: bodega general

def test_case02_general_warehouse_single_balance_and_consumption_by_section(lab):
    loc = lab.loc(lab.store)
    lot, _ = lab.receive(lab.tips, loc, 100, lab.bm)
    for user, qty in ((lab.op_bm, 20), (lab.op_inm, 10), (lab.op_mic, 5)):
        mv = inv.consume(user=user, lot=lot, location=loc, quantity=qty, reason=lab.reason)
        assert mv.consumer_section_id == user.default_section_id and mv.section_id is None
    # Un único saldo físico de 65: nada se duplicó por sección.
    balances = StockBalance.objects.filter(product=lab.tips)
    assert balances.count() == 1 and balances.get().quantity == 65 and balances.get().section_id is None
    for user in (lab.op_bm, lab.op_inm, lab.op_mic):
        rows = lab.w.client(user).get("/api/stock/", {"section": user.default_section_id}).json()["results"]
        assert [Decimal(r["quantity"]) for r in rows if r["product"] == lab.tips.id] == [Decimal(65)]
    cols, rows = get_report("consumption_by_section")["fn"](lab.w.admin, {})
    by_section = {r[0]: r[3] for r in rows if r[2] == lab.tips.name}
    assert by_section == {"Biología Molecular": 20, "Inmunología": 10, "Microbiología": 5}
    cols, rows = get_report("consumption_shared")["fn"](lab.w.admin, {})
    assert sorted(r[3] for r in rows) == [5, 10, 20]
    # El dashboard consolidado cuenta el saldo una sola vez.
    data = lab.w.client(lab.w.admin).get("/api/dashboard/").json()
    assert Decimal(str(data["total_units"])) == 65 and data["stock_lines"] == 1 and data["shared_lines"] == 1
    assert {r["section"]: Decimal(str(r["out"])) for r in data["by_section"]} == {
        "Biología Molecular": 20, "Inmunología": 10, "Microbiología": 5}


def test_consumer_section_is_independent_from_location_and_selectable(lab):
    """El usuario con varias secciones elige la sección consumidora; se mantiene durante la sesión de escaneo."""
    loc = lab.loc(lab.store)
    lot, _ = lab.receive(lab.tips, loc, 10, lab.bm)
    multi = lab.w.user("multi", "operator", [lab.bm, lab.inm])
    with pytest.raises(BusinessError) as exc:
        inv.consume(user=multi, lot=lot, location=loc, quantity=1, reason=lab.reason)
    assert exc.value.extra["reason"] == "consumer_section_required"
    c = lab.w.client(multi)
    info = c.get("/api/consumer-sections/").json()
    assert {s["name"] for s in info["sections"]} == {"Biología Molecular", "Inmunología"} and info["active"] is None
    body = {"lot": lot.id, "location": loc.id, "quantity": 1, "reason": lab.reason.id}
    r1 = c.post("/api/consume/", {**body, "consumer_section": lab.inm.id}, format="json")
    assert r1.status_code == 201 and r1.json()["consumer_section_name"] == "Inmunología"
    # Segunda lectura sin indicar sección: se mantiene la sección activa de la sesión.
    r2 = c.post("/api/consume/", {**body, "confirm_duplicate": True}, format="json")
    assert r2.status_code == 201 and r2.json()["consumer_section_name"] == "Inmunología"
    assert c.get("/api/consumer-sections/").json()["active"] == lab.inm.id
    c.post("/api/consumer-sections/", {"consumer_section": lab.bm.id}, format="json")
    r3 = c.post("/api/consume/", {**body, "confirm_duplicate": True}, format="json")
    assert r3.json()["consumer_section_name"] == "Biología Molecular"
    # Una sección ajena al usuario se rechaza.
    assert c.post("/api/consume/", {**body, "consumer_section": lab.mic.id, "confirm_duplicate": True},
                  format="json").status_code == 403


# ------------------------------------------------------------------ Caso 3: producto exclusivo en ubicación compartida

def test_case03_exclusive_product_in_shared_location_grants_nothing(lab):
    general = lab.unit("REF-G", "Refrigerador general", "fridge", lab.floor1, purpose="reagents", temp=(2, 8))
    loc = lab.loc(general)
    kit = lab.product("BM-X", "Kit exclusivo BM", [lab.bm])
    lot, _ = lab.receive(kit, loc, 5, lab.bm)
    assert StockBalance.objects.get(lot=lot).section_id is None  # ubicación general: stock no reservado
    # Inmunología y Microbiología comparten el refrigerador, pero no pueden ver ni consumir el producto.
    for user in (lab.op_inm, lab.op_mic):
        with pytest.raises(inv.Forbidden):
            inv.consume(user=user, lot=lot, location=loc, quantity=1, reason=lab.reason)
        c = lab.w.client(user)
        assert stock_ids(c) == []
        assert c.post("/api/scan/", {"code": lot.internal_code}, format="json").json()["candidates"] == []
        assert c.post("/api/consume/", {"lot": lot.id, "location": loc.id, "quantity": 1, "reason": lab.reason.id},
                      format="json").status_code == 403
        assert c.get("/api/organization/contents/", {"unit": general.id}).json()["lots"] == []
    assert StockBalance.objects.get(lot=lot).quantity == 5
    assert inv.consume(user=lab.op_bm, lot=lot, location=loc, quantity=1, reason=lab.reason).consumer_section == lab.bm
    # Un traslado físico no cambia las secciones autorizadas del producto.
    inv.relocate(user=lab.w.admin, lot=lot, from_location=loc, to_location=lab.loc(lab.fridge, lab.shelf2), quantity=4,
                 reason="Reorganización")
    assert list(kit.sections.values_list("id", flat=True)) == [lab.bm.id]
    with pytest.raises(inv.Forbidden):
        inv.consume(user=lab.op_inm, lot=lot, location=lab.loc(lab.fridge, lab.shelf2), quantity=1, reason=lab.reason)


# ------------------------------------------------------------------ Casos 4 y 5: muestras

class SamplesLab:
    def __init__(self, lab):
        self.lab = lab
        w = lab.w
        SystemSetting.put("samples", {"barcode_min_length": 2})
        self.ct, _ = ContainerType.objects.get_or_create(code="microtubo-1-5", defaults={"name": "Microtubo 1,5 mL"})
        self.plasma, _ = SampleType.objects.get_or_create(code="plasma", defaults={"name": "Plasma"})
        self.tpl = smp.save_template(RackTemplate(name="8 × 12 (organización)"), {
            "rows": 8, "cols": 12, "container_type": self.ct, "naming": "alpha_num", "fill_order": "rows",
            "disabled_positions": []}, user=w.admin)
        self.freezer = lab.unit("CONG-03", "Congelador 03", "freezer", lab.floor2, purpose="samples", temp=(-25, -15),
                                label="−20 °C")
        self.drawers = [lab.comp(self.freezer, f"CAJ-0{i}", f"Cajón 0{i}", "drawer") for i in (1, 2, 3)]
        self.freezer2 = lab.unit("CONG-04", "Congelador 04", "freezer", lab.floor2, purpose="samples", temp=(-25, -15),
                                 label="−20 °C")
        self.users = {lab.bm.id: w.supervisor, lab.inm.id: self.sup("sup_inm", lab.inm), lab.mic.id: self.sup("sup_mic", lab.mic)}

    def sup(self, name, section):
        return self.lab.w.user(name, "supervisor", [section])

    def rack_with_sample(self, section, drawer, code):
        user = self.users[section.id]
        rack = smp.create_rack(user=user, section=section, template=self.tpl, equipment=self.freezer, compartment=drawer)
        session, _ = smp.start_session(user=user, rack=rack, defaults={"sample_type": self.plasma.id})
        result = smp.scan(session=session, user=user, code=code, client_id=f"c-{code}")
        assert result["result"] == "stored", result
        smp.finish_session(session, user)
        return rack


def test_case04_racks_of_three_sections_share_one_freezer(lab):
    s = SamplesLab(lab)
    racks = [s.rack_with_sample(sec, drawer, code) for sec, drawer, code in
             ((lab.bm, s.drawers[0], "3213435"), (lab.inm, s.drawers[1], "4400001"), (lab.mic, s.drawers[2], "5500001"))]
    assert {r.equipment_id for r in racks} == {s.freezer.id} and len({r.compartment_id for r in racks}) == 3
    assert [r.section_id for r in racks] == [lab.bm.id, lab.inm.id, lab.mic.id]
    # Búsqueda con ruta física completa.
    found = lab.w.client(s.users[lab.bm.id]).get("/api/organization/locate/", {"q": "3213435"}).json()["samples"]
    assert len(found) == 1 and found[0]["section"] == "Biología Molecular" and found[0]["position"] == "A1"
    assert found[0]["path"]["text"] == "Laboratorio Central → Segundo piso → Congelador 03 → Cajón 01"
    assert found[0]["path"]["temperature"] == "−20 °C" and found[0]["rack"] == racks[0].display_name
    sample = Sample.objects.get(barcode="3213435")
    assert "Congelador 03" in smp.sample_location(sample)["text"] and sample.events.filter(action="stored").exists()
    # Caso 8 (muestras): compartir el congelador no permite ver ni operar racks o muestras de otra sección.
    inm_user = s.users[lab.inm.id]
    assert list(smp.visible_racks(inm_user)) == [racks[1]]
    assert list(smp.visible_samples(inm_user).values_list("barcode", flat=True)) == ["4400001"]
    c = lab.w.client(inm_user)
    assert c.get("/api/organization/locate/", {"q": "3213435"}).json()["samples"] == []
    contents = c.get("/api/organization/contents/", {"unit": s.freezer.id}).json()
    assert [r["display_name"] for r in contents["racks"]] == [racks[1].display_name]
    assert contents["tabs"] == {"reagents": False, "samples": True}  # unidad solo para muestras: sin pestañas de reactivos
    with pytest.raises(BusinessError):
        smp.move_rack(rack=racks[0], equipment=s.freezer2, user=inm_user, reason="Intento ajeno")
    # Una unidad destinada a muestras no admite reactivos.
    with pytest.raises(BusinessError) as exc:
        R.check_store(R.effective(s.freezer), kind="reagents")
    assert exc.value.extra["reason"] == "purpose"
    assert not Location.objects.filter(storage_unit=s.freezer).exists()


def test_case05_rack_move_keeps_identity_positions_and_section(lab):
    s = SamplesLab(lab)
    rack = s.rack_with_sample(lab.bm, s.drawers[0], "3213435")
    user = s.users[lab.bm.id]
    session, _ = smp.start_session(user=user, rack=rack, defaults={"sample_type": s.plasma.id})
    smp.scan(session=session, user=user, code="3213436", client_id="c2")
    smp.finish_session(session, user)
    before = {x.barcode: (x.position_id, x.position.label, x.uid) for x in Sample.objects.filter(position__rack=rack)}
    name, barcode, number, section = rack.display_name, rack.barcode, rack.sequence_number, rack.section_id

    moved, mv = smp.move_rack(rack=rack, equipment=s.freezer2, user=user, reason="Mantención del congelador 03")
    moved.refresh_from_db()
    assert (moved.display_name, moved.barcode, moved.sequence_number, moved.section_id) == (name, barcode, number, section)
    assert moved.equipment_id == s.freezer2.id and moved.compartment_id is None
    after = {x.barcode: (x.position_id, x.position.label, x.uid) for x in Sample.objects.filter(position__rack=rack)}
    assert after == before and set(before) == {"3213435", "3213436"}
    assert mv.from_equipment_id == s.freezer.id and mv.to_equipment_id == s.freezer2.id and mv.sample_count == 2
    # La búsqueda muestra automáticamente la nueva ubicación.
    found = lab.w.client(user).get("/api/organization/locate/", {"q": "3213435"}).json()["samples"][0]
    assert found["path"]["text"] == "Laboratorio Central → Segundo piso → Congelador 04" and found["position"] == "A1"
    assert AuditLog.objects.filter(action="samples_rack_move", object_id=str(rack.pk)).exists()
    # Un destino no autorizado para la sección del rack se rechaza.
    gen = lab.unit("CONG-GEN", "Congelador de Genética", "freezer", lab.floor2, mode="exclusive", sections=[lab.inm],
                   purpose="samples")
    with pytest.raises(BusinessError) as exc:
        smp.move_rack(rack=moved, equipment=gen, user=lab.w.admin, reason="No corresponde")
    assert exc.value.extra["reason"] == "section"


# ------------------------------------------------------------------ Caso 6: temperatura

def test_case06_temperature_warns_or_blocks_by_policy(lab):
    cold = lab.temperature("t-2-8", 2, 8)
    reagent = lab.product("R-28", "Reactivo 2 a 8 °C", [], cold)
    freezer = lab.unit("CONG-R", "Congelador de reactivos", "freezer", lab.floor1, purpose="reagents", temp=(-25, -15),
                       label="−20 °C")
    # Política «advertir» (predeterminada): el ingreso se registra con advertencia.
    lot, warnings = lab.receive(reagent, lab.loc(freezer), 3, lab.bm)
    assert warnings and "no cumple la temperatura" in warnings[0] and StockBalance.objects.get(lot=lot).quantity == 3
    # Un traslado exige confirmación explícita y deja registrada la advertencia.
    ok, _ = lab.receive(reagent, lab.loc(lab.fridge, lab.shelf2), 3, lab.bm, lot="L2")
    kwargs = dict(user=lab.w.admin, lot=ok, from_location=lab.loc(lab.fridge, lab.shelf2), to_location=lab.loc(freezer),
                  quantity=1, reason="Prueba")
    with pytest.raises(ConfirmationRequired) as exc:
        inv.relocate(**kwargs)
    assert exc.value.extra["confirm"] == "temperature"
    assert inv.relocate(confirm_temperature=True, **kwargs).warnings
    # La verificación previa distingue advertencias de bloqueos.
    c = lab.w.client(lab.w.admin)
    check = c.post("/api/organization/check/", {"unit": freezer.id, "product": reagent.id}, format="json").json()
    assert check["ok"] and check["warnings"] and check["blocked"] is None
    # Política «bloquear»: restricción obligatoria.
    SystemSetting.put("storage_temperature_policy", "block")
    with pytest.raises(BusinessError) as exc:
        lab.receive(reagent, lab.loc(freezer), 1, lab.bm, lot="L3")
    assert exc.value.extra["reason"] == "temperature" and not isinstance(exc.value, ConfirmationRequired)
    with pytest.raises(BusinessError):
        inv.relocate(confirm_temperature=True, **kwargs)
    check = c.post("/api/organization/check/", {"unit": freezer.id, "product": reagent.id}, format="json").json()
    assert not check["ok"] and check["reason"] == "temperature"
    # Una bodega sin temperatura configurada no genera advertencias (el campo no es obligatorio).
    _, warnings = lab.receive(reagent, lab.loc(lab.store), 1, lab.bm, lot="L4")
    assert warnings == []


# ------------------------------------------------------------------ Caso 8: permisos

def test_case08_sharing_a_location_does_not_expose_other_sections(lab):
    bm_kit, inm_kit = lab.product("K-BM", "Kit BM", [lab.bm]), lab.product("K-INM", "Kit INM", [lab.inm])
    lot_bm, _ = lab.receive(bm_kit, lab.loc(lab.fridge, lab.shelf2), 5, lab.bm)
    lot_inm, _ = lab.receive(inm_kit, lab.loc(lab.fridge, lab.shelf2), 5, lab.inm)
    inv.consume(user=lab.op_bm, lot=lot_bm, location=lab.loc(lab.fridge, lab.shelf2), quantity=1, reason=lab.reason)
    c = lab.w.client(lab.op_inm)
    # Existencias, lotes, movimientos, contenido de la unidad e informes: solo lo de su sección.
    assert stock_ids(c) == [inm_kit.id]
    assert c.get(f"/api/stock/?product={bm_kit.id}").json()["results"] == []
    assert c.get(f"/api/lots/{lot_bm.id}/").status_code == 404
    assert all(m["product"] == inm_kit.id for m in c.get("/api/movements/").json()["results"])
    contents = c.get("/api/organization/contents/", {"unit": lab.fridge.id}).json()
    assert [x["product"] for x in contents["products"]] == ["Kit INM"]
    assert all(h["product"] == "Kit INM" for h in contents["history"])
    assert c.get("/api/organization/locate/", {"q": "Kit BM"}).json()["reagents"] == []
    _, rows = get_report("stock_by_location")["fn"](lab.op_inm, {})
    assert [r[8] for r in rows] == ["Kit INM"]
    # Tampoco puede modificar: revertir o trasladar existencias de la otra sección.
    mv = StockMovement.objects.filter(lot=lot_bm, type="OUT").get()
    sup_inm = lab.w.user("sup_inm2", "supervisor", [lab.inm])
    with pytest.raises(inv.Forbidden):
        inv.reverse_movement(movement=mv, user=sup_inm, justification="x")
    with pytest.raises(inv.Forbidden):
        inv.relocate(user=sup_inm, lot=lot_bm, from_location=lab.loc(lab.fridge, lab.shelf2),
                     to_location=lab.loc(lab.fridge, lab.shelf3), quantity=1, reason="x")
    # Microbiología no está autorizada en el refrigerador: no puede ingresar en él.
    with pytest.raises(BusinessError):
        lab.receive(lab.tips, lab.loc(lab.fridge), 1, lab.mic)
    # Permisos del módulo: un operador ve la organización pero no la administra; el backend lo impide.
    assert c.get("/api/organization/tree/").status_code == 200
    assert c.post("/api/organization/units/", {"code": "X", "name": "X"}, format="json").status_code == 403
    assert c.patch(f"/api/organization/units/{lab.fridge.id}/", {"usage_mode": "general"}, format="json").status_code == 403
    assert c.post("/api/organization/nodes/", {"code": "N", "name": "N"}, format="json").status_code == 403
    assert c.post("/api/relocations/", {}, format="json").status_code == 403
    assert c.post("/api/organization/release-reservations/", {"unit": lab.fridge.id, "reason": "x"},
                  format="json").status_code == 403


def test_restrictions_and_deactivation_need_their_own_permissions(lab):
    role = Role.objects.create(code="editor_org", name="Editor de unidades",
                               permissions=["organization.view", "organization.units_manage", "organization.compartments_manage"])
    editor = User.objects.create_user("editor", password=PASSWORD, all_sections=True)
    editor.roles.add(role)
    c = lab.w.client(editor)
    assert c.patch(f"/api/organization/units/{lab.store.id}/", {"name": "Bodega central"}, format="json").status_code == 200
    r = c.patch(f"/api/organization/units/{lab.store.id}/", {"purpose": "both"}, format="json")
    assert r.status_code == 400 and "restricciones" in str(r.json())
    r = c.patch(f"/api/organization/units/{lab.store.id}/", {"is_active": False}, format="json")
    assert r.status_code == 400 and "desactivar" in str(r.json())


# ------------------------------------------------------------------ Caso 9: desactivación

def test_case09_cannot_deactivate_unit_with_stock_or_racks(lab):
    lot, _ = lab.receive(lab.tips, lab.loc(lab.store), 10, lab.bm)
    c = lab.w.client(lab.w.admin)
    r = c.patch(f"/api/organization/units/{lab.store.id}/", {"is_active": False}, format="json")
    assert r.status_code == 400 and r.json()["reason"] == "has_contents"
    assert "contiene 1 existencia(s)" in r.json()["detail"] and "Trasládelos" in r.json()["detail"]
    lab.store.refresh_from_db()
    assert lab.store.is_active
    # Compartimento con existencias: también se impide.
    shelf = lab.comp(lab.store, "EST-A", "Estantería A")
    inv.relocate(user=lab.w.admin, lot=lot, from_location=lab.loc(lab.store), to_location=lab.loc(lab.store, shelf),
                 quantity=10, reason="Orden")
    r = c.patch(f"/api/organization/compartments/{shelf.id}/", {"is_active": False}, format="json")
    assert r.status_code == 400 and r.json()["reason"] == "has_contents"
    # Unidad con racks activos.
    s = SamplesLab(lab)
    s.rack_with_sample(lab.bm, s.drawers[0], "770001")
    r = c.patch(f"/api/organization/units/{s.freezer.id}/", {"is_active": False}, format="json")
    assert r.status_code == 400 and "rack(s) activo(s)" in r.json()["detail"]
    # Tras vaciarla se puede desactivar; queda visible en el historial y no admite nuevos almacenamientos.
    inv.consume(user=lab.w.admin, lot=lot, location=lab.loc(lab.store, shelf), quantity=10, reason=lab.reason,
                consumer_section=lab.bm)
    assert c.patch(f"/api/organization/units/{lab.store.id}/", {"is_active": False}, format="json").status_code == 200
    loc = lab.loc(lab.store)
    assert not loc.is_active and StockMovement.objects.filter(location__storage_unit=lab.store).count() == 4
    with pytest.raises(BusinessError):
        lab.receive(lab.tips, loc, 1, lab.bm, lot="L9")
    audit_row = AuditLog.objects.filter(entity="storageequipment", object_id=str(lab.store.id), action="update").latest("id")
    assert audit_row.changes["is_active"] == [True, False]
    # Sin eliminación física por la API.
    assert c.delete(f"/api/organization/units/{lab.store.id}/").status_code in (403, 405)


# ------------------------------------------------------------------ Caso 10: dashboard

def test_case10_dashboard_filters_are_independent_and_do_not_double_count(lab):
    shared = lab.product("SH-1", "Buffer compartido", [lab.bm, lab.inm])
    only_bm = lab.product("BM-1", "Kit BM", [lab.bm])
    lab.receive(shared, lab.loc(lab.fridge, lab.shelf2), 40, lab.bm)
    lab.receive(only_bm, lab.loc(lab.fridge, lab.shelf3), 7, lab.bm)
    lab.receive(lab.tips, lab.loc(lab.store), 100, lab.bm)
    c = lab.w.client(lab.w.admin)
    total = c.get("/api/dashboard/").json()
    assert Decimal(str(total["total_units"])) == 147 and total["stock_lines"] == 3  # el compartido cuenta una vez
    bm = c.get("/api/dashboard/", {"section": lab.bm.id}).json()
    inm = c.get("/api/dashboard/", {"section": lab.inm.id}).json()
    assert Decimal(str(bm["total_units"])) == 147 and Decimal(str(inm["total_units"])) == 140  # saldo físico real
    # Sección + ubicación física: filtros independientes y combinables; el servidor devuelve los filtros aplicados,
    # de modo que una actualización automática con los mismos parámetros conserva la selección.
    params = {"section": lab.inm.id, "unit": lab.fridge.id}
    first = c.get("/api/dashboard/", params).json()
    again = c.get("/api/dashboard/", params).json()
    assert Decimal(str(first["total_units"])) == 40 and first["filters"] == {"section": str(lab.inm.id), "unit": str(lab.fridge.id)}
    assert again["filters"] == first["filters"] and again["total_units"] == first["total_units"]
    assert Decimal(str(c.get("/api/dashboard/", {"floor": lab.floor1.id}).json()["total_units"])) == 147
    assert Decimal(str(c.get("/api/dashboard/", {"usage_mode": "general"}).json()["total_units"])) == 100
    assert Decimal(str(c.get("/api/dashboard/", {"compartment": lab.shelf3.id}).json()["total_units"])) == 7
    # Suma consolidada = suma de saldos físicos (sin multiplicar por secciones autorizadas).
    assert StockBalance.objects.aggregate(t=Sum("quantity"))["t"] == 147


# ------------------------------------------------------------------ Caso 11: concurrencia

@pytest.mark.django_db(transaction=True)
def test_case11_concurrent_consumption_from_different_sections():
    lab = Org()
    loc = lab.loc(lab.store)
    lot, _ = lab.receive(lab.tips, loc, 30, lab.bm)
    users = [lab.op_bm, lab.op_inm, lab.op_mic] * 15  # 45 intentos de 1 unidad sobre 30 disponibles
    results, barrier = [], threading.Barrier(len(users))

    def worker(user, i):
        try:
            barrier.wait()
            inv.consume(user=user, lot=lot, location=loc, quantity=1, reason=lab.reason, idempotency_key=f"k-{i}")
            results.append("ok")
        except inv.InsufficientStock:
            results.append("insufficient")
        except Exception as exc:  # pragma: no cover - cualquier otro error hace fallar la prueba
            results.append(repr(exc))
        finally:
            connections.close_all()

    threads = [threading.Thread(target=worker, args=(u, i)) for i, u in enumerate(users)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert results.count("ok") == 30 and results.count("insufficient") == 15
    balance = StockBalance.objects.get(lot=lot, location=loc)
    assert balance.quantity == 0 and StockBalance.objects.filter(lot=lot).count() == 1
    outs = StockMovement.objects.filter(lot=lot, type="OUT")
    assert outs.count() == 30 and outs.aggregate(t=Sum("quantity"))["t"] == -30
    assert not StockMovement.objects.filter(balance_after__lt=0).exists()
    per_section = dict(outs.values_list("consumer_section__name").annotate(t=Sum("quantity")))
    assert sum(per_section.values()) == -30 and set(per_section) <= {"Biología Molecular", "Inmunología", "Microbiología"}
    # Reintento con la misma clave: no descuenta dos veces.
    done = outs.first()
    again = inv.consume(user=done.user, lot=lot, location=loc, quantity=1, reason=lab.reason, idempotency_key=done.idempotency_key)
    assert StockMovement.objects.filter(lot=lot, type="OUT").count() == 30 and again.pk == done.pk


# ------------------------------------------------------------------ traslados, restricciones, duplicados, auditoría

def test_relocation_keeps_reservation_authorizations_and_history(lab):
    kit = lab.product("K-1", "Kit trasladable", [lab.bm])
    origin, dest = lab.loc(lab.fridge, lab.shelf2), lab.loc(lab.fridge, lab.shelf3)
    lot, _ = lab.receive(kit, origin, 10, lab.bm)
    c = lab.w.client(lab.w.admin)
    r = c.post("/api/relocations/", {"lot": lot.id, "from_location": origin.id, "to_location": dest.id, "quantity": "4",
                                     "reason": "Reorganización del refrigerador", "notes": "Estante lleno",
                                     "idempotency_key": "rel-1"}, format="json")
    assert r.status_code == 201, r.content
    body = r.json()
    assert body["from_path"].endswith("Refrigerador 01 → Estante 02") and body["to_path"].endswith("Estante 03")
    assert c.post("/api/relocations/", {"lot": lot.id, "from_location": origin.id, "to_location": dest.id, "quantity": "4",
                                        "reason": "Reorganización del refrigerador", "idempotency_key": "rel-1"},
                  format="json").json()["id"] == body["id"]  # idempotente
    assert StockBalance.objects.get(lot=lot, location=origin).quantity == 6
    assert StockBalance.objects.get(lot=lot, location=dest).quantity == 4
    assert StockBalance.objects.filter(lot=lot).aggregate(t=Sum("quantity"))["t"] == 10  # no se creó ni perdió stock
    rel = StockRelocation.objects.get()
    assert sorted(rel.movements.values_list("type", "quantity")) == [("TRI", Decimal(4)), ("TRO", Decimal(-4))]
    assert rel.user == lab.w.admin and rel.reason and rel.notes == "Estante lleno"
    assert list(kit.sections.all()) == [lab.bm]
    with pytest.raises(ImmutableError):
        rel.reason = "otro"
        rel.save()
    assert AuditLog.objects.filter(action="stock_relocated").count() == 1
    _, rows = get_report("relocations")["fn"](lab.w.admin, {})
    assert len(rows) == 1 and rows[0][3] == 4
    with pytest.raises(inv.InsufficientStock):
        inv.relocate(user=lab.w.admin, lot=lot, from_location=origin, to_location=dest, quantity=7, reason="Demasiado")
    # Los traslados no cuentan como consumo.
    _, rows = get_report("consumption_by_section")["fn"](lab.w.admin, {})
    assert rows == []


def test_compartments_inherit_and_never_widen(lab):
    c = lab.w.client(lab.w.admin)
    base = {"equipment": lab.fridge.id, "name": "Bandeja", "kind": "tray"}
    # Hereda: mismas secciones y finalidad que la unidad.
    r = c.post("/api/organization/compartments/", {**base, "code": "B1"}, format="json")
    assert r.status_code == 201 and r.json()["effective"]["sections"] == sorted([lab.bm.id, lab.inm.id])
    assert r.json()["effective"]["kinds"] == ["reagents"]
    # Restringe: exclusivo de una de las secciones de la unidad.
    r = c.post("/api/organization/compartments/", {**base, "code": "B2", "usage_mode": "exclusive", "sections": [lab.inm.id]},
               format="json")
    assert r.status_code == 201 and r.json()["effective"]["usage_mode"] == "exclusive"
    comp = StorageCompartment.objects.get(pk=r.json()["id"])
    with pytest.raises(BusinessError):  # Biología Molecular no puede ingresar en la bandeja exclusiva de Inmunología
        lab.receive(lab.tips, lab.loc(lab.fridge, comp), 1, lab.bm)
    # No puede ampliar: sección no autorizada por la unidad, uso general, o finalidad distinta.
    for extra in ({"usage_mode": "exclusive", "sections": [lab.mic.id]}, {"usage_mode": "general"},
                  {"purpose": "samples"}, {"purpose": "both"}):
        r = c.post("/api/organization/compartments/", {**base, "code": "BX", **extra}, format="json")
        assert r.status_code == 400, extra
    # Modalidades de la unidad: compartida exige dos o más; exclusiva, exactamente una; general, ninguna.
    unit = {"code": "U1", "name": "Unidad", "equipment_type": "cabinet"}
    assert c.post("/api/organization/units/", {**unit, "usage_mode": "shared", "sections": [lab.bm.id]}, format="json").status_code == 400
    assert c.post("/api/organization/units/", {**unit, "usage_mode": "exclusive", "sections": [lab.bm.id, lab.inm.id]},
                  format="json").status_code == 400
    r = c.post("/api/organization/units/", {**unit, "usage_mode": "general", "sections": [lab.bm.id]}, format="json")
    assert r.status_code == 201 and r.json()["sections"] == [] and r.json()["temp_min"] is None  # temperatura opcional
    # La jerarquía de infraestructura no admite ciclos.
    assert c.patch(f"/api/organization/nodes/{lab.site.id}/", {"parent": lab.floor1.id}, format="json").status_code == 400


def test_unit_changes_are_audited_with_old_and_new_values(lab):
    c = lab.w.client(lab.w.admin)
    r = c.patch(f"/api/organization/units/{lab.fridge.id}/", {
        "name": "Refrigerador 01-A", "temp_min": "3.0", "usage_mode": "exclusive", "sections": [lab.bm.id],
        "node": lab.floor2.id}, format="json")
    assert r.status_code == 200, r.content
    changes = AuditLog.objects.filter(entity="storageequipment", object_id=str(lab.fridge.id)).latest("id").changes
    assert changes["name"] == ["Refrigerador 01", "Refrigerador 01-A"]
    assert changes["usage_mode"] == ["shared", "exclusive"]
    assert changes["sections"] == [["Biología Molecular", "Inmunología"], ["Biología Molecular"]]
    assert changes["temp_min"][1] == "3.0" and changes["node"] == ["Primer piso", "Segundo piso"]
    # La dirección de stock se mantiene sincronizada; los movimientos históricos no cambian.
    loc = lab.loc(lab.fridge)
    assert loc.name == "Refrigerador 01-A" and loc.temp_min == Decimal("3.0")
    r = c.post("/api/organization/compartments/", {"equipment": lab.fridge.id, "code": "N1", "name": "Nuevo"}, format="json")
    assert AuditLog.objects.filter(entity="storagecompartment", action="create", object_id=str(r.json()["id"])).exists()


def test_duplicate_candidates_are_listed_and_never_merged_automatically(lab):
    s = SamplesLab(lab)
    twin = lab.unit("REF-01-INV", "Refrigerador 01", "fridge", lab.floor1, mode="exclusive", sections=[lab.bm],
                    purpose="reagents")
    shelf = lab.comp(twin, "EST-X", "Estante X")
    kit = lab.product("K-D", "Kit duplicados", [lab.bm])
    lot, _ = lab.receive(kit, lab.loc(twin, shelf), 5, lab.bm)
    balance_id, loc_id = StockBalance.objects.get(lot=lot).id, lab.loc(twin, shelf).id
    c = lab.w.client(lab.w.admin)
    pairs = c.get("/api/organization/duplicates/").json()
    assert len(pairs) == 1 and {pairs[0]["a"]["id"], pairs[0]["b"]["id"]} == {lab.fridge.id, twin.id}
    assert set(pairs[0]["reasons"]) == {"Mismo nombre", "Código equivalente"}
    assert StorageEquipment.objects.filter(name="Refrigerador 01", is_active=True).count() == 2  # nada se fusionó
    # Integración explícita: exige confirmación; conserva saldos, lote, dirección de stock y movimientos.
    body = {"action": "consolidate", "source": twin.id, "target": lab.fridge.id}
    assert c.post("/api/organization/duplicates/", body, format="json").status_code == 400
    moves = list(StockMovement.objects.filter(lot=lot).values_list("id", "location_id", "balance_after"))
    r = c.post("/api/organization/duplicates/", {**body, "confirm": True, "notes": "Mismo equipo físico"}, format="json")
    assert r.status_code == 200, r.content
    twin.refresh_from_db()
    b = StockBalance.objects.get(pk=balance_id)
    assert not twin.is_active and b.quantity == 5 and b.location_id == loc_id and b.section_id == lab.bm.id
    assert b.location.storage_unit_id == lab.fridge.id
    assert org.location_path(b.location)["text"].endswith("Refrigerador 01 → Refrigerador 01 → Estante X")
    assert list(StockMovement.objects.filter(lot=lot).values_list("id", "location_id", "balance_after")) == moves
    assert AuditLog.objects.filter(action="organization_consolidate").exists()
    assert c.get("/api/organization/duplicates/").json() == []
    # «Son distintas»: el par deja de proponerse.
    other = lab.unit("CONG-03-INV", "Congelador 03", "freezer", lab.floor1, purpose="reagents")
    assert len(c.get("/api/organization/duplicates/").json()) == 1
    c.post("/api/organization/duplicates/", {"action": "distinct", "unit_a": other.id, "unit_b": s.freezer.id}, format="json")
    assert c.get("/api/organization/duplicates/").json() == []


def test_exclusive_unit_reserves_stock_and_release_makes_it_shared(lab):
    excl = lab.unit("REF-BM", "Refrigerador BM", "fridge", lab.floor1, mode="exclusive", sections=[lab.bm], purpose="reagents")
    buffer = lab.product("BUF", "Buffer para todos", [])
    lot, _ = lab.receive(buffer, lab.loc(excl), 10, lab.bm)
    assert StockBalance.objects.get(lot=lot).section_id == lab.bm.id  # uso exclusivo → stock reservado
    with pytest.raises(inv.Forbidden):
        inv.consume(user=lab.op_inm, lot=lot, location=lab.loc(excl), quantity=1, reason=lab.reason)
    c = lab.w.client(lab.w.admin)
    c.patch(f"/api/organization/units/{excl.id}/", {"usage_mode": "general", "sections": []}, format="json")
    assert StockBalance.objects.get(lot=lot).section_id == lab.bm.id  # cambiar la unidad no libera reservas existentes
    assert len(c.get("/api/organization/release-reservations/", {"unit": excl.id}).json()) == 1
    r = c.post("/api/organization/release-reservations/", {"unit": excl.id, "reason": "Pasa a uso general"}, format="json")
    assert r.json() == {"released": 1} and StockBalance.objects.get(lot=lot).section_id is None
    mv = inv.consume(user=lab.op_inm, lot=lot, location=lab.loc(excl), quantity=1, reason=lab.reason)
    assert mv.consumer_section == lab.inm
    assert AuditLog.objects.filter(action="organization_release_reservations").exists()


def test_tree_contents_labels_and_search(lab):
    euro = lab.product("EA-HPV", "EuroArray HPV", [lab.bm])
    lot, _ = lab.receive(euro, lab.loc(lab.fridge, lab.shelf2), 4, lab.bm)
    c = lab.w.client(lab.w.admin)
    tree = c.get("/api/organization/tree/").json()
    floor = next(n for n in tree[0]["children"] if n["name"] == "Primer piso")
    fridge = next(u for u in floor["children"] if u["code"] == "REF-01")
    shelves = {s["name"]: s for s in fridge["children"]}
    assert shelves["Estante 02"]["occupied"] and not shelves["Estante 03"]["occupied"]
    assert fridge["temperature"] == "2–8 °C" and fridge["kinds"] == ["reagents"] and fridge["unit_type"] == "fridge"
    data = c.get("/api/organization/contents/", {"compartment": lab.shelf2.id}).json()
    assert data["path"]["text"] == "Laboratorio Central → Primer piso → Refrigerador 01 → Estante 02"
    assert data["products"][0]["quantity"] in (4, "4.000") and data["tabs"] == {"reagents": True, "samples": False}
    found = c.get("/api/organization/locate/", {"q": "EuroArray"}).json()["reagents"][0]
    assert found["authorized_sections"] == ["Biología Molecular"] and found["path"]["site"] == "Laboratorio Central"
    assert found["path"]["floor"] == "Primer piso" and found["path"]["unit"]["name"] == "Refrigerador 01"
    assert found["lot"] == "L1" and Decimal(str(found["quantity"])) == 4
    # Etiqueta identificativa con código propio.
    r = c.post("/api/organization/labels/", {"units": [lab.fridge.id], "compartments": [lab.shelf2.id]}, format="json")
    assert r.status_code == 200 and r["Content-Type"] == "application/pdf" and r.content[:4] == b"%PDF"
    lab.fridge.refresh_from_db()
    assert lab.fridge.barcode == f"UA{lab.fridge.id:06d}"
    assert c.get("/api/organization/resolve/", {"code": lab.fridge.barcode}).json()["unit"] == lab.fridge.id
    # El producto muestra su modalidad de uso de forma explícita.
    p = c.get(f"/api/products/{euro.id}/").json()
    assert p["section_mode"] == {"mode": "one", "label": "Una sección"}
    assert c.get(f"/api/products/{lab.tips.id}/").json()["section_mode"]["label"] == "Todas las secciones"


def test_default_location_is_a_suggestion_and_legacy_api_creates_central_records(lab):
    c = lab.w.client(lab.w.admin)
    euro = lab.product("EA-HPV", "EuroArray HPV", [lab.bm])
    loc = lab.loc(lab.fridge, lab.shelf2)
    r = c.patch(f"/api/products/{euro.id}/", {"default_location": loc.id}, format="json")
    assert r.status_code == 200 and r.json()["default_location_path"].endswith("Refrigerador 01 → Estante 02")
    # La existencia real puede estar en otro lugar.
    lot, _ = lab.receive(euro, lab.loc(lab.fridge, lab.shelf3), 2, lab.bm)
    assert StockBalance.objects.get(lot=lot).location.compartment == lab.shelf3
    # Una ubicación no autorizada para las secciones del producto no puede ser su predeterminada.
    mic_unit = lab.unit("REF-MIC", "Refrigerador MIC", "fridge", lab.floor1, mode="exclusive", sections=[lab.mic], purpose="reagents")
    assert c.patch(f"/api/products/{euro.id}/", {"default_location": lab.loc(mic_unit).id}, format="json").status_code == 400
    # API de ubicaciones de 1.6.0: crear una ubicación registra su unidad (y su compartimento) una sola vez.
    r = c.post("/api/locations/", {"code": "ARM-1", "name": "Armario 1", "type": "cabinet", "section": lab.bm.id}, format="json")
    assert r.status_code == 201, r.content
    unit = StorageEquipment.objects.get(pk=r.json()["storage_unit"])
    assert unit.usage_mode == "exclusive" and list(unit.sections.all()) == [lab.bm] and unit.purpose == "reagents"
    r2 = c.post("/api/locations/", {"code": "ARM-1-C1", "name": "Cajón 1", "type": "drawer", "parent": r.json()["id"]}, format="json")
    assert r2.status_code == 201 and r2.json()["storage_unit"] == unit.id and r2.json()["compartment"]
    assert r2.json()["physical_path"] == "Armario 1 → Cajón 1"


def test_import_product_central_and_satellite(lab):
    from django.core.files.uploadedfile import SimpleUploadedFile

    api = lab.w.client(lab.w.admin)
    central = lab.unit("REF-C01", "Refrigerador central", "fridge", lab.floor1, purpose="reagents")
    satellite = lab.unit("CONG-S02", "Congelador satélite", "freezer", lab.floor1,
                         mode="exclusive", sections=[lab.bm], purpose="reagents")
    data = f"Código,Nombre,Unidad,Secciones,Ubicaciones\nKIT-Z,Kit,kit,{lab.bm.code},REF-C01; CONG-S02\n"
    response = api.post("/api/imports/products/", {"file": SimpleUploadedFile("kits.csv", data.encode()),
                                                  "commit": "1"}, format="multipart")
    assert response.data["committed"], response.data
    product = Product.objects.get(internal_code="KIT-Z")
    detail = api.get(f"/api/products/{product.pk}/").json()
    assert detail["default_location"] == lab.loc(central).pk
    assert detail["additional_locations"] == [lab.loc(satellite).pk]
    assert not StockBalance.objects.filter(product=product).exists()
