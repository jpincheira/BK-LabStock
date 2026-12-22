import re
import unicodedata

from django.conf import settings
from django.db import models

CURRENCIES = [("CLP", "Peso chileno"), ("USD", "Dólar estadounidense"), ("EUR", "Euro")]


def normalize_name(value):
    """Clave para detectar duplicados: sin tildes, sin mayúsculas y con los espacios colapsados."""
    value = unicodedata.normalize("NFKD", value or "")
    value = "".join(c for c in value if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", value).strip().casefold()


def clean_name(value):
    """Nombre para mostrar: sin espacios al inicio, al final ni repetidos."""
    return re.sub(r"\s+", " ", value or "").strip()


class Category(models.Model):
    name = models.CharField(max_length=120)
    position = models.PositiveIntegerField("orden", default=0)
    parent = models.ForeignKey("self", null=True, blank=True, on_delete=models.PROTECT, related_name="children")
    expiry_alert_days = models.PositiveIntegerField("anticipación de alerta de vencimiento (días)", null=True, blank=True,
                                                    help_text="Vacío: hereda de la categoría superior o de la configuración.")
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["position", "name"]
        constraints = [models.UniqueConstraint(fields=["parent", "name"], name="uniq_category_name_per_parent")]

    def __str__(self):
        return f"{self.parent.name} / {self.name}" if self.parent_id else self.name


class UnitOfMeasure(models.Model):
    code = models.CharField(max_length=20, unique=True)
    name = models.CharField(max_length=60)
    position = models.PositiveIntegerField("orden", default=0)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["position", "name"]

    def __str__(self):
        return self.name


class Brand(models.Model):
    """Registro maestro de marcas de reactivos e insumos (Abastecimiento → Marcas)."""

    name = models.CharField("nombre de la marca", max_length=150)
    normalized_name = models.CharField(max_length=150, unique=True, editable=False)
    description = models.TextField("descripción", blank=True)
    website = models.URLField("sitio web", blank=True)
    country = models.CharField("país de origen", max_length=80, blank=True)
    notes = models.TextField("observaciones", blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]

    def save(self, *args, **kwargs):
        self.name = clean_name(self.name)
        self.normalized_name = normalize_name(self.name)
        super().save(*args, **kwargs)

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
    brands = models.ManyToManyField(Brand, through="SupplierBrand", blank=True, related_name="suppliers",
                                    verbose_name="marcas comercializadas")
    is_active = models.BooleanField(default=True)
    custom = models.JSONField("campos personalizados", default=dict, blank=True)

    class Meta:
        ordering = ["legal_name"]
        constraints = [
            models.UniqueConstraint(fields=["tax_id"], condition=~models.Q(tax_id=""), name="uniq_supplier_tax_id")
        ]

    def __str__(self):
        return self.trade_name or self.legal_name


class SupplierContact(models.Model):
    """Contacto de un proveedor (1.5.0): ventas, despacho, facturación… Se ofrece como destinatario de las órdenes
    de compra y de los avisos de productos pendientes."""

    supplier = models.ForeignKey(Supplier, on_delete=models.CASCADE, related_name="contacts")
    name = models.CharField("nombre", max_length=150)
    role = models.CharField("cargo o área", max_length=120, blank=True)
    email = models.EmailField("correo electrónico", blank=True)
    phone = models.CharField("teléfono", max_length=40, blank=True)
    receives_orders = models.BooleanField("recibe órdenes y avisos de compra", default=True)
    is_active = models.BooleanField(default=True)
    notes = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ["supplier_id", "-receives_orders", "name"]

    def __str__(self):
        return f"{self.name} <{self.email}>" if self.email else self.name


class Product(models.Model):
    """Producto del catálogo maestro. Las existencias físicas viven en Lot / StockBalance."""
    custom = models.JSONField("campos personalizados", default=dict, blank=True)

    class Regulatory(models.TextChoices):
        IVD = "IVD", "IVD"
        RUO = "RUO", "RUO"
        NA = "NA", "No aplica"

    internal_code = models.CharField("identificador interno", max_length=40, unique=True)
    name = models.CharField(max_length=200)
    trade_name = models.CharField(max_length=200, blank=True)
    description = models.TextField(blank=True)
    brand = models.ForeignKey(Brand, null=True, blank=True, on_delete=models.PROTECT, related_name="products",
                              verbose_name="marca")
    catalog_number = models.CharField("referencia / n.º de catálogo", max_length=80, blank=True, db_index=True)
    manufacturer_barcode = models.CharField(max_length=80, blank=True, db_index=True)
    internal_barcode = models.CharField(max_length=80, null=True, blank=True, unique=True)
    category = models.ForeignKey(Category, null=True, blank=True, on_delete=models.PROTECT, related_name="products")
    sections = models.ManyToManyField("core.Section", blank=True, related_name="products",
                                      help_text="Secciones autorizadas. Vacío = todas.")
    additional_locations = models.ManyToManyField("inventory.Location", blank=True, related_name="additional_for_products")
    default_location = models.ForeignKey("inventory.Location", null=True, blank=True, on_delete=models.PROTECT,
                                         related_name="default_for_products", verbose_name="ubicación predeterminada")
    suppliers = models.ManyToManyField(Supplier, through="ProductSupplier", blank=True, related_name="products")
    unit = models.ForeignKey(UnitOfMeasure, on_delete=models.PROTECT, related_name="products")
    presentation = models.CharField("presentación comercial", max_length=150, blank=True)
    units_per_package = models.PositiveIntegerField(null=True, blank=True)
    tests_per_kit = models.PositiveIntegerField("determinaciones por kit", null=True, blank=True)
    min_stock = models.DecimalField(max_digits=14, decimal_places=3, default=0)
    max_stock = models.DecimalField(max_digits=14, decimal_places=3, null=True, blank=True)
    storage_temperature = models.ForeignKey("core.OptionItem", null=True, blank=True, on_delete=models.PROTECT,
                                            related_name="products_by_temperature",
                                            verbose_name="temperatura de almacenamiento")
    storage_conditions = models.CharField("condiciones especiales de almacenamiento", max_length=200, blank=True)
    stability_after_opening_days = models.PositiveIntegerField(null=True, blank=True)
    stability_after_reconstitution_days = models.PositiveIntegerField(null=True, blank=True)
    reference_price = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    currency = models.CharField(max_length=3, choices=CURRENCIES, default="CLP")
    equipment = models.ManyToManyField("core.OptionItem", blank=True, related_name="products_as_equipment",
                                       verbose_name="equipos compatibles")
    methodologies = models.ManyToManyField("core.OptionItem", blank=True, related_name="products_as_methodology",
                                           verbose_name="metodologías asociadas")
    regulatory_class = models.CharField(max_length=3, choices=Regulatory.choices, default=Regulatory.NA)
    has_expiry = models.BooleanField("controla vencimiento", default=True)
    expiry_alert_days = models.PositiveIntegerField("anticipación de alerta de vencimiento (días)", null=True, blank=True,
                                                    help_text="Vacío: usa la de la categoría, la sección o la configuración.")
    requires_quarantine = models.BooleanField("requiere evaluación y liberación de lote", default=False)
    notes = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]
        constraints = [
            models.CheckConstraint(condition=models.Q(min_stock__gte=0), name="product_min_stock_gte_0"),
        ]

    def __str__(self):
        return f"{self.internal_code} · {self.name}"

    @property
    def preferred_supplier(self):
        """Proveedor marcado como preferente (sin suponer uno); lo usa la auditoría de cambios."""
        link = self.productsupplier_set.filter(is_preferred=True).select_related("supplier").first()
        return link.supplier if link else None

    def get_preferred_supplier(self):
        """Proveedor preferente; si el reactivo tiene un solo proveedor, ese."""
        links = list(self.productsupplier_set.select_related("supplier"))
        pref = next((link.supplier for link in links if link.is_preferred), None)
        return pref or (links[0].supplier if len(links) == 1 else None)

    def replenishment_lead_time(self, supplier=None):
        """Tiempo de reposición: el tiempo habitual de entrega del proveedor de la compra o del preferente.
        None = no configurado (no se asume un valor)."""
        supplier = supplier or self.get_preferred_supplier()
        return supplier.lead_time_days if supplier is not None else None

    def temperature_limits(self):
        """(mínimo, máximo) en °C de la temperatura de almacenamiento, si la opción los tiene configurados."""
        from decimal import Decimal, InvalidOperation

        opt = self.storage_temperature
        if opt is None:
            return None, None

        def num(v):
            try:
                return None if v in (None, "") else Decimal(str(v))
            except InvalidOperation:
                return None
        b = opt.behavior or {}
        return num(b.get("temp_min")), num(b.get("temp_max"))


class ProductSupplier(models.Model):
    product = models.ForeignKey(Product, on_delete=models.CASCADE)
    supplier = models.ForeignKey(Supplier, on_delete=models.PROTECT)
    supplier_code = models.CharField(max_length=80, blank=True)
    is_preferred = models.BooleanField(default=False)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["product", "supplier"], name="uniq_product_supplier"),
            models.UniqueConstraint(fields=["product"], condition=models.Q(is_preferred=True),
                                    name="uniq_preferred_supplier_per_product"),
        ]


class SupplierBrand(models.Model):
    """Marca comercializada por un proveedor (relación muchos a muchos)."""

    supplier = models.ForeignKey(Supplier, on_delete=models.CASCADE, related_name="brand_links")
    brand = models.ForeignKey(Brand, on_delete=models.PROTECT, related_name="supplier_links")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["supplier", "brand"], name="uniq_supplier_brand")]

    def __str__(self):
        return f"{self.supplier} · {self.brand}"


class CatalogMigrationRecord(models.Model):
    """Valores de los campos retirados del catálogo en la versión 1.2.0 y acciones de la migración.
    Conserva la trazabilidad y marca lo que requiere revisión manual."""

    created_at = models.DateTimeField(auto_now_add=True)
    product = models.ForeignKey(Product, null=True, blank=True, on_delete=models.SET_NULL, related_name="migration_records")
    entity = models.CharField(max_length=60, default="product")  # product, brand, supplier, option, custom
    object_repr = models.CharField(max_length=255, blank=True)
    field = models.CharField("campo", max_length=60)
    old_value = models.TextField("valor anterior", blank=True)
    new_value = models.TextField("valor nuevo", blank=True)
    action = models.TextField("acción realizada", blank=True)
    needs_review = models.BooleanField("requiere revisión", default=False)
    review_reason = models.TextField("motivo de la revisión", blank=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    review_notes = models.TextField(blank=True)

    class Meta:
        ordering = ["-needs_review", "object_repr", "field", "id"]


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
