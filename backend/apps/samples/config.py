"""Configuración del módulo de muestras (clave `samples` de SystemSetting, editable desde la interfaz)."""
import datetime
import zoneinfo

from django.conf import settings
from django.utils import timezone

from apps.core.models import SystemSetting

DEFAULTS = {
    "enabled": True,
    # Identificador visible del rack: FECHA + SECCIÓN + CORRELATIVO
    "rack_date_format": "DD/MM/YYYY",  # DD/MM/YYYY | DD-MM-YYYY | YYYY-MM-DD | YYYYMMDD | DD/MM/YY
    "rack_separator": " ",
    "rack_section_label": "name",  # name | code
    "rack_digits": 3,
    "rack_prefix": "",
    "rack_suffix": "",
    "rack_barcode_prefix": "R",
    # Escaneo
    "default_fill_mode": "sequential",  # sequential | reuse
    "barcode_min_length": 3,
    "barcode_max_length": 64,
    "barcode_pattern": "",  # expresión regular opcional que deben cumplir los códigos de muestra
    "repeat_window_seconds": 5,  # la misma lectura dentro de este plazo = lectura repetida accidental
    "lock_timeout_minutes": 15,  # sin actividad en una sesión: el rack se puede tomar desde otra sesión
    "sound": True,
    # Alertas
    "occupancy_thresholds": [80, 90, 95],
    "discard_warn_days": 7,
}
DATE_FORMATS = {"DD/MM/YYYY": "%d/%m/%Y", "DD-MM-YYYY": "%d-%m-%Y", "YYYY-MM-DD": "%Y-%m-%d", "YYYYMMDD": "%Y%m%d",
                "DD/MM/YY": "%d/%m/%y", "DD.MM.YYYY": "%d.%m.%Y"}


def get():
    stored = SystemSetting.get("samples") or {}
    out = dict(DEFAULTS)
    out.update({k: v for k, v in stored.items() if k in DEFAULTS})
    return out


def enabled():
    return bool(get()["enabled"])


def tz():
    name = SystemSetting.get("timezone") or settings.TIME_ZONE
    try:
        return zoneinfo.ZoneInfo(name)
    except (zoneinfo.ZoneInfoNotFoundError, ValueError):
        return zoneinfo.ZoneInfo(settings.TIME_ZONE)


def local_now():
    return timezone.now().astimezone(tz())


def local_today() -> datetime.date:
    """Fecha en la zona horaria configurada en BK-LabStock (no la del servidor ni la del navegador)."""
    return local_now().date()
