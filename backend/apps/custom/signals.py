"""Conecta los eventos del sistema con las automatizaciones (se ejecutan tras confirmar la transacción)."""
from django.apps import apps as django_apps
from django.db.models.signals import post_save, pre_save

from .automation import fire
from .fields import ENTITY_MODELS

EMPTY = (None, "", [], {})


def _pre(sender, instance, **kwargs):
    if instance.pk and not getattr(instance, "_custom_snapshot_done", False):
        old = sender.objects.filter(pk=instance.pk).values("custom", *(
            ["quality_status"] if sender.__name__ == "Lot" else ["closed_at"] if sender.__name__ == "ConsumptionSession" else [])).first()
        instance._old_values = old or {}


def _post(sender, instance, created, **kwargs):
    name = sender.__name__
    old = getattr(instance, "_old_values", {}) or {}
    if created:
        if name == "Product":
            fire("product_created", instance)
        elif name == "Lot":
            fire("lot_received", instance)
        elif name == "StockMovement" and instance.type == "OUT":
            fire("consumption", instance)
        return
    if name == "Lot" and "quality_status" in old and old["quality_status"] != instance.quality_status:
        fire("lot_status", instance, extra={"estado_anterior": old["quality_status"], "estado": instance.quality_status})
    before, after = old.get("custom") or {}, getattr(instance, "custom", None) or {}
    if "custom" in old:
        for key in set(before) | set(after):
            if before.get(key) != after.get(key):
                fire("field_changed", instance, extra={"campo": key, "valor_anterior": before.get(key), "valor": after.get(key)})


def _session_pre(sender, instance, **kwargs):
    instance._was_open = bool(instance.pk) and sender.objects.filter(pk=instance.pk, closed_at__isnull=True).exists()


def _session_post(sender, instance, created, **kwargs):
    if getattr(instance, "_was_open", False) and instance.closed_at:
        fire("session_closed", instance, user=instance.user, extra={"movimientos": instance.movements.count()})


for label in ENTITY_MODELS.values():
    model = django_apps.get_model(label)
    pre_save.connect(_pre, sender=model, dispatch_uid=f"custom-pre-{label}")
    post_save.connect(_post, sender=model, dispatch_uid=f"custom-post-{label}")

_session = django_apps.get_model("inventory.ConsumptionSession")
pre_save.connect(_session_pre, sender=_session, dispatch_uid="custom-session-pre")
post_save.connect(_session_post, sender=_session, dispatch_uid="custom-session-post")
