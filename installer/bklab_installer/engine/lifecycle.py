"""Iniciar, detener, reiniciar y consultar el estado de una instancia (sin depender del backend)."""
import datetime
import json
import time

from . import deps, log, proc, system
from .errors import EngineError
from .paths import IS_LINUX, IS_WINDOWS
from .progress import Progress


def ensure_docker(progress, wait=True):
    d = system.docker_status()
    if d["running"]:
        return
    if not d["installed"]:
        raise EngineError("BKL-110", "Docker no está instalado.", component="Docker",
                          solution="Ejecute «Reparar instalación» para instalarlo.")
    if IS_LINUX:
        deps.start_docker_linux(progress)
    elif IS_WINDOWS:
        deps.start_docker_desktop(progress, wait=wait)
    else:
        deps.wait_docker(progress, 300)


def start(inst, sink=None, wait_docker=False):
    p = Progress(f"Iniciar {inst.name}", [("docker", "Docker"), ("up", "Servicios"), ("health", "Aplicación")], sink)
    try:
        p.step("docker")
        if wait_docker:
            # Arranque automático: Docker Desktop puede tardar varios minutos después de iniciar sesión.
            deadline = time.time() + 900
            while not system.docker_status()["running"] and time.time() < deadline:
                time.sleep(10)
        ensure_docker(p)
        p.step_done("docker")
        p.step("up")
        inst.compose().up(on_line=p.line)
        p.step_done("up")
        p.step("health")
        from .install import wait_backend

        wait_backend(inst, p, 600)
        p.step_done("health")
        p.finish(True, {"urls": inst.urls()})
    except EngineError as exc:
        p.emit("error", error=exc.as_dict())
        p.finish(False)
        raise


def stop(inst, sink=None):
    p = Progress(f"Detener {inst.name}", [("stop", "Detención de los servicios (los datos se conservan)")], sink)
    p.step("stop")
    inst.compose().stop()
    p.step_done("stop")
    p.finish(True)


def restart(inst, sink=None, services=()):
    p = Progress(f"Reiniciar {inst.name}", [("restart", "Reinicio de servicios"), ("health", "Aplicación")], sink)
    try:
        p.step("restart")
        inst.compose().run("restart", *services, timeout=600)
        p.step_done("restart")
        p.step("health")
        from .install import wait_backend

        wait_backend(inst, p, 600)
        p.step_done("health")
        p.finish(True)
    except EngineError as exc:
        p.emit("error", error=exc.as_dict())
        p.finish(False)
        raise


def status(inst):
    """Estado resumido para el Manager y el menú de mantenimiento."""
    d = system.docker_status()
    services = {}
    started = None
    if d["running"]:
        for svc, row in inst.compose().ps().items():
            services[svc] = {"state": row.get("State"), "health": row.get("Health") or "", "status": row.get("Status")}
        cid = inst.compose().container_id("backend")
        if cid:
            started = proc.output(["docker", "inspect", "--format", "{{.State.StartedAt}}", cid])
    running = bool(services) and all(s["state"] == "running" for s in services.values()) and len(services) == 5
    healthy = running and services.get("backend", {}).get("health") == "healthy"
    overall = "funcionando" if healthy else "iniciando" if running else "detenido" if not any(
        s["state"] == "running" for s in services.values()) else "con fallas"
    if not d["running"]:
        overall = "docker detenido"
    return {"id": inst.id, "name": inst.name, "version": inst.version, "overall": overall, "docker": d,
            "services": services, "started_at": started, "urls": inst.urls(), "ports": inst.data.get("ports"),
            "last_backup": inst.data.get("last_backup"), "last_update": inst.data.get("last_update"),
            "installed_at": inst.data.get("installed_at"), "root": str(inst.root),
            "install_dir": inst.data.get("install_dir"), "autostart": inst.data.get("autostart"),
            "mode": inst.data.get("mode"), "https": inst.data.get("https"), "status": inst.data.get("status")}
