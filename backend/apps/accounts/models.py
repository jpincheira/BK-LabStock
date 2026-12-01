from django.contrib.auth.models import AbstractUser
from django.db import models

from .permissions import all_permission_codes


class Role(models.Model):
    code = models.SlugField(max_length=60, unique=True)
    name = models.CharField(max_length=120)
    description = models.TextField(blank=True)
    permissions = models.JSONField(default=list, blank=True)  # lista de códigos de permiso
    is_system = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class User(AbstractUser):
    roles = models.ManyToManyField(Role, blank=True, related_name="users")
    sections = models.ManyToManyField("core.Section", blank=True, related_name="users")
    default_section = models.ForeignKey("core.Section", null=True, blank=True, on_delete=models.SET_NULL,
                                        related_name="default_users")
    all_sections = models.BooleanField("acceso a todas las secciones", default=False)
    # Segundo factor (TOTP). La clave nunca se expone en la API una vez activado; los códigos de
    # recuperación se guardan solo como huellas SHA-256.
    totp_enabled = models.BooleanField("verificación en dos pasos activa", default=False)
    totp_secret = models.CharField(max_length=64, blank=True)
    totp_last_step = models.BigIntegerField(null=True, blank=True)
    totp_recovery_hashes = models.JSONField(default=list, blank=True)

    class EmailAlerts(models.TextChoices):
        OFF = "off", "No recibir"
        IMMEDIATE = "immediate", "Al generarse (cada hora)"
        DAILY = "daily", "Resumen diario"

    email_alerts = models.CharField("alertas por correo", max_length=10, choices=EmailAlerts.choices,
                                    default=EmailAlerts.OFF)
    email_weekly_summary = models.BooleanField("resumen semanal de consumo por correo", default=False)
    # Ajustes individuales sobre los permisos heredados de los roles (36.15).
    extra_permissions = models.JSONField("permisos adicionales", default=list, blank=True)
    revoked_permissions = models.JSONField("permisos revocados", default=list, blank=True)
    custom = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ["username"]

    def perm_codes(self):
        if not hasattr(self, "_perm_codes"):
            valid = all_permission_codes()
            if self.is_superuser:
                self._perm_codes = valid
                return valid
            codes = set(self.extra_permissions or [])
            for perms in self.roles.filter(is_active=True).values_list("permissions", flat=True):
                codes.update(perms or [])
            codes -= set(self.revoked_permissions or [])
            self._perm_codes = codes & valid
        return self._perm_codes

    def has_code(self, code):
        return self.is_active and code in self.perm_codes()

    def section_ids(self):
        """IDs de secciones accesibles; None significa todas."""
        if self.is_superuser or self.all_sections:
            return None
        if not hasattr(self, "_section_ids"):
            self._section_ids = set(self.sections.values_list("id", flat=True))
        return self._section_ids

    def can_access_section(self, section_id):
        ids = self.section_ids()
        return ids is None or section_id in ids


class ApiToken(models.Model):
    """Token para integraciones (LIS, ERP, scripts). Solo se guarda su huella; la clave se muestra una vez.
    Actúa con las secciones de su usuario y únicamente con los permisos listados en `scopes`."""

    name = models.CharField(max_length=120)
    prefix = models.CharField(max_length=12, db_index=True)
    key_hash = models.CharField(max_length=64, unique=True)
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="api_tokens")
    scopes = models.JSONField(default=list)
    expires_at = models.DateTimeField(null=True, blank=True)
    last_used_at = models.DateTimeField(null=True, blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.name} ({self.prefix}…)"
