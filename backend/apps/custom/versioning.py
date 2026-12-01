"""Gobierno de la configuración (36.18): cada cambio guarda una versión completa con su motivo,
se puede comparar con otra versión y restaurar; toda la personalización se exporta e importa en JSON."""
import json

from django.db import transaction
from django.db.models import Max

from .models import ConfigVersion


def record(kind, key, data, user=None, reason="", action="update"):
    with transaction.atomic():
        last = ConfigVersion.objects.select_for_update().filter(kind=kind, object_key=str(key)).aggregate(
            m=Max("version"))["m"] or 0
        prev = ConfigVersion.objects.filter(kind=kind, object_key=str(key), version=last).first()
        if prev is not None and prev.data == data and action == "update":
            return prev
        return ConfigVersion.objects.create(kind=kind, object_key=str(key), version=last + 1, data=_jsonable(data),
                                            reason=reason[:300], action=action, user=user)


def _jsonable(data):
    return json.loads(json.dumps(data, default=str))


def flatten(value, prefix=""):
    if isinstance(value, dict):
        out = {}
        for k, v in value.items():
            out.update(flatten(v, f"{prefix}.{k}" if prefix else str(k)))
        return out or {prefix: {}}
    if isinstance(value, list) and value and all(isinstance(x, dict) for x in value):
        out = {}
        for i, v in enumerate(value):
            out.update(flatten(v, f"{prefix}[{i}]"))
        return out
    return {prefix: value}


def diff(before, after):
    a, b = flatten(before or {}), flatten(after or {})
    return [{"path": k, "before": a.get(k), "after": b.get(k)} for k in sorted(set(a) | set(b)) if a.get(k) != b.get(k)]


class VersionedMixin:
    """Para ViewSets de configuración: versiona cada creación, cambio y eliminación con el motivo indicado
    en `reason` (cuerpo) o en la cabecera `X-Change-Reason`."""

    version_kind = None

    def _reason(self):
        data = self.request.data if hasattr(self.request, "data") else {}
        return (data.get("reason") if isinstance(data, dict) else "") or self.request.headers.get("X-Change-Reason", "")

    def _snap(self, obj):
        return dict(self.get_serializer(obj).data)

    def version_key(self, obj):
        return obj.pk

    def perform_create(self, serializer):
        super().perform_create(serializer)
        record(self.version_kind, self.version_key(serializer.instance), self._snap(serializer.instance),
               self.request.user, self._reason(), "create")

    def perform_update(self, serializer):
        super().perform_update(serializer)
        record(self.version_kind, self.version_key(serializer.instance), self._snap(serializer.instance),
               self.request.user, self._reason(), "update")

    def perform_destroy(self, instance):
        snap, key = self._snap(instance), self.version_key(instance)
        super().perform_destroy(instance)
        record(self.version_kind, key, snap, self.request.user, self._reason(), "delete")
