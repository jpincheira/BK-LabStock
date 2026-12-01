"""Reglas de interpretación configurables para códigos propietarios (no GS1).

Una regla es un dict (así el simulador puede probar una regla aún no guardada) con las claves:

    mode: "positions" | "separator" | "regex"
    prefix, suffix, min_length, max_length, regex, separator, date_format
    gtin_start, gtin_end, ref_start, ref_end, lot_start, lot_end, expiry_start, expiry_end,
    mfg_start, mfg_end, serial_start, serial_end

- positions: posiciones de caracteres 1-based e inclusivas sobre el código completo (incluido el prefijo).
- separator: se quitan prefijo y sufijo, se divide por el separador y `<campo>_start` es el número de segmento.
- regex: expresión regular aplicada al código completo con grupos con nombre
  (gtin, ref, lot, expiry, mfg, serial).
En los modos positions y separator la expresión regular, si existe, actúa como filtro adicional.
"""
import calendar
import datetime
import re

from . import gtin as gtin_mod

FIELDS = [("gtin", "GTIN"), ("ref", "Referencia"), ("lot", "Lote"), ("expiry", "Vencimiento"),
          ("mfg", "Fabricación"), ("serial", "Número de serie")]
DATE_FIELDS = {"expiry", "mfg"}
DATE_TOKENS = {"YYYY": r"(?P<Y4>\d{4})", "YY": r"(?P<Y2>\d{2})", "MM": r"(?P<M>\d{2})", "DD": r"(?P<D>\d{2})"}
DATE_FORMATS = ["YYMMDD", "YYYYMMDD", "DDMMYY", "DDMMYYYY", "MMYY", "YYMM", "MMYYYY", "YYYYMM", "YYYY-MM-DD",
                "DD/MM/YYYY", "DD-MM-YYYY", "DD.MM.YYYY", "MM/YYYY", "YYYY/MM/DD"]


def _date_regex(fmt):
    out, i = "", 0
    while i < len(fmt):
        for tok in ("YYYY", "YY", "MM", "DD"):
            if fmt.startswith(tok, i):
                out += DATE_TOKENS[tok]
                i += len(tok)
                break
        else:
            out += re.escape(fmt[i])
            i += 1
    return out


def parse_date(value, fmt, end_of_month=True):
    """Convierte `value` según `fmt` (tokens YYYY, YY, MM, DD). Sin día: último día del mes para
    vencimientos, primer día para otras fechas. Devuelve (fecha, error)."""
    fmt = fmt or "YYMMDD"
    m = re.fullmatch(_date_regex(fmt), (value or "").strip())
    if not m:
        return None, f"«{value}» no coincide con el formato de fecha {fmt}."
    g = m.groupdict()
    year = int(g["Y4"]) if g.get("Y4") else 2000 + int(g["Y2"]) if g.get("Y2") else None
    month = int(g["M"]) if g.get("M") else None
    if year is None or month is None or not 1 <= month <= 12:
        return None, f"«{value}» no es una fecha válida ({fmt})."
    last = calendar.monthrange(year, month)[1]
    if g.get("D"):
        day = int(g["D"])
        day = last if day == 0 else day
    else:
        day = last if end_of_month else 1
    if not 1 <= day <= last:
        return None, f"«{value}» no es una fecha válida ({fmt})."
    return datetime.date(year, month, day), None


def validate_rule(rule):
    """Errores de configuración de una regla (lista vacía si es válida)."""
    errors = []
    mode = rule.get("mode") or "positions"
    if mode not in ("positions", "separator", "regex"):
        errors.append("Modo de interpretación no válido.")
    lo, hi = rule.get("min_length"), rule.get("max_length")
    if lo is not None and hi is not None and int(lo) > int(hi):
        errors.append("La longitud mínima no puede ser mayor que la máxima.")
    pattern = None
    if rule.get("regex"):
        try:
            pattern = re.compile(rule["regex"])
        except re.error as exc:
            errors.append(f"Expresión regular no válida: {exc}.")
    if mode == "regex":
        if pattern is None:
            errors.append("El modo «expresión regular» requiere una expresión.")
        elif not set(pattern.groupindex) & {f for f, _ in FIELDS}:
            errors.append("La expresión regular debe tener al menos un grupo con nombre: "
                          + ", ".join(f"(?P<{f}>…)" for f, _ in FIELDS) + ".")
    if mode == "separator" and not rule.get("separator"):
        errors.append("El modo «separador» requiere indicar el separador.")
    defined = 0
    for f, label in FIELDS:
        s, e = rule.get(f"{f}_start"), rule.get(f"{f}_end")
        if mode == "regex":
            continue
        if s in (None, "") and e in (None, ""):
            continue
        defined += 1
        if s in (None, "") or (mode == "positions" and e in (None, "")):
            errors.append(f"{label}: indique la posición inicial y final.")
            continue
        s = int(s)
        if s < 1:
            errors.append(f"{label}: la posición inicial debe ser 1 o mayor.")
        if mode == "positions":
            e = int(e)
            if e < s:
                errors.append(f"{label}: la posición final no puede ser menor que la inicial.")
            if hi not in (None, "") and e > int(hi):
                errors.append(f"{label}: la posición final supera la longitud máxima.")
    if mode != "regex" and not defined:
        errors.append("Defina al menos un dato a extraer (GTIN, referencia, lote, vencimiento, fabricación o serie).")
    if mode == "positions":
        spans = sorted((int(rule[f"{f}_start"]), int(rule[f"{f}_end"]), label) for f, label in FIELDS
                       if rule.get(f"{f}_start") not in (None, "") and rule.get(f"{f}_end") not in (None, ""))
        for (s1, e1, l1), (s2, e2, l2) in zip(spans, spans[1:]):
            if s2 <= e1:
                errors.append(f"Las posiciones de {l1} y {l2} se superponen.")
    fmt = rule.get("date_format") or "YYMMDD"
    if not re.search(r"YY|MM", fmt):
        errors.append("El formato de fecha debe contener al menos el año y el mes (YY o YYYY, MM).")
    return errors


def matches(rule, code):
    """True si el código cumple los filtros de la regla (prefijo, sufijo, longitudes y expresión)."""
    if rule.get("prefix") and not code.startswith(rule["prefix"]):
        return False
    if rule.get("suffix") and not code.endswith(rule["suffix"]):
        return False
    if rule.get("min_length") not in (None, "") and len(code) < int(rule["min_length"]):
        return False
    if rule.get("max_length") not in (None, "") and len(code) > int(rule["max_length"]):
        return False
    if rule.get("regex"):
        try:
            if not re.fullmatch(rule["regex"], code):
                return False
        except re.error:
            return False
    return True


def apply(rule, code):
    """Aplica la regla. Devuelve None si no corresponde, o {"data": {...}, "messages": [...]}."""
    if validate_rule(rule) or not matches(rule, code):
        return None
    mode = rule.get("mode") or "positions"
    raw = {}
    if mode == "regex":
        m = re.fullmatch(rule["regex"], code)
        raw = {k: v for k, v in m.groupdict().items() if v not in (None, "") and k in dict(FIELDS)}
    elif mode == "separator":
        body = code
        if rule.get("prefix"):
            body = body[len(rule["prefix"]):]
        if rule.get("suffix"):
            body = body[: len(body) - len(rule["suffix"])]
        parts = body.split(rule["separator"])
        for f, _ in FIELDS:
            idx = rule.get(f"{f}_start")
            if idx not in (None, "") and 1 <= int(idx) <= len(parts) and parts[int(idx) - 1] != "":
                raw[f] = parts[int(idx) - 1]
    else:
        for f, _ in FIELDS:
            s, e = rule.get(f"{f}_start"), rule.get(f"{f}_end")
            if s not in (None, "") and e not in (None, ""):
                value = code[int(s) - 1:int(e)]
                if value:
                    raw[f] = value
    data, messages = {}, []
    for f, label in FIELDS:
        if f not in raw:
            continue
        value = raw[f].strip()
        if f == "gtin":
            g, err = gtin_mod.validate(value)
            data["gtin"] = g or value
            if err:
                messages.append({"level": "error", "code": "gtin_invalid", "text": f"GTIN {value}: {err}"})
        elif f in DATE_FIELDS:
            date, err = parse_date(value, rule.get("date_format"), end_of_month=(f == "expiry"))
            key = "expiry_date" if f == "expiry" else "manufacture_date"
            data[key] = date.isoformat() if date else None
            if err:
                messages.append({"level": "error", "code": "date_invalid", "text": f"{label}: {err}"})
        else:
            data[{"ref": "reference", "lot": "lot", "serial": "serial"}[f]] = value
    return {"data": data, "messages": messages, "raw_fields": raw}
