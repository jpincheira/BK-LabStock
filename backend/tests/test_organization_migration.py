"""Caso 7 — Migración 1.6.0 → 1.7.0: se conserva todo, no se fusiona nada por nombre y el stock sigue reservado."""
import datetime
from decimal import Decimal

import pytest
from django.db import connection
from django.db.migrations.executor import MigrationExecutor

BEFORE = [("inventory", "0012_v150_count_scan"), ("samples", "0002_integrity_and_catalogs"),
          ("accounts", "0015_v160_samples_permissions"), ("organization", None)]


def migrate(targets):
    executor = MigrationExecutor(connection)
    executor.migrate(targets)
    executor.loader.build_graph()
    return executor


@pytest.mark.django_db(transaction=True)
def test_case07_upgrade_from_160_preserves_everything_and_merges_nothing():
    executor = migrate(BEFORE)
    old = executor.loader.project_state(BEFORE[:3]).apps
    Section, User, Role = old.get_model("core", "Section"), old.get_model("accounts", "User"), old.get_model("accounts", "Role")
    Unit, Product = old.get_model("catalog", "UnitOfMeasure"), old.get_model("catalog", "Product")
    Location, Lot = old.get_model("inventory", "Location"), old.get_model("inventory", "Lot")
    Balance, Movement = old.get_model("inventory", "StockBalance"), old.get_model("inventory", "StockMovement")
    Equipment, Compartment = old.get_model("samples", "StorageEquipment"), old.get_model("samples", "StorageCompartment")
    Rack, Position, Sample = (old.get_model("samples", m) for m in ("Rack", "RackPosition", "Sample"))

    bm = Section.objects.create(code="BMM", name="Biología Molecular (mig)")
    inm = Section.objects.create(code="INMM", name="Inmunología (mig)")
    user = User.objects.create(username="mig_user", password="x")
    custom = Role.objects.create(code="rol_mig", name="Rol institucional", permissions=["inventory.view", "locations.manage"])
    viewer = Role.objects.create(code="rol_lector", name="Solo lectura", permissions=["inventory.view"])
    unit = Unit.objects.create(code="u_mig", name="Unidad")
    product = Product.objects.create(internal_code="MIG-1", name="Reactivo migrado", unit=unit)
    product.sections.add(bm)
    # Mismo refrigerador físico registrado dos veces (una por sección) + un equipo de muestras con el mismo código.
    r_bm = Location.objects.create(code="REF-01", name="Refrigerador 01", type="fridge", section=bm, temp_min=2, temp_max=8,
                                   responsible=user)
    shelf = Location.objects.create(code="REF-01-E2", name="Estante 02", type="shelf", section=bm, parent=r_bm, temp_min=2, temp_max=8)
    tray = Location.objects.create(code="REF-01-E2-B1", name="Bandeja 1", type="tray", section=bm, parent=shelf)
    r_inm = Location.objects.create(code="REF-01-INM", name="Refrigerador 01", type="fridge", section=inm)
    retired = Location.objects.create(code="ARM-OLD", name="Armario retirado", type="cabinet", section=inm, is_active=False)
    freezer = Equipment.objects.create(code="REF-01", name="Refrigerador 01", equipment_type="fridge", section=bm)
    shared_freezer = Equipment.objects.create(code="CONG-03", name="Congelador 03", equipment_type="freezer")
    drawer = Compartment.objects.create(equipment=shared_freezer, code="CAJ-01", name="Cajón 01", kind="drawer")
    product.default_location = shelf
    product.save()
    lot = Lot.objects.create(product=product, lot_number="LM1", internal_code="LOT-MIG-1",
                             expiry_date=datetime.date(2030, 1, 1))
    balance = Balance.objects.create(product=product, lot=lot, location=tray, section=bm, quantity=Decimal(7))
    Balance.objects.create(product=product, lot=lot, location=r_inm, section=inm, quantity=Decimal(0))
    mv_in = Movement.objects.create(type="IN", product=product, lot=lot, location=tray, section=bm, quantity=Decimal(10),
                                    balance_before=0, balance_after=10, user=user)
    mv_out = Movement.objects.create(type="OUT", product=product, lot=lot, location=tray, section=bm, quantity=Decimal(-3),
                                     balance_before=10, balance_after=7, user=user)
    rack = Rack.objects.create(display_name="BMM-20260101-001", barcode="RK-MIG-1", section=bm,
                               created_date=datetime.date(2026, 1, 1), sequence_number=1, geometry={"rows": 2, "cols": 2},
                               rows=2, cols=2, equipment=shared_freezer, compartment=drawer)
    pos = Position.objects.create(rack=rack, row=0, col=0, label="A1")
    sample = Sample.objects.create(barcode="3213435", section=bm, position=pos, status="stored")
    counts = {m.__name__: m.objects.count() for m in (Location, Lot, Balance, Movement, Equipment, Compartment, Rack, Position, Sample)}

    executor = migrate(MigrationExecutor(connection).loader.graph.leaf_nodes())

    from apps.accounts.models import Role as NewRole
    from apps.accounts.models import User as NewUser
    from apps.catalog.models import Product as NewProduct
    from apps.core.defaults import ensure_base_catalogs
    from apps.core.models import OptionItem
    from apps.inventory import services as inv
    from apps.inventory.models import Location as L
    from apps.inventory.models import StockBalance, StockMovement
    from apps.organization import rules as R
    from apps.organization import services as org
    from apps.samples import models as sm

    # Nada se eliminó: mismas ubicaciones, lotes, saldos, movimientos, racks, posiciones y muestras, con sus ids.
    assert L.objects.count() == counts["Location"] and StockBalance.objects.count() == counts["StockBalance"]
    assert StockMovement.objects.count() == counts["StockMovement"] and sm.Rack.objects.count() == counts["Rack"]
    assert sm.RackPosition.objects.count() == counts["RackPosition"] and sm.Sample.objects.count() == counts["Sample"]
    assert sm.StorageCompartment.objects.filter(pk=drawer.pk, code="CAJ-01").exists()
    b = StockBalance.objects.get(pk=balance.pk)
    assert b.quantity == 7 and b.location_id == tray.pk and b.lot_id == lot.pk
    assert b.section_id == bm.pk  # decisión de actualización: el stock de 1.6.0 queda reservado a su sección
    for old_mv in (mv_in, mv_out):
        m = StockMovement.objects.get(pk=old_mv.pk)
        assert (m.quantity, m.balance_after, m.location_id, m.section_id) == (old_mv.quantity, old_mv.balance_after, tray.pk, bm.pk)
        assert m.consumer_section_id is None  # histórico: sección consumidora «no determinada», no se inventa
    # Cada ubicación raíz generó SU unidad: nada se fusionó por nombre o código.
    units = sm.StorageEquipment.objects.filter(name="Refrigerador 01").order_by("id")
    assert units.count() == 3 and units.filter(is_active=True).count() == 3 and sorted(units.values_list("code", flat=True)) == ["REF-01", "REF-01-INM", "REF-01-INV"]
    new_bm, new_inm = L.objects.get(pk=r_bm.pk).storage_unit, L.objects.get(pk=r_inm.pk).storage_unit
    assert new_bm.code == "REF-01-INV" and new_bm.purpose == "reagents" and new_bm.usage_mode == "exclusive"
    assert list(new_bm.sections.values_list("id", flat=True)) == [bm.pk] and new_bm.temp_min == 2 and new_bm.temp_max == 8
    assert list(new_bm.responsibles.values_list("id", flat=True)) == [user.pk]
    assert not L.objects.get(pk=retired.pk).storage_unit.is_active  # lo desactivado sigue desactivado
    assert new_inm.pk != new_bm.pk and list(new_inm.sections.values_list("id", flat=True)) == [inm.pk]
    # Jerarquía: estante → bandeja dentro de la unidad, con sus ubicaciones de stock enlazadas.
    new_shelf, new_tray = L.objects.get(pk=shelf.pk), L.objects.get(pk=tray.pk)
    assert new_shelf.storage_unit_id == new_bm.pk and new_shelf.compartment.kind == "shelf" and new_shelf.compartment.parent_id is None
    assert new_tray.compartment.parent_id == new_shelf.compartment_id and new_tray.compartment.kind == "tray"
    assert org.location_path(new_tray)["text"] == "Refrigerador 01 → Estante 02 → Bandeja 1"
    assert R.location_rules(new_tray).sections == frozenset({bm.pk})
    # Equipos de muestras: finalidad «muestras»; con sección → exclusivo; sin sección → general.
    old_sample_unit = sm.StorageEquipment.objects.get(pk=freezer.pk)
    assert old_sample_unit.purpose == "samples" and old_sample_unit.usage_mode == "exclusive"
    general = sm.StorageEquipment.objects.get(pk=shared_freezer.pk)
    assert general.purpose == "samples" and general.usage_mode == "general" and not general.sections.exists()
    r = sm.Rack.objects.get(pk=rack.pk)
    assert (r.display_name, r.barcode, r.section_id, r.equipment_id, r.compartment_id) == (
        "BMM-20260101-001", "RK-MIG-1", bm.pk, shared_freezer.pk, drawer.pk)
    assert sm.Sample.objects.get(pk=sample.pk).position_id == pos.pk
    # Producto: secciones y ubicación predeterminada intactas.
    p = NewProduct.objects.get(pk=product.pk)
    assert list(p.sections.values_list("id", flat=True)) == [bm.pk] and p.default_location_id == shelf.pk
    # Los posibles duplicados se LISTAN para revisión; ninguna integración ocurrió.
    pairs = org.duplicate_candidates()
    ids = {frozenset((x["a"]["id"], x["b"]["id"])) for x in pairs}
    assert frozenset((new_bm.pk, freezer.pk)) in ids and frozenset((new_bm.pk, new_inm.pk)) in ids
    assert not sm.StorageEquipment.objects.filter(notes__contains="Integrada en").exists()
    # Roles: los institucionales se conservan; quien administraba ubicaciones administra la organización; nadie pierde acceso.
    custom_perms = set(NewRole.objects.get(pk=custom.pk).permissions)
    assert {"inventory.view", "locations.manage", "organization.view", "organization.units_manage", "inventory.relocate"} <= custom_perms
    viewer_perms = set(NewRole.objects.get(pk=viewer.pk).permissions)
    assert "organization.view" in viewer_perms and "organization.units_manage" not in viewer_perms
    # La instalación sigue operando: consumo sobre el saldo migrado, con sección consumidora registrada.
    ensure_base_catalogs()
    operator = NewUser.objects.create_user("op_mig", password="x", all_sections=True)
    mv = inv.consume(user=operator, lot=b.lot, location=b.location, quantity=2,
                     reason=OptionItem.objects.get(option_list__code="motivos_egreso", code="consumo_rutinario"))
    assert mv.consumer_section_id == bm.pk and StockBalance.objects.get(pk=balance.pk).quantity == 5
    # Idempotencia: volver a ejecutar la migración de datos no duplica unidades ni compartimentos.
    from importlib import import_module

    from django.apps import apps as live
    before = (sm.StorageEquipment.objects.count(), sm.StorageCompartment.objects.count())
    import_module("apps.inventory.migrations.0014_v170_centralize_locations").forward(live, None)
    assert (sm.StorageEquipment.objects.count(), sm.StorageCompartment.objects.count()) == before


V170_MIGRATIONS = ["inventory/migrations/0013_v170_organization.py",
                   "inventory/migrations/0014_v170_centralize_locations.py",
                   "samples/migrations/0003_v170_organization.py",
                   "organization/migrations/0001_v170_organization.py",
                   "accounts/migrations/0016_v170_organization_permissions.py"]


def test_v170_migrations_are_not_destructive():
    """Al actualizar no se eliminan tablas, columnas ni registros. (La reversión de 0014 solo retira las unidades
    vacías que ella misma creó; no forma parte de la actualización.)"""
    import re
    from pathlib import Path

    root = Path(__file__).resolve().parent.parent / "apps"
    destructive = re.compile(r"RemoveField|DeleteModel|RenameField|RenameModel|RunSQL|\.delete\(\)|DROP\s|TRUNCATE", re.I)
    for rel in V170_MIGRATIONS:
        text = (root / rel).read_text(encoding="utf-8")
        forward_only = text.split("\ndef backward(")[0] + text.split("\nclass Migration(")[-1]
        assert not destructive.search(forward_only), rel
