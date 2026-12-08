"""«Reparar instalación» (sección 17). Detecta y corrige sin eliminar información del laboratorio.

Si una corrección cambia datos o configuración crítica (por ejemplo, puertos), solo se aplica con
confirmación explícita (`allow_config_changes`) y después de un respaldo verificado."""
import datetime
import hashlib
import json
import os
from pathlib import Path

from . import backup, deps, images, log, network, proc, system, verify
from .errors import EngineError
from .instance import EnvFile, copy_payload, random_secret
from .paths import IS_WINDOWS, payload_dir
from .progress import Progress

STEPS = [("docker", "Docker y dependencias"), ("files", "Archivos del programa"),
         ("config", "Configuración (.env) y permisos"), ("ports", "Puertos"), ("images", "Imágenes"),
         ("services", "Contenedores y servicios"), ("migrations", "Migraciones pendientes"),
         ("web", "Acceso web y certificados"), ("storage", "Almacenamiento"), ("final", "Verificación final")]

REQUIRED_FILES = ("docker-compose.yml", ".env.example", "backend/Dockerfile", "backend/manage.py",
                  "frontend/Dockerfile", "frontend/Caddyfile")


def _tree_hash(root):
    h = hashlib.sha256()
    for rel in REQUIRED_FILES:
        p = Path(root) / rel
        h.update(rel.encode())
        h.update(p.read_bytes() if p.is_file() else b"<faltante>")
    return h.hexdigest()


def run(inst, *, sink=None, allow_config_changes=False, new_ports=None):
    from . import install as installer

    progress = Progress(f"Reparación de {inst.name}", STEPS, sink)
    actions = []

    def act(problem, action, ok=True):
        actions.append({"problem": problem, "action": action, "ok": ok})
        progress.line(("✔ " if ok else "✖ ") + f"{problem}: {action}")

    try:
        progress.step("docker")
        d = system.docker_status()
        if not d["running"]:
            deps.ensure(progress)
            act("Docker no respondía", "se inició / instaló Docker")
        progress.step_done("docker")

        progress.step("files")
        app = inst.app_dir()
        missing = [f for f in REQUIRED_FILES if not (app / f).is_file()]
        src = payload_dir()
        same_version = (src / "backend" / "config" / "settings.py").is_file() and \
            f'"{inst.version}"' in (src / "backend" / "config" / "settings.py").read_text(encoding="utf-8")
        if missing or (same_version and _tree_hash(app) != _tree_hash(src)):
            if same_version:
                copy_payload(src, app)
                act("Archivos del programa faltantes o dañados: " + (", ".join(missing) or "contenido distinto"),
                    "se restauraron desde el paquete instalado")
            else:
                act("Archivos del programa faltantes: " + ", ".join(missing),
                    f"no hay copia de la versión {inst.version}; ejecute el instalador de esa versión", ok=False)
        progress.step_done("files")

        progress.step("config")
        env = inst.env()
        if not inst.env_path.exists():
            env = EnvFile.from_template(app / ".env.example", inst.env_path)
            act(".env no existía", "se regeneró desde la plantilla (la base de datos existente requiere su contraseña original)", ok=False)
        if not env.get("DJANGO_SECRET_KEY"):
            env.set("DJANGO_SECRET_KEY", random_secret(64))
            act("Faltaba DJANGO_SECRET_KEY", "se generó una nueva (las sesiones abiertas se cierran)")
        template = EnvFile(app / ".env.example").as_dict()
        current = env.as_dict()
        added = [k for k in template if k not in current]
        for k in added:
            env.set(k, template[k])
        if added:
            act("Faltaban variables en .env", ", ".join(added))
        expected = {"LABSTOCK_ENV_FILE": str(inst.env_path), "LABSTOCK_BACKUP_DIR": str(inst.backups_dir),
                    "LABSTOCK_CERTS_DIR": str(inst.certs_dir), "COMPOSE_PROJECT_NAME": inst.project}
        for k, v in expected.items():
            if env.get(k) != v:
                env.set(k, v)
                act(f"{k} incorrecta", "corregida")
        env.save()  # también restablece permisos restrictivos
        network.write_override(inst)
        inst.backups_dir.mkdir(parents=True, exist_ok=True)
        inst.certs_dir.mkdir(parents=True, exist_ok=True)
        if not IS_WINDOWS:
            try:
                st = os.stat(inst.backups_dir)
                if st.st_uid != 10001:
                    os.chown(inst.backups_dir, 10001, 10001)
                    act("Permisos de la carpeta de respaldos", "propietario corregido (uid 10001)")
            except OSError:
                pass
        progress.step_done("config")

        progress.step("ports")
        web_running = inst.compose().health("web").startswith("running")
        busy = [] if web_running else [p for p in (inst.http_port, inst.https_port) if not system.port_free(p)]
        if busy:
            if allow_config_changes and new_ports:
                backup.create(inst, dest_dir=inst.safety_dir, kind="antes-de-reparar", progress=progress)
                inst.data["ports"] = {"http": int(new_ports["http"]), "https": int(new_ports["https"])}
                inst.save()
                env = inst.env()
                network.apply_network(inst, env)
                env.save()
                act(f"Puertos ocupados {busy}", f"se cambiaron a {inst.data['ports']}")
            else:
                alt = system.suggest_port(busy[0] + 1)
                act(f"Puerto ocupado {busy}", f"requiere confirmación para cambiarlo (sugerido {alt})", ok=False)
        progress.step_done("ports")

        progress.step("images")
        images.ensure(inst, inst.version, progress)
        progress.step_done("images")

        progress.step("services")
        before = {s: inst.compose().health(s) for s in ("db", "redis", "backend", "worker", "web")}
        bad = [s for s, v in before.items() if not v.startswith("running") or "unhealthy" in v]
        if bad:
            inst.compose().up(on_line=progress.line)
            act("Servicios detenidos o con fallas: " + ", ".join(bad), "se iniciaron / recrearon")
        installer.wait_backend(inst, progress, 900)
        progress.step_done("services")

        progress.step("migrations")
        rc, out = inst.compose().manage("migrate", "--check", check=False)
        if rc != 0:
            inst.compose().manage("migrate", "--noinput", on_line=progress.line, timeout=1800)
            act("Migraciones pendientes", "aplicadas")
        progress.step_done("migrations")

        progress.step("web")
        res = verify.run(inst, network_check=False)
        web_ok = {c["key"]: c["ok"] for c in res["checks"]}
        if not (web_ok.get("frontend") and web_ok.get("api")):
            inst.compose().run("up", "-d", "--no-build", "--force-recreate", "web", timeout=600)
            act("La interfaz web no respondía", "se recreó el servicio web")
        if inst.data.get("https") == "files" and (inst.certs_dir / "cert.pem").is_file() and shutil_which("openssl"):
            rc, _ = proc.run(["openssl", "x509", "-checkend", str(14 * 86400), "-noout", "-in",
                              str(inst.certs_dir / "cert.pem")], check=False)
            if rc != 0:
                act("El certificado HTTPS vence en menos de 14 días o ya venció",
                    "reemplace certs/cert.pem y certs/key.pem por uno vigente", ok=False)
        progress.step_done("web")

        progress.step("storage")
        free = system.disk_free_gb(inst.root)
        if free < 2:
            act(f"Queda poco espacio en disco ({free} GB)", "libere espacio o mueva los respaldos", ok=False)
        progress.step_done("storage", f"{free} GB libres")

        progress.step("final")
        final = verify.run(inst)
        progress.step_done("final", "todo correcto" if final["ok"] else "quedan problemas")
        out = {"ok": final["ok"] and all(a["ok"] for a in actions), "actions": actions, "checks": final["checks"]}
        log.info("Reparación: " + json.dumps(actions, ensure_ascii=False))
        progress.finish(out["ok"], out)
        return out
    except EngineError as exc:
        progress.emit("error", error=exc.as_dict())
        progress.finish(False, {"actions": actions})
        raise


def shutil_which(name):
    import shutil

    return shutil.which(name)
