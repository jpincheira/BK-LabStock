"""Plantillas de notificación: eventos, reglas iniciales y presentación (asunto, texto y HTML).

Las variables se escriben {{ variable }}. Los valores se escapan en el HTML; el texto plano se envía tal cual.
"""
import html as _html
import re

from django.utils import timezone

EVENTS = {
    "request_submitted": "Solicitud enviada",
    "request_approved": "Solicitud aprobada",
    "request_rejected": "Solicitud rechazada",
    "changes_requested": "Correcciones solicitadas",
    "request_corrected": "Solicitud corregida",
    "request_reassigned": "Solicitud reasignada",
    "order_issued": "Orden de compra emitida",
    "reception_complete": "Recepción completa",
    "request_overdue": "Solicitud pendiente fuera de plazo",
    "request_escalated": "Solicitud escalada",
    "request_cancelled": "Solicitud cancelada",
    "approver_missing": "Solicitud sin aprobador configurado",
    # 1.5.0: aviso al proveedor (se envía solo tras revisión y confirmación de la persona; ver supplier_notify).
    "supplier_pending_items": "Productos pendientes de entrega (aviso al proveedor)",
}

RECIPIENT_TYPES = {
    "approvers": "Aprobador asignado",
    "requester": "Solicitante",
    "purchasing": "Encargados de compras (permiso «Gestionar solicitudes aprobadas»)",
    "section_responsibles": "Responsables de la sección",
    "new_approver": "Nuevo aprobador (reasignación)",
    "escalation": "Responsables de escalamiento",
    "flow_admins": "Administradores de flujos (permiso «Configurar flujos de aprobación»)",
}

VARIABLES = {
    "numero": "Número de la solicitud", "destinatario": "Nombre de quien recibe el correo",
    "solicitante": "Nombre del solicitante", "seccion": "Sección", "centro_costo": "Centro de costo",
    "fecha": "Fecha de envío", "prioridad": "Prioridad", "fecha_requerida": "Fecha requerida",
    "cantidad_productos": "Cantidad de productos", "importe": "Importe estimado con moneda",
    "importe_aprobado": "Importe aprobado con moneda", "justificacion": "Justificación",
    "observaciones": "Observaciones de la última decisión", "motivo": "Motivo del rechazo",
    "aprobado_por": "Quién aprobó", "revisado_por": "Quién revisó", "fecha_decision": "Fecha de la decisión",
    "aprobadores": "Aprobadores asignados", "estado": "Estado actual", "horas_espera": "Horas en espera",
    "ordenes": "Órdenes de compra asociadas", "enlace": "Enlace a la solicitud", "institucion": "Nombre del laboratorio",
    # Aviso de productos pendientes al proveedor (1.5.0)
    "numero_oc": "N.º de la orden de compra", "fecha_emision": "Fecha de emisión de la orden",
    "proveedor": "Nombre del proveedor", "contacto": "Contacto del proveedor",
    "ultima_recepcion": "Fecha de la última recepción", "productos_pendientes": "Cantidad de productos pendientes",
    "tabla": "Tabla de productos solicitados, recibidos y pendientes", "usuario": "Quién envía el aviso",
    "fecha_entrega_estimada": "Fecha estimada de entrega de la orden",
}

_GREETING = "Estimado/a {{destinatario}}:\n\n"
_SIGN = "\n\nAtentamente,\n\n{{institucion}}"
_DATA = ("- Solicitud: {{numero}}\n- Solicitante: {{solicitante}}\n- Sección: {{seccion}}\n- Fecha: {{fecha}}\n"
         "- Prioridad: {{prioridad}}\n- Productos solicitados: {{cantidad_productos}}\n"
         "- Importe estimado: {{importe}}\n- Justificación: {{justificacion}}\n")

DEFAULT_TEMPLATES = [
    ("request_submitted", ["approvers"], "warning",
     "BK-LabStock | Nueva solicitud de compra pendiente – {{numero}}",
     _GREETING + "Se ha registrado una nueva solicitud de compra que requiere su aprobación.\n\n" + _DATA
     + "\nPara revisar, aprobar o rechazar esta solicitud, ingrese al siguiente enlace:\n\n{{enlace}}" + _SIGN),
    ("request_approved", ["requester", "purchasing"], "info",
     "BK-LabStock | Solicitud de compra aprobada – {{numero}}",
     _GREETING + "Se informa que la siguiente solicitud de compra ha sido aprobada.\n\n- Solicitud: {{numero}}\n"
     "- Solicitante: {{solicitante}}\n- Sección: {{seccion}}\n- Aprobado por: {{aprobado_por}}\n"
     "- Fecha de aprobación: {{fecha_decision}}\n- Importe aprobado: {{importe_aprobado}}\n"
     "- Observaciones: {{observaciones}}\n\nLa solicitud se encuentra disponible para su gestión por el "
     "departamento de compras.\n\nVer solicitud aprobada: {{enlace}}" + _SIGN),
    ("request_rejected", ["requester"], "warning",
     "BK-LabStock | Solicitud de compra rechazada – {{numero}}",
     _GREETING + "Su solicitud de compra ha sido rechazada.\n\n- Solicitud: {{numero}}\n- Sección: {{seccion}}\n"
     "- Revisado por: {{revisado_por}}\n- Fecha: {{fecha_decision}}\n- Motivo del rechazo: {{motivo}}\n"
     "- Observaciones: {{observaciones}}\n\nPuede consultar el detalle de la solicitud ingresando al sistema.\n\n"
     "Ver solicitud: {{enlace}}" + _SIGN),
    ("changes_requested", ["requester"], "warning",
     "BK-LabStock | Correcciones solicitadas – {{numero}}",
     _GREETING + "{{revisado_por}} solicitó correcciones en su solicitud de compra {{numero}} antes de "
     "aprobarla.\n\nCorrecciones solicitadas:\n{{observaciones}}\n\nModifique la solicitud y vuelva a enviarla "
     "para aprobación: {{enlace}}" + _SIGN),
    ("request_corrected", ["approvers"], "warning",
     "BK-LabStock | Solicitud de compra corregida – {{numero}}",
     _GREETING + "{{solicitante}} corrigió y reenvió la solicitud de compra {{numero}}, que requiere su "
     "aprobación.\n\n" + _DATA + "\nRevisar solicitud: {{enlace}}" + _SIGN),
    ("request_reassigned", ["new_approver"], "warning",
     "BK-LabStock | Solicitud de compra reasignada – {{numero}}",
     _GREETING + "Se le asignó la aprobación de la solicitud de compra {{numero}}.\n\n" + _DATA
     + "\nRevisar solicitud: {{enlace}}" + _SIGN),
    ("order_issued", ["requester"], "info",
     "BK-LabStock | Orden de compra emitida – {{numero}}",
     _GREETING + "Se emitió la orden de compra para su solicitud {{numero}}.\n\n- Órdenes de compra: {{ordenes}}\n"
     "- Estado: {{estado}}\n\nVer solicitud: {{enlace}}" + _SIGN),
    ("reception_complete", ["requester", "purchasing"], "info",
     "BK-LabStock | Recepción completa – {{numero}}",
     _GREETING + "Se recibió la totalidad de lo autorizado en la solicitud de compra {{numero}} "
     "({{seccion}}).\n\n- Órdenes de compra: {{ordenes}}\n\nVer solicitud: {{enlace}}" + _SIGN),
    ("request_overdue", ["approvers"], "warning",
     "BK-LabStock | Recordatorio: solicitud de compra pendiente – {{numero}}",
     _GREETING + "La solicitud de compra {{numero}} lleva {{horas_espera}} horas pendiente de su aprobación.\n\n"
     + _DATA + "\nRevisar solicitud: {{enlace}}" + _SIGN),
    ("request_escalated", ["escalation"], "critical",
     "BK-LabStock | Solicitud de compra escalada – {{numero}}",
     _GREETING + "La solicitud de compra {{numero}} lleva {{horas_espera}} horas sin respuesta de "
     "{{aprobadores}} y se escaló a usted para su resolución.\n\n" + _DATA + "\nRevisar solicitud: {{enlace}}"
     + _SIGN),
    ("request_cancelled", ["requester"], "info",
     "BK-LabStock | Solicitud de compra cancelada – {{numero}}",
     _GREETING + "La solicitud de compra {{numero}} ({{seccion}}) fue cancelada.\n\n- Observaciones: "
     "{{observaciones}}\n\nVer solicitud: {{enlace}}" + _SIGN),
    ("approver_missing", ["requester", "flow_admins"], "critical",
     "BK-LabStock | Solicitud de compra sin aprobador – {{numero}}",
     _GREETING + "La solicitud de compra {{numero}} de {{solicitante}} ({{seccion}}) no pudo enviarse a "
     "aprobación porque no hay un aprobador válido configurado.\n\nRevise Administración → Flujos de "
     "aprobación de compras.\n\nVer solicitud: {{enlace}}" + _SIGN),
    ("supplier_pending_items", [], "info",
     "Productos pendientes de entrega – OC N.º {{numero_oc}}",
     "Estimados:\n\nJunto con saludar, informamos que hemos recibido parcialmente los productos correspondientes a la "
     "orden de compra N.º {{numero_oc}}, emitida el {{fecha_emision}}. La última recepción se registró el "
     "{{ultima_recepcion}}.\n\nA continuación, se detallan los productos pendientes de entrega:\n\n{{tabla}}\n\n"
     "Agradeceremos informar la fecha estimada de despacho de los productos pendientes.\n\nSaludos cordiales,\n\n"
     "{{usuario}}\n{{institucion}}"),
]


def ensure_templates(Template=None):
    """Crea las reglas iniciales que falten. No modifica las ya personalizadas."""
    if Template is None:
        from .models import NotificationTemplate as Template
    for event, recipients, severity, subject, body in DEFAULT_TEMPLATES:
        Template.objects.get_or_create(event=event, defaults={
            "name": EVENTS[event], "recipient_types": recipients, "subject": subject, "body": body,
            "severity": severity, "include_items": event not in ("approver_missing", "request_cancelled")})


_VAR = re.compile(r"\{\{\s*([a-z_]+)\s*\}\}")


def render_text(template, variables):
    return _VAR.sub(lambda m: str(variables.get(m.group(1), "")), template or "")


def render_html(body, variables, items=None, branding=None):
    """HTML sobrio, compatible con clientes de correo: texto, tabla de productos, botón, logo y firma."""
    branding = branding or {}
    esc = {k: _html.escape(str(v)) for k, v in variables.items()}
    text = _html.escape(body or "")
    text = _VAR.sub(lambda m: esc.get(m.group(1), ""), text)
    link = variables.get("enlace", "")
    if link:
        # El enlace se muestra como botón «Revisar solicitud de compra».
        button = (f'<a href="{_html.escape(link)}" style="display:inline-block;background:#3368c6;color:#fff;'
                  'padding:10px 18px;border-radius:6px;text-decoration:none;font-weight:600">'
                  'Revisar solicitud de compra</a>')
        text = text.replace(_html.escape(link), button)
    paragraphs = "".join(f'<p style="margin:0 0 12px">{p.replace(chr(10), "<br>")}</p>'
                         for p in text.split("\n\n"))
    table = ""
    if items:
        head = "".join(f'<th style="text-align:left;padding:6px;border-bottom:1px solid #ccc">{_html.escape(h)}</th>'
                       for h in items[0])
        rows = "".join("<tr>" + "".join(f'<td style="padding:6px;border-bottom:1px solid #eee">'
                                        f"{_html.escape(str(c))}</td>" for c in r) + "</tr>" for r in items[1:])
        table = (f'<table style="border-collapse:collapse;width:100%;font-size:13px;margin:8px 0 16px">'
                 f"<thead><tr>{head}</tr></thead><tbody>{rows}</tbody></table>")
        # La tabla va antes del enlace de revisión.
        marker = '<p style="margin:0 0 12px">Para revisar'
        paragraphs = paragraphs.replace(marker, table + marker, 1) if marker in paragraphs else paragraphs + table
    logo = (f'<img src="{_html.escape(branding["logo"])}" alt="" style="max-height:48px;margin-bottom:16px">'
            if branding.get("logo") else "")
    signature = (f'<p style="margin-top:16px;color:#555;font-size:12px">{_html.escape(branding["signature"])}</p>'
                 if branding.get("signature") else "")
    return (f'<div style="font-family:Arial,Helvetica,sans-serif;font-size:14px;color:#222;max-width:680px">'
            f"{logo}{paragraphs}{signature}</div>")


def items_text(items):
    if not items:
        return ""
    widths = [max(len(str(r[i])) for r in items) for i in range(len(items[0]))]
    lines = ["  ".join(str(c).ljust(w) for c, w in zip(r, widths)) for r in items]
    lines.insert(1, "  ".join("-" * w for w in widths))
    return "\n".join(lines)


def now_text():
    return timezone.localtime().strftime("%d-%m-%Y %H:%M")
