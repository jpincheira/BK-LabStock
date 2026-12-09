"""Configuración inicial no interactiva (la usa el instalador BK-LabStock Manager).

Lee un objeto JSON desde la entrada estándar para que la contraseña nunca aparezca en la línea de
comandos ni en la lista de procesos:

    echo '{"username": "...", "password": "...", ...}' | python manage.py labstock_setup
"""
import json
import sys

from django.core.management.base import BaseCommand, CommandError

from apps.core.maintenance import SetupError, initial_setup


class Command(BaseCommand):
    help = "Crea el administrador y la configuración del laboratorio (JSON por la entrada estándar)."

    def handle(self, *args, **options):
        try:
            data = json.loads(sys.stdin.read() or "{}")
        except ValueError:
            raise CommandError("La entrada no es un JSON válido.")
        try:
            result = initial_setup(data)
        except SetupError as exc:
            raise CommandError(str(exc))
        self.stdout.write(json.dumps(result))
