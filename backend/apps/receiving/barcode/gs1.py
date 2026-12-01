"""Motor de interpretación de cadenas de elementos GS1 (GS1-128, GS1 DataMatrix, GS1 QR, GS1 DataBar).

Admite:
- Identificadores entre paréntesis: ``(01)08806132101521(10)H731B``.
- Cadenas sin paréntesis con separadores FNC1 transmitidos como GS (ASCII 29).
- Cadenas en las que el lector eliminó los separadores. En ese caso un campo de longitud variable puede
  terminar en varias posiciones: el motor enumera **todas** las interpretaciones completas posibles,
  las ordena por plausibilidad y marca el resultado como ambiguo. Nunca elige una por su cuenta.
- Cualquier orden de los identificadores.

No depende de Django: lo usan el servicio de recepción, el simulador y las pruebas.
"""
import calendar
import datetime
import re

from . import gtin as gtin_mod
from .ai_table import AI, CSET82, lookup, needs_fnc1

GS = "\x1d"
MAX_CANDIDATES = 200


def gs1_date(value, today=None):
    """Convierte AAMMDD a fecha según la regla de siglo de GS1 (ventana de 50 años hacia atrás y 49 hacia adelante).

    Día 00 = último día del mes. Devuelve None si la fecha no es válida."""
    if not re.fullmatch(r"\d{6}", value or ""):
        return None
    yy, mm, dd = int(value[0:2]), int(value[2:4]), int(value[4:6])
    if not 1 <= mm <= 12:
        return None
    today = today or datetime.date.today()
    current_century, current_yy = divmod(today.year, 100)
    diff = yy - current_yy
    century = current_century
    if 51 <= diff <= 99:
        century -= 1
    elif -99 <= diff <= -50:
        century += 1
    year = century * 100 + yy
    last = calendar.monthrange(year, mm)[1]
    if dd == 0:
        dd = last
    if dd > last:
        return None
    return datetime.date(year, mm, dd)


def _check_value(ai, value):
    """Valida el dato de un AI. Devuelve un mensaje de error o None."""
    d = AI[ai]
    if not value:
        return "dato vacío"
    if d["fixed"] and len(value) != d["fixed"]:
        return f"debe tener {d['fixed']} caracteres"
    if len(value) > d["max"]:
        return f"supera el máximo de {d['max']} caracteres"
    kind = d["kind"]
    if kind in ("N", "D") and not value.isdigit():
        return "debe ser numérico"
    if kind == "N+X" and not value[:1].isdigit():
        return "debe comenzar con dígitos"
    if kind in ("X", "N+X"):
        bad = sorted({c for c in value if c not in CSET82})
        if bad:
            return "contiene caracteres no permitidos por GS1: " + " ".join(repr(c) for c in bad)
    if kind == "D" and gs1_date(value) is None:
        return f"«{value}» no es una fecha AAMMDD válida"
    return None


def _element(ai, value, check_digits=True):
    d = AI[ai]
    el = {"ai": ai, "title": d["title"], "field": d["field"], "raw": value, "value": value, "error": None}
    if d["kind"] == "D":
        date = gs1_date(value)
        el["value"] = date.isoformat() if date else value
    if check_digits and d["check_digit"] and value.isdigit() and not gtin_mod.has_valid_check_digit(value):
        el["error"] = f"dígito de control incorrecto (se esperaba {gtin_mod.check_digit(value[:-1])})"
    return el


def _enumerate(s, strict):
    """Todas las interpretaciones completas de `s` (sin prefijo de simbología).

    strict=True: un campo variable termina exactamente en el siguiente GS (o al final).
    strict=False: un campo variable puede terminar antes (separadores eliminados por el lector).
    """
    memo = {}

    def from_pos(pos):
        if pos in memo:
            return memo[pos]
        while pos < len(s) and s[pos] == GS:
            pos += 1
        if pos >= len(s):
            return [[]]
        out = []
        ai, d = lookup(s[pos:])
        if ai is None:
            memo[pos] = out
            return out
        start = pos + len(ai)
        nxt = s.find(GS, start)
        limit = len(s) if nxt == -1 else nxt
        if d["fixed"]:
            end = start + d["fixed"]
            value = s[start:end]
            if end <= limit and _check_value(ai, value) is None:
                el = _element(ai, value)
                el["separator_missing"] = False
                for rest in from_pos(end):
                    out.append([el] + rest)
                    if len(out) >= MAX_CANDIDATES:
                        break
        else:
            ends = [limit] if strict else range(start + 1, min(limit, start + d["max"]) + 1)
            for end in ends:
                value = s[start:end]
                if _check_value(ai, value) is not None:
                    if strict:
                        break
                    continue
                el = _element(ai, value)
                el["separator_missing"] = end < len(s) and s[end:end + 1] != GS
                for rest in from_pos(end):
                    out.append([el] + rest)
                    if len(out) >= MAX_CANDIDATES:
                        break
                if len(out) >= MAX_CANDIDATES:
                    break
        memo[pos] = out
        return out

    return from_pos(0)


def _duplicate_ais(elements):
    """GS1 no permite repetir un AI con valores distintos en un mismo código."""
    seen = {}
    for el in elements:
        if seen.setdefault(el["ai"], el["raw"]) != el["raw"]:
            return True
    return False


def _score(elements):
    score = 0
    for el in elements:
        d = AI[el["ai"]]
        score += d["weight"] - 1  # -1 por elemento: a igualdad, se prefiere la lectura con menos cortes
        if d["max"] and not d["fixed"] and len(el["raw"]) <= 2 and d["kind"] != "N":
            score -= 1
        if el["error"]:
            score -= 10
        if (el["ai"] == "90" or el["ai"][:1] == "9") and len(el["ai"]) == 2 and el is not elements[-1]:
            score -= 2  # la información interna suele ir al final
    fields = [el["field"] for el in elements if el["field"] and el["field"] not in ("internal", "measure")]
    if len(fields) != len(set(fields)):
        score -= 5  # el mismo dato dos veces (p. ej. dos lotes) es muy improbable
    return score


def _partial(s):
    """Interpretación parcial fiable: los elementos de longitud fija del comienzo y el resto sin interpretar."""
    pos, elements, note = 0, [], ""
    while pos < len(s):
        if s[pos] == GS:
            pos += 1
            continue
        ai, d = lookup(s[pos:])
        if ai is None:
            note = f"No se reconoce un identificador GS1 en la posición {pos + 1}."
            break
        if not d["fixed"]:
            seg_end = s.find(GS, pos)
            seg = s[pos + len(ai): seg_end if seg_end != -1 else len(s)]
            err = _check_value(ai, seg) if seg_end != -1 or len(seg) <= d["max"] else None
            note = (f"Se detectó el identificador ({ai}) {d['title'].lower()}, pero no fue posible determinar dónde "
                    f"termina su dato" + (f": {err}" if err else "") + ".")
            break
        value = s[pos + len(ai): pos + len(ai) + d["fixed"]]
        err = _check_value(ai, value)
        if err:
            note = f"El identificador ({ai}) {d['title'].lower()} {err}."
            break
        elements.append(_element(ai, value))
        pos += len(ai) + d["fixed"]
    return elements, s[pos:], note


def _parse_parentheses(s):
    parts = re.findall(r"\((\d{2,4})\)([^(]*)", s)
    if not parts or not s.startswith("("):
        return None
    elements, errors = [], []
    for ai, value in parts:
        value = value.replace(GS, "")
        if ai not in AI:
            errors.append(f"Identificador ({ai}) desconocido.")
            elements.append({"ai": ai, "title": "Identificador desconocido", "field": None, "raw": value,
                             "value": value, "error": "identificador desconocido"})
            continue
        err = _check_value(ai, value)
        el = _element(ai, value)
        if err:
            el["error"] = err
        elements.append(el)
    return elements


def parse(text):
    """Interpreta una cadena GS1 ya normalizada (sin prefijo de simbología).

    Devuelve un dict con:
      mode: parentheses | separators | no_separators
      candidates: lista de interpretaciones completas, ordenadas (cada una: elements, score)
      ambiguous: True si hay más de una interpretación completa
      partial: (elements, remainder, note) cuando no hay interpretación completa
    """
    s = text.lstrip(GS)
    if s.startswith("("):
        elements = _parse_parentheses(s)
        if elements is not None:
            return {"mode": "parentheses", "candidates": [{"elements": elements, "score": _score(elements)}],
                    "ambiguous": False, "partial": None}
    has_gs = GS in s
    mode = "separators" if has_gs else "no_separators"
    found = _enumerate(s, strict=True) if has_gs else []
    if not found:
        found = _enumerate(s, strict=False)
    candidates = [{"elements": els, "score": _score(els)} for els in found if not _duplicate_ais(els)]
    candidates.sort(key=lambda c: (-c["score"], len(c["elements"])))
    partial = None if candidates else _partial(s)
    return {"mode": mode, "candidates": candidates, "ambiguous": len(candidates) > 1, "partial": partial}


def missing_separators(elements):
    """True si algún campo variable termina sin separador antes de otro elemento."""
    return any(el.get("separator_missing") for el in elements)


def first_ai_is_plausible(s):
    ai, _ = lookup(s.lstrip(GS))
    return ai is not None
