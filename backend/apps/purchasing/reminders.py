"""Recordatorios y escalamiento de solicitudes pendientes de aprobación.

Se ejecuta cada 15 minutos. Por cada solicitud pendiente envía como máximo el siguiente paso configurado
(por defecto: recordatorio a las 24 h, recordatorio a las 48 h y escalamiento a las 72 h), contando horas
hábiles si así se configura. Cada paso se envía una sola vez por nivel y se deja de enviar en cuanto la
solicitud deja de estar pendiente. Un tope diario por solicitud evita el exceso de correos.
"""
import datetime

from django.db import transaction
from django.utils import timezone

from apps.core.models import Notification

from . import notify, workflow
from .models import PurchaseRequest, PurchaseRequestEvent


def _level_started(req):
    return PurchaseRequestEvent.objects.filter(
        request=req, action__in=("submitted", "resubmitted", "level_approved")).order_by(
        "-created_at").values_list("created_at", flat=True).first() or req.submitted_at


def _in_work_hours(now, cfg):
    if not cfg.get("business_hours"):
        return True
    local = timezone.localtime(now)
    return local.weekday() in set(cfg.get("workdays") or []) and \
        int(cfg.get("work_start", 8)) <= local.hour < int(cfg.get("work_end", 18))


def run(now=None):
    now = now or timezone.now()
    cfg = workflow.get_settings()["reminders"]
    if not cfg.get("enabled"):
        return 0
    steps = sorted(cfg.get("steps") or [], key=lambda s: float(s.get("hours") or 0))
    if not steps or not _in_work_hours(now, cfg):
        return 0
    sent = 0
    for req in PurchaseRequest.objects.filter(status__in=PurchaseRequest.AWAITING).select_related("section"):
        start = _level_started(req)
        if start is None:
            continue
        hours = workflow.business_hours_between(start, now, cfg)
        due = [n for n, s in enumerate(steps, start=1) if hours >= float(s.get("hours") or 0)]
        if not due or due[-1] <= req.last_reminder_step:
            continue
        today = timezone.localtime(now).date()
        day_start = timezone.make_aware(datetime.datetime.combine(today, datetime.time()))
        if Notification.objects.filter(dedupe_key__startswith=f"pr:{req.pk}:request_",
                                       kind__in=("purchase_request_overdue", "purchase_request_escalated"),
                                       created_at__gte=day_start).values("dedupe_key").distinct().count() \
                >= int(cfg.get("max_per_day") or 3):
            continue
        step_no = req.last_reminder_step + 1  # siempre el paso siguiente: nunca se saltan pasos de una vez
        step = steps[step_no - 1]
        with transaction.atomic():
            locked = PurchaseRequest.objects.select_for_update().get(pk=req.pk)
            if locked.status not in PurchaseRequest.AWAITING or locked.last_reminder_step >= step_no:
                continue
            locked.last_reminder_step = step_no
            locked.save(update_fields=["last_reminder_step"])
            suffix = f":paso{step_no}"
            if step.get("action") == "escalate":
                rules = {a.rule for a in workflow.active_assignments(locked) if a.rule_id}
                people = [u for r in rules for u in r.escalation_users.filter(is_active=True)]
                if not people:
                    people = [u for r in rules for u in r.substitute_users.filter(is_active=True)]
                if not people:
                    people = list(locked.section.responsibles.filter(is_active=True))
                added = workflow.escalate(locked, people, step_no)
                rid, ids, h = locked.pk, [u.pk for u in added], round(hours, 1)
                from apps.accounts.models import User
                transaction.on_commit(lambda: notify.emit(
                    "request_escalated", PurchaseRequest.objects.get(pk=rid),
                    escalation=list(User.objects.filter(pk__in=ids)), key_suffix=suffix, hours=h))
            else:
                PurchaseRequestEvent.objects.create(request=locked, action="reminder", from_status=locked.status,
                                                    to_status=locked.status,
                                                    detail=f"Recordatorio {step_no} enviado ({round(hours)} h).")
                rid, h = locked.pk, round(hours, 1)
                transaction.on_commit(lambda: notify.emit("request_overdue", PurchaseRequest.objects.get(pk=rid),
                                                          key_suffix=suffix, hours=h))
        sent += 1
    return sent
