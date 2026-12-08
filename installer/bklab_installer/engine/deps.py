"""Instalación de dependencias desde fuentes oficiales, con verificación de integridad.

- Linux: Docker Engine + Compose desde download.docker.com (llave GPG verificada por huella).
- Windows: WSL2 (wsl --install) y Docker Desktop (verificado por firma Authenticode de Docker Inc.).
- macOS: solo detección (no publicado).

Nunca se instala Python, Node, PostgreSQL, Redis ni Caddy en el anfitrión: se ejecutan en contenedores."""
import hashlib
import os
import shutil
import subprocess
import tempfile
import time
import urllib.request
from pathlib import Path

from . import log, proc, system
from .errors import EngineError
from .paths import IS_LINUX, IS_MAC, IS_WINDOWS, manager_executable

DOCKER_GPG_FINGERPRINT = "9DC858229FC7DD38854AE2D88D81803C0EBFCD88"
DOCKER_DESKTOP_URL = {
    "amd64": "https://desktop.docker.com/win/main/amd64/Docker%20Desktop%20Installer.exe",
    "arm64": "https://desktop.docker.com/win/main/arm64/Docker%20Desktop%20Installer.exe",
}
DOCKER_DESKTOP_LICENSE = (
    "Docker Desktop es software de Docker Inc. con su propio contrato de licencia "
    "(https://docs.docker.com/subscription/desktop-license/). Es gratuito para uso personal, educación, "
    "proyectos de código abierto no comerciales y organizaciones con menos de 250 empleados Y menos de "
    "10 millones de dólares de ingresos anuales. Sobre esos límites requiere una suscripción pagada. "
    "Al continuar, usted acepta ese contrato en nombre de su organización."
)


class RebootRequired(EngineError):
    def __init__(self, message):
        super().__init__("BKL-113", message, component="Sistema operativo",
                         cause="Un componente del sistema requiere reiniciar para quedar activo.",
                         solution="Reinicie el equipo: el asistente continuará automáticamente al iniciar sesión.",
                         safe_to_continue=False)


def download(url, dest, progress=None, sha256=None, timeout=60):
    """Descarga por HTTPS informando bytes reales; verifica SHA-256 si se conoce."""
    if not url.startswith("https://"):
        raise EngineError("BKL-311", "Solo se permiten descargas por HTTPS.", component="Descargas")
    req = urllib.request.Request(url, headers={"User-Agent": "BK-LabStock-Installer"})
    digest = hashlib.sha256()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp, open(dest, "wb") as out:
            total = int(resp.headers.get("Content-Length") or 0)
            got, last = 0, 0
            while True:
                proc.check_cancel()
                chunk = resp.read(1 << 20)
                if not chunk:
                    break
                out.write(chunk)
                digest.update(chunk)
                got += len(chunk)
                if progress and (got - last > 8 << 20 or got == total):
                    last = got
                    progress.line(f"Descargado {got // (1 << 20)} MiB" + (f" de {total // (1 << 20)} MiB" if total else ""))
    except (OSError, urllib.error.URLError) as exc:
        raise EngineError("BKL-121", f"No fue posible descargar {url}.", component="Descargas",
                          cause=str(exc), solution="Compruebe la conexión a Internet (o el proxy) y reintente.")
    if sha256 and digest.hexdigest().lower() != sha256.lower():
        Path(dest).unlink(missing_ok=True)
        raise EngineError("BKL-311", "El archivo descargado no coincide con su huella SHA-256.",
                          component="Descargas", solution="Reintente la descarga; no se usó el archivo dañado.")
    return digest.hexdigest()


# --------------------------------------------------------------------------- Linux

def _has_systemd():
    return Path("/run/systemd/system").is_dir()


def _verify_gpg_key(path):
    if not shutil.which("gpg"):
        raise EngineError("BKL-112", "Falta gpg para verificar la llave del repositorio de Docker.",
                          component="Dependencias", solution="Instale gnupg (sudo apt install gnupg) y reintente.")
    rc, out = proc.run(["gpg", "--show-keys", "--with-colons", "--with-fingerprint", str(path)], check=False)
    fprs = [l.split(":")[9] for l in out.splitlines() if l.startswith("fpr:")]
    if DOCKER_GPG_FINGERPRINT not in fprs:
        raise EngineError("BKL-311", "La llave del repositorio de Docker no tiene la huella oficial esperada.",
                          component="Dependencias", detail="\n".join(fprs),
                          solution="No se instaló nada. Compruebe que no haya un proxy alterando las descargas.")


def install_docker_linux(progress):
    osi = system.os_info()
    distro = osi["id"]
    pm = osi.get("package_manager")
    env = {"DEBIAN_FRONTEND": "noninteractive"}
    if pm == "apt-get":
        family = "ubuntu" if distro == "ubuntu" or "ubuntu" in osi.get("id_like", "") else "debian"
        codename = osi.get("codename") or proc.output(["sh", "-c", ". /etc/os-release; echo ${UBUNTU_CODENAME:-$VERSION_CODENAME}"])
        arch = proc.output(["dpkg", "--print-architecture"]) or "amd64"
        progress.line("Instalando certificados y herramientas base (apt)…")
        proc.run(["apt-get", "update"], env=env, on_line=progress.line, timeout=900, code="BKL-112",
                 component="Dependencias", message="Falló apt-get update.")
        proc.run(["apt-get", "install", "-y", "ca-certificates", "curl", "gnupg"], env=env, on_line=progress.line,
                 timeout=900, code="BKL-112", component="Dependencias")
        Path("/etc/apt/keyrings").mkdir(parents=True, exist_ok=True)
        key = Path("/etc/apt/keyrings/docker.asc")
        tmp = Path(tempfile.mkdtemp()) / "docker.asc"
        download(f"https://download.docker.com/linux/{family}/gpg", tmp)
        _verify_gpg_key(tmp)
        shutil.copyfile(tmp, key)
        os.chmod(key, 0o644)
        progress.line(f"Llave oficial de Docker verificada ({DOCKER_GPG_FINGERPRINT}).")
        Path("/etc/apt/sources.list.d/docker.list").write_text(
            f"deb [arch={arch} signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/{family} "
            f"{codename} stable\n")
        proc.run(["apt-get", "update"], env=env, on_line=progress.line, timeout=900, code="BKL-112",
                 component="Dependencias")
        proc.run(["apt-get", "install", "-y", "docker-ce", "docker-ce-cli", "containerd.io", "docker-buildx-plugin",
                  "docker-compose-plugin"], env=env, on_line=progress.line, timeout=1800, code="BKL-112",
                 component="Dependencias", message="No se pudo instalar Docker Engine.")
    elif pm in ("dnf", "yum"):
        repo_family = "fedora" if distro == "fedora" else "rhel" if distro == "rhel" else "centos"
        url = f"https://download.docker.com/linux/{repo_family}/docker-ce.repo"
        tmp = Path(tempfile.mkdtemp()) / "docker-ce.repo"
        download(url, tmp)
        shutil.copyfile(tmp, "/etc/yum.repos.d/docker-ce.repo")
        proc.run([pm, "install", "-y", "docker-ce", "docker-ce-cli", "containerd.io", "docker-buildx-plugin",
                  "docker-compose-plugin"], on_line=progress.line, timeout=1800, code="BKL-112",
                 component="Dependencias", message="No se pudo instalar Docker Engine.")
    else:
        raise EngineError("BKL-112", "No se reconoce el gestor de paquetes de esta distribución.",
                          component="Dependencias",
                          solution="Instale Docker Engine y el complemento Compose v2 según docs.docker.com y reintente.")
    start_docker_linux(progress)


def start_docker_linux(progress):
    if _has_systemd():
        proc.run(["systemctl", "enable", "--now", "docker"], check=False, on_line=progress.line, timeout=120)
    elif shutil.which("service"):
        proc.run(["service", "docker", "start"], check=False, on_line=progress.line, timeout=120)
    elif shutil.which("dockerd"):
        # Entornos sin systemd (contenedores de prueba): se lanza el demonio en segundo plano.
        subprocess.Popen(["dockerd"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    wait_docker(progress, 120)


def wait_docker(progress, seconds):
    deadline = time.time() + seconds
    while time.time() < deadline:
        proc.check_cancel()
        if system.docker_status()["running"]:
            return True
        time.sleep(3)
    raise EngineError("BKL-110", "Docker no responde.", component="Docker",
                      cause="El servicio o Docker Desktop no terminó de iniciar.",
                      solution="Inicie Docker (o Docker Desktop) y pulse «Reintentar».")


# --------------------------------------------------------------------------- Windows

def _ps(script, **kw):
    return proc.powershell(script, **kw)


def register_resume():
    """Vuelve a abrir el asistente al iniciar sesión después del reinicio (RunOnce)."""
    exe = manager_executable()
    if not exe:
        return
    _ps(f"New-ItemProperty -Path 'HKLM:\\Software\\Microsoft\\Windows\\CurrentVersion\\RunOnce' "
        f"-Name 'BKLabStockResume' -Value '\"{exe}\" --resume' -PropertyType String -Force | Out-Null", check=False)


def install_wsl(progress):
    progress.line("Instalando WSL2 (componente de Windows)…")
    rc, out = proc.run(["wsl.exe", "--install", "--no-distribution"], check=False, on_line=progress.line, timeout=1800)
    text = out.replace("\x00", "").lower()
    if rc not in (0, 1) and "already" not in text and "ya está" not in text:
        raise EngineError("BKL-112", "No se pudo instalar WSL2.", component="WSL2", detail=out,
                          solution="Compruebe que la virtualización esté activa en la BIOS/UEFI y reintente.")
    proc.run(["wsl.exe", "--set-default-version", "2"], check=False, timeout=120)
    status = system.wsl_status() or {}
    if not status.get("installed") or "restart" in text or "reinici" in text:
        register_resume()
        raise RebootRequired("WSL2 quedó instalado y Windows necesita reiniciar para activarlo.")


def _verify_authenticode(path):
    rc, out = _ps(f"$s=Get-AuthenticodeSignature -FilePath '{path}'; \"$($s.Status)|$($s.SignerCertificate.Subject)\"",
                  check=False, timeout=120)
    status, _, subject = out.strip().partition("|")
    if status != "Valid" or "Docker Inc" not in subject:
        raise EngineError("BKL-311", "El instalador de Docker Desktop no tiene una firma válida de Docker Inc.",
                          component="Docker Desktop", detail=out,
                          solution="No se ejecutó el archivo. Reintente la descarga o instale Docker Desktop manualmente.")
    return subject


def install_docker_desktop(progress, accept_license):
    if not accept_license:
        raise EngineError("BKL-112", "Debe aceptar el contrato de licencia de Docker Desktop para instalarlo.",
                          component="Docker Desktop", solution=DOCKER_DESKTOP_LICENSE)
    arch = system.normalize_arch(os.environ.get("PROCESSOR_ARCHITECTURE", "amd64"))
    url = DOCKER_DESKTOP_URL.get(arch, DOCKER_DESKTOP_URL["amd64"])
    dest = Path(tempfile.mkdtemp()) / "Docker Desktop Installer.exe"
    progress.line("Descargando Docker Desktop desde docker.com…")
    download(url, dest, progress)
    subject = _verify_authenticode(dest)
    progress.line(f"Firma verificada: {subject}")
    proc.run([str(dest), "install", "--quiet", "--accept-license", "--backend=wsl-2", "--always-run-service"],
             on_line=progress.line, timeout=3600, code="BKL-112", component="Docker Desktop",
             message="Falló la instalación de Docker Desktop.")
    user = os.environ.get("USERNAME")
    if user:
        proc.run(["net", "localgroup", "docker-users", user, "/add"], check=False, timeout=60)
    start_docker_desktop(progress)


def start_docker_desktop(progress, wait=True):
    exe = Path(os.environ.get("ProgramFiles", r"C:\Program Files"), "Docker", "Docker", "Docker Desktop.exe")
    if exe.is_file():
        subprocess.Popen([str(exe)], creationflags=0x00000008)  # DETACHED_PROCESS
    if wait:
        progress.line("Esperando que Docker Desktop indique «Engine running» (puede tardar varios minutos)…")
        try:
            wait_docker(progress, 420)
        except EngineError:
            register_resume()
            raise RebootRequired("Docker Desktop quedó instalado pero requiere cerrar sesión o reiniciar para usarse.")


# --------------------------------------------------------------------------- orquestación

def ensure(progress, *, accept_docker_license=False):
    """Instala o activa lo que falte. Idempotente: reutiliza todo lo compatible ya instalado."""
    d = system.docker_status()
    compose_ok = bool(system._ver(d["compose"] or "")) and system._ver(d["compose"]) >= system.MIN_COMPOSE
    if d["running"] and compose_ok:
        progress.line(f"Docker {d['server']} y Compose {d['compose']} ya instalados: se reutilizan.")
        return {"installed": []}
    installed = []
    if IS_LINUX:
        if not d["installed"] or not compose_ok:
            install_docker_linux(progress)
            installed.append("Docker Engine")
        else:
            start_docker_linux(progress)
    elif IS_WINDOWS:
        w = system.wsl_status() or {}
        if not w.get("installed"):
            install_wsl(progress)
            installed.append("WSL2")
        elif not w.get("default_v2"):
            progress.line("Configurando WSL para usar la versión 2…")
            proc.run(["wsl.exe", "--set-default-version", "2"], check=False, timeout=120)
        if not d["installed"]:
            install_docker_desktop(progress, accept_docker_license)
            installed.append("Docker Desktop")
        elif not d["running"]:
            start_docker_desktop(progress)
        d = system.docker_status()
        if not (system._ver(d["compose"] or "") or (0,)) >= system.MIN_COMPOSE:
            raise EngineError("BKL-111", "Docker Desktop está desactualizado (Compose muy antiguo).",
                              component="Docker Desktop", solution="Actualice Docker Desktop desde su menú y reintente.")
    elif IS_MAC:
        raise EngineError("BKL-110", "Instale Docker Desktop para Mac y vuelva a ejecutar el instalador.",
                          component="Docker Desktop", solution="https://docs.docker.com/desktop/setup/install/mac-install/")
    log.info(f"Dependencias instaladas: {installed or 'ninguna'}")
    return {"installed": installed}
