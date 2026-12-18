from django.conf import settings
from django.db import models

from apps.core.models import ImmutableModel


class DuplicateReview(models.Model):
    """Decisión administrativa sobre un par de unidades candidatas a duplicado (1.7.0).

    La migración nunca fusiona por nombre: solo lista candidatos. El administrador decide «son distintas» (el par deja
    de proponerse) o integra explícitamente una unidad en otra (queda registrado aquí y en la auditoría)."""

    class Decision(models.TextChoices):
        DISTINCT = "distinct", "Son unidades distintas"
        CONSOLIDATED = "consolidated", "Integrada en la otra unidad"

    unit_a = models.ForeignKey("samples.StorageEquipment", on_delete=models.PROTECT, related_name="+")
    unit_b = models.ForeignKey("samples.StorageEquipment", on_delete=models.PROTECT, related_name="+")
    decision = models.CharField(max_length=14, choices=Decision.choices)
    notes = models.TextField(blank=True)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [models.UniqueConstraint(fields=["unit_a", "unit_b"], name="organization_review_pair_unique")]


class Instrument(models.Model):
    """Ficha de activo por sección. Una intervención nunca sustituye a la anterior."""
    code = models.SlugField(max_length=48, unique=True)
    name = models.CharField(max_length=140)
    brand = models.CharField(max_length=100, blank=True)
    model = models.CharField(max_length=100, blank=True)
    serial = models.CharField(max_length=100, blank=True)
    section = models.ForeignKey("core.Section", on_delete=models.PROTECT)
    place = models.CharField(max_length=150)
    installed = models.DateField(null=True, blank=True)
    warranty = models.DateField(null=True, blank=True)
    provider = models.CharField(max_length=150, blank=True)
    status = models.CharField(max_length=15, default="active",
                              choices=[("active", "Operativo"), ("repair", "En reparación"), ("retired", "De baja")])
    maintenance_due = models.DateField(null=True, blank=True)
    calibration_due = models.DateField(null=True, blank=True)

    class Meta:
        ordering = ["name", "pk"]

    def __str__(self):
        return f"{self.code} · {self.name}"


class Intervention(ImmutableModel):
    instrument = models.ForeignKey(Instrument, on_delete=models.PROTECT, related_name="events")
    kind = models.CharField(max_length=16, choices=[
        ("maintenance", "Mantención preventiva"), ("calibration", "Calibración"),
        ("failure", "Falla"), ("repair", "Mantención correctiva"), ("check", "Verificación")])
    date = models.DateField()
    details = models.CharField(max_length=1000)
    provider = models.CharField(max_length=150, blank=True)
    cost_clp = models.PositiveBigIntegerField(null=True, blank=True)
    next_date = models.DateField(null=True, blank=True)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-date", "-id"]
