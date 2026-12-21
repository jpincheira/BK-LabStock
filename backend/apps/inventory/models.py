import datetime
import uuid

from django.conf import settings
from django.db import models
from django.utils import timezone

from apps.catalog.models import CURRENCIES
from apps.core.models import ImmutableModel

QTY = {"max_digits": 14, "decimal_places": 3}


class Location(models.Model):
    """Dirección de stock de reactivos (1.7.0). Cada una está anclada a una unidad de almacenamiento completa o a uno de
    sus compartimentos de la estructura central (Organización del laboratorio) y se sincroniza con ellos: el usuario
    administra unidades y compartimentos, nunca registra dos veces el mismo lugar. Los saldos, movimientos y demás
    registros siguen referenciando esta tabla, por lo que sus identificadores no cambian."""
    custom = models.JSONField("campos personalizados", default=dict, blank=True)
    class Type(models.TextChoices):
        WAREHOUSE = "warehouse", "Bodega"
        FRIDGE = "fridge", "Refrigerador"
        FREEZER = "freezer", "Congelador"
        ULT_FREEZER = "ult_freezer", "Ultracongelador"
        SHELF = "shelf", "Estantería"
        CABINET = "cabinet", "Gabinete"
        DRAWER = "drawer", "Cajón"
        TRAY = "tray", "Bandeja"
        EQUIPMENT = "equipment", "Equipo"
        QUARANTINE = "quarantine", "Área de cuarentena"
        OTHER = "other", "Otra"

    code = models.CharField(max_length=40, unique=True)
    name = models.CharField(max_length=120)
    type = models.CharField(max_length=20, choices=Type.choices, default=Type.SHELF)
    # 1.6.0: sección obligatoria. 1.7.0: dato heredado opcional; la autorización está en la unidad o el compartimento.
    section = models.ForeignKey("core.Section", null=True, blank=True, on_delete=models.PROTECT, related_name="locations")
    parent = models.ForeignKey("self", null=True, blank=True, on_delete=models.PROTECT, related_name="children")
    storage_unit = models.ForeignKey("samples.StorageEquipment", null=True, blank=True, on_delete=models.PROTECT,
                                     related_name="stock_locations", verbose_name="unidad de almacenamiento")
    compartment = models.OneToOneField("samples.StorageCompartment", null=True, blank=True, on_delete=models.PROTECT,
                                       related_name="stock_location", verbose_name="compartimento")
    temp_min = models.DecimalField(max_digits=6, decimal_places=1, null=True, blank=True)
    temp_max = models.DecimalField(max_digits=6, decimal_places=1, null=True, blank=True)
    responsible = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    capacity = models.CharField(max_length=80, blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["code"]
        constraints = [
            # Una sola dirección de stock para la unidad completa (las demás son de sus compartimentos).
            models.UniqueConstraint(fields=["storage_unit"], condition=models.Q(compartment__isnull=True),
                                    name="inventory_location_one_per_whole_unit"),
        ]

    def __str__(self):
        return f"{self.code} · {self.name}"

    @property
    def path(self):
        parts, node, guard = [], self, 0
        while node is not None and guard < 20:
            parts.append(node.name)
            node, guard = node.parent, guard + 1
        return " → ".join(reversed(parts))

    def storage_conflict(self, product):
        """Devuelve un mensaje si la temperatura de la ubicación es incompatible con la temperatura de
        almacenamiento del producto. Solo compara cuando la opción elegida tiene límites numéricos."""
        pmin, pmax = product.temperature_limits()
        if pmin is None and pmax is None:
            return None
        if self.temp_min is None and self.temp_max is None:
            return None
        lo_ok = pmin is None or self.temp_min is None or self.temp_min >= pmin
        hi_ok = pmax is None or self.temp_max is None or self.temp_max <= pmax
        if lo_ok and hi_ok:
            return None
        return (f"La ubicación {self.code} ({self.temp_min} a {self.temp_max} °C) no cumple la temperatura de "
                f"almacenamiento de {product.name} ({product.storage_temperature.label}).")


class Lot(models.Model):
    custom = models.JSONField("campos personalizados", default=dict, blank=True)
    class Quality(models.TextChoices):
        PENDING = "pending", "Pendiente de evaluación"
        QUARANTINE = "quarantine", "En cuarentena"
        IN_EVALUATION = "in_evaluation", "En evaluación"
        APPROVED = "approved", "Aprobado"
        REJECTED = "rejected", "Rechazado"
        WITHDRAWN = "withdrawn", "Retirado"

    UNRELEASED = (Quality.PENDING, Quality.QUARANTINE, Quality.IN_EVALUATION)
    TRANSITIONS = {
        Quality.PENDING: [Quality.QUARANTINE, Quality.IN_EVALUATION, Quality.APPROVED, Quality.REJECTED,
                          Quality.WITHDRAWN],
        Quality.QUARANTINE: [Quality.IN_EVALUATION, Quality.APPROVED, Quality.REJECTED, Quality.WITHDRAWN],
        Quality.IN_EVALUATION: [Quality.QUARANTINE, Quality.APPROVED, Quality.REJECTED, Quality.WITHDRAWN],
        Quality.APPROVED: [Quality.QUARANTINE, Quality.WITHDRAWN],
        Quality.REJECTED: [Quality.WITHDRAWN],
        Quality.WITHDRAWN: [],
    }

    product = models.ForeignKey("catalog.Product", on_delete=models.PROTECT, related_name="lots")
    lot_number = models.CharField(max_length=80)
    serial_number = models.CharField(max_length=80, blank=True)
    internal_code = models.CharField(max_length=40, unique=True, null=True, blank=True)
    manufacture_date = models.DateField(null=True, blank=True)
    expiry_date = models.DateField(null=True, blank=True)
    received_at = models.DateField(default=datetime.date.today)
    supplier = models.ForeignKey("catalog.Supplier", null=True, blank=True, on_delete=models.PROTECT)
    unit_price = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    currency = models.CharField(max_length=3, choices=CURRENCIES, default="CLP")
    quality_status = models.CharField(max_length=20, choices=Quality.choices, default=Quality.APPROVED, db_index=True)
    opened_at = models.DateField(null=True, blank=True)
    reconstituted_at = models.DateField(null=True, blank=True)
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["expiry_date", "id"]
        constraints = [models.UniqueConstraint(fields=["product", "lot_number"], name="uniq_lot_per_product")]

    def __str__(self):
        return f"{self.product.name} · lote {self.lot_number}"

    @property
    def effective_expiry(self):
        """Vencimiento efectivo: la fecha más restrictiva entre el vencimiento original y la
        estabilidad después de apertura o reconstitución."""
        dates = [self.expiry_date]
        p = self.product
        if self.opened_at and p.stability_after_opening_days is not None:
            dates.append(self.opened_at + datetime.timedelta(days=p.stability_after_opening_days))
        if self.reconstituted_at and p.stability_after_reconstitution_days is not None:
            dates.append(self.reconstituted_at + datetime.timedelta(days=p.stability_after_reconstitution_days))
        dates = [d for d in dates if d]
        return min(dates) if dates else None

    @property
    def is_expired(self):
        exp = self.effective_expiry
        return exp is not None and exp < timezone.localdate()

    @property
    def days_to_expiry(self):
        exp = self.effective_expiry
        return None if exp is None else (exp - timezone.localdate()).days


class StockBalance(models.Model):
    """Saldo físico ÚNICO de un lote en una ubicación. Solo lo modifican los servicios transaccionales.

    1.7.0: `section` vacío = stock compartido (lo usan todas las secciones autorizadas por el producto);
    con valor = stock reservado a esa sección. El saldo nunca se duplica por sección."""

    product = models.ForeignKey("catalog.Product", on_delete=models.PROTECT, related_name="balances")
    lot = models.ForeignKey(Lot, on_delete=models.PROTECT, related_name="balances")
    section = models.ForeignKey("core.Section", null=True, blank=True, on_delete=models.PROTECT, related_name="balances",
                                verbose_name="sección reservada")
    location = models.ForeignKey(Location, on_delete=models.PROTECT, related_name="balances")
    quantity = models.DecimalField(default=0, **QTY)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["lot", "location"], name="uniq_balance_lot_location"),
            models.CheckConstraint(condition=models.Q(quantity__gte=0), name="balance_quantity_never_negative"),
        ]
        indexes = [models.Index(fields=["product", "section"])]


class Receipt(models.Model):
    number = models.CharField(max_length=20, unique=True, null=True, blank=True)
    section = models.ForeignKey("core.Section", on_delete=models.PROTECT, related_name="receipts")
    supplier = models.ForeignKey("catalog.Supplier", null=True, blank=True, on_delete=models.PROTECT)
    reason = models.ForeignKey("core.OptionItem", null=True, blank=True, on_delete=models.PROTECT, related_name="receipts",
                               verbose_name="motivo de ingreso")
    purchase_order_number = models.CharField(max_length=60, blank=True)
    document_number = models.CharField("n.º de factura o guía de despacho", max_length=60, blank=True)
    purchase_order = models.ForeignKey("purchasing.PurchaseOrder", null=True, blank=True, on_delete=models.PROTECT,
                                       related_name="receipts")
    received_at = models.DateField(default=datetime.date.today)
    received_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    transport_conditions = models.CharField(max_length=200, blank=True)
    reception_temperature = models.DecimalField(max_digits=6, decimal_places=1, null=True, blank=True)
    packaging_ok = models.BooleanField("embalaje íntegro", default=True)
    discrepancies = models.TextField(blank=True)
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    custom = models.JSONField("campos personalizados", default=dict, blank=True)
    # Anulación (1.5.0): revierte el stock con movimientos compensatorios y recalcula la orden y la solicitud.
    annulled_at = models.DateTimeField("anulada el", null=True, blank=True)
    annulled_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT,
                                    related_name="+", verbose_name="anulada por")
    annul_reason = models.TextField("motivo de la anulación", blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return self.number or f"Ingreso {self.pk}"


class ReceiptItem(models.Model):
    receipt = models.ForeignKey(Receipt, on_delete=models.CASCADE, related_name="items")
    product = models.ForeignKey("catalog.Product", on_delete=models.PROTECT)
    lot = models.ForeignKey(Lot, on_delete=models.PROTECT, related_name="receipt_items")
    location = models.ForeignKey(Location, on_delete=models.PROTECT)
    quantity = models.DecimalField(**QTY)
    unit_price = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    currency = models.CharField(max_length=3, choices=CURRENCIES, default="CLP")
    order_item = models.ForeignKey("purchasing.PurchaseOrderItem", null=True, blank=True, on_delete=models.PROTECT,
                                   related_name="receipt_items")

    class Meta:
        constraints = [models.CheckConstraint(condition=models.Q(quantity__gt=0), name="receipt_item_quantity_gt_0")]


class ConsumptionSession(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="consumption_sessions")
    section = models.ForeignKey("core.Section", null=True, blank=True, on_delete=models.PROTECT)
    started_at = models.DateTimeField(auto_now_add=True)
    closed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-started_at"]


class StockMovement(ImmutableModel):
    """Libro transaccional de inventario: fuente de trazabilidad. Solo inserción."""
    custom = models.JSONField("campos personalizados", default=dict, blank=True)

    class Type(models.TextChoices):
        IN = "IN", "Ingreso"
        OUT = "OUT", "Egreso"
        REVERSAL = "REV", "Reversión"
        TRANSFER_OUT = "TRO", "Salida por transferencia"
        TRANSFER_IN = "TRI", "Entrada por transferencia"
        ADJUSTMENT = "ADJ", "Ajuste de inventario"

    uid = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    type = models.CharField(max_length=4, choices=Type.choices, db_index=True)
    product = models.ForeignKey("catalog.Product", on_delete=models.PROTECT, related_name="movements")
    lot = models.ForeignKey(Lot, on_delete=models.PROTECT, related_name="movements")
    # Sección del saldo afectado (reserva). Vacía en movimientos de stock compartido (1.7.0).
    section = models.ForeignKey("core.Section", null=True, blank=True, on_delete=models.PROTECT, related_name="movements")
    # 1.7.0: sección que realiza el consumo, registrada explícitamente. Vacía en movimientos anteriores a 1.7.0
    # («no determinada»): no se infiere de la ubicación.
    consumer_section = models.ForeignKey("core.Section", null=True, blank=True, on_delete=models.PROTECT,
                                         related_name="consumptions", verbose_name="sección consumidora")
    location = models.ForeignKey(Location, on_delete=models.PROTECT, related_name="movements")
    quantity = models.DecimalField(help_text="Variación con signo: positivo ingresa, negativo egresa.", **QTY)
    balance_before = models.DecimalField(**QTY)
    balance_after = models.DecimalField(**QTY)
    reason = models.ForeignKey("core.OptionItem", null=True, blank=True, on_delete=models.PROTECT)
    reason_label = models.CharField(max_length=120, blank=True)
    equipment = models.ForeignKey("core.OptionItem", null=True, blank=True, on_delete=models.PROTECT, related_name="+",
                                  verbose_name="equipo o metodología")
    notes = models.TextField(blank=True)
    justification = models.TextField(blank=True)
    unit_price = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    currency = models.CharField(max_length=3, blank=True)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="movements")
    authorized_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT,
                                      related_name="authorized_movements")
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    idempotency_key = models.CharField(max_length=80, null=True, blank=True, unique=True)
    reverses = models.OneToOneField("self", null=True, blank=True, on_delete=models.PROTECT, related_name="reversed_by")
    session = models.ForeignKey(ConsumptionSession, null=True, blank=True, on_delete=models.PROTECT,
                                related_name="movements")
    receipt_item = models.ForeignKey(ReceiptItem, null=True, blank=True, on_delete=models.PROTECT,
                                     related_name="movements")
    transfer_item = models.ForeignKey("TransferItem", null=True, blank=True, on_delete=models.PROTECT,
                                      related_name="movements")
    inventory_item = models.ForeignKey("PhysicalInventoryItem", null=True, blank=True, on_delete=models.PROTECT,
                                       related_name="movements")
    relocation = models.ForeignKey("StockRelocation", null=True, blank=True, on_delete=models.PROTECT,
                                   related_name="movements")

    class Meta:
        ordering = ["-created_at", "-id"]
        constraints = [
            models.CheckConstraint(condition=~models.Q(quantity=0), name="movement_quantity_not_zero"),
            models.CheckConstraint(condition=models.Q(balance_after__gte=0), name="movement_balance_after_gte_0"),
            models.CheckConstraint(condition=models.Q(balance_after=models.F("balance_before") + models.F("quantity")),
                                   name="movement_balance_consistent"),
        ]
        indexes = [models.Index(fields=["lot", "created_at"]), models.Index(fields=["product", "created_at"])]

    def __str__(self):
        return f"{self.get_type_display()} {self.quantity.normalize():f} · {self.lot}"


class StockRelocation(ImmutableModel):
    """Traslado físico de existencias entre ubicaciones (1.7.0). No cambia la reserva del saldo ni las secciones
    autorizadas para usar el producto. Genera una salida (TRO) y una entrada (TRI) en el libro de movimientos."""

    uid = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    product = models.ForeignKey("catalog.Product", on_delete=models.PROTECT, related_name="+")
    lot = models.ForeignKey(Lot, on_delete=models.PROTECT, related_name="relocations")
    from_location = models.ForeignKey(Location, on_delete=models.PROTECT, related_name="+")
    to_location = models.ForeignKey(Location, on_delete=models.PROTECT, related_name="+")
    from_path = models.CharField("ruta de origen (copia)", max_length=400)
    to_path = models.CharField("ruta de destino (copia)", max_length=400)
    quantity = models.DecimalField(**QTY)
    section = models.ForeignKey("core.Section", null=True, blank=True, on_delete=models.PROTECT, related_name="+",
                                verbose_name="sección reservada del saldo trasladado")
    reason = models.CharField("motivo", max_length=300)
    notes = models.TextField("observaciones", blank=True)
    warnings = models.JSONField(default=list, blank=True)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    idempotency_key = models.CharField(max_length=80, null=True, blank=True, unique=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        constraints = [models.CheckConstraint(condition=models.Q(quantity__gt=0), name="relocation_quantity_gt_0")]


class Transfer(models.Model):
    custom = models.JSONField("campos personalizados", default=dict, blank=True)
    class Status(models.TextChoices):
        REQUESTED = "requested", "Solicitada"
        APPROVED = "approved", "Aprobada"
        IN_TRANSIT = "in_transit", "En tránsito"
        RECEIVED = "received", "Recibida"
        REJECTED = "rejected", "Rechazada"
        CANCELLED = "cancelled", "Cancelada"
        RETURNED = "returned", "Devuelta al origen"

    number = models.CharField(max_length=20, unique=True, null=True, blank=True)
    origin_section = models.ForeignKey("core.Section", on_delete=models.PROTECT, related_name="transfers_out")
    dest_section = models.ForeignKey("core.Section", on_delete=models.PROTECT, related_name="transfers_in")
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.REQUESTED, db_index=True)
    notes = models.TextField(blank=True)
    resolution_notes = models.TextField(blank=True)
    requested_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT,
                                    related_name="+")
    dispatched_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT,
                                      related_name="+")
    received_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT,
                                    related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    approved_at = models.DateTimeField(null=True, blank=True)
    dispatched_at = models.DateTimeField(null=True, blank=True)
    received_at = models.DateTimeField(null=True, blank=True)
    closed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return self.number or f"Transferencia {self.pk}"


class TransferItem(models.Model):
    transfer = models.ForeignKey(Transfer, on_delete=models.CASCADE, related_name="items")
    product = models.ForeignKey("catalog.Product", on_delete=models.PROTECT)
    lot = models.ForeignKey(Lot, on_delete=models.PROTECT)
    origin_location = models.ForeignKey(Location, on_delete=models.PROTECT, related_name="+")
    dest_location = models.ForeignKey(Location, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    quantity = models.DecimalField(**QTY)

    class Meta:
        constraints = [models.CheckConstraint(condition=models.Q(quantity__gt=0), name="transfer_item_quantity_gt_0")]


class PhysicalInventory(models.Model):
    custom = models.JSONField("campos personalizados", default=dict, blank=True)
    class Status(models.TextChoices):
        IN_PROGRESS = "in_progress", "En conteo"
        PENDING_APPROVAL = "pending_approval", "Pendiente de aprobación"
        APPROVED = "approved", "Aprobado"
        CANCELLED = "cancelled", "Cancelado"

    class Scope(models.TextChoices):
        GENERAL = "general", "Inventario general"
        SECTION = "section", "Sección del laboratorio"
        CATEGORY = "category", "Categoría"
        LOCATION = "location", "Ubicación de almacenamiento"
        EQUIPMENT = "equipment", "Equipo"
        PRODUCT = "product", "Producto"
        LOT = "lot", "Lote"

    number = models.CharField(max_length=20, unique=True, null=True, blank=True)
    # Vacía solo en el inventario general (todas las secciones; exige acceso a todas).
    section = models.ForeignKey("core.Section", null=True, blank=True, on_delete=models.PROTECT,
                                related_name="physical_inventories")
    scope = models.CharField("modalidad", max_length=12, choices=Scope.choices, default=Scope.SECTION)
    location = models.ForeignKey(Location, null=True, blank=True, on_delete=models.PROTECT)
    category = models.ForeignKey("catalog.Category", null=True, blank=True, on_delete=models.PROTECT)
    product = models.ForeignKey("catalog.Product", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    lot = models.ForeignKey("Lot", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    equipment = models.ForeignKey("core.OptionItem", null=True, blank=True, on_delete=models.PROTECT,
                                  related_name="+", verbose_name="equipo")
    blind = models.BooleanField("conteo ciego", default=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.IN_PROGRESS, db_index=True)
    notes = models.TextField(blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT,
                                    related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    submitted_at = models.DateTimeField(null=True, blank=True)
    closed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return self.number or f"Inventario {self.pk}"


class PhysicalInventoryItem(models.Model):
    class Decision(models.TextChoices):
        APPROVED = "approved", "Ajuste aprobado"
        REJECTED = "rejected", "Ajuste rechazado"
        EXCLUDED = "excluded", "No contado (excluido del ajuste)"

    inventory = models.ForeignKey(PhysicalInventory, on_delete=models.CASCADE, related_name="items")
    product = models.ForeignKey("catalog.Product", on_delete=models.PROTECT)
    # Vacío solo para un lote encontrado físicamente que aún no existe en el sistema (se crea al aprobar).
    lot = models.ForeignKey(Lot, null=True, blank=True, on_delete=models.PROTECT)
    location = models.ForeignKey(Location, on_delete=models.PROTECT)
    new_lot_number = models.CharField("lote encontrado (nuevo)", max_length=80, blank=True)
    new_expiry_date = models.DateField("vencimiento del lote encontrado", null=True, blank=True)
    is_unexpected = models.BooleanField("encontrado fuera del stock registrado", default=False)
    counted_at = models.DateTimeField("último conteo", null=True, blank=True)
    notes = models.TextField("observaciones", blank=True)
    # Resultado de la aprobación (1.5.0): teórico al momento del conteo, ajuste generado y decisión.
    theoretical_at_count = models.DecimalField(null=True, blank=True, max_digits=14, decimal_places=3)
    adjustment_quantity = models.DecimalField(null=True, blank=True, max_digits=14, decimal_places=3)
    decision = models.CharField(max_length=10, choices=Decision.choices, blank=True)
    decision_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT,
                                    related_name="+")
    decision_notes = models.TextField(blank=True)
    expected_quantity = models.DecimalField(help_text="Stock teórico al iniciar el conteo.", **QTY)
    counted_quantity = models.DecimalField(null=True, blank=True, **QTY)
    recount_quantity = models.DecimalField("segundo conteo", null=True, blank=True, **QTY)
    counted_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT,
                                   related_name="+")
    recounted_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT,
                                     related_name="+")
    justification = models.TextField(blank=True)

    class Meta:
        ordering = ["location__code", "product__name", "lot__lot_number"]
        constraints = [
            models.UniqueConstraint(fields=["inventory", "lot", "location"], name="uniq_inventory_lot_location"),
            models.CheckConstraint(condition=models.Q(counted_quantity__isnull=True) | models.Q(counted_quantity__gte=0),
                                   name="inventory_item_counted_gte_0"),
            models.CheckConstraint(condition=models.Q(recount_quantity__isnull=True) | models.Q(recount_quantity__gte=0),
                                   name="inventory_item_recount_gte_0"),
        ]

    @property
    def final_quantity(self):
        return self.recount_quantity if self.recount_quantity is not None else self.counted_quantity

    @property
    def lot_label(self):
        return self.lot.lot_number if self.lot_id else self.new_lot_number

    @property
    def difference(self):
        final = self.final_quantity
        return None if final is None else final - self.expected_quantity


class CountScan(models.Model):
    """Lectura del lector durante un inventario físico (1.5.0). Nunca mueve stock y nunca se borra: se marca
    deshecha o eliminada para conservar el historial."""

    class Status(models.TextChoices):
        COUNTED = "counted", "Contabilizado"
        UNDONE = "undone", "Deshecho (último escaneo)"
        DELETED = "deleted", "Eliminado"
        UNRESOLVED = "unresolved", "Sin contabilizar (requiere elegir lote o producto)"
        UNKNOWN = "unknown", "Código no reconocido"

    inventory = models.ForeignKey(PhysicalInventory, on_delete=models.CASCADE, related_name="scans")
    item = models.ForeignKey(PhysicalInventoryItem, null=True, blank=True, on_delete=models.SET_NULL,
                             related_name="scans")
    seq = models.PositiveIntegerField()
    client_id = models.CharField(max_length=64, blank=True)
    raw_code = models.TextField(blank=True)
    product = models.ForeignKey("catalog.Product", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    lot_number = models.CharField(max_length=80, blank=True)
    expiry_date = models.DateField(null=True, blank=True)
    serial_number = models.CharField(max_length=80, blank=True)
    quantity = models.DecimalField(default=1, **QTY)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.COUNTED, db_index=True)
    message = models.CharField(max_length=300, blank=True)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    scanned_at = models.DateTimeField(auto_now_add=True)
    changed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT,
                                   related_name="+")
    changed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-seq"]
        constraints = [
            models.UniqueConstraint(fields=["inventory", "seq"], name="uniq_count_scan_seq"),
            models.UniqueConstraint(fields=["inventory", "client_id"], condition=~models.Q(client_id=""),
                                    name="uniq_count_scan_client_id"),
        ]


class OpenedReagent(models.Model):
    """Unidad abierta (frasco, kit) que se consume parcialmente."""

    class Status(models.TextChoices):
        IN_USE = "in_use", "En uso"
        FINISHED = "finished", "Terminado"
        DISCARDED = "discarded", "Descartado"

    code = models.CharField(max_length=20, unique=True, null=True, blank=True)
    product = models.ForeignKey("catalog.Product", on_delete=models.PROTECT, related_name="opened_reagents")
    lot = models.ForeignKey(Lot, on_delete=models.PROTECT, related_name="opened_reagents")
    section = models.ForeignKey("core.Section", on_delete=models.PROTECT, related_name="opened_reagents")
    location = models.ForeignKey(Location, on_delete=models.PROTECT, related_name="opened_reagents")
    movement = models.OneToOneField(StockMovement, on_delete=models.PROTECT, related_name="opened_reagent")
    opened_at = models.DateField(default=datetime.date.today)
    reconstituted_at = models.DateField(null=True, blank=True)
    amount_unit = models.CharField("unidad de la cantidad", max_length=40)
    initial_amount = models.DecimalField(**QTY)
    remaining_amount = models.DecimalField(**QTY)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.IN_USE, db_index=True)
    opened_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    closed_at = models.DateTimeField(null=True, blank=True)
    closed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT,
                                  related_name="+")
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ["status", "opened_at"]
        constraints = [
            models.CheckConstraint(condition=models.Q(remaining_amount__gte=0), name="opened_remaining_gte_0"),
            models.CheckConstraint(condition=models.Q(remaining_amount__lte=models.F("initial_amount")),
                                   name="opened_remaining_lte_initial"),
            models.CheckConstraint(condition=models.Q(initial_amount__gt=0), name="opened_initial_gt_0"),
        ]

    def __str__(self):
        return f"{self.code} · {self.product.name}"

    @property
    def effective_expiry(self):
        dates = [self.lot.effective_expiry]
        p = self.product
        if p.stability_after_opening_days is not None:
            dates.append(self.opened_at + datetime.timedelta(days=p.stability_after_opening_days))
        if self.reconstituted_at and p.stability_after_reconstitution_days is not None:
            dates.append(self.reconstituted_at + datetime.timedelta(days=p.stability_after_reconstitution_days))
        dates = [d for d in dates if d]
        return min(dates) if dates else None

    @property
    def is_expired(self):
        exp = self.effective_expiry
        return exp is not None and exp < timezone.localdate()

    @property
    def days_to_expiry(self):
        exp = self.effective_expiry
        return None if exp is None else (exp - timezone.localdate()).days


class OpenedReagentUsage(models.Model):
    opened_reagent = models.ForeignKey(OpenedReagent, on_delete=models.PROTECT, related_name="usages")
    amount = models.DecimalField(**QTY)
    remaining_after = models.DecimalField(**QTY)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        constraints = [models.CheckConstraint(condition=models.Q(amount__gt=0), name="opened_usage_amount_gt_0")]


class EvaluationForm(models.Model):
    """Formulario de evaluación configurable por tipo de reactivo (producto o categoría).

    `criteria`: lista de criterios [{"key", "label", "type": number|text|bool|choice, "required",
    "unit", "min", "max", "options", "accept"}]. Los criterios numéricos con min/max, los de sí/no
    (se espera «sí») y los de opción con `accept` se evalúan automáticamente."""

    name = models.CharField("nombre", max_length=150)
    product = models.ForeignKey("catalog.Product", null=True, blank=True, on_delete=models.CASCADE,
                                related_name="evaluation_forms")
    category = models.ForeignKey("catalog.Category", null=True, blank=True, on_delete=models.CASCADE,
                                 related_name="evaluation_forms")
    methodology = models.CharField("metodología sugerida", max_length=200, blank=True)
    acceptance_criteria = models.TextField("criterios de aceptación (texto)", blank=True)
    criteria = models.JSONField("criterios", default=list)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name

    @classmethod
    def for_product(cls, product):
        """Formulario aplicable: el del producto, el de su categoría (o superiores) o el general."""
        forms = cls.objects.filter(is_active=True)
        found = forms.filter(product=product).first()
        cat = product.category
        seen = set()
        while found is None and cat is not None and cat.pk not in seen:
            seen.add(cat.pk)
            found = forms.filter(category=cat, product__isnull=True).first()
            cat = cat.parent
        return found or forms.filter(product__isnull=True, category__isnull=True).first()


class QualityEvaluation(models.Model):
    """Evaluación de un lote nuevo previa a su liberación."""
    custom = models.JSONField("campos personalizados", default=dict, blank=True)

    class Status(models.TextChoices):
        DRAFT = "draft", "En evaluación"
        PENDING_REVIEW = "pending_review", "Pendiente de revisión"
        APPROVED = "approved", "Aprobada: lote liberado"
        REJECTED = "rejected", "Rechazada: lote rechazado"

    number = models.CharField(max_length=20, unique=True, null=True, blank=True)
    lot = models.ForeignKey(Lot, on_delete=models.PROTECT, related_name="evaluations")
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.DRAFT, db_index=True)
    evaluated_at = models.DateField(default=datetime.date.today)
    evaluator = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    methodology = models.CharField(max_length=200, blank=True)
    reference_lot = models.ForeignKey(Lot, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    expected_results = models.TextField(blank=True)
    obtained_results = models.TextField(blank=True)
    acceptance_criteria = models.TextField(blank=True)
    conclusion = models.TextField(blank=True)
    notes = models.TextField(blank=True)
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT,
                                    related_name="+")
    reviewed_at = models.DateTimeField(null=True, blank=True)
    review_notes = models.TextField(blank=True)
    form = models.ForeignKey(EvaluationForm, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    criteria = models.JSONField("criterios (copia del formulario al iniciar)", default=list, blank=True)
    answers = models.JSONField("respuestas", default=dict, blank=True)
    auto_result = models.CharField("resultado automático", max_length=10, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            # Un lote no puede tener dos evaluaciones abiertas a la vez.
            models.UniqueConstraint(fields=["lot"], condition=models.Q(status__in=["draft", "pending_review"]),
                                    name="uniq_open_evaluation_per_lot"),
        ]

    def __str__(self):
        return self.number or f"Evaluación {self.pk}"


class CountSchedule(models.Model):
    """Conteo cíclico programado: crea automáticamente un inventario físico cada `interval_days` días."""

    name = models.CharField("nombre", max_length=150)
    section = models.ForeignKey("core.Section", on_delete=models.PROTECT, related_name="count_schedules")
    location = models.ForeignKey(Location, null=True, blank=True, on_delete=models.PROTECT)
    category = models.ForeignKey("catalog.Category", null=True, blank=True, on_delete=models.PROTECT)
    blind = models.BooleanField("conteo ciego", default=True)
    interval_days = models.PositiveIntegerField("cada (días)", default=30)
    next_date = models.DateField("próximo conteo")
    is_active = models.BooleanField(default=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    last_inventory = models.ForeignKey(PhysicalInventory, null=True, blank=True, on_delete=models.SET_NULL,
                                       related_name="+")

    class Meta:
        ordering = ["next_date", "name"]
        constraints = [models.CheckConstraint(condition=models.Q(interval_days__gte=1), name="count_schedule_interval_gte_1")]

    def __str__(self):
        return self.name


class LabelTemplate(models.Model):
    """Plantilla de etiqueta editable: tamaño, códigos y datos impresos."""

    class Kind(models.TextChoices):
        LOT = "lot", "Lote"
        LOCATION = "location", "Ubicación"

    LOT_FIELDS = [("lot_number", "Lote"), ("expiry", "Vencimiento"), ("catalog_number", "Referencia"),
                  ("internal_code", "Código interno del producto"), ("manufacturer", "Marca"),
                  ("received", "Fecha de recepción"), ("opened", "Fecha de apertura"),
                  ("quality", "Estado de calidad"), ("storage", "Condición de almacenamiento"),
                  ("supplier", "Proveedor"), ("regulatory", "Clasificación regulatoria")]
    LOCATION_FIELDS = [("section", "Sección"), ("type", "Tipo"), ("temperature", "Rango de temperatura"),
                       ("parent", "Ubicación superior")]

    name = models.CharField("nombre", max_length=100)
    kind = models.CharField("tipo", max_length=10, choices=Kind.choices, default=Kind.LOT)
    width_mm = models.DecimalField("ancho (mm)", max_digits=5, decimal_places=1, default=50)
    height_mm = models.DecimalField("alto (mm)", max_digits=5, decimal_places=1, default=25)
    sheet = models.BooleanField("hoja A4", default=False)
    show_qr = models.BooleanField("código QR", default=True)
    show_barcode = models.BooleanField("código de barras lineal", default=True)
    fields = models.JSONField("datos impresos", default=list)
    font_size = models.DecimalField("tamaño de letra (pt)", max_digits=4, decimal_places=1, null=True, blank=True,
                                    help_text="Vacío: se ajusta al alto de la etiqueta.")
    header = models.CharField("texto superior", max_length=60, blank=True,
                              help_text="Opcional, p. ej. el nombre del laboratorio.")
    is_default = models.BooleanField("predeterminada", default=False)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["kind", "name"]

    def __str__(self):
        return self.name


class SupplyPolicy(models.Model):
    """Un destino físico por producto. En equipos compartidos se eligen compartimentos distintos."""
    product = models.ForeignKey("catalog.Product", on_delete=models.PROTECT, related_name="supply_policies")
    section = models.ForeignKey("core.Section", on_delete=models.PROTECT)
    source = models.ForeignKey(Location, on_delete=models.PROTECT, related_name="supply_sources")
    destination = models.ForeignKey(Location, on_delete=models.PROTECT, related_name="supply_destinations")
    minimum = models.DecimalField(**QTY)
    target = models.DecimalField(**QTY)
    automatic = models.BooleanField(default=True)
    enabled = models.BooleanField(default=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["product", "destination"], name="supply_one_destination"),
            models.CheckConstraint(condition=models.Q(minimum__gt=0, target__gte=models.F("minimum")),
                                   name="supply_valid_limits"),
        ]


class SupplyOrder(models.Model):
    """Una línea por necesidad. La bandeja agrupa por bodega y sección."""
    policy = models.ForeignKey(SupplyPolicy, on_delete=models.PROTECT, related_name="orders")
    state = models.CharField(max_length=12, default="open", choices=[("open", "Abierta"), ("done", "Completada"),
                                                                    ("cancelled", "Cancelada")])
    requested = models.DecimalField(**QTY)
    received = models.DecimalField(default=0, **QTY)
    manual = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    closed_at = models.DateTimeField(null=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["policy"], condition=models.Q(state="open"), name="supply_single_open"),
            models.CheckConstraint(condition=models.Q(received__gte=0, requested__gte=models.F("received")),
                                   name="supply_valid_received"),
        ]

    def __str__(self):
        return f"REP-{self.pk:06d}"


class SupplyParcel(models.Model):
    """Cada preparación compromete un lote. El despacho descuenta una sola vez."""
    order = models.ForeignKey(SupplyOrder, on_delete=models.PROTECT, related_name="parcels")
    balance = models.ForeignKey(StockBalance, on_delete=models.PROTECT, related_name="parcels")
    quantity = models.DecimalField(**QTY)
    remaining = models.DecimalField(**QTY)
    state = models.CharField(max_length=10, default="held", choices=[
        ("held", "Preparado"), ("sent", "En tránsito"), ("closed", "Cerrado"), ("released", "Liberado")])
    sent_at = models.DateTimeField(null=True)

    class Meta:
        constraints = [models.CheckConstraint(condition=models.Q(quantity__gt=0, remaining__gte=0,
                                   remaining__lte=models.F("quantity")), name="supply_valid_parcel")]


class SupplyEvent(ImmutableModel):
    order = models.ForeignKey(SupplyOrder, on_delete=models.PROTECT, related_name="events")
    parcel = models.ForeignKey(SupplyParcel, null=True, on_delete=models.PROTECT, related_name="events")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT)
    action = models.CharField(max_length=24)
    quantity = models.DecimalField(default=0, **QTY)
    notes = models.CharField(max_length=500, blank=True)
    movement = models.OneToOneField(StockMovement, null=True, on_delete=models.PROTECT, related_name="supply_event")
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    key = models.UUIDField(null=True, unique=True)


class SupplyPlan(models.Model):
    product = models.OneToOneField("catalog.Product", on_delete=models.PROTECT, related_name="supply_plan")
    mode = models.CharField(max_length=12, default="manual", choices=[
        ("manual", "Manual"), ("suggest", "Sugerencias"), ("auto", "Automático")])
    margin = models.PositiveSmallIntegerField(default=5)
    history = models.PositiveSmallIntegerField(default=90)
    min_days = models.PositiveSmallIntegerField(default=30)
    min_events = models.PositiveSmallIntegerField(default=5)
    release_days = models.PositiveSmallIntegerField(default=0)
    lead_source = models.CharField(max_length=12, default="supplier", choices=[
        ("supplier", "Ficha del proveedor"), ("mean", "Promedio histórico"), ("max", "Mayor plazo observado")])
    accepted_min = models.DecimalField(null=True, **QTY)
    accepted_critical = models.DecimalField(null=True, **QTY)


class SupplyRun(models.Model):
    """Un corte por calendario local. Se crea dentro de la transacción que genera el resumen."""
    key = models.CharField(max_length=90, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)
