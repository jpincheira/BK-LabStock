"""Actualizaciones desde GitHub Releases (sección 16) con respaldo previo y reversión automática.

Origen e integridad: las descargas se hacen solo por HTTPS desde la API de GitHub del repositorio oficial;
cada archivo se compara con SHA256SUMS.txt de la misma versión y, si está configurada la llave pública
de publicación, se verifica además la firma Ed25519 de SHA256SUMS.txt. Nada descargado se ejecuta antes
de superar esas verificaciones."""
import json
import os
import shutil
import tarfile
import tempfile
import time
import urllib.request
from pathlib import Path

from .. import REPO
from . import backup, deps, images, log, proc, system, verify
from .errors import EngineError
from .instance import now_iso
from .paths import payload_dir
from .progress import Journal, Progress

API = f"https://api.github.com/repos/{REPO}/releases"
PAYLOAD_PREFIX = "BK-LabStock-Payload-v"
PUBKEY_FILE = Path(__file__).resolve().parent.parent / "release_pubkey.pem"


def _vt(v):
    try:
        return tuple(int(x) for x in str(v).lstrip("v").split("-")[0].split(".")[:3])
    except ValueError:
        return (0, 0, 0)


def _api(url):
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "BK-LabStock-Manager"}
    token = os.environ.get("BKLAB_GITHUB_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=20) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            raise EngineError("BKL-310", "No se encontraron versiones publicadas (o el repositorio es privado).",
                              component="Actualizaciones",
                              solution="Si el repositorio es privado, defina BKLAB_GITHUB_TOKEN o actualice con el "
                                       "instalador nuevo descargado manualmente.")
        raise EngineError("BKL-310", f"GitHub respondió {exc.code}.", component="Actualizaciones")
    except (OSError, ValueError) as exc:
        raise EngineError("BKL-310", "No fue posible consultar las actualizaciones.", component="Actualizaciones",
                          cause=str(exc), solution="Compruebe la conexión a Internet.")


def check(inst, include_prerelease=False):
    releases = _api(API + "?per_page=30")
    candidates = []
    for rel in releases:
        if rel.get("draft") or (rel.get("prerelease") and not include_prerelease):
            continue
        assets = {a["name"]: a["browser_download_url"] for a in rel.get("assets", [])}
        payload = next((n for n in assets if n.startswith(PAYLOAD_PREFIX) and n.endswith(".tar.gz")), None)
        if payload and "SHA256SUMS.txt" in assets:
            candidates.append({"version": rel["tag_name"].lstrip("v"), "name": rel.get("name") or rel["tag_name"],
                               "notes": rel.get("body") or "", "published": rel.get("published_at"),
                               "payload": assets[payload], "payload_name": payload, "sums": assets["SHA256SUMS.txt"],
                               "signature": assets.get("SHA256SUMS.txt.sig")})
    candidates.sort(key=lambda c: _vt(c["version"]), reverse=True)
    latest = candidates[0] if candidates else None
    result = {"installed": inst.version, "latest": latest["version"] if latest else None, "release": latest,
              "available": bool(latest and _vt(latest["version"]) > _vt(inst.version)), "checked": now_iso()}
    inst.data["update_check"] = {k: result[k] for k in ("latest", "available", "checked")}
    inst.save()
    return result


def _verify_signature(sums_path, sig_path):
    if not PUBKEY_FILE.is_file():
        return "sin llave de publicación configurada (solo SHA-256 por HTTPS)"
    if not sig_path or not Path(sig_path).is_file():
        raise EngineError("BKL-311", "La versión no incluye la firma de SHA256SUMS.txt.", component="Actualizaciones",
                          solution="No se instaló. Descargue el instalador desde la página oficial de versiones.")
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.serialization import load_pem_public_key

    key = load_pem_public_key(PUBKEY_FILE.read_bytes())
    try:
        key.verify(Path(sig_path).read_bytes(), Path(sums_path).read_bytes())
    except InvalidSignature:
        raise EngineError("BKL-311", "La firma de la versión no es válida: el origen no pudo verificarse.",
                          component="Actualizaciones", solution="No se instaló nada.")
    return "firma Ed25519 válida"


def download(release, progress):
    """Descarga y verifica la versión; devuelve la carpeta con el programa extraído."""
    work = Path(tempfile.mkdtemp(prefix="bkls-upd-"))
    sums = work / "SHA256SUMS.txt"
    deps.download(release["sums"], sums)
    sig = None
    if release.get("signature"):
        sig = work / "SHA256SUMS.txt.sig"
        deps.download(release["signature"], sig)
    origin = _verify_signature(sums, sig)
    expected = None
    for line in sums.read_text(encoding="utf-8").splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[1].lstrip("*") == release["payload_name"]:
            expected = parts[0]
    if not expected:
        raise EngineError("BKL-311", "SHA256SUMS.txt no incluye el paquete del programa.", component="Actualizaciones")
    archive = work / release["payload_name"]
    progress.line(f"Descargando {release['payload_name']}…")
    deps.download(release["payload"], archive, progress, sha256=expected)
    progress.line(f"Integridad verificada (SHA-256); origen: {origin}.")
    dest = work / "payload"
    dest.mkdir()
    with tarfile.open(archive) as tar:
        tar.extractall(dest, filter="data")
    roots = [p for p in dest.iterdir() if p.is_dir()]
    if not (dest / "docker-compose.yml").is_file() and len(roots) == 1:
        dest = roots[0]
    if not (dest / "docker-compose.yml").is_file():
        raise EngineError("BKL-311", "El paquete descargado no contiene el programa esperado.", component="Actualizaciones")
    return dest


STEPS = [("compat", "Compatibilidad y espacio disponible"), ("backup", "Respaldo previo verificado"),
         ("stop", "Detención de servicios"), ("files", "Actualización de los archivos del programa"),
         ("images", "Imágenes de la nueva versión"), ("migrate", "Inicio y migraciones"),
         ("check", "Verificación de funcionamiento"), ("cleanup", "Limpieza de versiones antiguas")]


def _payload_version(src):
    import re

    text = (Path(src) / "backend" / "config" / "settings.py").read_text(encoding="utf-8")
    m = re.search(r'^APP_VERSION\s*=\s*"([^"]+)"', text, re.M)
    return m.group(1) if m else "0.0.0"


def apply(inst, src=None, *, sink=None, release=None, allow_same=False):
    """Actualiza la instancia con el programa de `src` (carpeta) o de `release` (se descarga)."""
    from . import install as installer

    progress = Progress(f"Actualización de {inst.name}", STEPS, sink)
    journal = Journal(inst, "update")
    old_version = inst.version
    env = inst.env()
    old_images = (env.get("LABSTOCK_BACKEND_IMAGE"), env.get("LABSTOCK_WEB_IMAGE"))
    safety = None
    backend_started = False
    try:
        progress.step("compat")
        if release and not src:
            src = download(release, progress)
        src = Path(src or payload_dir())
        new_version = _payload_version(src)
        if _vt(new_version) < _vt(old_version):
            raise EngineError("BKL-310", f"La versión {new_version} es anterior a la instalada ({old_version}).",
                              component="Actualizaciones", solution="Para volver atrás restaure un respaldo.")
        if new_version == old_version and not allow_same:
            raise EngineError("BKL-310", f"La versión {new_version} ya está instalada.", component="Actualizaciones")
        d = system.docker_status()
        if not d["running"]:
            raise EngineError("BKL-110", "Docker no está en ejecución.", component="Docker",
                              solution="Inicie Docker y reintente.")
        free = system.disk_free_gb(inst.root)
        if free < 5:
            raise EngineError("BKL-102", f"Espacio insuficiente para actualizar ({free} GB libres; se requieren 5 GB).",
                              component="Disco", solution="Libere espacio y reintente.")
        journal.begin(old_version=old_version, new_version=new_version, old_images=list(old_images))
        progress.step_done("compat", f"{old_version} → {new_version}")

        progress.step("backup")
        safety = backup.create(inst, dest_dir=inst.safety_dir, kind=f"antes-de-actualizar-{new_version}",
                               progress=progress)
        journal.update(safety_backup=str(safety))
        progress.step_done("backup", safety.name)

        progress.step("stop")
        inst.compose().stop("web", "worker", "backend")
        progress.step_done("stop")

        progress.step("files")
        from .instance import copy_payload

        copy_payload(src, inst.app_dir(new_version))
        progress.step_done("files", str(inst.app_dir(new_version)))

        progress.step("images")
        backend_img, web_img = images.tags(new_version)
        env = inst.env()
        env.set("LABSTOCK_BACKEND_IMAGE", backend_img)
        env.set("LABSTOCK_WEB_IMAGE", web_img)
        env.save()
        inst.data.update(previous_version=old_version, version=new_version)
        inst.save()
        how = images.ensure(inst, new_version, progress)
        progress.step_done("images", how)

        progress.step("migrate")
        backend_started = True
        inst.compose().up(on_line=progress.line)
        installer.wait_backend(inst, progress, 900)
        inst.compose().manage("migrate", "--check", code="BKL-203", component="Base de datos")
        progress.step_done("migrate")

        progress.step("check")
        result = verify.run(inst, network_check=False)
        if not result["ok"]:
            raise EngineError("BKL-210", "La nueva versión no superó la verificación.", component="Verificación",
                              detail=json.dumps(result, ensure_ascii=False))
        rc, out = inst.compose().exec("backend", "python", "-c",
                                      "import urllib.request,json;print(json.load(urllib.request.urlopen("
                                      "'http://127.0.0.1:8000/api/public-info/'))['version'])", check=False)
        if out.strip().splitlines()[-1:] != [new_version]:
            raise EngineError("BKL-210", f"La aplicación informa la versión {out.strip()[-20:]} en vez de {new_version}.",
                              component="Verificación")
        progress.step_done("check", f"versión {new_version} en funcionamiento")

        progress.step("cleanup")
        removed = _cleanup_old_versions(inst, keep=(new_version, old_version))
        progress.step_done("cleanup", ", ".join(removed) or "nada que limpiar")
        inst.data.update(last_update=now_iso(), status="installed")
        inst.save()
        journal.end("done")
        out = {"from": old_version, "to": new_version, "safety_backup": str(safety)}
        progress.finish(True, out)
        return out
    except EngineError as exc:
        log.error(f"Actualización fallida: {exc.code} {exc.message}")
        progress.emit("error", error=exc.as_dict())
        if safety is None:
            # Falló antes del respaldo previo: todavía no se había modificado nada.
            journal.end("failed")
            progress.finish(False)
            raise
        try:
            rollback(inst, old_version, old_images, safety if backend_started else None, progress)
            journal.end("rolled_back")
        except EngineError as exc2:
            journal.end("rollback_failed")
            progress.finish(False)
            raise EngineError("BKL-313", "La actualización falló y la reversión automática también falló.",
                              component="Actualizaciones", detail=f"{exc.message}\n{exc2.message}\n{exc2.detail}",
                              solution=f"Restaure manualmente el respaldo {safety} desde «Respaldos».")
        progress.finish(False)
        raise EngineError("BKL-312", f"La actualización falló ({exc.message}); se volvió a la versión {old_version} "
                                     "con los datos previos.", component="Actualizaciones", detail=exc.detail,
                          solution="Revise el registro técnico antes de reintentar.")


def _restore_version(inst, old_version, old_images):
    env = inst.env()
    env.set("LABSTOCK_BACKEND_IMAGE", old_images[0])
    env.set("LABSTOCK_WEB_IMAGE", old_images[1])
    env.save()
    inst.data["version"] = old_version
    inst.save()


def rollback(inst, old_version, old_images, safety, progress):
    """Vuelve al programa y las imágenes anteriores; si la versión nueva alcanzó a iniciar (y pudo migrar
    la base de datos), restaura además el respaldo previo, que es compatible con la versión anterior."""
    from . import install as installer

    progress.message(f"Revirtiendo a la versión {old_version}…", "warning")
    try:
        inst.compose().stop("web", "worker", "backend")
    except EngineError:
        pass
    _restore_version(inst, old_version, old_images)
    if safety:
        backup.restore(inst, safety, sink=progress.sink, skip_safety=True)
    else:
        inst.compose().up(on_line=progress.line)
        installer.wait_backend(inst, progress, 600)
    progress.message(f"Reversión completada: versión {old_version} en funcionamiento.", "warning")


def _cleanup_old_versions(inst, keep):
    removed = []
    app_root = inst.root / "app"
    for d in app_root.iterdir() if app_root.is_dir() else []:
        if d.is_dir() and d.name not in keep:
            shutil.rmtree(d, ignore_errors=True)
            from .instance import Registry

            used = set()
            for other in Registry.load().instances():
                used.update(other.compose().images())
            images.remove_version(d.name, keep_used_by=used)
            removed.append(d.name)
    return removed


def schedule(inst, cfg):
    """cfg: {mode: manual|notify|auto, hour}. «auto» instala; «notify» solo avisa en el Manager."""
    from .autostart import _manager_cmd, has_systemd
    from .paths import IS_LINUX, IS_WINDOWS

    inst.data["updates"] = cfg
    inst.save()
    name = f"bk-labstock-update-{inst.id}"
    if cfg.get("mode", "manual") == "manual":
        if IS_LINUX and has_systemd():
            proc.run(["systemctl", "disable", "--now", f"{name}.timer"], check=False)
        elif IS_WINDOWS:
            proc.run(["schtasks", "/Delete", "/F", "/TN", f"BK-LabStock\\Actualizar {inst.id}"], check=False)
        return
    cmd = _manager_cmd("update", "--instance", inst.id, "--scheduled")
    hour = int(cfg.get("hour", 3))
    if IS_LINUX and has_systemd():
        Path(f"/etc/systemd/system/{name}.service").write_text(
            f"[Unit]\nDescription=Actualización de BK-LabStock ({inst.name})\n\n[Service]\nType=oneshot\n"
            f"ExecStart={' '.join(cmd)}\n", encoding="utf-8")
        Path(f"/etc/systemd/system/{name}.timer").write_text(
            f"[Unit]\nDescription=Búsqueda programada de actualizaciones de BK-LabStock\n\n[Timer]\n"
            f"OnCalendar=Sun *-*-* {hour:02d}:00:00\nPersistent=true\n\n[Install]\nWantedBy=timers.target\n",
            encoding="utf-8")
        proc.run(["systemctl", "daemon-reload"], check=False)
        proc.run(["systemctl", "enable", "--now", f"{name}.timer"], check=False)
    elif IS_WINDOWS:
        tr = " ".join(f'"{c}"' if " " in c else c for c in cmd)
        proc.run(["schtasks", "/Create", "/F", "/TN", f"BK-LabStock\\Actualizar {inst.id}", "/SC", "WEEKLY", "/D",
                  "SUN", "/ST", f"{hour:02d}:00", "/RL", "HIGHEST", "/RU", "SYSTEM", "/TR", tr], check=False)


def scheduled_run(inst, sink=None):
    cfg = inst.data.get("updates", {})
    info = check(inst)
    if not info["available"]:
        return {"action": "none", **info}
    if cfg.get("mode") == "auto":
        return apply(inst, release=info["release"], sink=sink)
    return {"action": "notified", **info}
