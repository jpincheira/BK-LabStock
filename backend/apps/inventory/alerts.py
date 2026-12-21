"""Generación de alertas internas. Es idempotente: cada hecho se notifica una vez por usuario
(o una vez por umbral de vencimiento / por semana en el caso del stock bajo)."""
import datetime

from django.contrib.auth import get_user_model
from django.db.models import Q, Sum
from django.db.models.functions import Coalesce
from django.utils import timezone

from apps.catalog.models import Product
from apps.core.models import Notification, Section, SystemSetting

from . import availability
from .models import Lot, OpenedReagent, StockBalance, Transfer

THRESHOLDS = (1, 7, 15, 30, 60, 90, 180)


def _recipients():
    """Usuarios activos que reciben alertas, con sus secciones accesibles (None = todas)."""
    User = get_user_model()
    out = []
    for user in User.objects.filter(is_active=True).prefetch_related("roles", "sections", "responsible_sections"):
        responsible = {s.id for s in user.responsible_sections.all()}
        if user.has_code("alerts.receive"):
            ids = user.section_ids()
            out.append((user, None if ids is None else set(ids) | responsible))
        elif responsible:
            out.append((user, responsible))
    return out


class AlertDays:
    """Anticipación de alerta de vencimiento: producto → categoría (y sus superiores) → sección → configuración."""

    def __init__(self):
        from apps.catalog.models import Category

        self.default = int(SystemSetting.get("expiry_alert_days"))
        self.categories = {c.id: (c.parent_id, c.expiry_alert_days) for c in Category.objects.all()}
        self.sections = dict(Section.objects.values_list("id", "expiry_alert_days"))

    def for_product(self, product, section_id=None):
        if product.expiry_alert_days is not None:
            return product.expiry_alert_days
        cat, seen = product.category_id, set()
        while cat and cat not in seen:
            seen.add(cat)
            parent, days = self.categories.get(cat, (None, None))
            if days is not None:
                return days
            cat = parent
        if section_id and self.sections.get(section_id) is not None:
            return self.sections[section_id]
        return self.default


    def max_days(self):
        from apps.catalog.models import Product

        values = [self.default, *(d for _, d in self.categories.values() if d is not None),
                  *(d for d in self.sections.values() if d is not None),
                  *Product.objects.filter(expiry_alert_days__isnull=False).values_list("expiry_alert_days", flat=True)]
        return max(values)

    def filter_expiring(self, balances, today):
        """Saldos cuyo lote vence dentro de la anticipación que le corresponde (por producto, categoría o sección)."""
        horizon = today + datetime.timedelta(days=self.max_days())
        candidates = availability.dated(balances).filter(valid_until__gte=today, valid_until__lte=horizon) \
            .select_related("lot__product")
        ids = [b.pk for b in candidates
               if (b.lot.effective_expiry - today).days <= self.for_product(b.lot.product, b.section_id)]
        return availability.dated(balances).filter(pk__in=ids)


def unusual_consumption(today):
    """Consumo de los últimos 7 días muy superior a lo habitual (12 semanas anteriores) por producto y sección.
    Criterio: al menos 4 semanas con consumo en el historial, y consumo actual > máx(2 × promedio,
    promedio + 3 desviaciones estándar) y ≥ 2 unidades."""
    import statistics

    from django.db.models import Q
    from django.db.models.functions import TruncWeek

    from .models import StockMovement

    start = timezone.make_aware(datetime.datetime.combine(today - datetime.timedelta(days=7 * 13), datetime.time()))
    split = timezone.make_aware(datetime.datetime.combine(today - datetime.timedelta(days=6), datetime.time()))
    moves = StockMovement.objects.filter(
        Q(type=StockMovement.Type.OUT) | Q(type=StockMovement.Type.REVERSAL, reverses__type=StockMovement.Type.OUT),
        created_at__gte=start)
    history = {}
    # 1.7.0: el consumo se atribuye a la sección consumidora registrada; en movimientos anteriores, a su sección.
    moves = moves.annotate(sec=Coalesce("consumer_section_id", "section_id")).filter(sec__isnull=False)
    for r in (moves.filter(created_at__lt=split).annotate(w=TruncWeek("created_at"))
              .values("product_id", "sec", "w").annotate(t=Sum("quantity"))):
        history.setdefault((r["product_id"], r["sec"]), []).append(-r["t"])
    out = []
    for r in moves.filter(created_at__gte=split).values("product_id", "sec", "product__name").annotate(t=Sum("quantity")):
        current = -r["t"]
        weeks = [w for w in history.get((r["product_id"], r["sec"]), []) if w > 0]
        if len(weeks) < 4 or current < 2:
            continue
        values = weeks + [0] * (12 - len(weeks))  # semanas sin consumo cuentan como cero
        mean, sd = statistics.mean(values), statistics.pstdev(values)
        if current > max(2 * mean, mean + 3 * sd):
            out.append((r["sec"], r["product_id"], r["product__name"], current, mean))
    return out


def generate_alerts():
    today = timezone.localdate()
    days_for = AlertDays()
    week = "{}-{:02d}".format(*today.isocalendar()[:2])
    by_section, global_alerts = {}, []  # sección → alertas; alertas de producto (no ligadas a una sección)

    def add(section_id, *alert, product=None):
        if section_id is None:
            # Stock compartido (1.7.0): la alerta llega a las secciones autorizadas por el producto (vacío = todas).
            if product is not None:
                global_alerts.append(({s.id for s in product.sections.all()}, alert))
            return
        by_section.setdefault(section_id, []).append(alert)

    balances = (StockBalance.objects.filter(Q(section__isnull=True) | Q(section__is_active=True), quantity__gt=0)
                .select_related("lot__product", "location").prefetch_related("lot__product__sections"))
    seen = set()
    for b in balances:
        lot = b.lot
        if (lot.pk, b.section_id) in seen:
            continue
        seen.add((lot.pk, b.section_id))
        name = f"{lot.product.name} · lote {lot.lot_number}"
        days = lot.days_to_expiry
        if lot.quality_status in Lot.UNRELEASED:
            add(b.section_id, "lot_unreleased", "info", f"Lote pendiente de liberación: {name}",
                f"Estado: {lot.get_quality_status_display()}.", f"/lotes?search={lot.internal_code}",
                f"unreleased:{lot.pk}", product=lot.product)
        if lot.quality_status in (Lot.Quality.REJECTED, Lot.Quality.WITHDRAWN):
            add(b.section_id, "lot_blocked", "critical", f"Lote {lot.get_quality_status_display().lower()} con existencias: {name}",
                "Retire las existencias y regístrelas como baja.", f"/inventario?search={lot.internal_code}",
                f"blocked:{lot.pk}:{lot.quality_status}", product=lot.product)
        if days is None:
            continue
        if days < 0:
            add(b.section_id, "expired", "critical", f"Reactivo vencido con existencias: {name}",
                f"Venció el {lot.effective_expiry:%d-%m-%Y}.", f"/inventario?search={lot.internal_code}",
                f"expired:{lot.pk}", product=lot.product)
        elif days <= (limit := days_for.for_product(lot.product, b.section_id)):
            bucket = next((t for t in THRESHOLDS if days <= t), limit)
            add(b.section_id, "expiring", "warning", f"Vence en {days} día(s): {name}",
                f"Fecha de vencimiento: {lot.effective_expiry:%d-%m-%Y}.", f"/inventario?search={lot.internal_code}",
                f"expiring:{lot.pk}:{bucket}", product=lot.product)

    for o in OpenedReagent.objects.filter(status=OpenedReagent.Status.IN_USE).select_related("lot", "product"):
        days = o.days_to_expiry
        if days is not None and days < 0:
            add(o.section_id, "opened_expired", "critical", f"Reactivo abierto vencido: {o.product.name} ({o.code})",
                f"Venció el {o.effective_expiry:%d-%m-%Y}. Descártelo.", "/abiertos", f"opened:{o.pk}:expired")
        elif days is not None and days <= 7:
            add(o.section_id, "opened_expiring", "warning", f"Reactivo abierto vence en {days} día(s): {o.product.name} ({o.code})",
                f"Vencimiento después de apertura: {o.effective_expiry:%d-%m-%Y}.", "/abiertos", f"opened:{o.pk}:soon")

    for t in Transfer.objects.filter(status__in=[Transfer.Status.REQUESTED, Transfer.Status.IN_TRANSIT]):
        if t.status == Transfer.Status.REQUESTED:
            add(t.origin_section_id, "transfer_pending", "info", f"Transferencia {t.number} pendiente de aprobación",
                f"Solicitada hacia {t.dest_section.name}.", "/transferencias", f"transfer:{t.pk}:requested")
        else:
            add(t.dest_section_id, "transfer_pending", "info", f"Transferencia {t.number} en tránsito",
                f"Enviada desde {t.origin_section.name}; pendiente de recepción.", "/transferencias",
                f"transfer:{t.pk}:in_transit")

    for section_id, product_id, name, current, mean in unusual_consumption(today):
        add(section_id, "unusual_consumption", "warning", f"Consumo inusual: {name}",
            f"Últimos 7 días: {current.normalize():f}; promedio semanal habitual: {mean:.1f}. "
            "Verifique si corresponde (aumento de demanda, pérdidas o registros erróneos).",
            f"/movimientos?product={product_id}", f"unusual:{product_id}:{section_id}:{week}")

    stock = availability.by_product(balances)
    # La planificación activa utiliza su propio corte. Evitar alertas adicionales por el mínimo estático.
    from .planning import managed_products, transit_quantities
    active = managed_products()
    transit = transit_quantities()
    for p in Product.objects.filter(is_active=True, min_stock__gt=0).exclude(pk__in=active).prefetch_related("sections"):
        total = (stock.get(p.id) or 0) + transit.get(p.id, 0)
        if total >= p.min_stock:
            continue
        sections = {s.id for s in p.sections.all()}
        if total <= 0:
            alert = ("out_of_stock", "critical", f"Sin stock: {p.name}", f"Stock mínimo: {p.min_stock.normalize():f}.",
                     f"/productos?search={p.internal_code}", f"out:{p.pk}:{week}")
        else:
            alert = ("low_stock", "warning", f"Stock bajo el mínimo: {p.name}",
                     f"Disponible {total.normalize():f}; mínimo {p.min_stock.normalize():f}.",
                     f"/productos?search={p.internal_code}", f"low:{p.pk}:{week}")
        global_alerts.append((sections, alert))

    rows = []
    for user, ids in _recipients():
        for section_id, alerts in by_section.items():
            if ids is None or section_id in ids:
                rows += [Notification(user=user, section_id=section_id, kind=k, severity=sev, title=title[:200],
                                      body=body, link=link, dedupe_key=key) for k, sev, title, body, link, key in alerts]
        for sections, (k, sev, title, body, link, key) in global_alerts:
            if ids is None or not sections or sections & ids:
                rows.append(Notification(user=user, kind=k, severity=sev, title=title[:200], body=body, link=link,
                                         dedupe_key=key))
    before = Notification.objects.count()
    Notification.objects.bulk_create(rows, ignore_conflicts=True)
    return Notification.objects.count() - before
