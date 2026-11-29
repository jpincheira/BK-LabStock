"""Respaldos de la base de datos y de los archivos adjuntos, con verificación de integridad,
retención y notificación de fallos. La restauración se hace con scripts/restore.sh."""
import datetime
import hashlib
import logging
import os
import subprocess
import tarfile
from pathlib import Path

from django.conf import settings
from django.contrib.auth import get_user_model
from django.utils import timezone

from .models import BackupRecord, Notification, SystemSetting

log = logging.getLogger(__name__)


def _env():
    db = settings.DATABASES["default"]
    return {**os.environ, "PGPASSWORD": db["PASSWORD"] or "", "PGHOST": db["HOST"], "PGPORT": str(db["PORT"]),
            "PGUSER": db["USER"], "PGDATABASE": db["NAME"]}


def _sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def run_backup(*, kind="manual", user=None):
    directory = Path(settings.BACKUP_DIR)
    stamp = timezone.localtime().strftime("%Y%m%d-%H%M%S")
    record = BackupRecord.objects.create(kind=kind, created_by=user, filename="pendiente")
    record.filename = f"labstock-{stamp}-{record.pk}.dump"  # el identificador evita colisiones de nombre
    record.save(update_fields=["filename"])
    path = directory / record.filename
    try:
        directory.mkdir(parents=True, exist_ok=True)
        env = _env()
        subprocess.run(["pg_dump", "-Fc", "--no-owner", "-f", str(path)], env=env, check=True, capture_output=True,
                       timeout=3600)
        # Verificación: pg_restore --list falla si el archivo está dañado o truncado.
        listing = subprocess.run(["pg_restore", "--list", str(path)], check=True, capture_output=True, timeout=600)
        if b"TABLE DATA" not in listing.stdout:
            raise RuntimeError("El respaldo no contiene datos de tablas.")
        os.chmod(path, 0o600)  # contiene todos los datos, incluidas las huellas de contraseñas
        record.size_bytes, record.sha256 = path.stat().st_size, _sha256(path)
        (directory / f"{record.filename}.sha256").write_text(f"{record.sha256}  {record.filename}\n")
        media = Path(settings.MEDIA_ROOT)
        if media.is_dir() and any(media.iterdir()):
            media_name = f"labstock-{stamp}-{record.pk}-adjuntos.tar.gz"
            with tarfile.open(directory / media_name, "w:gz") as tar:
                tar.add(media, arcname="media")
            os.chmod(directory / media_name, 0o600)
            record.media_filename = media_name
        record.status = BackupRecord.Status.OK
        record.finished_at = timezone.now()
        record.save()
        _apply_retention(directory)
    except Exception as exc:  # cualquier fallo debe quedar registrado y notificado
        detail = getattr(exc, "stderr", b"") or b""
        record.status = BackupRecord.Status.FAILED
        record.error = (f"{exc} {detail.decode(errors='replace')}").strip()[:2000]
        record.finished_at = timezone.now()
        record.save()
        log.error("Fallo de respaldo: %s", record.error)
        _notify_failure(record)
    return record


def _apply_retention(directory):
    """Elimina respaldos generados por el sistema más antiguos que el período de retención."""
    days = int(SystemSetting.get("backup_retention_days") or 0)
    if days <= 0:
        return
    limit = timezone.now() - datetime.timedelta(days=days)
    for old in BackupRecord.objects.filter(status=BackupRecord.Status.OK, created_at__lt=limit, purged=False):
        for name in (old.filename, f"{old.filename}.sha256", old.media_filename):
            if name:
                (directory / name).unlink(missing_ok=True)
        old.purged = True
        old.save(update_fields=["purged"])


def _notify_failure(record):
    User = get_user_model()
    rows = [Notification(user=u, kind="backup_failed", severity="critical", title="Falló el respaldo de la base de datos",
                         body=record.error[:500], link="/configuracion", dedupe_key=f"backup-failed:{record.pk}")
            for u in User.objects.filter(is_active=True) if u.has_code("backups.manage")]
    Notification.objects.bulk_create(rows, ignore_conflicts=True)


def verify(record):
    """Vuelve a comprobar que el archivo existe y que su huella coincide con la registrada."""
    path = Path(settings.BACKUP_DIR) / record.filename
    if not path.is_file():
        return False, "El archivo ya no existe en el directorio de respaldos."
    if _sha256(path) != record.sha256:
        return False, "La huella SHA-256 no coincide: el archivo fue modificado o está dañado."
    return True, "Archivo íntegro."
