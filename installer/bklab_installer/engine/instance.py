"""Instancias de BK-LabStock (producción, pruebas, demostración…): rutas, configuración y Docker Compose.

Cada instancia es un proyecto Compose independiente («bklabstock-<id>»): contenedores, red y volúmenes
llevan ese prefijo, con su propio .env, puertos y respaldos. Ninguna operación usa comandos globales de
Docker: todo se ejecuta con el nombre de proyecto de la instancia seleccionada."""
import datetime
import json
import os
import secrets
import shutil
import string
from pathlib import Path

from . import log, proc
from .errors import EngineError
from .paths import IS_WINDOWS, registry_dir, validate_instance_id

ALNUM = string.ascii_letters + string.digits


def random_secret(n):
    return "".join(secrets.choice(ALNUM) for _ in range(n))


def now_iso():
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def protect_file(path):
    """Solo el propietario (Linux/macOS) o Administradores y SYSTEM (Windows) pueden leer el archivo."""
    path = Path(path)
    if IS_WINDOWS:
        proc.run(["icacls", str(path), "/inheritance:r", "/grant:r", "*S-1-5-32-544:F", "/grant:r", "*S-1-5-18:F"],
                 check=False, timeout=30)
    else:
        os.chmod(path, 0o600)


def write_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


# --------------------------------------------------------------------------- archivo .env

class EnvFile:
    """Lee y escribe .env conservando comentarios y orden (no ejecuta el archivo)."""

    def __init__(self, path):
        self.path = Path(path)
        self.lines = self.path.read_text(encoding="utf-8").splitlines() if self.path.exists() else []

    @classmethod
    def from_template(cls, template, path):
        env = cls(path)
        env.lines = Path(template).read_text(encoding="utf-8").splitlines()
        return env

    def get(self, key, default=None):
        value = default
        for line in self.lines:
            if line.startswith(f"{key}="):
                value = line.split("=", 1)[1]
        return value

    def set(self, key, value):
        value = "" if value is None else str(value)
        if "\n" in value or "\r" in value:
            raise EngineError("BKL-131", f"Valor no permitido para {key}.", component="Configuración")
        for i, line in enumerate(self.lines):
            if line.startswith(f"{key}="):
                self.lines[i] = f"{key}={value}"
                return
        self.lines.append(f"{key}={value}")

    def as_dict(self):
        out = {}
        for line in self.lines:
            if line and not line.lstrip().startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                out[k.strip()] = v
        return out

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text("\n".join(self.lines) + "\n", encoding="utf-8")
        protect_file(tmp)
        os.replace(tmp, self.path)
        protect_file(self.path)
        for k, v in self.as_dict().items():
            if log.SECRET_KEYS.search(k):
                log.add_secret(v)


# --------------------------------------------------------------------------- instancia

DEFAULT_POLICY = {"allow_selective_reset": True, "allow_factory_reset": True}


class Instance:
    def __init__(self, root, data=None):
        self.root = Path(root)
        self.data = data if data is not None else self._read()

    # --- archivos
    @property
    def config_dir(self):
        return self.root / "config"

    @property
    def meta_path(self):
        return self.config_dir / "instance.json"

    @property
    def env_path(self):
        return self.config_dir / ".env"

    @property
    def override_path(self):
        return self.config_dir / "compose.override.yml"

    @property
    def backups_dir(self):
        return Path(self.data.get("backup_dir") or (self.root / "backups"))

    @property
    def certs_dir(self):
        return self.root / "certs"

    @property
    def logs_dir(self):
        return self.root / "logs"

    @property
    def tmp_dir(self):
        return self.root / "tmp"

    @property
    def safety_dir(self):
        """Respaldos previos a operaciones destructivas: fuera de la carpeta de la instancia."""
        return self.root.parent.parent / "safety-backups" / self.id

    def app_dir(self, version=None):
        return self.root / "app" / (version or self.version)

    def _read(self):
        try:
            return json.loads(self.meta_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def save(self):
        write_json(self.meta_path, self.data)

    def env(self):
        return EnvFile(self.env_path)

    # --- atributos
    @property
    def id(self):
        return self.data["id"]

    @property
    def name(self):
        return self.data.get("name") or self.id

    @property
    def version(self):
        return self.data.get("version", "")

    @property
    def project(self):
        return f"bklabstock-{self.id}"

    @property
    def http_port(self):
        return int(self.data.get("ports", {}).get("http", 8080))

    @property
    def https_port(self):
        return int(self.data.get("ports", {}).get("https", 8443))

    def policy(self):
        return {**DEFAULT_POLICY, **self.data.get("policy", {})}

    def urls(self):
        """Direcciones de acceso reales de la instalación."""
        from .system import interfaces

        mode = self.data.get("mode", "network")
        https = self.data.get("https", "off") != "off"
        port = self.https_port if https else self.http_port
        scheme = "https" if https else "http"
        suffix = "" if (https and port == 443) or (not https and port == 80) else f":{port}"
        urls = [f"{scheme}://localhost{suffix}"]
        if mode != "local":
            for itf in interfaces():
                if itf.get("ipv4"):
                    urls.append(f"{scheme}://{itf['ipv4']}{suffix}")
        if self.data.get("domain"):
            urls.append(f"{scheme}://{self.data['domain']}{suffix}")
        if self.data.get("server_name") and mode != "local":
            urls.append(f"{scheme}://{self.data['server_name']}{suffix}")
        seen = []
        for u in urls:
            if u not in seen:
                seen.append(u)
        return seen

    def local_url(self):
        return self.urls()[0]

    def compose(self, version=None):
        return Compose(self, version)

    def summary(self):
        return {"id": self.id, "name": self.name, "version": self.version, "status": self.data.get("status"),
                "installed_at": self.data.get("installed_at"), "root": str(self.root),
                "install_dir": self.data.get("install_dir"), "url": self.local_url() if self.data else "",
                "last_backup": self.data.get("last_backup"), "kind": self.data.get("kind")}

    def disk_usage_mb(self):
        total = 0
        for dirpath, _, files in os.walk(self.root):
            for f in files:
                try:
                    total += os.path.getsize(os.path.join(dirpath, f))
                except OSError:
                    pass
        return round(total / 1024 / 1024, 1)


class Registry:
    def __init__(self, path, data):
        self.path = path
        self.data = data

    @classmethod
    def load(cls):
        path = registry_dir() / "registry.json"
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = {"instances": {}}
        return cls(path, data)

    def save(self):
        write_json(self.path, self.data)

    def instances(self):
        out = []
        for iid, root in self.data.get("instances", {}).items():
            inst = Instance(root)
            if inst.data.get("id"):
                out.append(inst)
        return out

    def get(self, iid):
        root = self.data.get("instances", {}).get(iid)
        if not root:
            raise EngineError("BKL-330", f"No existe la instancia «{iid}».", component="Instancias",
                              solution="Elija una instancia existente o instale una nueva.")
        inst = Instance(root)
        if not inst.data:
            raise EngineError("BKL-330", f"La instancia «{iid}» está registrada pero falta su configuración "
                                         f"({inst.meta_path}).", component="Instancias",
                              solution="Ejecute «Reparar instalación» o restaure un respaldo.")
        return inst

    def add(self, inst):
        validate_instance_id(inst.id)
        self.data.setdefault("instances", {})[inst.id] = str(inst.root)
        self.save()

    def remove(self, iid):
        self.data.get("instances", {}).pop(iid, None)
        self.save()


# --------------------------------------------------------------------------- Docker Compose

class Compose:
    SERVICES = ("db", "redis", "backend", "worker", "web")

    def __init__(self, inst, version=None):
        self.inst = inst
        self.app = inst.app_dir(version)

    def base(self):
        cmd = ["docker", "compose", "-p", self.inst.project, "--project-directory", str(self.app),
               "-f", str(self.app / "docker-compose.yml")]
        if self.inst.override_path.exists():
            cmd += ["-f", str(self.inst.override_path)]
        cmd += ["--env-file", str(self.inst.env_path)]
        return cmd

    def run(self, *args, **kw):
        kw.setdefault("component", "Docker Compose")
        return proc.run(self.base() + list(args), **kw)

    def up(self, *, services=(), on_line=None, timeout=1800):
        return self.run("up", "-d", "--no-build", "--remove-orphans", *services, on_line=on_line, timeout=timeout,
                        code="BKL-201", message="No fue posible iniciar los servicios de BK-LabStock.",
                        solution="Revise el registro técnico; ejecute «Reparar instalación».")

    def stop(self, *services, timeout=300):
        return self.run("stop", *services, timeout=timeout)

    def down(self, *, volumes=False, timeout=600):
        args = ["down", "--remove-orphans"]
        if volumes:
            args.append("--volumes")  # solo los volúmenes declarados de ESTE proyecto
        return self.run(*args, timeout=timeout)

    def build(self, on_line=None):
        return self.run("build", "--pull", on_line=on_line, timeout=3600, code="BKL-200",
                        message="Falló la construcción de las imágenes de BK-LabStock.",
                        solution="Compruebe la conexión a Internet o use el paquete sin conexión y reintente.")

    def exec(self, service, *cmd, input=None, check=True, timeout=600, **kw):
        return self.run("exec", "-T", service, *cmd, input=input, check=check, timeout=timeout, **kw)

    def manage(self, *args, input=None, check=True, timeout=600, **kw):
        return self.exec("backend", "python", "manage.py", *args, input=input, check=check, timeout=timeout, **kw)

    def ps(self):
        rc, out = self.run("ps", "--all", "--format", "json", check=False, timeout=60)
        rows = []
        for line in out.splitlines():
            line = line.strip()
            if not line.startswith(("{", "[")):
                continue
            try:
                data = json.loads(line)
            except ValueError:
                continue
            rows += data if isinstance(data, list) else [data]
        return {r.get("Service"): r for r in rows}

    def container_id(self, service):
        rc, out = self.run("ps", "-q", service, check=False, timeout=60)
        return out.strip().splitlines()[-1] if rc == 0 and out.strip() else ""

    def health(self, service):
        cid = self.container_id(service)
        if not cid:
            return "ausente"
        out = proc.output(["docker", "inspect", "--format",
                           "{{.State.Status}}/{{if .State.Health}}{{.State.Health.Status}}{{else}}-{{end}}", cid])
        return out or "desconocido"

    def logs(self, service=None, tail=200):
        args = ["logs", "--no-color", "--tail", str(tail)]
        if service:
            args.append(service)
        rc, out = self.run(*args, check=False, timeout=120)
        return out

    def volumes(self):
        out = proc.output(["docker", "volume", "ls", "-q", "--filter",
                           f"label=com.docker.compose.project={self.inst.project}"])
        return [v for v in out.splitlines() if v]

    def images(self):
        env = self.inst.env()
        return [i for i in (env.get("LABSTOCK_BACKEND_IMAGE"), env.get("LABSTOCK_WEB_IMAGE")) if i]


def copy_payload(src, dst):
    """Copia el programa (sin datos ni configuración) a la carpeta de la versión."""
    ignore = shutil.ignore_patterns(".git", ".github", "node_modules", ".venv", "__pycache__", "*.pyc", ".env",
                                    "backups", "logs", "certs", "installer", "e2e", "dist", "build",
                                    "BK-LabStock-Offline-*.tar")
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(src, dst, ignore=ignore)
