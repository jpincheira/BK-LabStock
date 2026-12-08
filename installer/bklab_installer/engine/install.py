"""Instalación completa de una instancia (sección 11). Idempotente y reanudable: cada paso consulta el
estado real antes de actuar, y el diario permite continuar tras una interrupción o un reinicio."""
import json
import os
import shutil
import time
from pathlib import Path

from . import autostart, deps, images, log, network, proc, shortcuts, system, verify
from .errors import EngineError
from .instance import EnvFile, Instance, Registry, copy_payload, now_iso, random_secret
from .paths import IS_LINUX, IS_WINDOWS, default_data_dir, default_install_dir, payload_dir, validate_dir, \
    validate_instance_id
from .progress import Journal, Progress

STEPS = [
    ("preflight", "Comprobación de requisitos"),
    ("deps", "Instalación de dependencias (Docker)"),
    ("folders", "Creación de carpetas"),
    ("config", "Configuración y credenciales internas"),
    ("program", "Copia de los archivos del programa"),
    ("images", "Imágenes Docker (carga o construcción)"),
    ("start", "Inicio de los servicios"),
    ("migrations", "Base de datos y migraciones"),
    ("admin", "Usuario administrador y datos del laboratorio"),
    ("network", "Red y firewall"),
    ("autostart", "Inicio automático"),
    ("extras", "Accesos directos y respaldos programados"),
    ("verify", "Verificación de funcionamiento"),
]

TYPE_DEFAULTS = {
    "quick": {"mode": "network", "https": "off", "autostart": True, "kind": "produccion"},
    "server": {"mode": "network", "https": "off", "autostart": True, "kind": "produccion", "open_firewall": True},
    "local": {"mode": "local", "https": "off", "autostart": True, "kind": "produccion"},
    "custom": {"kind": "produccion"},
    "demo": {"mode": "local", "https": "off", "autostart": False, "kind": "demostracion", "demo_data": True},
}

LAB_DEFAULTS = {"country": "CL", "language": "es", "timezone": "America/Santiago", "main_currency": "CLP",
                "secondary_currencies": ["USD", "EUR"], "date_format": "DD-MM-YYYY", "time_format": "24h"}


def normalize(cfg):
    """Completa la configuración con los valores recomendados y valida las entradas."""
    t = cfg.get("install_type", "quick")
    if t not in TYPE_DEFAULTS:
        raise EngineError("BKL-131", f"Tipo de instalación desconocido: {t}", component="Configuración")
    out = {**TYPE_DEFAULTS[t], **{k: v for k, v in cfg.items() if v is not None}}
    if t == "demo":
        out.setdefault("instance_id", "demo")
        out.setdefault("name", "BK-LabStock Demostración")
    out.setdefault("instance_id", "produccion")
    out.setdefault("name", "BK-LabStock Producción")
    validate_instance_id(out["instance_id"])
    out["install_dir"] = str(validate_dir(out.get("install_dir") or default_install_dir(), label="carpeta de instalación"))
    out["data_dir"] = str(validate_dir(out.get("data_dir") or default_data_dir(), label="carpeta de datos"))
    if out.get("backup_dir"):
        out["backup_dir"] = str(validate_dir(out["backup_dir"], label="carpeta de respaldos"))
    ports = out.setdefault("ports", {})
    default_http, default_https = (8090, 8453) if t == "demo" else (8080, 8443)
    ports["http"] = int(ports.get("http") or default_http)
    ports["https"] = int(ports.get("https") or default_https)
    for p in ports.values():
        if not 1 <= p <= 65535:
            raise EngineError("BKL-131", f"Puerto no válido: {p}", component="Red")
    if ports["http"] == ports["https"]:
        raise EngineError("BKL-131", "Los puertos HTTP y HTTPS deben ser distintos.", component="Red")
    if out.get("mode") not in ("local", "network", "domain"):
        out["mode"] = "network"
    if out.get("https") not in ("off", "internal", "files"):
        out["https"] = "off"
    if out["mode"] == "domain" and not out.get("domain"):
        raise EngineError("BKL-131", "Indique el nombre de dominio.", component="Red")
    for name_key in ("server_name", "domain"):
        v = out.get(name_key)
        if v and not all(c.isalnum() or c in "-." for c in v):
            raise EngineError("BKL-131", f"Nombre no válido: {v}", component="Red",
                              solution="Use solo letras, números, puntos y guiones.")
    out["lab"] = {**LAB_DEFAULTS, **(out.get("lab") or {})}
    return out


def _ports_in_use_by_instance(inst):
    """True si los puertos los ocupa la propia instancia (reinstalación o reanudación)."""
    try:
        return inst.compose().health("web").startswith("running")
    except Exception:
        return False


def preflight(cfg, progress):
    report = system.detect(cfg["install_dir"], cfg["data_dir"], ports=(), check_internet=False)
    blocking = report["blocking"]
    if blocking:
        raise EngineError("BKL-100", "El equipo no cumple requisitos obligatorios: " +
                          "; ".join(f"{r['label']}: {r['detail']}" for r in blocking), component="Requisitos",
                          solution="Revise el diagnóstico del sistema.")
    if not report["admin"]:
        raise EngineError("BKL-101", "La instalación requiere permisos de administrador.", component="Permisos",
                          solution="Vuelva a abrir el instalador y acepte la solicitud de permisos del sistema.")
    return report


def _pending_path():
    from .paths import registry_dir

    return registry_dir() / "instalacion-pendiente.json"


def save_pending(cfg):
    """Guarda las opciones elegidas (sin contraseñas ni frases de cifrado) para continuar la instalación
    después de un reinicio sin volver a preguntarlas."""
    data = json.loads(json.dumps(cfg, default=str))
    (data.get("admin") or {}).pop("password", None)
    (data.get("backups") or {}).pop("passphrase", None)
    data.pop("discard_orphan_data", None)
    try:
        from .instance import write_json

        write_json(_pending_path(), data)
    except OSError as exc:
        log.warn(f"No se pudieron guardar las opciones para reanudar: {exc}")


def load_pending():
    try:
        data = json.loads(_pending_path().read_text(encoding="utf-8"))
        return data if isinstance(data, dict) and data.get("instance_id") else None
    except (OSError, ValueError):
        return None


def clear_pending():
    try:
        _pending_path().unlink()
    except OSError:
        pass
    deps.clear_reboot_marker()


def install(cfg, sink=None, *, resume=False):
    cfg = normalize(cfg)
    version = cfg.get("version") or _payload_version()
    root = Path(cfg["data_dir"]) / "instances" / cfg["instance_id"]
    registry = Registry.load()
    existing = Instance(root)
    if existing.data.get("status") == "installed" and not resume:
        raise EngineError("BKL-131", f"La instancia «{cfg['instance_id']}» ya está instalada.", component="Instancias",
                          solution="Use el menú de mantenimiento (actualizar, reparar o desinstalar). "
                                   "No se sobrescribe una instalación existente.")
    progress = Progress(f"Instalación de {cfg['name']}", STEPS, sink)
    inst = existing if existing.data else Instance(root, {})
    log.open_file(str(root / "logs" / "instalacion.log"))
    log.add_secret((cfg.get("admin") or {}).get("password"))
    journal = None
    try:
        progress.step("preflight")
        preflight(cfg, progress)
        progress.step_done("preflight")

        progress.step("deps")
        r = deps.ensure(progress, accept_docker_license=cfg.get("accept_docker_license", False))
        progress.step_done("deps", ", ".join(r["installed"]) or "reutilizadas")

        progress.step("folders")
        _folders(inst, cfg, version)
        journal = Journal(inst, "install")
        journal.begin(version=version)
        registry.add(inst)
        progress.step_done("folders", str(root))

        progress.step("config")
        _check_orphan_volumes(inst, cfg)
        _config(inst, cfg, version)
        journal.mark("config")
        progress.step_done("config")

        progress.step("program")
        app = inst.app_dir(version)
        if not (app / "docker-compose.yml").is_file() or not journal.is_done("program"):
            copy_payload(payload_dir(), app)
        journal.mark("program")
        progress.step_done("program", str(app))

        progress.step("images")
        how = images.ensure(inst, version, progress, offline_only=cfg.get("offline", False))
        journal.mark("images")
        progress.step_done("images", how)

        progress.step("start")
        _check_ports(inst, cfg)
        inst.compose().up(on_line=progress.line)
        progress.step_done("start")

        progress.step("migrations")
        wait_backend(inst, progress, 900)
        inst.compose().manage("migrate", "--check", code="BKL-203", component="Base de datos",
                              message="Quedaron migraciones sin aplicar.")
        journal.mark("migrations")
        progress.step_done("migrations")

        progress.step("admin")
        created = create_admin(inst, cfg)
        if cfg.get("demo_data") and not journal.is_done("demo_data"):
            inst.compose().manage("seed_demo", "--admin-user", cfg["admin"]["username"], on_line=progress.line,
                                  timeout=900)
            journal.mark("demo_data")
        journal.mark("admin")
        progress.step_done("admin", "creado" if created else "ya existía")

        progress.step("network")
        if cfg["mode"] != "local" and cfg.get("open_firewall"):
            network.open_firewall(inst, progress)
            progress.step_done("network", "firewall configurado")
        else:
            progress.step_done("network", "sin cambios en el firewall")

        progress.step("autostart")
        if cfg.get("autostart"):
            autostart.enable(inst)
            progress.step_done("autostart", autostart.describe())
        else:
            autostart.disable(inst)
            progress.skip("autostart", "desactivado")

        progress.step("extras")
        notes = []
        if cfg.get("create_shortcuts", True):
            notes += shortcuts.create(inst, desktop=cfg.get("desktop_shortcuts", True))
        sched = cfg.get("backups") or {}
        if sched.get("enabled"):
            from . import backup

            backup.schedule(inst, sched)
            notes.append("respaldos programados")
        progress.step_done("extras", ", ".join(notes))

        progress.step("verify")
        result = verify.run(inst)
        if not result["ok"]:
            failed = [c for c in result["checks"] if not c["ok"] and c.get("essential", True)]
            raise EngineError("BKL-210", "La verificación posterior encontró fallas: " +
                              "; ".join(f"{c['label']}: {c['detail']}" for c in failed),
                              component="Verificación", solution="Use «Reparar instalación» o revise el registro técnico.",
                              detail=json.dumps(result, ensure_ascii=False))
        progress.step_done("verify", f"{len(result['checks'])} comprobaciones correctas")

        inst.data.update(status="installed", installed_at=inst.data.get("installed_at") or now_iso())
        inst.save()
        journal.end("done")
        clear_pending()
        out = {"instance": inst.id, "urls": inst.urls(), "version": version, "checks": result["checks"]}
        progress.finish(True, out)
        return out
    except EngineError as exc:
        log.error(f"{exc.code} {exc.message}\n{exc.detail}")
        if exc.code == "BKL-113":
            save_pending(cfg)  # el asistente continuará con estas opciones después del reinicio
        if inst.data:
            inst.data["status"] = "reboot_pending" if exc.code == "BKL-113" else "failed"
            inst.data["last_error"] = exc.as_dict()
            inst.save()
        if journal:
            journal.end("failed")
        progress.emit("error", error=exc.as_dict())
        progress.finish(False)
        raise


def _payload_version():
    from .. import _version

    return _version()


def _folders(inst, cfg, version):
    root = inst.root
    for d in (root / "config", root / "app", root / "logs", root / "tmp", root / "certs"):
        d.mkdir(parents=True, exist_ok=True)
    backups = Path(cfg.get("backup_dir") or (root / "backups"))
    backups.mkdir(parents=True, exist_ok=True)
    (root.parent.parent / "safety-backups" / cfg["instance_id"]).mkdir(parents=True, exist_ok=True)
    Path(cfg["install_dir"]).mkdir(parents=True, exist_ok=True)
    if not IS_WINDOWS:
        os.chmod(root / "config", 0o700)
        # El backend del contenedor escribe los respaldos con el usuario 10001.
        try:
            os.chown(backups, 10001, 10001)
        except OSError:
            os.chmod(backups, 0o777)
    data = inst.data
    data.update({
        "id": cfg["instance_id"], "name": cfg["name"], "kind": cfg.get("kind"), "install_type": cfg["install_type"],
        "version": version, "install_dir": cfg["install_dir"], "data_dir": cfg["data_dir"],
        "backup_dir": str(backups), "mode": cfg["mode"], "https": cfg["https"], "domain": cfg.get("domain") or "",
        "server_name": cfg.get("server_name") or "", "ports": cfg["ports"], "autostart": bool(cfg.get("autostart")),
        "lab": {k: v for k, v in cfg["lab"].items()}, "status": data.get("status") or "installing",
        "backups": cfg.get("backups") or {}, "policy": cfg.get("policy") or data.get("policy") or {},
    })
    data.setdefault("created_at", now_iso())
    inst.save()


def _config(inst, cfg, version):
    """Genera .env desde la plantilla del programa conservando las credenciales si ya existían."""
    template = payload_dir() / ".env.example"
    env = EnvFile(inst.env_path) if inst.env_path.exists() else EnvFile.from_template(template, inst.env_path)
    if not env.get("DJANGO_SECRET_KEY"):
        env.set("DJANGO_SECRET_KEY", random_secret(64))
    if not env.get("POSTGRES_PASSWORD"):
        env.set("POSTGRES_PASSWORD", random_secret(40))
    passphrase = (cfg.get("backups") or {}).get("passphrase")
    if passphrase:
        if len(passphrase) < 16:
            raise EngineError("BKL-131", "La frase de cifrado de respaldos debe tener al menos 16 caracteres.",
                              component="Respaldos")
        env.set("BACKUP_PASSPHRASE", passphrase)
    env.set("LABSTOCK_ENV", "production")
    env.set("TZ", cfg["lab"].get("timezone") or "America/Santiago")
    env.set("COMPOSE_PROJECT_NAME", inst.project)
    env.set("LABSTOCK_ENV_FILE", str(inst.env_path))
    env.set("LABSTOCK_BACKUP_DIR", str(inst.backups_dir))
    env.set("LABSTOCK_CERTS_DIR", str(inst.certs_dir))
    backend, web = images.tags(version)
    env.set("LABSTOCK_BACKEND_IMAGE", backend)
    env.set("LABSTOCK_WEB_IMAGE", web)
    if "app_backup_hour" in cfg:
        env.set("BACKUP_HOUR", int(cfg["app_backup_hour"]))
    network.apply_network(inst, env)
    env.save()
    network.write_override(inst)


def _check_orphan_volumes(inst, cfg):
    """Datos de una instalación anterior sin su configuración (contraseña de la base de datos): no se
    reutilizan a ciegas ni se borran sin autorización expresa."""
    if inst.env_path.exists():
        return
    vol = f"{inst.project}_db_data"
    rc, _ = proc.run(["docker", "volume", "inspect", vol], check=False, timeout=60)
    if rc != 0:
        return
    if cfg.get("discard_orphan_data") == f"DESCARTAR {inst.id}":
        for suffix in ("db_data", "media_data", "caddy_data", "caddy_config"):
            proc.run(["docker", "volume", "rm", "-f", f"{inst.project}_{suffix}"], check=False, timeout=120)
        log.warn(f"Se descartaron los volúmenes huérfanos de {inst.project} con autorización expresa.")
        return
    raise EngineError("BKL-131", f"Existen datos de una instalación anterior de «{inst.id}» (volumen {vol}) sin su "
                                 "archivo de configuración.", component="Instancias",
                      cause="La configuración se eliminó pero los datos se conservaron.",
                      solution="Use otro identificador de instancia, recupere el archivo .env anterior, o confirme "
                               f"expresamente descartar esos datos escribiendo «DESCARTAR {inst.id}».")


def _check_ports(inst, cfg):
    if _ports_in_use_by_instance(inst):
        return
    busy = [p for p in (inst.http_port, inst.https_port) if not system.port_free(p)]
    if busy:
        alt = system.suggest_port(busy[0] + 1, avoid=(inst.http_port, inst.https_port))
        raise EngineError("BKL-120", f"El puerto {busy[0]} está ocupado por otro programa.", component="Red",
                          cause="Otra aplicación o instancia usa ese puerto.",
                          solution=f"Elija otro puerto (por ejemplo {alt}) en «Configuración de red» y reintente.")


def wait_backend(inst, progress, seconds):
    deadline = time.time() + seconds
    last = ""
    while time.time() < deadline:
        proc.check_cancel()
        state = inst.compose().health("backend")
        if state != last:
            progress.line(f"Estado del backend: {state}")
            last = state
        if state.endswith("/healthy"):
            return True
        if state.startswith(("exited", "dead")):
            break
        cid = inst.compose().container_id("backend")
        restarts = proc.output(["docker", "inspect", "--format", "{{.RestartCount}}", cid]) if cid else ""
        if restarts.isdigit() and int(restarts) >= 3:
            progress.line(f"El backend se reinició {restarts} veces: el inicio está fallando.")
            break
        time.sleep(4)
    tail = inst.compose().logs("backend", tail=60)
    raise EngineError("BKL-202", "El backend no respondió a tiempo.", component="Backend",
                      cause="Falló el inicio o la aplicación de migraciones.", detail=tail,
                      solution="Revise el registro técnico. «Reintentar» continúa desde este paso.")


def create_admin(inst, cfg):
    admin = cfg.get("admin") or {}
    lab = cfg.get("lab") or {}
    payload = {**{k: lab.get(k) for k in ("lab_name", "institution_name", "country", "language", "timezone",
                                          "main_currency", "secondary_currencies", "date_format", "time_format")},
               "server_name": cfg.get("server_name") or "", "username": admin.get("username"),
               "password": admin.get("password"), "email": admin.get("email"),
               "first_name": admin.get("first_name", ""), "last_name": admin.get("last_name", ""),
               "load_base_catalogs": True}
    if not admin.get("password"):
        # Reanudación sin contraseña en memoria: solo es válido si el administrador ya existe.
        rc, out = inst.compose().exec("backend", "python", "-c",
                                      "import urllib.request,json;print(json.load(urllib.request.urlopen("
                                      "'http://127.0.0.1:8000/api/public-info/'))['needs_setup'])", check=False)
        if out.strip().endswith("False"):
            return False
        raise EngineError("BKL-204", "Falta la contraseña del administrador para completar la instalación.",
                          component="Administrador", solution="Vuelva a ingresar los datos del administrador.")
    rc, out = inst.compose().manage("labstock_setup", input=json.dumps(payload), check=False)
    if rc != 0:
        raise EngineError("BKL-204", "No se pudo crear el usuario administrador.", component="Administrador",
                          cause=out.strip().splitlines()[-1] if out.strip() else "",
                          solution="Revise que la contraseña cumpla los requisitos (mínimo 10 caracteres, no común).")
    try:
        return json.loads(out.strip().splitlines()[-1]).get("created", False)
    except (ValueError, IndexError):
        return False
