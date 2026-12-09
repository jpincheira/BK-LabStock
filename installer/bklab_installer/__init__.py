"""BK-LabStock: motor de instalación compartido, asistente gráfico y BK-LabStock Manager."""
from pathlib import Path
import re
import sys

PRODUCT = "BK-LabStock"
MANAGER_NAME = "BK-LabStock Manager"
REPO = "jpincheira/bk-labstock"


def _version():
    """Versión del programa incluido: la de backend/config/settings.py del paquete o del repositorio."""
    from .engine.paths import payload_dir

    try:
        text = (payload_dir() / "backend" / "config" / "settings.py").read_text(encoding="utf-8")
        m = re.search(r'^APP_VERSION\s*=\s*"([^"]+)"', text, re.M)
        if m:
            return m.group(1)
    except OSError:
        pass
    return "0.0.0"


def __getattr__(name):
    if name == "__version__":
        return _version()
    raise AttributeError(name)
