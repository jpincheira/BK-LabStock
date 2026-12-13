from django.apps import AppConfig


class SamplesConfig(AppConfig):
    name = "apps.samples"
    verbose_name = "Almacenamiento de muestras"

    def ready(self):
        # Registra la importación de muestras en el importador común (vista previa, asignación de columnas).
        from apps.core import importer
        from .importer import SampleImporter
        importer.ENTITIES.setdefault("samples", SampleImporter)
        importer.ENTITY_PERMS.setdefault("samples", "samples.register")
