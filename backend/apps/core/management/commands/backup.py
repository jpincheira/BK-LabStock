from django.core.management.base import BaseCommand, CommandError

from apps.core.backups import run_backup


class Command(BaseCommand):
    help = "Genera un respaldo verificado de la base de datos y de los adjuntos en BACKUP_DIR."

    def handle(self, *args, **options):
        record = run_backup(kind="manual")
        if record.status != "ok":
            raise CommandError(f"El respaldo falló: {record.error}")
        self.stdout.write(self.style.SUCCESS(
            f"Respaldo creado y verificado: {record.filename} ({record.size_bytes / 1024:.0f} KiB, "
            f"SHA-256 {record.sha256[:16]}…)"))
