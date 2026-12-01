from django.conf import settings
from django.db import models

CURRENCIES = [("CLP", "Peso chileno"), ("USD", "Dólar estadounidense"), ("EUR", "Euro")]


class Category(models.Model):
    name = models.CharField(max_length=120)
    parent = models.ForeignKey("self", null=True, blank=True, on_delete=models.PROTECT, related_name="children")
    expiry_alert_days = models.PositiveIntegerField("anticipación de alerta de vencimiento (días)", null=True, blank=True,
                                                    help_text="Vacío: hereda de la categoría superior o de la configuración.")
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]
        constraints = [models.UniqueConstraint(fields=["parent", "name"], name="uniq_category_name_per_parent")]

    def __str__(self):
        return f"{self.parent.name} / {self.name}" if self.parent_id else self.name


class UnitOfMeasure(models.Model):
    code = models.CharField(max_length=20, unique=True)
    name = models.CharField(max_length=60)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class Supplier(models.Model):
    legal_name = models.CharField("razón social", max_length=200)
    trade_name = models.CharField("nombre comercial", max_length=200, blank=True)
    tax_id = models.CharField("RUT", max_length=20, blank=True)
    address = models.CharField(max_length=255, blank=True)
    country = models.CharField(max_length=80, blank=True, default="Chile")
    contact_name = models.CharField(max_length=150, blank=True)
    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=40, blank=True)
    website = models.URLField(blank=True)
    commercial_terms = models.TextField(blank=True)
    lead_time_days = models.PositiveIntegerField("tiempo habitual de entrega (días)", null=True, blank=True)
    is_active = models.BooleanField(default=True)
    custom = models.JSONField("campos personalizados", default=dict, blank=True)

    class Meta:
        ordering = ["legal_name"]
        constraints = [
            models.UniqueConstraint(fields=["tax_id"], condition=~models.Q(tax_id=""), name="uniq_supplier_tax_id")
        ]

    def __str__(self):
        return self.trade_name or self.legal_name


class Product(models.Model):
    """Producto del catálogo maestro. Las existencias físicas viven en Lot / StockBalance."""
    custom = models.JSONField("campos personalizados", default=dict, blank=True)

    class Criticality(models.TextChoices):
        LOW = "low", "Baja"
        MEDIUM = "medium", "Media"
        HIGH = "high", "Alta"
        CRITICAL = "critical", "Crítica"

    class Regulatory(models.TextChoices):
        IVD = "IVD", "IVD"
        RUO = "RUO", "RUO"
        NA = "NA", "No aplica"

    internal_code = models.CharField("identificador interno", max_length=40, unique=True)
    name = models.CharField(max_length=200)
    trade_name = models.CharField(max_length=200, blank=True)
    description = models.TextField(blank=True)
    manufacturer = models.CharField(max_length=150, blank=True)
    brand = models.CharField(max_length=150, blank=True)
    catalog_number = models.CharField("referencia / n.º de catálogo", max_length=80, blank=True, db_index=True)
    manufacturer_barcode = models.CharField(max_length=80, blank=True, db_index=True)
    internal_barcode = models.CharField(max_length=80, null=True, blank=True, unique=True)
    category = models.ForeignKey(Category, null=True, blank=True, on_delete=models.PROTECT, related_name="products")
    sections = models.ManyToManyField("core.Section", blank=True, related_name="products",
                                      help_text="Secciones autorizadas. Vacío = todas.")
    suppliers = models.ManyToManyField(Supplier, through="ProductSupplier", blank=True, related_name="products")
    unit = models.ForeignKey(UnitOfMeasure, on_delete=models.PROTECT, related_name="products")
    presentation = models.CharField("presentación comercial", max_length=150, blank=True)
    units_per_package = models.PositiveIntegerField(null=True, blank=True)
    tests_per_kit = models.PositiveIntegerField("determinaciones por kit", null=True, blank=True)
    min_stock = models.DecimalField(max_digits=14, decimal_places=3, default=0)
    max_stock = models.DecimalField(max_digits=14, decimal_places=3, null=True, blank=True)
    reorder_point = models.DecimalField(max_digits=14, decimal_places=3, null=True, blank=True)
    lead_time_days = models.PositiveIntegerField(null=True, blank=True)
    storage_conditions = models.CharField(max_length=200, blank=True)
    temp_min = models.DecimalField(max_digits=6, decimal_places=1, null=True, blank=True)
    temp_max = models.DecimalField(max_digits=6, decimal_places=1, null=True, blank=True)
    stability_after_opening_days = models.PositiveIntegerField(null=True, blank=True)
    stability_after_reconstitution_days = models.PositiveIntegerField(null=True, blank=True)
    reference_price = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    currency = models.CharField(max_length=3, choices=CURRENCIES, default="CLP")
    compatible_equipment = models.CharField("equipos o metodologías compatibles", max_length=255, blank=True)
    criticality = models.CharField(max_length=10, choices=Criticality.choices, default=Criticality.MEDIUM)
    regulatory_class = models.CharField(max_length=3, choices=Regulatory.choices, default=Regulatory.NA)
    has_expiry = models.BooleanField("controla vencimiento", default=True)
    expiry_alert_days = models.PositiveIntegerField("anticipación de alerta de vencimiento (días)", null=True, blank=True,
                                                    help_text="Vacío: usa la de la categoría, la sección o la configuración.")
    requires_quarantine = models.BooleanField("ingresa en cuarentena hasta su liberación", default=False)
    notes = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]
        constraints = [
            models.CheckConstraint(condition=models.Q(min_stock__gte=0), name="product_min_stock_gte_0"),
            models.CheckConstraint(
                condition=models.Q(temp_min__isnull=True) | models.Q(temp_max__isnull=True)
                | models.Q(temp_min__lte=models.F("temp_max")), name="product_temp_range_valid"),
        ]

    def __str__(self):
        return f"{self.internal_code} · {self.name}"


class ProductSupplier(models.Model):
    product = models.ForeignKey(Product, on_delete=models.CASCADE)
    supplier = models.ForeignKey(Supplier, on_delete=models.PROTECT)
    supplier_code = models.CharField(max_length=80, blank=True)
    is_preferred = models.BooleanField(default=False)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["product", "supplier"], name="uniq_product_supplier")]


class ProductUnit(models.Model):
    """Unidad alternativa de un producto: 1 `unit` equivale a `factor` unidades base del producto
    (p. ej. 1 caja = 10 kits). Permite registrar ingresos y consumos en esa unidad."""

    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="conversions")
    unit = models.ForeignKey(UnitOfMeasure, on_delete=models.PROTECT, related_name="+")
    factor = models.DecimalField(max_digits=14, decimal_places=4)

    class Meta:
        ordering = ["factor"]
        constraints = [
            models.UniqueConstraint(fields=["product", "unit"], name="uniq_product_unit"),
            models.CheckConstraint(condition=models.Q(factor__gt=0), name="product_unit_factor_gt_0"),
        ]

    def __str__(self):
        return f"1 {self.unit.name} = {self.factor.normalize():f} {self.product.unit.name}"


def to_base_quantity(product, unit, quantity):
    """Convierte `quantity` expresada en `unit` a la unidad base del producto. Devuelve (cantidad, factor)."""
    from decimal import Decimal

    from apps.core.exceptions import BusinessError

    if unit is None or unit.pk == product.unit_id:
        return Decimal(quantity), Decimal(1)
    conv = ProductUnit.objects.filter(product=product, unit=unit).first()
    if conv is None:
        raise BusinessError(f"{product.name} no tiene definida la unidad «{unit.name}».")
    return (Decimal(quantity) * conv.factor).quantize(Decimal("0.001")), conv.factor


class ExchangeRate(models.Model):
    """Tipo de cambio: 1 unidad de `currency` = `rate` unidades de la moneda principal, desde `valid_from`."""

    currency = models.CharField(max_length=3, choices=CURRENCIES)
    rate = models.DecimalField(max_digits=16, decimal_places=6)
    valid_from = models.DateField("vigente desde")
    notes = models.CharField("fuente u observaciones", max_length=200, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["currency", "-valid_from"]
        constraints = [
            models.UniqueConstraint(fields=["currency", "valid_from"], name="uniq_rate_per_day"),
            models.CheckConstraint(condition=models.Q(rate__gt=0), name="exchange_rate_gt_0"),
        ]

    def __str__(self):
        return f"{self.currency} {self.rate.normalize():f} ({self.valid_from:%d-%m-%Y})"


class Rates:
    """Conversión a la moneda principal con el tipo de cambio vigente a una fecha (por defecto, hoy)."""

    def __init__(self):
        from apps.core.models import SystemSetting

        self.main = SystemSetting.get("main_currency") or "CLP"
        self.rates = {}
        for r in ExchangeRate.objects.order_by("valid_from"):
            self.rates.setdefault(r.currency, []).append((r.valid_from, r.rate))

    def rate(self, currency, on=None):
        import datetime

        if not currency or currency == self.main:
            return 1
        on = on or datetime.date.today()
        found = None
        for valid_from, rate in self.rates.get(currency, []):
            if valid_from <= on:
                found = rate
        return found

    def to_main(self, amount, currency, on=None):
        if amount is None:
            return None
        rate = self.rate(currency, on)
        return None if rate is None else amount * rate
