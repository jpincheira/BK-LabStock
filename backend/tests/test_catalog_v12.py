"""Versión 1.2.0: marcas, relación proveedor–marca, proveedores del reactivo y listas configurables.

Cada prueba indica entre corchetes el escenario de aceptación (1–22) del protocolo de validación."""
import io
from decimal import Decimal

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from openpyxl import Workbook, load_workbook

from apps.catalog.models import Brand, Category, Product, ProductSupplier, Supplier, SupplierBrand
from apps.core import importer
from apps.core.models import AuditLog, OptionItem, OptionList

pytestmark = pytest.mark.django_db


def opt(list_code, label):
    return OptionItem.objects.get(option_list__code=list_code, label=label)


def xlsx(rows, name="datos.xlsx"):
    wb = Workbook()
    for row in rows:
        wb.active.append(row)
    buf = io.BytesIO()
    wb.save(buf)
    return SimpleUploadedFile(name, buf.getvalue())


@pytest.fixture
def cat(world):
    """Mundo con dos proveedores y dos marcas: DemoDiag comercializa QIAGEN e Illumina; Insumos solo QIAGEN."""
    w = world
    w.qiagen = Brand.objects.create(name="QIAGEN")
    w.illumina = Brand.objects.create(name="Illumina")
    w.diag = Supplier.objects.create(legal_name="Demo Diagnóstica SpA", trade_name="DemoDiag", lead_time_days=15)
    w.insu = Supplier.objects.create(legal_name="Insumos Demo Ltda.", trade_name="InsuDemo")
    SupplierBrand.objects.create(supplier=w.diag, brand=w.qiagen)
    SupplierBrand.objects.create(supplier=w.diag, brand=w.illumina)
    SupplierBrand.objects.create(supplier=w.insu, brand=w.qiagen)
    w.api = w.client(w.admin)
    return w


def product_body(w, **extra):
    body = {"internal_code": "RX-100", "name": "Kit de extracción", "unit": w.unit.id, "currency": "CLP",
            "regulatory_class": "NA", "min_stock": "2"}
    body.update(extra)
    return body


# ------------------------------------------------------------------ marcas

def test_brand_create_and_duplicates(cat):
    """[1] Crear una marca; [2] se rechazan duplicados por mayúsculas, tildes o espacios."""
    w = cat
    r = w.api.post("/api/brands/", {"name": "  Roche   Diagnostics "}, format="json")
    assert r.status_code == 201, r.data
    assert r.data["name"] == "Roche Diagnostics"
    for dup in ("ROCHE DIAGNOSTICS", "roche  diagnostics", "Róche Diagnostics"):
        bad = w.api.post("/api/brands/", {"name": dup}, format="json")
        assert bad.status_code == 400 and "Ya existe" in str(bad.data)
    assert Brand.objects.filter(name__icontains="roche").count() == 1


def test_brand_permissions(cat):
    """[17] Solo quien administra proveedores crea marcas; el operador puede consultarlas."""
    w = cat
    op = w.client(w.operator)
    assert op.get("/api/brands/").status_code == 200
    assert op.post("/api/brands/", {"name": "Nueva"}, format="json").status_code == 403
    assert op.post(f"/api/suppliers/{w.insu.id}/add-brand/", {"brand": w.illumina.id}, format="json").status_code == 403


def test_supplier_with_several_brands_and_brand_with_several_suppliers(cat):
    """[3] Un proveedor con varias marcas; [4] una marca con varios proveedores; edición desde ambos lados."""
    w = cat
    r = w.api.get(f"/api/suppliers/{w.diag.id}/")
    assert set(r.data["brand_names"]) == {"QIAGEN", "Illumina"}
    q = w.api.get(f"/api/brands/{w.qiagen.id}/").data
    assert sorted(q["supplier_names"]) == ["DemoDiag", "InsuDemo"]
    # Desde la marca: agregar InsuDemo a Illumina
    r = w.api.patch(f"/api/brands/{w.illumina.id}/", {"suppliers": [w.diag.id, w.insu.id]}, format="json")
    assert r.status_code == 200, r.data
    assert w.insu.brands.filter(pk=w.illumina.pk).exists()
    # Desde el proveedor: asociar una marca nueva
    roche = Brand.objects.create(name="Roche")
    r = w.api.post(f"/api/suppliers/{w.insu.id}/add-brand/", {"brand": roche.id}, format="json")
    assert r.status_code in (200, 201), r.data
    assert SupplierBrand.objects.filter(supplier=w.insu, brand=roche).count() == 1
    # Repetir la asociación no duplica
    w.api.post(f"/api/suppliers/{w.insu.id}/add-brand/", {"brand": roche.id}, format="json")
    assert SupplierBrand.objects.filter(supplier=w.insu, brand=roche).count() == 1
    # Filtro de proveedores por marca
    ids = {s["id"] for s in w.api.get(f"/api/suppliers/?brands={roche.id}").data["results"]}
    assert ids == {w.insu.id}


def test_rename_brand_and_supplier_reflected_everywhere(cat):
    """[7] Al cambiar el nombre de una marca o proveedor, el reactivo muestra el nombre nuevo (relación real)."""
    w = cat
    r = w.api.post("/api/products/", product_body(w, brand=w.qiagen.id, suppliers=[w.diag.id]), format="json")
    assert r.status_code == 201, r.data
    pid = r.data["id"]
    w.api.patch(f"/api/brands/{w.qiagen.id}/", {"name": "QIAGEN GmbH"}, format="json")
    w.api.patch(f"/api/suppliers/{w.diag.id}/", {"trade_name": "Diagnóstica Demo"}, format="json")
    p = w.api.get(f"/api/products/{pid}/").data
    assert p["brand_name"] == "QIAGEN GmbH"
    assert p["supplier_details"][0]["name"] == "Diagnóstica Demo"


# ------------------------------------------------------------------ reactivo: marca, proveedores y preferente

def test_product_brand_suppliers_and_preferred(cat):
    """[5] Reactivo con marca y varios proveedores; [6] proveedor preferente único; [11] tiempo de reposición."""
    w = cat
    r = w.api.post("/api/products/", product_body(w, brand=w.qiagen.id, suppliers=[w.diag.id, w.insu.id],
                                                  preferred_supplier=w.diag.id), format="json")
    assert r.status_code == 201, r.data
    assert r.data["preferred_supplier"] == w.diag.id
    assert r.data["replenishment_lead_time"] == {"days": 15, "supplier": "DemoDiag", "label": "15 días"}
    pid = r.data["id"]
    assert ProductSupplier.objects.filter(product_id=pid, is_preferred=True).count() == 1
    # Cambiar el preferente deja uno solo
    r = w.api.patch(f"/api/products/{pid}/", {"preferred_supplier": w.insu.id}, format="json")
    assert r.status_code == 200, r.data
    assert list(ProductSupplier.objects.filter(product_id=pid, is_preferred=True).values_list("supplier", flat=True)) == [w.insu.id]
    assert r.data["replenishment_lead_time"]["label"] == "No configurado"
    # El preferente debe estar entre los proveedores
    bad = w.api.patch(f"/api/products/{pid}/", {"suppliers": [w.diag.id], "preferred_supplier": w.insu.id}, format="json")
    assert bad.status_code == 400
    # Un solo proveedor queda como preferente
    r = w.api.post("/api/products/", product_body(w, internal_code="RX-101", brand=w.qiagen.id,
                                                  suppliers=[w.insu.id]), format="json")
    assert r.data["preferred_supplier"] == w.insu.id


def test_brand_supplier_consistency_rejected(cat):
    """[18] No se guarda una combinación marca–proveedor inexistente; se acepta tras asociarlas."""
    w = cat
    bad = w.api.post("/api/products/", product_body(w, brand=w.illumina.id, suppliers=[w.insu.id]), format="json")
    assert bad.status_code == 400 and "no comercializa" in str(bad.data)
    assert not Product.objects.filter(internal_code="RX-100").exists()
    w.api.post(f"/api/suppliers/{w.insu.id}/add-brand/", {"brand": w.illumina.id}, format="json")
    ok = w.api.post("/api/products/", product_body(w, brand=w.illumina.id, suppliers=[w.insu.id]), format="json")
    assert ok.status_code == 201, ok.data


def test_cannot_unlink_brand_used_by_products(cat):
    """[18] Quitar a un proveedor una marca que usan sus reactivos se rechaza (no deja asociaciones incoherentes)."""
    w = cat
    w.api.post("/api/products/", product_body(w, brand=w.illumina.id, suppliers=[w.diag.id]), format="json")
    bad = w.api.patch(f"/api/suppliers/{w.diag.id}/", {"brands": [w.qiagen.id]}, format="json")
    assert bad.status_code == 400
    bad = w.api.patch(f"/api/brands/{w.illumina.id}/", {"suppliers": []}, format="json")
    assert bad.status_code == 400
    assert w.diag.brands.filter(pk=w.illumina.pk).exists()


def test_inactive_brand_or_supplier_not_offered_for_new_assignments(cat):
    """[19] Una marca o proveedor desactivado no se asigna a reactivos nuevos, pero se conserva en los existentes."""
    w = cat
    r = w.api.post("/api/products/", product_body(w, brand=w.qiagen.id, suppliers=[w.insu.id]), format="json")
    pid = r.data["id"]
    w.api.patch(f"/api/brands/{w.qiagen.id}/", {"is_active": False}, format="json")
    bad = w.api.post("/api/products/", product_body(w, internal_code="RX-102", brand=w.qiagen.id), format="json")
    assert bad.status_code == 400
    keep = w.api.patch(f"/api/products/{pid}/", {"name": "Kit de extracción v2"}, format="json")
    assert keep.status_code == 200 and keep.data["brand_name"] == "QIAGEN"


def test_product_history_records_relations(cat):
    """[15] El historial registra los cambios de marca y proveedores del reactivo."""
    w = cat
    r = w.api.post("/api/products/", product_body(w, brand=w.qiagen.id, suppliers=[w.diag.id]), format="json")
    w.api.patch(f"/api/products/{r.data['id']}/", {"brand": w.illumina.id}, format="json")
    log = AuditLog.objects.filter(entity="product", action="update").latest("id")
    assert "brand" in str(log.changes)


# ------------------------------------------------------------------ campos eliminados y listas

def test_removed_fields_not_exposed(cat):
    """[9] El reactivo ya no tiene fabricante, criticidad, temperaturas mín./máx., punto ni tiempo de reposición."""
    w = cat
    r = w.api.post("/api/products/", product_body(w), format="json")
    for gone in ("manufacturer", "criticality", "temp_min", "temp_max", "reorder_point", "lead_time_days",
                 "compatible_equipment"):
        assert gone not in r.data
    assert {"brand", "suppliers", "preferred_supplier", "storage_temperature", "equipment", "methodologies",
            "requires_quarantine"} <= set(r.data)


def test_storage_temperature_list(cat):
    """[8] Temperatura desde la lista configurable; [16] se agrega una opción y queda disponible sin tocar código."""
    w = cat
    labels = list(OptionItem.objects.filter(option_list__code="temperaturas_almacenamiento")
                  .order_by("position").values_list("label", flat=True))
    assert len(labels) == 8 and "2 a 8 °C" in labels
    lst = OptionList.objects.get(code="temperaturas_almacenamiento")
    r = w.api.post("/api/option-items/", {"option_list": lst.id, "label": "-150 °C",
                                          "behavior": {"temp_min": -196, "temp_max": -150}}, format="json")
    assert r.status_code == 201, r.data
    bad = w.api.post("/api/option-items/", {"option_list": lst.id, "label": "Rango imposible",
                                            "behavior": {"temp_min": 10, "temp_max": 2}}, format="json")
    assert bad.status_code == 400
    dup = w.api.post("/api/option-items/", {"option_list": lst.id, "label": "2 A 8 °C"}, format="json")
    assert dup.status_code == 400
    p = w.api.post("/api/products/", product_body(w, storage_temperature=r.data["id"]), format="json")
    assert p.status_code == 201 and p.data["storage_temperature_label"] == "-150 °C"
    # Una opción de otra lista no sirve como temperatura
    eq = OptionItem.objects.filter(option_list__code="equipos").first()
    bad = w.api.post("/api/products/", product_body(w, internal_code="RX-9", storage_temperature=eq.id), format="json")
    assert bad.status_code == 400


def test_storage_conflict_uses_temperature_limits(cat):
    """[8] Los límites de la opción elegida alimentan la advertencia de ubicación incompatible."""
    w = cat
    w.product.storage_temperature = opt("temperaturas_almacenamiento", "-20 °C")
    w.product.save()
    assert w.loc_a.storage_conflict(w.product)  # refrigerador 2 a 8 °C
    w.product.storage_temperature = opt("temperaturas_almacenamiento", "2 a 8 °C")
    w.product.save()
    assert not w.loc_a.storage_conflict(w.product)


def test_equipment_and_methodologies(cat):
    """[10] Varios equipos y metodologías por reactivo, filtro por cada uno; [12] consumo por equipo o metodología."""
    w = cat
    eq1 = OptionItem.objects.create(option_list=OptionList.objects.get(code="equipos"), code="miseq_x", label="MiSeq X")
    eq2 = OptionItem.objects.create(option_list=OptionList.objects.get(code="equipos"), code="cfx_x", label="CFX X")
    me = OptionItem.objects.create(option_list=OptionList.objects.get(code="metodologias"), code="ngs_x", label="NGS X")
    r = w.api.post("/api/products/", product_body(w, equipment=[eq1.id, eq2.id], methodologies=[me.id]), format="json")
    assert r.status_code == 201, r.data
    assert sorted(r.data["equipment_labels"]) == ["CFX X", "MiSeq X"] and r.data["methodology_labels"] == ["NGS X"]
    ids = [p["id"] for p in w.api.get(f"/api/products/?equipment={eq1.id}").data["results"]]
    assert ids == [r.data["id"]]
    ids = [p["id"] for p in w.api.get(f"/api/products/?methodologies={me.id}").data["results"]]
    assert ids == [r.data["id"]]
    # Una metodología no se acepta como equipo
    bad = w.api.post("/api/products/", product_body(w, internal_code="RX-9", equipment=[me.id]), format="json")
    assert bad.status_code == 400
    # Consumo registrado contra una metodología
    lot = w.receive("MET", 5)
    c = w.client(w.operator).post("/api/consume/", {"lot": lot.id, "location": w.loc_a.id, "quantity": "1",
                                                     "reason": w.reason.id, "equipment": me.id}, format="json")
    assert c.status_code in (200, 201), c.data


def test_move_option_between_equipment_and_methodologies(cat):
    """[16] Mover una opción de Equipos a Metodologías conserva sus reactivos asociados."""
    w = cat
    item = OptionItem.objects.create(option_list=OptionList.objects.get(code="equipos"), code="pcr", label="PCR multiplex")
    w.product.equipment.add(item)
    r = w.api.post(f"/api/option-items/{item.id}/move/", {"to": "metodologias"}, format="json")
    assert r.status_code == 200, r.data
    item.refresh_from_db()
    assert item.option_list.code == "metodologias"
    assert w.product.methodologies.filter(pk=item.pk).exists() and not w.product.equipment.filter(pk=item.pk).exists()


def test_list_management_delete_deactivate_reorder_usage(cat):
    """[20] Eliminar solo sin dependencias; [21] desactivar y reactivar; reordenar; ver registros asociados."""
    w = cat
    used = opt("temperaturas_almacenamiento", "2 a 8 °C")
    w.product.storage_temperature = used
    w.product.save()
    usage = w.api.get(f"/api/option-items/{used.id}/usage/").data
    assert usage["total"] == 1 and "Kit PCR" in str(usage["relations"])
    bad = w.api.delete(f"/api/option-items/{used.id}/")
    assert bad.status_code == 400 and "registros asociados" in str(bad.data)
    assert w.api.patch(f"/api/option-items/{used.id}/", {"is_active": False}, format="json").status_code == 200
    w.product.refresh_from_db()
    assert w.product.storage_temperature_id == used.id  # se conserva en lo existente
    assert w.api.patch(f"/api/option-items/{used.id}/", {"is_active": True}, format="json").status_code == 200
    free = opt("temperaturas_almacenamiento", "-80 °C")
    assert w.api.delete(f"/api/option-items/{free.id}/").status_code == 204
    ids = list(OptionItem.objects.filter(option_list__code="temperaturas_almacenamiento")
               .order_by("position").values_list("id", flat=True))
    r = w.api.post("/api/option-items/reorder/", {"ids": list(reversed(ids))}, format="json")
    assert r.status_code == 200, r.data
    assert list(OptionItem.objects.filter(option_list__code="temperaturas_almacenamiento")
                .order_by("position").values_list("id", flat=True)) == list(reversed(ids))
    # Marcas y categorías siguen la misma regla
    w.api.post("/api/products/", product_body(w, brand=w.qiagen.id), format="json")
    assert w.api.delete(f"/api/brands/{w.qiagen.id}/").status_code == 400
    spare = Brand.objects.create(name="Sin uso")
    assert w.api.delete(f"/api/brands/{spare.id}/").status_code == 204
    c = Category.objects.create(name="Vacía")
    assert w.api.delete(f"/api/categories/{c.id}/").status_code == 204


def test_list_permissions(cat):
    """[17] El operador no modifica listas ni elimina opciones."""
    w = cat
    op = w.client(w.operator)
    lst = OptionList.objects.get(code="equipos")
    assert op.post("/api/option-items/", {"option_list": lst.id, "label": "X"}, format="json").status_code == 403
    item = OptionItem.objects.filter(option_list=lst).first()
    assert op.delete(f"/api/option-items/{item.id}/").status_code == 403


# ------------------------------------------------------------------ alertas, pronóstico y compras

def test_min_stock_alert_and_forecast_without_lead_time(cat):
    """[11] El reactivo bajo mínimo requiere reposición; sin tiempo de entrega se informa «No configurado»."""
    w = cat
    w.product.min_stock = Decimal("5")
    w.product.save()
    w.receive("MIN", 1)
    row = next(r for r in w.api.get("/api/forecast/").data["items"] if r["product"] == w.product.id)
    assert row["needs_order"] is True and row["lead_time_label"] == "No configurado"
    assert row["order_by_date"] is None and "No configurado" in row["explanation"]
    ProductSupplier.objects.create(product=w.product, supplier=w.diag, is_preferred=True)
    row = next(r for r in w.api.get("/api/forecast/").data["items"] if r["product"] == w.product.id)
    assert row["lead_time_days"] == 15 and row["lead_time_label"] == "15 días" and row["supplier"] == "DemoDiag"


def test_purchase_suggestions_use_min_stock_and_supplier(cat):
    """[11] La sugerencia de compra usa el stock mínimo y el proveedor preferente con su plazo."""
    from apps.purchasing import services as purchasing

    w = cat
    ProductSupplier.objects.create(product=w.product, supplier=w.diag, is_preferred=True)
    w.receive("SUG", 1)  # mínimo 2
    s = next(x for x in purchasing.suggestions() if x["product"] in (w.product.id, w.product))
    assert s["lead_time_days"] == 15 and s["lead_time_label"] == "15 días"


# ------------------------------------------------------------------ ingresos

def test_receipt_reason_and_default_location(cat):
    """[12] El ingreso guarda el motivo desde la lista configurable; la ubicación habitual queda en el reactivo."""
    w = cat
    w.product.default_location = w.loc_a2
    w.product.save()
    reason = opt("motivos_ingreso", "Donación")
    body = {"section": w.sec_a.id, "reason": reason.id, "items": [
        {"product": w.product.id, "location": w.loc_a2.id, "lot_number": "DON-1", "quantity": "1",
         "expiry_date": "2030-12-31"}]}
    r = w.api.post("/api/receipts/", body, format="json")
    assert r.status_code == 201, r.data
    assert r.data["reason_label"] == "Donación"
    bad = dict(body, reason=w.reason.id)  # motivo de egreso: lista equivocada
    bad["items"] = [dict(body["items"][0], lot_number="DON-2")]
    assert w.api.post("/api/receipts/", bad, format="json").status_code == 400


# ------------------------------------------------------------------ importación y exportación

def test_import_brands_suppliers_and_products(cat):
    """[13] Importación de marcas, proveedores con marcas y reactivos con sus relaciones; errores por fila."""
    w = cat
    dup = importer.run("brands", xlsx([["Nombre", "País"], ["Thermo Fisher", "Estados Unidos"], ["thermo  fisher", ""]]),
                       user=w.admin)
    assert [e["row"] for e in dup["errors"]] == [3]  # duplicado dentro del archivo
    importer.run("brands", xlsx([["Nombre", "País"], ["Thermo Fisher", "Estados Unidos"]]), user=w.admin, commit=True)
    assert Brand.objects.filter(name__iexact="Thermo Fisher").count() == 1
    importer.run("suppliers", xlsx([["Razón social", "Nombre comercial", "Marcas"],
                                    ["Lab Supply SpA", "LabSupply", "Thermo Fisher; QIAGEN"]]), user=w.admin, commit=True)
    ls = Supplier.objects.get(trade_name="LabSupply")
    assert set(ls.brands.values_list("name", flat=True)) == {"Thermo Fisher", "QIAGEN"}
    rows = [["Identificador interno", "Nombre", "Unidad de medida", "Marca", "Proveedores", "Proveedor preferente",
             "Temperatura de almacenamiento", "Equipos compatibles"],
            ["IMP-1", "Taq polimerasa", "kit", "Thermo Fisher", "LabSupply", "LabSupply", "2 a 8 °C", ""],
            ["IMP-2", "Kit NGS", "kit", "Illumina", "InsuDemo", "", "", ""],  # InsuDemo no vende Illumina
            ["IMP-3", "Kit X", "kit", "Marca inexistente", "", "", "", ""],
            ["IMP-4", "Kit Y", "kit", "", "", "", "Temperatura inexistente", ""]]
    preview = importer.run("products", xlsx(rows), user=w.admin)
    assert sorted(e["row"] for e in preview["errors"]) == [3, 4, 5], preview["errors"]
    importer.run("products", xlsx(rows[:2]), user=w.admin, commit=True)
    p = Product.objects.get(internal_code="IMP-1")
    assert p.brand.name == "Thermo Fisher" and p.get_preferred_supplier() == ls
    assert p.storage_temperature.label == "2 a 8 °C"


def test_catalog_export(cat):
    """[14] La exportación del catálogo incluye marca, proveedores, preferente, plazo, temperatura y listas."""
    w = cat
    w.product.brand = w.qiagen
    w.product.storage_temperature = opt("temperaturas_almacenamiento", "2 a 8 °C")
    w.product.save()
    ProductSupplier.objects.create(product=w.product, supplier=w.diag, is_preferred=True)
    r = w.api.get("/api/reports/catalog/?output=xlsx")
    assert r.status_code == 200
    ws = load_workbook(io.BytesIO(b"".join(r.streaming_content) if r.streaming else r.content)).active
    values = [[c.value for c in row] for row in ws.iter_rows()]
    header = next(v for v in values if v and "Marca" in v)
    line = next(v for v in values if v and "P-001" in v)
    rec = dict(zip(header, line))
    assert rec["Marca"] == "QIAGEN" and rec["Preferente"] == "DemoDiag" and rec["Reposición"] == "15 días"
    assert rec["Temperatura"] == "2 a 8 °C"
    preview = w.api.get("/api/reports/catalog/").data
    assert "Fabricante" not in preview["columns"] and "Criticidad" not in preview["columns"]


def test_search_by_brand_and_supplier(cat):
    """[10] El buscador del catálogo encuentra por marca y por proveedor; filtros múltiples."""
    w = cat
    w.product.brand = w.illumina
    w.product.save()
    ProductSupplier.objects.create(product=w.product, supplier=w.diag, is_preferred=True)
    assert w.api.get("/api/products/?search=illumina").data["count"] == 1
    assert w.api.get("/api/products/?search=DemoDiag").data["count"] == 1
    assert w.api.get(f"/api/products/?brand={w.illumina.id},{w.qiagen.id}").data["count"] == 1
    assert w.api.get(f"/api/products/?preferred_supplier={w.insu.id}").data["count"] == 0


def test_product_import_assignments(world):
    w = world
    headers = ["Código", "Nombre", "Unidad", "Secciones", "Ubicaciones"]
    rows = [headers, ["RX-Z", "Kit", "kit", "biologia molecular; MIC", "BM-R1; Refrigerador M; BM-R1"]]
    preview = importer.run("products", xlsx(rows), user=w.admin)
    assert not preview["errors"] and not Product.objects.filter(internal_code="RX-Z").exists()
    assert importer.run("products", xlsx(rows), user=w.admin, commit=True)["committed"]
    obj = Product.objects.get(internal_code="RX-Z")
    assert set(obj.sections.all()) == {w.sec_a, w.sec_b}
    assert obj.default_location == w.loc_a
    assert list(obj.additional_locations.all()) == [w.loc_b]

    def update(sections, locations):
        data = f"Código;Nombre;Unidad;Sección;Ubicación\nRX-Z;Kit;kit;{sections};{locations}\n"
        result = importer.run("products", SimpleUploadedFile("datos.csv", data.encode()), user=w.admin,
                              commit=True, update_existing=True)
        obj.refresh_from_db()
        return result

    assert "MIC-R1" in update("BM", "")["errors"][0]["message"]
    assert update("Todas", "")["committed"]
    assert not obj.sections.exists() and obj.additional_locations.get() == w.loc_b
    assert update("BM", "BM-R2")["committed"]
    assert obj.sections.get() == w.sec_a and obj.default_location == w.loc_a2
    assert not obj.additional_locations.exists()
    assert update("", '"BM-R1;BM-R2"')["committed"]
    assert obj.sections.get() == w.sec_a and obj.additional_locations.get() == w.loc_a2


def test_product_import_invalid_assignments_roll_back(world):
    w = world
    w.loc_a2.name = w.loc_a.name
    w.loc_a2.save()
    rows = [["Código", "Nombre", "Unidad", "Secciones", "Ubicaciones"],
            ["RX-OK", "Kit", "kit", "BM", "BM-R1"],
            ["RX-A", "Kit", "kit", "Todas; BM", ""],
            ["RX-B", "Kit", "kit", "BM", "Refrigerador 1"],
            ["RX-C", "Kit", "kit", "BM", "MIC-R1"],
            ["RX-D", "Kit", "kit", "Desconocida", ""]]
    result = importer.run("products", xlsx(rows), user=w.admin, commit=True)
    assert [e["row"] for e in result["errors"]] == [3, 4, 5, 6]
    assert not Product.objects.filter(internal_code="RX-OK").exists()


def test_product_import_description(world):
    w = world
    rows = [["Código", "Nombre", "Unidad", "Descripción"], ["RX-DESC", "PCR", "kit", "Detección de ARN"]]
    assert importer.run("products", xlsx(rows), user=w.admin, commit=True)["committed"]
    obj = Product.objects.get(internal_code="RX-DESC")
    assert obj.description == "Detección de ARN"
    for value in ("Uso clínico", ""):
        data = f"Código;Nombre;Unidad;Descripcion\nRX-DESC;PCR;kit;{value}\n"
        result = importer.run("products", SimpleUploadedFile("datos.csv", data.encode()), user=w.admin,
                              commit=True, update_existing=True)
        assert result["committed"]
        obj.refresh_from_db()
        assert obj.description == "Uso clínico"
    for fmt in ("xlsx", "csv"):
        upload = SimpleUploadedFile(f"productos.{fmt}", importer.template("products", fmt))
        assert "Descripción" in importer.read_file(upload)[0]
