"""Operación avanzada: transferencias, inventario físico y reactivos abiertos.

Todas las variaciones de existencias usan `services._apply`, el único punto que modifica saldos.
"""
import datetime
from decimal import Decimal

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.core.audit import audit
from apps.core.exceptions import BusinessError

from . import services
from .models import (Location, Lot, OpenedReagent, QualityEvaluation, OpenedReagentUsage, PhysicalInventory, PhysicalInventoryItem,
                     StockBalance, StockMovement, Transfer, TransferItem)
from apps.organization import rules as R

from .services import Forbidden, _apply, _check_section

# --------------------------------------------------------------------------- transferencias


def _lock_transfer(transfer, expected):
    transfer = Transfer.objects.select_for_update().get(pk=transfer.pk)
    if transfer.status not in expected:
        raise BusinessError(f"La transferencia está «{transfer.get_status_display()}»; la acción no corresponde.")
    return transfer


@transaction.atomic
def request_transfer(*, user, origin_section, dest_section, items, notes=""):
    """Crea la solicitud. No mueve existencias: el stock sale del origen al despachar."""
    if not (user.can_access_section(origin_section.id) or user.can_access_section(dest_section.id)):
        raise Forbidden("Debe tener acceso a la sección de origen o a la de destino.")
    if not items:
        raise BusinessError("La transferencia debe incluir al menos un ítem.")
    transfer = Transfer.objects.create(origin_section=origin_section, dest_section=dest_section, notes=notes,
                                       requested_by=user)
    transfer.number = f"TRF-{transfer.pk:06d}"
    transfer.save(update_fields=["number"])
    seen = set()
    for item in items:
        lot, origin, dest, qty = item["lot"], item["origin_location"], item.get("dest_location"), Decimal(item["quantity"])
        if qty <= 0:
            raise BusinessError("Las cantidades deben ser mayores que cero.")
        # 1.7.0: una transferencia entre secciones mueve stock RESERVADO a la sección de origen. El stock compartido
        # no se transfiere entre secciones (ya lo usan todas las autorizadas): se traslada físicamente.
        origin_bal = StockBalance.objects.filter(lot=lot, location=origin).first()
        if (origin_bal.section_id if origin_bal else services.default_reservation(origin)) != origin_section.id:
            raise BusinessError(f"La ubicación {origin.code} no pertenece a la sección de origen."
                                if origin.storage_unit_id is None else
                                f"Las existencias del lote {lot.lot_number} en {origin.code} no están reservadas a la "
                                "sección de origen. El stock compartido se traslada desde Inventario → Trasladar.")
        if dest is not None and not R.location_rules(dest).allows_section(dest_section.id):
            raise BusinessError(f"La ubicación {dest.code} no pertenece a la sección de destino.")
        if dest is not None and dest.pk == origin.pk:
            raise BusinessError("La ubicación de destino debe ser distinta de la de origen.")
        if (lot.pk, origin.pk) in seen:
            raise BusinessError(f"El lote {lot.lot_number} está repetido en la solicitud.")
        seen.add((lot.pk, origin.pk))
        available = StockBalance.objects.filter(lot=lot, location=origin).values_list("quantity", flat=True).first() or 0
        if qty > available:
            raise services.InsufficientStock(
                f"Lote {lot.lot_number}: disponible {available.normalize() if available else 0:f} en {origin.code}.",
                available=str(available))
        TransferItem.objects.create(transfer=transfer, product=lot.product, lot=lot, origin_location=origin,
                                    dest_location=dest, quantity=qty)
    return transfer


@transaction.atomic
def approve_transfer(*, transfer, user):
    transfer = _lock_transfer(transfer, [Transfer.Status.REQUESTED])
    _check_section(user, transfer.origin_section_id)
    transfer.status, transfer.approved_by, transfer.approved_at = Transfer.Status.APPROVED, user, timezone.now()
    transfer.save()
    return transfer


@transaction.atomic
def close_transfer(*, transfer, user, status, notes=""):
    """Rechaza (sección de origen) o cancela (solicitante) una transferencia que aún no se despacha."""
    transfer = _lock_transfer(transfer, [Transfer.Status.REQUESTED, Transfer.Status.APPROVED])
    if status == Transfer.Status.REJECTED:
        _check_section(user, transfer.origin_section_id)
        if not notes.strip():
            raise BusinessError("Debe indicar el motivo del rechazo.")
    elif status == Transfer.Status.CANCELLED:
        if transfer.requested_by_id != user.id and not user.has_code("transfers.approve"):
            raise Forbidden("Solo el solicitante o un aprobador puede cancelar la transferencia.")
    else:
        raise BusinessError("Estado no válido.")
    transfer.status, transfer.resolution_notes, transfer.closed_at = status, notes, timezone.now()
    transfer.save()
    return transfer


@transaction.atomic
def dispatch_transfer(*, transfer, user):
    """Descuenta el stock del origen. Desde aquí las unidades están «en tránsito»: no figuran en ninguna
    ubicación hasta la recepción, por lo que nunca se duplican."""
    transfer = _lock_transfer(transfer, [Transfer.Status.APPROVED])
    _check_section(user, transfer.origin_section_id)
    for item in transfer.items.select_related("lot__product", "origin_location__section"):
        _apply(lot=item.lot, location=item.origin_location, delta=-item.quantity,
               type=StockMovement.Type.TRANSFER_OUT, user=user, transfer_item=item, authorized_by=transfer.approved_by,
               reason_label="Transferencia", notes=f"{transfer.number} → {transfer.dest_section.name}")
    transfer.status, transfer.dispatched_by, transfer.dispatched_at = Transfer.Status.IN_TRANSIT, user, timezone.now()
    transfer.save()
    return transfer


@transaction.atomic
def receive_transfer(*, transfer, user, destinations=None):
    """Ingresa el stock en destino. `destinations`: {id de ítem: ubicación} para los ítems sin destino."""
    transfer = _lock_transfer(transfer, [Transfer.Status.IN_TRANSIT])
    _check_section(user, transfer.dest_section_id)
    destinations = destinations or {}
    for item in transfer.items.select_related("lot__product"):
        dest = destinations.get(item.pk) or item.dest_location
        if dest is None:
            raise BusinessError(f"Indique la ubicación de destino del lote {item.lot.lot_number}.")
        if not R.location_rules(dest).allows_section(transfer.dest_section_id) or not dest.is_active:
            raise BusinessError(f"La ubicación {dest.code} no es válida para la sección de destino.")
        existing = StockBalance.objects.filter(lot=item.lot, location=dest, quantity__gt=0).first()
        if existing is not None and existing.section_id != transfer.dest_section_id:
            raise BusinessError(f"En {dest.code} ya hay existencias del lote {item.lot.lot_number} con otra reserva de "
                                "sección. Elija otra ubicación de destino.")
        if dest.pk == item.origin_location_id:
            raise BusinessError("La ubicación de destino debe ser distinta de la de origen.")
        if item.dest_location_id != dest.pk:
            item.dest_location = dest
            item.save(update_fields=["dest_location"])
        _apply(lot=item.lot, location=dest, delta=item.quantity, type=StockMovement.Type.TRANSFER_IN, user=user,
               transfer_item=item, reason_label="Transferencia",
               notes=f"{transfer.number} ← {transfer.origin_section.name}", reserve=transfer.dest_section_id)
    transfer.status, transfer.received_by, transfer.received_at = Transfer.Status.RECEIVED, user, timezone.now()
    transfer.closed_at = transfer.received_at
    transfer.save()
    return transfer


@transaction.atomic
def return_transfer(*, transfer, user, notes):
    """Devuelve al origen una transferencia en tránsito (rechazo en destino, error de envío, cadena de frío
    interrumpida…). El stock vuelve a las ubicaciones de origen con un movimiento trazable."""
    if not (notes or "").strip():
        raise BusinessError("Indique el motivo de la devolución.")
    transfer = _lock_transfer(transfer, [Transfer.Status.IN_TRANSIT])
    allowed = user.section_ids()
    if allowed is not None and transfer.origin_section_id not in allowed and transfer.dest_section_id not in allowed:
        raise Forbidden("No tiene acceso a las secciones de esta transferencia.")
    for item in transfer.items.select_related("lot__product", "origin_location"):
        _apply(lot=item.lot, location=item.origin_location, delta=item.quantity, type=StockMovement.Type.TRANSFER_IN,
               user=user, transfer_item=item, reason_label="Devolución de transferencia",
               notes=f"{transfer.number} devuelta: {notes.strip()}")
    transfer.status, transfer.resolution_notes = Transfer.Status.RETURNED, notes.strip()
    transfer.received_by, transfer.closed_at = user, timezone.now()
    transfer.save()
    return transfer


# --------------------------------------------------------------------------- inventario físico


@transaction.atomic
def start_inventory(*, user, section=None, location=None, category=None, blind=True, notes="", scope=None,
                    product=None, lot=None, equipment=None):
    """Crea el inventario y fotografía el stock teórico del alcance elegido (1.5.0: general, sección, categoría,
    ubicación, equipo, producto o lote). El conteo nunca mueve stock: los ajustes se generan solo al aprobar."""
    S = PhysicalInventory.Scope
    if scope is None:
        scope = S.LOCATION if location else S.CATEGORY if category else S.SECTION
    if scope == S.GENERAL:
        if user.section_ids() is not None:
            raise Forbidden("El inventario general requiere acceso a todas las secciones.")
        section = None
    else:
        if section is None and location is not None:
            section = location.section if location.storage_unit_id is None else None
        if section is None and lot is None and product is None and location is None:
            raise BusinessError("Seleccione la sección del inventario.")
        if section is not None:
            _check_section(user, section.id)
        elif location is not None and not R.location_rules(location).usable_by_user(user):
            raise Forbidden("No tiene acceso a esta ubicación.")
    if location is not None and section is not None and not R.location_rules(location).allows_section(section.id):
        raise BusinessError("La ubicación no pertenece a la sección.")
    required = {S.CATEGORY: category, S.LOCATION: location, S.EQUIPMENT: equipment, S.PRODUCT: product, S.LOT: lot}
    if scope in required and required[scope] is None:
        raise BusinessError(f"Indique {PhysicalInventory.Scope(scope).label.lower()} para esta modalidad.")
    if lot is not None:
        product = lot.product
    balances = StockBalance.objects.filter(quantity__gt=0).select_related("lot")
    ids = user.section_ids()
    if section is not None:
        balances = balances.filter(R.section_stock_q(section.id))
    elif ids is not None:
        balances = balances.filter(R.stock_scope_q(user))
    if location is not None:
        balances = balances.filter(location=location)
    if category is not None:
        balances = balances.filter(product__category=category)
    if equipment is not None:
        balances = balances.filter(product__equipment=equipment)
    if product is not None:
        balances = balances.filter(product=product)
    if lot is not None:
        balances = balances.filter(lot=lot)
    inv = PhysicalInventory.objects.create(section=section, scope=scope, location=location, category=category,
                                           product=product, lot=lot, equipment=equipment, blind=blind,
                                           notes=notes, created_by=user)
    inv.number = f"INV-{inv.pk:06d}"
    inv.save(update_fields=["number"])
    PhysicalInventoryItem.objects.bulk_create([
        PhysicalInventoryItem(inventory=inv, product_id=b.product_id, lot_id=b.lot_id, location_id=b.location_id,
                              expected_quantity=b.quantity) for b in balances.distinct()])
    return inv


def _lock_inventory(inventory, expected):
    inventory = PhysicalInventory.objects.select_for_update().get(pk=inventory.pk)
    if inventory.status not in expected:
        raise BusinessError(f"El inventario está «{inventory.get_status_display()}»; la acción no corresponde.")
    return inventory


def _check_inventory_access(user, inventory, location=None):
    if inventory.section_id:
        _check_section(user, inventory.section_id)
    elif user.section_ids() is not None and inventory.scope == PhysicalInventory.Scope.GENERAL:
        raise Forbidden("El inventario general requiere acceso a todas las secciones.")
    if location is not None:
        rules = R.location_rules(location)
        if not rules.usable_by_user(user):
            raise Forbidden("No tiene acceso a la sección indicada.")
        if inventory.section_id and not rules.allows_section(inventory.section_id):
            raise BusinessError("La ubicación no pertenece a la sección del inventario.")


@transaction.atomic
def add_inventory_item(*, inventory, user, lot=None, location, product=None, lot_number="", expiry_date=None,
                       notes=""):
    """Registra un producto encontrado físicamente que no figuraba en el stock teórico: un lote existente en esa
    ubicación o un lote aún no registrado (se crea solo si se aprueba el ajuste)."""
    inventory = _lock_inventory(inventory, [PhysicalInventory.Status.IN_PROGRESS])
    _check_inventory_access(user, inventory, location)
    if lot is None:
        lot_number = (lot_number or "").strip()
        if product is None or not lot_number:
            raise BusinessError("Indique el producto y el número de lote encontrado.")
        lot = Lot.objects.filter(product=product, lot_number=lot_number).first()
    if lot is not None:
        if inventory.items.filter(lot=lot, location=location).exists():
            raise BusinessError("Ese lote y ubicación ya forman parte del conteo.")
        expected = StockBalance.objects.filter(lot=lot, location=location).values_list("quantity", flat=True).first() or 0
        return PhysicalInventoryItem.objects.create(inventory=inventory, product=lot.product, lot=lot, location=location,
                                                    expected_quantity=expected, is_unexpected=True, notes=notes)
    if inventory.items.filter(lot__isnull=True, product=product, new_lot_number=lot_number, location=location).exists():
        raise BusinessError("Ese lote encontrado ya forma parte del conteo.")
    if product.has_expiry and not expiry_date:
        raise BusinessError("Indique la fecha de vencimiento del lote encontrado.")
    return PhysicalInventoryItem.objects.create(inventory=inventory, product=product, lot=None, location=location,
                                                new_lot_number=lot_number, new_expiry_date=expiry_date,
                                                expected_quantity=0, is_unexpected=True, notes=notes)


@transaction.atomic
def record_count(*, item, user, quantity=None, recount=None, justification=None, notes=None):
    """Corrección manual del conteo. quantity=0 registra un CERO CONFIRMADO (distinto de «no contado»)."""
    inventory = _lock_inventory(item.inventory, [PhysicalInventory.Status.IN_PROGRESS])
    _check_inventory_access(user, inventory)
    item = PhysicalInventoryItem.objects.select_for_update().get(pk=item.pk)
    for value in (quantity, recount):
        if value is not None and Decimal(value) < 0:
            raise BusinessError("La cantidad contada no puede ser negativa.")
    if quantity is not None:
        item.counted_quantity, item.counted_by, item.counted_at = Decimal(quantity), user, timezone.now()
    if recount is not None:
        if item.counted_quantity is None:
            raise BusinessError("Registre el primer conteo antes del segundo.")
        item.recount_quantity, item.recounted_by, item.counted_at = Decimal(recount), user, timezone.now()
    if justification is not None:
        item.justification = justification
    if notes is not None:
        item.notes = notes
    item.save()
    return item


# ---- escaneo (1.5.0) ---------------------------------------------------------------------------------------


def _scan_payload(status, inventory, item=None, scan=None, message="", **extra):
    return {"status": status, "inventory": inventory, "item": item, "scan": scan, "message": message, **extra}


@transaction.atomic
def scan_count(*, inventory, user, code, client_id="", item_id=None, product_id=None, location_id=None):
    """Suma una unidad (o la equivalencia de la presentación) al conteo físico. Reutiliza el motor de recepción.

    status: counted | replay | unknown | choose_product | choose_item | unexpected
    - Sin lote en el código y varios lotes posibles: se pide elegir (choose_item). Nunca se asigna un lote
      por su fecha de vencimiento.
    - Producto o lote fuera del alcance: unexpected (se ofrece registrarlo como encontrado)."""
    from apps.catalog.models import to_base_quantity
    from apps.receiving.services import analyze

    from .models import CountScan

    inventory = _lock_inventory(inventory, [PhysicalInventory.Status.IN_PROGRESS])
    _check_inventory_access(user, inventory)
    code = (code or "").strip("\r\n")
    if not code.strip() and not item_id:
        raise BusinessError("Código vacío.")
    if client_id:
        prev = inventory.scans.filter(client_id=client_id).select_related("item").first()
        if prev is not None:
            return _scan_payload("replay", inventory, prev.item, prev, "Lectura ya registrada (reintento).")
    seq = (inventory.scans.order_by("-seq").values_list("seq", flat=True).first() or 0) + 1
    base = {"inventory": inventory, "seq": seq, "client_id": client_id[:64], "raw_code": code, "user": user}
    result = analyze(code) if code.strip() else {"_products": [], "_product_code": None, "data": {}}
    data = result.get("data") or {}
    products = result["_products"]
    if product_id:
        from apps.catalog.models import Product

        products = [p for p in products if p.pk == int(product_id)] or list(Product.objects.filter(pk=product_id))
    item = inventory.items.select_related("product", "lot", "location").filter(pk=item_id).first() if item_id else None
    if item is not None:
        products = [item.product]
    lot_number = (data.get("lot") or "").strip()
    expiry = data.get("expiry_date")
    if not products:
        sc = CountScan.objects.create(status=CountScan.Status.UNKNOWN, message="Código no reconocido.", **base)
        return _scan_payload("unknown", inventory, None, sc, "Código no reconocido: no corresponde a ningún producto "
                                                             "registrado. Revise el código o regístrelo en el catálogo.")
    if len(products) > 1:
        sc = CountScan.objects.create(status=CountScan.Status.UNRESOLVED, message="Código de varios productos.", **base)
        return _scan_payload("choose_product", inventory, None, sc, "El código está asociado a más de un producto: "
                                                                   "elija el correcto.",
                             products=[{"id": p.pk, "name": p.name, "internal_code": p.internal_code} for p in products])
    product = products[0]
    pcode = result.get("_product_code")
    unit = pcode.unit if pcode is not None and pcode.product_id == product.pk else None
    qty, _ = to_base_quantity(product, unit, Decimal(1))
    base.update(product=product, lot_number=lot_number[:80], expiry_date=expiry or None,
                serial_number=(data.get("serial") or "")[:80], quantity=qty)
    if item is None:
        candidates = inventory.items.select_related("lot", "location").filter(product=product)
        if lot_number:
            candidates = candidates.filter(Q(lot__lot_number=lot_number) | Q(new_lot_number=lot_number))
        if location_id:
            candidates = candidates.filter(location_id=location_id)
        candidates = list(candidates)
        if not candidates:
            sc = CountScan.objects.create(status=CountScan.Status.UNRESOLVED, message="Fuera del stock registrado.", **base)
            lot = Lot.objects.filter(product=product, lot_number=lot_number).first() if lot_number else None
            return _scan_payload("unexpected", inventory, None, sc,
                                 f"{product.name}" + (f" lote {lot_number}" if lot_number else "") + " no figura en el "
                                 "stock registrado de este inventario. Puede registrarlo como producto encontrado.",
                                 product={"id": product.pk, "name": product.name, "has_expiry": product.has_expiry},
                                 lot_number=lot_number, expiry_date=expiry, existing_lot=lot.pk if lot else None)
        if len(candidates) > 1:
            sc = CountScan.objects.create(status=CountScan.Status.UNRESOLVED,
                                          message="Requiere elegir lote o ubicación.", **base)
            hide = inventory.blind and not user.has_code("counts.approve")
            return _scan_payload("choose_item", inventory, None, sc,
                                 ("El código no identifica el lote y hay varios lotes posibles: elija el lote."
                                  if not lot_number else "El lote está en varias ubicaciones: elija la ubicación."),
                                 choices=[{"item": c.pk, "lot": c.lot_label, "location": c.location.code,
                                           "expiry_date": c.lot.expiry_date if c.lot_id else c.new_expiry_date,
                                           **({} if hide else {"expected": c.expected_quantity})} for c in candidates])
        item = candidates[0]
    if lot_number and item.lot_label and lot_number != item.lot_label:
        raise BusinessError(f"El código corresponde al lote {lot_number} y la fila elegida es del lote {item.lot_label}.")
    item = PhysicalInventoryItem.objects.select_for_update(of=("self",)).select_related("product", "lot", "location").get(
        pk=item.pk)
    item.counted_quantity = (item.counted_quantity or Decimal(0)) + qty
    item.counted_by, item.counted_at = user, timezone.now()
    item.save(update_fields=["counted_quantity", "counted_by", "counted_at"])
    sc = CountScan.objects.create(item=item, status=CountScan.Status.COUNTED, **base)
    return _scan_payload("counted", inventory, item, sc, f"{product.name} · lote {item.lot_label} · "
                                                         f"{item.location.code}: contado {item.counted_quantity.normalize():f}")


def _revert_scan(sc, user, status):
    item = PhysicalInventoryItem.objects.select_for_update().get(pk=sc.item_id) if sc.item_id else None
    if item is not None and item.counted_quantity is not None:
        item.counted_quantity = max(item.counted_quantity - sc.quantity, Decimal(0))
        # Si ya no quedan lecturas ni correcciones, el ítem vuelve a «no contado» (no a cero confirmado).
        if item.counted_quantity == 0 and not item.scans.filter(status="counted").exclude(pk=sc.pk).exists() \
                and item.counted_by_id == sc.user_id and item.recount_quantity is None:
            item.counted_quantity = None
        item.save(update_fields=["counted_quantity"])
    sc.status, sc.changed_by, sc.changed_at = status, user, timezone.now()
    sc.save(update_fields=["status", "changed_by", "changed_at"])
    return item


@transaction.atomic
def undo_last_scan(*, inventory, user):
    inventory = _lock_inventory(inventory, [PhysicalInventory.Status.IN_PROGRESS])
    _check_inventory_access(user, inventory)
    sc = inventory.scans.select_for_update().filter(status="counted", user=user).order_by("-seq").first()
    if sc is None:
        raise BusinessError("No hay escaneos suyos para deshacer.")
    return sc, _revert_scan(sc, user, "undone")


@transaction.atomic
def delete_scan(*, inventory, user, scan_id):
    inventory = _lock_inventory(inventory, [PhysicalInventory.Status.IN_PROGRESS])
    _check_inventory_access(user, inventory)
    sc = inventory.scans.select_for_update().filter(pk=scan_id, status="counted").first()
    if sc is None:
        raise BusinessError("Escaneo no encontrado o ya revertido.")
    return sc, _revert_scan(sc, user, "deleted")


@transaction.atomic
def delete_item(*, inventory, user, item_id):
    """Elimina un registro incorrecto: solo productos agregados como encontrados (los del stock registrado se
    corrigen con su cantidad, para no perder la diferencia)."""
    inventory = _lock_inventory(inventory, [PhysicalInventory.Status.IN_PROGRESS])
    _check_inventory_access(user, inventory)
    item = inventory.items.filter(pk=item_id).first()
    if item is None:
        raise BusinessError("Ítem no encontrado.")
    if not item.is_unexpected:
        raise BusinessError("Solo se eliminan productos registrados como encontrados. Corrija la cantidad.")
    for sc in item.scans.filter(status="counted"):
        sc.status, sc.changed_by, sc.changed_at = "deleted", user, timezone.now()
        sc.save(update_fields=["status", "changed_by", "changed_at"])
    item.scans.update(item=None)
    item.delete()


def movements_during(item, until=None):
    """Variación neta del lote en la ubicación desde que se fotografió el stock hasta `until` (por omisión, el
    último conteo del ítem), sin contar los ajustes de este mismo inventario."""
    if item.lot_id is None:
        return Decimal(0)
    qs = StockMovement.objects.filter(lot_id=item.lot_id, location_id=item.location_id,
                                      created_at__gt=item.inventory.created_at)
    if until is not None:
        qs = qs.filter(created_at__lte=until)
    qs = qs.exclude(inventory_item__inventory=item.inventory)
    return sum((m.quantity for m in qs.only("quantity")), Decimal(0))


def item_status(item, theoretical=None):
    final = item.final_quantity
    if final is None:
        return "not_counted", "No contado"
    theo = item.expected_quantity if theoretical is None else theoretical
    if final == 0 and theo == 0:
        return "zero", "Cero confirmado"
    diff = final - theo
    if diff == 0:
        return "ok", "Conforme"
    return ("short", "Faltante") if diff < 0 else ("over", "Sobrante")


def summary(inventory):
    """Comparación de existencias con control de movimientos simultáneos.

    teórico al contar = stock al iniciar + movimientos del lote/ubicación entre el inicio y el último conteo del ítem.
    diferencia = contado − teórico al contar. Así un consumo o ingreso registrado mientras se contaba no se
    confunde con un faltante o sobrante. Los movimientos posteriores al conteo se conservan."""
    rows = []
    for it in inventory.items.select_related("product", "lot", "location"):
        moved_before = movements_during(it, it.counted_at) if it.counted_at else Decimal(0)
        moved_total = movements_during(it)
        theo = it.expected_quantity + moved_before
        status, label = item_status(it, theo)
        final = it.final_quantity
        rows.append({"item": it.pk, "product": it.product.name, "product_code": it.product.internal_code,
                     "lot": it.lot_label, "location": it.location.code, "expected": it.expected_quantity,
                     "moved_during_count": moved_total, "moved_before_count": moved_before,
                     "theoretical": theo, "counted": final,
                     "difference": None if final is None else final - theo, "status": status, "status_label": label,
                     "justification": it.justification, "is_unexpected": it.is_unexpected,
                     "decision": it.decision, "adjustment": it.adjustment_quantity})
    return rows


@transaction.atomic
def submit_inventory(*, inventory, user, uncounted="error"):
    """Finaliza el conteo. `uncounted`: error (exige contar todo) | zero (confirma cero lo no contado) |
    exclude (lo no contado queda «No contado» y no genera ajuste)."""
    inventory = _lock_inventory(inventory, [PhysicalInventory.Status.IN_PROGRESS])
    _check_inventory_access(user, inventory)
    items = list(inventory.items.select_related("lot", "location"))
    if not items:
        raise BusinessError("El inventario no tiene ítems.")
    pending = [i for i in items if i.counted_quantity is None]
    if pending:
        if uncounted == "zero":
            for i in pending:
                i.counted_quantity, i.counted_by, i.counted_at = Decimal(0), user, timezone.now()
                i.save(update_fields=["counted_quantity", "counted_by", "counted_at"])
        elif uncounted == "exclude":
            for i in pending:
                i.decision, i.decision_by = PhysicalInventoryItem.Decision.EXCLUDED, user
                i.save(update_fields=["decision", "decision_by"])
        else:
            raise BusinessError(f"Faltan {len(pending)} ítem(s) por contar. Cuéntelos, confírmelos en cero o "
                                "exclúyalos del ajuste.")
    rows = {r["item"]: r for r in summary(inventory)}
    unjustified = [i for i in items if rows[i.pk]["difference"] not in (None, 0) and not i.justification.strip()
                   and i.decision != PhysicalInventoryItem.Decision.EXCLUDED]
    if unjustified:
        raise BusinessError(f"{len(unjustified)} diferencia(s) no tienen justificación.")
    inventory.status, inventory.submitted_at = PhysicalInventory.Status.PENDING_APPROVAL, timezone.now()
    inventory.save()
    return inventory


@transaction.atomic
def reopen_inventory(*, inventory, user):
    inventory = _lock_inventory(inventory, [PhysicalInventory.Status.PENDING_APPROVAL])
    _check_inventory_access(user, inventory)
    inventory.items.filter(decision=PhysicalInventoryItem.Decision.EXCLUDED).update(decision="", decision_by=None)
    inventory.status = PhysicalInventory.Status.IN_PROGRESS
    inventory.save(update_fields=["status"])
    return inventory


@transaction.atomic
def cancel_inventory(*, inventory, user):
    inventory = _lock_inventory(inventory, [PhysicalInventory.Status.IN_PROGRESS,
                                            PhysicalInventory.Status.PENDING_APPROVAL])
    _check_inventory_access(user, inventory)
    inventory.status, inventory.closed_at = PhysicalInventory.Status.CANCELLED, timezone.now()
    inventory.save()
    return inventory


@transaction.atomic
def approve_inventory(*, inventory, user, decisions=None):
    """Genera un movimiento de ajuste por cada diferencia aprobada.

    El ajuste es (contado − teórico al momento del conteo) y se aplica sobre el saldo actual: los consumos o
    ingresos registrados durante el conteo se conservan y no producen diferencias artificiales.
    `decisions`: {id de ítem: {"decision": "approved"|"rejected", "notes": "…"}}; por omisión se aprueban todas."""
    inventory = _lock_inventory(inventory, [PhysicalInventory.Status.PENDING_APPROVAL])
    _check_inventory_access(user, inventory)
    decisions = {str(k): v for k, v in (decisions or {}).items()}
    rows = {r["item"]: r for r in summary(inventory)}
    adjusted = 0
    for item in inventory.items.select_for_update(of=("self",)).select_related("lot__product", "location__section",
                                                                               "product"):
        row = rows[item.pk]
        diff = row["difference"]
        item.theoretical_at_count = row["theoretical"]
        if item.decision == PhysicalInventoryItem.Decision.EXCLUDED or diff is None:
            item.save(update_fields=["theoretical_at_count"])
            continue
        d = decisions.get(str(item.pk)) or {}
        choice = d.get("decision") or "approved"
        if choice not in ("approved", "rejected"):
            raise BusinessError("Decisión no válida.")
        item.decision, item.decision_by, item.decision_notes = choice, user, str(d.get("notes") or "")
        if choice == "rejected" and not item.decision_notes.strip() and diff:
            raise BusinessError(f"Indique por qué se rechaza el ajuste de {item.product.name} lote {item.lot_label}.")
        if choice == "approved" and diff:
            lot = item.lot
            if lot is None:  # lote encontrado que no existía: se registra ahora
                lot, created = Lot.objects.get_or_create(
                    product=item.product, lot_number=item.new_lot_number,
                    defaults={"expiry_date": item.new_expiry_date, "received_at": timezone.localdate(),
                              "currency": item.product.currency,
                              "quality_status": Lot.Quality.QUARANTINE if item.product.requires_quarantine
                              else Lot.Quality.APPROVED})
                if created:
                    lot.internal_code = f"L{lot.pk:07d}"
                    lot.save(update_fields=["internal_code"])
                item.lot = lot
            try:
                _apply(lot=lot, location=item.location, delta=diff, type=StockMovement.Type.ADJUSTMENT, user=user,
                       authorized_by=user, inventory_item=item, reason_label="Ajuste por inventario físico",
                       justification=item.justification, notes=inventory.number)
            except services.InsufficientStock:
                raise BusinessError(
                    f"No es posible ajustar el lote {item.lot_label} en {item.location.code}: hubo egresos después "
                    "del conteo y el saldo quedaría negativo. Reabra el inventario y vuelva a contar ese ítem.")
            item.adjustment_quantity = diff
            adjusted += 1
        item.save()
        audit("inventory_item_decision", user=user, obj=inventory, entity="physicalinventory",
              changes={"item": f"{item.product.name} · {item.lot_label} · {item.location.code}",
                       "decision": choice, "diferencia": str(diff)}, detail=item.decision_notes)
    inventory.status, inventory.approved_by, inventory.closed_at = PhysicalInventory.Status.APPROVED, user, timezone.now()
    inventory.save()
    return inventory, adjusted


def export_rows(inventory, show_expected=True):
    head = ["Producto", "Código", "Lote", "Ubicación"] + (["Stock registrado", "Movimientos durante el conteo",
                                                           "Teórico al contar"] if show_expected else []) + \
        ["Stock físico"] + (["Diferencia"] if show_expected else []) + ["Estado", "Justificación", "Decisión"]
    rows = []
    for r in summary(inventory):
        row = [r["product"], r["product_code"], r["lot"], r["location"]]
        if show_expected:
            row += [r["expected"], r["moved_before_count"], r["theoretical"]]
        row += [r["counted"]]
        if show_expected:
            row += [r["difference"]]
        row += [r["status_label"] + (" · encontrado" if r["is_unexpected"] else ""), r["justification"],
                dict(PhysicalInventoryItem.Decision.choices).get(r["decision"], "")]
        rows.append(row)
    return head, rows


# --------------------------------------------------------------------------- reactivos abiertos


@transaction.atomic
def open_reagent(*, user, lot, location, reason, initial_amount=None, amount_unit="", opened_at=None,
                 reconstituted_at=None, notes="", confirm_fefo=False, justification="", consumer_section=None):
    """Abre una unidad: descuenta 1 del stock (con las mismas validaciones que un consumo) y crea el
    registro que controla su contenido remanente."""
    product = lot.product
    if initial_amount is None:
        initial_amount = product.tests_per_kit
        amount_unit = amount_unit or "determinaciones"
    if initial_amount is None or Decimal(initial_amount) <= 0:
        raise BusinessError("Indique la cantidad inicial del envase (determinaciones, mL, etc.).")
    if not amount_unit.strip():
        raise BusinessError("Indique la unidad de la cantidad inicial.")
    opened_at = opened_at or timezone.localdate()
    if opened_at > timezone.localdate():
        raise BusinessError("La fecha de apertura no puede ser futura.")
    movement = services.consume(user=user, lot=lot, location=location, quantity=1, reason=reason,
                                consumer_section=consumer_section, notes="Apertura de reactivo", confirm_fefo=confirm_fefo, justification=justification,
                                confirm_duplicate=True)
    opened = OpenedReagent.objects.create(
        product=product, lot=lot, section=movement.consumer_section or movement.section or location.section,
        location=location, movement=movement,
        opened_at=opened_at, reconstituted_at=reconstituted_at, amount_unit=amount_unit.strip(),
        initial_amount=Decimal(initial_amount), remaining_amount=Decimal(initial_amount), opened_by=user, notes=notes)
    opened.code = f"AB-{opened.pk:06d}"
    opened.save(update_fields=["code"])
    return opened


@transaction.atomic
def use_opened_reagent(*, opened, user, amount, notes=""):
    opened = OpenedReagent.objects.select_for_update().select_related("lot", "product").get(pk=opened.pk)
    _check_section(user, opened.section_id)
    amount = Decimal(amount)
    if amount <= 0:
        raise BusinessError("La cantidad utilizada debe ser mayor que cero.")
    if opened.status != OpenedReagent.Status.IN_USE:
        raise BusinessError(f"El reactivo está «{opened.get_status_display()}».")
    if opened.lot.quality_status != Lot.Quality.APPROVED:
        raise services.LotBlocked(f"El lote {opened.lot.lot_number} está {opened.lot.get_quality_status_display().lower()}"
                                  " y no puede utilizarse.")
    if opened.is_expired:
        raise services.LotBlocked(f"El reactivo abierto venció el {opened.effective_expiry:%d-%m-%Y}. Descártelo.")
    if amount > opened.remaining_amount:
        raise services.InsufficientStock(
            f"Remanente insuficiente: quedan {opened.remaining_amount.normalize():f} {opened.amount_unit}.",
            available=str(opened.remaining_amount))
    opened.remaining_amount -= amount
    if opened.remaining_amount == 0:
        opened.status, opened.closed_at, opened.closed_by = OpenedReagent.Status.FINISHED, timezone.now(), user
    opened.save()
    return OpenedReagentUsage.objects.create(opened_reagent=opened, amount=amount,
                                             remaining_after=opened.remaining_amount, user=user, notes=notes)


@transaction.atomic
def close_opened_reagent(*, opened, user, status, notes="", request=None):
    opened = OpenedReagent.objects.select_for_update().get(pk=opened.pk)
    _check_section(user, opened.section_id)
    if opened.status != OpenedReagent.Status.IN_USE:
        raise BusinessError("El reactivo ya fue cerrado.")
    if status not in (OpenedReagent.Status.FINISHED, OpenedReagent.Status.DISCARDED):
        raise BusinessError("Estado no válido.")
    if status == OpenedReagent.Status.DISCARDED and not notes.strip():
        raise BusinessError("Indique el motivo del descarte.")
    opened.status, opened.closed_at, opened.closed_by = status, timezone.now(), user
    if notes:
        opened.notes = (opened.notes + "\n" + notes).strip()
    opened.save()
    audit("opened_reagent_closed", user=user, request=request, obj=opened,
          changes={"status": ["in_use", status], "remaining_amount": [str(opened.remaining_amount), None]}, detail=notes)
    return opened


# --------------------------------------------------------------------------- evaluación de lotes

EVALUATION_FIELDS = ("evaluated_at", "methodology", "reference_lot", "expected_results", "obtained_results",
                     "acceptance_criteria", "conclusion", "notes", "answers")
CRITERION_TYPES = ("number", "text", "bool", "choice")


def validate_criteria(criteria):
    """Valida la definición de criterios de un formulario de evaluación."""
    if not isinstance(criteria, list):
        raise BusinessError("Los criterios deben ser una lista.")
    keys = set()
    for i, c in enumerate(criteria, 1):
        if not isinstance(c, dict) or not str(c.get("label", "")).strip():
            raise BusinessError(f"Criterio {i}: indique el nombre.")
        if c.get("type") not in CRITERION_TYPES:
            raise BusinessError(f"Criterio «{c['label']}»: tipo no válido.")
        c["key"] = str(c.get("key") or f"c{i}")
        if c["key"] in keys:
            raise BusinessError(f"Criterio «{c['label']}»: clave repetida.")
        keys.add(c["key"])
        if c["type"] == "choice" and not c.get("options"):
            raise BusinessError(f"Criterio «{c['label']}»: indique las opciones.")
        for bound in ("min", "max"):
            if c.get(bound) not in (None, ""):
                try:
                    c[bound] = float(c[bound])
                except (TypeError, ValueError):
                    raise BusinessError(f"Criterio «{c['label']}»: {bound} debe ser numérico.")
    return criteria


def evaluate_answers(criteria, answers):
    """Devuelve (faltantes, resultado por criterio, resultado global: pass | fail | '')."""
    missing, results = [], {}
    for c in criteria:
        value = (answers or {}).get(c["key"])
        empty = value in (None, "") or (isinstance(value, str) and not value.strip())
        if empty:
            if c.get("required"):
                missing.append(c["label"])
            continue
        ok = None
        if c["type"] == "number":
            try:
                num = float(value)
            except (TypeError, ValueError):
                raise BusinessError(f"«{c['label']}» debe ser un número.")
            if c.get("min") not in (None, "") or c.get("max") not in (None, ""):
                ok = (c.get("min") in (None, "") or num >= float(c["min"])) and \
                     (c.get("max") in (None, "") or num <= float(c["max"]))
        elif c["type"] == "bool":
            ok = value is True or str(value).lower() in ("true", "sí", "si", "1")
        elif c["type"] == "choice" and c.get("accept"):
            ok = value in c["accept"]
        if ok is not None:
            results[c["key"]] = "pass" if ok else "fail"
    overall = "" if not results else ("fail" if "fail" in results.values() else "pass")
    return missing, results, overall


def _check_lot_access(user, lot):
    ids = user.section_ids()
    if ids is not None and not StockBalance.objects.filter(R.stock_scope_q(user), lot=lot).exists():
        raise Forbidden("No tiene acceso a las secciones donde se encuentra este lote.")


@transaction.atomic
def start_evaluation(*, user, lot, request=None, **fields):
    lot = Lot.objects.select_for_update().get(pk=lot.pk)
    _check_lot_access(user, lot)
    if lot.quality_status not in Lot.UNRELEASED:
        raise BusinessError(f"El lote está «{lot.get_quality_status_display()}»; solo se evalúan lotes sin liberar.")
    if QualityEvaluation.objects.filter(lot=lot, status__in=["draft", "pending_review"]).exists():
        raise BusinessError("El lote ya tiene una evaluación en curso.")
    ref = fields.get("reference_lot")
    if ref is not None and (ref.product_id != lot.product_id or ref.pk == lot.pk):
        raise BusinessError("El lote de referencia debe ser otro lote del mismo producto.")
    from .models import EvaluationForm

    form = fields.pop("form", None) or EvaluationForm.for_product(lot.product)
    data = {k: v for k, v in fields.items() if k in EVALUATION_FIELDS}
    if form is not None:
        data.setdefault("methodology", form.methodology)
        if not data.get("acceptance_criteria"):
            data["acceptance_criteria"] = form.acceptance_criteria
    evaluation = QualityEvaluation.objects.create(lot=lot, evaluator=user, form=form,
                                                  criteria=form.criteria if form else [], **data)
    evaluation.number = f"EV-{evaluation.pk:06d}"
    evaluation.save(update_fields=["number"])
    if lot.quality_status != Lot.Quality.IN_EVALUATION:
        services.set_quality_status(lot=lot, status=Lot.Quality.IN_EVALUATION, user=user, request=request,
                                    notes=f"Inicio de evaluación {evaluation.number}")
    return evaluation


@transaction.atomic
def update_evaluation(*, evaluation, user, **fields):
    evaluation = QualityEvaluation.objects.select_for_update().get(pk=evaluation.pk)
    _check_lot_access(user, evaluation.lot)
    if evaluation.status != QualityEvaluation.Status.DRAFT:
        raise BusinessError("Solo se modifican evaluaciones en curso.")
    ref = fields.get("reference_lot")
    if ref is not None and (ref.product_id != evaluation.lot.product_id or ref.pk == evaluation.lot_id):
        raise BusinessError("El lote de referencia debe ser otro lote del mismo producto.")
    for key, value in fields.items():
        if key in EVALUATION_FIELDS:
            setattr(evaluation, key, value)
    evaluation.save()
    return evaluation


@transaction.atomic
def submit_evaluation(*, evaluation, user):
    evaluation = QualityEvaluation.objects.select_for_update().get(pk=evaluation.pk)
    _check_lot_access(user, evaluation.lot)
    if evaluation.status != QualityEvaluation.Status.DRAFT:
        raise BusinessError("La evaluación ya fue enviada a revisión.")
    required = (("conclusion", "conclusión"),) if evaluation.criteria else (
        ("obtained_results", "resultados obtenidos"), ("acceptance_criteria", "criterios de aceptación"),
        ("conclusion", "conclusión"))
    missing = [label for field, label in required if not getattr(evaluation, field).strip()]
    missing_answers, _, overall = evaluate_answers(evaluation.criteria, evaluation.answers)
    missing += missing_answers
    if missing:
        raise BusinessError("Complete antes de enviar: " + ", ".join(missing) + ".")
    evaluation.status, evaluation.auto_result = QualityEvaluation.Status.PENDING_REVIEW, overall
    evaluation.save(update_fields=["status", "auto_result"])
    return evaluation


@transaction.atomic
def review_evaluation(*, evaluation, user, approve, notes="", request=None):
    """El supervisor aprueba (libera el lote) o rechaza (rechaza el lote)."""
    evaluation = QualityEvaluation.objects.select_for_update().select_related("lot").get(pk=evaluation.pk)
    _check_lot_access(user, evaluation.lot)
    if evaluation.status != QualityEvaluation.Status.PENDING_REVIEW:
        raise BusinessError("La evaluación no está pendiente de revisión.")
    if not approve and not notes.strip():
        raise BusinessError("Debe indicar el motivo del rechazo.")
    evaluation.status = QualityEvaluation.Status.APPROVED if approve else QualityEvaluation.Status.REJECTED
    evaluation.reviewed_by, evaluation.reviewed_at, evaluation.review_notes = user, timezone.now(), notes
    evaluation.save()
    services.set_quality_status(
        lot=evaluation.lot, status=Lot.Quality.APPROVED if approve else Lot.Quality.REJECTED, user=user,
        request=request, notes=f"Evaluación {evaluation.number}" + (f": {notes}" if notes else ""))
    return evaluation


# --------------------------------------------------------------------------- conteos cíclicos programados


def run_count_schedules(today=None):
    """Crea los inventarios de los conteos programados que vencen hoy. Si el conteo anterior de la misma
    programación sigue abierto, no crea otro (lo recuerda en la notificación)."""
    from django.contrib.auth import get_user_model

    from apps.core.models import Notification

    from .models import CountSchedule

    today = today or timezone.localdate()
    created = []
    for sched in CountSchedule.objects.filter(is_active=True, next_date__lte=today).select_related(
            "section", "location", "category", "created_by", "last_inventory"):
        last = sched.last_inventory
        if last and last.status in (PhysicalInventory.Status.IN_PROGRESS, PhysicalInventory.Status.PENDING_APPROVAL):
            continue
        with transaction.atomic():
            inv = start_inventory(user=sched.created_by, section=sched.section, location=sched.location,
                                  category=sched.category, blind=sched.blind,
                                  notes=f"Conteo cíclico programado: {sched.name}")
            sched.last_inventory = inv
            while sched.next_date <= today:
                sched.next_date += datetime.timedelta(days=sched.interval_days)
            sched.save(update_fields=["last_inventory", "next_date"])
            audit("count_schedule_run", user=sched.created_by, obj=inv, entity="physicalinventory",
                  detail=f"Creado por la programación «{sched.name}»")
        users = [u for u in get_user_model().objects.filter(is_active=True).prefetch_related("roles", "sections")
                 if u.has_code("counts.count") and (u.section_ids() is None or sched.section_id in u.section_ids())]
        Notification.objects.bulk_create([
            Notification(user=u, section=sched.section, kind="count_due", severity="info",
                         title=f"Conteo programado {inv.number}: {sched.name}",
                         body=f"Sección {sched.section.name}" + (f", ubicación {sched.location.code}" if sched.location else ""),
                         link="/conteos", dedupe_key=f"count:{inv.pk}") for u in users], ignore_conflicts=True)
        created.append(inv)
    return created
