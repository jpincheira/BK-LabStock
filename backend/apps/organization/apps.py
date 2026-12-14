from django.apps import AppConfig


class OrganizationConfig(AppConfig):
    """Organización del laboratorio (1.7.0): secciones, infraestructura física, unidades de almacenamiento y
    compartimentos compartidos por inventario y muestras. Los modelos físicos se conservan en sus tablas de 1.6.0
    (apps.samples) para no migrar datos; este módulo concentra sus reglas, su API y su revisión."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.organization"
    verbose_name = "Organización del laboratorio"
