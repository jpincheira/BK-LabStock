"""Verifica las credenciales de un superadministrador (para operaciones destructivas del Manager).

Entrada estándar: {"username": "...", "password": "..."}. Termina con código 0 si son válidas."""
import json
import sys

from django.core.management.base import BaseCommand, CommandError

from apps.core.maintenance import check_admin


class Command(BaseCommand):
    help = "Comprueba usuario y contraseña de un superadministrador (JSON por la entrada estándar)."

    def handle(self, *args, **options):
        try:
            data = json.loads(sys.stdin.read() or "{}")
        except ValueError:
            raise CommandError("La entrada no es un JSON válido.")
        if not check_admin(data.get("username", ""), data.get("password", "")):
            raise CommandError("Credenciales inválidas o el usuario no es administrador.")
        self.stdout.write(json.dumps({"ok": True}))
