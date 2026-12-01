from django.apps import AppConfig


class CustomConfig(AppConfig):
    name = "apps.custom"
    verbose_name = "Personalización"
    default_auto_field = "django.db.models.BigAutoField"

    def ready(self):
        from . import signals  # noqa: F401
