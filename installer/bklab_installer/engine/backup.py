"""Respaldos portables y restauración (sección 21).

Formato «.bklsbackup» (tar sin comprimir, portable entre Windows, Linux y macOS):
    manifest.json      versión, instancia, fecha, migraciones aplicadas, huellas SHA-256 de cada parte
    database.dump      pg_dump -Fc (formato propio de PostgreSQL, independiente del sistema operativo)
    media.tar.gz       documentos adjuntos
No incluye el archivo .env ni otras credenciales internas. Puede cifrarse (AES-256-GCM, formato LSBK1,
el mismo que usa el backend) con una frase que el usuario guarda fuera del equipo.

Nunca se copian los archivos internos de PostgreSQL en ejecución: el volcado lo produce pg_dump."""
import datetime
import hashlib
import json
import os
import shutil
import tarfile
import tempfile
import time
from pathlib import Path

from . import log, proc
from .errors import EngineError
from .instance import now_iso, write_json
from .paths import IS_LINUX, IS_WINDOWS
from .progress import Progress

EXT = ".bklsbackup"
MAGIC = b"LSBK1\n"
CHUNK = 1 << 20


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(CHUNK), b""):
            h.update(chunk)
    return h.hexdigest()


# --------------------------------------------------------------------------- cifrado (compatible con el backend)

def _key(passphrase, salt):
    from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

    return Scrypt(salt=salt, length=32, n=2 ** 15, r=8, p=1).derive(passphrase.encode())


def encrypt_file(src, dst, passphrase):
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

    salt, nonce = os.urandom(16), os.urandom(12)
    enc = Cipher(algorithms.AES(_key(passphrase, salt)), modes.GCM(nonce)).encryptor()
    with open(src, "rb") as fin, open(dst, "wb") as fout:
        fout.write(MAGIC + salt + nonce)
        for chunk in iter(lambda: fin.read(CHUNK), b""):
            fout.write(enc.update(chunk))
        fout.write(enc.finalize() + enc.tag)


def decrypt_file(src, dst, passphrase):
    from cryptography.exceptions import InvalidTag
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

    with open(src, "rb") as fin, open(dst, "wb") as fout:
        header = fin.read(len(MAGIC) + 28)
        if not header.startswith(MAGIC):
            raise EngineError("BKL-302", "El archivo no es un respaldo cifrado de BK-LabStock.", component="Respaldos")
        salt, nonce = header[len(MAGIC):len(MAGIC) + 16], header[len(MAGIC) + 16:]
        dec = Cipher(algorithms.AES(_key(passphrase, salt)), modes.GCM(nonce)).decryptor()
        tail = b""
        for chunk in iter(lambda: fin.read(CHUNK), b""):
            data = tail + chunk
            tail = data[-16:]
            fout.write(dec.update(data[:-16]))
        try:
            fout.write(dec.finalize_with_tag(tail))
        except (InvalidTag, ValueError):
            raise EngineError("BKL-302", "Frase de cifrado incorrecta o archivo alterado.", component="Respaldos",
                              solution="Use la misma frase con la que se creó el respaldo.")


# --------------------------------------------------------------------------- utilidades

def _ensure_db(inst):
    c = inst.compose()
    if not c.health("db").startswith("running"):
        c.up(services=("db",))
    for _ in range(60):
        rc, _ = c.exec("db", "sh", "-c", 'pg_isready -U "$POSTGRES_USER" -d "$POSTGRES_DB"', check=False, timeout=30)
        if rc == 0:
            return
        time.sleep(2)
    raise EngineError("BKL-300", "La base de datos no está disponible para respaldar.", component="PostgreSQL",
                      solution="Ejecute «Reparar instalación».")


def _migrations(inst):
    rc, out = inst.compose().exec("db", "sh", "-c",
                                  'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -tAc '
                                  '"select app||\'.\'||name from django_migrations order by app,name"',
                                  check=False, timeout=60)
    return [l.strip() for l in out.splitlines() if l.strip() and "." in l] if rc == 0 else []


def history_path(inst):
    return inst.backups_dir / "historial-manager.json"


def history(inst):
    try:
        return json.loads(history_path(inst).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


def _add_history(inst, entry):
    items = history(inst)
    items.insert(0, entry)
    write_json(history_path(inst), items[:500])


def _protect(path):
    if not IS_WINDOWS:
        os.chmod(path, 0o600)


# --------------------------------------------------------------------------- crear

def create(inst, *, dest_dir=None, kind="manual", passphrase=None, sink=None, progress=None, label=""):
    """Crea un respaldo verificado. Devuelve la ruta del archivo."""
    own = progress is None
    steps = [("db", "Volcado de la base de datos"), ("media", "Documentos adjuntos"),
             ("pack", "Empaquetado y huellas SHA-256"), ("check", "Verificación de integridad")]
    progress = progress or Progress(f"Respaldo de {inst.name}", steps, sink)
    dest = Path(dest_dir or inst.backups_dir)
    dest.mkdir(parents=True, exist_ok=True)
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    name = f"bklabstock-{inst.id}-{stamp}-{kind}{EXT}"
    work = Path(tempfile.mkdtemp(prefix="bkls-", dir=inst.tmp_dir if inst.tmp_dir.is_dir() else None))
    try:
        if own:
            progress.step("db")
        _ensure_db(inst)
        dump = work / "database.dump"
        proc.run_binary(inst.compose().base() + ["exec", "-T", "db", "sh", "-c",
                                                 'pg_dump -Fc --no-owner -U "$POSTGRES_USER" "$POSTGRES_DB"'],
                        stdout_path=dump, code="BKL-300", component="PostgreSQL", message="Falló pg_dump.")
        listing = proc.run_binary(inst.compose().base() + ["exec", "-T", "db", "pg_restore", "--list"],
                                  stdin_path=dump, code="BKL-301", component="PostgreSQL",
                                  message="El volcado no superó la verificación (pg_restore --list).")
        if b"TABLE DATA" not in listing:
            raise EngineError("BKL-301", "El volcado no contiene datos de tablas.", component="Respaldos")
        if own:
            progress.step_done("db", f"{dump.stat().st_size // 1024} KiB")
            progress.step("media")
        media = work / "media.tar.gz"
        proc.run_binary(inst.compose().base() + ["run", "--rm", "--no-deps", "-T", "--entrypoint", "sh", "backend",
                                                 "-c", "tar -czf - -C /app media"],
                        stdout_path=media, code="BKL-300", component="Adjuntos",
                        message="No se pudieron respaldar los documentos adjuntos.")
        if own:
            progress.step_done("media", f"{media.stat().st_size // 1024} KiB")
            progress.step("pack")
        manifest = {
            "format": "bklsbackup-1", "product": "BK-LabStock", "app_version": inst.version,
            "instance": inst.id, "instance_name": inst.name, "kind": kind, "label": label,
            "created": now_iso(), "lab": inst.data.get("lab", {}).get("lab_name", ""),
            "migrations": _migrations(inst),
            "files": {"database.dump": sha256(dump), "media.tar.gz": sha256(media)},
            "contains_secrets": False,
        }
        (work / "manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
        plain = work / name
        with tarfile.open(plain, "w") as tar:
            for part in ("manifest.json", "database.dump", "media.tar.gz"):
                tar.add(work / part, arcname=part)
        final = dest / name
        if passphrase:
            final = dest / (name + ".enc")
            encrypt_file(plain, Path(str(final) + ".tmp"), passphrase)
        else:
            shutil.copyfile(plain, Path(str(final) + ".tmp"))
        os.replace(Path(str(final) + ".tmp"), final)
        _protect(final)
        digest = sha256(final)
        Path(str(final) + ".sha256").write_text(f"{digest}  {final.name}\n", encoding="utf-8")
        if own:
            progress.step_done("pack", final.name)
            progress.step("check")
        verify_file(final, passphrase=passphrase)
        if own:
            progress.step_done("check", "SHA-256 y contenido verificados")
        entry = {"file": str(final), "created": manifest["created"], "kind": kind, "size": final.stat().st_size,
                 "sha256": digest, "version": inst.version, "encrypted": bool(passphrase), "label": label}
        if Path(dest) == inst.backups_dir:
            _add_history(inst, entry)
        inst.data["last_backup"] = manifest["created"]
        inst.save()
        log.info(f"Respaldo creado y verificado: {final}")
        if own:
            progress.finish(True, entry)
        return final
    except EngineError as exc:
        if own:
            progress.emit("error", error=exc.as_dict())
            progress.finish(False)
        raise
    finally:
        shutil.rmtree(work, ignore_errors=True)


# --------------------------------------------------------------------------- verificar

def _open_plain(path, passphrase, work):
    path = Path(path)
    if path.name.endswith(".enc"):
        if not passphrase:
            raise EngineError("BKL-302", "El respaldo está cifrado: indique la frase de cifrado.", component="Respaldos")
        plain = work / path.name[:-4]
        decrypt_file(path, plain, passphrase)
        return plain
    return path


def verify_file(path, *, passphrase=None):
    """Huella externa (.sha256), huellas internas del manifiesto y estructura. Devuelve el manifiesto."""
    path = Path(path)
    if not path.is_file():
        raise EngineError("BKL-301", f"No existe el archivo {path}.", component="Respaldos")
    side = Path(str(path) + ".sha256")
    if side.is_file():
        expected = side.read_text(encoding="utf-8").split()[0]
        if sha256(path) != expected:
            raise EngineError("BKL-301", "La huella SHA-256 no coincide: el archivo está dañado o fue modificado.",
                              component="Respaldos")
    work = Path(tempfile.mkdtemp(prefix="bkls-v-"))
    try:
        plain = _open_plain(path, passphrase, work)
        with tarfile.open(plain) as tar:
            names = tar.getnames()
            for required in ("manifest.json", "database.dump", "media.tar.gz"):
                if required not in names:
                    raise EngineError("BKL-301", f"Al respaldo le falta {required}.", component="Respaldos")
            manifest = json.loads(tar.extractfile("manifest.json").read().decode("utf-8"))
            for part, digest in manifest.get("files", {}).items():
                h = hashlib.sha256()
                f = tar.extractfile(part)
                for chunk in iter(lambda: f.read(CHUNK), b""):
                    h.update(chunk)
                if h.hexdigest() != digest:
                    raise EngineError("BKL-301", f"La parte {part} está dañada (SHA-256).", component="Respaldos")
        return manifest
    except tarfile.TarError as exc:
        raise EngineError("BKL-301", "El archivo no es un respaldo válido de BK-LabStock.", component="Respaldos",
                          detail=str(exc))
    finally:
        shutil.rmtree(work, ignore_errors=True)


def _vt(v):
    try:
        return tuple(int(x) for x in v.split(".")[:3])
    except (ValueError, AttributeError):
        return (0, 0, 0)


# --------------------------------------------------------------------------- restaurar

RESTORE_STEPS = [("verify", "Verificación del respaldo"), ("safety", "Respaldo de seguridad del estado actual"),
                 ("stop", "Detención de la aplicación"), ("db", "Restauración de la base de datos"),
                 ("media", "Restauración de documentos adjuntos"), ("start", "Inicio y migraciones"),
                 ("check", "Verificación de funcionamiento")]


def restore(inst, path, *, passphrase=None, sink=None, skip_safety=False):
    from . import install as installer, verify

    progress = Progress(f"Restauración de {inst.name}", RESTORE_STEPS, sink)
    work = Path(tempfile.mkdtemp(prefix="bkls-r-", dir=inst.tmp_dir if inst.tmp_dir.is_dir() else None))
    try:
        progress.step("verify")
        manifest = verify_file(path, passphrase=passphrase)
        if _vt(manifest.get("app_version")) > _vt(inst.version):
            raise EngineError("BKL-302", f"El respaldo es de la versión {manifest['app_version']}, más nueva que la "
                                         f"instalada ({inst.version}).", component="Restauración",
                              solution="Actualice BK-LabStock a esa versión o una posterior y vuelva a restaurar.")
        plain = _open_plain(path, passphrase, work)
        with tarfile.open(plain) as tar:
            tar.extract("database.dump", work, filter="data")
            tar.extract("media.tar.gz", work, filter="data")
        progress.step_done("verify", f"versión {manifest['app_version']}, {manifest['created']}")

        progress.step("safety")
        if skip_safety:
            progress.skip("safety", "omitido por indicación expresa")
        else:
            safety = create(inst, dest_dir=inst.safety_dir, kind="antes-de-restaurar", progress=progress)
            progress.step_done("safety", str(safety))

        progress.step("stop")
        c = inst.compose()
        c.stop("web", "worker", "backend")
        _ensure_db(inst)
        progress.step_done("stop")

        progress.step("db")
        c.exec("db", "sh", "-c", 'dropdb --force --if-exists -U "$POSTGRES_USER" "$POSTGRES_DB" && '
                                 'createdb -U "$POSTGRES_USER" "$POSTGRES_DB"', code="BKL-302", component="PostgreSQL")
        proc.run_binary(c.base() + ["exec", "-T", "db", "sh", "-c",
                                    'pg_restore --no-owner --exit-on-error -U "$POSTGRES_USER" -d "$POSTGRES_DB"'],
                        stdin_path=work / "database.dump", code="BKL-302", component="PostgreSQL",
                        message="Falló pg_restore.")
        progress.step_done("db")

        progress.step("media")
        proc.run_binary(c.base() + ["run", "--rm", "--no-deps", "-T", "--user", "root", "--entrypoint", "sh", "backend",
                                    "-c", "find /app/media -mindepth 1 -delete && tar -xzf - -C /app && "
                                          "chown -R labstock /app/media"],
                        stdin_path=work / "media.tar.gz", code="BKL-302", component="Adjuntos")
        progress.step_done("media")

        progress.step("start")
        c.up(on_line=progress.line)
        installer.wait_backend(inst, progress, 900)
        progress.step_done("start")

        progress.step("check")
        result = verify.run(inst, network_check=False)
        if not result["ok"]:
            raise EngineError("BKL-302", "La aplicación no quedó funcionando después de restaurar.",
                              component="Restauración", detail=json.dumps(result, ensure_ascii=False),
                              solution="Restaure el respaldo de seguridad creado antes de esta operación.")
        progress.step_done("check")
        log.info(f"Restauración completada desde {path}")
        out = {"restored": str(path), "manifest_version": manifest["app_version"]}
        progress.finish(True, out)
        return out
    except EngineError as exc:
        progress.emit("error", error=exc.as_dict())
        progress.finish(False)
        raise
    finally:
        shutil.rmtree(work, ignore_errors=True)


# --------------------------------------------------------------------------- programación y retención

def retention(inst, days):
    """Elimina respaldos programados más antiguos que `days` (siempre conserva el más reciente)."""
    if not days or days <= 0:
        return []
    files = sorted(inst.backups_dir.glob(f"bklabstock-{inst.id}-*-programado{EXT}*"))
    files = [f for f in files if not f.name.endswith(".sha256")]
    limit = time.time() - days * 86400
    removed = []
    for f in files[:-1]:
        if f.stat().st_mtime < limit:
            f.unlink(missing_ok=True)
            Path(str(f) + ".sha256").unlink(missing_ok=True)
            removed.append(f.name)
    return removed


def schedule(inst, cfg):
    """cfg: {enabled, frequency: daily|weekly, hour: 0-23, weekday: 0-6, retention_days}"""
    from .autostart import _manager_cmd, has_systemd

    inst.data["backups"] = {**inst.data.get("backups", {}), **cfg}
    inst.save()
    hour = int(cfg.get("hour", 1))
    weekly = cfg.get("frequency") == "weekly"
    name = f"bk-labstock-backup-{inst.id}"
    cmd = _manager_cmd("backup", "--instance", inst.id, "--scheduled")
    if not cfg.get("enabled"):
        unschedule(inst)
        return
    if IS_LINUX and has_systemd():
        days = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
        when = (f"{days[int(cfg.get('weekday', 6))]} " if weekly else "") + f"*-*-* {hour:02d}:30:00"
        Path(f"/etc/systemd/system/{name}.service").write_text(
            f"[Unit]\nDescription=Respaldo de BK-LabStock ({inst.name})\nAfter=docker.service\n\n"
            f"[Service]\nType=oneshot\nExecStart={' '.join(cmd)}\n", encoding="utf-8")
        Path(f"/etc/systemd/system/{name}.timer").write_text(
            f"[Unit]\nDescription=Respaldo programado de BK-LabStock ({inst.name})\n\n"
            f"[Timer]\nOnCalendar={when}\nPersistent=true\n\n[Install]\nWantedBy=timers.target\n", encoding="utf-8")
        proc.run(["systemctl", "daemon-reload"], check=False)
        proc.run(["systemctl", "enable", "--now", f"{name}.timer"], check=False)
    elif IS_WINDOWS:
        tr = " ".join(f'"{c}"' if " " in c else c for c in cmd)
        sched = ["/SC", "WEEKLY", "/D", "SUN"] if weekly else ["/SC", "DAILY"]
        proc.run(["schtasks", "/Create", "/F", "/TN", f"BK-LabStock\\Respaldo {inst.id}", *sched, "/ST",
                  f"{hour:02d}:30", "/RL", "HIGHEST", "/RU", "SYSTEM", "/TR", tr], check=False)
    else:
        log.warn("Programación de respaldos no disponible en este sistema; use el respaldo diario de la aplicación.")


def unschedule(inst):
    from .autostart import has_systemd

    name = f"bk-labstock-backup-{inst.id}"
    if IS_LINUX and has_systemd():
        proc.run(["systemctl", "disable", "--now", f"{name}.timer"], check=False)
        for ext in (".timer", ".service"):
            Path(f"/etc/systemd/system/{name}{ext}").unlink(missing_ok=True)
        proc.run(["systemctl", "daemon-reload"], check=False)
    elif IS_WINDOWS:
        proc.run(["schtasks", "/Delete", "/F", "/TN", f"BK-LabStock\\Respaldo {inst.id}"], check=False)


def list_backups(inst):
    """Respaldos de la carpeta de la instancia y de seguridad, del más reciente al más antiguo."""
    out = []
    for folder, origin in ((inst.backups_dir, "respaldos"), (inst.safety_dir, "seguridad")):
        if not folder.is_dir():
            continue
        for f in folder.glob(f"*{EXT}*"):
            if f.name.endswith(".sha256") or f.name.endswith(".tmp"):
                continue
            out.append({"file": str(f), "name": f.name, "size": f.stat().st_size, "origin": origin,
                        "modified": datetime.datetime.fromtimestamp(f.stat().st_mtime).isoformat(timespec="seconds"),
                        "encrypted": f.name.endswith(".enc")})
    return sorted(out, key=lambda x: x["modified"], reverse=True)
