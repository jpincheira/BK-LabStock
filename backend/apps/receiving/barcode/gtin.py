"""GTIN: dígito de control, normalización a GTIN-14 y expansión de UPC-E."""
import re


def check_digit(body):
    """Dígito de control GS1 (módulo 10, pesos 3-1 desde la derecha) para `body` sin el dígito final."""
    total = sum(int(c) * (3 if i % 2 == 0 else 1) for i, c in enumerate(reversed(body)))
    return (10 - total % 10) % 10


def has_valid_check_digit(code):
    return bool(re.fullmatch(r"\d{2,}", code or "")) and check_digit(code[:-1]) == int(code[-1])


def upce_to_upca(code):
    """Expande un UPC-E de 8 dígitos (sistema numérico 0 o 1) a UPC-A de 12. Devuelve None si no aplica."""
    if not re.fullmatch(r"[01]\d{7}", code or ""):
        return None
    ns, d, cd = code[0], code[1:7], code[7]
    last = d[5]
    if last in "012":
        body = d[0:2] + last + "0000" + d[2:5]
    elif last == "3":
        body = d[0:3] + "00000" + d[3:5]
    elif last == "4":
        body = d[0:4] + "00000" + d[4]
    else:
        body = d[0:5] + "0000" + last
    upca = ns + body + cd
    return upca if has_valid_check_digit(upca) else None


def normalize(code):
    """Normaliza un GTIN-8, -12, -13 o -14 a 14 dígitos (texto, conservando ceros a la izquierda).

    Devuelve None si `code` no tiene la forma de un GTIN. No valida el dígito de control: use `validate`.
    """
    code = (code or "").strip()
    if not re.fullmatch(r"\d{8}|\d{12}|\d{13}|\d{14}", code):
        return None
    return code.zfill(14)


def variants(gtin14):
    """Representaciones equivalentes de un GTIN-14 para buscar en campos heredados (14, 13, 12 y 8 dígitos)."""
    if not gtin14 or len(gtin14) != 14:
        return set()
    out = {gtin14}
    for size in (13, 12, 8):
        if gtin14[: 14 - size].strip("0") == "":
            out.add(gtin14[14 - size:])
    return out


def kind(gtin14):
    """GTIN-8, GTIN-12, GTIN-13 o GTIN-14 según los ceros iniciales."""
    if gtin14.startswith("000000"):
        return "GTIN-8"
    if gtin14.startswith("00"):
        return "GTIN-12"
    if gtin14.startswith("0"):
        return "GTIN-13"
    return "GTIN-14"


def validate(code):
    """Devuelve (gtin14, error). `error` es None si el GTIN es válido."""
    g = normalize(code)
    if g is None:
        return None, "El GTIN debe tener 8, 12, 13 o 14 dígitos."
    if not has_valid_check_digit(g):
        return g, f"Dígito de control del GTIN incorrecto (se esperaba {check_digit(g[:-1])})."
    return g, None
