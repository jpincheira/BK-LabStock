from decimal import Decimal

from django.db import transaction
from django.db.models import F, Sum
from django.utils import timezone

from apps.catalog.models import Product
from apps.core.exceptions import BusinessError
from apps.inventory.services import Forbidden

from .models import PurchaseOrder, PurchaseOrderItem, PurchaseRequest, PurchaseRequestItem


def on_order_by_product():
    """Cantidad pendiente de recibir por producto en órdenes abiertas."""
    rows = (PurchaseOrderItem.objects.filter(order__status__in=PurchaseOrder.OPEN)
            .values("product_id").annotate(t=Sum(F("quantity") - F("received_quantity"))))
    return {r["product_id"]: max(r["t"], 0) for r in rows}


def suggestions():
    """Sugerencias de compra por stock mínimo. Solo informa: nunca crea compras por sí sola.

    Necesidad = stock disponible + pendiente de recibir < stock mínimo.
    Cantidad sugerida = stock máximo (o el doble del mínimo) − (disponible + pendiente).
    Tiempo de reposición = tiempo habitual de entrega del proveedor preferente («No configurado» si falta).
    """
    import datetime

    from apps.inventory.models import StockBalance

    stock = {r["product_id"]: r["t"] for r in StockBalance.objects.values("product_id").annotate(t=Sum("quantity"))}
    on_order = on_order_by_product()
    out = []
    today = timezone.localdate()
    for product in Product.objects.filter(is_active=True, min_stock__gt=0).select_related("unit").prefetch_related(
            "productsupplier_set__supplier"):
        threshold = product.min_stock
        available, pending = stock.get(product.id) or Decimal(0), on_order.get(product.id) or Decimal(0)
        if available + pending >= threshold:
            continue
        target = product.max_stock if product.max_stock else threshold * 2
        supplier = product.get_preferred_supplier()
        lead = supplier.lead_time_days if supplier is not None else None
        out.append({
            "product": product.id, "internal_code": product.internal_code, "name": product.name,
            "unit": product.unit.name, "stock": available, "on_order": pending, "threshold": threshold,
            "target": target, "suggested_quantity": max(target - available - pending, Decimal(1)),
            "supplier": supplier.pk if supplier else None, "supplier_name": str(supplier) if supplier else None,
            "lead_time_days": lead, "lead_time_label": f"{lead} días" if lead is not None else "No configurado",
            "expected_arrival": today + datetime.timedelta(days=lead) if lead is not None else None,
            "explanation": (f"Disponible {available.normalize():f} + pendiente de recibir {pending.normalize():f} "
                            f"es menor que el stock mínimo {threshold.normalize():f}; "
                            f"se sugiere completar hasta {target.normalize():f}. Tiempo de reposición: "
                            + (f"{lead} días ({supplier})." if lead is not None else "No configurado.")),
        })
    return sorted(out, key=lambda s: s["stock"] / s["threshold"])


@transaction.atomic
def create_request(*, user, section, items, notes=""):
    if not user.can_access_section(section.id):
        raise Forbidden("No tiene acceso a la sección indicada.")
    if not items:
        raise BusinessError("La solicitud debe incluir al menos un producto.")
    request = PurchaseRequest.objects.create(section=section, requested_by=user, notes=notes)
    request.number = f"SC-{request.pk:06d}"
    request.save(update_fields=["number"])
    seen = set()
    for item in items:
        if item["product"].pk in seen:
            raise BusinessError(f"{item['product'].name} está repetido en la solicitud.")
        seen.add(item["product"].pk)
        if Decimal(item["quantity"]) <= 0:
            raise BusinessError("Las cantidades deben ser mayores que cero.")
        PurchaseRequestItem.objects.create(request=request, product=item["product"], quantity=item["quantity"],
                                           notes=item.get("notes", ""))
    return request


@transaction.atomic
def resolve_request(*, request, user, status, notes=""):
    request = PurchaseRequest.objects.select_for_update().get(pk=request.pk)
    if request.status != PurchaseRequest.Status.PENDING and not (
            status == PurchaseRequest.Status.CANCELLED and request.status == PurchaseRequest.Status.APPROVED):
        raise BusinessError(f"La solicitud está «{request.get_status_display()}».")
    if status == PurchaseRequest.Status.CANCELLED:
        if request.requested_by_id != user.id and not user.has_code("purchasing.approve"):
            raise Forbidden("Solo el solicitante o un aprobador puede cancelar la solicitud.")
    elif status in (PurchaseRequest.Status.APPROVED, PurchaseRequest.Status.REJECTED):
        if status == PurchaseRequest.Status.REJECTED and not notes.strip():
            raise BusinessError("Debe indicar el motivo del rechazo.")
    else:
        raise BusinessError("Estado no válido.")
    request.status, request.resolution_notes = status, notes
    request.resolved_by, request.resolved_at = user, timezone.now()
    request.save()
    return request


@transaction.atomic
def create_order(*, user, supplier, items=(), request_items=(), section=None, currency="CLP", expected_date=None,
                 quotation_reference="", notes=""):
    """Crea una orden en borrador. `request_items` consolida ítems de solicitudes aprobadas (de una o
    varias secciones); las cantidades del mismo producto se suman."""
    if not supplier.is_active:
        raise BusinessError("El proveedor está inactivo.")
    if expected_date is None and supplier.lead_time_days is not None:
        # Estimación con el tiempo habitual de entrega del proveedor de la compra.
        import datetime
        expected_date = timezone.localdate() + datetime.timedelta(days=supplier.lead_time_days)
    order = PurchaseOrder.objects.create(supplier=supplier, section=section, currency=currency,
                                         expected_date=expected_date, quotation_reference=quotation_reference,
                                         notes=notes, created_by=user)
    order.number = f"OC-{order.pk:06d}"
    order.save(update_fields=["number"])
    lines = {}
    for item in items:
        if Decimal(item["quantity"]) <= 0:
            raise BusinessError("Las cantidades deben ser mayores que cero.")
        line = lines.setdefault(item["product"].pk, {"product": item["product"], "quantity": Decimal(0),
                                                     "unit_price": None, "request_items": []})
        line["quantity"] += Decimal(item["quantity"])
        line["unit_price"] = item.get("unit_price") if item.get("unit_price") is not None else line["unit_price"]
    locked = PurchaseRequestItem.objects.select_for_update().filter(pk__in=[r.pk for r in request_items])
    requests = set()
    for ri in locked.select_related("request", "product"):
        if ri.request.status != PurchaseRequest.Status.APPROVED:
            raise BusinessError(f"La solicitud {ri.request.number} no está aprobada.")
        if hasattr(ri, "order_item"):
            raise BusinessError(f"{ri.product.name} de la solicitud {ri.request.number} ya está en una orden.")
        line = lines.setdefault(ri.product_id, {"product": ri.product, "quantity": Decimal(0), "unit_price": None,
                                                "request_items": []})
        line["quantity"] += ri.quantity
        line["request_items"].append(ri)
        requests.add(ri.request_id)
    if not lines:
        raise BusinessError("La orden debe incluir al menos un producto.")
    for line in lines.values():
        price = line["unit_price"] if line["unit_price"] is not None else (
            line["product"].reference_price if line["product"].currency == currency else None)
        # Un ítem de orden referencia como máximo un ítem de solicitud; los demás quedan enlazados por la solicitud.
        first = line["request_items"][0] if len(line["request_items"]) == 1 else None
        PurchaseOrderItem.objects.create(order=order, product=line["product"], quantity=line["quantity"],
                                         unit_price=price, request_item=first)
    for req in PurchaseRequest.objects.filter(pk__in=requests):
        req.status = PurchaseRequest.Status.ORDERED
        req.resolution_notes = (req.resolution_notes + f" Incluida en {order.number}.").strip()
        req.save(update_fields=["status", "resolution_notes"])
    return order


TRANSITIONS = {
    "submit": ([PurchaseOrder.Status.DRAFT], PurchaseOrder.Status.PENDING_APPROVAL, "purchasing.manage"),
    "approve": ([PurchaseOrder.Status.PENDING_APPROVAL], PurchaseOrder.Status.APPROVED, "purchasing.approve"),
    "return_to_draft": ([PurchaseOrder.Status.PENDING_APPROVAL], PurchaseOrder.Status.DRAFT, "purchasing.approve"),
    "mark_sent": ([PurchaseOrder.Status.APPROVED], PurchaseOrder.Status.SENT, "purchasing.manage"),
    "confirm": ([PurchaseOrder.Status.SENT], PurchaseOrder.Status.CONFIRMED, "purchasing.manage"),
    "cancel": ([PurchaseOrder.Status.DRAFT, PurchaseOrder.Status.PENDING_APPROVAL, PurchaseOrder.Status.APPROVED,
                PurchaseOrder.Status.SENT, PurchaseOrder.Status.CONFIRMED], PurchaseOrder.Status.CANCELLED,
               "purchasing.manage"),
}


@transaction.atomic
def transition_order(*, order, user, action):
    if action not in TRANSITIONS:
        raise BusinessError("Acción no válida.")
    allowed, target, perm = TRANSITIONS[action]
    if not user.has_code(perm):
        raise Forbidden("No tiene permiso para esta acción sobre la orden de compra.")
    order = PurchaseOrder.objects.select_for_update().get(pk=order.pk)
    if order.status not in allowed:
        raise BusinessError(f"La orden está «{order.get_status_display()}»; la acción no corresponde.")
    now = timezone.now()
    order.status = target
    if action == "approve":
        order.approved_by, order.approved_at = user, now
    elif action == "mark_sent":
        order.sent_at = now
    elif action == "cancel":
        order.closed_at = now
    order.save()
    return order


def apply_receipt(order, received, user=None, over_justification=""):
    """Actualiza lo recibido de una orden (se llama dentro de la transacción de la recepción).
    `received`: lista de (ítem de orden, cantidad). Recibir más de lo ordenado exige el permiso
    purchasing.approve y una justificación; devuelve advertencias con el exceso autorizado."""
    from apps.core.exceptions import ConfirmationRequired

    order = PurchaseOrder.objects.select_for_update().get(pk=order.pk)
    if order.status not in PurchaseOrder.RECEIVABLE:
        raise BusinessError(f"La orden {order.number} está «{order.get_status_display()}» y no admite recepciones.")
    warnings, excess = [], []
    for order_item, quantity in received:
        item = PurchaseOrderItem.objects.select_for_update().select_related("product").get(pk=order_item.pk)
        item.received_quantity += Decimal(quantity)
        item.save(update_fields=["received_quantity"])
        if item.received_quantity > item.quantity:
            excess.append(f"{item.product.name}: {item.received_quantity.normalize():f} recibido(s) de "
                          f"{item.quantity.normalize():f} ordenado(s)")
    if excess:
        can_authorize = user is None or user.has_code("purchasing.approve")
        if not (can_authorize and over_justification.strip()):
            raise ConfirmationRequired(
                f"Se recibe más de lo ordenado en {order.number} ({'; '.join(excess)}). "
                + ("Indique la justificación para autorizar el exceso." if can_authorize else
                   "Requiere la autorización de un usuario con permiso para aprobar compras."),
                confirm="over_receipt", can_authorize=can_authorize)
        warnings.append(f"Exceso autorizado en {order.number}: {'; '.join(excess)}.")
    complete = not order.items.filter(received_quantity__lt=F("quantity")).exists()
    order.status = PurchaseOrder.Status.RECEIVED if complete else PurchaseOrder.Status.PARTIALLY_RECEIVED
    if complete:
        order.closed_at = timezone.now()
    order.save(update_fields=["status", "closed_at"])
    return warnings
