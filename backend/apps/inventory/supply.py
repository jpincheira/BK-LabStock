"""Reposición interna. La reserva es lógica hasta el despacho. El libro registra solo cambios físicos."""
from decimal import Decimal

from django.db import transaction
from django.db.models import Exists, OuterRef, Q, Sum
from django.utils import timezone

from apps.core.audit import audit
from apps.core.exceptions import BusinessError
from apps.organization import rules
from . import availability, gs1
from .models import (Location, Lot, StockBalance, StockMovement, SupplyEvent, SupplyOrder, SupplyParcel,
                     SupplyPolicy)

ZERO = Decimal("0")


def role(location):
    return location.storage_unit.supply_role if location.storage_unit_id else "independent"


def validate_place(location, product, sid):
    rules.check_store(rules.location_rules(location), kind="reagents", section_id=sid,
                      temperature=product.temperature_limits(), what=product.name)


def check_route(policy):
    if role(policy.source) != "central" or role(policy.destination) != "satellite":
        raise BusinessError("Elija un origen central y un destino satélite.")
    if not policy.section.is_active or not policy.product.is_active or not rules.product_allows_section(
            policy.product, policy.section_id):
        raise BusinessError("Sección o producto inactivo o no autorizado.")
    for place in (policy.source, policy.destination):
        validate_place(place, policy.product, policy.section_id)


def local_balances(qs, section):
    """No ofrecer la central en consumo normal, tampoco como alternativa FEFO."""
    qs = qs.exclude(location__storage_unit__supply_role="central")
    if section:
        routes = SupplyPolicy.objects.filter(enabled=True, section=section, product_id=OuterRef("product_id"))
        qs = qs.filter(~Exists(routes) | Exists(routes.filter(destination_id=OuterRef("location_id"))))
    return qs


def check_local_route(location, product, section):
    routes = SupplyPolicy.objects.filter(enabled=True, section=section, product=product)
    if routes.exists() and not routes.filter(destination=location).exists():
        raise BusinessError("Seleccione una bodega de consumo asignada a esta sección.")


def local_quantity(p):
    qs = StockBalance.objects.filter(product=p.product, location=p.destination).filter(
        Q(section=p.section) | Q(section=None))
    return availability.usable(qs).aggregate(n=Sum("quantity"))["n"] or ZERO


def committed(balance):
    return balance.parcels.filter(state="held").aggregate(n=Sum("remaining"))["n"] or ZERO


def options(policy):
    """La dirección de una unidad central completa incluye todos sus estantes."""
    place = policy.source
    qs = StockBalance.objects.filter(product=policy.product, quantity__gt=0, location__is_active=True)
    qs = qs.filter(location=place) if place.compartment_id else qs.filter(location__storage_unit=place.storage_unit)
    qs = availability.usable(qs.filter(Q(section=None) | Q(section=policy.section)))
    qs = qs.select_related("lot__product", "location__storage_unit", "location__compartment").prefetch_related("parcels")
    for b in qs.order_by("valid_until", "lot__received_at", "pk"):
        try:
            validate_place(b.location, policy.product, policy.section_id)
        except BusinessError:
            continue
        free = b.quantity - sum(x.remaining for x in b.parcels.all() if x.state == "held")
        if free > 0:
            yield b, free


def log(order, action, quantity, user=None, parcel=None, movement=None, notes="", key=None):
    SupplyEvent.objects.create(order=order, action=action, user=user, quantity=quantity,
                               parcel=parcel, movement=movement, notes=notes, key=key)
    audit("supply_" + action, obj=order, user=user, username="" if user else "sistema",
          detail=f"{order} · {order.policy.product} · {quantity} · {notes}")


def parcels_total(order):
    return sum((x.remaining for x in order.parcels.all() if x.state in ("sent", "held")), ZERO)


def finish(order, state="done"):
    order.state = state
    order.closed_at = timezone.now()
    order.save(update_fields=["state", "closed_at"])


@transaction.atomic
def reconcile(policy_id, user=None, manual=None, key=None):
    p = SupplyPolicy.objects.select_for_update(of=("self",)).select_related("product", "section", "destination").get(pk=policy_id)
    if not p.enabled or not p.product.is_active or not p.section.is_active:
        return
    order = p.orders.filter(state="open").first()
    if manual is not None:
        if order:
            raise BusinessError("Ya existe una solicitud abierta para este destino.")
        check_route(p)
        order = p.orders.create(requested=manual, manual=True)
        log(order, "request", manual, user, key=key)
        return order
    if not p.automatic or (order and order.manual):
        return
    current = local_quantity(p)
    if not order:
        if current < p.minimum:
            order = p.orders.create(requested=p.target - current)
            log(order, "request", order.requested, user)
    else:
        # Aunque un parcial supere el mínimo, completar la solicitud hasta el objetivo.
        total = order.received + max(p.target - current, parcels_total(order))
        if current >= p.minimum and not order.received and not parcels_total(order):
            # El faltante se resolvió, por ejemplo, al revertir un consumo erróneo.
            finish(order)
            log(order, "complete", ZERO, user, notes="Stock local recuperado.")
        elif total <= order.received:
            finish(order)
            log(order, "complete", order.received, user)
        elif total != order.requested:
            order.requested = total
            order.save(update_fields=["requested"])
            log(order, "resize", total, user)
    return order


def lock_routes(location, product_id):
    if role(location) != "satellite":
        return []
    return list(SupplyPolicy.objects.select_for_update().filter(
        destination=location, product_id=product_id, enabled=True).order_by("pk").values_list("id", flat=True))


def matches(code, lot):
    value = code.strip()
    if lot.internal_code and value.casefold() == lot.internal_code.casefold():
        return True
    parsed = gs1.parse(value)
    gtin = str(parsed.get("gtin") or "").lstrip("0")
    return bool(gtin and gtin == lot.product.manufacturer_barcode.lstrip("0") and
                parsed.get("lot") == lot.lot_number and
                (not parsed.get("expiry") or parsed["expiry"] == lot.expiry_date))


def check_lot(lot):
    if lot.quality_status != Lot.Quality.APPROVED or lot.is_expired:
        raise BusinessError("Se requiere un lote aprobado y vigente.")


@transaction.atomic
def operate(user, policy_id, action, key, *, order_id=None, parcel_id=None, balance_id=None,
            quantity=None, code="", notes=""):
    from .services import _apply, Forbidden
    p = SupplyPolicy.objects.select_for_update(of=("self",)).select_related(
        "product", "source", "destination", "section").get(pk=policy_id)
    if not user.can_access_section(p.section_id) or not rules.product_allows_section(p.product, p.section_id):
        raise Forbidden("Sin acceso a esta sección o producto.")
    perm = {"receive": "supply.receive", "return": "supply.receive", "request": "transfers.request",
            "cancel": "supply.manage"}.get(action, "supply.dispatch")
    if not user.has_code(perm):
        raise Forbidden("No tiene permiso para realizar esta operación.")
    existing = SupplyEvent.objects.filter(key=key).first()
    if existing:
        if existing.order.policy_id == p.pk and existing.action == action and existing.user_id == user.pk:
            return existing.order
        raise BusinessError("La clave pertenece a otra operación.")
    if action in ("request", "prepare", "receive", "return") and (quantity is None or quantity <= 0):
        raise BusinessError("Ingrese una cantidad positiva.")
    if action == "request":
        if not p.enabled:
            raise BusinessError("Regla desactivada.")
        return reconcile(p.pk, user, quantity, key)
    order = p.orders.select_for_update().filter(pk=order_id, state="open").first()
    if not order:
        raise BusinessError("La solicitud ya no está pendiente.")
    parcel = movement = None
    if action == "cancel":
        if not notes or parcels_total(order):
            raise BusinessError("Indique un motivo y resuelva las preparaciones y despachos antes de cancelar.")
        finish(order, "cancelled")
        if not order.manual:
            p.automatic = False
            p.save(update_fields=["automatic"])
    elif action == "prepare":
        check_route(p)
        if quantity > order.requested - order.received - parcels_total(order):
            raise BusinessError("La cantidad supera el saldo pendiente de preparar.")
        b = StockBalance.objects.select_for_update().filter(pk=balance_id, product=p.product).first()
        if not b:
            raise BusinessError("Saldo de origen inválido.")
        candidate = next(options(p), None)
        if not candidate or candidate[0].pk != b.pk or quantity > candidate[1]:
            raise BusinessError("Actualice la lista y seleccione la cantidad disponible del primer lote FEFO.")
        if code and not matches(code, b.lot):
            raise BusinessError("El código no coincide con el producto y lote sugeridos.")
        parcel = order.parcels.create(balance=b, quantity=quantity, remaining=quantity)
    else:
        parcel = order.parcels.select_for_update().filter(pk=parcel_id).first()
        if not parcel or parcel.state != ("held" if action in ("release", "dispatch") else "sent"):
            raise BusinessError("Esta preparación no admite la operación solicitada.")
        b = parcel.balance
        lot = Lot.objects.select_for_update().get(pk=b.lot_id)
        if code and not matches(code, lot):
            raise BusinessError("La lectura no corresponde al lote del despacho.")
        if action in ("release", "dispatch"):
            quantity = parcel.remaining
            if action == "release":
                parcel.state, parcel.remaining = "released", ZERO
            else:
                check_route(p)
                validate_place(b.location, p.product, p.section_id)
                check_lot(lot)
                if b.section_id not in (None, p.section_id):
                    raise BusinessError("El saldo está reservado a otra sección.")
                parcel.state, parcel.sent_at = "sent", timezone.now()
                parcel.save()
                movement = _apply(lot=lot, location=b.location, delta=-quantity, user=user,
                                  type=StockMovement.Type.TRANSFER_OUT, reason_label="Despacho interno", notes=str(order))
        elif action in ("return", "receive"):
            if quantity > parcel.remaining:
                raise BusinessError("La cantidad excede lo despachado pendiente de recepción.")
            if action == "return" and not notes:
                raise BusinessError("Indique la causa de la devolución.")
            returning = action == "return"
            dest = b.location if returning else p.destination
            validate_place(dest, p.product, p.section_id)
            if not returning:
                check_lot(lot)
                order.received += quantity
                order.save(update_fields=["received"])
            reserve = b.section_id if returning else p.section_id
            dest_balance = StockBalance.objects.select_for_update().filter(lot=lot, location=dest).first()
            if dest_balance and dest_balance.quantity and dest_balance.section_id != reserve:
                raise BusinessError("El lote ya existe en destino con otra reserva de sección.")
            parcel.remaining -= quantity
            if not parcel.remaining:
                parcel.state = "closed"
            parcel.save()
            movement = _apply(lot=lot, location=dest, reserve=reserve, delta=quantity, user=user,
                              type=StockMovement.Type.TRANSFER_IN, reason_label="Devolución interna" if returning
                              else "Recepción interna", notes=str(order), sync_supply=False)
        else:
            raise BusinessError("Acción inválida.")
        parcel.save()
    log(order, action, quantity or ZERO, user, parcel, movement, notes, key)
    if order.state == "open":
        if order.received == order.requested:
            finish(order)
        reconcile(p.pk, user)
    return order


def has_central():
    return Location.objects.filter(is_active=True, storage_unit__supply_role="central",
                                   storage_unit__is_active=True).exists()
