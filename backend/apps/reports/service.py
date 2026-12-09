"""Generación de informes en archivo: la usan la descarga, el envío por correo y los informes programados."""
from django.utils import timezone

from apps.core.exceptions import BusinessError

from . import export
from .definitions import get_report

CONTENT_TYPES = {
    "csv": "text/csv; charset=utf-8",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "pdf": "application/pdf",
}


def get_spec(code, user):
    spec = get_report(code)
    if spec is None or (spec["perm"] and not user.has_code(spec["perm"])):
        raise BusinessError("Informe no disponible.")
    return spec


def render(code, user, params, fmt, filters):
    """Devuelve (título, bytes, tipo MIME, nombre de archivo, filas). Respeta permisos y secciones de `user`."""
    spec = get_spec(code, user)
    if fmt not in CONTENT_TYPES:
        raise BusinessError("Formato no válido.")
    columns, rows = spec["fn"](user, params)
    meta = filters + [("Fecha de emisión", timezone.localtime().strftime("%d-%m-%Y %H:%M")),
                      ("Usuario responsable", user.get_full_name() or user.username)]
    if fmt == "csv":
        data = export.to_csv(columns, rows)
    elif fmt == "xlsx":
        data = export.to_xlsx(spec["title"], columns, rows, meta)
    else:
        if len(rows) > 5000:
            raise BusinessError("El informe supera las 5.000 filas: acote los filtros o exporte a Excel o CSV.")
        data = export.to_pdf(spec["title"], columns, rows, filters, user=user, signatures=spec["signatures"])
    stamp = timezone.localtime().strftime("%Y%m%d-%H%M")
    return spec["title"], data, CONTENT_TYPES[fmt], f"{code}-{stamp}.{fmt}", len(rows)
