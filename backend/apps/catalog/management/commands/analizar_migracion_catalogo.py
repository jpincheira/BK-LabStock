"""Análisis previo, de solo lectura, de la migración del catálogo a la versión 1.2.0.

Se ejecuta con la imagen nueva ANTES de aplicar las migraciones:

    docker compose build backend
    docker compose run --rm backend python manage.py analizar_migracion_catalogo

Genera una planilla en /backups (carpeta backups/ de la instalación) con lo que hará la migración y lo
que quedará para revisión manual. No modifica la base de datos.
"""
import datetime
import os

from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction

from apps.catalog.legacy import build_plan, plan_summary, plan_to_workbook


class Command(BaseCommand):
    help = "Analiza (sin modificar nada) cómo se migrará el catálogo a la versión 1.2.0 y genera un informe Excel."

    def add_arguments(self, parser):
        parser.add_argument("--salida", help="Ruta del archivo .xlsx (por defecto, en /backups o la carpeta actual).")

    def handle(self, *args, **opts):
        folder = "/backups" if os.path.isdir("/backups") and os.access("/backups", os.W_OK) else os.getcwd()
        path = opts.get("salida") or os.path.join(
            folder, f"analisis_migracion_catalogo_{datetime.datetime.now():%Y%m%d_%H%M}.xlsx")
        with transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute("SET TRANSACTION READ ONLY")
                try:
                    plan = build_plan(cursor)
                except RuntimeError as exc:
                    raise CommandError(str(exc))
        plan_to_workbook(plan, path)
        self.stdout.write("Análisis de la migración del catálogo (no se modificó la base de datos):")
        for key, value in plan_summary(plan).items():
            self.stdout.write(f"  {key}: {value}")
        self.stdout.write(self.style.SUCCESS(f"Informe: {path}"))
        if path.startswith("/backups/"):
            self.stdout.write(f"En el servidor: backups/{os.path.basename(path)}")
