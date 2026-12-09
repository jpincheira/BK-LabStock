"""Automatizaciones sin código (36.13): evento → condición → acciones.

Protecciones: cada regla tiene un período de no repetición por objeto (`cooldown_hours`), una profundidad
máxima de encadenamiento (una acción que dispara otro evento) y los webhooks solo pueden apuntar a hosts
autorizados en la configuración. Toda ejecución queda registrada (ok, omitida o fallida)."""
import datetime
import json
import logging
import re
import threading
import urllib.request
from decimal import Decimal
from urllib.parse import urlparse

from django.db import transaction
from django.utils import timezone

from . import formula
from .models import AutomationExecution, AutomationRule, Task

log = logging.getLogger(__name__)
_state = threading.local()
MAX_DEPTH = 3

def _entity(obj):
    from .fields import ENTITY_MODELS
    if type(obj).__name__ == "CustomRecord":
        return obj.module.entity
    label = obj._meta.label
    return next((k for k, v in ENTITY_MODELS.items() if v == label), None)


def context_for(obj, extra=None):
    from .fields import build_context, definitions
    entity = _entity(obj) if obj is not None else None
    values = (obj.data if type(obj).__name__ == "CustomRecord" else getattr(obj, "custom", None)) or {} if obj is not None else {}
    ctx = build_context(definitions(entity) if entity else [], values, obj, extra)
    for k, v in values.items():
        ctx.setdefault(k, v)
    if obj is not None:
        ctx.setdefault("id", obj.pk)
        ctx["registro"] = str(obj)
    return ctx


def render_text(template, ctx):
    def sub(m):
        v = ctx.get(m.group(1).strip())
        if v is None:
            low = m.group(1).strip().lower()
            v = next((val for k, val in ctx.items() if k.lower() == low), "")
        if isinstance(v, Decimal):
            v = f"{v.normalize():f}"
        return str(v if v is not None else "")
    return re.sub(r"\{([^{}]+)\}", sub, template or "")


def _ref(obj):
    return f"{type(obj).__name__}:{obj.pk}" if obj is not None else ""


def fire(event, obj=None, user=None, extra=None, on_commit=True):
    """Dispara las reglas activas de un evento. Se ejecuta tras confirmar la transacción en curso."""
    if on_commit:
        transaction.on_commit(lambda: _fire(event, obj, user, extra))
    else:
        _fire(event, obj, user, extra)


def _fire(event, obj, user, extra):
    depth = getattr(_state, "depth", 0)
    if depth >= MAX_DEPTH:
        log.warning("Automatización omitida por encadenamiento excesivo (%s)", event)
        return
    rules = AutomationRule.objects.filter(is_active=True, event=event)
    if obj is not None and type(obj).__name__ == "CustomRecord":
        rules = [r for r in rules if r.module_id in (None, obj.module_id)]
    entity = _entity(obj) if obj is not None else None
    _state.depth = depth + 1
    try:
        for rule in rules:
            params = rule.params or {}
            if params.get("entity") and entity and params["entity"] != entity:
                continue
            if params.get("field") and (extra or {}).get("campo") not in (None, params["field"]):
                continue
            run_rule(rule, obj, user=user, extra=extra)
    finally:
        _state.depth = depth


def run_rule(rule, obj=None, user=None, extra=None, dedupe=None, dry_run=False):
    ref = _ref(obj)
    key = dedupe or f"{rule.event}:{ref}"
    if not dry_run and rule.cooldown_hours and AutomationExecution.objects.filter(
            rule=rule, dedupe_key=key, status__in=("ok", "failed"),
            created_at__gte=timezone.now() - datetime.timedelta(hours=rule.cooldown_hours)).exists():
        return None
    ctx = context_for(obj, extra)
    try:
        if not formula.check(rule.condition, ctx):
            return _log(rule, ref, key, "skipped", "La condición no se cumple.", dry_run)
    except formula.FormulaError as e:
        return _log(rule, ref, key, "failed", f"Condición inválida: {e}", dry_run)
    if dry_run:
        return {"status": "ok", "detail": "La condición se cumple; se ejecutarían: " +
                ", ".join(a.get("type", "?") for a in rule.actions or [])}
    done, errors = [], []
    for action in rule.actions or []:
        try:
            done.append(ACTIONS[action["type"]](rule, action, obj, ctx, user))
        except Exception as e:  # una acción fallida no impide las demás
            log.exception("Acción de automatización fallida")
            errors.append(f"{action.get('type')}: {e}")
    return _log(rule, ref, key, "failed" if errors and not done else "ok", "; ".join(filter(None, done + errors)), False)


def _log(rule, ref, key, status, detail, dry_run):
    if dry_run:
        return {"status": status, "detail": detail}
    return AutomationExecution.objects.create(rule=rule, event=rule.event, object_ref=ref, dedupe_key=key[:200],
                                              status=status, detail=detail[:2000])


# --------------------------------------------------------------------------- destinatarios

def recipients(rule, obj, action=None):
    from apps.accounts.models import User
    spec = {**(rule.recipients or {}), **((action or {}).get("recipients") or {})}
    users = set()
    if spec.get("users"):
        users |= set(User.objects.filter(pk__in=spec["users"], is_active=True))
    if spec.get("roles"):
        users |= set(User.objects.filter(roles__code__in=spec["roles"], is_active=True).distinct())
    if spec.get("perm"):
        users |= {u for u in User.objects.filter(is_active=True) if u.has_code(spec["perm"])}
    section_id = getattr(obj, "section_id", None)
    if spec.get("section_responsibles") and section_id:
        from apps.core.models import Section
        users |= set(Section.objects.get(pk=section_id).responsibles.filter(is_active=True))
    if spec.get("creator") and obj is not None:
        creator = getattr(obj, "created_by", None) or getattr(obj, "user", None)
        if creator is not None:
            users.add(creator)
    if section_id:
        users = {u for u in users if u.can_access_section(section_id)}
    emails = [e.strip() for e in re.split(r"[,;\s]+", spec.get("emails") or "") if e.strip()]
    return users, emails


# --------------------------------------------------------------------------- acciones

def _notify(rule, action, obj, ctx, user):
    from apps.core.models import Notification
    users, _ = recipients(rule, obj, action)
    title = render_text(action.get("title") or rule.name, ctx)[:200]
    body = render_text(action.get("message", ""), ctx)
    stamp = timezone.now().strftime("%Y%m%d%H%M%S%f")
    for u in users:
        Notification.objects.create(user=u, kind="automation", severity=action.get("severity", "info"), title=title,
                                    body=body, link=render_text(action.get("link", ""), ctx)[:200],
                                    section_id=getattr(obj, "section_id", None),
                                    dedupe_key=f"auto-{rule.pk}-{u.pk}-{stamp}"[:120])
    return f"notificación a {len(users)} usuario(s)"


def _email(rule, action, obj, ctx, user):
    from apps.core import mailer
    users, emails = recipients(rule, obj, action)
    to = sorted({u.email for u in users if u.email} | set(emails))
    if not to:
        return "correo sin destinatarios"
    attachments = []
    if action.get("report"):
        from apps.reports import service
        owner = rule.created_by or user
        title, data, ctype, filename, _ = service.render(action["report"], owner, action.get("filters") or {},
                                                         action.get("format", "pdf"), [])
        attachments.append((filename, data, ctype))
    mailer.send(kind="automation", to=to, subject=render_text(action.get("subject") or rule.name, ctx),
                body=render_text(action.get("message", ""), ctx), attachments=attachments)
    return f"correo a {len(to)} destinatario(s)"


def _purchase_request(rule, action, obj, ctx, user):
    from apps.core.models import Section
    from apps.purchasing.services import create_request
    product = getattr(obj, "product", None) if type(obj).__name__ != "Product" else obj
    if product is None:
        return "sin producto para solicitar"
    from apps.purchasing.models import PurchaseRequest
    if PurchaseRequest.objects.filter(status__in=PurchaseRequest.AWAITING + PurchaseRequest.EDITABLE,
                                      items__product=product).exists():
        return "ya existe una solicitud pendiente"
    section_id = getattr(obj, "section_id", None) or action.get("section")
    section = Section.objects.filter(pk=section_id).first() or Section.objects.filter(is_active=True).first()
    owner = rule.created_by or user
    if section is None or owner is None:
        return "sin sección o usuario para la solicitud"
    qty = Decimal(str(action.get("quantity") or product.min_stock or 1))
    req = create_request(user=owner, section=section, items=[{"product": product, "quantity": max(qty, Decimal(1))}],
                         notes=f"Generada por la automatización «{rule.name}».")
    return f"solicitud {req.number}"


def _webhook(rule, action, obj, ctx, user):
    from apps.core.models import SystemSetting
    url = action.get("url", "")
    host = urlparse(url).hostname or ""
    allowed = [h.strip().lower() for h in (SystemSetting.get("webhook_allowlist") or []) if h.strip()]
    if urlparse(url).scheme not in ("http", "https") or host.lower() not in allowed:
        raise ValueError(f"el host «{host}» no está autorizado para webhooks (Configuración › Automatizaciones)")
    payload = {"rule": rule.name, "event": rule.event, "object": _ref(obj),
               "data": {k: v for k, v in ctx.items() if isinstance(v, (str, int, float, bool)) or v is None}}
    req = urllib.request.Request(url, data=json.dumps(payload, default=str).encode(), method="POST",
                                 headers={"Content-Type": "application/json", "User-Agent": "LabStock-Automation"})
    with urllib.request.urlopen(req, timeout=5) as resp:  # noqa: S310 (host verificado contra la lista)
        return f"webhook {resp.status}"


def _create_task(rule, action, obj, ctx, user):
    from apps.accounts.models import Role
    due = timezone.localdate() + datetime.timedelta(days=int(action.get("due_days") or 0)) if action.get("due_days") else None
    role = Role.objects.filter(code=action.get("role")).first() if action.get("role") else None
    task = Task.objects.create(title=render_text(action.get("title") or rule.name, ctx)[:200],
                               detail=render_text(action.get("message", ""), ctx), link=render_text(action.get("link", ""), ctx)[:200],
                               assignee_id=action.get("user") or None, role=role, due_date=due,
                               section_id=getattr(obj, "section_id", None), source=f"Automatización: {rule.name}"[:120])
    return f"tarea #{task.pk}"


def _set_status(rule, action, obj, ctx, user):
    if type(obj).__name__ != "CustomRecord":
        return "cambio de estado solo aplica a registros de módulos"
    from .workflow import change_status
    owner = rule.created_by or user
    change_status(obj, owner, action["status"], comment=f"Automatización «{rule.name}»")
    return f"estado {action['status']}"


def _set_field(rule, action, obj, ctx, user):
    if obj is None or type(obj).__name__ == "StockMovement":
        return "no se puede modificar este registro"
    value = formula.evaluate(action["value"], ctx) if action.get("formula") else action.get("value")
    column = "data" if type(obj).__name__ == "CustomRecord" else "custom"
    setattr(obj, column, {**(getattr(obj, column) or {}), action["field"]: value})
    obj.save(update_fields=[column])
    return f"campo {action['field']} actualizado"


ACTIONS = {"notify": _notify, "email": _email, "purchase_request": _purchase_request, "webhook": _webhook,
           "create_task": _create_task, "set_status": _set_status, "set_field": _set_field}


# --------------------------------------------------------------------------- eventos programados

def run_scheduled(now=None):
    """Se ejecuta cada hora (Celery beat): reglas diarias/semanales y de umbral de stock o vencimiento."""
    now = now or timezone.now()
    local = timezone.localtime(now)
    today = local.date()
    count = 0
    for rule in AutomationRule.objects.filter(is_active=True, event__in=["daily", "weekly", "stock_below", "expiring"]):
        hour = int((rule.params or {}).get("hour", 7))
        if local.hour < hour:
            continue
        if rule.event == "daily":
            count += bool(run_rule(rule, None, dedupe=f"daily:{today}"))
        elif rule.event == "weekly":
            if today.weekday() == int((rule.params or {}).get("weekday", 0)):
                count += bool(run_rule(rule, None, dedupe=f"weekly:{today}"))
        elif rule.event == "stock_below":
            for product, total in _low_stock(rule):
                count += bool(run_rule(rule, product, extra={"stock": total}, dedupe=f"stock_below:{product.pk}:{today}"))
        elif rule.event == "expiring":
            days = int((rule.params or {}).get("days", 30))
            from apps.inventory.models import Lot
            lots = Lot.objects.filter(expiry_date__isnull=False, expiry_date__lte=today + datetime.timedelta(days=days),
                                      expiry_date__gte=today, balances__quantity__gt=0).distinct().select_related("product")
            for lot in lots:
                count += bool(run_rule(rule, lot, extra={"dias_para_vencer": (lot.expiry_date - today).days},
                                       dedupe=f"expiring:{lot.pk}"))
    return count


def _low_stock(rule):
    from django.db.models import Q, Sum
    from apps.catalog.models import Product
    threshold = (rule.params or {}).get("threshold")
    qs = Product.objects.filter(is_active=True).annotate(total=Sum("balances__quantity", filter=Q(balances__quantity__gt=0)))
    for p in qs:
        total = p.total or Decimal(0)
        limit = Decimal(str(threshold)) if threshold not in (None, "") else p.min_stock
        if limit and total < limit:
            yield p, total
