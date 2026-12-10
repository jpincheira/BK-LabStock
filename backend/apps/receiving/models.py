"""Recepción por escaneo: códigos múltiples por producto, reglas de formatos propietarios, borradores de
recepción con su historial de escaneos y bitácora de correcciones.

Ninguna tabla de esta aplicación modifica existencias: el stock solo cambia al confirmar el borrador, a
través de `apps.inventory.services.register_receipt`.
"""
import datetime
import uuid

from django.conf import settings
from django.db import models

QTY = {"max_digits": 14, "decimal_places": 3}


class ProductCode(models.Model):
    """Código de barras asociado a un producto. Un mismo código activo no puede pertenecer a dos productos."""

    class Kind(models.TextChoices):
        GTIN = "gtin", "GTIN principal"
        GTIN_ALT = "gtin_alt", "GTIN alternativo"
        MANUFACTURER = "manufacturer", "Código del fabricante"
        INTERNAL = "internal", "Código interno"
        REFERENCE = "reference", "Referencia comercial"
        LEGACY = "legacy", "Presentación anterior"
        SUPPLIER = "supplier", "Código de proveedor"
        PROPRIETARY = "proprietary", "Código propietario"

    class Packaging(models.TextChoices):
        UNIT = "unit", "Unidad"
        BOX = "box", "Caja"
        KIT = "kit", "Kit"
        PACK = "pack", "Pack"
        OTHER = "other", "Otra presentación"

    GTIN_KINDS = (Kind.GTIN, Kind.GTIN_ALT, Kind.LEGACY)

    product = models.ForeignKey("catalog.Product", on_delete=models.CASCADE, related_name="barcodes")
    code = models.CharField("código", max_length=120)
    normalized = models.CharField(max_length=120, db_index=True, editable=False,
                                  help_text="GTIN-14 para los GTIN; para los demás, el código sin espacios.")
    kind = models.CharField("tipo", max_length=20, choices=Kind.choices, default=Kind.GTIN_ALT)
    packaging = models.CharField("presentación", max_length=10, choices=Packaging.choices, default=Packaging.UNIT)
    packaging_label = models.CharField("descripción de la presentación", max_length=80, blank=True)
    unit = models.ForeignKey("catalog.UnitOfMeasure", null=True, blank=True, on_delete=models.PROTECT, related_name="+",
                             help_text="Unidad alternativa del producto que representa cada escaneo. Vacío: unidad "
                                       "base. Solo se aceptan unidades con conversión configurada en el producto.")
    supplier = models.ForeignKey("catalog.Supplier", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    is_active = models.BooleanField(default=True)
    notes = models.CharField(max_length=255, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["product_id", "kind", "id"]
        constraints = [
            models.UniqueConstraint(fields=["normalized"], condition=models.Q(is_active=True),
                                    name="uniq_active_product_code"),
            models.UniqueConstraint(fields=["product"], condition=models.Q(is_active=True, kind="gtin"),
                                    name="uniq_primary_gtin_per_product"),
        ]

    def __str__(self):
        return f"{self.code} ({self.get_kind_display()})"

    @staticmethod
    def normalize(code, kind=None):
        from .barcode import gtin

        code = (code or "").strip()
        g = gtin.normalize(code)
        if g and (kind is None or kind in ProductCode.GTIN_KINDS or kind == "manufacturer"):
            return g
        return code.upper()

    def save(self, *args, **kwargs):
        self.normalized = self.normalize(self.code, self.kind)
        super().save(*args, **kwargs)


class BarcodeFormatRule(models.Model):
    """Regla para interpretar códigos propietarios. Se versiona: cada cambio guarda una copia."""

    class Mode(models.TextChoices):
        POSITIONS = "positions", "Posiciones fijas"
        SEPARATOR = "separator", "Campos separados por un carácter"
        REGEX = "regex", "Expresión regular con grupos"

    manufacturer = models.CharField("fabricante", max_length=150)
    name = models.CharField("nombre del formato", max_length=150)
    description = models.TextField(blank=True)
    mode = models.CharField(max_length=10, choices=Mode.choices, default=Mode.POSITIONS)
    prefix = models.CharField("prefijo", max_length=40, blank=True)
    suffix = models.CharField("sufijo", max_length=40, blank=True)
    min_length = models.PositiveIntegerField("longitud mínima", null=True, blank=True)
    max_length = models.PositiveIntegerField("longitud máxima", null=True, blank=True)
    separator = models.CharField("separador", max_length=5, blank=True)
    regex = models.CharField("expresión regular", max_length=500, blank=True)
    date_format = models.CharField("formato de fechas", max_length=20, default="YYMMDD")
    gtin_start = models.PositiveIntegerField(null=True, blank=True)
    gtin_end = models.PositiveIntegerField(null=True, blank=True)
    ref_start = models.PositiveIntegerField(null=True, blank=True)
    ref_end = models.PositiveIntegerField(null=True, blank=True)
    lot_start = models.PositiveIntegerField(null=True, blank=True)
    lot_end = models.PositiveIntegerField(null=True, blank=True)
    expiry_start = models.PositiveIntegerField(null=True, blank=True)
    expiry_end = models.PositiveIntegerField(null=True, blank=True)
    mfg_start = models.PositiveIntegerField(null=True, blank=True)
    mfg_end = models.PositiveIntegerField(null=True, blank=True)
    serial_start = models.PositiveIntegerField(null=True, blank=True)
    serial_end = models.PositiveIntegerField(null=True, blank=True)
    priority = models.PositiveIntegerField("prioridad", default=100, help_text="Menor número = se prueba antes.")
    before_gs1 = models.BooleanField("aplicar antes que GS1", default=False,
                                     help_text="Para fabricantes cuyos códigos parecen GS1 pero no lo son.")
    samples = models.JSONField("códigos de ejemplo", default=list, blank=True)
    is_active = models.BooleanField(default=True)
    version = models.PositiveIntegerField(default=1)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    CONFIG_FIELDS = ["manufacturer", "name", "mode", "prefix", "suffix", "min_length", "max_length", "separator",
                     "regex", "date_format", "gtin_start", "gtin_end", "ref_start", "ref_end", "lot_start", "lot_end",
                     "expiry_start", "expiry_end", "mfg_start", "mfg_end", "serial_start", "serial_end", "priority",
                     "before_gs1", "samples", "is_active"]

    class Meta:
        ordering = ["priority", "id"]

    def __str__(self):
        return f"{self.manufacturer} · {self.name}"

    def as_dict(self):
        d = {f: getattr(self, f) for f in self.CONFIG_FIELDS}
        d.update(id=self.pk, version=self.version)
        return d


class BarcodeFormatRuleVersion(models.Model):
    rule = models.ForeignKey(BarcodeFormatRule, on_delete=models.CASCADE, related_name="versions")
    version = models.PositiveIntegerField()
    data = models.JSONField()
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-version"]
        constraints = [models.UniqueConstraint(fields=["rule", "version"], name="uniq_rule_version")]


class BarcodeInterpretation(models.Model):
    """Interpretación confirmada por una persona para un código sin separadores que admitía varias lecturas.
    Las lecturas idénticas posteriores la reutilizan (siempre se informa quién la confirmó)."""

    normalized = models.CharField(max_length=255, unique=True)
    data = models.JSONField()
    confirmed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    confirmed_at = models.DateTimeField(auto_now=True)
    is_active = models.BooleanField(default=True)


class ReceptionDraft(models.Model):
    class Status(models.TextChoices):
        OPEN = "open", "En curso"
        CONFIRMED = "confirmed", "Confirmada"
        DISCARDED = "discarded", "Descartada"

    uid = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    number = models.CharField(max_length=20, unique=True, null=True, blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.OPEN, db_index=True)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="reception_drafts",
                             verbose_name="responsable")
    section = models.ForeignKey("core.Section", null=True, blank=True, on_delete=models.PROTECT, related_name="+",
                                verbose_name="sección de destino predeterminada")
    default_location = models.ForeignKey("inventory.Location", null=True, blank=True, on_delete=models.PROTECT,
                                         related_name="+")
    supplier = models.ForeignKey("catalog.Supplier", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    reason = models.ForeignKey("core.OptionItem", null=True, blank=True, on_delete=models.PROTECT, related_name="+",
                               verbose_name="motivo de ingreso")
    purchase_order = models.ForeignKey("purchasing.PurchaseOrder", null=True, blank=True, on_delete=models.PROTECT,
                                       related_name="+")
    purchase_order_number = models.CharField(max_length=60, blank=True)
    document_number = models.CharField(max_length=60, blank=True)
    received_at = models.DateField(default=datetime.date.today)
    transport_conditions = models.CharField(max_length=200, blank=True)
    reception_temperature = models.DecimalField(max_digits=6, decimal_places=1, null=True, blank=True)
    packaging_ok = models.BooleanField(default=True)
    discrepancies = models.TextField(blank=True)
    notes = models.TextField(blank=True)
    over_receipt_justification = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    confirmed_at = models.DateTimeField(null=True, blank=True)
    confirmed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT,
                                     related_name="+")
    confirm_key = models.CharField(max_length=80, null=True, blank=True, unique=True)
    receipts = models.ManyToManyField("inventory.Receipt", blank=True, related_name="reception_drafts")
    warnings = models.JSONField(default=list, blank=True)

    class Meta:
        ordering = ["-updated_at"]

    def __str__(self):
        return self.number or f"Recepción {self.pk}"


class ReceptionLine(models.Model):
    """Fila de la tabla de productos recibidos: agrupa escaneos con los mismos atributos del lote."""

    class State(models.TextChoices):
        OK = "ok", "Correcto"
        WARNING = "warning", "Correcto con advertencias"
        REVIEW = "review", "Pendiente de revisión"
        UNKNOWN_PRODUCT = "unknown_product", "Producto no reconocido"
        UNKNOWN_CODE = "unknown_code", "Código no reconocido"
        ERROR = "error", "Error de validación"

    BLOCKING = (State.REVIEW, State.UNKNOWN_PRODUCT, State.UNKNOWN_CODE, State.ERROR)

    draft = models.ForeignKey(ReceptionDraft, on_delete=models.CASCADE, related_name="lines")
    line_no = models.PositiveIntegerField()
    source = models.CharField(max_length=10, default="scan", choices=[("scan", "Escaneo"), ("manual", "Manual")])
    product = models.ForeignKey("catalog.Product", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    product_code = models.ForeignKey(ProductCode, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    match_method = models.CharField(max_length=30, blank=True)
    unit = models.ForeignKey("catalog.UnitOfMeasure", null=True, blank=True, on_delete=models.PROTECT, related_name="+",
                             help_text="Presentación contada (unidad alternativa). Vacío: unidad base.")
    gtin = models.CharField(max_length=14, blank=True)
    reference = models.CharField(max_length=80, blank=True)
    lot_number = models.CharField(max_length=80, blank=True)
    expiry_date = models.DateField(null=True, blank=True)
    manufacture_date = models.DateField(null=True, blank=True)
    serial_number = models.CharField(max_length=80, blank=True)
    extra = models.JSONField(default=list, blank=True)
    quantity = models.DecimalField(default=0, **QTY)
    location = models.ForeignKey("inventory.Location", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    unit_price = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    observations = models.TextField(blank=True)
    raw_code = models.TextField(blank=True)
    interpretation = models.JSONField(default=dict, blank=True)
    candidate_index = models.IntegerField(null=True, blank=True,
                                          help_text="Interpretación elegida cuando el código era ambiguo.")
    reviewed = models.BooleanField(default=False)
    pending_identification = models.BooleanField(default=False)
    serial_authorized_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT,
                                             related_name="+", help_text="Autorizó contar un número de serie repetido.")
    # Excepción autorizada (1.5.0): producto que no está en la orden de compra seleccionada. Se ingresa en una
    # recepción aparte, sin asociarlo a la orden, y queda registro de quién lo autorizó y por qué.
    exception_kind = models.CharField(max_length=20, blank=True, choices=[("not_in_order", "Producto fuera de la orden")])
    exception_reason = models.TextField("justificación de la excepción", blank=True)
    exception_authorized_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                                                on_delete=models.PROTECT, related_name="+")
    exception_authorized_at = models.DateTimeField(null=True, blank=True)
    state = models.CharField(max_length=20, choices=State.choices, default=State.OK)
    messages = models.JSONField(default=list, blank=True)
    group_key = models.CharField(max_length=255, blank=True, db_index=True)
    receipt_item = models.OneToOneField("inventory.ReceiptItem", null=True, blank=True, on_delete=models.PROTECT,
                                        related_name="reception_line")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["line_no"]
        constraints = [models.UniqueConstraint(fields=["draft", "line_no"], name="uniq_reception_line_no")]


class ScanEvent(models.Model):
    """Cada lectura individual, aunque se agrupe en una fila. Nunca se borra: se marca revertida o eliminada."""

    class Status(models.TextChoices):
        COUNTED = "counted", "Contabilizado"
        UNDONE = "undone", "Deshecho (último escaneo)"
        DELETED = "deleted", "Eliminado"
        IGNORED = "ignored", "Ignorado (lectura doble del lector)"
        BLOCKED = "blocked", "No contabilizado (número de serie repetido)"
        CANCELLED = "cancelled", "Lectura cancelada"

    draft = models.ForeignKey(ReceptionDraft, on_delete=models.CASCADE, related_name="scans")
    line = models.ForeignKey(ReceptionLine, null=True, blank=True, on_delete=models.SET_NULL, related_name="scans")
    seq = models.PositiveIntegerField()
    client_id = models.CharField(max_length=64, blank=True)
    raw_code = models.TextField()
    normalized = models.TextField(blank=True)
    symbology = models.CharField(max_length=40, blank=True)
    content = models.CharField(max_length=20, blank=True)
    rule = models.ForeignKey(BarcodeFormatRule, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    rule_version = models.PositiveIntegerField(null=True, blank=True)
    gtin = models.CharField(max_length=14, blank=True)
    product = models.ForeignKey("catalog.Product", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    interpretation = models.JSONField(default=dict)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.COUNTED, db_index=True)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    scanned_at = models.DateTimeField(auto_now_add=True)
    changed_at = models.DateTimeField(null=True, blank=True)
    changed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT,
                                   related_name="+")
    authorized_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT,
                                      related_name="+")
    justification = models.TextField(blank=True)

    class Meta:
        ordering = ["seq"]
        constraints = [
            models.UniqueConstraint(fields=["draft", "seq"], name="uniq_scan_seq"),
            models.UniqueConstraint(fields=["draft", "client_id"], condition=~models.Q(client_id=""),
                                    name="uniq_scan_client_id"),
        ]


class ReceptionLog(models.Model):
    """Bitácora de la recepción: escaneos, correcciones (valor original y corregido), eliminaciones y confirmación."""

    draft = models.ForeignKey(ReceptionDraft, on_delete=models.CASCADE, related_name="log")
    line = models.ForeignKey(ReceptionLine, null=True, blank=True, on_delete=models.SET_NULL, related_name="log")
    line_no = models.PositiveIntegerField(null=True, blank=True)
    scan = models.ForeignKey(ScanEvent, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    action = models.CharField(max_length=30)
    changes = models.JSONField(default=dict, blank=True)
    detail = models.TextField(blank=True)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]
