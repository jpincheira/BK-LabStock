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


class TemperatureReading(ImmutableModel):
    unit = models.ForeignKey("samples.StorageEquipment", on_delete=models.PROTECT)
    measured = models.DecimalField(max_digits=6, decimal_places=1)
    minimum = models.DecimalField(max_digits=6, decimal_places=1, null=True)
    maximum = models.DecimalField(max_digits=6, decimal_places=1, null=True)
    deviation = models.BooleanField(db_index=True)
    notes = models.CharField(max_length=350, blank=True)
    affected = models.JSONField(default=dict)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-pk"]


class TemperatureReview(ImmutableModel):
    reading = models.OneToOneField(TemperatureReading, on_delete=models.PROTECT, related_name="review")
    action = models.CharField(max_length=900)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)


class CostSheet(models.Model):
    def __str__(self):
        return f"#{self.pk} · {self.name}"

    section = models.ForeignKey("core.Section", on_delete=models.PROTECT)
    name = models.CharField(max_length=120)
    outputs = models.PositiveIntegerField()
    sale_price = models.DecimalField(max_digits=14, decimal_places=2, null=True)
    lines = models.JSONField()
    total = models.DecimalField(max_digits=22, decimal_places=4)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-pk"]


class LabRun(ImmutableModel):
    sheet_snapshot = models.JSONField(null=True, editable=False)
    code = models.CharField(max_length=80, unique=True)
    instrument = models.ForeignKey(Instrument, on_delete=models.PROTECT)
    section = models.ForeignKey("core.Section", on_delete=models.PROTECT)
    performed_on = models.DateField()
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)
    sheet = models.ForeignKey(CostSheet, null=True, on_delete=models.PROTECT)
    outputs = models.PositiveIntegerField()
    samples = models.ManyToManyField("samples.Sample", through="RunSample")
    lots = models.ManyToManyField("inventory.Lot", through="RunLot")

    class Meta:
        ordering = ["-performed_on", "-pk"]


class RunSample(ImmutableModel):
    run = models.ForeignKey(LabRun, on_delete=models.PROTECT)
    sample = models.ForeignKey("samples.Sample", on_delete=models.PROTECT)
    code = models.CharField(max_length=80, db_index=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["run", "sample"], name="run_sample_unique")]


class RunLot(ImmutableModel):
    run = models.ForeignKey(LabRun, on_delete=models.PROTECT)
    lot = models.ForeignKey("inventory.Lot", on_delete=models.PROTECT)
    quantity = models.DecimalField(max_digits=14, decimal_places=4)
    price_clp = models.DecimalField(max_digits=14, decimal_places=2, null=True)
    recorded_state = models.CharField(max_length=20)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["run", "lot"], name="run_lot_unique")]


class LisExchange(ImmutableModel):
    """Mensaje aceptado de la interfaz de pruebas. La recuperación nunca retira una muestra."""
    control = models.CharField(max_length=64, unique=True)
    digest = models.CharField(max_length=64)
    sample = models.ForeignKey("samples.Sample", on_delete=models.PROTECT)
    section = models.ForeignKey("core.Section", on_delete=models.PROTECT)
    kind = models.CharField(max_length=16)
    response = models.TextField()
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-pk"]


class LisReview(ImmutableModel):
    exchange = models.OneToOneField(LisExchange, on_delete=models.PROTECT, related_name="review")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)
