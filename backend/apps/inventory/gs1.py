"""Interpretación de códigos GS1 (GS1-128 / GS1 DataMatrix): GTIN, lote, vencimiento y serie."""
import datetime
import re

GS = "\x1d"
FIXED = {"00": 18, "01": 14, "02": 14, "11": 6, "13": 6, "15": 6, "17": 6}
VARIABLE = {"10", "21", "22", "30", "37", "240", "241"}
NAMES = {"01": "gtin", "10": "lot", "17": "expiry", "15": "best_before", "11": "production", "21": "serial"}


def _date(value):
    try:
        yy, mm, dd = int(value[0:2]), int(value[2:4]), int(value[4:6])
        year = 2000 + yy if yy < 70 else 1900 + yy
        if dd == 0:  # GS1 permite día 00 = último día del mes
            nxt = datetime.date(year + (mm == 12), mm % 12 + 1, 1)
            return nxt - datetime.timedelta(days=1)
        return datetime.date(year, mm, dd)
    except (ValueError, IndexError):
        return None


def parse(code):
    """Devuelve un dict con los identificadores reconocidos, o {} si el código no es GS1."""
    code = re.sub(r"^\](C1|d2|Q3|e0)", "", code.strip())
    result = {}
    if code.startswith("("):
        for ai, value in re.findall(r"\((\d{2,4})\)([^(]*)", code):
            result[NAMES.get(ai, ai)] = value.strip(GS)
    else:
        if not re.match(r"^(01\d{14}|10|17\d{6}|21)", code):
            return {}
        i = 0
        while i < len(code):
            if code[i] == GS:
                i += 1
                continue
            ai = next((a for a in (code[i:i + 2], code[i:i + 3]) if a in FIXED or a in VARIABLE), None)
            if ai is None:
                return {} if not result else result
            i += len(ai)
            if ai in FIXED:
                value, i = code[i:i + FIXED[ai]], i + FIXED[ai]
            else:
                end = code.find(GS, i)
                end = len(code) if end == -1 else end
                value, i = code[i:end], end
            result[NAMES.get(ai, ai)] = value
    for key in ("expiry", "best_before", "production"):
        if key in result:
            result[key] = _date(result[key])
    if "gtin" in result and not re.fullmatch(r"\d{14}", result["gtin"]):
        return {}
    return result
