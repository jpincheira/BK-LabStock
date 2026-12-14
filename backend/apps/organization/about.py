"""«Acerca de» (1.7.0): identidad del software, versión instalada y comprobación manual de actualizaciones.

- La versión es SIEMPRE la instalada: `settings.APP_VERSION`, la misma fuente que leen el instalador, el flujo de
  GitHub Actions y la documentación. Los datos de compilación (commit, fecha, número) vienen de `build_info.json`,
  que genera `installer/tools/build_payload.py`, o de variables de entorno; si no existen, se omiten.
- Los créditos de autoría son constantes del software: no dependen de la personalización institucional.
- La comprobación de actualizaciones es manual, consulta solo la API pública de GitHub y no envía ningún dato de la
  instalación (ni versión, ni institución, ni usuarios). No descarga ni instala nada. No hay telemetría.
"""
import json
import os
import re
import urllib.error
import urllib.request
from pathlib import Path

from django.conf import settings
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.models import SystemSetting

SOFTWARE = "BK-LabStock"
REPOSITORY = "https://github.com/jpincheira/BK-LabStock"
RELEASES_API = "https://api.github.com/repos/jpincheira/BK-LabStock/releases/latest"
BACKEND_DIR = Path(__file__).resolve().parents[2]

CREDITS = {
    "software": SOFTWARE,
    "subtitle": "Laboratory Inventory & Sample Management",
    "tagline": "Sistema integral de gestión de laboratorios",
    "description": ("BK-LabStock es un sistema integral diseñado para optimizar la gestión de reactivos, insumos y "
                    "muestras biológicas, fortaleciendo la trazabilidad, la organización y la eficiencia operativa del "
                    "laboratorio clínico."),
    "author": {"role": "Conceptualización, diseño y dirección del proyecto", "name": "TM. Jorge Pincheira Torres",
               "country": "Chile"},
    "ai": [{"name": "ChatGPT", "by": "OpenAI"}, {"name": "Claude", "by": "Anthropic"}],
    "copyright": {"holder": "Jorge Pincheira Torres", "since": 2026},
    "footer": ["Diseñado en Chile 🇨🇱", "Desarrollado por profesionales de laboratorio, para laboratorios."],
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
    links = {
        "repository": REPOSITORY,
        "releases": f"{REPOSITORY}/releases",
        "issues": f"{REPOSITORY}/issues",
        "documentation": f"{REPOSITORY}#readme",
    }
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


def parse_version(text):
    m = re.match(r"^v?(\d+)\.(\d+)(?:\.(\d+))?$", (text or "").strip())
    return tuple(int(x or 0) for x in m.groups()) if m else None


def fetch_latest_release(timeout=6):
    """Última versión estable publicada. Solo lectura de la API pública; la solicitud no incluye datos locales."""
    req = urllib.request.Request(RELEASES_API, headers={"Accept": "application/vnd.github+json",
                                                        "User-Agent": "BK-LabStock-update-check"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 (URL fija, https)
        data = json.loads(resp.read().decode("utf-8"))
    return {"tag": data.get("tag_name"), "url": data.get("html_url"), "published_at": data.get("published_at"),
            "prerelease": bool(data.get("prerelease")), "draft": bool(data.get("draft"))}


class CheckUpdatesView(APIView):
    """Comprobación MANUAL. Estados: `up_to_date`, `update_available` o `unavailable` (sin conexión, sin versiones
    publicadas o respuesta no reconocida). Nunca falla con error: la aplicación sigue funcionando sin Internet."""

    perm_map = {"POST": None}

    def post(self, request):
        installed = settings.APP_VERSION
        try:
            latest = fetch_latest_release()
        except (urllib.error.URLError, OSError, ValueError, TimeoutError):
            return Response({"status": "unavailable", "installed": installed})
        latest_v, installed_v = parse_version(latest.get("tag")), parse_version(installed)
        if latest_v is None or installed_v is None or latest["prerelease"] or latest["draft"]:
            return Response({"status": "unavailable", "installed": installed})
        if latest_v > installed_v:
            return Response({"status": "update_available", "installed": installed, "latest": latest["tag"].lstrip("v"),
                             "url": latest["url"], "published_at": latest["published_at"]})
        return Response({"status": "up_to_date", "installed": installed, "latest": latest["tag"].lstrip("v")})
