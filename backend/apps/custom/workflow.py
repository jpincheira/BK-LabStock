"""Módulos personalizados: numeración, transiciones de estado con permisos, comentarios y notificaciones."""
from django.db import transaction
from django.utils import timezone

from apps.core.audit import audit
from rest_framework.exceptions import PermissionDenied as Forbidden

from apps.core.exceptions import BusinessError

from .models import CustomModule, CustomRecord


def next_number(module):
    with transaction.atomic():
        locked = CustomModule.objects.select_for_update().get(pk=module.pk)
        n = locked.next_number
        locked.next_number = n + 1
        locked.save(update_fields=["next_number"])
    return f"{module.number_prefix}-{n:05d}"


def available_transitions(record, user):
    module = record.module
    out = []
    for t in module.transitions or []:
        if t.get("from") not in (record.status, "*") or t.get("to") == record.status:
            continue
        perm = module.perm(t.get("perm") or "manage")
        if user.has_code(perm):
            out.append(t)
    return out


def change_status(record, user, to, comment="", request=None):
    module = record.module
    t = next((t for t in module.transitions or [] if t.get("from") in (record.status, "*") and t.get("to") == to), None)
    if t is None:
        raise BusinessError("La transición de estado no está permitida.")
    if not user.has_code(module.perm(t.get("perm") or "manage")):
        raise Forbidden("No tiene permiso para esta transición.")
    if t.get("require_comment") and not comment.strip():
        raise BusinessError("Esta transición requiere un comentario.")
    if t.get("condition"):
        from . import formula
        from .fields import build_context, definitions
        ctx = build_context(definitions(module.entity), record.data, record, {"estado": record.status})
        if not formula.check(t["condition"], ctx):
            raise BusinessError(t.get("condition_message") or "El registro no cumple la condición para esta transición.")
    before = record.status
    record.status = to
    record.updated_by = user
    history = list(record.data.get("_history", []))
    history.append({"from": before, "to": to, "user": user.username, "at": timezone.now().isoformat(),
                    "comment": comment.strip()})
    record.data = {**record.data, "_history": history}
    record.save(update_fields=["status", "updated_by", "data", "updated_at"])
    audit("status_change", request=request, user=user, obj=record, entity=f"mod:{module.code}",
          changes={"estado": [before, to]}, detail=comment.strip())
    _notify(record, t, user)
    from .automation import fire
    fire("record_status", record, user=user, extra={"estado_anterior": before, "estado": to})
    status_kind = {s["key"]: s for s in module.statuses or []}.get(to, {})
    if status_kind.get("kind") == "approved":
        fire("approved", record, user=user)
    elif status_kind.get("kind") == "rejected":
        fire("rejected", record, user=user)
    return record


def _notify(record, t, actor):
    target = t.get("notify")
    if not target:
        return
    from apps.accounts.models import User
    from apps.core.models import Notification
    module = record.module
    users = []
    if target == "creator":
        users = [record.created_by]
    else:
        perm = module.perm("approve" if target == "approvers" else "manage")
        users = [u for u in User.objects.filter(is_active=True) if u.has_code(perm)
                 and (record.section_id is None or u.can_access_section(record.section_id))]
    labels = {s["key"]: s.get("label", s["key"]) for s in module.statuses or []}
    for u in users:
        if u.pk == actor.pk:
            continue
        Notification.objects.create(
            user=u, kind="workflow", title=f"{module.name} {record.number}: {labels.get(record.status, record.status)}",
            body=f"{actor.get_full_name() or actor.username} cambió el estado a «{labels.get(record.status, record.status)}».",
            link=f"/m/{module.code}?id={record.pk}", dedupe_key=f"wf-{record.pk}-{record.status}-{u.pk}-{timezone.now():%Y%m%d%H%M%S}")
