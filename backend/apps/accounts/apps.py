from django.apps import AppConfig


class AccountsConfig(AppConfig):
    name = "apps.accounts"
    verbose_name = "Usuarios y permisos"

    def ready(self):
        from . import signals  # noqa: F401
