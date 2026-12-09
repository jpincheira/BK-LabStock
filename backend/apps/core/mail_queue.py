"""Cola de correo con reintentos.

`enqueue` guarda el mensaje dentro de la transacción en curso y programa el primer intento para cuando la
transacción se confirme. Si el envío falla, se reintenta con espera creciente (1, 5, 15, 60 y 240 minutos).
Cada intento queda en EmailLog y los fallos en la auditoría, sin credenciales. Un fallo nunca revierte la
operación que originó el correo (la aprobación o el rechazo ya quedaron registrados).
"""
import datetime
import logging

from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone

from . import mailer
from .models import OutgoingEmail

log = logging.getLogger(__name__)
BACKOFF_MINUTES = [1, 5, 15, 60, 240]
MAX_ATTEMPTS = len(BACKOFF_MINUTES) + 1


def enqueue(*, kind, to, subject, body, html="", cc="", bcc="", dedupe_key=None, entity="", object_id="", user=None):
    recipients = mailer.parse_recipients(to)
    if not recipients:
        return None
    if dedupe_key and OutgoingEmail.objects.filter(dedupe_key=dedupe_key).exists():
        return None
    try:
        with transaction.atomic():
            email = OutgoingEmail.objects.create(
                kind=kind, to=", ".join(recipients), cc=", ".join(mailer.parse_recipients(cc)),
                bcc=", ".join(mailer.parse_recipients(bcc)), subject=subject[:250], body=body, html=html,
                dedupe_key=dedupe_key, entity=entity, object_id=str(object_id), user=user,
                next_attempt_at=timezone.now())
    except IntegrityError:  # otro proceso encoló el mismo aviso
        return None
    transaction.on_commit(lambda: dispatch(email.pk))
    return email


def dispatch(email_id):
    """Primer intento: en segundo plano con Celery o, si así se configura (pruebas, instalaciones sin
    worker), en el mismo proceso."""
    if getattr(settings, "EMAIL_QUEUE_SYNC", False):
        deliver(email_id)
        return
    try:
        from .tasks import deliver_email
        deliver_email.delay(email_id)
    except Exception as exc:  # noqa: BLE001 — sin cola disponible: lo retoma la tarea periódica
        log.warning("No se pudo programar el correo %s: %s", email_id, exc)


def deliver(email_id):
    with transaction.atomic():
        email = OutgoingEmail.objects.select_for_update(skip_locked=True).filter(
            pk=email_id, status=OutgoingEmail.Status.QUEUED).first()
        if email is None:
            return None
        email.attempts += 1
        try:
            mailer.send(kind=email.kind, to=email.to, cc=email.cc, bcc=email.bcc, subject=email.subject,
                        body=email.body, html=email.html or None, user=email.user)
            email.status, email.sent_at, email.last_error, email.next_attempt_at = (
                OutgoingEmail.Status.SENT, timezone.now(), "", None)
        except Exception as exc:  # noqa: BLE001
            email.last_error = str(exc)[:500]
            if email.attempts >= MAX_ATTEMPTS:
                email.status, email.next_attempt_at = OutgoingEmail.Status.FAILED, None
            else:
                wait = BACKOFF_MINUTES[min(email.attempts - 1, len(BACKOFF_MINUTES) - 1)]
                email.next_attempt_at = timezone.now() + datetime.timedelta(minutes=wait)
            from .audit import audit
            audit("email_failed", obj=email, entity="outgoingemail", username="sistema",
                  detail=f"{email.kind} · {email.subject} · intento {email.attempts}: {email.last_error}"[:2000])
        email.save()
    return email


def process_queue(limit=100):
    """Envía los correos cuyo próximo intento ya venció (tarea programada cada minuto)."""
    ids = list(OutgoingEmail.objects.filter(status=OutgoingEmail.Status.QUEUED,
                                            next_attempt_at__lte=timezone.now()).order_by("next_attempt_at")
               .values_list("pk", flat=True)[:limit])
    return sum(1 for pk in ids if (e := deliver(pk)) is not None and e.status == OutgoingEmail.Status.SENT)


def retry(email):
    """Reintento manual desde la administración (también de correos fallidos)."""
    if email.status == OutgoingEmail.Status.SENT:
        return email
    email.status, email.next_attempt_at = OutgoingEmail.Status.QUEUED, timezone.now()
    if email.attempts >= MAX_ATTEMPTS:
        email.attempts = MAX_ATTEMPTS - 1
    email.save(update_fields=["status", "next_attempt_at", "attempts"])
    return deliver(email.pk)
