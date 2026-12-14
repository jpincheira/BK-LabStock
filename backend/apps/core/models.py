from django.conf import settings
from django.db import models


class ImmutableError(Exception):
    """Se intentó modificar o eliminar un registro histórico inmutable."""


class ImmutableQuerySet(models.QuerySet):
    def update(self, **kwargs):
        raise ImmutableError("Los registros históricos no pueden modificarse.")

    def delete(self):
        raise ImmutableError("Los registros históricos no pueden eliminarse.")


class ImmutableModel(models.Model):
    """Base para registros de solo inserción (movimientos, auditoría)."""

    objects = ImmutableQuerySet.as_manager()

    class Meta:
        abstract = True

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ImmutableError("Los registros históricos no pueden modificarse.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ImmutableError("Los registros históricos no pueden eliminarse.")


class Section(models.Model):
    code = models.CharField("código", max_length=30, unique=True)
    name = models.CharField("nombre", max_length=120)
    parent = models.ForeignKey("self", null=True, blank=True, on_delete=models.PROTECT, related_name="children")
    cost_center = models.CharField("centro de costos", max_length=60, blank=True)
    expiry_alert_days = models.PositiveIntegerField("anticipación de alerta de vencimiento (días)", null=True, blank=True)
    alert_emails = models.TextField("correos para alertas de la sección", blank=True,
                                    help_text="Grupos de distribución u otros destinatarios, separados por coma.")
    responsibles = models.ManyToManyField(settings.AUTH_USER_MODEL, blank=True, related_name="responsible_sections")
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    custom = models.JSONField("campos personalizados", default=dict, blank=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class SystemSetting(models.Model):
    """Configuración institucional editable desde la interfaz (clave → valor JSON)."""

    key = models.CharField(max_length=80, primary_key=True)
    value = models.JSONField()
    updated_at = models.DateTimeField(auto_now=True)
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)

    DEFAULTS = {
        "app_name": "LabStock Manager",
        "lab_name": "",
        "primary_color": "#3368c6",  # azul institucional (1.5.0); antes #0f766e
        "main_currency": "CLP",
        "secondary_currencies": ["USD", "EUR"],
        "date_format": "DD-MM-YYYY",
        "timezone": "America/Santiago",
        "rotation_strategy": "FEFO",
        "expiry_alert_days": 30,
        "auto_deduct_on_scan": True,
        "duplicate_scan_seconds": 3,
        "backup_retention_days": 30,
        "setup_completed": False,
        "require_2fa": False,
        "email": {},
        "email_digest_hour": 7,
        "forecast_seasonality": True,
        # Personalización (sección 36)
        "terminology": {},  # {"Producto": "Insumo", "Lote": "Partida", ...}
        "modules": {},  # {"<clave de módulo>": {"enabled": bool, "label": str, "position": int, "roles": [códigos]}}
        "theme": {},  # {"logo", "favicon", "secondary_color", "density", "font_scale", "dark_default"}
        "section_overrides": {},  # {"<id de sección>": {"expiry_alert_days": 15, "duplicate_scan_seconds": 5, ...}}
        "language": "es",
        # Datos del instalador (BK-LabStock Manager); modificables desde Configuración.
        "institution_name": "",
        "country": "CL",
        "time_format": "24h",
        "server_name": "",
        "tours_enabled": True,
        "setup_wizard_done": False,  # asistente de puesta en marcha (tras crear el administrador)
        "webhook_allowlist": [],  # hosts autorizados para las acciones «webhook» de las automatizaciones
        # Recepción por escaneo
        "reception_duplicate_ms": 700,  # lecturas idénticas más seguidas que esto = doble lectura del lector
        "reception_gs_substitute": "",  # carácter que el lector envía en lugar del separador GS (ASCII 29)
        # 1.5.0
        "reception_purchase_without_order": "permission",  # allow | permission | deny
        # 1.7.0 — organización del laboratorio
        "storage_temperature_policy": "warn",  # warn = advertir y pedir confirmación | block = impedir el almacenamiento
        "app_icon": None,  # {"data": base64, "mime", "sha256", "width", "height", "filename"} (ver apps.custom.branding)
    }
    PUBLIC_KEYS = ("app_name", "lab_name", "primary_color", "setup_completed", "theme", "language")
    SECTION_OVERRIDABLE = ("expiry_alert_days", "duplicate_scan_seconds", "auto_deduct_on_scan", "rotation_strategy")

    @classmethod
    def get(cls, key):
        row = cls.objects.filter(pk=key).first()
        return row.value if row else cls.DEFAULTS.get(key)

    @classmethod
    def for_section(cls, key, section_id):
        """Valor efectivo para una sección: su ajuste propio si existe, si no el institucional."""
        if section_id is not None and key in cls.SECTION_OVERRIDABLE:
            override = (cls.get("section_overrides") or {}).get(str(section_id), {})
            if key in override and override[key] not in (None, ""):
                return override[key]
        return cls.get(key)

    @classmethod
    def all_values(cls):
        values = dict(cls.DEFAULTS)
        values.update({r.key: r.value for r in cls.objects.all()})
        return values

    @classmethod
    def put(cls, key, value, user=None):
        cls.objects.update_or_create(pk=key, defaults={"value": value, "updated_by": user})


class OptionList(models.Model):
    """Lista de opciones administrable (motivos de egreso, condiciones de almacenamiento, etc.)."""

    code = models.SlugField(max_length=60, unique=True)
    name = models.CharField(max_length=120)
    is_system = models.BooleanField(default=False, help_text="Lista requerida por el sistema; no puede eliminarse.")

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class OptionItem(models.Model):
    option_list = models.ForeignKey(OptionList, on_delete=models.CASCADE, related_name="items")
    code = models.SlugField(max_length=60)
    label = models.CharField(max_length=120)
    color = models.CharField(max_length=20, blank=True)
    position = models.PositiveIntegerField(default=0)
    is_default = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)
    # Comportamiento asociado a la opción (p. ej. {"disposal": true} para motivos de baja).
    behavior = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ["position", "label"]
        constraints = [models.UniqueConstraint(fields=["option_list", "code"], name="uniq_option_code_per_list")]

    def __str__(self):
        return self.label


class AuditLog(ImmutableModel):
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT)
    username = models.CharField(max_length=150, blank=True)
    action = models.CharField(max_length=60, db_index=True)
    entity = models.CharField(max_length=60, blank=True, db_index=True)
    object_id = models.CharField(max_length=64, blank=True)
    object_repr = models.CharField(max_length=255, blank=True)
    changes = models.JSONField(default=dict, blank=True)  # {campo: [anterior, nuevo]}
    detail = models.TextField(blank=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [models.Index(fields=["entity", "object_id"])]


class Notification(models.Model):
    class Severity(models.TextChoices):
        INFO = "info", "Informativa"
        WARNING = "warning", "Advertencia"
        CRITICAL = "critical", "Crítica"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="notifications")
    kind = models.CharField(max_length=40, db_index=True)
    severity = models.CharField(max_length=10, choices=Severity.choices, default=Severity.INFO)
    title = models.CharField(max_length=200)
    body = models.TextField(blank=True)
    link = models.CharField(max_length=200, blank=True)
    section = models.ForeignKey(Section, null=True, blank=True, on_delete=models.CASCADE)
    # Clave que identifica el hecho notificado: evita repetir la misma alerta al mismo usuario.
    dedupe_key = models.CharField(max_length=120)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    read_at = models.DateTimeField(null=True, blank=True)
    emailed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        constraints = [models.UniqueConstraint(fields=["user", "dedupe_key"], name="uniq_notification_per_user")]


class BackupRecord(models.Model):
    class Status(models.TextChoices):
        RUNNING = "running", "En curso"
        OK = "ok", "Correcto"
        FAILED = "failed", "Fallido"

    kind = models.CharField(max_length=10, default="manual")  # manual | scheduled
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.RUNNING)
    filename = models.CharField(max_length=120)
    media_filename = models.CharField(max_length=120, blank=True)
    size_bytes = models.BigIntegerField(default=0)
    sha256 = models.CharField(max_length=64, blank=True)
    error = models.TextField(blank=True)
    purged = models.BooleanField(default=False, help_text="Archivo eliminado por la política de retención.")
    encrypted = models.BooleanField(default=False)
    offsite_status = models.CharField(max_length=10, blank=True)  # "" (sin copia) | ok | failed
    offsite_error = models.CharField(max_length=500, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)

    class Meta:
        ordering = ["-created_at"]


class HelpArticle(models.Model):
    """Artículo de ayuda propio del laboratorio (procedimientos internos, preguntas frecuentes)."""

    class Kind(models.TextChoices):
        PROCEDURE = "procedure", "Procedimiento"
        FAQ = "faq", "Pregunta frecuente"
        TUTORIAL = "tutorial", "Tutorial"

    title = models.CharField("título", max_length=200)
    kind = models.CharField("tipo", max_length=20, choices=Kind.choices, default=Kind.PROCEDURE)
    module = models.CharField("módulo", max_length=80, blank=True, help_text="p. ej. Consumos, Ingresos")
    body = models.TextField("contenido")
    position = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)
    updated_at = models.DateTimeField(auto_now=True)
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="+")

    class Meta:
        ordering = ["module", "position", "title"]

    def __str__(self):
        return self.title


class EmailLog(models.Model):
    """Registro de cada correo enviado o fallido (sin el contenido ni credenciales)."""

    class Status(models.TextChoices):
        OK = "ok", "Enviado"
        FAILED = "failed", "Fallido"

    kind = models.CharField(max_length=40)
    to = models.CharField(max_length=1000)
    subject = models.CharField(max_length=250)
    status = models.CharField(max_length=10, choices=Status.choices)
    error = models.CharField(max_length=500, blank=True)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at", "-id"]


class SectionEmailedAlert(models.Model):
    """Alertas ya enviadas al correo de grupo de una sección (evita repetirlas)."""

    section = models.ForeignKey(Section, on_delete=models.CASCADE)
    dedupe_key = models.CharField(max_length=120)
    sent_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["section", "dedupe_key"], name="uniq_section_emailed_alert")]


class Attachment(models.Model):
    """Archivo adjunto a un registro (factura, guía, certificado de análisis, ficha técnica, imagen…).
    Se descarga solo a través de la API, que verifica el permiso sobre el registro."""

    class Entity(models.TextChoices):
        PRODUCT = "product", "Producto"
        LOT = "lot", "Lote"
        RECEIPT = "receipt", "Ingreso"
        PURCHASE_ORDER = "purchase_order", "Orden de compra"
        SUPPLIER = "supplier", "Proveedor"
        QUOTATION = "quotation", "Cotización"
        EVALUATION = "evaluation", "Evaluación de lote"
        RECORD = "record", "Registro de módulo personalizado"
        PURCHASE_REQUEST = "purchase_request", "Solicitud de compra"

    class Kind(models.TextChoices):
        INVOICE = "invoice", "Factura"
        DELIVERY_NOTE = "delivery_note", "Guía de despacho"
        COA = "coa", "Certificado de análisis"
        DATASHEET = "datasheet", "Ficha técnica / inserto"
        SDS = "sds", "Hoja de seguridad"
        IMAGE = "image", "Imagen"
        QUOTE = "quote", "Cotización"
        OTHER = "other", "Otro"

    entity = models.CharField(max_length=20, choices=Entity.choices)
    object_id = models.PositiveIntegerField()
    kind = models.CharField(max_length=20, choices=Kind.choices, default=Kind.OTHER)
    file = models.FileField(upload_to="adjuntos/%Y/%m/")
    original_name = models.CharField(max_length=200)
    content_type = models.CharField(max_length=100)
    size = models.PositiveIntegerField()
    sha256 = models.CharField(max_length=64)
    notes = models.CharField(max_length=200, blank=True)
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-uploaded_at"]
        indexes = [models.Index(fields=["entity", "object_id"])]

    def __str__(self):
        return self.original_name


class NotificationTemplate(models.Model):
    """Regla y plantilla de notificación de un evento (Administración → Plantillas de notificación).
    El asunto y el cuerpo admiten variables {{ variable }}; los destinatarios se calculan en cada envío desde
    las cuentas de usuario y las reglas de aprobación, nunca desde direcciones escritas en el código."""

    event = models.CharField("evento", max_length=60, unique=True)
    name = models.CharField("nombre", max_length=120)
    is_active = models.BooleanField("activa", default=True)
    send_internal = models.BooleanField("notificación interna", default=True)
    send_email = models.BooleanField("correo electrónico", default=True)
    # Tipos dinámicos: approvers, requester, purchasing, section_responsibles, new_approver, escalation.
    recipient_types = models.JSONField("destinatarios", default=list, blank=True)
    roles = models.ManyToManyField("accounts.Role", blank=True, related_name="+", verbose_name="roles destinatarios")
    users = models.ManyToManyField(settings.AUTH_USER_MODEL, blank=True, related_name="+",
                                   verbose_name="usuarios específicos")
    cc = models.TextField("copia (CC)", blank=True)
    bcc = models.TextField("copia oculta (CCO)", blank=True)
    subject = models.CharField("asunto", max_length=250)
    body = models.TextField("contenido")
    include_items = models.BooleanField("incluir la tabla de productos", default=True)
    severity = models.CharField(max_length=10, choices=Notification.Severity.choices, default="info")
    updated_at = models.DateTimeField(auto_now=True)
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="+")

    class Meta:
        ordering = ["id"]

    def __str__(self):
        return self.name


class OutgoingEmail(models.Model):
    """Cola de correo: cada mensaje se intenta enviar al confirmarse la transacción y, si falla, se reintenta
    con espera creciente. Un fallo nunca revierte la operación que lo originó."""

    class Status(models.TextChoices):
        QUEUED = "queued", "En cola"
        SENT = "sent", "Enviado"
        FAILED = "failed", "Fallido (reintentos agotados)"
        CANCELLED = "cancelled", "Descartado"

    kind = models.CharField(max_length=40)
    to = models.TextField()
    cc = models.TextField(blank=True)
    bcc = models.TextField(blank=True)
    subject = models.CharField(max_length=250)
    body = models.TextField()
    html = models.TextField(blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.QUEUED, db_index=True)
    attempts = models.PositiveIntegerField(default=0)
    next_attempt_at = models.DateTimeField(null=True, blank=True, db_index=True)
    last_error = models.CharField(max_length=500, blank=True)
    # Evita encolar dos veces el mismo aviso (p. ej. un doble clic o una tarea repetida).
    dedupe_key = models.CharField(max_length=160, unique=True, null=True, blank=True)
    entity = models.CharField(max_length=40, blank=True)
    object_id = models.CharField(max_length=40, blank=True)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                             related_name="+")
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    sent_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [models.Index(fields=["entity", "object_id"])]
