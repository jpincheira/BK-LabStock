"""Detección automática del sistema (sección 4) y clasificación de requisitos."""
import ctypes
import json
import os
import platform
import re
import shutil
import socket
import urllib.request
from pathlib import Path

from . import proc
from .paths import IS_LINUX, IS_MAC, IS_WINDOWS, default_data_dir, default_install_dir

AVAILABLE = "disponible"
NEEDS_INSTALL = "requiere_instalacion"
NEEDS_UPDATE = "requiere_actualizacion"
NEEDS_CONFIG = "requiere_configuracion"
NEEDS_REBOOT = "requiere_reinicio"
INCOMPATIBLE = "no_compatible"
OPTIONAL = "opcional"

STATUS_LABELS = {
    AVAILABLE: "Disponible",
    NEEDS_INSTALL: "Requiere instalación",
    NEEDS_UPDATE: "Requiere actualización",
    NEEDS_CONFIG: "Requiere configuración",
    NEEDS_REBOOT: "Requiere reinicio",
    INCOMPATIBLE: "No compatible",
    OPTIONAL: "Opcional",
}

MIN_RAM_GB = 4
REC_RAM_GB = 8
MIN_DISK_GB = 10
MIN_CPUS = 2
MIN_COMPOSE = (2, 24, 0)  # «!override» en archivos de Compose adicionales
MIN_DOCKER = (24, 0, 0)

# Sistemas comprobados con pruebas reales (ver docs/instalador/03_REGISTRO_DE_PRUEBAS.md).
VERIFIED = {("ubuntu", "24.04")}


def _ver(text):
    m = re.search(r"(\d+)\.(\d+)(?:\.(\d+))?", text or "")
    return tuple(int(x or 0) for x in m.groups()) if m else None


# --------------------------------------------------------------------------- sistema operativo

def os_info():
    info = {"system": platform.system(), "release": platform.release(), "version": platform.version(),
            "arch": normalize_arch(platform.machine()), "name": platform.platform(), "id": "", "version_id": "",
            "edition": "", "package_manager": ""}
    if IS_LINUX:
        data = {}
        try:
            for line in Path("/etc/os-release").read_text().splitlines():
                if "=" in line:
                    k, v = line.split("=", 1)
                    data[k] = v.strip().strip('"')
        except OSError:
            pass
        info.update(id=data.get("ID", "linux"), version_id=data.get("VERSION_ID", ""),
                    name=data.get("PRETTY_NAME", "Linux"), id_like=data.get("ID_LIKE", ""),
                    codename=data.get("VERSION_CODENAME", ""))
        for pm in ("apt-get", "dnf", "yum", "zypper", "pacman"):
            if shutil.which(pm):
                info["package_manager"] = pm
                break
    elif IS_WINDOWS:
        out = proc.output(["powershell.exe", "-NoProfile", "-Command",
                           "Get-CimInstance Win32_OperatingSystem | Select-Object Caption,BuildNumber,Version,"
                           "OperatingSystemSKU | ConvertTo-Json"])
        try:
            d = json.loads(out)
            info.update(id="windows", name=d.get("Caption", "Windows"), version_id=str(d.get("Version", "")),
                        build=int(d.get("BuildNumber") or 0), edition=d.get("Caption", ""))
        except (ValueError, TypeError):
            info.update(id="windows", name=f"Windows {platform.release()}", build=0)
    elif IS_MAC:
        info.update(id="macos", name="macOS " + platform.mac_ver()[0], version_id=platform.mac_ver()[0])
    return info


def normalize_arch(machine):
    m = (machine or "").lower()
    if m in ("x86_64", "amd64", "x64"):
        return "amd64"
    if m in ("aarch64", "arm64", "armv8l"):
        return "arm64"
    return m


def ram_gb():
    try:
        if IS_LINUX:
            for line in Path("/proc/meminfo").read_text().splitlines():
                if line.startswith("MemTotal:"):
                    return round(int(line.split()[1]) / 1024 / 1024, 1)
        if IS_WINDOWS:
            class MEMSTAT(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                            ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                            ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                            ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                            ("sullAvailExtendedVirtual", ctypes.c_ulonglong)]
            st = MEMSTAT()
            st.dwLength = ctypes.sizeof(MEMSTAT)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(st))
            return round(st.ullTotalPhys / 1024 ** 3, 1)
        if IS_MAC:
            return round(int(proc.output(["sysctl", "-n", "hw.memsize"]) or 0) / 1024 ** 3, 1)
    except Exception:
        pass
    return 0.0


def disk_free_gb(path):
    p = Path(path)
    while not p.exists() and p.parent != p:
        p = p.parent
    try:
        return round(shutil.disk_usage(p).free / 1024 ** 3, 1)
    except OSError:
        return 0.0


def is_admin():
    try:
        if IS_WINDOWS:
            return bool(ctypes.windll.shell32.IsUserAnAdmin())
        return os.geteuid() == 0
    except Exception:
        return False


def virtualization():
    """(estado, detalle). En Linux Docker no necesita virtualización por hardware."""
    if IS_WINDOWS:
        out = proc.output(["powershell.exe", "-NoProfile", "-Command",
                           "$c=Get-CimInstance Win32_ComputerSystem; $p=Get-CimInstance Win32_Processor | "
                           "Select-Object -First 1; @{hyp=$c.HypervisorPresent; fw=$p.VirtualizationFirmwareEnabled}"
                           " | ConvertTo-Json"])
        try:
            d = json.loads(out)
        except ValueError:
            return NEEDS_CONFIG, "No fue posible consultar el estado de la virtualización."
        if d.get("hyp") or d.get("fw"):
            return AVAILABLE, "Virtualización habilitada."
        return NEEDS_CONFIG, ("La virtualización está deshabilitada en la BIOS/UEFI. Active Intel VT-x o AMD-V "
                              "(SVM) en la configuración del equipo; el instalador no puede hacerlo por usted.")
    if IS_LINUX:
        try:
            flags = Path("/proc/cpuinfo").read_text()
            hw = " vmx" in flags or " svm" in flags
        except OSError:
            hw = False
        return AVAILABLE, ("Docker en Linux usa contenedores del propio núcleo; no requiere virtualización." +
                           (" (VT-x/AMD-V presentes)" if hw else ""))
    return AVAILABLE, "Docker Desktop gestiona la virtualización."


def internet(timeout=6):
    for url in ("https://api.github.com", "https://download.docker.com"):
        try:
            req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": "BK-LabStock-Installer"})
            urllib.request.urlopen(req, timeout=timeout)
            return True
        except urllib.error.HTTPError:
            return True  # hubo respuesta del servidor
        except Exception:
            continue
    return False


# --------------------------------------------------------------------------- red

def primary_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("192.0.2.1", 80))  # no envía paquetes: solo elige la interfaz de salida
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


def interfaces():
    """[{name, ipv4}] de las interfaces con dirección IPv4 (sin las internas de Docker)."""
    result = []
    if IS_LINUX and shutil.which("ip"):
        out = proc.output(["ip", "-j", "-4", "addr", "show"])
        try:
            for itf in json.loads(out or "[]"):
                name = itf.get("ifname", "")
                if name == "lo" or name.startswith(("docker", "br-", "veth")):
                    continue
                for a in itf.get("addr_info", []):
                    result.append({"name": name, "ipv4": a.get("local")})
        except ValueError:
            pass
    elif IS_WINDOWS:
        out = proc.output(["powershell.exe", "-NoProfile", "-Command",
                           "Get-NetIPAddress -AddressFamily IPv4 | Where-Object {$_.IPAddress -ne '127.0.0.1' -and "
                           "$_.InterfaceAlias -notmatch 'vEthernet|WSL|Loopback'} | Select-Object InterfaceAlias,"
                           "IPAddress | ConvertTo-Json"])
        try:
            d = json.loads(out or "[]")
            for x in (d if isinstance(d, list) else [d]):
                result.append({"name": x.get("InterfaceAlias"), "ipv4": x.get("IPAddress")})
        except ValueError:
            pass
    if not result:
        ip = primary_ip()
        if ip != "127.0.0.1":
            result.append({"name": "principal", "ipv4": ip})
    return result


def port_free(port, host="0.0.0.0"):
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        if not IS_WINDOWS:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        s.bind((host, int(port)))
        return True
    except OSError:
        return False
    finally:
        s.close()


def suggest_port(start, avoid=()):
    for p in list(range(int(start), int(start) + 50)) + list(range(18080, 18180)):
        if p not in avoid and port_free(p):
            return p
    return None


# --------------------------------------------------------------------------- Docker y dependencias

def docker_status():
    d = {"installed": bool(shutil.which("docker")), "client": None, "server": None, "compose": None,
         "running": False, "desktop": False, "error": ""}
    if IS_WINDOWS:
        pf = os.environ.get("ProgramFiles", r"C:\Program Files")
        d["desktop"] = Path(pf, "Docker", "Docker", "Docker Desktop.exe").is_file()
        if not d["installed"] and d["desktop"]:
            d["installed"] = True
    if not shutil.which("docker"):
        return d
    out = proc.output(["docker", "version", "--format", "{{json .}}"], timeout=20)
    try:
        v = json.loads(out) if out else {}
        d["client"] = (v.get("Client") or {}).get("Version")
        d["server"] = (v.get("Server") or {}).get("Version") if v.get("Server") else None
    except ValueError:
        pass
    if not d["client"]:
        d["client"] = proc.output(["docker", "--version"]) or None
    d["running"] = bool(d["server"])
    d["permission"] = True
    if not d["running"]:
        rc, err = proc.run(["docker", "info"], check=False, timeout=20)
        d["error"] = err.strip()[-400:]
        if "permission denied" in err.lower():
            # Docker funciona, pero este usuario no puede usarlo sin permisos de administrador.
            d["running"], d["permission"] = True, False
    d["compose"] = proc.output(["docker", "compose", "version", "--short"], timeout=20) or None
    return d


WSL_FEATURES = ("VirtualMachinePlatform", "Microsoft-Windows-Subsystem-Linux")


def run_wsl(args, timeout=120):
    """Ejecuta wsl.exe y devuelve (código, texto legible). wsl.exe escribe en UTF-16."""
    import subprocess

    try:
        p = subprocess.run(["wsl.exe", *args], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                           stderr=subprocess.STDOUT, timeout=timeout, creationflags=proc._creationflags(),
                           env={**os.environ, "WSL_UTF8": "1"})
    except (OSError, subprocess.TimeoutExpired) as exc:
        return 127, str(exc)
    text = "\n".join(l.strip() for l in proc.decode_console(p.stdout).replace("\x00", "").splitlines() if l.strip())
    return p.returncode, text


def wsl_features():
    """Estado de los componentes de Windows que usa WSL2: Enabled, Disabled, EnablePending… ({} si no se pudo leer)."""
    if not IS_WINDOWS:
        return {}
    script = ("foreach($f in '" + "','".join(WSL_FEATURES) + "'){ "
              "$s=(Get-WindowsOptionalFeature -Online -FeatureName $f -ErrorAction SilentlyContinue).State; \"$f=$s\" }")
    rc, out = proc.powershell(script, check=False, timeout=180)
    feats = {}
    for line in out.splitlines():
        name, sep, state = line.strip().partition("=")
        if sep and name in WSL_FEATURES and state:
            feats[name] = state
    return feats


def wsl_status():
    """WSL2 se considera listo solo si el componente «Plataforma de máquina virtual» está activo y
    «wsl --status» responde sin pedir instalación ni kernel."""
    if not IS_WINDOWS:
        return None
    feats = wsl_features()
    rc, text = run_wsl(["--status"], timeout=60)
    low = text.lower()
    m = re.search(r"ersi[^:\n]*:\s*(\d)", text)  # «Default Version: 2» / «Versión predeterminada: 2»
    kernel_missing = "kernel file is not found" in low or "archivo de kernel" in low
    not_installed = "aka.ms/wslinstall" in low or "wsl.exe --install" in low or "wsl --install" in low
    pending = any("Pending" in v for v in feats.values())
    vmp = feats.get("VirtualMachinePlatform")
    installed = rc == 0 and not kernel_missing and not not_installed and not pending and vmp in (None, "Enabled")
    return {"installed": installed, "default_v2": (m.group(1) == "2") if m else False, "features": feats,
            "reboot_pending": pending, "kernel_missing": kernel_missing, "status_code": rc, "text": text[-600:]}


def boot_id():
    """Identifica el arranque actual del equipo (para saber si ya se reinició después de pedirlo)."""
    import time

    try:
        if IS_WINDOWS:
            up = ctypes.windll.kernel32.GetTickCount64() / 1000
        else:
            up = float(Path("/proc/uptime").read_text().split()[0])
    except (OSError, AttributeError, ValueError):
        return 0
    return int((time.time() - up) // 120)


def isolate_docker_credentials(force=False):
    """Hace que los comandos de Docker del instalador no usen el almacén de credenciales de Windows.

    Docker Desktop configura «credsStore: desktop/wincred». Cuando el instalador se ejecuta elevado o desde una
    tarea programada, ese almacén falla («A specified logon session does not exist») e impide incluso
    descargar imágenes públicas. BK-LabStock solo usa imágenes públicas, así que se emplea una carpeta de
    configuración propia sin almacén de credenciales, conservando el contexto y los complementos de Docker.
    No se modifica la configuración de Docker del usuario."""
    if not (IS_WINDOWS or IS_MAC or force):
        return None
    from .paths import registry_dir

    try:
        src = Path(os.environ.setdefault("BKLAB_DOCKER_CONFIG_ORIG",
                                         os.environ.get("DOCKER_CONFIG") or str(Path.home() / ".docker")))
        dst = registry_dir() / "docker-config"
        dst.mkdir(parents=True, exist_ok=True)
        try:
            cfg = json.loads((src / "config.json").read_text(encoding="utf-8"))
            if not isinstance(cfg, dict):
                cfg = {}
        except (OSError, ValueError):
            cfg = {}
        for key in ("credsStore", "credHelpers", "auths"):
            cfg.pop(key, None)
        cfg["auths"] = {}
        plugin_dirs = [src / "cli-plugins"]
        if IS_WINDOWS:
            plugin_dirs += [Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Docker" / "cli-plugins",
                            Path(os.environ.get("ProgramData", r"C:\ProgramData")) / "Docker" / "cli-plugins"]
        extra = [str(d) for d in plugin_dirs if d.is_dir()]
        cfg["cliPluginsExtraDirs"] = list(dict.fromkeys(extra + list(cfg.get("cliPluginsExtraDirs") or [])))
        (dst / "config.json").write_text(json.dumps(cfg, indent=2), encoding="utf-8")
        if (src / "contexts").is_dir():
            shutil.copytree(src / "contexts", dst / "contexts", dirs_exist_ok=True)
        os.environ["DOCKER_CONFIG"] = str(dst)
        return dst
    except OSError:
        return None


def existing_installations():
    from .instance import Registry

    try:
        return [i.summary() for i in Registry.load().instances()]
    except Exception:
        return []


# --------------------------------------------------------------------------- diagnóstico completo

def detect(install_dir=None, data_dir=None, ports=(8080, 8443), check_internet=True):
    install_dir = Path(install_dir or default_install_dir())
    data_dir = Path(data_dir or default_data_dir())
    osi = os_info()
    docker = docker_status()
    report = {
        "os": osi, "ram_gb": ram_gb(), "cpus": os.cpu_count() or 1, "admin": is_admin(),
        "disk_free_gb": disk_free_gb(data_dir), "install_dir": str(install_dir), "data_dir": str(data_dir),
        "internet": internet() if check_internet else None, "ip": primary_ip(), "interfaces": interfaces(),
        "ports": {str(p): port_free(p) for p in ports}, "docker": docker, "wsl": wsl_status(),
        "installations": existing_installations(),
    }
    report["requirements"] = classify(report)
    report["blocking"] = [r for r in report["requirements"] if r["status"] == INCOMPATIBLE]
    return report


def _req(key, label, status, detail, action=""):
    return {"key": key, "label": label, "status": status, "status_label": STATUS_LABELS[status],
            "detail": detail, "action": action}


def classify(r):
    reqs = []
    osi = r["os"]
    # Sistema operativo
    if IS_WINDOWS:
        build = osi.get("build") or 0
        if "server" in (osi.get("edition") or osi.get("name") or "").lower():
            reqs.append(_req("os", "Sistema operativo", INCOMPATIBLE,
                             f"{osi['name']}: Docker Desktop no es compatible con Windows Server. Use Windows 10/11 "
                             "o un servidor Linux (Ubuntu 24.04)."))
        elif build >= 22000:
            reqs.append(_req("os", "Sistema operativo", AVAILABLE, f"{osi['name']} (compilación {build})."))
        elif build >= 19045:
            reqs.append(_req("os", "Sistema operativo", AVAILABLE,
                             f"{osi['name']}: Windows 10 22H2 es compatible con Docker Desktop, sin pruebas propias."))
        else:
            reqs.append(_req("os", "Sistema operativo", INCOMPATIBLE,
                             f"{osi['name']} (compilación {build}). Se requiere Windows 10 22H2 o Windows 11."))
        if "home" in (osi.get("edition") or "").lower():
            reqs[-1]["detail"] += " Edición Home: funciona con WSL2, pero se recomienda Pro."
    elif IS_LINUX:
        verified = (osi["id"], osi["version_id"]) in VERIFIED
        family = osi["id"] in ("ubuntu", "debian") or "debian" in osi.get("id_like", "") or \
            osi["id"] in ("fedora", "rhel", "rocky", "almalinux", "centos")
        if family:
            reqs.append(_req("os", "Sistema operativo", AVAILABLE,
                             osi["name"] + ("" if verified else " (compatible con Docker; sin pruebas propias en esta versión).")))
        else:
            reqs.append(_req("os", "Sistema operativo", NEEDS_CONFIG,
                             f"{osi['name']}: distribución no prevista; instale Docker Engine manualmente."))
        if not osi.get("package_manager"):
            reqs[-1]["detail"] += " No se detectó gestor de paquetes."
    elif IS_MAC:
        reqs.append(_req("os", "Sistema operativo", NEEDS_CONFIG,
                         f"{osi['name']}: soporte de macOS en preparación (sin pruebas); requiere Docker Desktop."))
    else:
        reqs.append(_req("os", "Sistema operativo", INCOMPATIBLE, osi["name"]))
    # Arquitectura
    if osi["arch"] == "amd64":
        reqs.append(_req("arch", "Arquitectura", AVAILABLE, "x86-64 (amd64)."))
    elif osi["arch"] == "arm64":
        reqs.append(_req("arch", "Arquitectura", AVAILABLE,
                         "ARM64: las imágenes usadas tienen variante ARM64; sin pruebas propias."))
    else:
        reqs.append(_req("arch", "Arquitectura", INCOMPATIBLE, f"{osi['arch']} no es compatible."))
    # Recursos
    ram = r["ram_gb"]
    reqs.append(_req("ram", "Memoria RAM", AVAILABLE if ram >= MIN_RAM_GB else INCOMPATIBLE,
                     f"{ram} GB (mínimo {MIN_RAM_GB} GB, recomendado {REC_RAM_GB} GB)."))
    disk = r["disk_free_gb"]
    reqs.append(_req("disk", "Espacio en disco", AVAILABLE if disk >= MIN_DISK_GB else INCOMPATIBLE,
                     f"{disk} GB libres en {r['data_dir']} (mínimo {MIN_DISK_GB} GB)."))
    reqs.append(_req("cpu", "Procesadores", AVAILABLE if r["cpus"] >= MIN_CPUS else NEEDS_CONFIG,
                     f"{r['cpus']} núcleo(s) (recomendado {MIN_CPUS} o más)."))
    reqs.append(_req("admin", "Permisos administrativos", AVAILABLE if r["admin"] else NEEDS_CONFIG,
                     "Disponibles." if r["admin"] else "Se solicitarán al instalar (ventana del sistema).",
                     "elevate"))
    vstate, vdetail = virtualization()
    reqs.append(_req("virt", "Virtualización", vstate, vdetail))
    if IS_WINDOWS:
        w = r["wsl"] or {}
        if w.get("reboot_pending"):
            reqs.append(_req("wsl", "WSL2", NEEDS_REBOOT,
                             "Los componentes de Windows para WSL2 ya se activaron: falta reiniciar el equipo.", "wsl"))
        elif w.get("installed") and w.get("default_v2"):
            reqs.append(_req("wsl", "WSL2", AVAILABLE, "WSL2 instalado."))
        elif w.get("installed"):
            reqs.append(_req("wsl", "WSL2", NEEDS_CONFIG, "WSL instalado; se configurará la versión 2.", "wsl"))
        else:
            reqs.append(_req("wsl", "WSL2", NEEDS_INSTALL, "Se instalará WSL2 (requiere reiniciar).", "wsl"))
    # Docker
    d = r["docker"]
    if not d["installed"]:
        what = "Docker Desktop" if (IS_WINDOWS or IS_MAC) else "Docker Engine y Docker Compose"
        reqs.append(_req("docker", "Docker", NEEDS_INSTALL, f"Se instalará {what} desde la fuente oficial.", "docker"))
    elif not d["running"]:
        hint = ("Abra Docker Desktop y espere «Engine running»." if (IS_WINDOWS or IS_MAC)
                else "El servicio Docker está detenido; se iniciará.")
        reqs.append(_req("docker", "Docker", NEEDS_CONFIG, f"Docker instalado pero no responde. {hint}", "docker-start"))
    else:
        v = _ver(d["server"])
        if not d.get("permission", True):
            reqs.append(_req("docker", "Docker", AVAILABLE,
                             "Docker en ejecución; se usará con permisos de administrador (se reutiliza)."))
        elif v and v < MIN_DOCKER:
            reqs.append(_req("docker", "Docker", NEEDS_UPDATE, f"Docker {d['server']} (mínimo 24).", "docker"))
        else:
            reqs.append(_req("docker", "Docker", AVAILABLE, f"Docker {d['server']} en ejecución (se reutiliza)."))
    if d["installed"]:
        cv = _ver(d["compose"] or "")
        if not cv:
            reqs.append(_req("compose", "Docker Compose", NEEDS_INSTALL, "Falta el complemento Compose v2.", "docker"))
        elif cv < MIN_COMPOSE:
            reqs.append(_req("compose", "Docker Compose", NEEDS_UPDATE,
                             f"Compose {d['compose']} (mínimo {'.'.join(map(str, MIN_COMPOSE))}).", "docker"))
        else:
            reqs.append(_req("compose", "Docker Compose", AVAILABLE, f"Compose {d['compose']}."))
    if IS_WINDOWS:
        reqs.append(_req("autostart_note", "Inicio sin sesión", OPTIONAL,
                         "Con Docker Desktop, BK-LabStock solo funciona después de iniciar sesión en Windows."))
    net = r["internet"]
    if net is not None:
        reqs.append(_req("internet", "Conexión a Internet", AVAILABLE if net else NEEDS_CONFIG,
                         "Disponible." if net else "Sin conexión: use el paquete sin conexión (BK-LabStock-Offline-…tar)."))
    for port, free in r["ports"].items():
        reqs.append(_req(f"port{port}", f"Puerto {port}", AVAILABLE if free else NEEDS_CONFIG,
                         "Libre." if free else f"Ocupado; se ofrecerá otro (sugerido {suggest_port(int(port) + 1)}).",
                         "port"))
    if r["installations"]:
        names = ", ".join(f"{i['name']} ({i['version']})" for i in r["installations"])
        reqs.append(_req("previous", "Instalaciones anteriores", NEEDS_CONFIG,
                         f"Se encontraron: {names}. No se sobrescriben: abra el menú de mantenimiento."))
    return reqs
