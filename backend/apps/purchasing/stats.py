"""Estadísticas de solicitudes de compra. Los montos se agrupan por moneda: nunca se suman monedas distintas.
Si hay tipos de cambio configurados, se agrega además el total convertido a la moneda principal."""
import datetime
from collections import defaultdict
from decimal import Decimal

from django.utils import timezone

from apps.core.exceptions import BusinessError

from . import workflow
from .models import PurchaseOrderAllocation, PurchaseRequest, PurchaseRequestEvent

S = PurchaseRequest.Status
KEYS = ("date_from", "date_to", "section", "user", "supplier", "category")


def params(query):
    out = {}
    for key in KEYS:
        value = query.get(key)
        if value in (None, ""):
            continue
        try:
            out[key] = datetime.date.fromisoformat(value) if key.startswith("date_") else int(value)
        except ValueError:
            raise BusinessError(f"Filtro no válido: {key}.")
    return out


def scoped(user, p):
    qs = workflow.visible_requests(user).exclude(status=S.DRAFT).select_related("section", "requested_by",
                                                                                  "rejection_reason")
    if p.get("date_from"):
        qs = qs.filter(created_at__date__gte=p["date_from"])
    if p.get("date_to"):
        qs = qs.filter(created_at__date__lte=p["date_to"])
    if p.get("section"):
        qs = qs.filter(section_id=p["section"])
    if p.get("user"):
        qs = qs.filter(requested_by_id=p["user"])
    if p.get("supplier"):
        qs = qs.filter(items__suggested_supplier_id=p["supplier"]) | qs.filter(
            items__allocations__order_item__order__supplier_id=p["supplier"])
    if p.get("category"):
        qs = qs.filter(items__product__category_id=p["category"])
    return qs.distinct()


def _hours(a, b):
    return (b - a).total_seconds() / 3600 if a and b else None


def _avg(values):
    values = [v for v in values if v is not None]
    return round(sum(values) / len(values), 1) if values else None


def overview(user, p):
    reqs = list(scoped(user, p).prefetch_related("items__product"))
    ids = [r.pk for r in reqs]
    approved_states = set(PurchaseRequest.APPROVED_STATES) | {S.IN_PURCHASING, S.ORDERED, S.PARTIALLY_RECEIVED,
                                                              S.RECEIVED, S.COMPLETED}
    by_section, by_user = defaultdict(lambda: defaultdict(int)), defaultdict(lambda: defaultdict(int))
    requested_amount, approved_amount = defaultdict(Decimal), defaultdict(Decimal)
    products = defaultdict(lambda: {"name": "", "requests": 0, "requested": Decimal(0), "approved": Decimal(0),
                                    "received": Decimal(0)})
    reasons = defaultdict(int)
    approval_times, purchase_times = [], []
    events = defaultdict(dict)
    for e in PurchaseRequestEvent.objects.filter(request_id__in=ids).order_by("created_at"):
        events[e.request_id].setdefault(e.action, e.created_at)
    received = defaultdict(Decimal)
    for a in PurchaseOrderAllocation.objects.filter(request_item__request_id__in=ids):
        received[a.request_item_id] += a.received_quantity
    now = timezone.now()
    overdue_h = workflow.get_settings()["dashboard"]["overdue_hours"]
    overdue, urgent = 0, 0
    for r in reqs:
        approved = r.status in approved_states
        rejected = r.status == S.REJECTED
        for bucket in (by_section[r.section.name], by_user[r.requested_by.get_full_name() or r.requested_by.username]):
            bucket["total"] += 1
            bucket["approved"] += approved
            bucket["rejected"] += rejected
            bucket["pending"] += r.status in PurchaseRequest.AWAITING
        if r.priority == "urgent":
            urgent += 1
        if r.status in PurchaseRequest.AWAITING and (workflow.waiting_hours(r, now) or 0) >= overdue_h:
            overdue += 1
        if rejected and r.rejection_reason_id:
            reasons[r.rejection_reason.label] += 1
        ev = events[r.pk]
        if r.resolved_at and (approved or rejected):
            approval_times.append(_hours(r.submitted_at, r.resolved_at))
        decided = ev.get("approved") or ev.get("approved_partial")
        ordered = ev.get("status_ordered")
        if decided and ordered:
            purchase_times.append(_hours(decided, ordered))
        for i in r.items.all():
            if i.unit_price is not None:
                requested_amount[r.currency] += i.quantity * i.unit_price
                if approved:
                    approved_amount[r.currency] += i.authorized_quantity * i.unit_price
            key = i.product_id or f"nuevo:{i.new_product_name.lower()}"
            row = products[key]
            row["name"] = i.display_name
            row["code"] = i.product.internal_code if i.product_id else "Nuevo"
            row["requests"] += 1
            row["requested"] += i.quantity
            row["approved"] += i.authorized_quantity if approved else Decimal(0)
            row["received"] += received.get(i.pk, Decimal(0))
    decided_total = sum(1 for r in reqs if r.status in approved_states or r.status == S.REJECTED)
    approved_total = sum(1 for r in reqs if r.status in approved_states)

    def money(d):
        return [{"currency": c, "amount": a} for c, a in sorted(d.items())]

    converted = None
    try:
        from apps.catalog.models import Rates
        rates = Rates()
        req_main = [rates.to_main(a, c) for c, a in requested_amount.items()]
        app_main = [rates.to_main(a, c) for c, a in approved_amount.items()]
        if requested_amount and None not in req_main and None not in app_main:
            converted = {"currency": rates.main, "requested": sum(req_main, Decimal(0)),
                         "approved": sum(app_main, Decimal(0))}
    except Exception:  # noqa: BLE001 — sin tipos de cambio: solo montos por moneda
        converted = None
    rows = lambda d: [{"name": k, **v} for k, v in sorted(d.items(), key=lambda kv: -kv[1]["total"])]  # noqa: E731
    return {
        "total": len(reqs), "approved": approved_total, "rejected": sum(1 for r in reqs if r.status == S.REJECTED),
        "pending": sum(1 for r in reqs if r.status in PurchaseRequest.AWAITING),
        "approval_rate": round(100 * approved_total / decided_total, 1) if decided_total else None,
        "avg_approval_hours": _avg(approval_times), "avg_purchase_hours": _avg(purchase_times),
        "overdue": overdue, "overdue_hours": overdue_h, "urgent": urgent,
        "requested_amount": money(requested_amount), "approved_amount": money(approved_amount),
        "converted": converted, "by_section": rows(by_section), "by_user": rows(by_user),
        "top_products": sorted(products.values(), key=lambda x: (-x["requests"], -x["requested"]))[:15],
        "rejection_reasons": [{"reason": k, "count": v} for k, v in sorted(reasons.items(), key=lambda kv: -kv[1])],
        "differences": [p for p in sorted(products.values(), key=lambda x: x["name"])
                        if p["requested"] != p["approved"] or p["approved"] != p["received"]][:50],
    }


def report_rows(user, p):
    """Filas del informe «Solicitudes de compra» (una por producto solicitado)."""
    out = []
    received = defaultdict(Decimal)
    reqs = list(scoped(user, p).prefetch_related("items__product", "items__suggested_supplier").order_by("created_at"))
    for a in PurchaseOrderAllocation.objects.filter(request_item__request__in=reqs):
        received[a.request_item_id] += a.received_quantity
    for r in reqs:
        hours = _hours(r.submitted_at, r.resolved_at) if r.resolved_at else None
        for i in r.items.all():
            if p.get("category") and (not i.product_id or i.product.category_id != p["category"]):
                continue
            out.append([r.number, timezone.localtime(r.created_at).strftime("%d-%m-%Y %H:%M"), r.section.name,
                        r.requested_by.username, r.get_priority_display(), r.get_status_display(),
                        i.product.internal_code if i.product_id else "Nuevo", i.display_name,
                        str(i.suggested_supplier) if i.suggested_supplier_id else "", i.quantity,
                        i.authorized_quantity, received.get(i.pk, Decimal(0)), r.currency, i.unit_price,
                        (i.quantity * i.unit_price) if i.unit_price is not None else None,
                        round(hours, 1) if hours is not None else None,
                        r.rejection_reason.label if r.rejection_reason_id else ""])
    return ["N.º", "Fecha", "Sección", "Solicitó", "Prioridad", "Estado", "Código", "Producto", "Proveedor sugerido",
            "Solicitado", "Aprobado", "Recibido", "Moneda", "Precio unit. est.", "Subtotal est.",
            "Horas hasta resolución", "Motivo de rechazo"], out


def summary_rows(user, p):
    data = overview(user, p)
    rows = [["Solicitudes", data["total"]], ["Aprobadas", data["approved"]], ["Rechazadas", data["rejected"]],
            ["Pendientes", data["pending"]], ["Porcentaje de aprobación", data["approval_rate"]],
            ["Tiempo promedio de aprobación (h)", data["avg_approval_hours"]],
            ["Tiempo promedio de gestión de compras (h)", data["avg_purchase_hours"]],
            [f"Pendientes más de {data['overdue_hours']} h", data["overdue"]], ["Urgentes", data["urgent"]]]
    rows += [[f"Monto solicitado {m['currency']}", m["amount"]] for m in data["requested_amount"]]
    rows += [[f"Monto aprobado {m['currency']}", m["amount"]] for m in data["approved_amount"]]
    rows += [[f"Sección {s['name']}: total / aprobadas / rechazadas",
              f"{s['total']} / {s['approved']} / {s['rejected']}"] for s in data["by_section"]]
    rows += [[f"Usuario {s['name']}: total / aprobadas / rechazadas",
              f"{s['total']} / {s['approved']} / {s['rejected']}"] for s in data["by_user"]]
    rows += [[f"Motivo de rechazo: {r['reason']}", r["count"]] for r in data["rejection_reasons"]]
    return ["Indicador", "Valor"], rows
