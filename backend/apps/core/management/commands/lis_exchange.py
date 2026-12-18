"""Procesa una pasada por el directorio autorizado. Ningún destino predeterminado."""
import hashlib
import os
import tempfile
from pathlib import Path

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import IntegrityError

from apps.organization.lis import InvalidMessage, accept


def publish(path, data):
    if path.exists():
        if path.read_bytes() != data:
            raise CommandError("Conflicto de nombres en la carpeta de salida.")
        return
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        temp = Path(f.name)
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    try:
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


class Command(BaseCommand):
    help = "Piloto HL7 en carpeta compartida. Solo admite el perfil local de pruebas."

    def add_arguments(self, parser):
        parser.add_argument("--folder", required=True)
        parser.add_argument("--user", required=True)
        parser.add_argument("--send-location", help="Código de muestra para un aviso de ubicación sin consulta previa")

    def handle(self, *args, **opts):
        root = Path(opts["folder"])
        if not root.is_dir() or not root.is_absolute():
            raise CommandError("Indique una carpeta existente mediante una ruta absoluta.")
        user = get_user_model().objects.filter(username=opts["user"], is_active=True).first()
        if not user or not all(user.has_code(p) for p in ("samples.search", "samples.export")):
            raise CommandError("El usuario debe poder buscar y exportar muestras.")
        for name in ("entrada", "salida", "procesados", "rechazados"):
            p = root / name
            if p.is_symlink():
                raise CommandError("No se permiten enlaces en los directorios de intercambio.")
            p.mkdir(mode=0o700, exist_ok=True)
        if opts.get("send_location"):
            try:
                message = accept(opts["send_location"].encode("utf-8"), user, outbound=True)
            except InvalidMessage as error:
                raise CommandError(str(error)) from error
            publish(root / "salida" / ("aviso-" + message.control + ".hl7"), message.response.encode("utf-8"))
            self.stdout.write("Aviso de prueba generado.")
            return
        ok = failed = 0
        for src in sorted((root / "entrada").glob("*.hl7")):
            if src.is_symlink() or not src.is_file():
                continue
            if src.stat().st_size > 16384:
                self.stderr.write("Archivo mayor a 16 KiB omitido. Revise la entrada.")
                failed += 1
                continue
            raw = src.read_bytes()
            digest = hashlib.sha256(raw).hexdigest()
            try:
                message = accept(raw, user)
            except InvalidMessage as error:
                publish(root / "rechazados" / (digest + ".hl7"), raw)
                publish(root / "rechazados" / (digest + ".txt"), str(error).encode("utf-8"))
                failed += 1
            except IntegrityError as error:
                raise CommandError("Conflicto de registro. Reintente con un solo proceso.") from error
            else:
                publish(root / "salida" / ("respuesta-" + message.control + ".hl7"), message.response.encode("utf-8"))
                publish(root / "procesados" / (digest + ".hl7"), raw)
                ok += 1
            if src.read_bytes() == raw:
                src.unlink()
        self.stdout.write(f"Procesados {ok} · rechazados u omitidos {failed}")
