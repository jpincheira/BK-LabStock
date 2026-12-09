"""Desinstalación (sección 20). Solo toca recursos de la instancia seleccionada: su proyecto Compose,
sus volúmenes (prefijo bklabstock-<id>_), sus imágenes etiquetadas que ninguna otra instancia use, sus
servicios/tareas, accesos directos y reglas de firewall. Nunca desinstala Docker, WSL2 ni otros
componentes compartidos, ni usa comandos globales de limpieza («docker system prune»)."""
import shutil
from pathlib import Path

from . import autostart, backup, images, log, network, proc, shortcuts
from .errors import EngineError
from .instance import Registry, now_iso
from .progress import Progress
from .reset import CONFIRM_DELETE_ALL, oplog, require_confirmation, require_system_admin

MODES = ("keep_data", "full", "with_backup")


def run(inst, *, mode="keep_data", delete_data=False, backup_dir=None, confirmation="", sink=None):
    """mode: keep_data (predeterminado) | full | with_backup. `delete_data` solo aplica a full/with_backup."""
    require_system_admin()
    if mode not in MODES:
        raise EngineError("BKL-131", f"Modo de desinstalación desconocido: {mode}", component="Desinstalación")
    if mode == "keep_data":
        delete_data = False
    if delete_data:
        require_confirmation(confirmation, CONFIRM_DELETE_ALL)
    steps = [("backup", "Respaldo completo"), ("stop", "Detención y eliminación de contenedores"),
             ("services", "Servicios, tareas, accesos directos y firewall"), ("images", "Imágenes propias"),
             ("files", "Archivos de la instancia"), ("registry", "Registro de instalaciones")]
    p = Progress(f"Desinstalación de {inst.name}", steps, sink)
    result = {"mode": mode, "delete_data": delete_data}
    try:
        p.step("backup")
        if mode == "with_backup" or delete_data:
            # Respaldo obligatorio fuera de la carpeta y de los volúmenes que se eliminarán.
            dest = Path(backup_dir) if backup_dir else inst.safety_dir
            if delete_data and str(dest).startswith(str(inst.root)):
                raise EngineError("BKL-340", "La carpeta del respaldo está dentro de lo que se eliminará.",
                                  component="Desinstalación", solution="Elija otra carpeta.")
            path = backup.create(inst, dest_dir=dest, kind="antes-de-desinstalar", progress=p)
            result["backup"] = str(path)
            p.step_done("backup", str(path))
        else:
            p.skip("backup", "se conservan los datos")
        p.step("stop")
        try:
            inst.compose().down(volumes=delete_data)
        except EngineError as exc:
            log.warn(f"docker compose down: {exc.message}")
        if delete_data:
            for vol in inst.compose().volumes():
                proc.run(["docker", "volume", "rm", vol], check=False)
        p.step_done("stop", "volúmenes eliminados" if delete_data else "volúmenes conservados")
        p.step("services")
        autostart.remove(inst)
        backup.unschedule(inst)
        shortcuts.remove(inst)
        network.close_firewall(inst)
        p.step_done("services")
        p.step("images")
        if mode != "keep_data":
            used = set()
            for other in Registry.load().instances():
                if other.id != inst.id:
                    used.update(other.compose().images())
            images.remove_version(inst.version, keep_used_by=used)
            p.step_done("images")
        else:
            p.skip("images", "se conservan para reinstalar sin descargar")
        p.step("files")
        app = inst.root / "app"
        shutil.rmtree(app, ignore_errors=True)
        if mode == "keep_data":
            inst.data.update(status="uninstalled_kept_data", uninstalled_at=now_iso())
            inst.save()
            oplog(inst, "Desinstalación conservando datos (volúmenes, configuración y respaldos intactos).")
            p.step_done("files", "programa eliminado; configuración, respaldos y base de datos conservados")
        else:
            oplog(inst, f"Desinstalación completa (datos eliminados: {delete_data}).")
            keep_logs = inst.logs_dir.parent.parent.parent / "logs-desinstalaciones"
            keep_logs.mkdir(parents=True, exist_ok=True)
            if (inst.logs_dir / "operaciones.log").is_file():
                shutil.copyfile(inst.logs_dir / "operaciones.log", keep_logs / f"{inst.id}-operaciones.log")
            if delete_data:
                shutil.rmtree(inst.root, ignore_errors=True)
                if inst.backups_dir.is_dir() and not str(inst.backups_dir).startswith(str(inst.root)):
                    shutil.rmtree(inst.backups_dir, ignore_errors=True)
            else:
                # Se conservan los datos: sin la contraseña de la base de datos serían irrecuperables, por eso se
                # guarda solo el .env (permisos restringidos) junto a los datos y se elimina el resto de la configuración.
                for f in inst.config_dir.iterdir():
                    if f.name not in (".env", "instance.json"):
                        f.unlink(missing_ok=True)
                inst.data.update(status="uninstalled_kept_data", uninstalled_at=now_iso(), autostart=False,
                                 shortcuts=[], firewall_rules=[])
                inst.save()
                shutil.rmtree(inst.tmp_dir, ignore_errors=True)
            p.step_done("files")
        p.step("registry")
        if not delete_data:
            p.step_done("registry", "la instancia queda registrada para reinstalar y recuperar sus datos")
        else:
            Registry.load().remove(inst.id)
            p.step_done("registry")
        p.finish(True, result)
        return result
    except EngineError as exc:
        p.emit("error", error=exc.as_dict())
        p.finish(False, result)
        raise


def reinstall(inst, sink=None):
    """Vuelve a instalar el programa de una instancia desinstalada conservando datos (recupera los datos)."""
    from . import install as installer
    from .instance import copy_payload
    from .paths import payload_dir

    p = Progress(f"Reinstalación de {inst.name}", [("program", "Archivos del programa"), ("images", "Imágenes"),
                                                   ("start", "Servicios y datos existentes"),
                                                   ("autostart", "Inicio automático"), ("verify", "Verificación")], sink)
    try:
        from . import verify

        version = installer._payload_version()
        p.step("program")
        copy_payload(payload_dir(), inst.app_dir(version))
        env = inst.env()
        b, w = images.tags(version)
        env.set("LABSTOCK_BACKEND_IMAGE", b)
        env.set("LABSTOCK_WEB_IMAGE", w)
        env.save()
        old = inst.version
        inst.data.update(version=version, previous_version=old)
        inst.save()
        p.step_done("program")
        p.step("images")
        images.ensure(inst, version, p)
        p.step_done("images")
        p.step("start")
        inst.compose().up(on_line=p.line)
        installer.wait_backend(inst, p, 900)
        p.step_done("start")
        p.step("autostart")
        if inst.data.get("autostart"):
            autostart.enable(inst)
        shortcuts.create(inst)
        p.step_done("autostart")
        p.step("verify")
        res = verify.run(inst)
        if not res["ok"]:
            raise EngineError("BKL-210", "La reinstalación no superó la verificación.", component="Verificación")
        p.step_done("verify")
        inst.data.update(status="installed", reinstalled_at=now_iso())
        inst.save()
        p.finish(True, {"urls": inst.urls(), "version": version})
    except EngineError as exc:
        p.emit("error", error=exc.as_dict())
        p.finish(False)
        raise
