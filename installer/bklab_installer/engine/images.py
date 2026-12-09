"""Imágenes Docker de BK-LabStock: carga desde el paquete sin conexión o construcción local.

Las imágenes llevan la versión en la etiqueta (bk-labstock-backend:1.4.0) para que cada instancia use la
suya y una actualización fallida pueda volver a la imagen anterior, que se conserva."""
import hashlib
import json
import tarfile
from pathlib import Path

from . import log, proc
from .errors import EngineError
from .paths import offline_bundle_candidates

BACKEND = "bk-labstock-backend"
WEB = "bk-labstock-web"
THIRD_PARTY = ("postgres:17-alpine", "redis:7-alpine")


def tags(version):
    return f"{BACKEND}:{version}", f"{WEB}:{version}"


def exists(tag):
    rc, _ = proc.run(["docker", "image", "inspect", tag], check=False, timeout=60)
    return rc == 0


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _expected_sha(bundle):
    side = Path(str(bundle) + ".sha256")
    sums = bundle.parent / "SHA256SUMS.txt"
    for f in (side, sums):
        if f.is_file():
            for line in f.read_text(encoding="utf-8").splitlines():
                parts = line.split()
                if len(parts) >= 2 and parts[-1].lstrip("*") == bundle.name:
                    return parts[0]
                if len(parts) == 1 and f is side:
                    return parts[0]
    return None


def find_offline_bundle(version):
    for cand in offline_bundle_candidates():
        if f"-v{version}-" in cand.name:
            return cand
    return None


def bundle_manifest(bundle):
    with tarfile.open(bundle) as tar:
        member = tar.getmember("manifest.json")
        return json.loads(tar.extractfile(member).read().decode("utf-8"))


def load_bundle(bundle, progress):
    expected = _expected_sha(bundle)
    if not expected:
        raise EngineError("BKL-311", f"No se encontró la huella SHA-256 de {bundle.name}.", component="Imágenes",
                          solution="Copie también el archivo .sha256 o SHA256SUMS.txt junto al paquete sin conexión.")
    progress.line(f"Verificando integridad de {bundle.name}…")
    actual = sha256_file(bundle)
    if actual != expected:
        raise EngineError("BKL-311", f"El paquete sin conexión {bundle.name} está dañado (SHA-256 no coincide).",
                          component="Imágenes", solution="Vuelva a descargarlo y verifique con SHA256SUMS.txt.")
    progress.line("Huella SHA-256 verificada. Cargando imágenes en Docker…")
    proc.run(["docker", "load", "-i", str(bundle)], on_line=progress.line, timeout=3600, code="BKL-200",
             component="Imágenes", message="No fue posible cargar las imágenes del paquete sin conexión.")


def ensure(inst, version, progress, *, offline_only=False):
    """Deja disponibles las imágenes de `version`. Devuelve cómo se obtuvieron."""
    backend, web = tags(version)
    if exists(backend) and exists(web) and all(exists(t) for t in THIRD_PARTY):
        progress.line(f"Imágenes {version} ya disponibles: se reutilizan.")
        return "existentes"
    bundle = find_offline_bundle(version)
    if bundle:
        load_bundle(bundle, progress)
        if exists(backend) and exists(web):
            return "sin conexión"
        raise EngineError("BKL-200", "El paquete sin conexión no contenía las imágenes esperadas.",
                          component="Imágenes", detail=f"{backend}, {web}")
    if offline_only:
        raise EngineError("BKL-121", "No hay conexión ni paquete sin conexión para esta versión.",
                          component="Imágenes",
                          solution=f"Copie BK-LabStock-Offline-v{version}-….tar (y su .sha256) junto al instalador.")
    progress.line("Construyendo imágenes de BK-LabStock (la primera vez tarda entre 5 y 15 minutos)…")
    inst.compose(version).build(on_line=progress.line)
    for t in THIRD_PARTY:
        if not exists(t):
            proc.run(["docker", "pull", t], on_line=progress.line, timeout=1800, code="BKL-200", component="Imágenes")
    log.info(f"Imágenes construidas: {backend}, {web}")
    return "construidas"


def remove_version(version, keep_used_by=()):
    """Elimina las imágenes propias de una versión si ninguna otra instancia las usa."""
    for t in tags(version):
        if t in keep_used_by:
            continue
        proc.run(["docker", "image", "rm", t], check=False, timeout=120)
