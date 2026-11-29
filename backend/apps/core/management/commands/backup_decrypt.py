import sys

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from apps.core.backups import decrypt_stream


class Command(BaseCommand):
    help = "Descifra un respaldo .enc con BACKUP_PASSPHRASE. Use «-» para entrada o salida estándar."

    def add_arguments(self, parser):
        parser.add_argument("source")
        parser.add_argument("target")

    def handle(self, source, target, **options):
        if not settings.BACKUP_PASSPHRASE:
            raise CommandError("Defina BACKUP_PASSPHRASE en .env con la frase usada al respaldar.")
        fin = sys.stdin.buffer if source == "-" else open(source, "rb")
        fout = sys.stdout.buffer if target == "-" else open(target, "wb")
        try:
            decrypt_stream(fin, fout, settings.BACKUP_PASSPHRASE)
        except ValueError as exc:
            raise CommandError(str(exc))
        finally:
            if fout is not sys.stdout.buffer:
                fout.close()
            if fin is not sys.stdin.buffer:
                fin.close()
