"""Lectura del CSV que exporta un equipo de extracción automatizada (1.8.0).

Python puro sobre el lector común (`core.importer.read_file`): no toca la base de datos ni decide posiciones.
Entrega los códigos de muestra en el orden físico del extractor —por columnas, de arriba hacia abajo: A1, B1 … H1,
A2 …— para que el motor de almacenamiento los reciba como si se hubieran escaneado uno a uno en ese orden.

- La posición del extractor SOLO ordena; nunca es la posición de destino en el rack.
- Los registros «No Sample» o sin código se omiten (no consumen posición).
- Las demás columnas (p. ej. «General:Sample Prep Notes», con anotaciones como «Failed R04») no se leen: BK-LabStock
  registra dónde queda cada muestra, no evalúa la extracción.
"""
import csv
import hashlib
import re
from dataclasses import dataclass

from apps.core.exceptions import BusinessError
from apps.core.importer import norm, read_file

from .geometry import alpha, alpha_index

# Formato de referencia: se reconoce solo, sin pedir el mapeo de columnas.
KNOWN_CODE, KNOWN_POSITION = "General:Sample Name", "General:Pos"
# Otros equipos: solo se usan como sugerencia inicial del mapeo manual.
CODE_ALIASES = (KNOWN_CODE, "Sample Name", "Sample Barcode", "Barcode", "Código de muestra", "Código de barras", "Código", "Muestra")
POSITION_ALIASES = (KNOWN_POSITION, "Pos", "Position", "Well", "Posición", "Pocillo", "Coordenada")

NO_SAMPLE = "no sample"
COORD = re.compile(r"^([A-Z]{1,2})0*([1-9]\d{0,2})$")


@dataclass
class Entry:
    row: int  # fila del archivo (la 1 es el encabezado)
    code: str
    source: str  # posición en el extractor, normalizada (A1)
    key: tuple = ()  # (columna, fila) para ordenar
    reason: str = ""
    message: str = ""


def read(upload):
    """(nombre, sha256, encabezados, filas). Admite «;» o «,», comillas, UTF-8 (con o sin BOM) y latin-1."""
    name = (getattr(upload, "name", "") or "").replace("\\", "/").rsplit("/", 1)[-1][:255]
    if not name.lower().endswith(".csv"):
        raise BusinessError("Seleccione el archivo CSV exportado por el equipo de extracción (extensión .csv).", reason="bad_file")
    digest = hashlib.sha256()
    for chunk in upload.chunks():
        digest.update(chunk)
    upload.seek(0)
    try:
        headers, rows = read_file(upload)
    except (csv.Error, UnicodeError, ValueError):
        raise BusinessError("No fue posible leer el archivo CSV: está dañado o no es un archivo de texto delimitado.", reason="bad_file")
    if not rows:
        raise BusinessError("El archivo no contiene registros (solo el encabezado).", reason="bad_file")
    return name, digest.hexdigest(), headers, rows


def detect(headers):
    """Columnas del código de muestra y de la posición en el extractor. `recognized`: es el formato de referencia."""
    by = {norm(h): h for h in headers if h}
    pick = lambda names: next((by[norm(n)] for n in names if norm(n) in by), None)  # noqa: E731
    recognized = norm(KNOWN_CODE) in by and norm(KNOWN_POSITION) in by
    return {"code": pick(CODE_ALIASES), "position": pick(POSITION_ALIASES)}, recognized


def is_no_sample(value):
    text = " ".join(str(value or "").split()).casefold()
    return not text or text == NO_SAMPLE


def parse_coord(value):
    """«A1», «a01», «H 12» → ((columna, fila), «A1»). Lanza ValueError si no es una coordenada letra+número."""
    text = re.sub(r"\s+", "", str(value or "")).upper()
    m = COORD.match(text)
    if not m:
        raise ValueError(text)
    row, col = alpha_index(m.group(1)), int(m.group(2))
    return (col, row), f"{alpha(row)}{col}"


def build(headers, rows, mapping, excluded=(), normalize=str.strip):
    """Clasifica los registros y ordena las muestras por columna y luego por fila del extractor (orden natural:
    1, 2 … 10, 11, 12; nunca alfabético). No depende de cuántas posiciones tenga el extractor ni de que estén todas.

    Devuelve {"entries": muestras válidas en orden de proceso, "problems": muestras con error (coordenada malformada o
    repetida, código repetido), "total", "no_sample", "excluded"}.
    """
    code_col, pos_col = mapping["code"], mapping["position"]
    excluded = set(excluded)
    out = {"total": len(rows), "no_sample": 0, "excluded": 0}
    entries, problems = [], []
    for number, raw in enumerate(rows, start=2):
        value = raw.get(code_col)
        if is_no_sample(value):
            out["no_sample"] += 1
            continue
        if number in excluded:
            out["excluded"] += 1
            continue
        e = Entry(row=number, code=normalize(str(value)), source=str(raw.get(pos_col) or "").strip()[:20])
        try:
            e.key, e.source = parse_coord(e.source)
        except ValueError:
            e.reason = "bad_position"
            e.message = (f"Posición del extractor «{e.source}» no válida (se espera una letra y un número, como A1)."
                         if e.source else "El registro no indica la posición en el extractor.")
            problems.append(e)
            continue
        entries.append(e)
    by_key = {}
    for e in entries:
        by_key.setdefault(e.key, []).append(e)
    for group in by_key.values():
        if len(group) > 1:
            for e in group:
                e.reason = "duplicate_position"
                e.message = (f"La posición {e.source} del extractor se repite en las filas "
                             f"{', '.join(str(x.row) for x in group)}: no es posible saber el orden real.")
    problems += [e for e in entries if e.reason]
    entries = sorted((e for e in entries if not e.reason), key=lambda e: e.key)
    seen = {}
    for e in entries:
        first = seen.setdefault(e.code, e)
        if first is not e:
            e.reason = "duplicate_code"
            e.message = f"El código {e.code} se repite en el archivo (ya aparece en la posición {first.source}, fila {first.row})."
    problems += [e for e in entries if e.reason]
    out["entries"] = [e for e in entries if not e.reason]
    out["problems"] = sorted(problems, key=lambda e: e.row)
    return out
