"""Segundo factor por código temporal (TOTP, RFC 6238), compatible con Google Authenticator, Microsoft
Authenticator, FreeOTP, Aegis, etc. Implementado con la biblioteca estándar: funciona sin Internet."""
import base64
import hashlib
import hmac
import secrets
import struct
import time
from urllib.parse import quote

DIGITS = 6
PERIOD = 30
WINDOW = 1  # tolera un paso antes o después (relojes levemente desfasados)
RECOVERY_CODES = 10


def new_secret():
    return base64.b32encode(secrets.token_bytes(20)).decode().rstrip("=")


def _code(secret, step):
    key = base64.b32decode(secret + "=" * (-len(secret) % 8), casefold=True)
    digest = hmac.new(key, struct.pack(">Q", step), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    value = struct.unpack(">I", digest[offset:offset + 4])[0] & 0x7FFFFFFF
    return str(value % 10 ** DIGITS).zfill(DIGITS)


def current_step(now=None):
    return int((now if now is not None else time.time()) // PERIOD)


def code_at(secret, now=None):
    return _code(secret, current_step(now))


def verify(secret, code, last_step=None, now=None):
    """Devuelve el paso de tiempo aceptado o None. Un paso ya usado no se acepta de nuevo (anti-repetición)."""
    code = "".join(str(code or "").split())
    if not secret or len(code) != DIGITS or not code.isdigit():
        return None
    step = current_step(now)
    for candidate in range(step - WINDOW, step + WINDOW + 1):
        if last_step is not None and candidate <= last_step:
            continue
        if hmac.compare_digest(_code(secret, candidate), code):
            return candidate
    return None


def provisioning_uri(secret, username, issuer):
    label = quote(f"{issuer}:{username}")
    return (f"otpauth://totp/{label}?secret={secret}&issuer={quote(issuer)}"
            f"&algorithm=SHA1&digits={DIGITS}&period={PERIOD}")


def qr_svg(data):
    """Código QR en SVG (sin servicios externos)."""
    from reportlab.graphics import renderSVG
    from reportlab.graphics.barcode.qr import QrCodeWidget
    from reportlab.graphics.shapes import Drawing

    widget = QrCodeWidget(data, barLevel="M")
    x1, y1, x2, y2 = widget.getBounds()
    size = 220
    drawing = Drawing(size, size, transform=[size / (x2 - x1), 0, 0, size / (y2 - y1), 0, 0])
    drawing.add(widget)
    svg = renderSVG.drawToString(drawing)
    return svg[svg.index("<svg"):]


def _normalize_recovery(code):
    return "".join(ch for ch in str(code or "").upper() if ch.isalnum())


def hash_recovery(code):
    return hashlib.sha256(_normalize_recovery(code).encode()).hexdigest()


def new_recovery_codes():
    """Códigos de un solo uso, formato XXXXX-XXXXX. Se guardan solo sus huellas."""
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    codes = []
    for _ in range(RECOVERY_CODES):
        raw = "".join(secrets.choice(alphabet) for _ in range(10))
        codes.append(f"{raw[:5]}-{raw[5:]}")
    return codes, [hash_recovery(c) for c in codes]


def looks_like_recovery(code):
    return len(_normalize_recovery(code)) == 10
