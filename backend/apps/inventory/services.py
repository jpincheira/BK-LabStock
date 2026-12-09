"""Servicios transaccionales de inventario.

Toda variación de existencias pasa por `_apply`, que bloquea el saldo (SELECT ... FOR UPDATE),
impide el stock negativo y escribe el movimiento en la misma transacción. Ningún otro código
debe modificar StockBalance.
"""
import datetime
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.core.audit import audit
from apps.core.exceptions import BusinessError, ConfirmationRequired
from apps.core.models import OptionItem, SystemSetting

from . import gs1
from .models import ConsumptionSession, Location, Lot, Receipt, ReceiptItem, StockBalance, StockMovement


class InsufficientStock(BusinessError):
    code = "insufficient_stock"


class LotBlocked(BusinessError):
    code = "lot_blocked"


class Forbidden(BusinessError):
    code = "forbidden"
    http_status = 403


def _check_section(user, section_id):
    if not user.can_access_section(section_id):
        raise Forbidden("No tiene acceso a la sección indicada.")


def _apply(*, lot, location, delta, type, user, reason=None, notes="", justification="", idempotency_key=None,
           session=None, receipt_item=None, reverses=None, authorized_by=None, transfer_item=None,
           inventory_item=None, reason_label="", equipment=None, custom=None):
    """Aplica una variación al saldo y registra el movimiento. Debe ejecutarse dentro de una transacción."""
    delta = Decimal(delta)
    if delta == 0:
        raise BusinessError("La cantidad debe ser distinta de cero.")
    section = location.section
    StockBalance.objects.get_or_create(
        lot=lot, location=location, defaults={"product": lot.product, "section": section, "quantity": 0})
    balance = StockBalance.objects.select_for_update().get(lot=lot, location=location)
    before = balance.quantity
    after = before + delta
    if after < 0:
        raise InsufficientStock(
            f"Stock insuficiente: disponible {before.normalize():f}, solicitado {(-delta).normalize():f}.",
            available=str(before))
    balance.quantity = after
    balance.save(update_fields=["quantity", "updated_at"])
    return StockMovement.objects.create(
        type=type, product=lot.product, lot=lot, section=section, location=location, quantity=delta,
        balance_before=before, balance_after=after, reason=reason,
        reason_label=reason_label or (reason.label if reason else ""),
        notes=notes, justification=justification, unit_price=lot.unit_price, currency=lot.currency, user=user,
        authorized_by=authorized_by, idempotency_key=idempotency_key or None, session=session,
        receipt_item=receipt_item, reverses=reverses, transfer_item=transfer_item, inventory_item=inventory_item,
        equipment=equipment, custom=custom or {})


def _existing_for_key(idempotency_key, user):
    if not idempotency_key:
        return None
    mv = StockMovement.objects.filter(idempotency_key=idempotency_key).first()
    if mv is not None and mv.user_id != user.id:
        raise BusinessError("La clave de idempotencia pertenece a otra operación.")
    return mv


# --------------------------------------------------------------------------- ingresos

@transaction.atomic
def register_receipt(*, user, section, items, supplier=None, purchase_order=None, over_receipt_justification="",
                     **header):
    """Registra una recepción con uno o varios lotes. Todo o nada.

    Con `purchase_order`, cada ítem se asocia al ítem de la orden del mismo producto y la orden queda
    parcialmente recibida o recibida."""
    _check_section(user, section.id)
    if not items:
        raise BusinessError("La recepción debe incluir al menos un producto.")
    reason = header.get("reason")
    if reason is not None and (not reason.is_active or reason.option_list.code != "motivos_ingreso"):
        raise BusinessError("El motivo de ingreso no es válido.")
    order_items, received = {}, []
    if purchase_order is not None:
        if supplier is not None and supplier.pk != purchase_order.supplier_id:
            raise BusinessError("El proveedor de la recepción no coincide con el de la orden de compra.")
        supplier = purchase_order.supplier
        header.setdefault("purchase_order_number", purchase_order.number)
        if not header.get("purchase_order_number"):
            header["purchase_order_number"] = purchase_order.number
        order_items = {oi.product_id: oi for oi in purchase_order.items.all()}
    receipt = Receipt.objects.create(section=section, supplier=supplier, received_by=user,
                                     purchase_order=purchase_order, **header)
    receipt.number = f"ING-{receipt.pk:06d}"
    receipt.save(update_fields=["number"])
    warnings = []
    for item in items:
        product, location, qty = item["product"], item["location"], Decimal(item["quantity"])
        if qty <= 0:
            raise BusinessError("Las cantidades recibidas deben ser mayores que cero.")
        if not product.is_active:
            raise BusinessError(f"El producto {product.name} está inactivo.")
        if location.section_id != section.id:
            raise BusinessError(f"La ubicación {location.code} no pertenece a la sección de la recepción.")
        if not location.is_active:
            raise BusinessError(f"La ubicación {location.code} está inactiva.")
        if product.has_expiry and not item.get("expiry_date"):
            raise BusinessError(f"{product.name}: la fecha de vencimiento es obligatoria.")
        lot, created = Lot.objects.select_for_update().get_or_create(
            product=product, lot_number=item["lot_number"].strip(),
            defaults={
                "expiry_date": item.get("expiry_date"),
                "manufacture_date": item.get("manufacture_date"),
                "serial_number": item.get("serial_number", ""),
                "received_at": receipt.received_at,
                "supplier": supplier,
                "unit_price": item.get("unit_price"),
                "currency": item.get("currency") or product.currency,
                "quality_status": Lot.Quality.QUARANTINE if product.requires_quarantine else Lot.Quality.APPROVED,
                "custom": item.get("custom") or {},
            })
        if created:
            lot.internal_code = f"L{lot.pk:07d}"
            lot.save(update_fields=["internal_code"])
        elif item.get("expiry_date") and lot.expiry_date and item["expiry_date"] != lot.expiry_date:
            raise BusinessError(
                f"El lote {lot.lot_number} ya existe con vencimiento {lot.expiry_date:%d-%m-%Y}. "
                "Corrija la fecha o modifique el lote con el permiso correspondiente.")
        conflict = location.storage_conflict(product)
        if conflict:
            warnings.append(conflict)
        if lot.is_expired:
            warnings.append(f"El lote {lot.lot_number} de {product.name} se recibió vencido "
                            f"({lot.effective_expiry:%d-%m-%Y}); su consumo rutinario quedará bloqueado.")
        order_item = order_items.get(product.pk)
        if purchase_order is not None and order_item is None:
            raise BusinessError(f"{product.name} no forma parte de la orden {purchase_order.number}.")
        if order_item is not None:
            received.append((order_item, qty))
        ri = ReceiptItem.objects.create(
            receipt=receipt, product=product, lot=lot, location=location, quantity=qty, order_item=order_item,
            unit_price=item.get("unit_price"), currency=item.get("currency") or product.currency)
        _apply(lot=lot, location=location, delta=qty, type=StockMovement.Type.IN, user=user, receipt_item=ri,
               notes=f"Recepción {receipt.number}")
    if purchase_order is not None:
        from apps.purchasing.services import apply_receipt

        warnings += apply_receipt(purchase_order, received, user=user, over_justification=over_receipt_justification)
        if over_receipt_justification.strip() and warnings:
            receipt.notes = (receipt.notes + "\n" if receipt.notes else "") + \
                f"Exceso sobre la orden autorizado por {user.username}: {over_receipt_justification.strip()}"
            receipt.save(update_fields=["notes"])
    return receipt, warnings


# --------------------------------------------------------------------------- consumo

def fefo_alternative(lot, user):
    """Busca un lote liberado y vigente del mismo producto que deba consumirse antes (FEFO o FIFO)."""
    strategy = SystemSetting.get("rotation_strategy")
    use_fefo = strategy == "FEFO" and lot.product.has_expiry
    my_key = lot.effective_expiry if use_fefo else lot.received_at
    if my_key is None:
        return None
    qs = (StockBalance.objects.filter(product=lot.product, quantity__gt=0, lot__quality_status=Lot.Quality.APPROVED)
          .exclude(lot=lot).select_related("lot__product", "location", "section"))
    ids = user.section_ids()
    if ids is not None:
        qs = qs.filter(section_id__in=ids)
    best = None
    for bal in qs:
        other = bal.lot
        if other.is_expired:
            continue
        key = other.effective_expiry if use_fefo else other.received_at
        if key is None or key >= my_key:
            continue
        if best is None or key < best[0]:
            best = (key, bal)
    if best is None:
        return None
    key, bal = best
    return {
        "strategy": "FEFO" if use_fefo else "FIFO",
        "product": lot.product.name,
        "scanned_lot": lot.lot_number,
        "scanned_expiry": lot.effective_expiry,
        "recommended_lot": bal.lot.lot_number,
        "recommended_lot_id": bal.lot_id,
        "recommended_expiry": bal.lot.effective_expiry,
        "recommended_location": bal.location.path,
        "recommended_location_id": bal.location_id,
        "recommended_section": bal.section.name,
        "available": str(bal.quantity),
    }


@transaction.atomic
def consume(*, user, lot, location, quantity, reason, notes="", justification="", idempotency_key=None,
            session=None, confirm_fefo=False, confirm_duplicate=False, equipment=None, custom=None):
    existing = _existing_for_key(idempotency_key, user)
    if existing is not None:
        return existing  # reintento de la misma solicitud: no se descuenta dos veces
    quantity = Decimal(quantity)
    if quantity <= 0:
        raise BusinessError("La cantidad a consumir debe ser mayor que cero.")
    _check_section(user, location.section_id)
    if not reason.is_active or reason.option_list.code != "motivos_egreso":
        raise BusinessError("El motivo de egreso no es válido.")
    if equipment is not None and (not equipment.is_active or equipment.option_list.code not in ("equipos", "metodologias")):
        raise BusinessError("El equipo o metodología no es válido.")
    behavior = reason.behavior or {}
    disposal = bool(behavior.get("disposal"))
    lot = Lot.objects.select_related("product").get(pk=lot.pk)

    if disposal:
        if not user.has_code("consumption.dispose"):
            raise Forbidden("No tiene permiso para registrar bajas de inventario.")
    else:
        allowed = {Lot.Quality.APPROVED}
        if behavior.get("allow_unreleased"):
            allowed |= set(Lot.UNRELEASED)
        if lot.quality_status not in allowed:
            raise LotBlocked(f"El lote {lot.lot_number} está «{lot.get_quality_status_display()}» y no puede "
                             "consumirse.", quality_status=lot.quality_status)
        if lot.is_expired:
            raise LotBlocked(f"El lote {lot.lot_number} venció el {lot.effective_expiry:%d-%m-%Y}. Solo puede "
                             "darse de baja con un motivo de vencimiento.", quality_status="expired")
        alt = fefo_alternative(lot, user)
        if alt:
            if not confirm_fefo:
                raise ConfirmationRequired(
                    "Existe un lote que debe consumirse antes.", confirm="fefo", fefo=alt,
                    can_override=user.has_code("consumption.fefo_override"))
            if not user.has_code("consumption.fefo_override"):
                raise Forbidden("No tiene permiso para continuar pese a la advertencia de rotación.")
            if not justification.strip():
                raise BusinessError("Debe indicar una justificación para no utilizar el lote recomendado.")

    window = int(SystemSetting.for_section("duplicate_scan_seconds", location.section_id) or 0)
    if window and not confirm_duplicate:
        since = timezone.now() - datetime.timedelta(seconds=window)
        if StockMovement.objects.filter(user=user, lot=lot, location=location, type=StockMovement.Type.OUT,
                                        created_at__gte=since).exists():
            raise ConfirmationRequired(
                f"Este reactivo ya se descontó hace menos de {window} segundos. ¿Desea descontarlo nuevamente?",
                confirm="duplicate")
    try:
        with transaction.atomic():
            return _apply(lot=lot, location=location, delta=-quantity, type=StockMovement.Type.OUT, user=user,
                          reason=reason, notes=notes, justification=justification,
                          idempotency_key=idempotency_key, session=session, equipment=equipment, custom=custom)
    except IntegrityError:
        # Dos solicitudes simultáneas con la misma clave de idempotencia.
        existing = _existing_for_key(idempotency_key, user)
        if existing is None:
            raise
        return existing


@transaction.atomic
def reverse_movement(*, movement, user, justification):
    """Corrige un movimiento mediante otro compensatorio; el original nunca se altera."""
    if not justification.strip():
        raise BusinessError("Debe indicar el motivo de la reversión.")
    movement = StockMovement.objects.select_for_update().select_related("lot__product", "location__section").get(
        pk=movement.pk)
    _check_section(user, movement.section_id)
    if movement.type == StockMovement.Type.REVERSAL:
        raise BusinessError("Una reversión no puede revertirse. Registre un nuevo movimiento.")
    if movement.type not in (StockMovement.Type.IN, StockMovement.Type.OUT):
        raise BusinessError("Las transferencias y los ajustes no se revierten desde aquí: registre una nueva "
                            "transferencia o un nuevo conteo.")
    if hasattr(movement, "opened_reagent"):
        raise BusinessError("Este egreso corresponde a la apertura de un reactivo y no puede revertirse.")
    if StockMovement.objects.filter(reverses=movement).exists():
        raise BusinessError("Este movimiento ya fue revertido.")
    rev = _apply(lot=movement.lot, location=movement.location, delta=-movement.quantity,
                 type=StockMovement.Type.REVERSAL, user=user, reverses=movement, justification=justification,
                 reason=movement.reason, notes=f"Reversión del movimiento {movement.uid}",
                 equipment=movement.equipment)
    # 1.5.0: revertir un ingreso asociado a una orden de compra descuenta lo recibido de la orden y recalcula la
    # orden y sus solicitudes (una solicitud finalizada automáticamente se reabre si queda algo pendiente).
    ri = movement.receipt_item
    if movement.type == StockMovement.Type.IN and ri is not None and ri.order_item_id:
        from apps.purchasing.services import revert_receipt

        revert_receipt(ri.order_item.order, [(ri.order_item, movement.quantity)], user=user)
    return rev


@transaction.atomic
def annul_receipt(*, receipt, user, justification, request=None):
    """Anula una recepción confirmada completa: un movimiento compensatorio por cada ítem (el original nunca se
    altera), descuenta lo recibido de la orden de compra y recalcula la orden y las solicitudes relacionadas.
    Falla —sin cambiar nada— si parte del stock ingresado ya se consumió o transfirió."""
    if not user.has_code("receipts.annul"):
        raise Forbidden("No tiene permiso para anular recepciones.")
    if not justification.strip():
        raise BusinessError("Indique el motivo de la anulación.")
    receipt = Receipt.objects.select_for_update().get(pk=receipt.pk)
    _check_section(user, receipt.section_id)
    if receipt.annulled_at:
        raise BusinessError(f"La recepción {receipt.number} ya fue anulada.")
    received = []
    for ri in receipt.items.select_related("lot__product", "location__section", "order_item__order"):
        for mv in ri.movements.filter(type=StockMovement.Type.IN):
            if StockMovement.objects.filter(reverses=mv).exists():
                continue
            try:
                _apply(lot=mv.lot, location=mv.location, delta=-mv.quantity, type=StockMovement.Type.REVERSAL,
                       user=user, reverses=mv, justification=justification,
                       notes=f"Anulación de la recepción {receipt.number}")
            except InsufficientStock:
                raise BusinessError(f"No se puede anular {receipt.number}: parte del lote {mv.lot.lot_number} de "
                                    f"{mv.lot.product.name} en {mv.location.code} ya se consumió o transfirió. "
                                    "Revierta primero esos movimientos o registre un ajuste.")
            if ri.order_item_id:
                received.append((ri.order_item, mv.quantity))
    receipt.annulled_at, receipt.annulled_by, receipt.annul_reason = timezone.now(), user, justification.strip()
    receipt.save(update_fields=["annulled_at", "annulled_by", "annul_reason"])
    if receipt.purchase_order_id and received:
        from apps.purchasing.services import revert_receipt

        revert_receipt(receipt.purchase_order, received, user=user)
    audit("receipt_annulled", user=user, request=request, obj=receipt, entity="receipt",
          detail=justification.strip())
    return receipt


# --------------------------------------------------------------------------- lotes

@transaction.atomic
def set_quality_status(*, lot, status, user, notes="", request=None):
    lot = Lot.objects.select_for_update().get(pk=lot.pk)
    if status not in Lot.TRANSITIONS.get(lot.quality_status, []):
        raise BusinessError(
            f"No se permite cambiar un lote de «{lot.get_quality_status_display()}» a "
            f"«{Lot.Quality(status).label}».")
    previous = lot.quality_status
    lot.quality_status = status
    lot.save(update_fields=["quality_status"])
    audit("lot_status_change", user=user, request=request, obj=lot,
          changes={"quality_status": [previous, status]}, detail=notes)
    return lot


# --------------------------------------------------------------------------- escaneo

def resolve_scan(code, user):
    """Identifica producto/lote a partir de un código leído y devuelve las existencias candidatas."""
    from apps.catalog.models import Product

    code = (code or "").strip()
    if not code:
        raise BusinessError("Código vacío.")
    balances = StockBalance.objects.filter(quantity__gt=0).select_related("lot__product__unit", "location", "section")
    ids = user.section_ids()
    if ids is not None:
        balances = balances.filter(section_id__in=ids)
    product = lot = None
    parsed = gs1.parse(code)
    lot = Lot.objects.select_related("product").filter(internal_code__iexact=code).first()
    if lot is None and parsed.get("gtin"):
        gtin = parsed["gtin"]
        product = Product.objects.filter(
            manufacturer_barcode__in={gtin, gtin.lstrip("0"), gtin[1:]}).first()
        if product and parsed.get("lot"):
            lot = Lot.objects.select_related("product").filter(product=product, lot_number=parsed["lot"]).first()
    if lot is None and product is None:
        product = (Product.objects.filter(internal_barcode=code).first()
                   or Product.objects.filter(manufacturer_barcode=code).first()
                   or Product.objects.filter(internal_code__iexact=code).first())
    if lot is not None:
        product = lot.product
        balances = balances.filter(lot=lot)
    elif product is not None:
        balances = balances.filter(product=product)
    else:
        raise BusinessError("Código no reconocido. Verifique que el producto o lote esté registrado.",
                            gs1={k: str(v) for k, v in parsed.items()})
    candidates = sorted(balances, key=lambda b: (b.lot.effective_expiry or datetime.date.max, b.lot.received_at, b.pk))
    return {"product": product, "lot": lot, "candidates": candidates,
            "gs1": {k: str(v) for k, v in parsed.items()}}


def get_or_open_session(user):
    session = ConsumptionSession.objects.filter(user=user, closed_at__isnull=True).first()
    return session or ConsumptionSession.objects.create(user=user, section=user.default_section)
