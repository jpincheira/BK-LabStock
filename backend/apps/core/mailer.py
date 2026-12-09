"""Envío de correo por SMTP configurable desde la aplicación (Configuración → Correo electrónico).

La contraseña SMTP se guarda cifrada (Fernet, con una clave derivada de DJANGO_SECRET_KEY) y nunca se
devuelve por la API ni se escribe en registros. Cada envío queda en EmailLog (sin el contenido)."""
import base64
import hashlib
import logging

from cryptography.fernet import Fernet, InvalidToken
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.mail import EmailMultiAlternatives, get_connection
from django.core.validators import validate_email

from .models import EmailLog, SystemSetting

log = logging.getLogger(__name__)

DEFAULTS = {"enabled": False, "host": "", "port": 587, "security": "starttls", "username": "",
            "password_enc": "", "from_email": "", "from_name": "",
            # Notificaciones de flujos (solicitudes de compra): activación, copia a destinatarios adicionales y
            # URL base con la que se arman los enlaces de los correos.
            "notifications_enabled": True, "extra_recipients": "", "base_url": ""}
PUBLIC_FIELDS = ("enabled", "host", "port", "security", "username", "from_email", "from_name",
                 "notifications_enabled", "extra_recipients", "base_url")


class MailError(Exception):
    pass


def _fernet():
    key = hashlib.sha256(f"labstock-smtp:{settings.SECRET_KEY}".encode()).digest()
    return Fernet(base64.urlsafe_b64encode(key))


def encrypt(secret):
    return _fernet().encrypt(secret.encode()).decode() if secret else ""


def decrypt(token):
    if not token:
        return ""
    try:
        return _fernet().decrypt(token.encode()).decode()
    except InvalidToken:
        raise MailError("No se pudo descifrar la contraseña SMTP (¿cambió DJANGO_SECRET_KEY?). Ingrésela de nuevo.")


def config():
    return {**DEFAULTS, **(SystemSetting.get("email") or {})}


def public_config():
    cfg = config()
    return {**{k: cfg[k] for k in PUBLIC_FIELDS}, "has_password": bool(cfg["password_enc"])}


def save_config(data, user=None):
    cfg = config()
    for key in PUBLIC_FIELDS:
        if key in data:
            cfg[key] = data[key]
    if data.get("password"):
        cfg["password_enc"] = encrypt(str(data["password"]))
    elif data.get("clear_password"):
        cfg["password_enc"] = ""
    cfg["port"] = int(cfg["port"] or 0)
    if cfg["security"] not in ("starttls", "ssl", "none"):
        raise MailError("Cifrado no válido.")
    if cfg.get("extra_recipients"):
        cfg["extra_recipients"] = ", ".join(parse_recipients(cfg["extra_recipients"]))
    base = str(cfg.get("base_url") or "").strip().rstrip("/")
    if base and not base.startswith(("http://", "https://")):
        raise MailError("La URL base debe comenzar con http:// o https:// (p. ej. https://labstock.bklab.cl).")
    cfg["base_url"] = base
    if cfg["enabled"]:
        if not cfg["host"] or not (0 < cfg["port"] < 65536):
            raise MailError("Indique el servidor SMTP y un puerto válido.")
        try:
            validate_email(cfg["from_email"])
        except ValidationError:
            raise MailError("Indique un remitente válido (p. ej. inventario@bklab.cl).")
    SystemSetting.put("email", cfg, user)
    return cfg


def parse_recipients(value):
    """Lista de correos desde texto separado por comas, punto y coma o saltos de línea."""
    items = value if isinstance(value, (list, tuple)) else str(value or "").replace(";", ",").replace("\n", ",").split(",")
    out = []
    for item in items:
        item = str(item).strip()
        if not item:
            continue
        try:
            validate_email(item)
        except ValidationError:
            raise MailError(f"Correo no válido: {item}")
        if item.lower() not in {o.lower() for o in out}:
            out.append(item)
    return out


def is_enabled():
    cfg = config()
    return bool(cfg["enabled"] and cfg["host"] and cfg["from_email"])


def _connection(cfg):
    if settings.EMAIL_BACKEND != "django.core.mail.backends.smtp.EmailBackend":
        return get_connection()  # pruebas automáticas: backend en memoria
    return get_connection(
        "django.core.mail.backends.smtp.EmailBackend", host=cfg["host"], port=cfg["port"],
        username=cfg["username"] or None, password=decrypt(cfg["password_enc"]) or None,
        use_tls=cfg["security"] == "starttls", use_ssl=cfg["security"] == "ssl", timeout=20)


def send(*, kind, to, subject, body, html=None, attachments=(), user=None, raise_errors=True, cc=(), bcc=()):
    """Envía un correo y lo registra. `attachments`: [(nombre, bytes, tipo MIME)]."""
    cfg = config()
    recipients = parse_recipients(to)
    cc, bcc = parse_recipients(cc), parse_recipients(bcc)
    if not recipients:
        raise MailError("No hay destinatarios.")
    entry = EmailLog(kind=kind, to=", ".join(recipients)[:1000], subject=subject[:250], user=user)
    try:
        if not is_enabled():
            raise MailError("El envío de correo no está configurado (Configuración → Correo electrónico).")
        sender = f'{cfg["from_name"]} <{cfg["from_email"]}>' if cfg["from_name"] else cfg["from_email"]
        msg = EmailMultiAlternatives(subject, body, sender, recipients, connection=_connection(cfg), cc=cc or None,
                                     bcc=bcc or None)
        if html:
            msg.attach_alternative(html, "text/html")
        for name, content, mime in attachments:
            msg.attach(name, content, mime)
        msg.send()
        entry.status = EmailLog.Status.OK
    except Exception as exc:  # noqa: BLE001 — se informa el motivo sin credenciales
        entry.status = EmailLog.Status.FAILED
        entry.error = (str(exc) if isinstance(exc, MailError) else f"{type(exc).__name__}: {exc}")[:500]
        log.warning("Fallo de correo (%s): %s", kind, entry.error)
    entry.save()
    if entry.status == EmailLog.Status.FAILED and raise_errors:
        raise MailError(f"No se pudo enviar el correo: {entry.error}")
    return entry


def base_url():
    """URL pública de la aplicación para los enlaces de los correos (Configuración → Correo electrónico)."""
    return str(config().get("base_url") or "").rstrip("/")
