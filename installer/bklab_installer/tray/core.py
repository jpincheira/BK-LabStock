"""Lógica de la bandeja sin interfaz gráfica: configuración, detección del proyecto, estado y comandos seguros.

Todo comando de Docker pasa por `assert_safe`, que solo admite:
- `docker compose -p <proyecto de LabStock> ...` con subcomandos de operación (ps, up, start, stop, restart, logs),
- consultas de solo lectura filtradas por la etiqueta del proyecto (`docker ps --filter label=...`),
- `docker info`, `docker version` y `docker volume inspect <proyecto>_db_data`.
Se rechazan `down`, `rm`, `kill`, `prune`, `system`, `--volumes`/`-v` y cualquier otro proyecto."""
from __future__ import annotations

import datetime
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.request
from dataclasses import asdict, dataclass, field
from pathlib import Path

IS_WINDOWS = sys.platform == "win32"
APP_NAME = "BK-LabStock Manager — Server Tray"
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_VALUE = "BK-LabStock Server Tray"
SERVICES = ("db", "redis", "backend", "worker", "web")
# Carpetas habituales de BK-LabStock (instalación por scripts). Se elige la primera válida.
CANDIDATE_DIRS = (r"C:\BK-LabStock", r"C:\BKLab\LabStock", r"C:\BKLab\BK-LabStock")
FOREIGN_HINTS = ("inventree",)  # nombres que nunca pueden ser el proyecto de LabStock

GREEN, YELLOW, RED, GREY = "green", "yellow", "red", "grey"
# Colores pedidos: verde = operativo; amarillo = iniciando, actualizando o en mantenimiento; rojo = error o
# servicio no disponible; gris = servidor detenido.
COLOR_LABEL = {GREEN: "Servidor operativo", YELLOW: "Iniciando o en mantenimiento", RED: "Error o servicio no disponible",
               GREY: "Servidor detenido"}


class UnsafeCommand(Exception):
    """Se intentó un comando que podría afectar a otras aplicaciones o borrar datos."""


# --------------------------------------------------------------------------------------------- configuración

def config_dir() -> Path:
    base = os.environ.get("APPDATA") if IS_WINDOWS else os.environ.get("XDG_CONFIG_HOME", str(Path.home() / ".config"))
    return Path(base or Path.home()) / "BKLab" / "BK-LabStock-Tray"


@dataclass
class Config:
    install_dir: str = ""          # carpeta de BK-LabStock (instalación por scripts) — configurable, no fija
    mode: str = "auto"             # auto | scripts | engine
    instance: str = "produccion"   # instancia del Manager (modo engine)
    project: str = ""              # nombre del proyecto Docker Compose detectado y fijado
    url: str = ""                  # dirección de acceso; vacío = se deduce del puerto
    autostart_tray: bool = True
    autostart_services: bool = False
    notify_errors: bool = True
    notify_backup: bool = True
    notify_updates: bool = True
    poll_seconds: int = 15
    history: list = field(default_factory=list)  # últimas operaciones (para la ventana de administración)

    @classmethod
    def load(cls, path: Path | None = None) -> "Config":
        path = path or config_dir() / "config.json"
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return cls()
        known = {k: v for k, v in data.items() if k in cls.__dataclass_fields__}
        return cls(**known)

    def save(self, path: Path | None = None):
        path = path or config_dir() / "config.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        data = asdict(self)
        data["history"] = data["history"][-50:]
        tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, path)

    def remember(self, text: str):
        stamp = datetime.datetime.now().strftime("%d-%m-%Y %H:%M:%S")
        self.history.append(f"{stamp}  {text}")
        self.history = self.history[-50:]


# ------------------------------------------------------------------------------------------- ejecución

def _flags():
    return 0x08000000 if IS_WINDOWS else 0  # CREATE_NO_WINDOW


def run(cmd: list[str], *, cwd: str | None = None, env: dict | None = None, timeout: int = 60) -> tuple[int, str]:
    full = dict(os.environ)
    if env:
        full.update(env)
    try:
        p = subprocess.run(cmd, cwd=cwd, env=full, capture_output=True, timeout=timeout, creationflags=_flags())
    except FileNotFoundError:
        return 127, f"No se encontró el programa: {cmd[0]}"
    except subprocess.TimeoutExpired:
        return 124, "El comando no respondió a tiempo."
    out = (p.stdout or b"") + (p.stderr or b"")
    return p.returncode, out.decode("utf-8", errors="replace")


# ------------------------------------------------------------------------------- seguridad de comandos

_FORBIDDEN = {"down", "rm", "kill", "prune", "system", "rmi", "--volumes", "-v", "--rmi", "pause", "unpause"}
_ALLOWED_COMPOSE = {"ps", "up", "start", "stop", "restart", "logs", "config", "version", "ls"}


def normalize_project(name: str) -> str:
    return re.sub(r"[^a-z0-9_-]", "", (name or "").lower()).lstrip("_-")


def assert_safe(cmd: list[str], project: str):
    """Lanza UnsafeCommand si `cmd` no es una operación permitida sobre el proyecto de LabStock."""
    if not cmd or Path(cmd[0]).stem.lower() != "docker":
        raise UnsafeCommand("Solo se ejecutan comandos de Docker revisados.")
    if not project or any(h in project.lower() for h in FOREIGN_HINTS):
        raise UnsafeCommand(f"«{project}» no es un proyecto válido de BK-LabStock.")
    args = [a.lower() for a in cmd[1:]]
    if any(a in _FORBIDDEN for a in args):
        raise UnsafeCommand("Operación no permitida: podría borrar datos o afectar a otras aplicaciones.")
    if args[:1] == ["compose"]:
        if args[1:3] != ["-p", project.lower()]:
            raise UnsafeCommand("Los comandos de Compose deben indicar el proyecto de BK-LabStock.")
        sub = next((a for i, a in enumerate(args[3:]) if not a.startswith("-")
                    and (i == 0 or args[3 + i - 1] not in ("--project-directory", "-f", "--env-file"))), None)
        if sub not in _ALLOWED_COMPOSE:
            raise UnsafeCommand(f"Subcomando de Compose no permitido: {sub}.")
        return
    if args[:1] == ["ps"]:
        if f"label=com.docker.compose.project={project.lower()}" not in args:
            raise UnsafeCommand("Las consultas de contenedores deben filtrarse por el proyecto de BK-LabStock.")
        return
    if args in (["info"], ["version"]) or args[:2] == ["info", "--format"]:
        return
    if args[:2] == ["volume", "inspect"] and args[2:] == [f"{project.lower()}_db_data"]:
        return
    raise UnsafeCommand("Comando de Docker no permitido en la bandeja.")


def docker(args: list[str], project: str, **kw) -> tuple[int, str]:
    cmd = ["docker", *args]
    assert_safe(cmd, project)
    return run(cmd, **kw)


# --------------------------------------------------------------------------- destino (carpeta o instancia)

def read_env(path: Path) -> dict:
    out = {}
    try:
        for line in path.read_text(encoding="utf-8-sig").splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                k, v = line.split("=", 1)
                out[k.strip()] = v.strip()
    except OSError:
        pass
    return out


def is_labstock_dir(path: str | Path) -> bool:
    p = Path(path)
    compose = p / "docker-compose.yml"
    if not compose.is_file() or any(h in str(p).lower() for h in FOREIGN_HINTS):
        return False
    try:
        text = compose.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False
    return "LabStock" in text and "backend" in text and (p / "scripts").is_dir()


def find_install_dir(config: Config) -> str:
    if config.install_dir and is_labstock_dir(config.install_dir):
        return config.install_dir
    for d in CANDIDATE_DIRS:
        if is_labstock_dir(d):
            return d
    return ""


def _same_path(a: str, b: str) -> bool:
    def norm(x):
        try:
            x = os.path.abspath(x)
        except (TypeError, ValueError):
            pass
        return x.rstrip("\\/").lower() if IS_WINDOWS or ":" in x else x.rstrip("/")
    return bool(a and b) and norm(a) == norm(b)


def detect_project(install_dir: str, ps_rows: list[dict] | None = None) -> tuple[str, str]:
    """(proyecto, origen). Orden: COMPOSE_PROJECT_NAME de .env → contenedores creados desde ESTA carpeta →
    nombre normalizado de la carpeta (lo que usa `docker compose` por omisión)."""
    env = read_env(Path(install_dir) / ".env")
    if env.get("COMPOSE_PROJECT_NAME"):
        return env["COMPOSE_PROJECT_NAME"], ".env"
    if ps_rows is None:
        code, out = run(["docker", "ps", "-a", "--filter", "label=com.docker.compose.service=backend",
                         "--format", "{{json .Labels}}"], timeout=20)
        ps_rows = []
        if code == 0:
            for line in out.splitlines():
                try:
                    labels = json.loads(line)
                except ValueError:
                    continue
                ps_rows.append(dict(kv.split("=", 1) for kv in labels.split(",") if "=" in kv)
                               if isinstance(labels, str) else labels)
    for labels in ps_rows:
        if _same_path(labels.get("com.docker.compose.project.working_dir", ""), install_dir):
            return labels.get("com.docker.compose.project", ""), "contenedores existentes de esta carpeta"
    return normalize_project(Path(install_dir).name), "nombre de la carpeta"


@dataclass
class Target:
    """Lo que la bandeja administra: una carpeta instalada con scripts o una instancia del Manager."""

    kind: str               # scripts | engine
    project: str
    root: str               # carpeta de la instalación o de la instancia
    url: str
    backups_dir: str
    logs_dir: str
    instance: str = ""
    compose_dir: str = ""   # carpeta con docker-compose.yml

    def compose(self, *args: str) -> list[str]:
        base = ["compose", "-p", self.project]
        if self.compose_dir:
            base += ["--project-directory", self.compose_dir, "-f", str(Path(self.compose_dir) / "docker-compose.yml")]
        return [*base, *args]


def network_urls(url: str) -> list[str]:
    """Direcciones de acceso desde la red (IP del equipo con el mismo puerto)."""
    import socket
    from urllib.parse import urlparse

    u = urlparse(url)
    port = f":{u.port}" if u.port else ""
    out = []
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = info[4][0]
            if not ip.startswith("127.") and f"{u.scheme}://{ip}{port}" not in out:
                out.append(f"{u.scheme}://{ip}{port}")
    except OSError:
        pass
    return out


def url_from_env(env: dict) -> str:
    port = env.get("LABSTOCK_PORT") or "8080"
    return f"http://localhost:{port}" if port != "80" else "http://localhost"


def resolve_target(config: Config, *, registry_loader=None) -> Target | None:
    """Determina qué administrar. No crea nada ni modifica Docker."""
    mode = config.mode
    if mode in ("auto", "scripts"):
        d = find_install_dir(config)
        if d:
            project = config.project or detect_project(d)[0]
            env = read_env(Path(d) / ".env")
            return Target("scripts", normalize_project(project) or project, d, config.url or url_from_env(env),
                          str(Path(d) / "backups"), str(Path(d) / "logs"), compose_dir=d)
        if mode == "scripts":
            return None
    try:
        if registry_loader is None:
            from bklab_installer.engine.instance import Registry
            registry_loader = Registry.load
        reg = registry_loader()
        insts = reg.instances()
    except Exception:  # noqa: BLE001 - sin permisos para leer el registro o sin Manager instalado
        return None
    inst = next((i for i in insts if i.id == config.instance), insts[0] if insts else None)
    if inst is None:
        return None
    try:
        url = config.url or inst.local_url()
    except Exception:  # noqa: BLE001
        url = config.url or f"http://localhost:{inst.http_port}"
    return Target("engine", inst.project, str(inst.root), url, str(inst.backups_dir), str(inst.logs_dir),
                  instance=inst.id)


# ---------------------------------------------------------------------------------------------- estado

@dataclass
class Status:
    color: str = GREY
    docker: str = "desconocido"
    containers: list = field(default_factory=list)  # [{service, name, state, health, ports, status}]
    http_ok: bool = False
    version: str = ""
    last_backup: str = ""
    message: str = ""

    @property
    def label(self):
        return COLOR_LABEL[self.color]

    def tooltip(self, target: Target | None) -> str:
        lines = [f"BK-LabStock: {self.label}"]
        if self.version:
            lines.append(f"Versión {self.version}")
        if target:
            lines.append(target.url)
        lines.append(f"Docker: {self.docker}")
        lines.append(f"Último respaldo: {self.last_backup or 'sin registros'}")
        return "\n".join(lines)[:127]  # límite de Windows para el texto de la bandeja


def parse_ps(output: str) -> list[dict]:
    rows = []
    for line in output.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            r = json.loads(line)
        except ValueError:
            continue
        labels = r.get("Labels", "")
        if isinstance(labels, str):
            labels = dict(kv.split("=", 1) for kv in labels.split(",") if "=" in kv)
        status = r.get("Status", "")
        health = "healthy" if "(healthy)" in status else "unhealthy" if "(unhealthy)" in status else \
            "starting" if "health: starting" in status else ""
        rows.append({"service": labels.get("com.docker.compose.service", ""), "name": r.get("Names", ""),
                     "state": r.get("State", ""), "health": health, "ports": r.get("Ports", ""), "status": status})
    order = {s: i for i, s in enumerate(SERVICES)}
    return sorted(rows, key=lambda x: order.get(x["service"], 99))


def compute_color(docker_ok: bool, containers: list[dict], http_ok: bool, busy: bool = False) -> str:
    """Considera los contenedores Y la respuesta real del backend (/api/public-info/)."""
    if busy:
        return YELLOW
    if not docker_ok:
        return RED  # Docker Desktop no responde: el servicio no está disponible
    by = {c["service"]: c for c in containers}
    running = [s for s in SERVICES if by.get(s, {}).get("state") == "running"]
    if not running:
        return GREY  # contenedores detenidos (o aún no creados): servidor detenido
    backend = by.get("backend", {})
    if backend.get("health") == "starting" or any(by.get(s, {}).get("state") in ("restarting", "created")
                                                  for s in SERVICES):
        return YELLOW
    if len(running) == len(SERVICES) and backend.get("health") in ("healthy", "") and http_ok:
        return GREEN
    return RED


def last_backup(backups_dir: str) -> str:
    try:
        files = sorted(Path(backups_dir).glob("*.dump"), key=lambda p: p.stat().st_mtime, reverse=True)
    except OSError:
        return ""
    if not files:
        return ""
    return datetime.datetime.fromtimestamp(files[0].stat().st_mtime).strftime("%d-%m-%Y %H:%M")


def http_health(url: str, timeout: float = 4.0) -> tuple[bool, str]:
    try:
        req = urllib.request.Request(url.rstrip("/") + "/api/public-info/", headers={"Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout) as r:  # noqa: S310 - dirección local configurada
            data = json.loads(r.read().decode("utf-8"))
        return True, str(data.get("version", ""))
    except (urllib.error.URLError, OSError, ValueError):
        return False, ""


def collect_status(target: Target | None) -> Status:
    st = Status()
    if target is None:
        st.message = "No se encontró la instalación de BK-LabStock. Configure la carpeta en «Configuración»."
        return st
    code, _ = docker(["info", "--format", "{{.ServerVersion}}"], target.project, timeout=15)
    if code != 0:
        st.docker = "no disponible (¿Docker Desktop iniciado?)"
        st.message = "Docker Desktop no está en ejecución."
        st.color = RED
        st.last_backup = last_backup(target.backups_dir)
        return st
    st.docker = "en ejecución"
    code, out = docker(["ps", "-a", "--filter", f"label=com.docker.compose.project={target.project}",
                        "--format", "{{json .}}"], target.project, timeout=20)
    st.containers = parse_ps(out) if code == 0 else []
    st.http_ok, st.version = http_health(target.url)
    st.color = compute_color(True, st.containers, st.http_ok)
    st.last_backup = last_backup(target.backups_dir)
    if not st.containers:
        st.message = f"No hay contenedores del proyecto «{target.project}». Use «Iniciar servidor»."
    return st


# ------------------------------------------------------------------------------------------ operaciones

def powershell_script(target: Target, name: str, *, assume: str = "") -> list[str]:
    script = Path(target.root) / "scripts" / f"{name}.ps1"
    return ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script)]


def engine_exe() -> str:
    exe = Path(sys.executable)
    for cand in (exe.parent.parent / "manager" / "bk-labstock-engine.exe", exe.with_name("bk-labstock-engine.exe")):
        if cand.exists():
            return str(cand)
    return ""


def operation(target: Target, action: str) -> dict:
    """Describe cómo ejecutar una acción (sin ejecutarla). Claves: cmd, env, elevate, interactive, cwd."""
    env = {"COMPOSE_PROJECT_NAME": target.project}
    if target.kind == "scripts":
        if action == "start":
            return {"cmd": powershell_script(target, "start"), "env": env, "cwd": target.root}
        if action == "stop":
            return {"cmd": powershell_script(target, "stop"), "env": env, "cwd": target.root}
        if action == "restart":
            return {"docker": target.compose("restart"), "cwd": target.root}
        if action == "backup":
            return {"cmd": powershell_script(target, "backup"), "env": env, "cwd": target.root}
        if action == "healthcheck":
            return {"cmd": powershell_script(target, "healthcheck"), "env": env, "cwd": target.root}
        if action == "logs":
            return {"docker": target.compose("logs", "--tail", "300", "--no-color"), "cwd": target.root}
        if action == "update":  # interactivo: el script pide escribir ACTUALIZAR; se abre en una consola visible
            return {"cmd": ["powershell", "-NoExit", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                            str(Path(target.root) / "scripts" / "update.ps1")], "env": env, "cwd": target.root,
                    "interactive": True}
    else:
        exe = engine_exe()
        if action in ("start", "stop", "restart", "backup", "verify"):
            return {"cmd": [exe or "bk-labstock-engine", action, "--instance", target.instance], "elevate": True}
        if action == "healthcheck":
            return {"cmd": [exe or "bk-labstock-engine", "verify", "--instance", target.instance], "elevate": True}
        if action == "logs":
            return {"cmd": [exe or "bk-labstock-engine", "logs", "--instance", target.instance, "--tail", "300"],
                    "elevate": True}
        if action == "update":
            mgr = Path(exe).with_name("bk-labstock-manager.exe") if exe else None
            return {"cmd": [str(mgr) if mgr else "bk-labstock-manager"], "interactive": True}
    raise ValueError(f"Acción desconocida: {action}")


def execute(target: Target, action: str, timeout: int = 1800) -> tuple[int, str]:
    op = operation(target, action)
    if "docker" in op:
        return docker(op["docker"], target.project, cwd=op.get("cwd"), timeout=timeout)
    if op.get("interactive"):
        flags = 0x00000010 if IS_WINDOWS else 0  # CREATE_NEW_CONSOLE: la persona ve y confirma
        subprocess.Popen(op["cmd"], cwd=op.get("cwd"), env={**os.environ, **op.get("env", {})}, creationflags=flags)
        return 0, "Se abrió la ventana de actualización. Siga las instrucciones en pantalla."
    if op.get("elevate") and IS_WINDOWS:
        return run_elevated(op["cmd"], timeout=timeout)
    return run(op["cmd"], cwd=op.get("cwd"), env=op.get("env"), timeout=timeout)


def run_elevated(cmd: list[str], timeout: int = 1800) -> tuple[int, str]:
    """Ejecuta con permisos de administrador (UAC) y espera el resultado (instancias del Manager)."""
    import subprocess as sp

    args = " ".join(f"'{a}'" for a in cmd[1:])
    ps = (f"$p = Start-Process -FilePath '{cmd[0]}' -ArgumentList {args or '@()'} -Verb RunAs -WindowStyle Hidden "
          "-PassThru -Wait; exit $p.ExitCode")
    try:
        p = sp.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, timeout=timeout,
                   creationflags=_flags())
    except sp.TimeoutExpired:
        return 124, "La operación no terminó a tiempo."
    return p.returncode, (p.stdout + p.stderr).decode("utf-8", errors="replace")


# ------------------------------------------------------------------------------- inicio automático (HKCU)

def tray_command(exe: str | None = None) -> str:
    exe = exe or sys.executable
    return f'"{exe}" --minimized'


def set_tray_autostart(enabled: bool, exe: str | None = None) -> bool:
    """Inicio de la bandeja al iniciar sesión (clave Run del usuario; no requiere administrador)."""
    if not IS_WINDOWS:
        return False
    import winreg

    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE | winreg.KEY_QUERY_VALUE) as k:
        if enabled:
            winreg.SetValueEx(k, RUN_VALUE, 0, winreg.REG_SZ, tray_command(exe))
        else:
            try:
                winreg.DeleteValue(k, RUN_VALUE)
            except FileNotFoundError:
                pass
    return True


def tray_autostart_enabled() -> bool:
    if not IS_WINDOWS:
        return False
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            winreg.QueryValueEx(k, RUN_VALUE)
            return True
    except OSError:
        return False


DOCKER_LIMITATION = ("Docker Desktop solo se inicia después de que un usuario inicia sesión en Windows. Por eso "
                     "la bandeja y los servicios de BK-LabStock arrancan al iniciar sesión, no al encender el "
                     "equipo. Para un servidor sin sesión iniciada use Linux o configure el inicio de sesión "
                     "automático del usuario de Docker Desktop (vea el manual de la bandeja).")
