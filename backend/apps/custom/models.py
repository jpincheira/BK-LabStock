"""Metadatos de personalización (sección 36). Las definiciones viven en tablas propias y los valores de
los campos personalizados en la columna JSONB `custom` de cada entidad: crear campos, formularios,
módulos, informes o tableros no requiere migraciones ni reinicios."""
from django.conf import settings
from django.db import models

ENTITIES = [
    ("product", "Productos"), ("lot", "Lotes"), ("receipt", "Ingresos"), ("movement", "Egresos / consumos"),
    ("transfer", "Transferencias"), ("supplier", "Proveedores"), ("purchase_order", "Órdenes de compra"),
    ("purchase_request", "Solicitudes de compra"), ("evaluation", "Evaluaciones de calidad"),
    ("location", "Ubicaciones"), ("section", "Secciones"), ("user", "Usuarios"), ("inventory", "Inventarios físicos"),
]

FIELD_TYPES = [
    ("text", "Texto corto"), ("textarea", "Texto largo"), ("richtext", "Texto enriquecido"),
    ("integer", "Número entero"), ("decimal", "Número decimal"), ("percent", "Porcentaje"), ("money", "Moneda"),
    ("date", "Fecha"), ("time", "Hora"), ("datetime", "Fecha y hora"), ("checkbox", "Casilla de verificación"),
    ("switch", "Interruptor Sí/No"), ("select", "Lista desplegable"), ("multiselect", "Selección múltiple"),
    ("radio", "Botones de selección única"), ("email", "Correo electrónico"), ("phone", "Teléfono"),
    ("url", "Dirección web"), ("barcode", "Código de barras"), ("qr", "Código QR"), ("file", "Archivo adjunto"),
    ("image", "Imagen"), ("formula", "Campo calculado"), ("autonumber", "Autoincremental"),
    ("relation", "Relación con otro registro"), ("table", "Tabla de datos"), ("signature", "Firma o aprobación"),
    ("readonly", "Solo lectura"),
]


class FieldDefinition(models.Model):
    entity = models.CharField("entidad", max_length=60, db_index=True)  # una de ENTITIES o "mod:<código>"
    key = models.SlugField("identificador interno", max_length=60)
    label = models.CharField("nombre visible", max_length=120)
    description = models.CharField(max_length=300, blank=True)
    help_text = models.CharField("texto de ayuda", max_length=300, blank=True)
    field_type = models.CharField("tipo", max_length=20, choices=FIELD_TYPES, default="text")
    required = models.BooleanField(default=False)
    default = models.JSONField("valor predeterminado", null=True, blank=True)
    group = models.CharField("grupo o pestaña", max_length=80, blank=True)
    position = models.PositiveIntegerField(default=0)
    width = models.PositiveSmallIntegerField("ancho (columnas de 1 a 3)", default=1)
    options = models.JSONField("opciones", default=list, blank=True)  # [{"value", "label", "color"}]
    option_list = models.ForeignKey("core.OptionList", null=True, blank=True, on_delete=models.PROTECT,
                                    help_text="Lista centralizada de opciones (en lugar de opciones propias).")
    validation = models.JSONField("reglas de validación", default=dict, blank=True)  # min, max, max_length, regex, unique, prefix
    formula = models.TextField("fórmula", blank=True)
    relation_entity = models.CharField("entidad relacionada", max_length=60, blank=True)
    table_columns = models.JSONField("columnas de la tabla", default=list, blank=True)
    visible_if = models.TextField("mostrar si", blank=True)
    required_if = models.TextField("obligatorio si", blank=True)
    read_perm = models.CharField("permiso para ver", max_length=80, blank=True)
    edit_perm = models.CharField("permiso para editar", max_length=80, blank=True)
    sections = models.ManyToManyField("core.Section", blank=True, related_name="+")
    categories = models.ManyToManyField("catalog.Category", blank=True, related_name="+")
    show_in_list = models.BooleanField("columna en listados", default=False)
    filterable = models.BooleanField("disponible en filtros", default=False)
    in_reports = models.BooleanField("en informes y exportaciones", default=True)
    in_labels = models.BooleanField("en etiquetas", default=False)
    in_api = models.BooleanField("disponible en la API", default=True)
    hidden = models.BooleanField("oculto", default=False)
    is_active = models.BooleanField("activo", default=True)
    archived = models.BooleanField("archivado", default=False)
    next_number = models.PositiveIntegerField(default=1)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["entity", "group", "position", "id"]
        constraints = [models.UniqueConstraint(fields=["entity", "key"], name="uniq_field_key_per_entity")]

    def __str__(self):
        return f"{self.entity}.{self.key}"


class FormLayout(models.Model):
    """Diseño del formulario de una entidad: grupos (pestañas o secciones desplegables), columnas e instrucciones."""

    entity = models.CharField(max_length=60, unique=True)
    groups = models.JSONField(default=list)  # [{"name", "kind": section|tab|collapsible, "columns": 1-3, "instructions"}]
    updated_at = models.DateTimeField(auto_now=True)


class CustomModule(models.Model):
    code = models.SlugField("código", max_length=40, unique=True)
    name = models.CharField("nombre", max_length=120)
    description = models.TextField(blank=True)
    icon = models.CharField("icono", max_length=40, default="Boxes")
    menu_position = models.PositiveIntegerField(default=100)
    number_prefix = models.CharField("prefijo de numeración", max_length=10, default="REG")
    next_number = models.PositiveIntegerField(default=1)
    section_scoped = models.BooleanField("registros por sección", default=True)
    statuses = models.JSONField("estados", default=list, blank=True)  # [{"key", "label", "color", "initial", "final"}]
    transitions = models.JSONField("transiciones", default=list, blank=True)
    # [{"from", "to", "label", "perm": "view|manage|approve", "require_comment", "notify": "creator|managers|approvers"}]
    is_active = models.BooleanField(default=True)
    archived = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["menu_position", "name"]

    def __str__(self):
        return self.name

    @property
    def entity(self):
        return f"mod:{self.code}"

    def perm(self, action):
        return f"mod.{self.code}.{action}"

    @property
    def initial_status(self):
        return next((s["key"] for s in self.statuses if s.get("initial")), self.statuses[0]["key"] if self.statuses else "")


class CustomRecord(models.Model):
    module = models.ForeignKey(CustomModule, on_delete=models.PROTECT, related_name="records")
    number = models.CharField(max_length=30)
    section = models.ForeignKey("core.Section", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    status = models.CharField(max_length=40, blank=True)
    data = models.JSONField(default=dict, blank=True)
    archived = models.BooleanField(default=False)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        constraints = [models.UniqueConstraint(fields=["module", "number"], name="uniq_record_number")]

    def __str__(self):
        return f"{self.module.name} {self.number}"


class AutomationRule(models.Model):
    EVENTS = [
        ("product_created", "Creación de un producto"), ("lot_received", "Recepción de un lote"),
        ("consumption", "Registro de un consumo"), ("field_changed", "Modificación de un campo personalizado"),
        ("lot_status", "Cambio de estado de calidad de un lote"), ("stock_below", "Stock bajo un umbral"),
        ("expiring", "Proximidad de vencimiento"), ("approved", "Aprobación de un registro"),
        ("rejected", "Rechazo de un registro"), ("record_created", "Creación de un registro de módulo"),
        ("record_status", "Cambio de estado de un registro de módulo"), ("session_closed", "Fin de una sesión de consumo"),
        ("daily", "Ejecución diaria"), ("weekly", "Ejecución semanal (lunes)"),
    ]
    name = models.CharField(max_length=150)
    description = models.TextField(blank=True)
    event = models.CharField(max_length=30, choices=EVENTS)
    module = models.ForeignKey(CustomModule, null=True, blank=True, on_delete=models.CASCADE, related_name="+")
    condition = models.TextField("condición", blank=True)
    params = models.JSONField(default=dict, blank=True)  # umbral, días, hora, campo…
    actions = models.JSONField(default=list)  # [{"type": notify|email|purchase_request|webhook|report|set_status|create_task, ...}]
    recipients = models.JSONField(default=dict, blank=True)  # {"roles": [...], "users": [...], "emails": "...", "section_responsibles": true}
    cooldown_hours = models.PositiveIntegerField("no repetir antes de (horas)", default=24)
    is_active = models.BooleanField(default=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class AutomationExecution(models.Model):
    rule = models.ForeignKey(AutomationRule, on_delete=models.CASCADE, related_name="executions")
    event = models.CharField(max_length=30)
    object_ref = models.CharField(max_length=120, blank=True)
    dedupe_key = models.CharField(max_length=200)
    status = models.CharField(max_length=10)  # ok | failed | skipped
    detail = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["rule", "dedupe_key"])]


class Task(models.Model):
    """Tarea creada por una automatización o un flujo (p. ej. «evaluar el lote L0000123»)."""

    title = models.CharField(max_length=200)
    detail = models.TextField(blank=True)
    link = models.CharField(max_length=200, blank=True)
    assignee = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="tasks")
    role = models.ForeignKey("accounts.Role", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    section = models.ForeignKey("core.Section", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    due_date = models.DateField(null=True, blank=True)
    done_at = models.DateTimeField(null=True, blank=True)
    done_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    source = models.CharField(max_length=120, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["done_at", "due_date", "-created_at"]


class DashboardDefinition(models.Model):
    name = models.CharField(max_length=120)
    description = models.CharField(max_length=300, blank=True)
    widgets = models.JSONField(default=list)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.CASCADE, related_name="+")
    roles = models.ManyToManyField("accounts.Role", blank=True, related_name="+")
    sections = models.ManyToManyField("core.Section", blank=True, related_name="+")
    is_default = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]


class ReportDefinition(models.Model):
    code = models.SlugField(max_length=60, unique=True)
    name = models.CharField(max_length=150)
    description = models.CharField(max_length=300, blank=True)
    source = models.CharField(max_length=60)  # stock | lots | products | movements | receipts | custom module (mod:<code>)
    columns = models.JSONField(default=list)  # [{"field", "label", "format"}]
    filters = models.JSONField(default=list, blank=True)  # [{"field", "op", "value"}]
    group_by = models.CharField(max_length=80, blank=True)
    aggregates = models.JSONField(default=list, blank=True)  # [{"field", "fn": sum|count|avg|min|max, "label"}]
    order_by = models.CharField(max_length=80, blank=True)
    orientation = models.CharField(max_length=10, default="landscape")
    paper = models.CharField(max_length=10, default="A4")
    signatures = models.BooleanField(default=False)
    header_note = models.TextField(blank=True)
    perm = models.CharField(max_length=80, default="reports.view")
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]


class SavedView(models.Model):
    page = models.CharField(max_length=60)
    name = models.CharField(max_length=80)
    filters = models.JSONField(default=dict, blank=True)
    columns = models.JSONField(default=list, blank=True)  # columnas visibles en orden
    page_size = models.PositiveSmallIntegerField(null=True, blank=True)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.CASCADE, related_name="+")
    shared = models.BooleanField(default=False)
    roles = models.ManyToManyField("accounts.Role", blank=True, related_name="+")
    is_default = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["page", "name"]


class UserPreference(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="preferences")
    key = models.CharField(max_length=80)
    value = models.JSONField(default=dict)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["user", "key"], name="uniq_user_pref")]


class ConfigVersion(models.Model):
    """Historial versionado de toda configuración (36.18): valor completo de cada versión publicada."""

    kind = models.CharField(max_length=40)
    object_key = models.CharField(max_length=120)
    version = models.PositiveIntegerField()
    data = models.JSONField(null=True)
    reason = models.CharField("motivo", max_length=300, blank=True)
    action = models.CharField(max_length=20, default="update")  # create | update | delete | restore | import
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        constraints = [models.UniqueConstraint(fields=["kind", "object_key", "version"], name="uniq_config_version")]
