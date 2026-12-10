from decimal import Decimal

from django.conf import settings
from django.db import models

from apps.catalog.models import CURRENCIES

QTY = {"max_digits": 14, "decimal_places": 3}


class Priority(models.TextChoices):
    LOW = "low", "Baja"
    NORMAL = "normal", "Normal"
    HIGH = "high", "Alta"
    URGENT = "urgent", "Urgente"


class PurchaseRequest(models.Model):
    """Solicitud de compra: lo que una sección pide comprar. No es una orden de compra y su aprobación nunca
    mueve stock; el inventario solo cambia al registrar la recepción."""

    custom = models.JSONField("campos personalizados", default=dict, blank=True)

    class Status(models.TextChoices):
        DRAFT = "draft", "Borrador"
        PENDING = "pending", "Pendiente de aprobación"
        IN_REVIEW = "in_review", "En revisión"
        CHANGES_REQUESTED = "changes_requested", "Requiere correcciones"
        APPROVED = "approved", "Aprobada"
        PARTIALLY_APPROVED = "partially_approved", "Aprobada parcialmente"
        REJECTED = "rejected", "Rechazada"
        IN_PURCHASING = "in_purchasing", "En gestión de compras"
        ORDERED = "ordered", "Orden de compra emitida"
        PARTIALLY_RECEIVED = "partially_received", "Recepción parcial"
        RECEIVED = "received", "Recepción completa"
        COMPLETED = "completed", "Finalizada"
        # 1.5.0: cierre autorizado con cantidades que no se recibirán (canceladas o que el proveedor no entregará).
        ADMIN_CLOSED = "admin_closed", "Cerrada con productos no recibidos"
        CANCELLED = "cancelled", "Cancelada"

    AWAITING = (Status.PENDING, Status.IN_REVIEW)
    APPROVED_STATES = (Status.APPROVED, Status.PARTIALLY_APPROVED)
    PURCHASABLE = (Status.APPROVED, Status.PARTIALLY_APPROVED, Status.IN_PURCHASING, Status.ORDERED,
                   Status.PARTIALLY_RECEIVED)
    EDITABLE = (Status.DRAFT, Status.CHANGES_REQUESTED)
    CLOSED = (Status.REJECTED, Status.RECEIVED, Status.COMPLETED, Status.ADMIN_CLOSED, Status.CANCELLED)

    number = models.CharField(max_length=20, unique=True, null=True, blank=True)
    section = models.ForeignKey("core.Section", on_delete=models.PROTECT, related_name="purchase_requests")
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.DRAFT, db_index=True)
    cost_center = models.CharField("centro de costo", max_length=60, blank=True)
    priority = models.CharField("prioridad", max_length=10, choices=Priority.choices, default=Priority.NORMAL,
                                db_index=True)
    required_date = models.DateField("fecha requerida", null=True, blank=True)
    justification = models.TextField("justificación", blank=True)
    currency = models.CharField("moneda", max_length=3, choices=CURRENCIES, default="CLP")
    notes = models.TextField("observaciones", blank=True)
    resolution_notes = models.TextField(blank=True)
    rejection_reason = models.ForeignKey("core.OptionItem", null=True, blank=True, on_delete=models.PROTECT,
                                         related_name="+", verbose_name="motivo de rechazo")
    requested_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    resolved_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT,
                                    related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    submitted_at = models.DateTimeField("enviada el", null=True, blank=True)
    resolved_at = models.DateTimeField(null=True, blank=True)
    # Ronda de aprobación (aumenta al reenviar tras correcciones) y nivel en curso dentro de la ronda.
    approval_round = models.PositiveIntegerField(default=0)
    approval_level = models.PositiveIntegerField(default=0)
    version = models.PositiveIntegerField(default=1)
    parent = models.ForeignKey("self", null=True, blank=True, on_delete=models.PROTECT, related_name="derived",
                               verbose_name="solicitud de origen")
    # Sin aprobador válido al enviar: queda registrado para avisar y no dejarla pendiente sin responsable.
    approver_missing = models.BooleanField(default=False)
    last_reminder_step = models.PositiveIntegerField(default=0)
    # Cierre (1.5.0). Finalización automática: completed_automatically=True y closed_by vacío (el sistema).
    # Cierre administrativo: closed_by, closure_notes y unreceived ([{item, producto, autorizado, recibido,
    # no_recibido}]) registran lo que no se recibirá.
    closed_at = models.DateTimeField("cerrada el", null=True, blank=True)
    closed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT,
                                  related_name="+", verbose_name="cerrada por")
    completed_automatically = models.BooleanField("finalizada automáticamente", default=False)
    closure_notes = models.TextField("justificación del cierre", blank=True)
    unreceived = models.JSONField("cantidades no recibidas", default=list, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return self.number or f"Solicitud {self.pk}"

    @property
    def estimated_total(self):
        return sum(((i.quantity * i.unit_price) for i in self.items.all() if i.unit_price is not None), Decimal(0))

    @property
    def approved_total(self):
        return sum(((i.authorized_quantity * i.unit_price) for i in self.items.all() if i.unit_price is not None),
                   Decimal(0))


class PurchaseRequestItem(models.Model):
    request = models.ForeignKey(PurchaseRequest, on_delete=models.CASCADE, related_name="items")
    # Vacío cuando se solicita un producto aún no registrado en el catálogo (exige permiso específico).
    product = models.ForeignKey("catalog.Product", null=True, blank=True, on_delete=models.PROTECT)
    new_product_name = models.CharField("producto nuevo", max_length=200, blank=True)
    catalog_number = models.CharField("referencia de catálogo", max_length=80, blank=True)
    brand_name = models.CharField("fabricante o marca", max_length=120, blank=True)
    quantity = models.DecimalField("cantidad solicitada", **QTY)
    approved_quantity = models.DecimalField("cantidad aprobada", null=True, blank=True, max_digits=14,
                                            decimal_places=3)
    modification_reason = models.CharField("motivo de la modificación", max_length=300, blank=True)
    decided_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT,
                                   related_name="+")
    stock_at_request = models.DecimalField("stock al solicitar", null=True, blank=True, max_digits=14,
                                           decimal_places=3)
    min_stock_at_request = models.DecimalField("stock mínimo al solicitar", null=True, blank=True, max_digits=14,
                                               decimal_places=3)
    suggested_supplier = models.ForeignKey("catalog.Supplier", null=True, blank=True, on_delete=models.PROTECT,
                                           related_name="+", verbose_name="proveedor sugerido")
    unit_price = models.DecimalField("precio unitario estimado", max_digits=14, decimal_places=2, null=True,
                                     blank=True)
    notes = models.CharField(max_length=200, blank=True)
    position = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["position", "id"]
        constraints = [
            models.CheckConstraint(condition=models.Q(quantity__gt=0), name="request_item_quantity_gt_0"),
            models.CheckConstraint(condition=models.Q(approved_quantity__isnull=True) | models.Q(
                approved_quantity__gte=0, approved_quantity__lte=models.F("quantity")),
                name="request_item_approved_within_requested"),
            models.CheckConstraint(condition=models.Q(product__isnull=False) | ~models.Q(new_product_name=""),
                                   name="request_item_product_or_new_name"),
        ]

    @property
    def display_name(self):
        return self.product.name if self.product_id else self.new_product_name

    @property
    def authorized_quantity(self):
        """Lo que compras puede gestionar: lo aprobado o, si no hubo decisión por ítem, lo solicitado."""
        if self.request.status in (PurchaseRequest.Status.DRAFT, PurchaseRequest.Status.PENDING,
                                   PurchaseRequest.Status.IN_REVIEW, PurchaseRequest.Status.CHANGES_REQUESTED,
                                   PurchaseRequest.Status.REJECTED):
            return Decimal(0)
        return self.quantity if self.approved_quantity is None else self.approved_quantity

    @property
    def rejected_quantity(self):
        return Decimal(0) if self.approved_quantity is None else self.quantity - self.approved_quantity


class PurchaseRequestApproval(models.Model):
    """Asignación de un aprobador a una solicitud en una ronda y un nivel, con su decisión."""

    class Kind(models.TextChoices):
        PRINCIPAL = "principal", "Principal"
        SUBSTITUTE = "substitute", "Reemplazante"
        ESCALATION = "escalation", "Escalamiento"
        REASSIGNED = "reassigned", "Reasignado"

    class Decision(models.TextChoices):
        APPROVED = "approved", "Aprobó"
        PARTIAL = "partial", "Aprobó parcialmente"
        REJECTED = "rejected", "Rechazó"
        CHANGES = "changes", "Solicitó correcciones"

    request = models.ForeignKey(PurchaseRequest, on_delete=models.CASCADE, related_name="approvals")
    round = models.PositiveIntegerField()
    level = models.PositiveIntegerField(default=1)
    mode = models.CharField(max_length=3, choices=[("any", "Basta uno"), ("all", "Todos")], default="any")
    rule = models.ForeignKey("ApprovalRule", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="purchase_approvals")
    kind = models.CharField(max_length=12, choices=Kind.choices, default=Kind.PRINCIPAL)
    is_active = models.BooleanField(default=True, help_text="Falso si fue reasignada a otra persona.")
    decision = models.CharField(max_length=10, choices=Decision.choices, blank=True)
    decided_at = models.DateTimeField(null=True, blank=True)
    notes = models.TextField(blank=True)
    assigned_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["round", "level", "id"]
        constraints = [models.UniqueConstraint(fields=["request", "round", "level", "user"],
                                               name="uniq_approver_per_request_level")]


class PurchaseRequestVersion(models.Model):
    """Copia de la solicitud tal como se envió a aprobación (se conserva al corregir y reenviar)."""

    request = models.ForeignKey(PurchaseRequest, on_delete=models.CASCADE, related_name="versions")
    version = models.PositiveIntegerField()
    data = models.JSONField()
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["request", "version"]
        constraints = [models.UniqueConstraint(fields=["request", "version"], name="uniq_request_version")]


class PurchaseRequestEvent(models.Model):
    """Línea de tiempo de la solicitud (cambios de estado y hechos relevantes), visible para el solicitante.
    La auditoría completa con valores anteriores y nuevos está en AuditLog."""

    request = models.ForeignKey(PurchaseRequest, on_delete=models.CASCADE, related_name="events")
    action = models.CharField(max_length=40)
    from_status = models.CharField(max_length=20, blank=True)
    to_status = models.CharField(max_length=20, blank=True)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT,
                             related_name="+")
    detail = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["created_at", "id"]


class RequestSequence(models.Model):
    """Correlativo anual de solicitudes (SC-AAAA-NNNN), incrementado bajo bloqueo."""

    year = models.PositiveIntegerField(primary_key=True)
    last = models.PositiveIntegerField(default=0)


class ApprovalRule(models.Model):
    """Quién aprueba qué. Todos los criterios vacíos = aplica a cualquier solicitud.
    Para cada nivel se usa la primera regla activa que coincide (por orden)."""

    name = models.CharField("nombre", max_length=120)
    is_active = models.BooleanField(default=True)
    position = models.PositiveIntegerField("orden", default=0)
    level = models.PositiveIntegerField("nivel", default=1)
    mode = models.CharField("modo", max_length=3, choices=[("any", "Basta la aprobación de uno"),
                                                           ("all", "Se requiere la aprobación de todos")],
                            default="any")
    # Criterios
    sections = models.ManyToManyField("core.Section", blank=True, related_name="+", verbose_name="secciones")
    cost_centers = models.JSONField("centros de costo", default=list, blank=True)
    categories = models.ManyToManyField("catalog.Category", blank=True, related_name="+")
    priorities = models.JSONField("prioridades", default=list, blank=True)
    min_amount = models.DecimalField("importe desde", max_digits=16, decimal_places=2, null=True, blank=True)
    max_amount = models.DecimalField("importe hasta", max_digits=16, decimal_places=2, null=True, blank=True)
    amount_currency = models.CharField("moneda del importe", max_length=3, choices=CURRENCIES, default="CLP")
    requester_roles = models.ManyToManyField("accounts.Role", blank=True, related_name="+",
                                             verbose_name="roles del solicitante")
    # Responsables
    approver_users = models.ManyToManyField(settings.AUTH_USER_MODEL, blank=True, related_name="+",
                                            verbose_name="aprobadores")
    approver_roles = models.ManyToManyField("accounts.Role", blank=True, related_name="+",
                                            verbose_name="roles aprobadores")
    substitute_users = models.ManyToManyField(settings.AUTH_USER_MODEL, blank=True, related_name="+",
                                              verbose_name="reemplazantes")
    escalation_users = models.ManyToManyField(settings.AUTH_USER_MODEL, blank=True, related_name="+",
                                              verbose_name="responsables de escalamiento")
    allow_self_approval = models.BooleanField("permitir que el solicitante apruebe su propia solicitud",
                                              default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["level", "position", "id"]

    def __str__(self):
        return self.name


class PurchaseOrder(models.Model):
    custom = models.JSONField("campos personalizados", default=dict, blank=True)
    class Status(models.TextChoices):
        DRAFT = "draft", "Borrador"
        # Solo para órdenes directas (sin solicitud aprobada) o que exceden lo aprobado (1.5.0).
        PENDING_APPROVAL = "pending_approval", "Pendiente de autorización"
        # El valor «approved» se conserva para no alterar los registros históricos: desde 1.5.0 significa
        # «Emitida» (lista para enviar al proveedor), con o sin autorización previa.
        ISSUED = "approved", "Emitida"
        SENT = "sent", "Enviada al proveedor"
        # Estado heredado (hasta 1.4.0). Equivale a «Enviada al proveedor» y ya no se asigna a órdenes nuevas.
        CONFIRMED = "confirmed", "Enviada al proveedor (confirmada)"
        PARTIALLY_RECEIVED = "partially_received", "Recepción parcial"
        RECEIVED = "received", "Recepción completa"
        CANCELLED = "cancelled", "Cancelada"

    RECEIVABLE = (Status.ISSUED, Status.SENT, Status.CONFIRMED, Status.PARTIALLY_RECEIVED)
    OPEN = (Status.DRAFT, Status.PENDING_APPROVAL) + RECEIVABLE
    EDITABLE = (Status.DRAFT, Status.PENDING_APPROVAL, Status.ISSUED)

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
    # Autorización (órdenes directas o que exceden lo aprobado en la solicitud). En órdenes anteriores a 1.5.0
    # registra la aprobación que entonces era obligatoria.
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT,
                                    related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    approved_at = models.DateTimeField(null=True, blank=True)
    sent_at = models.DateTimeField(null=True, blank=True)
    closed_at = models.DateTimeField(null=True, blank=True)
    issued_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT,
                                  related_name="+", verbose_name="emitida por")
    issued_at = models.DateTimeField("emitida el", null=True, blank=True)
    sent_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT,
                                related_name="+", verbose_name="enviada por")
    # Motivos por los que la orden requiere autorización (se recalculan al emitir y al modificar).
    authorization_reasons = models.JSONField("motivos de autorización", default=list, blank=True)
    cancel_reason = models.TextField("motivo de cancelación", blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return self.number or f"Orden {self.pk}"

    @property
    def total(self):
        return sum((i.quantity * (i.unit_price or 0) for i in self.items.all()), 0)

    @property
    def has_pending(self):
        return any(i.pending_quantity > 0 for i in self.items.all())


class PurchaseOrderItem(models.Model):
    order = models.ForeignKey(PurchaseOrder, on_delete=models.CASCADE, related_name="items")
    product = models.ForeignKey("catalog.Product", on_delete=models.PROTECT)
    quantity = models.DecimalField(**QTY)
    unit_price = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    received_quantity = models.DecimalField(default=0, **QTY)
    # Cantidad pendiente cancelada formalmente (el proveedor no la entregará). Deja de esperarse en la recepción.
    cancelled_quantity = models.DecimalField(default=0, **QTY)
    cancel_reason = models.CharField("motivo de la cancelación", max_length=300, blank=True)
    cancelled_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT,
                                     related_name="+")
    cancelled_at = models.DateTimeField(null=True, blank=True)
    # Enlace heredado (hasta 1.2.0). Desde 1.3.0 la trazabilidad está en PurchaseOrderAllocation.
    request_item = models.OneToOneField(PurchaseRequestItem, null=True, blank=True, on_delete=models.PROTECT,
                                        related_name="order_item")

    class Meta:
        constraints = [
            models.CheckConstraint(condition=models.Q(quantity__gt=0), name="order_item_quantity_gt_0"),
            models.CheckConstraint(condition=models.Q(received_quantity__gte=0), name="order_item_received_gte_0"),
            models.CheckConstraint(condition=models.Q(cancelled_quantity__gte=0), name="order_item_cancelled_gte_0"),
            models.UniqueConstraint(fields=["order", "product"], name="uniq_product_per_order"),
        ]

    @property
    def pending_quantity(self):
        return max(self.quantity - self.received_quantity - self.cancelled_quantity, 0)


class PurchaseOrderAllocation(models.Model):
    """Cantidad de un ítem de solicitud cubierta por un ítem de orden. La suma por ítem de solicitud (en órdenes
    no canceladas) nunca supera lo autorizado: es lo que impide comprar dos veces lo mismo."""

    order_item = models.ForeignKey(PurchaseOrderItem, on_delete=models.CASCADE, related_name="allocations")
    request_item = models.ForeignKey(PurchaseRequestItem, on_delete=models.PROTECT, related_name="allocations")
    quantity = models.DecimalField(**QTY)
    received_quantity = models.DecimalField(default=0, **QTY)
    # Parte de esta asignación cancelada en la orden (1.5.0): vuelve a quedar disponible para ordenarse.
    cancelled_quantity = models.DecimalField(default=0, **QTY)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["id"]
        constraints = [
            models.CheckConstraint(condition=models.Q(quantity__gt=0), name="allocation_quantity_gt_0"),
            models.UniqueConstraint(fields=["order_item", "request_item"], name="uniq_allocation"),
        ]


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


class SupplierCommunication(models.Model):
    """Historial de comunicaciones con el proveedor sobre una orden (1.5.0): notificación de productos pendientes,
    envío de la orden y otros. Guarda lo enviado tal cual, quién lo envió y el resultado."""

    class Kind(models.TextChoices):
        PENDING_ITEMS = "pending_items", "Productos pendientes de entrega"
        ORDER = "order", "Envío de la orden de compra"

    class Status(models.TextChoices):
        SENT = "sent", "Enviado"
        FAILED = "failed", "Fallido"

    order = models.ForeignKey(PurchaseOrder, on_delete=models.PROTECT, related_name="communications")
    supplier = models.ForeignKey("catalog.Supplier", on_delete=models.PROTECT, related_name="communications")
    kind = models.CharField(max_length=20, choices=Kind.choices)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.SENT)
    to = models.CharField("para", max_length=1000)
    cc = models.CharField("copia", max_length=1000, blank=True)
    subject = models.CharField("asunto", max_length=250)
    body = models.TextField("contenido")
    attached_pdf = models.BooleanField("orden adjunta en PDF", default=False)
    # Huella del contenido: evita reenvíos accidentales idénticos en pocos minutos.
    fingerprint = models.CharField(max_length=64, db_index=True)
    error = models.CharField(max_length=500, blank=True)
    snapshot = models.JSONField("productos informados", default=list, blank=True)
    sent_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    sent_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-sent_at", "-id"]
