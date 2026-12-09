"""Migración de datos 1.2.0 → 1.3.0 de solicitudes de compra: no se pierde ni renumera nada, las pendientes
quedan con aprobador, las que estaban en orden reflejan lo recibido y los roles conservan su acceso."""
from decimal import Decimal

import pytest
from django.db import connection
from django.db.migrations.executor import MigrationExecutor

BEFORE = [("purchasing", "0003_purchaseorder_custom_purchaserequest_custom"),
          ("accounts", "0012_phase9_reception_permissions"), ("core", "0012_setup_wizard_existing"),
          ("catalog", "0007_remove_legacy_fields")]


@pytest.mark.django_db(transaction=True)
def test_requests_from_120_migrate_without_losing_data():
    executor = MigrationExecutor(connection)
    executor.migrate(BEFORE)
    executor.loader.build_graph()
    old = executor.loader.project_state(BEFORE).apps
    Role, User = old.get_model("accounts", "Role"), old.get_model("accounts", "User")
    Section = old.get_model("core", "Section")
    Unit, Product, Supplier = (old.get_model("catalog", m) for m in ("UnitOfMeasure", "Product", "Supplier"))
    Req, ReqItem = old.get_model("purchasing", "PurchaseRequest"), old.get_model("purchasing", "PurchaseRequestItem")
    Order, OrderItem = old.get_model("purchasing", "PurchaseOrder"), old.get_model("purchasing", "PurchaseOrderItem")

    custom = Role.objects.create(code="jefe_lab", name="Jefe de laboratorio",
                                 permissions=["purchasing.view", "purchasing.request", "purchasing.approve"])
    buyer_role = Role.objects.create(code="abastecimiento", name="Abastecimiento",
                                     permissions=["purchasing.view", "purchasing.manage"])
    sec = Section.objects.create(code="HEM", name="Hematología")
    requester = User.objects.create(username="tecnologo", password="x")
    requester.sections.add(sec)
    boss = User.objects.create(username="jefe", password="x")
    boss.roles.add(custom)
    boss.sections.add(sec)
    unit = Unit.objects.create(code="kit_mig", name="Kit")
    product = Product.objects.create(internal_code="H-1", name="Reactivo hemograma", unit=unit)
    supplier = Supplier.objects.create(legal_name="Proveedor Hema SpA")
    pending = Req.objects.create(number="SC-000001", section=sec, status="pending", requested_by=requester)
    ReqItem.objects.create(request=pending, product=product, quantity=Decimal(5))
    ordered = Req.objects.create(number="SC-000002", section=sec, status="ordered", requested_by=requester,
                                 resolved_by=boss, resolution_notes="Incluida en OC-000001.")
    oitem_req = ReqItem.objects.create(request=ordered, product=product, quantity=Decimal(4))
    order = Order.objects.create(number="OC-000001", supplier=supplier, status="partially_received", created_by=boss)
    OrderItem.objects.create(order=order, product=product, quantity=Decimal(4), received_quantity=Decimal(1),
                             request_item=oitem_req)
    rejected = Req.objects.create(number="SC-000003", section=sec, status="rejected", requested_by=requester,
                                  resolved_by=boss, resolution_notes="Hay stock")
    ReqItem.objects.create(request=rejected, product=product, quantity=Decimal(1))

    executor = MigrationExecutor(connection)
    executor.migrate([key for key in executor.loader.graph.leaf_nodes()])

    from apps.accounts.models import Role as R
    from apps.core.models import NotificationTemplate, OptionItem
    from apps.purchasing.models import PurchaseOrderAllocation, PurchaseRequest, PurchaseRequestApproval

    assert sorted(PurchaseRequest.objects.values_list("number", flat=True)) == ["SC-000001", "SC-000002", "SC-000003"]
    p = PurchaseRequest.objects.get(number="SC-000001")
    assert p.status == "pending" and p.submitted_at and p.approval_round == 1 and p.items.get().quantity == 5
    assert list(PurchaseRequestApproval.objects.filter(request=p).values_list("user__username", flat=True)) == ["jefe"]
    o = PurchaseRequest.objects.get(number="SC-000002")
    assert o.status == "partially_received"
    alloc = PurchaseOrderAllocation.objects.get(request_item__request=o)
    assert alloc.quantity == 4 and alloc.received_quantity == 1
    r = PurchaseRequest.objects.get(number="SC-000003")
    assert r.status == "rejected" and r.resolution_notes == "Hay stock"
    assert PurchaseRequestApproval.objects.get(request=r).decision == "rejected"
    assert all(req.events.filter(action="migrated").exists() for req in PurchaseRequest.objects.all())
    # Los roles creados por la institución conservan su acceso con los permisos nuevos equivalentes
    perms = set(R.objects.get(code="jefe_lab").permissions)
    assert {"purchasing.approve", "purchasing.reject", "purchasing.request_changes", "purchasing.submit",
            "purchasing.view_section", "purchasing.edit_own"} <= perms
    assert {"purchasing.manage_approved", "purchasing.register"} <= set(R.objects.get(code="abastecimiento").permissions)
    assert NotificationTemplate.objects.count() >= 9
    assert OptionItem.objects.filter(option_list__code="motivos_rechazo_compra").count() == 8
