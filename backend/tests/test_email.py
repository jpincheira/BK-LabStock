import datetime
from zoneinfo import ZoneInfo

import pytest
from django.core import mail
from django.test import override_settings

from apps.catalog.models import Supplier
from apps.core import emails, mailer
from apps.core.models import AuditLog, EmailLog, Notification, SystemSetting
from apps.inventory.alerts import generate_alerts
from apps.purchasing import services as purchasing
from apps.reports.models import ReportSchedule

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("locmem")]
TZ = ZoneInfo("America/Santiago")


@pytest.fixture
def locmem(settings):
    settings.EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"


def _configure(c):
    r = c.put("/api/email-settings/", {"enabled": True, "host": "smtp.example.com", "port": 587,
                                        "security": "starttls", "username": "inv", "password": "s3creta",
                                        "from_email": "inventario@example.com", "from_name": "Inventario"},
              format="json")
    assert r.status_code == 200, r.data
    return r


def test_smtp_settings_password_is_encrypted_and_never_returned(world):
    c = world.client(world.admin)
    r = _configure(c)
    assert r.data["has_password"] is True and "password" not in r.data and "password_enc" not in r.data
    stored = SystemSetting.get("email")
    assert "s3creta" not in str(stored) and mailer.decrypt(stored["password_enc"]) == "s3creta"
    # Guardar sin contraseña conserva la anterior.
    c.put("/api/email-settings/", {"host": "smtp2.example.com"}, format="json")
    assert mailer.decrypt(SystemSetting.get("email")["password_enc"]) == "s3creta"
    log = AuditLog.objects.filter(action="email_settings_update").first()
    assert "s3creta" not in str(log.changes)
    assert world.client(world.supervisor).get("/api/email-settings/").status_code == 403
    # Validación
    bad = c.put("/api/email-settings/", {"enabled": True, "from_email": "no-es-correo"}, format="json")
    assert bad.status_code == 400


def test_send_test_email_and_log(world):
    c = world.client(world.admin)
    r = c.post("/api/email-settings/test/", {"to": "x@example.com"}, format="json")
    assert r.status_code == 400  # aún no configurado
    assert EmailLog.objects.get().status == "failed"
    _configure(c)
    assert c.post("/api/email-settings/test/", {"to": "x@example.com"}, format="json").status_code == 200
    assert len(mail.outbox) == 1 and mail.outbox[0].to == ["x@example.com"]
    assert mail.outbox[0].from_email == "Inventario <inventario@example.com>"
    logs = c.get("/api/email-logs/").data["results"]
    assert [l["status"] for l in logs] == ["ok", "failed"]


def test_immediate_and_daily_alert_emails_and_section_group(world):
    _configure(world.client(world.admin))
    world.receive("VENCE", 2, expiry=5)
    world.supervisor.email = "sup@example.com"
    world.supervisor.email_alerts = "immediate"
    world.supervisor.save()
    world.admin.email_alerts = "daily"
    world.admin.save()
    world.sec_a.alert_emails = "bm@example.com"
    world.sec_a.save()
    generate_alerts()
    assert Notification.objects.filter(user=world.supervisor).exists()

    now = datetime.datetime(2026, 11, 25, 10, 5, tzinfo=TZ)  # miércoles, fuera de la hora del resumen
    result = emails.hourly(now)
    assert result["alerts"] == 1 and result["sections"] == 1 and result["digests"] == 0
    to = sorted(m.to[0] for m in mail.outbox)
    assert to == ["bm@example.com", "sup@example.com"]
    assert "Vence en" in mail.outbox[0].body
    # No se repiten
    mail.outbox.clear()
    assert emails.hourly(now)["alerts"] == 0 and not mail.outbox
    # Resumen diario a la hora configurada
    SystemSetting.put("email_digest_hour", 7)
    emails.hourly(now.replace(hour=7))
    assert [m.to for m in mail.outbox] == [["a@example.com"]] and "Resumen" in mail.outbox[0].body


def test_preferences_require_email(world):
    c = world.client(world.operator)
    r = c.patch("/api/auth/preferences/", {"email_alerts": "immediate"}, format="json")
    assert r.status_code == 400
    world.operator.email = "op@example.com"
    world.operator.save()
    r = c.patch("/api/auth/preferences/", {"email_alerts": "daily", "email_weekly_summary": True}, format="json")
    assert r.status_code == 200 and r.data["email_alerts"] == "daily"
    assert c.get("/api/auth/me/").data["email_weekly_summary"] is True


def test_report_email_and_schedule_respects_creator_permissions(world):
    _configure(world.client(world.admin))
    world.receive("A1", 3)
    world.receive("B1", 4, location=world.loc_b)
    sup = world.client(world.supervisor)
    r = sup.post("/api/reports/inventory/email/", {"to": "jefe@example.com", "output": "xlsx"}, format="json")
    assert r.status_code == 200, r.data
    name, content, mime = mail.outbox[-1].attachments[0]
    assert name.endswith(".xlsx") and mime.startswith("application/vnd.openxml")

    data = {"name": "Stock semanal", "report": "inventory", "output": "csv", "frequency": "weekly",
            "hour": 8, "weekday": 0, "recipients": "jefe@example.com; calidad@example.com"}
    assert world.client(world.operator).post("/api/report-schedules/", data, format="json").status_code == 403
    r = sup.post("/api/report-schedules/", data, format="json")
    assert r.status_code == 201, r.data
    sched = ReportSchedule.objects.get()
    assert sched.recipients == "jefe@example.com, calidad@example.com"
    mail.outbox.clear()
    monday = datetime.datetime(2026, 11, 23, 8, 5, tzinfo=TZ)
    assert emails.hourly(monday.replace(hour=9))["schedules"] == 0
    assert emails.hourly(monday)["schedules"] == 1
    assert emails.hourly(monday)["schedules"] == 0  # una vez por día
    csv = mail.outbox[0].attachments[0][1]
    csv = csv.decode() if isinstance(csv, bytes) else csv
    assert "Biología Molecular" in csv and "Microbiología" not in csv  # solo las secciones del creador
    sched.refresh_from_db()
    assert sched.last_status == "ok"
    # Otros usuarios no ven programaciones ajenas
    assert world.client(world.auditor).get("/api/report-schedules/").data["count"] == 0
    assert world.client(world.admin).get("/api/report-schedules/").data["count"] == 1


def test_purchase_order_email_to_supplier(world):
    _configure(world.client(world.admin))
    supplier = Supplier.objects.create(legal_name="Proveedor SpA", tax_id="76.111.111-1", email="ventas@prov.cl")
    order = purchasing.create_order(user=world.admin, supplier=supplier, items=[{"product": world.product, "quantity": 3}])
    c = world.client(world.admin)
    assert c.post(f"/api/purchase-orders/{order.id}/email/", {}, format="json").status_code == 400  # borrador
    purchasing.transition_order(order=order, user=world.admin, action="submit")
    purchasing.transition_order(order=order, user=world.admin, action="approve")
    r = c.post(f"/api/purchase-orders/{order.id}/email/", {"mark_sent": True}, format="json")
    assert r.status_code == 200, r.data
    assert r.data["status"] == "sent" and r.data["emailed_to"] == "ventas@prov.cl"
    msg = mail.outbox[-1]
    assert msg.to == ["ventas@prov.cl"] and msg.attachments[0][0] == f"{order.number}.pdf"
    assert AuditLog.objects.filter(action="purchase_order_emailed").exists()
