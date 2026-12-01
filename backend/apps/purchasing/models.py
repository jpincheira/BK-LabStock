from django.conf import settings
from django.db import models

from apps.catalog.models import CURRENCIES

QTY = {"max_digits": 14, "decimal_places": 3}


class PurchaseRequest(models.Model):
    custom = models.JSONField("campos personalizados", default=dict, blank=True)
    class Status(models.TextChoices):
        PENDING = "pending", "Pendiente de aprobación"
        APPROVED = "approved", "Aprobada"
        REJECTED = "rejected", "Rechazada"
        ORDERED = "ordered", "En orden de compra"
        CANCELLED = "cancelled", "Cancelada"

    number = models.CharField(max_length=20, unique=True, null=True, blank=True)
    section = models.ForeignKey("core.Section", on_delete=models.PROTECT, related_name="purchase_requests")
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.PENDING, db_index=True)
    notes = models.TextField(blank=True)
    resolution_notes = models.TextField(blank=True)
    requested_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    resolved_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT,
                                    related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    resolved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return self.number or f"Solicitud {self.pk}"


class PurchaseRequestItem(models.Model):
    request = models.ForeignKey(PurchaseRequest, on_delete=models.CASCADE, related_name="items")
    product = models.ForeignKey("catalog.Product", on_delete=models.PROTECT)
    quantity = models.DecimalField(**QTY)
    notes = models.CharField(max_length=200, blank=True)

    class Meta:
        constraints = [models.CheckConstraint(condition=models.Q(quantity__gt=0), name="request_item_quantity_gt_0")]


class PurchaseOrder(models.Model):
    custom = models.JSONField("campos personalizados", default=dict, blank=True)
    class Status(models.TextChoices):
        DRAFT = "draft", "Borrador"
        PENDING_APPROVAL = "pending_approval", "Pendiente de aprobación"
        APPROVED = "approved", "Aprobada"
        SENT = "sent", "Enviada"
        CONFIRMED = "confirmed", "Confirmada"
        PARTIALLY_RECEIVED = "partially_received", "Parcialmente recibida"
        RECEIVED = "received", "Recibida"
        CANCELLED = "cancelled", "Cancelada"

    RECEIVABLE = (Status.APPROVED, Status.SENT, Status.CONFIRMED, Status.PARTIALLY_RECEIVED)
    OPEN = (Status.DRAFT, Status.PENDING_APPROVAL) + RECEIVABLE

    number = models.CharField(max_length=20, unique=True, null=True, blank=True)
    supplier = models.ForeignKey("catalog.Supplier", on_delete=models.PROTECT, related_name="purchase_orders")
    section = models.ForeignKey("core.Section", null=True, blank=True, on_delete=models.PROTECT,
                                help_text="Sección de destino; vacío si la orden consolida varias secciones.")
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.DRAFT, db_index=True)
    currency = models.CharField(max_length=3, choices=CURRENCIES, default="CLP")
    expected_date = models.DateField("fecha estimada de entrega", null=True, blank=True)
    quotation_reference = models.CharField("cotización", max_length=80, blank=True)
    notes = models.TextField(blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT,
                                    related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    approved_at = models.DateTimeField(null=True, blank=True)
    sent_at = models.DateTimeField(null=True, blank=True)
    closed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return self.number or f"Orden {self.pk}"

    @property
    def total(self):
        return sum((i.quantity * (i.unit_price or 0) for i in self.items.all()), 0)


class PurchaseOrderItem(models.Model):
    order = models.ForeignKey(PurchaseOrder, on_delete=models.CASCADE, related_name="items")
    product = models.ForeignKey("catalog.Product", on_delete=models.PROTECT)
    quantity = models.DecimalField(**QTY)
    unit_price = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    received_quantity = models.DecimalField(default=0, **QTY)
    request_item = models.OneToOneField(PurchaseRequestItem, null=True, blank=True, on_delete=models.PROTECT,
                                        related_name="order_item")

    class Meta:
        constraints = [
            models.CheckConstraint(condition=models.Q(quantity__gt=0), name="order_item_quantity_gt_0"),
            models.CheckConstraint(condition=models.Q(received_quantity__gte=0), name="order_item_received_gte_0"),
            models.UniqueConstraint(fields=["order", "product"], name="uniq_product_per_order"),
        ]

    @property
    def pending_quantity(self):
        return max(self.quantity - self.received_quantity, 0)


class Quotation(models.Model):
    """Cotización de un proveedor. Sirve para comparar precios y respaldar la orden de compra."""

    supplier = models.ForeignKey("catalog.Supplier", on_delete=models.PROTECT, related_name="quotations")
    reference = models.CharField("n.º de cotización", max_length=60)
    quoted_at = models.DateField("fecha")
    valid_until = models.DateField("válida hasta", null=True, blank=True)
    currency = models.CharField(max_length=3, choices=CURRENCIES, default="CLP")
    notes = models.TextField(blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-quoted_at", "-id"]

    def __str__(self):
        return f"{self.reference} · {self.supplier}"


class QuotationItem(models.Model):
    quotation = models.ForeignKey(Quotation, on_delete=models.CASCADE, related_name="items")
    product = models.ForeignKey("catalog.Product", on_delete=models.PROTECT, related_name="quotation_items")
    unit_price = models.DecimalField(max_digits=14, decimal_places=2)
    min_quantity = models.DecimalField("cantidad mínima", max_digits=14, decimal_places=3, null=True, blank=True)
    lead_time_days = models.PositiveIntegerField("plazo de entrega (días)", null=True, blank=True)
    notes = models.CharField(max_length=200, blank=True)

    class Meta:
        constraints = [models.CheckConstraint(condition=models.Q(unit_price__gte=0), name="quotation_price_gte_0")]


class SupplierEvaluation(models.Model):
    """Evaluación periódica de un proveedor: puntajes (1–5) y los indicadores calculados del período."""

    supplier = models.ForeignKey("catalog.Supplier", on_delete=models.PROTECT, related_name="evaluations")
    period_start = models.DateField()
    period_end = models.DateField()
    delivery_score = models.PositiveSmallIntegerField("cumplimiento de plazos")
    quality_score = models.PositiveSmallIntegerField("calidad de los productos")
    documentation_score = models.PositiveSmallIntegerField("documentación (certificados, facturas)")
    service_score = models.PositiveSmallIntegerField("atención y soporte")
    metrics = models.JSONField("indicadores calculados", default=dict, blank=True)
    comments = models.TextField(blank=True)
    evaluator = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-period_end", "-id"]
        constraints = [
            models.CheckConstraint(condition=models.Q(period_start__lte=models.F("period_end")),
                                   name="supplier_eval_period_valid"),
        ] + [models.CheckConstraint(condition=models.Q(**{f"{f}__gte": 1, f"{f}__lte": 5}), name=f"supplier_eval_{f}_1_5")
             for f in ("delivery_score", "quality_score", "documentation_score", "service_score")]

    @property
    def average(self):
        return round((self.delivery_score + self.quality_score + self.documentation_score + self.service_score) / 4, 2)
