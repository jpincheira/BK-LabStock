"""Estadísticas e inteligencia de inventario. Las fórmulas se documentan en FORMULAS y en la API."""
import datetime
import math
import statistics
from collections import defaultdict
from decimal import Decimal

from django.db.models import Q, Sum
from django.db.models.functions import Coalesce, TruncDay, TruncMonth, TruncWeek
from django.utils import timezone

from apps.catalog.models import Product
from apps.inventory import availability
from apps.inventory.models import Lot, StockBalance, StockMovement
from apps.purchasing.services import on_order_by_product

from .definitions import _scope, net_consumption

FORMULAS = {
    "consumo": "Suma de egresos menos sus reversiones en el período. No incluye transferencias ni ajustes.",
    "consumo_promedio_diario": "Consumo del período ÷ días del período.",
    "rotacion": "Consumo del período ÷ stock actual. Indica cuántas veces se renovaría el stock actual.",
    "cobertura_dias": "Stock disponible ÷ consumo promedio diario.",
    "abc": "Productos ordenados por valor de consumo (cantidad × precio del lote). A: hasta 80 % del valor "
           "acumulado; B: hasta 95 %; C: el resto. Sin precio registrado el valor es 0.",
    "xyz": "Coeficiente de variación (desviación estándar ÷ media) del consumo mensual. X: ≤ 0,5 (estable); "
           "Y: ≤ 1,0 (variable); Z: > 1,0 o sin consumo regular.",
    "perdidas": "Egresos con motivo de baja (vencimiento, deterioro, derrame, pérdida), valorizados al precio del lote.",
    "quiebres": "Número de movimientos que dejaron en 0 el saldo de un lote en una ubicación mientras el producto "
                "quedaba sin stock en la sección.",
    "tiempo_entrega": "Tiempo habitual de entrega del proveedor preferente del reactivo (Abastecimiento → Proveedores). "
                      "Si el reactivo tiene un solo proveedor, se usa ese. Sin dato se muestra «No configurado»: no "
                      "se calcula punto de reposición ni fecha límite y la necesidad se evalúa contra el stock mínimo.",
    "stock_seguridad": "1,65 × desviación estándar del consumo diario × √(tiempo de entrega en días). "
                       "Corresponde a un nivel de servicio aproximado de 95 %.",
    "punto_reposicion": "Consumo promedio diario × tiempo de entrega + stock de seguridad.",
    "cantidad_recomendada": "Consumo diario × (tiempo de entrega + 30 días) + stock de seguridad − stock disponible "
                            "− pendiente de recibir. Nunca negativa.",
    "riesgo_vencimiento": "Simulación FEFO: unidades de cada lote que no alcanzarían a consumirse antes de su "
                          "vencimiento al ritmo de consumo promedio.",
    "estacionalidad": "Con al menos un año de historia y 12 egresos en el último año: consumo diario del mismo período "
                      "del año anterior (próximos «tiempo de entrega + 30» días, un año atrás) ÷ consumo diario promedio "
                      "de ese año. El factor (entre 0,5 y 2) multiplica el consumo promedio del punto de reposición y "
                      "de la cantidad recomendada.",
    "confiabilidad": "Limitada si hay menos de 30 días de historia o menos de 5 egresos en el período analizado. "
                     "Con menos de 30 días de historia el consumo se promedia sobre 30 días.",
}

TRUNC = {"day": TruncDay, "week": TruncWeek, "month": TruncMonth}


def _period(params, default_days=180):
    today = timezone.localdate()
    date_to = datetime.date.fromisoformat(params["date_to"]) if params.get("date_to") else today
    date_from = (datetime.date.fromisoformat(params["date_from"]) if params.get("date_from")
                 else date_to - datetime.timedelta(days=default_days - 1))
    if date_from > date_to:
        date_from = date_to
    return date_from, date_to


def overview(user, params):
    date_from, date_to = _period(params)
    p = {**params, "date_from": str(date_from), "date_to": str(date_to)}
    days = (date_to - date_from).days + 1
    cons = net_consumption(user, p)
    show_prices = user.has_code("products.view_prices")

    group = params.get("group") if params.get("group") in TRUNC else "month"
    series = [{"period": timezone.localtime(r["g"]).date().isoformat(), "quantity": -r["t"]}
              for r in cons.annotate(g=TRUNC[group]("created_at")).values("g").annotate(t=Sum("quantity")).order_by("g")]

    def grouped(field, label):
        return [{label: r[field] or "—", "quantity": -r["t"]}
                for r in cons.values(field).annotate(t=Sum("quantity")).order_by("t") if r["t"]]

    balances = _scope(StockBalance.objects.filter(quantity__gt=0), user, p)
    stock = availability.by_product(balances)

    # Consumo mensual por producto (para XYZ) y valor de consumo (para ABC).
    monthly = defaultdict(lambda: defaultdict(Decimal))
    value = defaultdict(Decimal)
    qty = defaultdict(Decimal)
    for m in cons.values("product_id", "quantity", "unit_price", "created_at"):
        key = timezone.localtime(m["created_at"]).strftime("%Y-%m")
        monthly[m["product_id"]][key] += -m["quantity"]
        qty[m["product_id"]] += -m["quantity"]
        value[m["product_id"]] += -m["quantity"] * (m["unit_price"] or 0)
    months = []
    cursor = date_from.replace(day=1)
    while cursor <= date_to:
        months.append(cursor.strftime("%Y-%m"))
        cursor = (cursor + datetime.timedelta(days=32)).replace(day=1)

    products = {x.id: x for x in Product.objects.filter(id__in=set(qty) | set(stock)).select_related("unit")}
    rows = []
    total_value = sum(value.values()) or Decimal(0)
    acc = Decimal(0)
    order = sorted(products, key=lambda i: (-value[i], -qty[i]))
    abc = {}
    for pid in order:
        if total_value > 0 and value[pid] > 0:
            acc += value[pid]
            share = acc / total_value
            abc[pid] = "A" if share <= Decimal("0.8") or acc == value[pid] else "B" if share <= Decimal("0.95") else "C"
        else:
            abc[pid] = "C"
    for pid in order:
        prod = products[pid]
        consumed = qty[pid]
        per_month = [float(monthly[pid].get(m, 0)) for m in months]
        mean = statistics.fmean(per_month) if per_month else 0
        cv = (statistics.pstdev(per_month) / mean) if mean > 0 and len(per_month) > 1 else None
        xyz = "Z" if cv is None or cv > 1 else "X" if cv <= 0.5 else "Y"
        available = stock.get(pid) or Decimal(0)
        daily = consumed / days
        row = {
            "product": pid, "internal_code": prod.internal_code, "name": prod.name, "unit": prod.unit.name,
            "consumption": consumed, "daily_average": round(daily, 3), "stock": available,
            "turnover": round(consumed / available, 2) if available > 0 else None,
            "coverage_days": int(available / daily) if daily > 0 else None,
            "abc": abc[pid], "xyz": xyz, "cv": round(cv, 2) if cv is not None else None,
        }
        if show_prices:
            row["consumption_value"] = value[pid]
        rows.append(row)

    losses = cons.filter(reason__behavior__disposal=True)
    loss_rows = [{"reason": r["reason_label"], "quantity": -r["t"]}
                 for r in losses.values("reason_label").annotate(t=Sum("quantity")).order_by("t") if r["t"]]
    stockouts = _scope(StockMovement.objects.filter(quantity__lt=0, balance_after=0), user, p,
                       date_field="created_at").count()

    data = {
        "date_from": date_from, "date_to": date_to, "days": days, "group": group,
        "total_consumption": sum(qty.values()) or 0,
        "series": series,
        # 1.7.0: por sección CONSUMIDORA registrada en el movimiento (no se infiere de la ubicación).
        "by_section": grouped("csec", "section"),
        # Una reversión descuenta del usuario que hizo el egreso original, no de quien la registró.
        "by_user": [{"user": r["actor"], "quantity": -r["t"]} for r in cons.annotate(
            actor=Coalesce("reverses__user__username", "user__username")).values("actor").annotate(
            t=Sum("quantity")).order_by("t") if r["t"]],
        "by_reason": grouped("reason_label", "reason"),
        "by_category": grouped("product__category__name", "category"),
        "by_equipment": [r for r in grouped("equipment__label", "equipment") if r["equipment"] != "—"],
        "products": rows,
        "no_movement": [r for r in rows if r["consumption"] == 0],
        "losses": loss_rows,
        "stockout_events": stockouts,
        "formulas": FORMULAS,
    }
    if show_prices:
        loss_value = defaultdict(Decimal)
        for m in losses.values("quantity", "unit_price", "currency"):
            if m["unit_price"] is not None:
                loss_value[m["currency"]] += -m["quantity"] * m["unit_price"]
        data["loss_value"] = dict(loss_value)
    return data


Z_95 = 1.65
REVIEW_DAYS = 30
HISTORY_DAYS = 90
MIN_WINDOW_DAYS = 30


def es(number, decimals=2):
    """Número con coma decimal, sin ceros sobrantes."""
    text = f"{number:.{decimals}f}".rstrip("0").rstrip(".")
    return text.replace(".", ",") or "0"


def seasonal_factors(user, p, today, horizon_for):
    """Factor estacional por producto (ver FORMULAS["estacionalidad"]). Devuelve {producto: (factor, detalle)}."""
    from django.db.models import Min

    year_start = today - datetime.timedelta(days=365)
    cons = net_consumption(user, {**p, "date_from": str(year_start), "date_to": str(today - datetime.timedelta(days=1))})
    per_day, events = defaultdict(lambda: defaultdict(float)), defaultdict(int)
    for m in cons.values("product_id", "quantity", "created_at", "type"):
        per_day[m["product_id"]][timezone.localtime(m["created_at"]).date()] += float(-m["quantity"])
        events[m["product_id"]] += m["type"] == StockMovement.Type.OUT
    oldest = dict(StockMovement.objects.filter(type=StockMovement.Type.OUT, product_id__in=list(per_day))
                  .values_list("product_id").annotate(first=Min("created_at")).values_list("product_id", "first"))
    out = {}
    for pid, days in per_day.items():
        first = oldest.get(pid)
        if first is None or timezone.localtime(first).date() > year_start or events[pid] < 12:
            continue
        annual = sum(days.values()) / 365
        if annual <= 0:
            continue
        horizon = horizon_for(pid)
        window = sum(v for d, v in days.items() if year_start <= d < year_start + datetime.timedelta(days=horizon))
        factor = min(max((window / horizon) / annual, 0.5), 2.0)
        if abs(factor - 1) >= 0.1:
            out[pid] = (factor, f"Estacionalidad: hace un año, en los {horizon} días equivalentes, el consumo fue "
                                f"{es(factor * 100, 0)} % del promedio anual; se ajusta el consumo esperado por {es(factor)}.")
    return out


def forecast(user, params):
    """Sugerencias de reposición explicables. Nunca genera compras: solo informa."""
    today = timezone.localdate()
    start = today - datetime.timedelta(days=HISTORY_DAYS - 1)
    p = {k: v for k, v in params.items() if k in ("section", "category")}
    cons = net_consumption(user, {**p, "date_from": str(start), "date_to": str(today)})
    daily = defaultdict(lambda: defaultdict(float))
    events = defaultdict(int)
    first = {}
    for m in cons.filter(type=StockMovement.Type.OUT).values("product_id", "quantity", "created_at"):
        day = timezone.localtime(m["created_at"]).date()
        daily[m["product_id"]][day] += float(-m["quantity"])
        events[m["product_id"]] += 1
        first[m["product_id"]] = min(first.get(m["product_id"], day), day)
    for m in cons.filter(type=StockMovement.Type.REVERSAL).values("product_id", "quantity", "created_at"):
        daily[m["product_id"]][timezone.localtime(m["created_at"]).date()] += float(-m["quantity"])

    balances = _scope(StockBalance.objects.filter(quantity__gt=0).select_related("lot__product"), user, p)
    usable, blocked, lots = defaultdict(Decimal), defaultdict(Decimal), defaultdict(list)
    for b in balances:
        usable.setdefault(b.product_id, Decimal(0))
        if b.lot.quality_status == Lot.Quality.APPROVED and not b.lot.is_expired:
            usable[b.product_id] += b.quantity
            lots[b.product_id].append((b.lot.effective_expiry, float(b.quantity)))
        elif b.lot.quality_status in Lot.UNRELEASED and not b.lot.is_expired:
            blocked[b.product_id] += b.quantity
    on_order = on_order_by_product()

    products = Product.objects.filter(is_active=True, id__in=set(daily) | set(usable) | set(blocked)) \
        .select_related("unit").prefetch_related("productsupplier_set__supplier")
    if p.get("category"):
        products = products.filter(category_id=p["category"])
    products = list(products)

    def preferred_of(prod):
        links = list(prod.productsupplier_set.all())
        pref = next((link.supplier for link in links if link.is_preferred), None)
        return pref or (links[0].supplier if len(links) == 1 else None)

    def lead_of(prod):
        # Tiempo de reposición = tiempo habitual de entrega del proveedor preferente (Abastecimiento → Proveedores).
        pref = preferred_of(prod)
        return pref.lead_time_days if pref is not None else None

    leads = {prod.id: (lead_of(prod) or 14) + REVIEW_DAYS for prod in products}
    from apps.core.models import SystemSetting

    seasonal = seasonal_factors(user, p, today, lambda pid: leads.get(pid, 14 + REVIEW_DAYS)) \
        if SystemSetting.get("forecast_seasonality") is not False else {}
    out = []
    for prod in products:
        series = [daily[prod.id].get(start + datetime.timedelta(days=i), 0.0) for i in range(HISTORY_DAYS)]
        history_days = (today - first[prod.id]).days + 1 if prod.id in first else 0
        # Con poca historia se promedia sobre al menos 30 días para no extrapolar un consumo puntual.
        window = series[-max(history_days, MIN_WINDOW_DAYS):] if 0 < history_days < HISTORY_DAYS else series
        mean = max(statistics.fmean(window), 0.0) if window else 0.0
        sd = statistics.pstdev(window) if len(window) > 1 else 0.0
        lead = lead_of(prod)
        supplier = preferred_of(prod)
        factor, season_note = seasonal.get(prod.id, (1.0, ""))
        expected = mean * factor  # consumo esperado para el horizonte de reposición
        stock, pending, quarantine = float(usable[prod.id]), float(on_order.get(prod.id) or 0), float(blocked[prod.id])
        coverage = stock / mean if mean > 0 else None
        depletion = today + datetime.timedelta(days=int(coverage)) if coverage is not None and coverage < 3650 else None
        min_stock = float(prod.min_stock or 0)
        if lead is not None and mean > 0:
            safety = Z_95 * sd * math.sqrt(lead)
            reorder_point = expected * lead + safety
            recommended = max(expected * (lead + REVIEW_DAYS) + safety - stock - pending, 0.0)
            order_date = max(depletion - datetime.timedelta(days=lead), today) if depletion else None
            needs_order = mean > 0 and stock + pending <= reorder_point
        else:
            # Sin tiempo de entrega configurado no se supone uno: no hay fecha límite de pedido y la
            # necesidad se evalúa solo contra el stock mínimo.
            safety = reorder_point = order_date = None
            target = float(prod.max_stock) if prod.max_stock else min_stock * 2
            needs_order = min_stock > 0 and stock + pending < min_stock
            recommended = max(target - stock - pending, 0.0) if needs_order else 0.0

        # Riesgo de vencimiento: consumo FEFO al ritmo promedio.
        at_risk, cursor_day = 0.0, 0.0
        for expiry, quantity in sorted(lots[prod.id], key=lambda x: (x[0] or datetime.date.max)):
            if expiry is None or mean <= 0:
                at_risk += quantity if expiry is not None and mean <= 0 and (expiry - today).days < 180 else 0
                continue
            days_available = max((expiry - today).days - cursor_day, 0)
            consumable = min(quantity, days_available * mean)
            at_risk += quantity - consumable
            cursor_day += consumable / mean
        limited = history_days < 30 or events[prod.id] < 5
        reasons = []
        if mean > 0:
            reasons.append(f"Consumo promedio de {es(mean)} {prod.unit.name.lower()}/día, calculado sobre {len(window)} días.")
            reasons.append(f"Stock utilizable {es(stock)}; cobertura estimada de {int(coverage)} días.")
        else:
            reasons.append("Sin consumo registrado en los últimos 90 días.")
        if lead is not None:
            reasons.append(f"Tiempo de entrega del proveedor {supplier}: {lead} días.")
            if mean <= 0:
                reasons.append("Sin consumo histórico suficiente, se aplica el stock mínimo.")
        elif supplier is not None:
            reasons.append(f"Tiempo de entrega: No configurado (proveedor {supplier}); no se calcula la fecha límite de "
                           "pedido y la necesidad se evalúa contra el stock mínimo.")
        else:
            reasons.append("Tiempo de entrega: No configurado (el reactivo no tiene proveedor preferente); no se "
                           "calcula la fecha límite de pedido y la necesidad se evalúa contra el stock mínimo.")
        if season_note:
            reasons.append(season_note)
        if pending:
            reasons.append(f"Pendiente de recibir en órdenes de compra: {es(pending)}.")
        if quarantine:
            reasons.append(f"En cuarentena o evaluación: {es(quarantine)} (excluido del stock utilizable).")
        if at_risk >= 0.5:
            reasons.append(f"Unas {es(at_risk, 1)} unidades vencerían antes de consumirse al ritmo actual.")
        out.append({
            "product": prod.id, "internal_code": prod.internal_code, "name": prod.name, "unit": prod.unit.name,
            "daily_average": round(mean, 3), "daily_sd": round(sd, 3), "seasonal_factor": round(factor, 2), "stock": stock, "quarantine": quarantine,
            "on_order": pending, "lead_time_days": lead, "lead_time_label": f"{lead} días" if lead is not None else "No configurado",
            "supplier": str(supplier) if supplier else None,
            "safety_stock": round(safety, 2) if safety is not None else None,
            "reorder_point": round(reorder_point, 2) if reorder_point is not None else None,
            "coverage_days": int(coverage) if coverage is not None else None,
            "depletion_date": depletion, "order_by_date": order_date,
            "recommended_quantity": math.ceil(recommended) if recommended > 0.01 else 0,
            "needs_order": needs_order,
            "expiry_risk_quantity": round(at_risk, 1),
            "overstock_risk": bool(coverage is not None and coverage > 365) or (mean == 0 and stock > 0),
            "reliability": "limitada" if limited else "normal",
            "explanation": " ".join(reasons),
        })
    out.sort(key=lambda r: (not r["needs_order"], r["coverage_days"] if r["coverage_days"] is not None else 10**6))
    return {"history_days": HISTORY_DAYS, "review_days": REVIEW_DAYS, "items": out, "formulas": FORMULAS}
