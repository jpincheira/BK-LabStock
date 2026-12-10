"""Ícono del sistema (1.5.0): favicon del navegador, aplicación instalable (PWA), accesos directos y bandeja.

Se guarda en SystemSetting «app_icon» (separado del logo). Formatos: PNG, ICO y SVG (saneado). No requiere
librerías de imagen: las dimensiones se leen de la cabecera del archivo."""
import base64
import hashlib
import re
import struct
import xml.etree.ElementTree as ET

from django.http import HttpResponse
from django.utils.cache import patch_cache_control
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.audit import audit
from apps.core.exceptions import BusinessError
from apps.core.models import SystemSetting

MAX_BYTES = 512 * 1024
MIN_SIDE, MAX_SIDE = 16, 1024
KEY = "app_icon"
DEFAULT_SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32"><rect width="32" height="32" rx="7" fill="#3368c6"/>'
    '<path d="M13 6h6v2h-1v6.2l6.3 9.6A2 2 0 0 1 22.6 27H9.4a2 2 0 0 1-1.7-3.2L14 14.2V8h-1z" fill="#fff"/>'
    '<path d="M11.2 21h9.6l1.6 2.6a.6.6 0 0 1-.5.9H10.1a.6.6 0 0 1-.5-.9z" fill="#7dd3fc"/></svg>')

_SVG_NS = "http://www.w3.org/2000/svg"
_XLINK = "{http://www.w3.org/1999/xlink}href"
_ALLOWED_TAGS = {"svg", "g", "path", "rect", "circle", "ellipse", "line", "polyline", "polygon", "text", "tspan",
                 "defs", "lineargradient", "radialgradient", "stop", "clippath", "mask", "title", "desc", "use",
                 "symbol", "pattern", "filter", "fegaussianblur", "feoffset", "feblend", "feflood", "fecomposite",
                 "femerge", "femergenode", "fecolormatrix", "metadata"}
_DANGEROUS_CSS = re.compile(r"url\s*\(\s*['\"]?\s*(?!#)|expression\s*\(|javascript:|@import", re.I)


def _png_size(raw):
    if raw[:8] != b"\x89PNG\r\n\x1a\n" or raw[12:16] != b"IHDR":
        raise BusinessError("El archivo no es un PNG válido.")
    return struct.unpack(">II", raw[16:24])


def _ico_size(raw):
    if len(raw) < 22 or raw[:4] != b"\x00\x00\x01\x00":
        raise BusinessError("El archivo no es un ICO válido.")
    count = struct.unpack("<H", raw[4:6])[0]
    if not 1 <= count <= 64 or len(raw) < 6 + 16 * count:
        raise BusinessError("El archivo ICO está dañado.")
    best = 0
    for i in range(count):
        w = raw[6 + 16 * i] or 256
        h = raw[7 + 16 * i] or 256
        size, offset = struct.unpack("<II", raw[6 + 16 * i + 8: 6 + 16 * i + 16])
        if offset + size > len(raw):
            raise BusinessError("El archivo ICO está dañado.")
        if raw[offset:offset + 8] == b"\x89PNG\r\n\x1a\n":  # entradas de 256 px o más se guardan como PNG
            w, h = _png_size(raw[offset:offset + 24])
        best = max(best, min(w, h))
    return best, best


def _num(value):
    m = re.match(r"\s*([0-9.]+)", value or "")
    return float(m.group(1)) if m else None


def sanitize_svg(raw):
    """Devuelve el SVG reescrito solo con elementos y atributos seguros. Rechaza DOCTYPE/ENTITY (XXE, «billion
    laughs»), scripts, manejadores on*, foreignObject y referencias externas."""
    text = raw.decode("utf-8", errors="strict") if isinstance(raw, bytes) else raw
    low = text.lower()
    if "<!doctype" in low or "<!entity" in low:
        raise BusinessError("El SVG no puede contener DOCTYPE ni entidades.")
    try:
        root = ET.fromstring(text)
    except ET.ParseError:
        raise BusinessError("El SVG no es un XML válido.")
    if root.tag.split("}")[-1].lower() != "svg":
        raise BusinessError("El archivo no es un SVG.")
    for el in list(root.iter()):
        tag = el.tag.split("}")[-1].lower() if isinstance(el.tag, str) else ""
        if tag not in _ALLOWED_TAGS:
            raise BusinessError(f"El SVG contiene un elemento no permitido: <{tag}>.")
        for attr in list(el.attrib):
            name = attr.split("}")[-1].lower()
            value = el.attrib[attr]
            if name.startswith("on"):
                raise BusinessError("El SVG no puede contener scripts ni eventos (on…).")
            if name == "href" or attr == _XLINK:
                if not value.strip().startswith("#"):
                    raise BusinessError("El SVG no puede referenciar archivos o sitios externos.")
            if name == "style" or name in ("fill", "stroke", "filter", "clip-path", "mask"):
                if _DANGEROUS_CSS.search(value):
                    raise BusinessError("El SVG contiene estilos con referencias externas.")
        if tag == "style":  # pragma: no cover - <style> no está en la lista permitida
            raise BusinessError("El SVG no puede contener hojas de estilo.")
    w, h = _num(root.get("width")), _num(root.get("height"))
    vb = (root.get("viewBox") or "").replace(",", " ").split()
    if (w is None or h is None) and len(vb) == 4:
        w, h = float(vb[2]), float(vb[3])
    if not w or not h:
        raise BusinessError("El SVG debe indicar su tamaño (viewBox o width/height).")
    ET.register_namespace("", _SVG_NS)
    ET.register_namespace("xlink", "http://www.w3.org/1999/xlink")
    return ET.tostring(root, encoding="unicode").encode("utf-8"), int(w), int(h)


def validate_icon(raw, filename=""):
    """Valida formato, tamaño y dimensiones. Devuelve el diccionario a guardar."""
    if not raw:
        raise BusinessError("Seleccione un archivo.")
    if len(raw) > MAX_BYTES:
        raise BusinessError(f"El ícono no puede superar {MAX_BYTES // 1024} KB.")
    name = (filename or "").lower()
    if raw[:8] == b"\x89PNG\r\n\x1a\n":
        mime, (w, h) = "image/png", _png_size(raw)
    elif raw[:4] == b"\x00\x00\x01\x00":
        mime, (w, h) = "image/x-icon", _ico_size(raw)
    elif name.endswith(".svg") or raw.lstrip()[:5] in (b"<?xml", b"<svg ") or b"<svg" in raw[:512]:
        raw, w, h = sanitize_svg(raw)
        mime = "image/svg+xml"
        w, h = max(w, MIN_SIDE), max(h, MIN_SIDE)  # vectorial: escala a cualquier tamaño
        if abs(w - h) > max(w, h) * 0.25:
            raise BusinessError("El ícono debe ser aproximadamente cuadrado.")
    else:
        raise BusinessError("Formato no admitido. Use PNG, ICO o SVG.")
    if mime != "image/svg+xml":
        if min(w, h) < MIN_SIDE or max(w, h) > MAX_SIDE:
            raise BusinessError(f"Las dimensiones deben estar entre {MIN_SIDE} y {MAX_SIDE} píxeles "
                                f"(el archivo tiene {w}×{h}).")
        if abs(w - h) > max(w, h) * 0.25:
            raise BusinessError(f"El ícono debe ser aproximadamente cuadrado (el archivo tiene {w}×{h}).")
    return {"data": base64.b64encode(raw).decode("ascii"), "mime": mime, "sha256": hashlib.sha256(raw).hexdigest(),
            "width": w, "height": h, "filename": (filename or "")[:120]}


def current_icon():
    """(bytes, mime, etiqueta de versión, origen). Orden: ícono del sistema, favicon de tema (≤1.4.0), predeterminado."""
    icon = SystemSetting.get(KEY)
    if isinstance(icon, dict) and icon.get("data"):
        return base64.b64decode(icon["data"]), icon["mime"], icon["sha256"][:12], "custom"
    fav = (SystemSetting.get("theme") or {}).get("favicon") or ""
    m = re.match(r"data:(image/(?:png|x-icon|vnd\.microsoft\.icon|svg\+xml));base64,(.+)$", fav, re.S)
    if m:
        try:
            raw = base64.b64decode(m.group(2))
            if m.group(1) == "image/svg+xml":
                raw = sanitize_svg(raw)[0]
            return raw, m.group(1), hashlib.sha256(raw).hexdigest()[:12], "theme"
        except Exception:  # noqa: BLE001 - un favicon antiguo inválido no debe romper la página
            pass
    raw = DEFAULT_SVG.encode()
    return raw, "image/svg+xml", hashlib.sha256(raw).hexdigest()[:12], "default"


def icon_info():
    _, mime, version, source = current_icon()
    icon = SystemSetting.get(KEY) or {}
    return {"url": f"/api/branding/icon/?v={version}", "mime": mime, "version": version, "source": source,
            "width": icon.get("width"), "height": icon.get("height"), "filename": icon.get("filename", "")}


class IconView(APIView):
    """GET público (favicon, PWA, bandeja). POST/DELETE: administración de la apariencia."""

    perm_map = {"GET": None, "POST": "custom.manage", "DELETE": "custom.manage"}

    def get_permissions(self):
        return [AllowAny()] if self.request.method == "GET" else super().get_permissions()

    def get_authenticators(self):
        return [] if getattr(self, "request", None) is not None and self.request.method == "GET" \
            else super().get_authenticators()

    def get(self, request):
        if request.query_params.get("info"):
            return Response(icon_info())
        raw, mime, version, _ = current_icon()
        resp = HttpResponse(raw, content_type=mime)
        resp["X-Content-Type-Options"] = "nosniff"
        resp["Content-Security-Policy"] = "default-src 'none'; style-src 'unsafe-inline'; sandbox"
        resp["ETag"] = f'"{version}"'
        patch_cache_control(resp, public=True, max_age=31536000 if request.query_params.get("v") else 300)
        return resp

    def post(self, request):
        f = request.FILES.get("file")
        if f is None:
            raise BusinessError("Seleccione un archivo PNG, ICO o SVG.")
        if f.size > MAX_BYTES:
            raise BusinessError(f"El ícono no puede superar {MAX_BYTES // 1024} KB.")
        value = validate_icon(f.read(), f.name)
        old = SystemSetting.get(KEY) or {}
        SystemSetting.put(KEY, value, request.user)
        audit("app_icon_updated", request=request, entity="branding",
              changes={"icono": [old.get("filename") or "predeterminado", value["filename"] or value["mime"]]})
        return Response(icon_info())

    def delete(self, request):
        """Quita el ícono personalizado y vuelve al predeterminado (también descarta el favicon heredado del tema)."""
        SystemSetting.objects.filter(pk=KEY).delete()  # sin fila = valor predeterminado (None)
        theme = dict(SystemSetting.get("theme") or {})
        if theme.pop("favicon", None):
            SystemSetting.put("theme", theme, request.user)
        audit("app_icon_restored", request=request, entity="branding", detail="Ícono predeterminado restablecido")
        return Response(icon_info())


class ManifestView(APIView):
    """Manifiesto de la aplicación instalable (PWA) con el nombre, el color y el ícono del sistema."""

    permission_classes = [AllowAny]
    authentication_classes = []

    def get(self, request):
        values = SystemSetting.all_values()
        info = icon_info()
        sizes = "any" if info["mime"] == "image/svg+xml" else (
            f"{info['width']}x{info['height']}" if info["width"] else "any")
        name = values.get("app_name") or "BK-LabStock"
        data = {"name": name, "short_name": name[:24], "start_url": "/", "scope": "/", "display": "standalone",
                "lang": "es", "background_color": "#f4f8ff", "theme_color": values.get("primary_color") or "#3368c6",
                "icons": [{"src": info["url"], "type": info["mime"], "sizes": sizes, "purpose": "any"}]}
        resp = Response(data, content_type="application/manifest+json")
        patch_cache_control(resp, public=True, max_age=300)
        return resp
