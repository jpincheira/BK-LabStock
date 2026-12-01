"""Interpretación de un código leído: simbología, contenido (GS1, GTIN, regla propietaria o texto) y datos.

`interpret(raw, rules=[...])` no consulta la base de datos: devuelve lo que el código dice. La
identificación del producto en el catálogo y las validaciones de negocio las hace `apps.receiving.services`.

Principios:
- El código original se conserva siempre (`raw`).
- La simbología (cómo se imprimió) se distingue del contenido (qué estructura tienen los datos): un
  DataMatrix o un Code 128 no necesariamente contienen datos GS1.
- Si faltan separadores y existe más de una interpretación, se devuelven todas (`candidates`) y
  `ambiguous=True`. `data` contiene solo los datos en que coinciden todas.
"""
import re

from . import gs1, rules as rules_mod
from . import gtin as gtin_mod
from .ai_table import CSET82

GS = gs1.GS

AIM = {
    "]C0": ("code128", "Code 128"), "]C1": ("gs1_128", "GS1-128"), "]C2": ("code128", "Code 128"),
    "]C4": ("code128", "Code 128"), "]d0": ("datamatrix", "DataMatrix"), "]d1": ("datamatrix", "DataMatrix"),
    "]d2": ("gs1_datamatrix", "GS1 DataMatrix"), "]d3": ("datamatrix", "DataMatrix"),
    "]Q0": ("qr", "Código QR"), "]Q1": ("qr", "Código QR"), "]Q2": ("qr", "Código QR"),
    "]Q3": ("gs1_qr", "GS1 QR Code"), "]Q4": ("qr", "Código QR"), "]Q5": ("gs1_qr", "GS1 QR Code"),
    "]e0": ("gs1_databar", "GS1 DataBar"), "]E0": ("ean13", "EAN-13 / UPC-A / UPC-E"), "]E4": ("ean8", "EAN-8"),
    "]E3": ("ean13", "EAN-13 con complemento"), "]I0": ("itf", "ITF (2 de 5 intercalado)"),
    "]I1": ("itf", "ITF (2 de 5 intercalado)"), "]A0": ("code39", "Code 39"), "]A1": ("code39", "Code 39"),
    "]A3": ("code39", "Code 39"), "]A4": ("code39", "Code 39 ASCII completo"),
    "]A7": ("code39", "Code 39 ASCII completo"), "]z0": ("aztec", "Aztec"), "]J1": ("gs1_dotcode", "GS1 DotCode"),
}
GS1_SYMBOLOGIES = {"gs1_128", "gs1_datamatrix", "gs1_qr", "gs1_databar", "gs1_dotcode"}
SYMBOLOGY_LABELS = {"ean13": "EAN-13", "ean8": "EAN-8", "upca": "UPC-A", "upce": "UPC-E", "itf14": "ITF-14",
                    "unknown": "No informada por el lector"}

# Caracteres que el lector suele producir cuando su distribución de teclado no coincide con la del equipo.
LAYOUT_SUSPECTS = set("’‘´`¨¿¡?ñÑçÇ«»°¬")
TYPOGRAPHIC = {"’": "'", "‘": "'", "“": '"', "”": '"', "–": "-", "—": "-"}
GS_TOKENS = ("<GS>", "{GS}", "[GS]", "␝", "\\x1d", "\\u001d")

DATA_KEYS = ("gtin", "lot", "expiry_date", "manufacture_date", "serial", "reference")
FIELD_LABELS = {"gtin": "GTIN", "lot": "Lote", "expiry_date": "Vencimiento", "manufacture_date": "Fabricación",
                "serial": "Número de serie", "reference": "Referencia"}


def _msg(level, code, text):
    return {"level": level, "code": code, "text": text}


def normalize(raw, gs_substitutes=()):
    """Limpia la lectura: espacios y saltos de línea finales, separadores escritos como texto, comillas
    tipográficas. Devuelve (texto, simbología, mensajes)."""
    messages = []
    text = (raw or "").replace("\r", "").replace("\n", "").strip(" \t")
    for tok in tuple(GS_TOKENS) + tuple(s for s in gs_substitutes if s):
        if tok in text:
            text = text.replace(tok, GS)
    symbology = None
    m = re.match(r"^\][A-Za-z][0-9A-Za-z]", text)
    if m:
        symbology = AIM.get(m.group(0), ("unknown", f"Identificador de simbología {m.group(0)}"))
        symbology = {"code": symbology[0], "name": symbology[1], "source": "aim", "aim": m.group(0)}
        text = text[3:]
    text = text.lstrip(GS)  # FNC1 inicial transmitido como GS
    fixed = "".join(TYPOGRAPHIC.get(c, c) for c in text)
    if fixed != text:
        found = sorted({c for c in text if c in TYPOGRAPHIC})
        messages.append(_msg("warning", "typographic", "El código contenía caracteres tipográficos ("
                             + " ".join(found) + ") que se reemplazaron por su equivalente simple. "
                             "Suele ocurrir al copiar el código desde un documento o por la configuración "
                             "de teclado del lector. Revise el resultado."))
        text = fixed
    suspects = sorted({c for c in (raw or "") if c in LAYOUT_SUSPECTS})
    if suspects:
        messages.append(_msg("warning", "keyboard_layout", "El código contiene " + " ".join(f"«{c}»" for c in suspects)
                             + ", caracteres que suelen aparecer cuando el lector está configurado con una "
                             "distribución de teclado distinta a la del computador. Verifique la "
                             "configuración del lector (por ejemplo, «Español - Latinoamérica»)."))
    return text, symbology, messages


def _data_from_elements(elements):
    data, extra = {}, []
    for el in elements:
        f = el["field"]
        if f == "gtin":
            data["gtin"] = el["raw"]
        elif f == "lot":
            data["lot"] = el["raw"]
        elif f == "expiry_date":
            data["expiry_date"] = el["value"]
        elif f == "manufacture_date":
            data["manufacture_date"] = el["value"]
        elif f == "serial":
            data["serial"] = el["raw"]
        elif f == "additional_id":
            data["reference"] = el["raw"]
            extra.append({"ai": el["ai"], "title": el["title"], "value": el["value"]})
        else:
            extra.append({"ai": el["ai"], "title": el["title"], "value": el["value"]})
    if "gtin" not in data:
        content = next((el for el in elements if el["field"] == "content_gtin"), None)
        if content:
            data["gtin"] = content["raw"]
    data["extra"] = extra
    return data


def _common(datas):
    """Datos en que coinciden todas las interpretaciones."""
    if not datas:
        return {"extra": []}
    out = {}
    for key in DATA_KEYS:
        values = {d.get(key) for d in datas}
        if len(values) == 1 and None not in values:
            out[key] = values.pop()
    out["extra"] = []
    return out


def _label(data):
    parts = [f"{FIELD_LABELS[k]}: {data[k]}" for k in DATA_KEYS if data.get(k) and k != "gtin"]
    parts += [f"({e['ai']}) {e['value']}" for e in data.get("extra", []) if e["ai"] != "240"]
    return " · ".join(parts) or "Sin datos adicionales"


def _guess_symbology(text, content):
    if content == "gtin":
        n = len(text)
        return {8: "ean8", 12: "upca", 13: "ean13", 14: "itf14"}.get(n, "unknown")
    return "unknown"


def _rule_result(rule, text, messages, note=None):
    res = rules_mod.apply(rule, text)
    if res is None:
        return None
    msgs = list(messages)
    if note:
        msgs.append(_msg("info", "rule_over_gs1", note))
    msgs += res["messages"]
    label = f"{rule.get('manufacturer') or ''} · {rule.get('name') or ''}".strip(" ·")
    msgs.insert(0, _msg("info", "rule", f"Interpretado con la regla «{label}» (versión {rule.get('version', 1)})."))
    data = dict(res["data"])
    data["extra"] = []
    return {"content": "rule", "content_label": "Formato propietario (regla configurada)",
            "rule": {"id": rule.get("id"), "version": rule.get("version", 1), "name": label},
            "data": data, "candidates": [], "ambiguous": False, "complete": True, "messages": msgs,
            "gs1": None}


def interpret(raw, rules=(), gs_substitutes=()):
    """Interpreta un código. `rules`: reglas activas (dicts) ordenadas por prioridad."""
    text, symbology, messages = normalize(raw, gs_substitutes)
    result = {"raw": raw, "normalized": text, "symbology": symbology, "rule": None, "gs1": None,
              "candidates": [], "ambiguous": False, "complete": False, "data": {"extra": []}}
    if not text:
        result.update(content="empty", content_label="Vacío", messages=messages + [_msg("error", "empty", "Código vacío.")])
        return _finish(result)
    rules = list(rules)

    for rule in (r for r in rules if r.get("before_gs1")):
        res = _rule_result(rule, text, messages)
        if res:
            result.update(res)
            return _finish(result)

    sym_code = symbology["code"] if symbology else None
    gs1_declared = sym_code in GS1_SYMBOLOGIES

    # GTIN sin estructura GS1 (EAN-13, EAN-8, UPC-A, UPC-E, ITF-14).
    if not gs1_declared and re.fullmatch(r"\d{8}|\d{12,14}", text):
        g, err = gtin_mod.validate(text)
        upca = gtin_mod.upce_to_upca(text) if len(text) == 8 and err else None
        if err is None or upca:
            if upca:
                g = upca.zfill(14)
                guessed = "upce"
            else:
                guessed = _guess_symbology(text, "gtin")
            if symbology is None:
                result["symbology"] = {"code": guessed, "name": SYMBOLOGY_LABELS.get(guessed, guessed),
                                       "source": "inferred"}
            msgs = messages + [_msg("info", "gtin", f"{gtin_mod.kind(g)} {text}" + (" (UPC-E expandido a UPC-A "
                                                                                    f"{upca})" if upca else "")
                                    + ". Un código de barras lineal de producto no trae lote ni vencimiento.")]
            result.update(content="gtin", content_label="GTIN (EAN/UPC/ITF)", data={"gtin": g, "extra": []},
                          complete=True, messages=msgs)
            return _finish(result)

    parsed = gs1.parse(text)
    looks_gs1 = gs1_declared or text.startswith("(") or GS in text
    cands = parsed["candidates"]
    if cands and not looks_gs1:
        top = cands[0]["elements"]
        # Sin indicio externo, solo se acepta como GS1 si empieza con SSCC o GTIN, o tiene varios elementos.
        looks_gs1 = top[0]["ai"] in ("00", "01", "02") or len(top) >= 2
    if cands and looks_gs1:
        datas = [_data_from_elements(c["elements"]) for c in cands]
        errors = [f"({el['ai']}) {el['title']}: {el['error']}" for el in cands[0]["elements"] if el["error"]]
        msgs = list(messages)
        for e in errors:
            msgs.append(_msg("error", "gs1_element", e))
        if parsed["ambiguous"]:
            # Antes de pedir revisión, una regla propietaria puede resolver la ambigüedad.
            for rule in (r for r in rules if not r.get("before_gs1")):
                res = _rule_result(rule, text, messages, note=f"Sin separadores el código admitía {len(cands)} "
                                                              "interpretaciones GS1; se aplicó la regla configurada.")
                if res:
                    res["gs1"] = {"mode": parsed["mode"], "alternatives": len(cands)}
                    result.update(res)
                    return _finish(result)
            msgs.append(_msg("warning", "ambiguous", f"El código no trae separadores entre campos de longitud variable "
                             f"y admite {len(cands)} interpretaciones. Revise y elija la correcta; el sistema no "
                             "asume ninguna."))
            data = _common(datas)
        else:
            data = datas[0]
            if gs1.missing_separators(cands[0]["elements"]):
                msgs.append(_msg("info", "no_separators", "El código no trae separadores, pero solo admite una "
                                 "interpretación."))
        result.update(
            content="gs1", content_label="Datos estructurados GS1",
            gs1={"mode": parsed["mode"], "elements": cands[0]["elements"] if not parsed["ambiguous"] else None},
            candidates=[{"index": i, "score": c["score"], "elements": c["elements"], "data": d, "label": _label(d)}
                        for i, (c, d) in enumerate(zip(cands[:10], datas[:10]))] if parsed["ambiguous"] else [],
            ambiguous=parsed["ambiguous"], complete=not parsed["ambiguous"] and not errors, data=data, messages=msgs)
        if parsed["ambiguous"]:
            result["candidates_total"] = len(cands)
        if symbology is None:
            result["symbology"] = {"code": "unknown", "name": "No informada por el lector (contenido GS1)",
                                   "source": "inferred"}
        return _finish(result)

    for rule in (r for r in rules if not r.get("before_gs1")):
        res = _rule_result(rule, text, messages)
        if res:
            result.update(res)
            return _finish(result)

    partial = parsed.get("partial")
    if partial and partial[0] and (looks_gs1 or partial[0][0]["ai"] in ("00", "01", "02")):
        elements, remainder, note = partial
        data = _data_from_elements(elements)
        msgs = messages + [_msg("error", "gs1_incomplete", "Código GS1 incompleto o con errores de formato. " + note
                                + (f" Resto sin interpretar: «{remainder}»." if remainder else "")
                                + " Complete manualmente los datos faltantes.")]
        result.update(content="gs1_partial", content_label="GS1 con errores de formato",
                      gs1={"mode": parsed["mode"], "elements": elements, "remainder": remainder},
                      data=data, complete=False, messages=msgs)
        if symbology is None:
            result["symbology"] = {"code": "unknown", "name": "No informada por el lector", "source": "inferred"}
        return _finish(result)

    msgs = list(messages)
    if gs1_declared:
        msgs.append(_msg("error", "gs1_declared_invalid", "El lector indica una simbología GS1, pero el contenido no "
                         "tiene una estructura GS1 válida."))
    elif gs1.first_ai_is_plausible(text):
        msgs.append(_msg("info", "not_gs1", "El código empieza como un identificador GS1, pero su estructura no es "
                         "válida: se trata como código propietario o interno."))
    bad = sorted({c for c in text if c not in CSET82 and c != GS})
    if bad:
        msgs.append(_msg("info", "charset", "Contiene caracteres fuera del juego GS1: " + " ".join(repr(c) for c in bad)))
    result.update(content="text", content_label="Código propietario o interno (sin estructura reconocida)",
                  data={"extra": []}, complete=False, messages=msgs)
    if symbology is None:
        result["symbology"] = {"code": "unknown", "name": "No informada por el lector", "source": "inferred"}
    return _finish(result)


def _finish(result):
    data = result.get("data") or {}
    if data.get("gtin"):
        g, err = gtin_mod.validate(data["gtin"])
        data["gtin"] = g or data["gtin"]
        if err and not any(m["code"] in ("gtin_invalid", "gs1_element") for m in result["messages"]):
            result["messages"].append(_msg("error", "gtin_invalid", f"GTIN {data['gtin']}: {err}"))
    result["data"] = data
    result["has"] = {
        "gtin": bool(data.get("gtin")), "lot": bool(data.get("lot")), "expiry_date": bool(data.get("expiry_date")),
        "manufacture_date": bool(data.get("manufacture_date")), "serial": bool(data.get("serial")),
        "reference": bool(data.get("reference")), "extra": bool(data.get("extra")),
    }
    result["is_gs1_valid"] = result["content"] == "gs1" and not any(
        m["level"] == "error" or m["code"] == "typographic" for m in result["messages"])
    if result["content"] == "gs1" and any(m["code"] == "typographic" for m in result["messages"]):
        result["messages"].append(_msg("warning", "gs1_charset", "El código original contiene caracteres que GS1 no "
                                       "permite: no es un código GS1 válido tal como se leyó."))
    return result
