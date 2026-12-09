from decimal import Decimal

from django.db import migrations

NO_DATA = {"approved", "rejected", "cancelled"}


def _perms(user):
    codes = set(user.extra_permissions or [])
    for perms in user.roles.filter(is_active=True).values_list("permissions", flat=True):
        codes.update(perms or [])
    return codes - set(user.revoked_permissions or [])


def _can_approve(user, section_id):
    if not user.is_active:
        return False
    if not (user.is_superuser or "purchasing.approve" in _perms(user)):
        return False
    return user.is_superuser or user.all_sections or user.sections.filter(pk=section_id).exists()


def forwards(apps, schema_editor):
    """Datos de 1.2.0 → 1.3.0. No borra ni renumera nada:
    - Solicitudes pendientes: quedan en la ronda 1 con aprobadores asignados (responsables de la sección con
      permiso de aprobar o, si no hay, cualquier aprobador con acceso a la sección).
    - Solicitudes en orden de compra: se reconstruye qué cantidad cubre cada orden (enlace directo o la orden
      indicada en la resolución) y se actualiza el estado según lo recibido.
    - Se deja un evento en la línea de tiempo de cada solicitud."""
    Request = apps.get_model("purchasing", "PurchaseRequest")
    Approval = apps.get_model("purchasing", "PurchaseRequestApproval")
    Event = apps.get_model("purchasing", "PurchaseRequestEvent")
    Version = apps.get_model("purchasing", "PurchaseRequestVersion")
    Allocation = apps.get_model("purchasing", "PurchaseOrderAllocation")
    OrderItem = apps.get_model("purchasing", "PurchaseOrderItem")
    Order = apps.get_model("purchasing", "PurchaseOrder")
    User = apps.get_model("accounts", "User")
    users = list(User.objects.filter(is_active=True))
    for req in Request.objects.all().select_related("section"):
        req.submitted_at = req.created_at
        req.approval_round = 1
        req.approval_level = 1
        req.save(update_fields=["submitted_at", "approval_round", "approval_level"])
        Version.objects.get_or_create(request=req, version=1, defaults={
            "created_by_id": req.requested_by_id,
            "data": {"number": req.number, "status": req.status, "section": req.section.name, "notes": req.notes,
                     "items": [{"product": i.product_id, "quantity": str(i.quantity)} for i in req.items.all()],
                     "migrated": True}})
        Event.objects.create(request=req, action="migrated", from_status=req.status, to_status=req.status,
                             detail="Solicitud registrada antes de la versión 1.3.0.")
        if req.status == "pending":
            people = [u for u in req.section.responsibles.all() if u.pk != req.requested_by_id
                      and _can_approve(u, req.section_id)]
            if not people:
                people = [u for u in users if u.pk != req.requested_by_id and _can_approve(u, req.section_id)]
            for u in people:
                Approval.objects.get_or_create(request=req, round=1, level=1, user=u,
                                               defaults={"kind": "principal", "mode": "any"})
            if not people:
                req.approver_missing = True
                req.save(update_fields=["approver_missing"])
        elif req.status in NO_DATA and req.resolved_by_id:
            decision = {"approved": "approved", "rejected": "rejected"}.get(req.status)
            if decision:
                Approval.objects.get_or_create(request=req, round=1, level=1, user_id=req.resolved_by_id, defaults={
                    "kind": "principal", "mode": "any", "decision": decision, "decided_at": req.resolved_at,
                    "notes": req.resolution_notes})
        if req.status != "ordered":
            continue
        import re
        numbers = re.findall(r"OC-\d+", req.resolution_notes or "")
        orders = list(Order.objects.filter(number__in=numbers))
        for ri in req.items.all():
            oi = OrderItem.objects.filter(request_item=ri).first()
            if oi is None:
                oi = OrderItem.objects.filter(order__in=orders, product_id=ri.product_id).first()
            if oi is None:
                continue
            Allocation.objects.get_or_create(order_item=oi, request_item=ri, defaults={"quantity": ri.quantity})
    # Recibido por asignación: lo recibido de cada ítem de orden se reparte en orden de asignación.
    for oi in OrderItem.objects.filter(allocations__isnull=False).distinct():
        left = oi.received_quantity
        for a in Allocation.objects.filter(order_item=oi).order_by("id"):
            take = min(left, a.quantity)
            a.received_quantity = max(take, Decimal(0))
            a.save(update_fields=["received_quantity"])
            left -= take
    for req in Request.objects.filter(status="ordered"):
        allocs = list(Allocation.objects.filter(request_item__request=req).exclude(order_item__order__status="cancelled"))
        total = sum((i.quantity for i in req.items.all()), Decimal(0))
        received = sum((a.received_quantity for a in allocs), Decimal(0))
        if allocs and received >= total:
            req.status = "received"
        elif received > 0:
            req.status = "partially_received"
        else:
            continue
        req.save(update_fields=["status"])
        Event.objects.create(request=req, action=f"status_{req.status}", from_status="ordered", to_status=req.status,
                             detail="Estado calculado a partir de las recepciones registradas.")


class Migration(migrations.Migration):
    dependencies = [("purchasing", "0004_purchase_request_workflow"), ("core", "0014_purchase_catalogs")]
    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]
