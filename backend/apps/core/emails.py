"""Correos automáticos: alertas (inmediatas o en resumen diario), correos de grupo por sección,
resumen semanal de consumo e informes programados. Se ejecuta cada hora (tarea `hourly_email`)."""
import datetime
import logging

from django.contrib.auth import get_user_model
from django.db.models import Sum
from django.utils import timezone

from . import mailer
from .models import EmailLog, Notification, Section, SectionEmailedAlert, SystemSetting

log = logging.getLogger(__name__)
SEVERITY = {"critical": "CRÍTICA", "warning": "Advertencia", "info": "Información"}


def _app():
    return SystemSetting.get("app_name") or "LabStock Manager", SystemSetting.get("lab_name") or ""


def _alert_lines(notifications):
    lines = []
    for n in sorted(notifications, key=lambda n: ({"critical": 0, "warning": 1}.get(n.severity, 2), n.title)):
        lines.append(f"[{SEVERITY.get(n.severity, n.severity)}] {n.title}" + (f"\n    {n.body}" if n.body else ""))
    return "\n".join(lines)


def _send_alerts(user, notifications, digest):
    app, lab = _app()
    subject = f"{app}: {'resumen diario de' if digest else ''} {len(notifications)} alerta(s)".replace("  ", " ")
    body = (f"Hola {user.first_name or user.username}:\n\n"
            f"{'Resumen de alertas de las últimas 24 horas' if digest else 'Nuevas alertas'} de {lab or app}:\n\n"
            f"{_alert_lines(notifications)}\n\n"
            "Revíselas en el centro de notificaciones de la aplicación.\n"
            "Puede cambiar estas preferencias en Seguridad de la cuenta → Notificaciones por correo.")
    mailer.send(kind="alerts_digest" if digest else "alerts", to=[user.email], subject=subject, body=body, user=user,
                raise_errors=False)


def send_user_alerts(digest):
    """Envía a cada usuario sus notificaciones aún no enviadas por correo."""
    User = get_user_model()
    mode = User.EmailAlerts.DAILY if digest else User.EmailAlerts.IMMEDIATE
    since = timezone.now() - datetime.timedelta(days=2)
    sent = 0
    for user in User.objects.filter(is_active=True, email_alerts=mode).exclude(email=""):
        pending = list(Notification.objects.filter(user=user, emailed_at__isnull=True, created_at__gte=since).exclude(kind="supply_digest"))
        if not pending:
            continue
        _send_alerts(user, pending, digest)
        Notification.objects.filter(pk__in=[n.pk for n in pending]).update(emailed_at=timezone.now())
        sent += 1
    return sent


def send_section_alerts():
    """Alertas de cada sección a sus correos de grupo (una vez por hecho)."""
    since = timezone.now() - datetime.timedelta(days=2)
    sent = 0
    for section in Section.objects.filter(is_active=True).exclude(alert_emails=""):
        done = set(SectionEmailedAlert.objects.filter(section=section).values_list("dedupe_key", flat=True))
        unique = {}
        for n in Notification.objects.filter(section=section, created_at__gte=since).exclude(dedupe_key__in=done):
            unique.setdefault(n.dedupe_key, n)
        if not unique:
            continue
        app, _ = _app()
        try:
            mailer.send(kind="section_alerts", to=section.alert_emails,
                        subject=f"{app}: {len(unique)} alerta(s) de {section.name}",
                        body=f"Alertas de la sección {section.name}:\n\n{_alert_lines(unique.values())}\n")
        except mailer.MailError as exc:
            log.warning("Correo de sección %s: %s", section.code, exc)
            continue
        SectionEmailedAlert.objects.bulk_create(
            [SectionEmailedAlert(section=section, dedupe_key=k) for k in unique], ignore_conflicts=True)
        sent += 1
    return sent


def weekly_summary(now):
    """Resumen de consumo de la semana anterior, los lunes a la hora del resumen diario."""
    from apps.reports.definitions import net_consumption

    key = now.date().isoformat()
    if now.weekday() != 0 or SystemSetting.get("weekly_summary_last") == key:
        return 0
    User = get_user_model()
    end = now.date() - datetime.timedelta(days=1)
    start = end - datetime.timedelta(days=6)
    app, lab = _app()
    sent = 0
    for user in User.objects.filter(is_active=True, email_weekly_summary=True).exclude(email=""):
        if not user.has_code("reports.view"):
            continue
        rows = (net_consumption(user, {"date_from": str(start), "date_to": str(end)})
                .values("csec", "product__name").annotate(t=Sum("quantity")).order_by("t")[:30])
        lines = [f"- {r['csec']}: {r['product__name']} — {(-r['t']).normalize():f}" for r in rows if r["t"]]
        body = (f"Hola {user.first_name or user.username}:\n\nConsumo del {start:%d-%m-%Y} al {end:%d-%m-%Y} en "
                f"{lab or app} (productos más consumidos en sus secciones):\n\n"
                + ("\n".join(lines) if lines else "Sin consumos registrados.")
                + "\n\nEl detalle está en Análisis → Estadísticas e Informes.")
        mailer.send(kind="weekly_summary", to=[user.email], subject=f"{app}: resumen semanal de consumo",
                    body=body, user=user, raise_errors=False)
        sent += 1
    SystemSetting.put("weekly_summary_last", key)
    return sent


def run_schedules(now):
    from apps.reports import service
    from apps.reports.models import ReportSchedule
    from apps.reports.views import describe_filters

    done = 0
    for sched in ReportSchedule.objects.filter(is_active=True).select_related("created_by"):
        if not sched.is_due(now):
            continue
        run_schedule(sched, service, describe_filters, now=now)
        done += 1
    return done


def run_schedule(sched, service=None, describe_filters=None, now=None):
    if service is None:
        from apps.reports import service
        from apps.reports.views import describe_filters
    user = sched.created_by
    params = {k: v for k, v in (sched.filters or {}).items() if v not in ("", None)}
    if sched.period_days:
        today = timezone.localtime(now).date()
        params["date_from"] = str(today - datetime.timedelta(days=sched.period_days))
        params["date_to"] = str(today - datetime.timedelta(days=1))
    try:
        if not user.is_active:
            raise mailer.MailError("El usuario que programó el informe está desactivado.")
        title, data, ctype, filename, count = service.render(sched.report, user, params, sched.output,
                                                             describe_filters(params))
        app, lab = _app()
        mailer.send(kind="scheduled_report", to=sched.recipients, user=user,
                    subject=f"{app}: {title}",
                    body=(f"Informe programado «{sched.name}» de {lab or app}: {title} ({count} filas).\n"
                          f"Generado el {timezone.localtime():%d-%m-%Y %H:%M} con los permisos de {user.username}.\n"),
                    attachments=[(filename, data, ctype.split(";")[0])])
        sched.last_status, sched.last_error = "ok", ""
    except Exception as exc:  # noqa: BLE001
        sched.last_status, sched.last_error = "failed", str(exc)[:500]
    sched.last_run_at = now or timezone.now()
    sched.save(update_fields=["last_run_at", "last_status", "last_error"])
    return sched


def hourly(now=None):
    now = timezone.localtime(now)
    result = {"alerts": 0, "digests": 0, "sections": 0, "weekly": 0, "schedules": 0}
    if mailer.is_enabled():
        result["alerts"] = send_user_alerts(digest=False)
        result["sections"] = send_section_alerts()
        if now.hour == int(SystemSetting.get("email_digest_hour") or 7):
            result["digests"] = send_user_alerts(digest=True)
            result["weekly"] = weekly_summary(now)
        result["schedules"] = run_schedules(now)
    # Limpieza: el registro de correos se conserva 180 días.
    EmailLog.objects.filter(created_at__lt=timezone.now() - datetime.timedelta(days=180)).delete()
    return result
