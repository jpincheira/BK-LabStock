"""Catálogo de informes. Cada informe es una función que recibe el usuario y los filtros y devuelve
columnas y filas ya restringidas a las secciones del usuario. Los mismos datos alimentan la vista
previa y las exportaciones a PDF, Excel y CSV."""
import datetime
from decimal import Decimal

from django.db.models import F, Q, Sum
from django.utils import timezone

from apps.core.models import AuditLog, SystemSetting
from apps.inventory.models import (Lot, PhysicalInventoryItem, QualityEvaluation, StockBalance, StockMovement,
                                   Transfer)

REPORTS = {}


def report(code, title, *, perm=None, filters=("section", "category", "date_from", "date_to"), signatures=False):
    def wrap(fn):
        REPORTS[code] = {"code": code, "title": title, "perm": perm, "filters": list(filters), "fn": fn,
                         "signatures": signatures}
        return fn
    return wrap


def d(value):
    return value.strftime("%d-%m-%Y") if value else ""


def dt(value):
    return timezone.localtime(value).strftime("%d-%m-%Y %H:%M") if value else ""


def _scope(qs, user, params, section_field="section_id", category_field="product__category_id",
           date_field=None):
    from apps.inventory.views import physical_filters
    from apps.organization import rules as R

    ids = user.section_ids()
    stock = section_field == "section_id" and qs.model in (StockBalance, StockMovement)
    if stock:
        # 1.7.0: stock compartido (sin sección) visible según la autorización del producto; el filtro «sección»
        # de existencias incluye lo reservado y lo compartido que esa sección puede usar; en movimientos usa la
        # sección consumidora registrada (los anteriores a 1.7.0 se ubican por la sección de su stock).
        is_mov = qs.model is StockMovement
        if ids is not None:
            qs = qs.filter(R.stock_scope_q(user, movements=is_mov))
        if params.get("section"):
            sid = params["section"]
            qs = qs.filter(Q(consumer_section_id=sid) | Q(consumer_section__isnull=True, section_id=sid)) if is_mov \
                else qs.filter(R.section_stock_q(sid))
        qs = physical_filters(qs, params)
        if params.get("reservation") == "shared":
            qs = qs.filter(section__isnull=True)
        elif params.get("reservation") == "reserved":
            qs = qs.filter(section__isnull=False)
    else:
        if ids is not None:
            qs = qs.filter(**{f"{section_field}__in": ids})
        if params.get("section"):
            qs = qs.filter(**{section_field: params["section"]})
    if params.get("category") and category_field:
        qs = qs.filter(**{category_field: params["category"]})
    if date_field:
        if params.get("date_from"):
            qs = qs.filter(**{f"{date_field}__date__gte": params["date_from"]})
        if params.get("date_to"):
            qs = qs.filter(**{f"{date_field}__date__lte": params["date_to"]})
    return qs


def _balances(user, params):
    return _scope(StockBalance.objects.filter(quantity__gt=0).select_related(
        "product__unit", "lot", "section", "location"), user, params).order_by("section__name", "product__name",
                                                                             "lot__expiry_date")


STOCK_COLS = ["Sección", "Código", "Producto", "Lote", "Vencimiento", "Estado", "Ubicación", "Cantidad", "Unidad"]
SHARED = "Compartido"
UNDETERMINED = "No determinada"


def sec(obj):
    """Sección reservada de un saldo o movimiento; «Compartido» si el stock no está reservado (1.7.0)."""
    return obj.section.name if obj.section_id else SHARED


def consumer(m):
    """Sección consumidora registrada. Los movimientos anteriores a 1.7.0 no la tienen: no se infiere."""
    if m.consumer_section_id:
        return m.consumer_section.name
    return f"{UNDETERMINED} (stock de {m.section.name})" if m.section_id else UNDETERMINED


def consumer_label():
    from django.db.models import CharField, Value
    from django.db.models.functions import Coalesce, Concat

    return Coalesce("consumer_section__name",
                    Concat(Value(f"{UNDETERMINED} (stock de "), "section__name", Value(")"), output_field=CharField()),
                    Value(UNDETERMINED), output_field=CharField())


def _stock_row(b):
    return [sec(b), b.product.internal_code, b.product.name, b.lot.lot_number, d(b.lot.effective_expiry),
            "Vencido" if b.lot.is_expired else b.lot.get_quality_status_display(), b.location.code, b.quantity,
            b.product.unit.name]


@report("inventory", "Inventario general", filters=("section", "category"))
def inventory(user, params):
    return STOCK_COLS, [_stock_row(b) for b in _balances(user, params)]


@report("inventory_valued", "Inventario valorizado", perm="products.view_prices", filters=("section", "category"))
def inventory_valued(user, params):
    """Valor por lote en su moneda y convertido a la moneda principal con el tipo de cambio vigente hoy."""
    from apps.catalog.models import Rates

    rates = Rates()
    rows, totals, main_total, missing = [], {}, Decimal(0), set()
    for b in _balances(user, params):
        value = b.quantity * b.lot.unit_price if b.lot.unit_price is not None else None
        converted = rates.to_main(value, b.lot.currency)
        if value is not None:
            totals[b.lot.currency] = totals.get(b.lot.currency, Decimal(0)) + value
            if converted is None:
                missing.add(b.lot.currency)
            else:
                main_total += converted
        rows.append([sec(b), b.product.internal_code, b.product.name, b.lot.lot_number, b.quantity,
                     b.lot.unit_price, value, b.lot.currency,
                     converted.quantize(Decimal("0.01")) if converted is not None else None])
    for currency, total in sorted(totals.items()):
        rows.append(["TOTAL", "", "", "", "", "", total, currency, ""])
    rows.append(["TOTAL", "", "", "", "", "", "", rates.main, main_total.quantize(Decimal("0.01"))])
    if missing:
        rows.append(["Sin tipo de cambio: " + ", ".join(sorted(missing)), "", "", "", "", "", "", "", ""])
    return ["Sección", "Código", "Producto", "Lote", "Cantidad", "Precio unitario", "Valor", "Moneda",
            f"Valor en {rates.main}"], rows


@report("expiring", "Reactivos próximos a vencer", filters=("section", "category", "days"))
def expiring(user, params):
    days = int(params.get("days") or SystemSetting.get("expiry_alert_days"))
    today = timezone.localdate()
    rows = [_stock_row(b) + [b.lot.days_to_expiry] for b in _balances(user, params)
            if b.lot.days_to_expiry is not None and 0 <= b.lot.days_to_expiry <= days]
    return STOCK_COLS + ["Días restantes"], sorted(rows, key=lambda r: r[-1])


@report("expired", "Reactivos vencidos con existencias", filters=("section", "category"))
def expired(user, params):
    rows = [_stock_row(b) + [-b.lot.days_to_expiry] for b in _balances(user, params) if b.lot.is_expired]
    return STOCK_COLS + ["Días vencido"], rows


@report("below_min", "Productos bajo stock mínimo", filters=("category",))
def below_min(user, params):
    from apps.catalog.models import Product

    balances = _scope(StockBalance.objects.all(), user, {})
    stock = {r["product_id"]: r["t"] for r in balances.values("product_id").annotate(t=Sum("quantity"))}
    products = Product.objects.filter(is_active=True, min_stock__gt=0).select_related("unit", "category").prefetch_related(
        "productsupplier_set__supplier")
    if params.get("category"):
        products = products.filter(Q(category_id=params["category"]) | Q(category__parent_id=params["category"]))
    rows = []
    for p in products:
        total = stock.get(p.id) or Decimal(0)
        if total < p.min_stock:
            supplier = p.get_preferred_supplier()
            lead = supplier.lead_time_days if supplier else None
            rows.append([p.internal_code, p.name, str(p.category or ""), total, p.min_stock, p.min_stock - total,
                         p.unit.name, str(supplier) if supplier else "", f"{lead} días" if lead is not None else "No configurado"])
    return ["Código", "Producto", "Categoría", "Stock", "Mínimo", "Faltante", "Unidad", "Proveedor preferente",
            "Tiempo de reposición"], rows


@report("catalog", "Catálogo de reactivos", perm="products.view", filters=("category",))
def catalog(user, params):
    """Exportación del catálogo con sus relaciones (marca, proveedores, temperatura, equipos y metodologías)."""
    from apps.catalog.models import Product

    products = Product.objects.select_related("unit", "category__parent", "brand", "storage_temperature",
                                              "default_location").prefetch_related(
        "productsupplier_set__supplier", "equipment", "methodologies", "sections").order_by("name")
    if params.get("category"):
        products = products.filter(Q(category_id=params["category"]) | Q(category__parent_id=params["category"]))
    rows = []
    for p in products:
        links = list(p.productsupplier_set.all())
        pref = p.get_preferred_supplier()
        lead = pref.lead_time_days if pref else None
        cat, sub = (p.category.parent, p.category) if p.category_id and p.category.parent_id else (p.category, None)
        rows.append([p.internal_code, p.name, p.catalog_number, str(cat or ""), str(sub or ""),
                     p.brand.name if p.brand_id else "", "; ".join(str(link.supplier) for link in links),
                     str(pref) if pref else "", f"{lead} días" if lead is not None else "No configurado",
                     p.storage_temperature.label if p.storage_temperature_id else "",
                     "; ".join(o.label for o in p.equipment.all()), "; ".join(o.label for o in p.methodologies.all()),
                     p.min_stock, p.max_stock if p.max_stock is not None else "", "Activo" if p.is_active else "Inactivo"])
    return ["Código", "Nombre", "Referencia", "Categoría", "Subcategoría", "Marca", "Proveedores", "Preferente",
            "Reposición", "Temperatura", "Equipos", "Metodologías", "Mínimo", "Máximo", "Estado"], rows


MOVE_COLS = ["Fecha", "Tipo", "Sección", "Código", "Producto", "Lote", "Ubicación", "Cantidad", "Stock anterior",
             "Stock posterior", "Motivo", "Usuario", "Observaciones"]


def _movements(user, params, **extra):
    return _scope(StockMovement.objects.filter(**extra).select_related(
        "product", "lot", "section", "consumer_section", "location", "user"), user, params,
        date_field="created_at").order_by("created_at")


def _move_row(m):
    return [dt(m.created_at), m.get_type_display(),
            consumer(m) if m.type in (StockMovement.Type.OUT, StockMovement.Type.REVERSAL) else sec(m),
            m.product.internal_code, m.product.name,
            m.lot.lot_number, m.location.code, m.quantity, m.balance_before, m.balance_after, m.reason_label,
            m.user.username, m.justification or m.notes]


@report("receipts", "Historial de ingresos")
def receipts(user, params):
    return MOVE_COLS, [_move_row(m) for m in _movements(user, params, type=StockMovement.Type.IN)]


@report("issues", "Historial de egresos")
def issues(user, params):
    return MOVE_COLS, [_move_row(m) for m in _movements(user, params, type=StockMovement.Type.OUT)]


@report("adjustments", "Ajustes de inventario", signatures=True)
def adjustments(user, params):
    return MOVE_COLS, [_move_row(m) for m in _movements(user, params, type=StockMovement.Type.ADJUSTMENT)]


def net_consumption(user, params):
    """Egresos netos de sus reversiones (cantidades positivas)."""
    return _scope(StockMovement.objects.filter(
        Q(type=StockMovement.Type.OUT) | Q(type=StockMovement.Type.REVERSAL, reverses__type=StockMovement.Type.OUT)),
        user, params, date_field="created_at").annotate(csec=consumer_label())


@report("monthly_consumption", "Consumo mensual por producto")
def monthly_consumption(user, params):
    from django.db.models.functions import TruncMonth

    rows = (net_consumption(user, params).annotate(m=TruncMonth("created_at"))
            .values("m", "product__internal_code", "product__name", "csec")
            .annotate(t=Sum("quantity")).order_by("m", "product__name"))
    return ["Mes", "Sección", "Código", "Producto", "Consumo"], [
        [timezone.localtime(r["m"]).strftime("%m-%Y"), r["csec"], r["product__internal_code"],
         r["product__name"], -r["t"]] for r in rows if r["t"]]


@report("consumption_by_user", "Consumo por usuario")
def consumption_by_user(user, params):
    from django.db.models.functions import Coalesce

    # Una reversión descuenta del usuario que hizo el egreso original, no de quien la registró.
    rows = (net_consumption(user, params).annotate(actor=Coalesce("reverses__user__username", "user__username"))
            .values("actor", "product__name").annotate(t=Sum("quantity")).order_by("actor", "product__name"))
    return ["Usuario", "Producto", "Consumo"], [[r["actor"], r["product__name"], -r["t"]] for r in rows if r["t"]]


@report("consumption_by_equipment", "Consumo por equipo o metodología", filters=("section", "category", "date_from", "date_to"))
def consumption_by_equipment(user, params):
    """Egresos netos agrupados por el equipo o metodología indicado al consumir (la reversión hereda el del egreso)."""
    rows = (net_consumption(user, params).values("equipment__label", "csec", "product__name")
            .annotate(t=Sum("quantity")).order_by("equipment__label", "csec", "product__name"))
    return ["Equipo o metodología", "Sección", "Producto", "Consumo"], [
        [r["equipment__label"] or "Sin indicar", r["csec"], r["product__name"], -r["t"]] for r in rows if r["t"]]


@report("losses", "Pérdidas económicas", perm="products.view_prices")
def losses(user, params):
    """Bajas (vencimiento, deterioro, derrame, pérdida) valorizadas al precio del lote, netas de reversiones."""
    qs = net_consumption(user, params).filter(reason__behavior__disposal=True).select_related(
        "product", "lot", "section", "consumer_section", "user")
    rows, totals = [], {}
    for m in qs.order_by("created_at"):
        value = -m.quantity * m.unit_price if m.unit_price is not None else None
        if value is not None:
            totals[m.currency] = totals.get(m.currency, Decimal(0)) + value
        rows.append([dt(m.created_at), consumer(m), m.product.name, m.lot.lot_number, m.reason_label, -m.quantity,
                     value, m.currency, m.user.username])
    for currency, total in sorted(totals.items()):
        rows.append(["TOTAL", "", "", "", "", "", total, currency, ""])
    return ["Fecha", "Sección", "Producto", "Lote", "Motivo", "Cantidad", "Valor", "Moneda", "Usuario"], rows


@report("transfers", "Transferencias", filters=("section", "date_from", "date_to"))
def transfers(user, params):
    qs = Transfer.objects.select_related("origin_section", "dest_section", "requested_by", "dispatched_by",
                                         "received_by").prefetch_related("items__product", "items__lot")
    ids = user.section_ids()
    if ids is not None:
        qs = qs.filter(Q(origin_section_id__in=ids) | Q(dest_section_id__in=ids))
    if params.get("section"):
        qs = qs.filter(Q(origin_section_id=params["section"]) | Q(dest_section_id=params["section"]))
    if params.get("date_from"):
        qs = qs.filter(created_at__date__gte=params["date_from"])
    if params.get("date_to"):
        qs = qs.filter(created_at__date__lte=params["date_to"])
    rows = []
    for t in qs.order_by("created_at"):
        for i in t.items.all():
            rows.append([t.number, dt(t.created_at), t.get_status_display(), t.origin_section.name,
                         t.dest_section.name, i.product.name, i.lot.lot_number, i.quantity, t.requested_by.username,
                         t.dispatched_by.username if t.dispatched_by else "",
                         t.received_by.username if t.received_by else ""])
    return ["N.º", "Fecha", "Estado", "Origen", "Destino", "Producto", "Lote", "Cantidad", "Solicitó", "Entregó",
            "Recibió"], rows


@report("lot_traceability", "Trazabilidad completa por lote", filters=("lot",), signatures=True)
def lot_traceability(user, params):
    if not params.get("lot"):
        return MOVE_COLS, []
    return MOVE_COLS, [_move_row(m) for m in _movements(user, {}, lot_id=params["lot"])]


@report("lot_evaluations", "Evaluación y liberación de lotes", filters=("date_from", "date_to"), signatures=True)
def lot_evaluations(user, params):
    qs = QualityEvaluation.objects.select_related("lot__product", "evaluator", "reviewed_by")
    ids = user.section_ids()
    if ids is not None:
        from apps.organization import rules as R

        qs = qs.filter(lot__in=StockBalance.objects.filter(R.stock_scope_q(user)).values("lot_id"))
    if params.get("date_from"):
        qs = qs.filter(evaluated_at__gte=params["date_from"])
    if params.get("date_to"):
        qs = qs.filter(evaluated_at__lte=params["date_to"])
    return ["N.º", "Fecha", "Producto", "Lote", "Metodología", "Conclusión", "Estado", "Responsable", "Revisó"], [
        [e.number, d(e.evaluated_at), e.lot.product.name, e.lot.lot_number, e.methodology, e.conclusion,
         e.get_status_display(), e.evaluator.username, e.reviewed_by.username if e.reviewed_by else ""]
        for e in qs.order_by("evaluated_at")]


@report("physical_inventory", "Conciliación de inventario físico", filters=("section", "date_from", "date_to"),
        signatures=True)
def physical_inventory(user, params):
    qs = _scope(PhysicalInventoryItem.objects.exclude(inventory__status="cancelled").select_related(
        "inventory__section", "product", "lot", "location"), user, params, section_field="inventory__section_id",
        category_field=None, date_field="inventory__created_at")
    return ["Inventario", "Estado", "Sección", "Ubicación", "Producto", "Lote", "Teórico", "Contado", "Diferencia",
            "Justificación"], [
        [i.inventory.number, i.inventory.get_status_display(),
         i.inventory.section.name if i.inventory.section_id else "Todas", i.location.code,
         i.product.name, i.lot.lot_number, i.expected_quantity, i.final_quantity, i.difference, i.justification]
        for i in qs.order_by("inventory__created_at", "location__code")]


@report("purchase_requests", "Solicitudes de compra", perm="purchasing.history",
        filters=("section", "category", "user", "supplier", "date_from", "date_to"))
def purchase_requests(user, params):
    from apps.purchasing import stats
    return stats.report_rows(user, params)


@report("purchase_stats", "Estadísticas de solicitudes de compra", perm="purchasing.history",
        filters=("section", "category", "user", "supplier", "date_from", "date_to"))
def purchase_stats(user, params):
    from apps.purchasing import stats
    return stats.summary_rows(user, params)


@report("user_audit", "Auditoría de usuarios", perm="audit.view", filters=("date_from", "date_to"))
def user_audit(user, params):
    qs = AuditLog.objects.all()
    if params.get("date_from"):
        qs = qs.filter(created_at__date__gte=params["date_from"])
    if params.get("date_to"):
        qs = qs.filter(created_at__date__lte=params["date_to"])
    return ["Fecha", "Usuario", "Acción", "Entidad", "Registro", "Cambios", "Detalle", "IP"], [
        [dt(a.created_at), a.username, a.action, a.entity, a.object_repr,
         "; ".join(f"{k}: {v[0]} → {v[1]}" for k, v in (a.changes or {}).items()), a.detail, a.ip_address or ""]
        for a in qs.order_by("created_at")[:20000]]


# --------------------------------------------------------------------------- informes diseñados por el usuario

def _custom_spec(defn):
    from apps.custom import builder

    def fn(user, params):
        return builder.run(defn.source, user, columns=defn.columns, filters=defn.filters, group_by=defn.group_by,
                           aggregates=defn.aggregates, order_by=defn.order_by, params=params)

    return {"code": defn.code, "title": defn.name, "perm": defn.perm or None, "fn": fn, "signatures": defn.signatures,
            "filters": ["section", "category", "date_from", "date_to"], "custom": True,
            "description": defn.description, "orientation": defn.orientation}


def get_report(code):
    spec = REPORTS.get(code)
    if spec is not None:
        return spec
    from apps.custom.models import ReportDefinition
    defn = ReportDefinition.objects.filter(code=code, is_active=True).first()
    return _custom_spec(defn) if defn else None


def all_reports():
    from apps.custom.models import ReportDefinition
    return list(REPORTS.values()) + [_custom_spec(d) for d in ReportDefinition.objects.filter(is_active=True)]
