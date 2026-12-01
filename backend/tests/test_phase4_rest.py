import datetime
from decimal import Decimal

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone

from apps.catalog.models import Category, ExchangeRate, Supplier
from apps.core.exceptions import BusinessError
from apps.core.models import Attachment, AuditLog
from apps.inventory import ops, services
from apps.inventory.models import EvaluationForm
from apps.purchasing import services as purchasing

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def media(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path


@pytest.fixture
def supplier(db):
    return Supplier.objects.create(legal_name="Proveedor Uno SpA", tax_id="76.111.111-1")


CRITERIA = [
    {"key": "ct", "label": "Ct del control positivo", "type": "number", "min": 20, "max": 30, "required": True, "unit": "ciclos"},
    {"key": "neg", "label": "Control negativo sin amplificación", "type": "bool", "required": True},
    {"key": "aspect", "label": "Aspecto", "type": "choice", "options": ["Normal", "Turbio"], "accept": ["Normal"]},
    {"key": "obs", "label": "Comentario", "type": "text"},
]


def test_evaluation_form_by_category_and_auto_result(world):
    w = world
    cat = Category.objects.create(name="Kits PCR")
    w.product.category = cat
    w.product.requires_quarantine = True
    w.product.save()
    c = w.client(w.supervisor)
    r = c.post("/api/evaluation-forms/", {"name": "Kit PCR", "category": cat.id, "methodology": "PCR tiempo real",
                                          "criteria": CRITERIA}, format="json")
    assert r.status_code == 201, r.data
    bad = c.post("/api/evaluation-forms/", {"name": "x", "criteria": [{"label": "a", "type": "fecha"}]}, format="json")
    assert bad.status_code == 400
    assert EvaluationForm.for_product(w.product).name == "Kit PCR"
    lot = w.receive("Q1", 2)
    ev = ops.start_evaluation(user=w.supervisor, lot=lot)
    assert ev.form.name == "Kit PCR" and len(ev.criteria) == 4 and ev.methodology == "PCR tiempo real"
    ops.update_evaluation(evaluation=ev, user=w.supervisor, conclusion="Conforme", answers={"ct": "25.1"})
    with pytest.raises(BusinessError, match="Control negativo"):
        ops.submit_evaluation(evaluation=ev, user=w.supervisor)
    ops.update_evaluation(evaluation=ev, user=w.supervisor, answers={"ct": "31", "neg": True, "aspect": "Normal"})
    ev = ops.submit_evaluation(evaluation=ev, user=w.supervisor)
    assert ev.auto_result == "fail"  # Ct fuera de rango
    data = c.get(f"/api/quality-evaluations/{ev.id}/").data
    assert data["results"] == {"ct": "fail", "neg": "pass", "aspect": "pass"}
    assert c.get(f"/api/quality-evaluations/{ev.id}/pdf/").status_code == 200


def test_quotations_compare_with_exchange_rates(world, supplier):
    w = world
    other = Supplier.objects.create(legal_name="Importadora Dos", tax_id="76.222.222-2")
    admin = w.client(w.admin)
    assert admin.post("/api/exchange-rates/", {"currency": "USD", "rate": "950", "valid_from": "2020-01-01"},
                      format="json").status_code == 201
    assert admin.post("/api/exchange-rates/", {"currency": "CLP", "rate": "1", "valid_from": "2020-01-01"},
                      format="json").status_code == 400
    today = timezone.localdate()
    q1 = admin.post("/api/quotations/", {"supplier": supplier.id, "reference": "COT-1", "quoted_at": str(today),
                                         "currency": "CLP", "items": [{"product": w.product.id, "unit_price": "1000"}]},
                    format="json")
    assert q1.status_code == 201, q1.data
    q2 = admin.post("/api/quotations/", {"supplier": other.id, "reference": "Q-77", "quoted_at": str(today),
                                         "currency": "USD", "items": [{"product": w.product.id, "unit_price": "1"}]},
                    format="json")
    assert q2.status_code == 201
    old = admin.post("/api/quotations/", {"supplier": other.id, "reference": "OLD", "quoted_at": "2020-01-01",
                                          "valid_until": "2020-02-01", "currency": "CLP",
                                          "items": [{"product": w.product.id, "unit_price": "10"}]}, format="json")
    assert old.status_code == 201
    r = admin.get("/api/quotations/compare/", {"products": w.product.id}).data
    row = r["products"][0]
    assert [o["reference"] for o in row["offers"]] == ["Q-77", "COT-1"]  # 1 USD = 950 CLP < 1000 CLP; la vencida no
    assert row["best"]["unit_price_main"] == Decimal("950.00") and row["saving_vs_worst"] == Decimal("50.00")
    # Sin permiso de precios no se ven cotizaciones
    assert w.client(w.operator).get("/api/quotations/").status_code == 403


def test_supplier_evaluation_with_metrics(world, supplier):
    w = world
    order = purchasing.create_order(user=w.admin, supplier=supplier, items=[{"product": w.product, "quantity": 2}],
                                    expected_date=timezone.localdate() + datetime.timedelta(days=5))
    for a in ("submit", "approve", "mark_sent"):
        purchasing.transition_order(order=order, user=w.admin, action=a)
    services.register_receipt(user=w.admin, section=w.sec_a, purchase_order=order, items=[
        {"product": w.product, "location": w.loc_a, "lot_number": "S1", "expiry_date": timezone.localdate() + datetime.timedelta(days=90),
         "quantity": 2}])
    c = w.client(w.admin)
    perf = c.get(f"/api/suppliers/{supplier.id}/performance/").data["metrics"]
    assert perf["orders_received"] == 1 and perf["on_time_pct"] == 100.0 and perf["lots"] == 1
    today = str(timezone.localdate())
    r = c.post("/api/supplier-evaluations/", {"supplier": supplier.id, "period_start": "2026-01-01", "period_end": today,
                                              "delivery_score": 5, "quality_score": 4, "documentation_score": 3,
                                              "service_score": 4, "comments": "Buen proveedor"}, format="json")
    assert r.status_code == 201, r.data
    assert r.data["average"] == 4.0 and r.data["metrics"]["orders"] == 1
    assert c.post("/api/supplier-evaluations/", {"supplier": supplier.id, "period_start": today, "period_end": today,
                                                 "delivery_score": 6, "quality_score": 4, "documentation_score": 3,
                                                 "service_score": 4}, format="json").status_code == 400
    assert w.client(w.operator).post("/api/supplier-evaluations/", {}, format="json").status_code == 403


def test_attachments_permissions_and_download(world):
    w = world
    lot_a = w.receive("ADJ", 1)
    lot_b = w.receive("ADJB", 1, location=w.loc_b)
    c = w.client(w.supervisor)
    up = c.post("/api/attachments/", {"entity": "lot", "object_id": lot_a.id, "kind": "coa",
                                      "file": SimpleUploadedFile("certificado.pdf", b"%PDF-1.4 prueba", "application/pdf")},
                format="multipart")
    assert up.status_code == 201, up.data
    assert up.data["sha256"] and up.data["kind_label"] == "Certificado de análisis"
    # Extensión no permitida
    bad = c.post("/api/attachments/", {"entity": "lot", "object_id": lot_a.id,
                                       "file": SimpleUploadedFile("x.exe", b"MZ", "application/octet-stream")}, format="multipart")
    assert bad.status_code == 400
    # Sin acceso a la sección del lote B
    assert c.post("/api/attachments/", {"entity": "lot", "object_id": lot_b.id,
                                        "file": SimpleUploadedFile("a.pdf", b"%PDF", "application/pdf")},
                  format="multipart").status_code == 403
    # El operador ve pero no adjunta
    op = w.client(w.operator)
    assert len(op.get("/api/attachments/", {"entity": "lot", "object_id": lot_a.id}).data) == 1
    dl = op.get(up.data["url"])
    assert dl.status_code == 200 and b"".join(dl.streaming_content) == b"%PDF-1.4 prueba"
    assert op.delete(f"/api/attachments/{up.data['id']}/").status_code == 403
    assert w.client(w.operator_b).get(up.data["url"]).status_code == 403
    assert c.delete(f"/api/attachments/{up.data['id']}/").status_code == 204
    assert not Attachment.objects.exists()
    assert AuditLog.objects.filter(action__in=["attachment_added", "attachment_deleted"]).count() == 2
