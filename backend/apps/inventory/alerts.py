"""Generación de alertas internas. Es idempotente: cada hecho se notifica una vez por usuario
(o una vez por umbral de vencimiento / por semana en el caso del stock bajo)."""
import datetime

from django.contrib.auth import get_user_model
from django.db.models import Sum
from django.utils import timezone

from apps.catalog.models import Product
from apps.core.models import Notification, Section, SystemSetting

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


def generate_alerts():
    today = timezone.localdate()
    alert_days = int(SystemSetting.get("expiry_alert_days"))
    week = "{}-{:02d}".format(*today.isocalendar()[:2])
    by_section, global_alerts = {}, []  # sección → alertas; alertas de producto (no ligadas a una sección)

    def add(section_id, *alert):
        by_section.setdefault(section_id, []).append(alert)

    balances = (StockBalance.objects.filter(quantity__gt=0, section__is_active=True)
                .select_related("lot__product", "location"))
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
                f"unreleased:{lot.pk}")
        if lot.quality_status in (Lot.Quality.REJECTED, Lot.Quality.WITHDRAWN):
            add(b.section_id, "lot_blocked", "critical", f"Lote {lot.get_quality_status_display().lower()} con existencias: {name}",
                "Retire las existencias y regístrelas como baja.", f"/inventario?search={lot.internal_code}",
                f"blocked:{lot.pk}:{lot.quality_status}")
        if days is None:
            continue
        if days < 0:
            add(b.section_id, "expired", "critical", f"Reactivo vencido con existencias: {name}",
                f"Venció el {lot.effective_expiry:%d-%m-%Y}.", f"/inventario?search={lot.internal_code}",
                f"expired:{lot.pk}")
        elif days <= alert_days:
            bucket = next((t for t in THRESHOLDS if days <= t), alert_days)
            add(b.section_id, "expiring", "warning", f"Vence en {days} día(s): {name}",
                f"Fecha de vencimiento: {lot.effective_expiry:%d-%m-%Y}.", f"/inventario?search={lot.internal_code}",
                f"expiring:{lot.pk}:{bucket}")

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

    stock = {r["product_id"]: r["t"] for r in StockBalance.objects.values("product_id").annotate(t=Sum("quantity"))}
    for p in Product.objects.filter(is_active=True, min_stock__gt=0).prefetch_related("sections"):
        total = stock.get(p.id) or 0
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
