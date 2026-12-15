"""«Acerca de»: identidad del software, versión instalada y créditos.

- La versión es SIEMPRE la instalada: `settings.APP_VERSION`, la misma fuente que leen el instalador, el flujo de
  GitHub Actions y la documentación. Los datos de compilación (commit, fecha, número) vienen de `build_info.json`,
  que genera `installer/tools/build_payload.py`, o de variables de entorno; si no existen, se omiten.
- Los créditos de autoría son constantes del software: no dependen de la personalización institucional.
- Desde 1.7.1 la aplicación web no comprueba actualizaciones: eso corresponde a BK-LabStock Manager. Este módulo no
  hace ninguna conexión saliente. No hay telemetría.
"""
import json
import os
from pathlib import Path

from django.conf import settings
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.models import SystemSetting

SOFTWARE = "BK-LabStock"
REPOSITORY = "https://github.com/jpincheira/BK-LabStock"
BACKEND_DIR = Path(__file__).resolve().parents[2]

CREDITS = {
    "software": SOFTWARE,
    "subtitle": "Gestión de inventario y muestras",
    "author": {"role": "Conceptualización y dirección del proyecto por", "name": "TM. Jorge Pincheira Torres",
               "country": "Chile"},
    # Herramientas de IA empleadas en el desarrollo. Solo el nombre: sus fabricantes no patrocinan ni avalan el software.
    "ai": [{"name": "ChatGPT"}, {"name": "Claude"}],
    "copyright": {"holder": "Jorge Pincheira Torres", "since": 2026},
}


def build_info():
    """Datos de compilación disponibles. Nunca devuelve valores ficticios: lo que no se conoce, se omite."""
    info = {}
    path = BACKEND_DIR / "build_info.json"
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            info = {k: str(data[k]) for k in ("commit", "build_date", "build_number", "license") if data.get(k)}
            if data.get("packaged"):
                info["packaged"] = True
        except (ValueError, OSError):
            info = {}
    for key, env in (("commit", "BKLAB_GIT_COMMIT"), ("build_date", "BKLAB_BUILD_DATE"), ("build_number", "BKLAB_BUILD_NUMBER")):
        if os.environ.get(env):
            info[key] = os.environ[env]
    if info.get("commit"):
        info["commit"] = info["commit"][:7]
    return info


def license_file(info=None):
    """Nombre del archivo de licencia REAL del repositorio, si existe. No se inventa ninguna licencia."""
    info = info if info is not None else build_info()
    if info.get("license"):
        return info["license"]
    for base in (BACKEND_DIR.parent, BACKEND_DIR):
        for name in ("LICENSE", "LICENSE.md", "LICENSE.txt", "LICENCIA", "LICENCIA.md", "COPYING"):
            if (base / name).is_file():
                return name
    return None


def install_type(info):
    if os.environ.get("BKLAB_INSTALL_TYPE"):
        return os.environ["BKLAB_INSTALL_TYPE"]
    if info.get("packaged"):
        return "Instalador BK-LabStock (Docker)"
    if Path("/.dockerenv").exists():
        return "Docker Compose"
    return None


def about_payload():
    info = build_info()
    lic = license_file(info)
    links = {"repository": REPOSITORY}
    if lic:
        links["license"] = f"{REPOSITORY}/blob/main/{lic}"
    technical = {"software": SOFTWARE, "version": settings.APP_VERSION, "backend_version": settings.APP_VERSION}
    for key in ("build_number", "build_date", "commit"):
        if info.get(key):
            technical[key] = info[key]
    kind = install_type(info)
    if kind:
        technical["install_type"] = kind
    app_name = SystemSetting.get("app_name") or SOFTWARE
    return {**CREDITS, "version": settings.APP_VERSION, "app_name": app_name,
            "customized_name": app_name.strip().lower() not in (SOFTWARE.lower(), "labstock manager"),
            "links": links, "technical": technical}


class AboutView(APIView):
    """Disponible para cualquier usuario autenticado, sin permisos administrativos."""

    perm_map = {"GET": None}
    allow_without_2fa = True

    def get(self, request):
        return Response(about_payload())
