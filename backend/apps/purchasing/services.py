from decimal import Decimal

from django.db import transaction
from django.db.models import F, Q, Sum
from django.utils import timezone

from apps.catalog.models import Product
from apps.core.audit import audit
from apps.core.exceptions import BusinessError
from apps.inventory import availability
from apps.inventory.services import Forbidden

from .models import PurchaseOrder, PurchaseOrderAllocation, PurchaseOrderItem, PurchaseRequest, PurchaseRequestItem


def on_order_by_product(statuses=PurchaseOrder.RECEIVABLE):
    """Cantidad pendiente de recibir por producto en órdenes emitidas o en los estados indicados."""
    rows = (PurchaseOrderItem.objects.filter(order__status__in=statuses)
            .filter(quantity__gt=F("received_quantity") + F("cancelled_quantity"))
            .values("product_id").annotate(t=Sum(F("quantity") - F("received_quantity") - F("cancelled_quantity"))))
    return {r["product_id"]: max(r["t"], 0) for r in rows}


def suggestions():
    """Sugerencias de compra por stock mínimo. Solo informa: nunca crea compras por sí sola.

    En modo manual se compara el disponible más lo pendiente con el mínimo.
    En planificación se usa el riesgo por fecha y se evita duplicar pedidos ya emitidos.
    Cantidad sugerida = stock máximo (o el doble del mínimo) − (disponible + pendiente).
    Tiempo de reposición = tiempo habitual de entrega del proveedor preferente («No configurado» si falta).
    """
    import datetime

    from apps.inventory.models import StockBalance
    from apps.inventory.planning import active_plans, transit_quantities

    active = active_plans()
    transit = transit_quantities()
    stock = availability.by_product(StockBalance.objects.all())
    planned = on_order_by_product((PurchaseOrder.Status.DRAFT, PurchaseOrder.Status.PENDING_APPROVAL))
    on_order = on_order_by_product()
    out = []
    today = timezone.localdate()
    products = Product.objects.filter(Q(min_stock__gt=0) | Q(pk__in=active), is_active=True)
    for product in products.select_related("unit").prefetch_related("productsupplier_set__supplier"):
        row = active.get(product.id)
        threshold = product.min_stock
        available = stock.get(product.id, Decimal(0)) + transit.get(product.id, Decimal(0))
        pending = on_order.get(product.id, Decimal(0))
        if row:
            if row["state"] not in ("yellow", "red"):
                continue
            threshold = row["accepted_min"] or Decimal(row["yellow"])
            available = row["total"]
        elif available + pending >= threshold:
            continue
        plan = planned.get(product.id, Decimal(0))
        target = product.max_stock if product.max_stock else threshold * 2
        supplier = product.get_preferred_supplier()
        lead = supplier.lead_time_days if supplier is not None else None
        if row:
            lead = row["lead"] + row["release_days"]
            if available + pending >= target:
                # Si la cantidad ya se pidió, Planificación conserva el aviso para adelantar la entrega.
                continue
        out.append({
            "product": product.id, "internal_code": product.internal_code, "name": product.name,
            "unit": product.unit.name, "stock": available, "on_order": pending, "planned": plan, "threshold": threshold,
            "target": target, "suggested_quantity": max(target - available - pending, Decimal(1)),
            "supplier": supplier.pk if supplier else None, "supplier_name": str(supplier) if supplier else None,
            "lead_time_days": lead, "lead_time_label": f"{lead} días" if lead is not None else "No configurado",
            "expected_arrival": today + datetime.timedelta(days=lead) if lead is not None else None,
            "explanation": (f"Cobertura de {row['coverage']} días con un plazo de {lead} días. "
                            f"Revise las fechas de las órdenes emitidas antes de solicitar más unidades. "
                            f"Se sugiere completar hasta {target.normalize():f}." if row else
                            f"Disponible {available.normalize():f} + pendiente de recibir {pending.normalize():f} "
                            f"es menor que el stock mínimo {threshold.normalize():f}. "
                            f"En preparación (sin emitir): {plan.normalize():f}. "
                            f"Se sugiere completar hasta {target.normalize():f}. Tiempo de reposición: "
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


# --------------------------------------------------------------------------- flujo de la orden (1.5.0)
#
# Solicitud → aprobación de la solicitud → orden (borrador) → EMITIDA → enviada al proveedor → recepción parcial
# o completa. Una orden que solo contiene cantidades de solicitudes ya aprobadas, sin exceder lo autorizado, se
# emite sin una segunda aprobación. Requiere autorización (estado «Pendiente de autorización»):
#   - toda cantidad no cubierta por una solicitud aprobada en una orden que sí proviene de solicitudes
#     (así nadie puede ampliar una compra aprobada sin autorización);
#   - un precio unitario mayor que el estimado en la solicitud, por sobre la tolerancia configurada;
#   - las órdenes directas (sin solicitud), según «direct_order_authorization»: always | above_amount | never.

def _dec(v):
    return Decimal(str(v)) if v not in (None, "") else None


def authorization_reasons(order):
    """Motivos por los que la orden necesita autorización. Lista vacía: puede emitirse directamente."""
    from . import workflow

    cfg = workflow.get_settings()
    tolerance = Decimal(str(cfg.get("price_tolerance_pct") or 0)) / 100
    items = list(order.items.select_related("product").prefetch_related("allocations__request_item__request"))
    from_requests = any(a for i in items for a in i.allocations.all())
    reasons, direct_amount = [], Decimal(0)
    for item in items:
        allocs = list(item.allocations.all())
        covered = sum((a.quantity - a.cancelled_quantity for a in allocs), Decimal(0))
        extra = item.quantity - item.cancelled_quantity - covered
        if extra > 0:
            if from_requests:
                reasons.append({"code": "exceeds_request", "text": f"{item.product.name}: {extra.normalize():f} "
                                f"unidad(es) más de lo aprobado en las solicitudes."})
            direct_amount += extra * (item.unit_price or item.product.reference_price or Decimal(0))
        for a in allocs:
            ri = a.request_item
            if item.unit_price is not None and ri.unit_price is not None and ri.request.currency == order.currency \
                    and item.unit_price > ri.unit_price * (1 + tolerance):
                reasons.append({"code": "price_above_request", "text": f"{item.product.name}: precio "
                                f"{item.unit_price.normalize():f} mayor que el estimado en {ri.request.number} "
                                f"({ri.unit_price.normalize():f})."})
    if not from_requests:
        mode = cfg.get("direct_order_authorization") or "always"
        limit = _dec(cfg.get("direct_order_amount"))
        if mode == "always" or (mode == "above_amount" and (limit is None or direct_amount > limit)):
            reasons.append({"code": "direct_order", "text": "Orden directa, sin una solicitud de compra aprobada."
                            + (f" Importe sobre el límite configurado ({limit.normalize():f})." if mode == "above_amount"
                               and limit is not None else "")})
    return reasons


def _can(user, *codes):
    return any(user.has_code(c) for c in codes)


TRANSITIONS = {
    # acción: (estados de origen, permisos que la habilitan)
    "issue": ([PurchaseOrder.Status.DRAFT], ("purchasing.manage",)),
    "submit": ([PurchaseOrder.Status.DRAFT], ("purchasing.manage",)),  # compatibilidad: equivale a «issue»
    "approve": ([PurchaseOrder.Status.PENDING_APPROVAL], ("purchasing.authorize_orders", "purchasing.approve")),
    "return_to_draft": ([PurchaseOrder.Status.PENDING_APPROVAL],
                        ("purchasing.authorize_orders", "purchasing.approve", "purchasing.manage")),
    "mark_sent": ([PurchaseOrder.Status.ISSUED], ("purchasing.register", "purchasing.manage")),
    # Heredado (hasta 1.4.0). No se ofrece en la interfaz.
    "confirm": ([PurchaseOrder.Status.SENT], ("purchasing.register", "purchasing.manage")),
    "cancel": ([PurchaseOrder.Status.DRAFT, PurchaseOrder.Status.PENDING_APPROVAL, PurchaseOrder.Status.ISSUED,
                PurchaseOrder.Status.SENT, PurchaseOrder.Status.CONFIRMED], ("purchasing.manage",)),
}


@transaction.atomic
def transition_order(*, order, user, action, notes=""):
    if action not in TRANSITIONS:
        raise BusinessError("Acción no válida.")
    allowed, perms = TRANSITIONS[action]
    if not _can(user, *perms):
        raise Forbidden("No tiene permiso para esta acción sobre la orden de compra.")
    order = PurchaseOrder.objects.select_for_update().get(pk=order.pk)
    if order.status not in allowed:
        raise BusinessError(f"La orden está «{order.get_status_display()}»; la acción no corresponde.")
    now = timezone.now()
    before = order.status
    if action in ("issue", "submit"):
        reasons = authorization_reasons(order)
        order.authorization_reasons = reasons
        if reasons:
            order.status = PurchaseOrder.Status.PENDING_APPROVAL
        else:
            order.status, order.issued_by, order.issued_at = PurchaseOrder.Status.ISSUED, user, now
    elif action == "approve":
        order.status = PurchaseOrder.Status.ISSUED
        order.approved_by, order.approved_at = user, now
        order.issued_by, order.issued_at = user, now
    elif action == "return_to_draft":
        order.status = PurchaseOrder.Status.DRAFT
    elif action == "mark_sent":
        order.status, order.sent_at, order.sent_by = PurchaseOrder.Status.SENT, now, user
    elif action == "confirm":
        order.status = PurchaseOrder.Status.CONFIRMED
    elif action == "cancel":
        if order.items.filter(received_quantity__gt=0).exists():
            raise BusinessError("La orden ya tiene recepciones: cancele formalmente solo las cantidades pendientes.")
        order.status, order.closed_at, order.cancel_reason = PurchaseOrder.Status.CANCELLED, now, notes.strip()
    order.save()
    audit(f"purchase_order_{action}", user=user, obj=order, entity="purchaseorder",
          changes={"estado": [before, order.status]},
          detail="; ".join(r["text"] for r in order.authorization_reasons) if order.status ==
          PurchaseOrder.Status.PENDING_APPROVAL else notes.strip())
    # Las solicitudes vinculadas reflejan la orden: emitida, o de vuelta a gestión si se canceló.
    sync_order_requests(order, user)
    return order


@transaction.atomic
def update_order_items(*, order, user, lines, notes=""):
    """Modifica cantidades o precios de una orden aún no enviada. Si el cambio excede lo autorizado en las
    solicitudes (o la orden pasa a necesitar autorización), una orden emitida vuelve a «Pendiente de autorización».
    `lines`: [{"id": ítem existente o None, "product", "quantity", "unit_price", "delete": bool}]."""
    if not user.has_code("purchasing.manage"):
        raise Forbidden("No tiene permiso para modificar órdenes de compra.")
    order = PurchaseOrder.objects.select_for_update().get(pk=order.pk)
    if order.status not in PurchaseOrder.EDITABLE:
        raise BusinessError(f"La orden está «{order.get_status_display()}» y ya no puede modificarse.")
    changes = {}
    for row in lines:
        item = order.items.select_for_update().filter(pk=row.get("id")).first() if row.get("id") else None
        if row.get("delete"):
            if item is None:
                continue
            if item.received_quantity > 0:
                raise BusinessError(f"{item.product.name} ya tiene recepciones y no puede quitarse.")
            changes[item.product.name] = [f"{item.quantity.normalize():f}", "eliminado"]
            item.delete()
            continue
        qty = _dec(row.get("quantity"))
        if qty is None or qty <= 0:
            raise BusinessError("Las cantidades deben ser mayores que cero.")
        if item is None:
            product = row["product"]
            if order.items.filter(product=product).exists():
                raise BusinessError(f"{product.name} ya está en la orden: modifique esa línea.")
            item = PurchaseOrderItem.objects.create(order=order, product=product, quantity=qty,
                                                    unit_price=_dec(row.get("unit_price")))
            changes[product.name] = [None, f"{qty.normalize():f}"]
            continue
        if qty < item.received_quantity + item.cancelled_quantity:
            raise BusinessError(f"{item.product.name}: no puede ser menor que lo ya recibido o cancelado.")
        old = (item.quantity, item.unit_price)
        item.quantity = qty
        if "unit_price" in row:
            item.unit_price = _dec(row.get("unit_price"))
        # Si se reduce bajo lo asignado a solicitudes, se libera lo asignado más reciente.
        covered = sum((a.quantity for a in item.allocations.all()), Decimal(0))
        excess = covered - qty
        for a in item.allocations.select_for_update().order_by("-id"):
            if excess <= 0:
                break
            take = min(a.quantity - a.received_quantity, excess)
            if take <= 0:
                continue
            if take >= a.quantity:
                a.delete()
            else:
                a.quantity -= take
                a.save(update_fields=["quantity"])
            excess -= take
        if excess > 0:
            raise BusinessError(f"{item.product.name}: la cantidad no puede ser menor que lo ya recibido de las "
                                "solicitudes.")
        item.save()
        if old != (item.quantity, item.unit_price):
            changes[item.product.name] = [f"{old[0].normalize():f} × {old[1]}", f"{qty.normalize():f} × {item.unit_price}"]
    if not order.items.exists():
        raise BusinessError("La orden debe incluir al menos un producto.")
    reasons = authorization_reasons(order)
    order.authorization_reasons = reasons
    before = order.status
    if order.status == PurchaseOrder.Status.ISSUED and reasons:
        # Control: una orden emitida que ahora excede lo aprobado no puede enviarse sin autorización.
        order.status = PurchaseOrder.Status.PENDING_APPROVAL
        order.issued_by = order.issued_at = None
    order.save()
    audit("purchase_order_updated", user=user, obj=order, entity="purchaseorder",
          changes={**changes, **({"estado": [before, order.status]} if before != order.status else {})},
          detail=notes.strip())
    sync_order_requests(order, user)
    return order


@transaction.atomic
def cancel_pending(*, order, user, item_id, quantity=None, reason=""):
    """Cancela formalmente lo que el proveedor no entregará de una línea. Lo cancelado deja de esperarse y,
    si provenía de una solicitud, vuelve a quedar disponible para ordenarse o para un cierre administrativo."""
    if not user.has_code("purchasing.manage"):
        raise Forbidden("No tiene permiso para cancelar cantidades de órdenes de compra.")
    if not reason.strip():
        raise BusinessError("Indique el motivo de la cancelación.")
    order = PurchaseOrder.objects.select_for_update().get(pk=order.pk)
    if order.status not in PurchaseOrder.RECEIVABLE:
        raise BusinessError(f"La orden está «{order.get_status_display()}».")
    item = order.items.select_for_update().select_related("product").filter(pk=item_id).first()
    if item is None:
        raise BusinessError("La línea no pertenece a la orden.")
    pending = item.pending_quantity
    qty = _dec(quantity) if quantity not in (None, "") else pending
    if qty is None or qty <= 0 or qty > pending:
        raise BusinessError(f"Puede cancelar hasta {pending.normalize():f} unidad(es) pendientes.")
    item.cancelled_quantity += qty
    item.cancel_reason = reason.strip()[:300]
    item.cancelled_by, item.cancelled_at = user, timezone.now()
    item.save()
    # Se descuenta de las asignaciones con saldo pendiente, desde la más reciente.
    left = qty
    for a in item.allocations.select_for_update().order_by("-id"):
        free = a.quantity - a.received_quantity - a.cancelled_quantity
        take = min(max(free, Decimal(0)), left)
        if take > 0:
            a.cancelled_quantity += take
            a.save(update_fields=["cancelled_quantity"])
            left -= take
    _recompute_order_status(order)
    audit("purchase_order_pending_cancelled", user=user, obj=order, entity="purchaseorder",
          changes={item.product.name: [f"{pending.normalize():f} pendiente", f"{qty.normalize():f} cancelado"]},
          detail=reason.strip())
    sync_order_requests(order, user)
    return order


def _recompute_order_status(order):
    """Estado de recepción de la orden según lo recibido y cancelado (no toca borradores ni canceladas)."""
    items = list(order.items.all())
    received = sum((i.received_quantity for i in items), Decimal(0))
    complete = all(i.received_quantity + i.cancelled_quantity >= i.quantity for i in items)
    if complete and received > 0:
        order.status = PurchaseOrder.Status.RECEIVED
        order.closed_at = order.closed_at or timezone.now()
    elif complete:  # todo cancelado sin recepciones
        order.status, order.closed_at = PurchaseOrder.Status.CANCELLED, order.closed_at or timezone.now()
    elif received > 0:
        order.status, order.closed_at = PurchaseOrder.Status.PARTIALLY_RECEIVED, None
    else:
        order.status = PurchaseOrder.Status.SENT if order.sent_at else PurchaseOrder.Status.ISSUED
        order.closed_at = None
    order.save(update_fields=["status", "closed_at"])
    return order


def _distribute(item):
    """Reparte lo recibido de la línea entre las solicitudes que cubre, en orden de asignación."""
    left = item.received_quantity
    for alloc in item.allocations.select_for_update().order_by("id"):
        cap = max(alloc.quantity - alloc.cancelled_quantity, Decimal(0))
        take = max(min(left, cap), Decimal(0))
        if alloc.received_quantity != take:
            alloc.received_quantity = take
            alloc.save(update_fields=["received_quantity"])
        left -= take


def revert_receipt(order, received, user=None):
    """Descuenta de la orden lo recibido en una recepción anulada y recalcula su estado y el de las solicitudes."""
    order = PurchaseOrder.objects.select_for_update().get(pk=order.pk)
    for order_item, quantity in received:
        item = PurchaseOrderItem.objects.select_for_update().get(pk=order_item.pk)
        item.received_quantity = max(item.received_quantity - Decimal(quantity), Decimal(0))
        item.save(update_fields=["received_quantity"])
        _distribute(item)
    _recompute_order_status(order)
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
        _distribute(item)
        expected = item.quantity - item.cancelled_quantity
        if item.received_quantity > expected:
            excess.append(f"{item.product.name}: {item.received_quantity.normalize():f} recibido(s) de "
                          f"{expected.normalize():f} ordenado(s)")
    if excess:
        can_authorize = user is None or _can(user, "purchasing.approve", "purchasing.authorize_orders")
        if not (can_authorize and over_justification.strip()):
            raise ConfirmationRequired(
                f"Se recibe más de lo ordenado en {order.number} ({'; '.join(excess)}). "
                + ("Indique la justificación para autorizar el exceso." if can_authorize else
                   "Requiere la autorización de un usuario con permiso para aprobar compras."),
                confirm="over_receipt", can_authorize=can_authorize)
        warnings.append(f"Exceso autorizado en {order.number}: {'; '.join(excess)}.")
    _recompute_order_status(order)
    sync_order_requests(order, user)
    return warnings
