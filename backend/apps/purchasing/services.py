from decimal import Decimal

from django.db import transaction
from django.db.models import F, Sum
from django.utils import timezone

from apps.catalog.models import Product
from apps.core.exceptions import BusinessError
from apps.inventory.services import Forbidden

from .models import PurchaseOrder, PurchaseOrderAllocation, PurchaseOrderItem, PurchaseRequest, PurchaseRequestItem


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


def create_request(*, user, section, items, notes=""):
    """Compatibilidad (automatizaciones): crea la solicitud y la envía a aprobación con el flujo configurado.
    Si no hay aprobador válido queda en borrador y se avisa a quien configura los flujos."""
    from . import workflow

    req = workflow.create_request(user=user, section=section, items=items, notes=notes,
                                  justification=notes or "Generada automáticamente.")
    try:
        workflow.submit_request(req=req, user=user)
    except BusinessError:
        pass
    req.refresh_from_db()
    return req


def _lock_request_items(rows):
    """Bloquea los ítems de solicitud y verifica que la cantidad pedida no supere lo autorizado pendiente."""
    from . import workflow

    ids = [r["request_item"].pk for r in rows]
    locked = {ri.pk: ri for ri in PurchaseRequestItem.objects.select_for_update(of=("self",)).filter(pk__in=ids)
              .select_related("request", "product")}
    # La solicitud también se bloquea: dos órdenes simultáneas sobre la misma solicitud se serializan.
    list(PurchaseRequest.objects.select_for_update().filter(pk__in={ri.request_id for ri in locked.values()}))
    allocated = workflow.allocated_by_item(ids)
    out = []
    for row in rows:
        ri = locked[row["request_item"].pk]
        if ri.request.status not in PurchaseRequest.PURCHASABLE:
            raise BusinessError(f"La solicitud {ri.request.number} está «{ri.request.get_status_display()}» y no "
                                "está disponible para compra.")
        if ri.product_id is None:
            raise BusinessError(f"«{ri.new_product_name}» ({ri.request.number}) no está en el catálogo. Regístrelo "
                                "como producto y asócielo antes de incluirlo en una orden.")
        pending = ri.authorized_quantity - allocated.get(ri.pk, (Decimal(0), 0))[0]
        qty = Decimal(str(row.get("quantity") or pending))
        if qty <= 0 or pending <= 0:
            raise BusinessError(f"{ri.product.name} de {ri.request.number} ya está completamente en órdenes de compra.")
        if qty > pending:
            raise BusinessError(f"{ri.product.name} de {ri.request.number}: solo quedan {pending.normalize():f} "
                                "autorizados por ordenar.")
        out.append((ri, qty, row.get("unit_price")))
    return out


@transaction.atomic
def create_order(*, user, supplier, items=(), request_items=(), request_lines=(), section=None, currency="CLP",
                 expected_date=None, quotation_reference="", notes=""):
    """Crea una orden en borrador. `request_lines` ([{request_item, quantity?, unit_price?}]) toma cantidades
    autorizadas de solicitudes aprobadas (de una o varias secciones) y registra cuánto cubre cada una, de modo
    que una misma cantidad aprobada no pueda comprarse dos veces. `request_items` (lista de ítems) equivale a
    tomar todo lo pendiente de cada uno. Las cantidades del mismo producto se suman en una línea."""
    from . import workflow

    if not supplier.is_active:
        raise BusinessError("El proveedor está inactivo.")
    if expected_date is None and supplier.lead_time_days is not None:
        # Estimación con el tiempo habitual de entrega del proveedor de la compra.
        import datetime
        expected_date = timezone.localdate() + datetime.timedelta(days=supplier.lead_time_days)
    rows = list(request_lines) + [{"request_item": ri} for ri in request_items]
    seen = set()
    for r in rows:
        if r["request_item"].pk in seen:
            raise BusinessError("Un mismo producto de una solicitud está repetido en la orden.")
        seen.add(r["request_item"].pk)
    picked = _lock_request_items(rows)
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
                                                     "unit_price": None, "sources": []})
        line["quantity"] += Decimal(item["quantity"])
        line["unit_price"] = item.get("unit_price") if item.get("unit_price") is not None else line["unit_price"]
    requests = set()
    for ri, qty, price in picked:
        line = lines.setdefault(ri.product_id, {"product": ri.product, "quantity": Decimal(0), "unit_price": None,
                                                "sources": []})
        line["quantity"] += qty
        line["sources"].append((ri, qty))
        if price is not None:
            line["unit_price"] = price
        elif line["unit_price"] is None and ri.unit_price is not None and ri.request.currency == currency:
            line["unit_price"] = ri.unit_price
        requests.add(ri.request_id)
    if not lines:
        raise BusinessError("La orden debe incluir al menos un producto.")
    for line in lines.values():
        price = line["unit_price"] if line["unit_price"] is not None else (
            line["product"].reference_price if line["product"].currency == currency else None)
        oi = PurchaseOrderItem.objects.create(order=order, product=line["product"], quantity=line["quantity"],
                                              unit_price=price)
        for ri, qty in line["sources"]:
            PurchaseOrderAllocation.objects.create(order_item=oi, request_item=ri, quantity=qty)
    for req in PurchaseRequest.objects.filter(pk__in=requests):
        workflow._event(req, "order_created", user, req.status, req.status, f"Incluida en {order.number} (borrador).")
        workflow.sync_status(req.pk, user)
    return order


def sync_order_requests(order, user=None):
    from . import workflow

    ids = set(PurchaseOrderAllocation.objects.filter(order_item__order=order).values_list(
        "request_item__request_id", flat=True))
    for rid in ids:
        workflow.sync_status(rid, user)


TRANSITIONS = {
    "submit": ([PurchaseOrder.Status.DRAFT], PurchaseOrder.Status.PENDING_APPROVAL, "purchasing.manage"),
    "approve": ([PurchaseOrder.Status.PENDING_APPROVAL], PurchaseOrder.Status.APPROVED, "purchasing.approve"),
    "return_to_draft": ([PurchaseOrder.Status.PENDING_APPROVAL], PurchaseOrder.Status.DRAFT, "purchasing.approve"),
    "mark_sent": ([PurchaseOrder.Status.APPROVED], PurchaseOrder.Status.SENT, "purchasing.register"),
    "confirm": ([PurchaseOrder.Status.SENT], PurchaseOrder.Status.CONFIRMED, "purchasing.register"),
    "cancel": ([PurchaseOrder.Status.DRAFT, PurchaseOrder.Status.PENDING_APPROVAL, PurchaseOrder.Status.APPROVED,
                PurchaseOrder.Status.SENT, PurchaseOrder.Status.CONFIRMED], PurchaseOrder.Status.CANCELLED,
               "purchasing.manage"),
}


@transaction.atomic
def transition_order(*, order, user, action):
    if action not in TRANSITIONS:
        raise BusinessError("Acción no válida.")
    allowed, target, perm = TRANSITIONS[action]
    # «Registrar compras» es un permiso propio; quien gestiona órdenes también puede hacerlo (compatibilidad).
    if not (user.has_code(perm) or (perm == "purchasing.register" and user.has_code("purchasing.manage"))):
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
    # Las solicitudes vinculadas reflejan la orden: emitida, o de vuelta a gestión si se canceló.
    sync_order_requests(order, user)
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
        # Lo recibido se reparte entre las solicitudes que cubre la línea, en orden de asignación.
        left = item.received_quantity
        for alloc in item.allocations.select_for_update().order_by("id"):
            take = max(min(left, alloc.quantity), Decimal(0))
            if alloc.received_quantity != take:
                alloc.received_quantity = take
                alloc.save(update_fields=["received_quantity"])
            left -= take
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
    sync_order_requests(order, user)
    return warnings
