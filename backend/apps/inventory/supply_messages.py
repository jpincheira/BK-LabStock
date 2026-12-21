"""Un solo resumen por persona y corte, independiente del correo general de alertas."""
import datetime as dt
from collections import defaultdict

from django.db import transaction
from django.utils import timezone
from rest_framework import serializers

from apps.accounts.models import User
from apps.catalog.models import Product
from apps.core import mailer, mail_queue
from apps.core.models import Notification, SystemSetting
from . import supply
from .models import SupplyEvent, SupplyOrder, SupplyPolicy, SupplyRun
from .planning import managed_products, planning

# Código, etiqueta, permiso requerido, frecuencia inicial.
EVENTS = {
    "pending": ("Pendiente de preparar", "supply.dispatch", "daily"),
    "empty": ("Sin stock local", "supply.dispatch", "off"),
    "short": ("Faltante en central", "supply.plan", "daily"),
    "prepare": ("Preparación", "supply.receive", "off"),
    "dispatch": ("Despacho", "supply.receive", "off"),
    "receive": ("Recepción", "supply.dispatch", "off"),
    "partial": ("Recepción parcial", "supply.receive", "off"),
    "return": ("Devolución", "supply.dispatch", "daily"),
    "low": ("Bajo el mínimo manual", "supply.plan", "daily"),
    "yellow": ("Compra próxima", "supply.plan", "daily"),
    "red": ("Cobertura insuficiente", "supply.plan", "daily"),
}
KEY = "supply_preferences"


def preferences():
    default = {k: {"frequency": freq, "app": True, "email": True, "users": [], "roles": []}
               for k, (_, _, freq) in EVENTS.items()}
    return SystemSetting.get(KEY) or {"enabled": True, "time": "17:30", "days": list(range(5)),
                                      "weekly": 0, "events": default}


class EventRule(serializers.Serializer):
    frequency = serializers.ChoiceField(choices=["off", "daily", "weekly", "immediate"])
    app = serializers.BooleanField()
    email = serializers.BooleanField()
    users = serializers.ListField(child=serializers.IntegerField(min_value=1))
    roles = serializers.ListField(child=serializers.IntegerField(min_value=1))


class Preferences(serializers.Serializer):
    enabled = serializers.BooleanField()
    time = serializers.RegexField(r"^(?:[01]\d|2[0-3]):[0-5]\d$")
    days = serializers.ListField(child=serializers.IntegerField(min_value=0, max_value=6), allow_empty=False)
    weekly = serializers.IntegerField(min_value=0, max_value=6)
    events = serializers.DictField(child=EventRule())

    def validate(self, data):
        if set(data["events"]) != set(EVENTS):
            raise serializers.ValidationError("Revise todos los tipos de aviso.")
        if data["events"]["pending"]["frequency"] not in ("off", "daily"):
            raise serializers.ValidationError("El pedido de bodega se consolida una vez al día.")
        if any(r["frequency"] == "weekly" for r in data["events"].values()) and data["weekly"] not in data["days"]:
            raise serializers.ValidationError("El día semanal debe estar habilitado.")
        return data


def collect(kinds, since, now, cfg):
    orders = SupplyOrder.objects.select_related("policy__section", "policy__source__storage_unit",
        "policy__destination", "policy__product__unit").prefetch_related("parcels")
    if kinds & {"pending", "empty", "short"}:
        for o in orders.filter(state="open").order_by("policy__source_id", "policy__section_id"):
            p = o.policy
            remaining = o.requested - o.received - supply.parcels_total(o)
            name = f"{o} · {p.source.code} → {p.section.name} / {p.destination.code} · {p.product.name}"
            if remaining > 0:
                line = f"{name} · {remaining.normalize():f} {p.product.unit.name}"
                yield "pending", p, line, str(o.pk)
                if "short" in kinds and sum(q for _, q in supply.options(p)) < remaining:
                    yield "short", p, line, str(o.pk)
            if "empty" in kinds and not supply.local_quantity(p):
                yield "empty", p, name, str(o.pk)
    actions = kinds & {"prepare", "dispatch", "receive", "return"}
    if "partial" in kinds:
        actions.add("receive")
    if actions:
        for e in SupplyEvent.objects.filter(action__in=actions, created_at__gt=min(since.values()) if isinstance(since, dict) else since, created_at__lte=now
                                            ).select_related("order__policy__product", "order__policy__section"):
            p = e.order.policy
            msg = f"{e.order} · {p.section.name} · {p.product.name} · {e.quantity.normalize():f}"
            for kind in ([e.action, "partial"] if e.action == "receive" and e.order.state == "open" else [e.action]):
                if kind in kinds and (not isinstance(since, dict) or e.created_at > since[cfg["events"][kind]["frequency"]]):
                    yield kind, p, msg, str(e.pk)
    if kinds & {"red", "yellow", "low"}:
        for row in planning(managed_products(), now.date()):
            if row["state"] == "low":
                note = f"Disponible {row['total']:f} {row['unit']} · Mínimo {row['manual_min']:f}"
                yield "low", None, f"{row['name']} · {note}", str(row["product"])
            elif row["state"] in ("yellow", "red"):
                note = (f"Déficit estimado de {row['deficit']} {row['unit']}" if row["state"] == "red"
                        else f"Emitir OC en {row['slack']} días" if row["slack"] else "Emitir OC hoy")
                yield row["state"], None, f"{row['name']} · {row['coverage']} días de cobertura · {note}", str(row["product"])


def deliver(cfg, kinds, since, now, batch, immediate=False):
    users = list(User.objects.filter(is_active=True).prefetch_related("roles", "sections"))
    groups = {u.pk: {r.pk for r in u.roles.all() if r.is_active} for u in users}
    bundles = defaultdict(lambda: defaultdict(list))
    authorized = defaultdict(set)
    if kinds & {"yellow", "red", "low"}:
        for pid, sid in Product.sections.through.objects.values_list("product_id", "section_id"):
            authorized[str(pid)].add(sid)
    for kind, policy, msg, ref in collect(kinds, since, now, cfg):
        if kind not in kinds:
            continue
        rule = cfg["events"][kind]
        label, permission, _ = EVENTS[kind]
        selected = set(rule["users"])
        if not selected and not rule["roles"] and policy and permission != "supply.plan":
            managers = (policy.source.storage_unit.responsibles if permission == "supply.dispatch"
                        else policy.section.responsibles)
            selected = set(managers.filter(is_active=True).values_list("pk", flat=True))
        for u in users:
            if not u.has_code(permission) or (policy and not u.can_access_section(policy.section_id)):
                continue
            if not policy and authorized[ref] and u.section_ids() is not None and not authorized[ref].intersection(u.section_ids()):
                continue
            if (selected or rule["roles"]) and u.pk not in selected and not groups[u.pk].intersection(rule["roles"]):
                continue
            if immediate:
                stamp = "" if kind in ("prepare", "dispatch", "receive", "return", "partial") else str(now.date())
                if not SupplyRun.objects.get_or_create(key=f"now:{kind}:{ref}:{u.pk}:{stamp}")[1]:
                    continue
            for channel in ("app", "email"):
                if rule[channel]:
                    bundles[u][channel].append((kind, f"{label} · {msg}"))
    for user, channels in bundles.items():
        for channel, items in channels.items():
            key = f"supply:{batch}:{user.pk}"
            title = f"Abastecimiento · {len(items)} aviso(s) · {now:%d/%m/%Y}"
            body = "\n".join(msg for _, msg in items)
            if channel == "app":
                link = "/planificacion" if all(kind in ("yellow", "red", "low", "short") for kind, _ in items) else "/reposiciones"
                categories = {k for k, _ in items}
                severity = "critical" if "red" in categories else "warning" if categories & {"yellow", "low", "short"} else "info"
                Notification.objects.get_or_create(user=user, dedupe_key=key, defaults={
                    "kind": "supply_digest", "severity": severity,
                    "title": title, "body": body, "link": link})
            elif user.email and mailer.is_enabled():
                mail_queue.enqueue(kind="supply_digest", to=[user.email], user=user, dedupe_key=key,
                                   subject=title, body=body)
    return len(bundles)


@transaction.atomic
def tick(now=None):
    now = timezone.localtime(now or timezone.now())
    cfg = preferences()
    cutoff = cfg["enabled"] and now.weekday() in cfg["days"] and now.strftime("%H:%M") >= cfg["time"]
    daily = cutoff and SupplyRun.objects.get_or_create(key=f"day:{now.date()}")[1]
    if daily or now.minute == 0:
        for pk in SupplyPolicy.objects.filter(enabled=True, automatic=True).values_list("id", flat=True):
            supply.reconcile(pk)
        SupplyRun.objects.filter(created_at__lt=now - dt.timedelta(days=60)).delete()
    if not cfg["enabled"]:
        return 0
    count = 0
    channels = cfg["events"]
    if daily:
        # Los días omitidos se incluyen en la próxima entrega de los eventos de movimiento.
        if now.weekday() == cfg["weekly"]:
            SupplyRun.objects.get_or_create(key=f"week:{now.date()}")
        times = {}
        for freq, prefix in (("daily", "day"), ("weekly", "week")):
            last = SupplyRun.objects.filter(key__startswith=prefix + ":").exclude(
                key=f"{prefix}:{now.date()}").order_by("-created_at").first()
            times[freq] = last.created_at if last else now - dt.timedelta(days=1 if freq == "daily" else 7)
        frequencies = {"daily", "weekly"} if now.weekday() == cfg["weekly"] else {"daily"}
        kinds = {k for k, rule in channels.items() if rule["frequency"] in frequencies}
        if kinds:
            count += deliver(cfg, kinds, times, now, str(now.date()))
    instant = {k for k, rule in channels.items() if rule["frequency"] == "immediate"}
    if instant:
        count += deliver(cfg, instant, now - dt.timedelta(minutes=10), now, now.strftime("%Y%m%d%H%M"), True)
    return count
