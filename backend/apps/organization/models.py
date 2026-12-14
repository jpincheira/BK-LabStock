from django.conf import settings
from django.db import models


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
