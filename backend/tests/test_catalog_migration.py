"""[22] Migración de datos 1.1.0 → 1.2.0: se ejecuta sobre un catálogo con los campos antiguos y no pierde información."""
import pytest
from django.db import connection
from django.db.migrations.executor import MigrationExecutor

BEFORE = [("catalog", "0004_product_custom_supplier_custom"), ("inventory", "0010_location_custom_lot_custom_physicalinventory_custom_and_more"),
          ("receiving", "0002_copy_existing_barcodes")]


def latest(executor):
    return [key for key in executor.loader.graph.leaf_nodes()]


@pytest.mark.django_db(transaction=True)
def test_legacy_catalog_migrates_without_losing_data():
    executor = MigrationExecutor(connection)
    executor.migrate(BEFORE)
    executor.loader.build_graph()
    old = executor.loader.project_state(BEFORE).apps
    Unit = old.get_model("catalog", "UnitOfMeasure")
    Product = old.get_model("catalog", "Product")
    Supplier = old.get_model("catalog", "Supplier")
    ProductSupplier = old.get_model("catalog", "ProductSupplier")
    kit = Unit.objects.create(code="kit_m", name="Kit migración")
    diag = Supplier.objects.create(legal_name="Demo Diagnóstica SpA", trade_name="DemoDiag", lead_time_days=10)
    insu = Supplier.objects.create(legal_name="Insumos Demo Ltda.", trade_name="InsuDemo")
    a = Product.objects.create(internal_code="M-1", name="Kit PCR", unit=kit, brand="QIAGEN", manufacturer="QIAGEN GmbH",
                               temp_min=2, temp_max=8, compatible_equipment="CFX96; PCR en tiempo real",
                               lead_time_days=20, reorder_point=10, min_stock=3, criticality="high")
    b = Product.objects.create(internal_code="M-2", name="Buffer", unit=kit, brand="qiagen ", temp_min=-25, temp_max=-15,
                               lead_time_days=10, reorder_point=1, min_stock=2)
    c = Product.objects.create(internal_code="M-3", name="Placa", unit=kit, manufacturer="Thermo Fisher",
                               temp_min=4, temp_max=30)
    ProductSupplier.objects.create(product=a, supplier=diag)
    ProductSupplier.objects.create(product=b, supplier=diag, is_preferred=True)
    ProductSupplier.objects.create(product=b, supplier=insu)

    executor = MigrationExecutor(connection)
    executor.migrate(latest(executor))

    from apps.catalog.models import Brand, CatalogMigrationRecord, Product as P

    pa, pb, pc = (P.objects.get(internal_code=c) for c in ("M-1", "M-2", "M-3"))
    # Marcas consolidadas por nombre normalizado («QIAGEN» y «qiagen »)
    assert Brand.objects.filter(normalized_name="qiagen").count() == 1
    assert pa.brand.name == "QIAGEN" and pb.brand_id == pa.brand_id
    # Fabricante sin marca: se usa como marca y queda para revisión, sin convertirse en proveedor
    assert pc.brand.name == "Thermo Fisher" and not pc.suppliers.exists()
    assert CatalogMigrationRecord.objects.filter(product=pc, field="manufacturer", needs_review=True).exists()
    # Relación proveedor–marca derivada de los proveedores existentes
    assert pa.brand.suppliers.filter(trade_name="DemoDiag").exists()
    assert pa.brand.suppliers.filter(trade_name="InsuDemo").exists()
    # Proveedor preferente: único proveedor ⇒ preferente; se conserva el preferente marcado
    assert pa.get_preferred_supplier().trade_name == "DemoDiag"
    assert pb.preferred_supplier.trade_name == "DemoDiag"
    # Temperaturas: rango conocido ⇒ opción existente; rango nuevo ⇒ opción creada y revisión
    assert pa.storage_temperature.label == "2 a 8 °C"
    assert pb.storage_temperature.label == "-20 °C"
    assert pc.storage_temperature.label == "4 a 30 °C"
    assert CatalogMigrationRecord.objects.filter(product=pc, field="temperature", needs_review=True).exists()
    # Equipos y metodologías separados desde el texto libre
    assert list(pa.equipment.values_list("label", flat=True)) == ["CFX96"]
    assert list(pa.methodologies.values_list("label", flat=True)) == ["PCR en tiempo real"]
    # Tiempo de reposición distinto del proveedor y punto de reposición mayor al mínimo: informados, no aplicados
    assert CatalogMigrationRecord.objects.filter(product=pa, field="lead_time_days", needs_review=True).exists()
    assert CatalogMigrationRecord.objects.filter(product=pa, field="reorder_point", needs_review=True).exists()
    assert pa.min_stock == 3  # no se sube el mínimo automáticamente
    # La criticidad queda registrada en el informe de migración
    assert CatalogMigrationRecord.objects.filter(product=pa, field="criticality").exists()
