"""Motor de personalización (sección 36): campos, módulos, flujos, automatizaciones, informes, tableros,
versiones, importación/exportación y ajustes de interfaz."""
import datetime
from decimal import Decimal

import pytest

from apps.accounts.models import Role
from apps.catalog.models import Product
from apps.core.models import Notification, SystemSetting
from apps.custom import formula
from apps.custom.automation import run_scheduled
from apps.custom.models import (AutomationExecution, AutomationRule, ConfigVersion, CustomModule, FieldDefinition,
                                Task)
from apps.purchasing.models import PurchaseRequest

pytestmark = pytest.mark.django_db


def field(w, **kw):
    c = w.client(w.admin)
    data = {"entity": "product", "key": "k", "label": "K", "field_type": "text", **kw}
    r = c.post("/api/custom-fields/", data, format="json")
    assert r.status_code == 201, r.data
    return r.data


def product_payload(w, code, custom=None):
    return {"internal_code": code, "name": f"Producto {code}", "unit": w.unit.pk, "custom": custom or {}}


def test_formula_engine():
    ctx = {"cantidad": Decimal("3"), "precio": 2.5, "vence": "2026-01-10", "tipo": "kit"}
    assert formula.evaluate("cantidad * precio", ctx) == 7.5
    assert formula.evaluate("si(cantidad > 2 y tipo == 'kit', 'alto', 'bajo')", ctx) == "alto"
    assert formula.evaluate("dias('2026-01-01', vence)", ctx) == 9
    assert formula.evaluate("sumar_dias(vence, 5)", ctx) == "2026-01-15"
    assert formula.evaluate("1 / 0", ctx) is None
    with pytest.raises(formula.FormulaError):
        formula.evaluate("__import__('os')", ctx)
    with pytest.raises(formula.FormulaError):
        formula.compile_formula("cantidad +")


def test_custom_fields_validation_formula_and_filters(world):
    w = world
    field(w, key="riesgo", label="Nivel de riesgo", field_type="select", required=True,
          options=[{"value": "bajo", "label": "Bajo"}, {"value": "alto", "label": "Alto"}], show_in_list=True,
          filterable=True)
    field(w, key="pruebas", label="Pruebas por envase", field_type="integer", validation={"min": 1, "max": 500})
    field(w, key="total", label="Total de pruebas", field_type="formula", formula="pruebas * 2")
    field(w, key="motivo_alto", label="Justificación de riesgo alto", field_type="text",
          visible_if="riesgo == 'alto'", required_if="riesgo == 'alto'")
    c = w.client(w.admin)
    r = c.post("/api/products/", product_payload(w, "X1"), format="json")
    assert r.status_code == 400 and "riesgo" in r.data["custom"]
    r = c.post("/api/products/", product_payload(w, "X1", {"riesgo": "medio"}), format="json")
    assert "no es una opción" in r.data["custom"]["riesgo"]
    r = c.post("/api/products/", product_payload(w, "X1", {"riesgo": "alto", "pruebas": 50}), format="json")
    assert r.data["custom"]["motivo_alto"] == "Este campo es obligatorio."
    r = c.post("/api/products/", product_payload(w, "X1", {"riesgo": "bajo", "pruebas": 900}), format="json")
    assert "menor o igual" in r.data["custom"]["pruebas"]
    r = c.post("/api/products/", product_payload(w, "X1", {"riesgo": "bajo", "pruebas": "48"}), format="json")
    assert r.status_code == 201, r.data
    assert r.data["custom"] == {"riesgo": "bajo", "pruebas": 48, "total": 96}
    # un cliente no puede fijar el valor de un campo calculado
    pid = r.data["id"]
    r = c.patch(f"/api/products/{pid}/", {"custom": {"total": 1, "pruebas": 10}}, format="json")
    assert r.data["custom"]["total"] == 20
    c.post("/api/products/", product_payload(w, "X2", {"riesgo": "alto", "motivo_alto": "Tóxico"}), format="json")
    r = c.get("/api/products/?cf_riesgo=alto")
    assert [p["internal_code"] for p in r.data["results"]] == ["X2"]
    r = c.get("/api/products/?cf_pruebas__gte=5")
    assert [p["internal_code"] for p in r.data["results"]] == ["X1"]
    # campos desconocidos se rechazan
    r = c.patch(f"/api/products/{pid}/", {"custom": {"inventado": 1}}, format="json")
    assert r.status_code == 400


def test_field_permissions_unique_autonumber_and_archive(world):
    w = world
    field(w, key="costo_interno", label="Costo interno", field_type="money", read_perm="products.view_prices",
          edit_perm="products.view_prices")
    field(w, key="correlativo", label="Correlativo", field_type="autonumber", validation={"prefix": "INS-", "width": 4})
    field(w, key="registro_isp", label="Registro ISP", field_type="text", validation={"unique": True})
    c = w.client(w.admin)
    a = c.post("/api/products/", product_payload(w, "A", {"costo_interno": "1500,5", "registro_isp": "R1"}), format="json").data
    assert a["custom"]["correlativo"] == "INS-0001" and a["custom"]["costo_interno"] == 1500.5
    b = c.post("/api/products/", product_payload(w, "B", {"registro_isp": "R1"}), format="json")
    assert "Ya existe" in b.data["custom"]["registro_isp"]
    # el operador no ve el campo protegido
    r = w.client(w.operator).get(f"/api/products/{a['id']}/")
    assert "costo_interno" not in r.data["custom"] and r.data["custom"]["correlativo"] == "INS-0001"
    defs = w.client(w.operator).get("/api/custom-fields/?entity=product").data
    assert "costo_interno" not in [d["key"] for d in defs]
    # un campo con datos no cambia de tipo y al eliminarlo se archiva
    fd = FieldDefinition.objects.get(key="registro_isp")
    r = c.patch(f"/api/custom-fields/{fd.pk}/", {"field_type": "integer"}, format="json")
    assert r.status_code == 400
    impact = c.get(f"/api/custom-fields/{fd.pk}/impact/").data
    assert impact["records_with_data"] == 1
    r = c.delete(f"/api/custom-fields/{fd.pk}/")
    assert r.data["archived"] is True
    assert Product.objects.get(pk=a["id"]).custom["registro_isp"] == "R1"  # el dato se conserva
    assert c.post(f"/api/custom-fields/{fd.pk}/restore/").data["archived"] is False


def test_custom_fields_on_receipt_lot_and_consumption(world):
    w = world
    FieldDefinition.objects.create(entity="lot", key="cert", label="N.º de certificado", field_type="text", required=True)
    FieldDefinition.objects.create(entity="movement", key="paciente", label="Muestra", field_type="text")
    c = w.client(w.admin)
    payload = {"section": w.sec_a.pk, "items": [{"product": w.product.pk, "location": w.loc_a.pk, "lot_number": "L1",
                                                 "expiry_date": "2030-01-01", "quantity": "3"}]}
    r = c.post("/api/receipts/", payload, format="json")
    assert r.status_code == 400 and "cert" in str(r.data)
    payload["items"][0]["custom"] = {"cert": "COA-77"}
    r = c.post("/api/receipts/", payload, format="json")
    assert r.status_code == 201, r.data
    lot = w.product.lots.get()
    assert lot.custom == {"cert": "COA-77"}
    r = c.post("/api/consume/", {"lot": lot.pk, "location": w.loc_a.pk, "quantity": 1, "reason": w.reason.pk,
                                 "custom": {"paciente": "M-123"}}, format="json")
    assert r.status_code == 201, r.data
    assert r.data["custom"] == {"paciente": "M-123"}


def test_custom_module_workflow_and_dynamic_permissions(world):
    w = world
    c = w.client(w.admin)
    r = c.post("/api/custom-modules/", {
        "code": "equipos", "name": "Control de equipos", "number_prefix": "EQ",
        "statuses": [{"key": "borrador", "label": "Borrador", "initial": True},
                     {"key": "revision", "label": "En revisión", "kind": "pending"},
                     {"key": "aprobado", "label": "Aprobado", "kind": "approved", "final": True}],
        "transitions": [{"from": "borrador", "to": "revision", "label": "Enviar", "perm": "manage"},
                        {"from": "revision", "to": "aprobado", "label": "Aprobar", "perm": "approve",
                         "require_comment": True, "notify": "creator"}]}, format="json")
    assert r.status_code == 201, r.data
    field(w, entity="mod:equipos", key="serie", label="N.º de serie", required=True)
    # los permisos del módulo aparecen en el catálogo y pueden asignarse a un rol
    groups = c.get("/api/permissions/").data
    assert any(p["code"] == "mod.equipos.approve" for g in groups for p in g["permissions"])
    role = Role.objects.get(code="operator")
    role.permissions = role.permissions + ["mod.equipos.view", "mod.equipos.manage"]
    role.save()
    op = w.client(w.operator)
    assert op.get("/api/custom-records/?module=equipos").status_code == 200
    assert w.client(w.auditor).post("/api/custom-records/?module=equipos", {}, format="json").status_code == 403
    assert op.post("/api/custom-records/?module=equipos", {"section": w.sec_b.pk, "data": {"serie": "X"}}, format="json").status_code == 400
    r = op.post("/api/custom-records/?module=equipos", {"section": w.sec_a.pk, "data": {}}, format="json")
    assert r.status_code == 400 and "serie" in str(r.data)
    r = op.post("/api/custom-records/?module=equipos", {"section": w.sec_a.pk, "data": {"serie": "SN-1"}}, format="json")
    assert r.status_code == 201, r.data
    rec = r.data
    assert rec["number"] == "EQ-00001" and rec["status"] == "borrador"
    r = op.post(f"/api/custom-records/{rec['id']}/transition/", {"to": "revision"}, format="json")
    assert r.data["status"] == "revision"
    r = op.post(f"/api/custom-records/{rec['id']}/transition/", {"to": "aprobado"}, format="json")
    assert r.status_code == 403
    sup = Role.objects.get(code="supervisor")
    sup.permissions = sup.permissions + ["mod.equipos.view", "mod.equipos.approve"]
    sup.save()
    sv = w.client(w.supervisor)
    assert sv.post(f"/api/custom-records/{rec['id']}/transition/", {"to": "aprobado"}, format="json").status_code == 400
    r = sv.post(f"/api/custom-records/{rec['id']}/transition/", {"to": "aprobado", "comment": "Calibrado"}, format="json")
    assert r.data["status"] == "aprobado" and r.data["history"][-1]["comment"] == "Calibrado"
    assert Notification.objects.filter(user=w.operator, kind="workflow").exists()
    # un módulo con registros se archiva en lugar de eliminarse
    assert c.delete("/api/custom-modules/equipos/").data["archived"] is True


def test_automation_on_receipt_creates_task_and_notification(world, django_capture_on_commit_callbacks):
    w = world
    FieldDefinition.objects.create(entity="lot", key="temperatura", label="Temperatura de llegada", field_type="decimal")
    AutomationRule.objects.create(
        name="Cadena de frío", event="lot_received", condition="temperatura > 8",
        actions=[{"type": "notify", "title": "Lote {lot_number} llegó a {temperatura} °C", "message": "Revisar"},
                 {"type": "create_task", "title": "Evaluar lote {lot_number}", "role": "supervisor", "due_days": 1}],
        recipients={"roles": ["supervisor"]}, created_by=w.admin)
    c = w.client(w.admin)
    for n, temp in (("F1", "12"), ("F2", "4")):
        with django_capture_on_commit_callbacks(execute=True):
            r = c.post("/api/receipts/", {"section": w.sec_a.pk, "items": [{
                "product": w.product.pk, "location": w.loc_a.pk, "lot_number": n, "expiry_date": "2030-01-01",
                "quantity": "1", "custom": {"temperatura": temp}}]}, format="json")
        assert r.status_code == 201
    note = Notification.objects.get(user=w.supervisor, kind="automation")
    assert note.title == "Lote F1 llegó a 12 °C"
    assert Task.objects.get().title == "Evaluar lote F1"
    statuses = sorted(AutomationExecution.objects.values_list("status", flat=True))
    assert statuses == ["ok", "skipped"]
    # tareas visibles para el rol asignado
    tasks = w.client(w.supervisor).get("/api/tasks/?status=open").data["results"]
    assert [t["title"] for t in tasks] == ["Evaluar lote F1"]


def test_scheduled_automation_purchase_request_cooldown_and_webhook_guard(world):
    w = world
    w.receive("S1", 1)
    rule = AutomationRule.objects.create(name="Reponer", event="stock_below", params={"hour": 0},
                                         actions=[{"type": "purchase_request", "quantity": 5}], created_by=w.admin)
    hook = AutomationRule.objects.create(name="Webhook", event="daily", params={"hour": 0},
                                         actions=[{"type": "webhook", "url": "https://evil.example.com/x"}],
                                         created_by=w.admin)
    run_scheduled()
    req = PurchaseRequest.objects.get()
    assert req.items.get().quantity == 5 and "Reponer" in req.notes
    run_scheduled()  # mismo día: no se repite
    assert PurchaseRequest.objects.count() == 1
    ex = AutomationExecution.objects.get(rule=hook)
    assert ex.status == "failed" and "no está autorizado" in ex.detail
    # prueba en seco desde la API
    r = w.client(w.admin).post(f"/api/automations/{rule.pk}/test/", {}, format="json")
    assert r.data["status"] == "ok"
    assert w.client(w.supervisor).get("/api/automations/").status_code == 403


def test_report_builder_and_dashboard(world):
    w = world
    FieldDefinition.objects.create(entity="product", key="familia", label="Familia", field_type="text", in_reports=True)
    w.product.custom = {"familia": "PCR"}
    w.product.save()
    w.receive("R1", 4)
    w.receive("R2", 6, location=w.loc_b)
    c = w.client(w.admin)
    sources = c.get("/api/report-definitions/sources/").data
    stock = next(s for s in sources if s["code"] == "stock")
    assert any(f["key"] == "product.familia" for f in stock["fields"])
    r = c.post("/api/report-definitions/", {
        "code": "stock_familia", "name": "Stock por familia", "source": "stock", "columns": [],
        "group_by": "product.familia", "aggregates": [{"fn": "sum", "field": "quantity"}]}, format="json")
    assert r.status_code == 201, r.data
    assert any(x["code"] == "stock_familia" for x in c.get("/api/reports/").data)
    data = c.get("/api/reports/stock_familia/").data
    assert data["rows"] == [["PCR", "10"]] or data["rows"][0][1] in ("10", "10.000")
    # el informe respeta las secciones del usuario
    sup_rows = w.client(w.supervisor).get("/api/reports/stock_familia/").data["rows"]
    assert sup_rows[0][1] in ("4", "4.000")
    r = c.post("/api/report-definitions/", {"code": "inventory", "name": "x", "source": "stock"}, format="json")
    assert r.status_code == 400
    # tablero con indicador y gráfico
    r = c.post("/api/dashboards/", {"name": "Mi tablero", "widgets": [
        {"type": "kpi", "title": "Lotes", "source": "stock", "fn": "count"},
        {"type": "bar", "title": "Por sección", "source": "stock", "group_by": "section", "fn": "sum", "field": "quantity"},
        {"type": "expiring"}]}, format="json")
    assert r.status_code == 201
    out = c.get(f"/api/dashboards/{r.data['id']}/data/").data["widgets"]
    assert out[0]["value"] == 2
    assert {s["label"]: s["value"] for s in out[1]["series"]} == {"Biología Molecular": 4.0, "Microbiología": 6.0}
    # otro usuario no ve el tablero personal
    assert w.client(w.operator).get("/api/dashboards/").data == []


def test_versions_compare_restore_and_config_import(world):
    w = world
    c = w.client(w.admin)
    f = field(w, key="color", label="Color")
    c.patch(f"/api/custom-fields/{f['id']}/", {"label": "Color de tapa", "reason": "Aclarar"}, format="json")
    versions = c.get(f"/api/config-versions/?kind=field&object_key={f['id']}").data["results"]
    assert [v["version"] for v in versions] == [2, 1] and versions[0]["reason"] == "Aclarar"
    changes = c.get(f"/api/config-versions/{versions[0]['id']}/compare/").data["changes"]
    assert {"path": "label", "before": "Color", "after": "Color de tapa"} in changes
    assert c.post(f"/api/config-versions/{versions[1]['id']}/restore/", {}, format="json").status_code == 400
    c.post(f"/api/config-versions/{versions[1]['id']}/restore/", {"reason": "Volver"}, format="json")
    assert FieldDefinition.objects.get(pk=f["id"]).label == "Color"
    # exportar e importar
    c.put("/api/personalization/", {"terminology": {"Producto": "Insumo"}}, format="json")
    exported = c.get("/api/config/export/").data
    FieldDefinition.objects.all().delete()
    SystemSetting.put("terminology", {})
    r = c.post("/api/config/import/", {"data": exported}, format="json")
    assert r.data["plan"]["fields"]["create"] == ["product.color"] and not FieldDefinition.objects.exists()
    r = c.post("/api/config/import/", {"data": exported, "apply": True, "reason": "Migración"}, format="json")
    assert r.data["applied"] and FieldDefinition.objects.filter(key="color").exists()
    assert SystemSetting.get("terminology") == {"Producto": "Insumo"}
    r = c.post("/api/config/import/", {"data": exported}, format="json")
    assert r.data["plan"]["fields"]["unchanged"] == ["product.color"]
    assert w.client(w.auditor).get("/api/config-versions/").status_code == 200
    assert w.client(w.auditor).post(f"/api/config-versions/{versions[1]['id']}/restore/", {"reason": "x"}).status_code == 403


def test_personalization_settings_saved_views_and_section_overrides(world):
    w = world
    c = w.client(w.admin)
    r = c.put("/api/personalization/", {"theme": {"logo": "http://x/logo.png"}}, format="json")
    assert r.status_code == 400
    r = c.put("/api/personalization/", {"modules": {"settings": {"enabled": False}}}, format="json")
    assert r.status_code == 400
    r = c.put("/api/personalization/", {"theme": {"density": "compact"}, "modules": {"compras": {"enabled": False}},
                                        "section_overrides": {str(w.sec_a.pk): {"duplicate_scan_seconds": 60}}},
              format="json")
    assert r.status_code == 200
    assert w.client(w.operator).get("/api/personalization/").data["modules"] == {"compras": {"enabled": False}}
    assert w.client(w.operator).put("/api/personalization/", {"terminology": {}}, format="json").status_code == 403
    assert SystemSetting.for_section("duplicate_scan_seconds", w.sec_a.pk) == 60
    assert SystemSetting.for_section("duplicate_scan_seconds", w.sec_b.pk) == 0
    op = w.client(w.operator)
    r = op.post("/api/saved-views/", {"page": "stock", "name": "Vencen pronto", "filters": {"state": "expiring"},
                                      "columns": ["product", "lot"], "shared": True}, format="json")
    assert r.status_code == 403
    r = op.post("/api/saved-views/", {"page": "stock", "name": "Vencen pronto", "filters": {"state": "expiring"}},
                format="json")
    assert r.status_code == 201
    assert w.client(w.supervisor).get("/api/saved-views/?page=stock").data == []
    op.put("/api/ui-preferences/stock.columns/", {"hidden": ["unit"]}, format="json")
    assert op.get("/api/ui-preferences/stock.columns/").data == {"hidden": ["unit"]}


def test_import_with_custom_columns(world):
    from tests.test_phase5_rest import upload
    from apps.core import importer
    w = world
    FieldDefinition.objects.create(entity="product", key="familia", label="Familia", field_type="select",
                                   options=[{"value": "pcr", "label": "PCR"}])
    rows = [["Identificador interno", "Nombre", "Unidad de medida", "Familia"],
            ["N-1", "Nuevo 1", "kit", "pcr"], ["N-2", "Nuevo 2", "kit", "otra"]]
    result = importer.run("products", upload(rows), user=w.admin, commit=True)
    assert result["mapping"]["cf.familia"] == "Familia"
    assert result["errors"] and "familia" in result["errors"][0]["message"]
    rows.pop()
    result = importer.run("products", upload(rows), user=w.admin, commit=True)
    assert result["committed"] and Product.objects.get(internal_code="N-1").custom == {"familia": "pcr"}


def test_record_attachments_tasks_and_demo_wizard(world, settings, tmp_path):
    from django.core.files.uploadedfile import SimpleUploadedFile
    settings.MEDIA_ROOT = str(tmp_path)
    w = world
    c = w.client(w.admin)
    c.post("/api/custom-modules/", {"code": "nc", "name": "No conformidades", "section_scoped": False}, format="json")
    c = w.client(type(w.admin).objects.get(pk=w.admin.pk))  # permisos del módulo recién creado
    rec = c.post("/api/custom-records/?module=nc", {"data": {}}, format="json").data
    f = SimpleUploadedFile("acta.pdf", b"%PDF-1.4 prueba", content_type="application/pdf")
    r = c.post("/api/attachments/", {"entity": "record", "object_id": rec["id"], "file": f}, format="multipart")
    assert r.status_code == 201, r.data
    assert w.client(w.operator).get(f"/api/attachments/?entity=record&object_id={rec['id']}").status_code == 403
    # una tarea creada por quien no gestiona usuarios queda asignada a sí mismo
    r = w.client(w.operator).post("/api/tasks/", {"title": "Revisar refrigerador"}, format="json")
    assert r.data["assignee"] == w.operator.pk
    assert SystemSetting.get("setup_wizard_done") is False
    assert c.post("/api/setup/demo/").status_code == 200
    assert Product.objects.filter(internal_code__startswith="DEMO-").exists()
    assert c.post("/api/setup/demo/").status_code == 400
    c.put("/api/settings/", {"setup_wizard_done": True}, format="json")
    assert SystemSetting.get("setup_wizard_done") is True
