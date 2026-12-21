"""Cobertura consolidada en días corridos. No se crean compras ni se modifica el mínimo manual."""
import datetime as dt
from collections import defaultdict
from decimal import Decimal, ROUND_CEILING
from statistics import mean

from django.db.models import Q, Sum
from django.db.models.functions import TruncDate
from django.utils import timezone

from apps.catalog.models import Product
from apps.purchasing.models import PurchaseOrder, PurchaseOrderItem
from . import availability
from .models import ReceiptItem, StockBalance, StockMovement, SupplyParcel, SupplyPlan, SupplyPolicy

ZERO = Decimal("0")
SEVERITY = {"red": 0, "yellow": 1, "low": 2, "ordered": 3, "normal": 4, "manual": 5}


def ceil(n):
    return int(n.to_integral_value(rounding=ROUND_CEILING))


def project(stock, rate, lead, margin, deliveries):
    """Simular cada entrega por fecha. Una entrega tardía no puede borrar un intervalo sin stock."""
    horizon = lead + margin
    supply = stock
    gap = ZERO
    max_rate = None
    first_short = None
    applied = ZERO
    for day, quantity in sorted(deliveries) + [(horizon, ZERO)]:
        if day > horizon:
            continue
        if day:
            limit = supply / day
            if day <= lead:
                max_rate = min(max_rate, limit) if max_rate is not None else limit
            if supply < day * rate and first_short is None:
                first_short = supply / rate
            gap = max(gap, rate * min(day, lead) - supply)
        supply += quantity
        applied += quantity
    # El límite se evalúa también si no hay ninguna entrega antes de recibir una compra nueva.
    if lead:
        until_lead = stock + sum(q for d, q in deliveries if d < lead)
        limit = until_lead / lead
        max_rate = min(max_rate, limit) if max_rate is not None else limit
    coverage = stock / rate
    projected = first_short if first_short is not None else supply / rate
    slack = projected - lead
    state = ("red" if gap > 0 else "yellow" if slack <= margin else
             "ordered" if applied and coverage <= horizon else "normal")
    return {"state": state, "coverage": round(coverage, 2), "slack": int(slack // 1) if slack >= 0 else -ceil(-slack),
            "deficit": gap.quantize(Decimal("0.001"), rounding=ROUND_CEILING),
            "compatible": round(max_rate, 3) if max_rate is not None and gap > 0 else None,
            "reduction": round(100 * (1 - max_rate / rate), 1) if gap and max_rate is not None else 0,
            "yellow": ceil(rate * horizon), "critical": ceil(rate * lead)}


def supplier_history(ids):
    result = defaultdict(list)
    rows = ReceiptItem.objects.filter(product_id__in=ids, receipt__annulled_at=None,
        order_item__order__issued_at__isnull=False).values_list(
        "product_id", "order_item__order__supplier_id", "order_item__order_id",
        "order_item__order__issued_at", "receipt__received_at").order_by("-receipt__received_at")
    seen = set()
    for pid, sid, oid, issued, received in rows:
        if (pid, oid) not in seen:
            delta = (received - timezone.localtime(issued).date()).days
            if delta >= 0:
                result[pid, sid].append(delta)
                seen.add((pid, oid))
    return result


def managed_products():
    """Los productos fuera del circuito conservan sus avisos de inventario originales."""
    return Product.objects.filter(
        Q(pk__in=SupplyPolicy.objects.filter(enabled=True).values("product_id"))
        | Q(supply_plan__mode__in=("suggest", "auto"))).values_list("pk", flat=True)


def active_plans():
    candidates = SupplyPlan.objects.exclude(mode="manual").values_list("product_id", flat=True)
    return {r["product"]: r for r in planning(candidates) if r["predictive"]}


def transit_quantities(ids=None):
    result = defaultdict(Decimal)
    parcels = SupplyParcel.objects.filter(state="sent").select_related("balance__lot__product")
    if ids is not None:
        parcels = parcels.filter(balance__product_id__in=ids)
    for parcel in parcels:
        lot = parcel.balance.lot
        if not lot.is_expired and lot.quality_status == lot.Quality.APPROVED:
            result[lot.product_id] += parcel.remaining
    return result


def planning(ids=None, today=None):
    today = today or timezone.localdate()
    products = Product.objects.filter(is_active=True).select_related("supply_plan", "unit").prefetch_related(
        "productsupplier_set__supplier")
    if ids is not None:
        products = products.filter(pk__in=ids)
    products = list(products)
    ids = [p.pk for p in products]
    if not ids:
        return []
    actual = supplier_history(ids)
    # El producto se cuenta una sola vez por lote y ubicación, incluso con varias secciones autorizadas.
    stock = defaultdict(lambda: defaultdict(Decimal))
    balances = StockBalance.objects.filter(product_id__in=ids, quantity__gt=0, location__is_active=True).filter(
        Q(location__storage_unit=None) | Q(location__storage_unit__is_active=True,
                                          location__storage_unit__status="operational"))
    for b in availability.usable(balances).values("product_id", "location__storage_unit__supply_role").annotate(
            qty=Sum("quantity")):
        stock[b["product_id"]][b["location__storage_unit__supply_role"] or "independent"] += b["qty"]
    for pid, qty in transit_quantities(ids).items():
        stock[pid]["transit"] = qty

    # Se excluyen las bajas, los traslados y los egresos ya revertidos. La apertura cuenta una sola vez.
    history = defaultdict(list)
    moves = StockMovement.objects.filter(type=StockMovement.Type.OUT, product_id__in=ids, reversed_by=None,
        created_at__date__range=(today - dt.timedelta(days=364), today),
        location__storage_unit__supply_role="satellite").exclude(reason__behavior__contains={"disposal": True})
    for pid, day, qty in moves.annotate(day=TruncDate("created_at")).values_list("product_id", "day", "quantity"):
        history[pid].append(((today - day).days, -qty))
    pending = defaultdict(list)
    for item in PurchaseOrderItem.objects.filter(product_id__in=ids, order__status__in=PurchaseOrder.RECEIVABLE
                                                  ).select_related("order"):
        if item.pending_quantity:
            pending[item.product_id].append(item)
    rows = []
    for product in products:
        p = getattr(product, "supply_plan", None) or SupplyPlan(product=product)
        pid = product.pk
        links = list(product.productsupplier_set.all())
        supplier = next((x.supplier for x in links if x.is_preferred), links[0].supplier if len(links) == 1 else None)
        lead = supplier.lead_time_days if supplier else None
        times = actual[pid, supplier.pk] if supplier else []
        if times and p.lead_source != "supplier":
            lead = max(times) if p.lead_source == "max" else ceil(Decimal(sum(times)) / len(times))
        period = [(day, qty) for day, qty in history[pid] if day < p.history]
        days = max((day + 1 for day, _ in period), default=0)
        rate = sum((qty for _, qty in period), ZERO) / max(days, 1)
        ready = lead is not None and rate > 0 and days >= p.min_days and len(period) >= p.min_events
        amounts = stock[pid]
        # Se conserva la cobertura del catálogo para productos manuales o sin historial suficiente.
        network = ready and p.mode != "manual"
        total = amounts["central"] + amounts["satellite"] + amounts["transit"]
        if not network:
            total += amounts["independent"]
        orders, deliveries = [], []
        for item in pending[pid]:
            date = item.order.expected_date
            timely = bool(date and date >= today)
            if timely:
                deliveries.append(((date - today).days + p.release_days, item.pending_quantity))
            orders.append({"number": item.order.number, "eta": date, "qty": item.pending_quantity, "counted": timely})
        raw = {"product": pid, "code": product.internal_code, "name": product.name, "unit": product.unit.name,
               "central": amounts["central"], "satellite": amounts["satellite"], "transit": amounts["transit"],
               "other": amounts["independent"], "total": total, "manual_min": product.min_stock,
               "rate": round(rate, 5), "days": days, "events": len(period), "ready": ready, "orders": orders,
               "supplier": str(supplier) if supplier else "", "lead": lead, "samples": len(times),
               "mean_lead": round(mean(times), 1) if times else None, "max_lead": max(times, default=None),
               "mode": p.mode, "margin": p.margin, "min_days": p.min_days, "history": p.history,
               "min_events": p.min_events, "release_days": p.release_days, "lead_source": p.lead_source,
               "accepted_min": p.accepted_min, "accepted_critical": p.accepted_critical}
        result = project(total, rate, lead + p.release_days, p.margin, deliveries) if ready else {}
        active = ready and (p.mode == "auto" or (p.mode == "suggest" and p.accepted_min is not None))
        if ready:
            raw.update(result)
            raw["order_by"] = today + dt.timedelta(days=min(36500, result["slack"]))
            raw["depletion"] = today + dt.timedelta(days=min(36500, int(total / rate)))
        if not active:
            raw["state"] = "low" if total < product.min_stock else "manual"
        raw["network"] = network
        raw["predictive"] = active
        rows.append(raw)
    return sorted(rows, key=lambda r: (SEVERITY[r["state"]], r["name"]))
