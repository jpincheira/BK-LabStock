"""Reseteos por niveles (sección 18) con protección de operaciones destructivas (sección 19).

Nivel 1  configuración técnica del servidor (.env de red/HTTPS/puertos, archivo Compose adicional)
Nivel 2  preferencias de la aplicación (apariencia, terminología, vistas y tableros guardados)
Nivel 3  datos seleccionados, con análisis de dependencias (manage.py labstock_reset)
Nivel 4  restablecimiento de fábrica (base de datos y adjuntos nuevos; vuelve el asistente inicial)

Toda operación con pérdida de información exige: permisos de administrador del sistema, credenciales de
un superadministrador de BK-LabStock, respaldo previo verificado fuera de lo que se elimina, confirmación
escrita y registro en logs/operaciones.log."""
import datetime
import json
import shutil

from . import backup, log, network, proc, system
from .errors import EngineError
from .instance import EnvFile, now_iso
from .progress import Progress

CONFIRM_FACTORY = "RESETEAR BK-LABSTOCK"
CONFIRM_DATA = "RESETEAR"
CONFIRM_DELETE_ALL = "ELIMINAR TODOS LOS DATOS"


def oplog(inst, text):
    inst.logs_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    user = proc.output(["whoami"]) or "?"
    with open(inst.logs_dir / "operaciones.log", "a", encoding="utf-8") as fh:
        fh.write(f"{stamp} [{user}] {log.redact(text)}\n")
    log.info(text)


def require_system_admin():
    if not system.is_admin():
        raise EngineError("BKL-101", "Esta operación requiere permisos de administrador del sistema.",
                          component="Permisos", solution="Ejecute BK-LabStock Manager como administrador.")


def check_credentials(inst, credentials):
    if not credentials or not credentials.get("username") or not credentials.get("password"):
        raise EngineError("BKL-320", "Indique usuario y contraseña de un superadministrador de BK-LabStock.",
                          component="Autenticación")
    log.add_secret(credentials["password"])
    if not inst.compose().health("backend").startswith("running"):
        raise EngineError("BKL-320", "No se puede verificar la identidad: el backend no está en ejecución.",
                          component="Autenticación", solution="Inicie el servidor o ejecute «Reparar instalación».")
    rc, _ = inst.compose().manage("labstock_admin_check",
                                  input=json.dumps({"username": credentials["username"],
                                                    "password": credentials["password"]}), check=False)
    if rc != 0:
        oplog(inst, f"Autenticación rechazada para «{credentials['username']}».")
        raise EngineError("BKL-320", "Usuario o contraseña incorrectos, o el usuario no es administrador.",
                          component="Autenticación")


def require_confirmation(given, expected):
    if (given or "").strip() != expected:
        raise EngineError("BKL-320", f"Confirmación incorrecta. Escriba exactamente: {expected}",
                          component="Confirmación")


def _safety_backup(inst, progress, kind):
    try:
        path = backup.create(inst, dest_dir=inst.safety_dir, kind=kind, progress=progress)
        backup.verify_file(path)
        return path
    except EngineError as exc:
        raise EngineError("BKL-300", "No se pudo crear o verificar el respaldo obligatorio: la operación no se "
                                     "realizó.", component="Respaldos", detail=exc.message + "\n" + exc.detail)


# --------------------------------------------------------------------------- nivel 1

def reset_server_config(inst, sink=None):
    require_system_admin()
    p = Progress("Resetear configuración del servidor", [("save", "Copia de la configuración actual"),
                                                         ("reset", "Valores técnicos predeterminados"),
                                                         ("apply", "Aplicación y reinicio")], sink)
    try:
        p.step("save")
        stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
        inst.safety_dir.mkdir(parents=True, exist_ok=True)
        copy = inst.safety_dir / f"env-{stamp}.bak"
        shutil.copyfile(inst.env_path, copy)
        EnvFile(copy).save()  # permisos restrictivos
        p.step_done("save", str(copy))
        p.step("reset")
        old = inst.env()
        keep = {k: old.get(k) for k in ("DJANGO_SECRET_KEY", "POSTGRES_PASSWORD", "POSTGRES_DB", "POSTGRES_USER",
                                        "BACKUP_PASSPHRASE", "TZ")}
        env = EnvFile.from_template(inst.app_dir() / ".env.example", inst.env_path)
        for k, v in keep.items():
            if v:
                env.set(k, v)
        inst.data.update(mode="network", https="off", domain="", autostart=inst.data.get("autostart", True))
        inst.save()

        env.set("LABSTOCK_ENV_FILE", str(inst.env_path))
        env.set("LABSTOCK_BACKUP_DIR", str(inst.backups_dir))
        env.set("LABSTOCK_CERTS_DIR", str(inst.certs_dir))
        env.set("COMPOSE_PROJECT_NAME", inst.project)
        env.set("LABSTOCK_BACKEND_IMAGE", old.get("LABSTOCK_BACKEND_IMAGE"))
        env.set("LABSTOCK_WEB_IMAGE", old.get("LABSTOCK_WEB_IMAGE"))
        env.set("LABSTOCK_ENV", "production")
        network.apply_network(inst, env)
        env.save()
        network.write_override(inst)
        p.step_done("reset")
        p.step("apply")
        inst.compose().up(on_line=p.line)
        from .install import wait_backend

        wait_backend(inst, p, 600)
        p.step_done("apply")
        oplog(inst, "Nivel 1: configuración del servidor restablecida (copia previa en " + str(copy) + ").")
        p.finish(True, {"previous_env": str(copy), "urls": inst.urls()})
    except EngineError as exc:
        p.emit("error", error=exc.as_dict())
        p.finish(False)
        raise


# --------------------------------------------------------------------------- niveles 2 y 3

def plan(inst, level, groups=()):
    args = ["labstock_reset", "--level", str(level)]
    if level == 3:
        args += ["--groups", ",".join(groups)]
    rc, out = inst.compose().manage(*args, check=False)
    if rc != 0:
        raise EngineError("BKL-320", "No se pudo analizar el reseteo.", component="Reseteo", detail=out)
    return json.loads(out.strip().splitlines()[-1])


def list_groups(inst):
    rc, out = inst.compose().manage("labstock_reset", "--list-groups", check=False)
    if rc != 0:
        raise EngineError("BKL-320", "No se pudo obtener la lista de datos reseteables.", component="Reseteo", detail=out)
    return json.loads(out.strip().splitlines()[-1])


def reset_app(inst, level, *, groups=(), credentials=None, confirmation="", sink=None):
    require_system_admin()
    if level == 3 and not inst.policy().get("allow_selective_reset", True):
        raise EngineError("BKL-320", "La política administrativa de esta instancia desactiva el reseteo selectivo.",
                          component="Política")
    title = "Resetear preferencias" if level == 2 else "Resetear datos seleccionados"
    p = Progress(title, [("auth", "Autenticación"), ("plan", "Análisis de dependencias"),
                         ("backup", "Respaldo previo verificado"), ("apply", "Aplicación"),
                         ("log", "Registro de la operación")], sink)
    try:
        p.step("auth")
        require_confirmation(confirmation, CONFIRM_DATA)
        check_credentials(inst, credentials)
        p.step_done("auth")
        p.step("plan")
        result = plan(inst, level, groups)
        if level == 3 and not result.get("allowed"):
            raise EngineError("BKL-320", "El reseteo dejaría referencias inconsistentes: " +
                              " ".join(b["detail"] for b in result["blockers"]), component="Dependencias",
                              solution="Agregue a la selección los datos dependientes o desactívelos en la aplicación.")
        p.step_done("plan", json.dumps(result.get("counts"), ensure_ascii=False))
        p.step("backup")
        safety = _safety_backup(inst, p, f"antes-de-resetear-n{level}")
        p.step_done("backup", str(safety))
        p.step("apply")
        args = ["labstock_reset", "--level", str(level), "--apply"]
        if level == 3:
            args += ["--groups", ",".join(result["groups"])]
        rc, out = inst.compose().manage(*args, check=False)
        if rc != 0:
            raise EngineError("BKL-320", "El reseteo falló; no se modificó nada (transacción).", component="Reseteo",
                              detail=out)
        applied = json.loads(out.strip().splitlines()[-1])
        p.step_done("apply")
        p.step("log")
        oplog(inst, f"Nivel {level}: reseteo aplicado por «{credentials['username']}». Grupos: "
                    f"{','.join(result.get('groups', []))}. Registros: {json.dumps(result.get('counts'), ensure_ascii=False)}. "
                    f"Respaldo previo: {safety}")
        p.step_done("log")
        p.finish(True, {"safety_backup": str(safety), **applied})
        return applied
    except EngineError as exc:
        p.emit("error", error=exc.as_dict())
        p.finish(False)
        raise


# --------------------------------------------------------------------------- nivel 4

def factory_reset(inst, *, credentials=None, confirmation="", admin=None, sink=None, force_without_backend=False):
    """Datos operacionales y configuraciones nuevas; se conservan los archivos del programa y el .env."""
    from . import install as installer

    require_system_admin()
    if not inst.policy().get("allow_factory_reset", True):
        raise EngineError("BKL-320", "La política administrativa de esta instancia desactiva el restablecimiento "
                                     "de fábrica.", component="Política")
    p = Progress("Restablecimiento de fábrica", [("auth", "Autenticación y confirmación"),
                                                  ("backup", "Respaldo previo verificado (fuera de la instancia)"),
                                                  ("wipe", "Eliminación de la base de datos y los adjuntos"),
                                                  ("start", "Base de datos nueva y migraciones"),
                                                  ("setup", "Asistente de configuración inicial")], sink)
    try:
        p.step("auth")
        require_confirmation(confirmation, CONFIRM_FACTORY)
        check_credentials(inst, credentials)
        p.step_done("auth")
        p.step("backup")
        safety = _safety_backup(inst, p, "antes-de-restablecer-fabrica")
        p.step_done("backup", str(safety))
        p.step("wipe")
        c = inst.compose()
        c.run("down", "--remove-orphans", timeout=600)
        for vol in (f"{inst.project}_db_data", f"{inst.project}_media_data"):
            proc.run(["docker", "volume", "rm", vol], check=False, timeout=120)
        p.step_done("wipe")
        p.step("start")
        c.up(on_line=p.line)
        installer.wait_backend(inst, p, 900)
        p.step_done("start")
        p.step("setup")
        if admin:
            installer.create_admin(inst, {"admin": admin, "lab": admin.get("lab") or inst.data.get("lab", {}),
                                          "server_name": inst.data.get("server_name")})
            p.step_done("setup", "administrador creado")
        else:
            p.step_done("setup", "abra BK-LabStock: el asistente inicial pedirá crear el administrador")
        inst.data["factory_reset_at"] = now_iso()
        inst.save()
        oplog(inst, f"Nivel 4: restablecimiento de fábrica por «{credentials['username']}». Respaldo previo: {safety}")
        p.finish(True, {"safety_backup": str(safety), "urls": inst.urls()})
    except EngineError as exc:
        p.emit("error", error=exc.as_dict())
        p.finish(False)
        raise


def set_policy(inst, policy, credentials):
    require_system_admin()
    check_credentials(inst, credentials)
    inst.data["policy"] = {**inst.policy(), **{k: bool(v) for k, v in policy.items() if k in
                                               ("allow_selective_reset", "allow_factory_reset")}}
    inst.save()
    oplog(inst, f"Política de reseteo cambiada: {inst.data['policy']}")
    return inst.data["policy"]
