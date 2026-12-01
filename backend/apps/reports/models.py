from django.conf import settings
from django.db import models


class ReportSchedule(models.Model):
    """Informe que se genera y envía por correo periódicamente, con los permisos de quien lo programó."""

    class Frequency(models.TextChoices):
        DAILY = "daily", "Diario"
        WEEKLY = "weekly", "Semanal"
        MONTHLY = "monthly", "Mensual"

    name = models.CharField("nombre", max_length=150)
    report = models.CharField("informe", max_length=60)
    output = models.CharField("formato", max_length=5, default="pdf")
    filters = models.JSONField("filtros", default=dict, blank=True)
    frequency = models.CharField("frecuencia", max_length=10, choices=Frequency.choices, default=Frequency.WEEKLY)
    hour = models.PositiveSmallIntegerField("hora", default=7)
    weekday = models.PositiveSmallIntegerField("día de la semana (0 = lunes)", default=0)
    day_of_month = models.PositiveSmallIntegerField("día del mes", default=1)
    period_days = models.PositiveSmallIntegerField("período cubierto (días hacia atrás)", default=0,
                                                   help_text="0: sin filtro de fechas. Ej.: 7 = última semana.")
    recipients = models.TextField("destinatarios")
    is_active = models.BooleanField(default=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="report_schedules")
    created_at = models.DateTimeField(auto_now_add=True)
    last_run_at = models.DateTimeField(null=True, blank=True)
    last_status = models.CharField(max_length=10, blank=True)
    last_error = models.CharField(max_length=500, blank=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name

    def is_due(self, now):
        """`now` en hora local. Se ejecuta una vez en la hora indicada del día que corresponde."""
        if not self.is_active or now.hour != self.hour:
            return False
        if self.last_run_at and self.last_run_at.astimezone(now.tzinfo).date() == now.date():
            return False
        if self.frequency == self.Frequency.WEEKLY:
            return now.weekday() == self.weekday
        if self.frequency == self.Frequency.MONTHLY:
            return now.day == self.day_of_month
        return True
