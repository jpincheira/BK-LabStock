"""Almacenamiento y trazabilidad de muestras biológicas.

Modelos propios, separados del inventario de reactivos: una muestra nunca es un producto, lote ni existencia.

Jerarquía física:  StorageNode (sede → edificio → piso → área…, niveles libres)
                   └── StorageEquipment (refrigerador, congelador…)
                       └── StorageCompartment (cajón, estante, bandeja…, anidables)
                           └── Rack (instancia física de una plantilla)
                               └── RackPosition (A1, A2…)
                                   └── Sample (una sola muestra activa por posición, una posición por muestra)

La ubicación actual de una muestra se deriva de su posición → rack → compartimento → equipo → nodos; no se copia.
Los eventos históricos (SampleEvent, RackMovement, StorageScanEvent) guardan una copia del texto de la ubicación.
"""
import uuid

from django.conf import settings
from django.db import models
from django.db.models import Q

from apps.core.models import ImmutableModel

User = settings.AUTH_USER_MODEL


class TemperatureMixin(models.Model):
    """Temperatura nominal configurada (no es una medición de sensor)."""

    temperature_label = models.CharField("temperatura nominal", max_length=40, blank=True,
                                         help_text="Texto libre: «Ambiente», «4 °C», «2–8 °C», «−20 °C», «−80 °C»…")
    temp_min = models.DecimalField("temperatura mínima permitida (°C)", max_digits=6, decimal_places=1, null=True, blank=True)
    temp_max = models.DecimalField("temperatura máxima permitida (°C)", max_digits=6, decimal_places=1, null=True, blank=True)

    class Meta:
        abstract = True


# ------------------------------------------------------------------ catálogos del módulo

class SampleType(models.Model):
    code = models.SlugField("código", max_length=40, unique=True)
    name = models.CharField("nombre", max_length=120)
    temp_min = models.DecimalField("temperatura mínima requerida (°C)", max_digits=6, decimal_places=1, null=True, blank=True)
    temp_max = models.DecimalField("temperatura máxima requerida (°C)", max_digits=6, decimal_places=1, null=True, blank=True)
    color = models.CharField(max_length=20, blank=True)
    position = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["position", "name"]

    def __str__(self):
        return self.name


class ContainerType(models.Model):
    code = models.SlugField("código", max_length=40, unique=True)
    name = models.CharField("nombre", max_length=120)
    volume_ml = models.DecimalField("volumen nominal (mL)", max_digits=8, decimal_places=2, null=True, blank=True)
    diameter_mm = models.DecimalField("diámetro (mm)", max_digits=6, decimal_places=2, null=True, blank=True)
    position = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["position", "name"]

    def __str__(self):
        return self.name


# ------------------------------------------------------------------ infraestructura física

class StorageNode(models.Model):
    """Nivel libre de la jerarquía física sobre los equipos (sede, edificio, piso, área, sala…)."""

    class Kind(models.TextChoices):
        SITE = "site", "Sede"
        BUILDING = "building", "Edificio"
        FLOOR = "floor", "Piso"
        AREA = "area", "Área física"
        ROOM = "room", "Sala"
        WAREHOUSE = "warehouse", "Bodega"
        OTHER = "other", "Otro nivel"

    uid = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    code = models.CharField("código", max_length=40, unique=True)
    name = models.CharField("nombre", max_length=120)
    kind = models.CharField("tipo de nivel", max_length=20, choices=Kind.choices, default=Kind.OTHER)
    parent = models.ForeignKey("self", null=True, blank=True, on_delete=models.PROTECT, related_name="children")
    # 1.7.0: la infraestructura física es independiente de las secciones. El dato de 1.6.0 se conserva (solo lectura).
    section = models.ForeignKey("core.Section", null=True, blank=True, on_delete=models.PROTECT, related_name="+",
                                verbose_name="sección (dato heredado de 1.6.0)")
    position = models.PositiveIntegerField(default=0)
    notes = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["position", "name"]
        constraints = [models.CheckConstraint(condition=~Q(parent=models.F("id")), name="samples_node_not_own_parent")]

    def __str__(self):
        return self.name

    def chain(self):
        out, node, guard = [], self, 0
        while node is not None and guard < 50:
            out.append(node)
            node, guard = node.parent, guard + 1
        return list(reversed(out))


class UsageMode(models.TextChoices):
    """Modalidad de uso por secciones de una unidad o compartimento (1.7.0)."""

    GENERAL = "general", "Uso general"
    SHARED = "shared", "Uso compartido"
    EXCLUSIVE = "exclusive", "Uso exclusivo"


class Purpose(models.TextChoices):
    """Clase de elementos que puede almacenar una unidad (1.7.0). Independiente de la modalidad de uso."""

    REAGENTS = "reagents", "Reactivos e insumos"
    SAMPLES = "samples", "Muestras biológicas"
    BOTH = "both", "Reactivos, insumos y muestras"
    OTHER = "other", "Otros materiales"


INHERIT = "inherit"
# Finalidad → clases de elementos admitidas. «other» no admite reactivos ni muestras.
PURPOSE_KINDS = {"reagents": {"reagents"}, "samples": {"samples"}, "both": {"reagents", "samples"}, "other": {"other"}}


class StorageEquipment(TemperatureMixin):
    """Unidad de almacenamiento (1.7.0; en 1.6.0 «equipo»). Registro único compartido por inventario y muestras."""

    class Type(models.TextChoices):
        FRIDGE = "fridge", "Refrigerador"
        FREEZER = "freezer", "Congelador"
        ULT_FREEZER = "ult_freezer", "Ultracongelador"
        COLD_ROOM = "cold_room", "Cámara refrigerada"
        WAREHOUSE = "warehouse", "Bodega"
        CABINET = "cabinet", "Armario"
        SHELVING = "shelving", "Estantería"
        GABINETE = "gabinete", "Gabinete"
        CONTAINER = "container", "Contenedor"
        OTHER = "other", "Otro"

    # Tipos para los que la temperatura nominal no suele aplicar (no se exige en ningún caso).
    AMBIENT_TYPES = ("warehouse", "cabinet", "shelving", "gabinete", "container")

    class Status(models.TextChoices):
        OPERATIONAL = "operational", "Operativo"
        MAINTENANCE = "maintenance", "En mantención"
        OUT_OF_SERVICE = "out_of_service", "Fuera de servicio"
        RETIRED = "retired", "Dado de baja"

    uid = models.UUIDField("identificador interno", default=uuid.uuid4, unique=True, editable=False)
    code = models.CharField("código", max_length=40, unique=True)
    name = models.CharField("nombre", max_length=120)
    equipment_type = models.CharField("tipo de equipo", max_length=20, choices=Type.choices, default=Type.FRIDGE)
    type_detail = models.CharField("tipo (detalle)", max_length=80, blank=True, help_text="Para el tipo «Otro».")
    manufacturer = models.CharField("fabricante", max_length=120, blank=True)
    model = models.CharField("modelo", max_length=120, blank=True)
    serial_number = models.CharField("número de serie", max_length=120, blank=True)
    node = models.ForeignKey(StorageNode, null=True, blank=True, on_delete=models.PROTECT, related_name="equipment",
                             verbose_name="ubicación física")
    # 1.6.0: sección única opcional. 1.7.0: se conserva como dato heredado; la autorización está en usage_mode/sections.
    section = models.ForeignKey("core.Section", null=True, blank=True, on_delete=models.PROTECT, related_name="+",
                                verbose_name="sección (dato heredado de 1.6.0)")
    location_detail = models.CharField("detalle de ubicación", max_length=200, blank=True)
    status = models.CharField("estado operativo", max_length=20, choices=Status.choices, default=Status.OPERATIONAL)
    notes = models.TextField("observaciones", blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    # 1.7.0 — organización del laboratorio
    supply_role = models.CharField("función de abastecimiento", max_length=12, default="independent",
                                    choices=[("independent", "Independiente"), ("central", "Central"),
                                             ("satellite", "Satélite")])
    usage_mode = models.CharField("modalidad de uso", max_length=12, choices=UsageMode.choices, default=UsageMode.GENERAL)
    sections = models.ManyToManyField("core.Section", blank=True, related_name="storage_units",
                                      verbose_name="secciones autorizadas")
    purpose = models.CharField("finalidad", max_length=10, choices=Purpose.choices, default=Purpose.BOTH)
    responsibles = models.ManyToManyField(User, blank=True, related_name="storage_units_responsible",
                                          verbose_name="usuarios responsables")
    conditions = models.CharField("condiciones especiales de almacenamiento", max_length=200, blank=True)
    description = models.TextField("descripción", blank=True)
    barcode = models.CharField("código de barras o QR", max_length=60, null=True, blank=True, unique=True)
    position = models.PositiveIntegerField("orden de visualización", default=0)

    class Meta:
        ordering = ["position", "code"]
        constraints = [models.CheckConstraint(condition=Q(temp_min__isnull=True) | Q(temp_max__isnull=True) | Q(temp_min__lte=models.F("temp_max")),
                                              name="samples_equipment_temp_range")]

    def __str__(self):
        return self.name

    @property
    def usable(self):
        return self.is_active and self.status == self.Status.OPERATIONAL


class StorageCompartment(TemperatureMixin):
    """Ubicación o compartimento: división interna de una unidad. Puede contener otras divisiones (cajón → bandeja),
    existencias de reactivos y racks. Hereda las restricciones de su unidad y solo puede restringirlas más."""

    class Kind(models.TextChoices):
        COMPARTMENT = "compartment", "Compartimento"
        SHELF = "shelf", "Estante"
        DRAWER = "drawer", "Cajón"
        TRAY = "tray", "Bandeja"
        DOOR = "door", "Puerta"
        BOX = "box", "Caja"
        POSITION = "position", "Posición"
        OTHER = "other", "Otro"

    uid = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    equipment = models.ForeignKey(StorageEquipment, on_delete=models.PROTECT, related_name="compartments")
    parent = models.ForeignKey("self", null=True, blank=True, on_delete=models.PROTECT, related_name="children")
    code = models.CharField("código", max_length=40)
    name = models.CharField("nombre", max_length=120)
    kind = models.CharField("tipo", max_length=20, choices=Kind.choices, default=Kind.COMPARTMENT)
    kind_detail = models.CharField("tipo (división personalizada)", max_length=80, blank=True)
    position = models.PositiveIntegerField(default=0)
    notes = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)
    # 1.7.0 — restricciones propias («inherit» = las de la unidad o división superior)
    description = models.TextField("descripción", blank=True)
    usage_mode = models.CharField("modalidad de uso", max_length=12, default=INHERIT,
                                  choices=[(INHERIT, "Heredar de la unidad")] + list(UsageMode.choices))
    sections = models.ManyToManyField("core.Section", blank=True, related_name="storage_compartments",
                                      verbose_name="secciones autorizadas")
    purpose = models.CharField("finalidad", max_length=10, default=INHERIT,
                               choices=[(INHERIT, "Heredar de la unidad")] + list(Purpose.choices))
    conditions = models.CharField("condiciones especiales de almacenamiento", max_length=200, blank=True)
    capacity = models.PositiveIntegerField("capacidad", null=True, blank=True)
    capacity_unit = models.CharField("unidad de capacidad", max_length=40, blank=True,
                                     help_text="Racks, cajas, posiciones… La ocupación se expresa en esta unidad.")
    barcode = models.CharField("código de barras o QR", max_length=60, null=True, blank=True, unique=True)

    class Meta:
        ordering = ["position", "name"]
        constraints = [
            models.UniqueConstraint(fields=["equipment", "code"], name="samples_compartment_code_per_equipment"),
            models.CheckConstraint(condition=~Q(parent=models.F("id")), name="samples_compartment_not_own_parent"),
        ]

    def __str__(self):
        return self.name

    def chain(self):
        out, node, guard = [], self, 0
        while node is not None and guard < 50:
            out.append(node)
            node, guard = node.parent, guard + 1
        return list(reversed(out))


# ------------------------------------------------------------------ plantillas y racks

GEOMETRY_KEYS = ("rows", "cols", "naming", "fill_order", "row_prefix", "col_prefix", "separator", "seq_digits",
                 "disabled_positions", "shape", "orientation")


class RackTemplate(models.Model):
    class Shape(models.TextChoices):
        SQUARE = "square", "Cuadrada"
        RECT = "rect", "Rectangular"
        CIRCLE = "circle", "Circular"

    class Orientation(models.TextChoices):
        HORIZONTAL = "horizontal", "Horizontal"
        VERTICAL = "vertical", "Vertical"

    name = models.CharField("nombre de la plantilla", max_length=120, unique=True)
    rack_type = models.CharField("tipo de rack", max_length=80, blank=True)
    rows = models.PositiveIntegerField("filas")
    cols = models.PositiveIntegerField("columnas")
    shape = models.CharField("forma de las posiciones", max_length=10, choices=Shape.choices, default=Shape.CIRCLE)
    orientation = models.CharField("orientación", max_length=12, choices=Orientation.choices, default=Orientation.HORIZONTAL)
    container_type = models.ForeignKey(ContainerType, null=True, blank=True, on_delete=models.PROTECT, related_name="+",
                                       verbose_name="tipo de tubo compatible")
    tube_volume_ml = models.DecimalField("volumen nominal del tubo (mL)", max_digits=8, decimal_places=2, null=True, blank=True)
    tube_diameter_mm = models.DecimalField("diámetro del tubo (mm)", max_digits=6, decimal_places=2, null=True, blank=True)
    width_mm = models.DecimalField("ancho (mm)", max_digits=7, decimal_places=1, null=True, blank=True)
    depth_mm = models.DecimalField("profundidad (mm)", max_digits=7, decimal_places=1, null=True, blank=True)
    height_mm = models.DecimalField("alto (mm)", max_digits=7, decimal_places=1, null=True, blank=True)
    spacing_mm = models.DecimalField("separación entre posiciones (mm)", max_digits=6, decimal_places=2, null=True, blank=True)
    color = models.CharField("color identificador", max_length=20, blank=True)
    naming = models.CharField("nomenclatura", max_length=20, default="alpha_num")
    row_prefix = models.CharField("prefijo de filas", max_length=10, blank=True)
    col_prefix = models.CharField("prefijo de columnas", max_length=10, blank=True)
    separator = models.CharField("separador (filas y columnas numéricas)", max_length=3, default="-", blank=True)
    seq_digits = models.PositiveIntegerField("dígitos de la numeración secuencial", default=3)
    fill_order = models.CharField("orden de llenado", max_length=20, default="rows")
    disabled_positions = models.JSONField("posiciones deshabilitadas", default=list, blank=True)  # [[fila, columna]]
    notes = models.TextField(blank=True)
    version = models.PositiveIntegerField(default=1)
    is_active = models.BooleanField(default=True)
    created_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]
        constraints = [models.CheckConstraint(condition=Q(rows__gte=1) & Q(cols__gte=1), name="samples_template_size")]

    def __str__(self):
        return self.name

    def config(self):
        cfg = {k: getattr(self, k) for k in GEOMETRY_KEYS}
        cfg.update(rack_type=self.rack_type, container_type=self.container_type_id, color=self.color,
                   tube_volume_ml=str(self.tube_volume_ml) if self.tube_volume_ml is not None else None,
                   tube_diameter_mm=str(self.tube_diameter_mm) if self.tube_diameter_mm is not None else None,
                   width_mm=str(self.width_mm) if self.width_mm is not None else None,
                   depth_mm=str(self.depth_mm) if self.depth_mm is not None else None,
                   height_mm=str(self.height_mm) if self.height_mm is not None else None,
                   spacing_mm=str(self.spacing_mm) if self.spacing_mm is not None else None)
        return cfg


class RackTemplateVersion(ImmutableModel):
    """Copia inmutable de la configuración de una plantilla en cada versión."""

    template = models.ForeignKey(RackTemplate, on_delete=models.PROTECT, related_name="versions")
    version = models.PositiveIntegerField()
    config = models.JSONField()
    created_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["template", "-version"]
        constraints = [models.UniqueConstraint(fields=["template", "version"], name="samples_template_version_unique")]


class RackSequence(models.Model):
    """Último correlativo usado por (fecha de creación, sección propietaria). Solo crece: no reutiliza números."""

    section = models.ForeignKey("core.Section", on_delete=models.PROTECT, related_name="+")
    date = models.DateField()
    last_number = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["section", "date"], name="samples_rack_sequence_unique")]


class Rack(TemperatureMixin):
    class State(models.TextChoices):
        ACTIVE = "active", "Activo"
        CLOSED = "closed", "Cerrado para nuevos ingresos"
        IN_TRANSIT = "in_transit", "En traslado"
        OUT_OF_SERVICE = "out_of_service", "Fuera de servicio"
        ARCHIVED = "archived", "Archivado"

    class FillMode(models.TextChoices):
        SEQUENTIAL = "sequential", "Secuencial continuo"
        REUSE = "reuse", "Reutilización de espacios"

    uid = models.UUIDField("identificador interno", default=uuid.uuid4, unique=True, editable=False)
    deleted = models.BooleanField(default=False)
    display_name = models.CharField("identificador visible", max_length=160)
    barcode = models.CharField("código de barras", max_length=60, unique=True)
    section = models.ForeignKey("core.Section", on_delete=models.PROTECT, related_name="+", verbose_name="sección propietaria")
    created_date = models.DateField("fecha de creación")
    sequence_number = models.PositiveIntegerField("correlativo")
    template = models.ForeignKey(RackTemplate, null=True, blank=True, on_delete=models.PROTECT, related_name="racks")
    template_version = models.ForeignKey(RackTemplateVersion, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    geometry = models.JSONField("geometría (copia de la plantilla)")
    rows = models.PositiveIntegerField()
    cols = models.PositiveIntegerField()
    container_type = models.ForeignKey(ContainerType, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    equipment = models.ForeignKey(StorageEquipment, null=True, blank=True, on_delete=models.PROTECT, related_name="racks")
    compartment = models.ForeignKey(StorageCompartment, null=True, blank=True, on_delete=models.PROTECT, related_name="racks")
    state = models.CharField("estado", max_length=20, choices=State.choices, default=State.ACTIVE)
    fill_mode = models.CharField("estrategia de llenado", max_length=12, choices=FillMode.choices, default=FillMode.SEQUENTIAL)
    # Índice (en el recorrido de llenado) de la siguiente posición secuencial. Nunca retrocede al retirar muestras.
    fill_cursor = models.PositiveIntegerField(default=0)
    notes = models.TextField("observaciones", blank=True)
    created_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    # Bloqueo operativo: sesión de almacenamiento que está asignando posiciones en este rack.
    locked_by = models.ForeignKey("StorageSession", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["-created_date", "section__name", "sequence_number"]
        constraints = [
            models.UniqueConstraint(fields=["section", "created_date", "sequence_number"], name="samples_rack_sequence_number_unique"),
            models.UniqueConstraint(fields=["display_name"], name="samples_rack_display_name_unique"),
            models.CheckConstraint(condition=Q(rows__gte=1) & Q(cols__gte=1), name="samples_rack_size"),
        ]
        indexes = [models.Index(fields=["state"])]

    def __str__(self):
        return self.display_name


class RackPosition(models.Model):
    class State(models.TextChoices):
        AVAILABLE = "available", "Disponible"
        BLOCKED = "blocked", "Bloqueada"
        RESERVED = "reserved", "Reservada"

    rack = models.ForeignKey(Rack, on_delete=models.CASCADE, related_name="positions")
    row = models.PositiveIntegerField()
    col = models.PositiveIntegerField()
    label = models.CharField(max_length=20)
    fill_index = models.PositiveIntegerField(null=True, blank=True)  # None: deshabilitada en el diseño
    state = models.CharField(max_length=10, choices=State.choices, default=State.AVAILABLE)
    reserved_for = models.ForeignKey("Sample", null=True, blank=True, on_delete=models.SET_NULL, related_name="reserved_positions")
    note = models.CharField(max_length=200, blank=True)
    # Las posiciones nunca se eliminan (el historial las referencia): al reducir la geometría quedan retiradas.
    removed = models.BooleanField(default=False)

    class Meta:
        ordering = ["rack", "row", "col"]
        constraints = [
            models.UniqueConstraint(fields=["rack", "row", "col"], name="samples_position_coords_unique"),
            models.UniqueConstraint(fields=["rack", "label"], condition=Q(removed=False), name="samples_position_label_unique"),
            models.UniqueConstraint(fields=["rack", "fill_index"], name="samples_position_fill_index_unique"),
        ]

    def __str__(self):
        return f"{self.rack.display_name} · {self.label}"


# ------------------------------------------------------------------ muestras

class RetentionPolicy(models.Model):
    """Plazo de conservación definido por el laboratorio. Más criterios coincidentes = política más específica."""

    name = models.CharField("nombre", max_length=120)
    sample_type = models.ForeignKey(SampleType, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    section = models.ForeignKey("core.Section", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    container_type = models.ForeignKey(ContainerType, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    temperature_label = models.CharField("temperatura de almacenamiento", max_length=40, blank=True)
    days = models.PositiveIntegerField("días de conservación", null=True, blank=True, help_text="Vacío = conservación indefinida.")
    warn_days = models.PositiveIntegerField("avisar con anticipación (días)", default=7)
    is_active = models.BooleanField(default=True)
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class Sample(models.Model):
    class Status(models.TextChoices):
        REGISTERED = "registered", "Registrada sin ubicación"
        STORED = "stored", "Almacenada"
        WITHDRAWN = "withdrawn", "Retirada temporalmente"
        DISCARDED = "discarded", "Descartada"

    uid = models.UUIDField("identificador interno", default=uuid.uuid4, unique=True, editable=False)
    additional_tube = models.BooleanField(default=False)
    barcode = models.CharField("código de barras", max_length=80)
    external_code = models.CharField("código externo o LIS", max_length=80, blank=True, db_index=True)
    parent = models.ForeignKey("self", null=True, blank=True, on_delete=models.PROTECT, related_name="aliquots",
                               verbose_name="muestra original")
    sample_type = models.ForeignKey(SampleType, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    container_type = models.ForeignKey(ContainerType, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    volume_ml = models.DecimalField("volumen (mL)", max_digits=8, decimal_places=3, null=True, blank=True)
    section = models.ForeignKey("core.Section", on_delete=models.PROTECT, related_name="+", verbose_name="sección propietaria")
    received_date = models.DateField("fecha de recepción", null=True, blank=True)
    stored_at = models.DateTimeField("fecha de almacenamiento", null=True, blank=True)
    retention_policy = models.ForeignKey(RetentionPolicy, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    discard_due = models.DateField("eliminación programada", null=True, blank=True)
    on_hold = models.BooleanField("retenida (no descartar)", default=False)
    status = models.CharField("estado", max_length=12, choices=Status.choices, default=Status.REGISTERED)
    # Ubicación actual. OneToOne: una sola muestra por posición y una sola posición por muestra (restricción única).
    position = models.OneToOneField(RackPosition, null=True, blank=True, on_delete=models.PROTECT, related_name="sample")
    notes = models.TextField("observaciones", blank=True)
    created_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        constraints = [
            # Las lecturas ordinarias siguen protegidas ante escaneos simultáneos.
            models.UniqueConstraint(fields=["barcode"], condition=~Q(status="discarded") & Q(additional_tube=False), name="samples_active_barcode_unique"),
            # Una muestra almacenada siempre tiene posición; una no almacenada nunca la tiene.
            models.CheckConstraint(condition=Q(status="stored", position__isnull=False) | (~Q(status="stored") & Q(position__isnull=True)),
                                   name="samples_position_matches_status"),
            models.CheckConstraint(condition=~Q(parent=models.F("id")), name="samples_not_own_parent"),
        ]
        indexes = [models.Index(fields=["barcode"]), models.Index(fields=["status"]), models.Index(fields=["discard_due"])]

    def __str__(self):
        return self.barcode


class StorageSession(models.Model):
    class Status(models.TextChoices):
        ACTIVE = "active", "En curso"
        FINISHED = "finished", "Finalizada"

    uid = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    rack = models.ForeignKey(Rack, on_delete=models.PROTECT, related_name="sessions")
    user = models.ForeignKey(User, on_delete=models.PROTECT, related_name="+")
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.ACTIVE)
    fill_mode = models.CharField(max_length=12, choices=Rack.FillMode.choices, default=Rack.FillMode.SEQUENTIAL)
    defaults = models.JSONField("valores predeterminados", default=dict, blank=True)
    location_text = models.CharField(max_length=400, blank=True)
    started_at = models.DateTimeField(auto_now_add=True)
    last_activity_at = models.DateTimeField(auto_now_add=True)
    ended_at = models.DateTimeField(null=True, blank=True)
    ended_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    stored_count = models.PositiveIntegerField(default=0)
    rejected_count = models.PositiveIntegerField(default=0)
    first_label = models.CharField(max_length=20, blank=True)
    last_label = models.CharField(max_length=20, blank=True)
    next_target = models.ForeignKey(RackPosition, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["-started_at"]
        constraints = [models.UniqueConstraint(fields=["rack"], condition=Q(status="active"), name="samples_one_active_session_per_rack")]


class StorageImportBatch(ImmutableModel):
    """Lote de importación desde el CSV de un equipo de extracción (1.8.0): un «escaneo masivo virtual» dentro de una
    sesión. Solo guarda lo necesario para la trazabilidad física; el archivo y las notas del extractor no se conservan.
    `idempotency_key` impide que un doble clic o un reintento almacene el mismo lote dos veces."""

    uid = models.UUIDField("identificador del lote", default=uuid.uuid4, unique=True, editable=False)
    session = models.ForeignKey(StorageSession, on_delete=models.PROTECT, related_name="batches")
    user = models.ForeignKey(User, on_delete=models.PROTECT, related_name="+")
    idempotency_key = models.CharField(max_length=64)
    file_name = models.CharField("archivo de procedencia", max_length=255)
    file_sha256 = models.CharField(max_length=64)
    code_column = models.CharField(max_length=120, blank=True)
    position_column = models.CharField(max_length=120, blank=True)
    total_rows = models.PositiveIntegerField("registros leídos", default=0)
    stored_count = models.PositiveIntegerField("muestras almacenadas", default=0)
    no_sample_count = models.PositiveIntegerField("registros sin muestra", default=0)
    excluded_count = models.PositiveIntegerField("registros excluidos por el usuario", default=0)
    deferred_count = models.PositiveIntegerField("muestras dejadas para otro lote", default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        constraints = [models.UniqueConstraint(fields=["session", "idempotency_key"], name="samples_batch_idempotency_unique")]

    def __str__(self):
        return f"{self.file_name} ({self.stored_count})"


class StorageScanEvent(ImmutableModel):
    """Cada lectura de una sesión, aceptada o rechazada. `client_id` hace idempotentes los reintentos.

    Las lecturas de una importación CSV (1.8.0) llevan su lote y la posición que la muestra tenía en el extractor;
    en las lecturas de escaneo individual ambos quedan vacíos."""

    class Result(models.TextChoices):
        STORED = "stored", "Almacenada"
        REPEATED = "repeated", "Lectura repetida"
        ALREADY_STORED = "already_stored", "Muestra ya almacenada"
        INVALID = "invalid", "Código no válido"
        REJECTED = "rejected", "Rechazada"

    session = models.ForeignKey(StorageSession, on_delete=models.PROTECT, related_name="scans")
    seq = models.PositiveIntegerField()
    client_id = models.CharField(max_length=64)
    code = models.CharField(max_length=200)
    result = models.CharField(max_length=20, choices=Result.choices)
    reason = models.CharField(max_length=40, blank=True)
    message = models.CharField(max_length=400, blank=True)
    sample = models.ForeignKey(Sample, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    position = models.ForeignKey(RackPosition, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    position_label = models.CharField(max_length=20, blank=True)
    batch = models.ForeignKey(StorageImportBatch, null=True, blank=True, on_delete=models.PROTECT, related_name="scans")
    source_position = models.CharField("posición en el extractor", max_length=20, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["session", "-seq"]
        constraints = [
            models.UniqueConstraint(fields=["session", "seq"], name="samples_scan_seq_unique"),
            models.UniqueConstraint(fields=["session", "client_id"], name="samples_scan_client_unique"),
        ]


class RackMovement(ImmutableModel):
    """Historial de ubicaciones y estados de un rack completo."""

    class Action(models.TextChoices):
        CREATED = "created", "Creación"
        MOVED = "moved", "Traslado"
        LOCATION_ASSIGNED = "location_assigned", "Asignación de ubicación"
        STATE = "state", "Cambio de estado"
        GEOMETRY = "geometry", "Cambio de geometría"
        POSITION = "position", "Bloqueo o reserva de posición"

    rack = models.ForeignKey(Rack, on_delete=models.PROTECT, related_name="movements")
    action = models.CharField(max_length=20, choices=Action.choices)
    user = models.ForeignKey(User, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    from_equipment = models.ForeignKey(StorageEquipment, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    from_compartment = models.ForeignKey(StorageCompartment, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    to_equipment = models.ForeignKey(StorageEquipment, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    to_compartment = models.ForeignKey(StorageCompartment, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    from_location = models.CharField(max_length=400, blank=True)
    to_location = models.CharField(max_length=400, blank=True)
    reason = models.CharField(max_length=300, blank=True)
    sample_count = models.PositiveIntegerField(default=0)
    data = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ["-created_at", "-id"]


class SampleDisposal(ImmutableModel):
    """Acta de descarte: una o varias muestras descartadas en una misma operación explícita."""

    user = models.ForeignKey(User, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    reason = models.CharField(max_length=300)
    method = models.CharField("método de eliminación", max_length=120, blank=True)
    sample_count = models.PositiveIntegerField(default=0)
    rack = models.ForeignKey(Rack, null=True, blank=True, on_delete=models.PROTECT, related_name="+")

    class Meta:
        ordering = ["-created_at", "-id"]


class SampleWithdrawal(models.Model):
    """Retiro temporal (p. ej. para un análisis) y su devolución."""

    sample = models.ForeignKey(Sample, on_delete=models.PROTECT, related_name="withdrawals")
    withdrawn_by = models.ForeignKey(User, on_delete=models.PROTECT, related_name="+")
    withdrawn_at = models.DateTimeField(auto_now_add=True)
    reason = models.CharField("motivo", max_length=300)
    destination = models.CharField("destino temporal", max_length=200, blank=True)
    original_position = models.ForeignKey(RackPosition, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    original_location = models.CharField(max_length=400, blank=True)
    reserved = models.BooleanField("posición original reservada", default=False)
    returned_at = models.DateTimeField(null=True, blank=True)
    returned_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    return_position = models.ForeignKey(RackPosition, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    return_location = models.CharField(max_length=400, blank=True)

    class Meta:
        ordering = ["-withdrawn_at"]
        constraints = [models.UniqueConstraint(fields=["sample"], condition=Q(returned_at__isnull=True),
                                               name="samples_one_open_withdrawal")]


class SampleEvent(ImmutableModel):
    """Historial persistente e inmutable de cada muestra, con copia del texto de las ubicaciones."""

    class Action(models.TextChoices):
        REGISTERED = "registered", "Registro"
        STORED = "stored", "Ingreso y asignación de posición"
        MOVED = "moved", "Traslado"
        RACK_MOVED = "rack_moved", "Traslado del rack"
        WITHDRAWN = "withdrawn", "Retiro temporal"
        RETURNED = "returned", "Devolución"
        DISCARDED = "discarded", "Descarte"
        RETENTION = "retention", "Cambio de conservación"
        HOLD = "hold", "Retención"
        CORRECTED = "corrected", "Corrección de registro"
        ALIQUOT = "aliquot", "Alícuota creada"
        IMPORTED = "imported", "Importación"

    sample = models.ForeignKey(Sample, on_delete=models.PROTECT, related_name="events")
    action = models.CharField(max_length=20, choices=Action.choices)
    user = models.ForeignKey(User, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    from_position = models.ForeignKey(RackPosition, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    to_position = models.ForeignKey(RackPosition, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    from_location = models.CharField(max_length=400, blank=True)
    to_location = models.CharField(max_length=400, blank=True)
    reason = models.CharField(max_length=300, blank=True)
    changes = models.JSONField(default=dict, blank=True)  # {campo: [anterior, nuevo]}
    session = models.ForeignKey(StorageSession, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    rack_movement = models.ForeignKey(RackMovement, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    disposal = models.ForeignKey(SampleDisposal, null=True, blank=True, on_delete=models.PROTECT, related_name="+")

    class Meta:
        ordering = ["-created_at", "-id"]
