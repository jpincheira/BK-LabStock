"""Ubicaciones predeterminadas por sistema operativo y validación de rutas."""
import os
import re
import sys
from pathlib import Path

from .errors import EngineError

IS_WINDOWS = sys.platform == "win32"
IS_MAC = sys.platform == "darwin"
IS_LINUX = sys.platform.startswith("linux")


def platform_key():
    return "windows" if IS_WINDOWS else "macos" if IS_MAC else "linux"


def default_install_dir():
    if IS_WINDOWS:
        return Path(r"C:\BKLab\BK-LabStock")
    if IS_MAC:
        return Path("/Library/Application Support/BK-LabStock")
    return Path("/opt/bk-labstock")


def default_data_dir():
    """Datos persistentes, separados de los archivos del programa."""
    if os.environ.get("BKLAB_DATA_DIR"):
        return Path(os.environ["BKLAB_DATA_DIR"])
    if IS_WINDOWS:
        return Path(r"C:\BKLab\BK-LabStock-Datos")
    if IS_MAC:
        return Path("/Library/Application Support/BK-LabStock/Datos")
    return Path("/var/opt/bk-labstock")


def registry_dir():
    """Ubicación fija del registro de instancias (lo encuentra cualquier copia del Manager)."""
    if os.environ.get("BKLAB_REGISTRY_DIR"):
        return Path(os.environ["BKLAB_REGISTRY_DIR"])
    if IS_WINDOWS:
        return Path(os.environ.get("ProgramData", r"C:\ProgramData")) / "BKLab" / "BK-LabStock"
    if IS_MAC:
        return Path("/Library/Application Support/BK-LabStock/registro")
    return Path("/etc/bk-labstock")


def frozen():
    return getattr(sys, "frozen", False)


def manager_executable():
    """Ruta del ejecutable del Manager (para accesos directos, tareas programadas y servicios)."""
    if frozen():
        exe = Path(sys.executable)
        return exe.with_name("bk-labstock-manager.exe" if IS_WINDOWS else "bk-labstock-manager")
    return None


def payload_dir():
    """Código del programa incluido en el paquete (docker-compose.yml, backend, frontend, scripts, docs).

    - Instalado: <instalación>/payload (junto a la carpeta del Manager).
    - Desarrollo: la raíz del repositorio."""
    if os.environ.get("BKLAB_PAYLOAD_DIR"):
        return Path(os.environ["BKLAB_PAYLOAD_DIR"])
    if frozen():
        exe_dir = Path(sys.executable).resolve().parent
        for cand in (exe_dir.parent / "payload", exe_dir / "payload"):
            if (cand / "docker-compose.yml").is_file():
                return cand
        return exe_dir.parent / "payload"
    return Path(__file__).resolve().parents[3]


def offline_bundle_candidates():
    """Archivos de imágenes para la instalación sin conexión, junto al instalador o en el payload."""
    places = [payload_dir(), payload_dir().parent]
    if frozen():
        places.append(Path(sys.executable).resolve().parent)
    if os.environ.get("BKLAB_OFFLINE_DIR"):
        places.insert(0, Path(os.environ["BKLAB_OFFLINE_DIR"]))
    found = []
    for p in places:
        try:
            found += sorted(p.glob("BK-LabStock-Offline-*.tar"))
        except OSError:
            pass
    return found


INSTANCE_ID = re.compile(r"^[a-z][a-z0-9-]{0,19}$")


def validate_instance_id(value):
    if not INSTANCE_ID.match(value or ""):
        raise EngineError("BKL-131", "El identificador de la instancia no es válido.",
                          component="Configuración",
                          solution="Use de 1 a 20 caracteres: minúsculas, números y guiones; debe empezar con una letra.")
    return value


FORBIDDEN_WIN = re.compile(r'[<>"|?*]')


def validate_dir(path, *, label="carpeta"):
    """Rutas absolutas, sin caracteres inválidos ni carpetas del sistema."""
    p = Path(str(path)).expanduser()
    text = str(p)
    if not p.is_absolute():
        raise EngineError("BKL-130", f"La {label} debe ser una ruta absoluta: {text}", component="Rutas",
                          solution="Elija una carpeta con el botón «Examinar».")
    if IS_WINDOWS and FORBIDDEN_WIN.search(text[2:]):
        raise EngineError("BKL-130", f"La {label} contiene caracteres no permitidos: {text}", component="Rutas")
    if any(ord(c) < 32 for c in text):
        raise EngineError("BKL-130", f"La {label} contiene caracteres de control.", component="Rutas")
    resolved = p.resolve() if p.exists() else p
    forbidden = {Path("/"), Path("/usr"), Path("/bin"), Path("/etc"), Path("/boot"), Path("/var"), Path("/opt"),
                 Path("/home"), Path("/root"), Path("/tmp"), Path("/sys"), Path("/proc"), Path("/dev")}
    if IS_WINDOWS:
        win = os.environ.get("SystemRoot", r"C:\Windows")
        forbidden |= {Path(win), Path(win[:3]), Path(os.environ.get("ProgramFiles", r"C:\Program Files"))}
    if resolved in forbidden:
        raise EngineError("BKL-130", f"No se puede usar una carpeta del sistema como {label}: {text}",
                          component="Rutas", solution="Elija una subcarpeta propia, por ejemplo la sugerida.")
    return p
