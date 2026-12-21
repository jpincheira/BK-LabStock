"""Registro de auditoría: quién hizo qué, cuándo y con qué valores (anterior → nuevo)."""
import datetime
import decimal
import uuid

from django.db import models

from .models import AuditLog


def client_ip(request):
    if request is None:
        return None
    forwarded = request.META.get("HTTP_X_FORWARDED_FOR")
    return (forwarded.split(",")[0].strip() if forwarded else request.META.get("REMOTE_ADDR")) or None


def _plain(value):
    if isinstance(value, models.Model):
        return str(value)
    if isinstance(value, (datetime.date, datetime.datetime, decimal.Decimal, uuid.UUID)):
        return str(value)
    if isinstance(value, (list, tuple, set)) or hasattr(value, "all"):
        items = value.all() if hasattr(value, "all") else value
        return sorted(str(v) for v in items)
    return value


def snapshot(instance, fields):
    return {f: _plain(getattr(instance, f)) for f in fields}


def diff(before, after):
    return {k: [before.get(k), v] for k, v in after.items() if before.get(k) != v}


def audit(action, *, user=None, request=None, obj=None, entity="", changes=None, detail="", username=""):
    if request is not None and user is None and getattr(request, "user", None) and request.user.is_authenticated:
        user = request.user
    return AuditLog.objects.create(
        user=user,
        username=username or (user.get_username() if user else ""),
        action=action,
        entity=entity or (obj._meta.model_name if obj is not None else ""),
        object_id=str(obj.pk) if obj is not None else "",
        object_repr=str(obj)[:255] if obj is not None else "",
        changes=changes or {},
        detail=detail,
        ip_address=client_ip(request),
    )


class AuditedViewSetMixin:
    """Registra creaciones y modificaciones conservando el valor anterior y el nuevo."""

    audit_exclude = ("password",)

    def _audit_fields(self, serializer):
        return [f for f in serializer.validated_data if f not in self.audit_exclude]

    def perform_create(self, serializer):
        obj = serializer.save()
        fields = self._audit_fields(serializer)
        created = {k: v for k, v in snapshot(obj, fields).items() if v not in ("", None, [])}
        audit("create", request=self.request, obj=obj, changes=diff({}, created))

    def perform_update(self, serializer):
        fields = self._audit_fields(serializer)
        before = snapshot(serializer.instance, fields)
        obj = serializer.save()
        changes = diff(before, snapshot(obj, fields))
        if changes:
            audit("update", request=self.request, obj=obj, changes=changes)


def visible_audit(user):
    """La auditoría de costos requiere acceso a ambas secciones de la modificación."""
    qs = AuditLog.objects.all()
    if not user.has_code("products.view_prices"):
        return qs.exclude(entity="costsheet")
    ids = user.section_ids()
    if ids is None:
        return qs
    return qs.filter(
        ~models.Q(entity="costsheet")
        | models.Q(changes__section__0__in=list(ids), changes__section__1__in=list(ids))
    )
