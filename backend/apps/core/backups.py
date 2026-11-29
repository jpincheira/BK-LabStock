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


# --------------------------------------------------------------------------- cifrado (AES-256-GCM)
MAGIC = b"LSBK1\n"
CHUNK = 1 << 20


def _key(passphrase, salt):
    from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

    return Scrypt(salt=salt, length=32, n=2 ** 15, r=8, p=1).derive(passphrase.encode())


def encrypt_file(src, dst, passphrase):
    """Formato: MAGIC + sal (16) + nonce (12) + texto cifrado + etiqueta GCM (16)."""
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

    salt, nonce = os.urandom(16), os.urandom(12)
    enc = Cipher(algorithms.AES(_key(passphrase, salt)), modes.GCM(nonce)).encryptor()
    with open(src, "rb") as fin, open(dst, "wb") as fout:
        fout.write(MAGIC + salt + nonce)
        for chunk in iter(lambda: fin.read(CHUNK), b""):
            fout.write(enc.update(chunk))
        fout.write(enc.finalize() + enc.tag)
    os.chmod(dst, 0o600)


def decrypt_stream(fin, fout, passphrase):
    """Descifra de `fin` a `fout` (flujos binarios). Falla si la frase es incorrecta o el archivo fue alterado."""
    from cryptography.exceptions import InvalidTag
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

    header = fin.read(len(MAGIC) + 28)
    if not header.startswith(MAGIC) or len(header) < len(MAGIC) + 28:
        raise ValueError("El archivo no es un respaldo cifrado de LabStock.")
    salt, nonce = header[len(MAGIC):len(MAGIC) + 16], header[len(MAGIC) + 16:]
    dec = Cipher(algorithms.AES(_key(passphrase, salt)), modes.GCM(nonce)).decryptor()
    tail = b""
    for chunk in iter(lambda: fin.read(CHUNK), b""):
        data = tail + chunk
        tail = data[-16:]
        if fout is not None:
            fout.write(dec.update(data[:-16]))
        else:
            dec.update(data[:-16])
    if len(tail) < 16:
        raise ValueError("Archivo cifrado incompleto.")
    try:
        last = dec.finalize_with_tag(tail)
    except InvalidTag:
        raise ValueError("Frase de cifrado incorrecta o archivo alterado.")
    if fout is not None:
        fout.write(last)


def _encrypt_in_place(directory, name, passphrase):
    encrypt_file(directory / name, directory / f"{name}.enc", passphrase)
    (directory / name).unlink()
    return f"{name}.enc"


# --------------------------------------------------------------------------- copia fuera del servidor

def _offsite_copy(record, directory):
    import shutil

    target = Path(settings.BACKUP_OFFSITE_PATH)
    try:
        if not target.is_dir():
            raise RuntimeError(f"La carpeta externa {target} no está disponible (¿está montada?).")
        for name in (record.filename, f"{record.filename}.sha256", record.media_filename):
            if not name:
                continue
            shutil.copyfile(directory / name, target / f".{name}.tmp")
            os.replace(target / f".{name}.tmp", target / name)
        if _sha256(target / record.filename) != record.sha256:
            raise RuntimeError("La huella de la copia externa no coincide con la del respaldo.")
        record.offsite_status, record.offsite_error = "ok", ""
    except Exception as exc:  # la copia externa no invalida el respaldo local, pero se notifica
        record.offsite_status, record.offsite_error = "failed", str(exc)[:500]
        log.error("Fallo de la copia externa del respaldo: %s", exc)
        _notify_failure(record, title="Falló la copia externa del respaldo", body=record.offsite_error)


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
        passphrase = settings.BACKUP_PASSPHRASE
        if passphrase:
            if len(passphrase) < 16:
                raise RuntimeError("BACKUP_PASSPHRASE debe tener al menos 16 caracteres.")
            record.filename, record.encrypted = _encrypt_in_place(directory, record.filename, passphrase), True
            path = directory / record.filename
        record.size_bytes, record.sha256 = path.stat().st_size, _sha256(path)
        (directory / f"{record.filename}.sha256").write_text(f"{record.sha256}  {record.filename}\n")
        media = Path(settings.MEDIA_ROOT)
        if media.is_dir() and any(media.iterdir()):
            media_name = f"labstock-{stamp}-{record.pk}-adjuntos.tar.gz"
            with tarfile.open(directory / media_name, "w:gz") as tar:
                tar.add(media, arcname="media")
            os.chmod(directory / media_name, 0o600)
            if passphrase:
                media_name = _encrypt_in_place(directory, media_name, passphrase)
            record.media_filename = media_name
        record.status = BackupRecord.Status.OK
        record.finished_at = timezone.now()
        if settings.BACKUP_OFFSITE_PATH:
            _offsite_copy(record, directory)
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
                if settings.BACKUP_OFFSITE_PATH and Path(settings.BACKUP_OFFSITE_PATH).is_dir():
                    (Path(settings.BACKUP_OFFSITE_PATH) / name).unlink(missing_ok=True)
        old.purged = True
        old.save(update_fields=["purged"])


def _notify_failure(record, title="Falló el respaldo de la base de datos", body=None):
    User = get_user_model()
    key = "offsite" if body is not None else "backup"
    rows = [Notification(user=u, kind="backup_failed", severity="critical", title=title,
                         body=(body if body is not None else record.error)[:500], link="/configuracion",
                         dedupe_key=f"{key}-failed:{record.pk}")
            for u in User.objects.filter(is_active=True) if u.has_code("backups.manage")]
    Notification.objects.bulk_create(rows, ignore_conflicts=True)


def verify(record):
    """Vuelve a comprobar que el archivo existe y que su huella coincide con la registrada."""
    path = Path(settings.BACKUP_DIR) / record.filename
    if not path.is_file():
        return False, "El archivo ya no existe en el directorio de respaldos."
    if _sha256(path) != record.sha256:
        return False, "La huella SHA-256 no coincide: el archivo fue modificado o está dañado."
    if record.encrypted:
        if not settings.BACKUP_PASSPHRASE:
            return True, "Huella correcta. No se comprobó el descifrado: BACKUP_PASSPHRASE no está definida."
        try:
            with open(path, "rb") as fh:
                decrypt_stream(fh, None, settings.BACKUP_PASSPHRASE)
        except ValueError as exc:
            return False, f"Huella correcta, pero no se puede descifrar: {exc}"
        return True, "Archivo íntegro y descifrable con la frase configurada."
    return True, "Archivo íntegro."
