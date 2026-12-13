"""Geometría de racks: nomenclatura de posiciones y recorridos de llenado.

Python puro, sin acceso a la base de datos. Lo usan el diseñador de plantillas (vista previa), la creación de
racks físicos y la migración controlada de geometría. Las filas y columnas se numeran desde 0 internamente.
"""
from dataclasses import dataclass

MAX_ROWS = 60
MAX_COLS = 60

NAMING_CHOICES = [
    ("alpha_num", "Filas alfabéticas y columnas numéricas (A1, A2, B1)"),
    ("num_num", "Filas y columnas numéricas (1-1, 1-2)"),
    ("num_alpha", "Filas numéricas y columnas alfabéticas (1A, 1B)"),
    ("sequential", "Numeración secuencial (001, 002, 003)"),
]
FILL_CHOICES = [
    ("rows", "Por filas, de izquierda a derecha"),
    ("cols", "Por columnas, de arriba hacia abajo"),
    ("rows_reverse", "Por filas en sentido inverso (de derecha a izquierda, desde la última fila)"),
    ("cols_reverse", "Por columnas en sentido inverso (de abajo hacia arriba, desde la última columna)"),
    ("serpentine_rows", "En zigzag por filas (A1→A12, B12→B1…)"),
    ("serpentine_cols", "En zigzag por columnas (A1→H1, H2→A2…)"),
]
NAMINGS = {k for k, _ in NAMING_CHOICES}
FILLS = {k for k, _ in FILL_CHOICES}


def alpha(index):
    """0 → A, 25 → Z, 26 → AA, 27 → AB… (como las columnas de una planilla)."""
    if index < 0:
        raise ValueError("índice negativo")
    out = ""
    n = index + 1
    while n:
        n, rem = divmod(n - 1, 26)
        out = chr(65 + rem) + out
    return out


def alpha_index(text):
    """Inverso de `alpha`: A → 0, Z → 25, AA → 26."""
    text = (text or "").strip().upper()
    if not text or not text.isalpha() or not text.isascii():
        raise ValueError("letras no válidas")
    n = 0
    for ch in text:
        n = n * 26 + (ord(ch) - 64)
    return n - 1


@dataclass(frozen=True)
class Geometry:
    rows: int
    cols: int
    naming: str = "alpha_num"
    fill_order: str = "rows"
    row_prefix: str = ""
    col_prefix: str = ""
    separator: str = "-"
    seq_digits: int = 3
    disabled: frozenset = frozenset()  # {(fila, columna)}

    @classmethod
    def from_config(cls, cfg):
        disabled = frozenset((int(r), int(c)) for r, c in (cfg.get("disabled_positions") or []))
        return cls(rows=int(cfg["rows"]), cols=int(cfg["cols"]), naming=cfg.get("naming") or "alpha_num",
                   fill_order=cfg.get("fill_order") or "rows", row_prefix=cfg.get("row_prefix") or "",
                   col_prefix=cfg.get("col_prefix") or "", separator=cfg.get("separator") or "-",
                   seq_digits=int(cfg.get("seq_digits") or 3), disabled=disabled)

    # ----------------------------------------------------------------- validación
    def errors(self):
        errs = []
        if not (1 <= self.rows <= MAX_ROWS):
            errs.append(f"El número de filas debe estar entre 1 y {MAX_ROWS}.")
        if not (1 <= self.cols <= MAX_COLS):
            errs.append(f"El número de columnas debe estar entre 1 y {MAX_COLS}.")
        if self.naming not in NAMINGS:
            errs.append("Nomenclatura no válida.")
        if self.fill_order not in FILLS:
            errs.append("Orden de llenado no válido.")
        if not (1 <= self.seq_digits <= 6):
            errs.append("Los dígitos de la numeración secuencial deben estar entre 1 y 6.")
        for r, c in self.disabled:
            if not (0 <= r < self.rows and 0 <= c < self.cols):
                errs.append("Hay posiciones deshabilitadas fuera de la cuadrícula.")
                break
        if not errs and self.capacity == 0:
            errs.append("El rack debe tener al menos una posición habilitada.")
        return errs

    # ----------------------------------------------------------------- etiquetas
    def row_label(self, r):
        base = alpha(r) if self.naming == "alpha_num" else str(r + 1)
        return f"{self.row_prefix}{base}"

    def col_label(self, c):
        base = alpha(c) if self.naming == "num_alpha" else str(c + 1)
        return f"{self.col_prefix}{base}"

    def label(self, r, c):
        if self.naming == "sequential":
            # Numeración física fija por filas (independiente del orden de llenado), para que la etiqueta
            # de una posición no cambie si se modifica el recorrido.
            n = r * self.cols + c + 1
            return f"{self.row_prefix}{n:0{max(self.seq_digits, len(str(self.rows * self.cols)))}d}"
        if self.naming == "num_num":
            return f"{self.row_label(r)}{self.separator}{self.col_label(c)}"
        return f"{self.row_label(r)}{self.col_label(c)}"

    def axis_labels(self):
        if self.naming == "sequential":
            return [str(r + 1) for r in range(self.rows)], [str(c + 1) for c in range(self.cols)]
        return [self.row_label(r) for r in range(self.rows)], [self.col_label(c) for c in range(self.cols)]

    # ----------------------------------------------------------------- recorrido
    def path(self, include_disabled=False):
        """Coordenadas en el orden de llenado. Las deshabilitadas se omiten salvo que se pidan."""
        R, C = self.rows, self.cols
        o = self.fill_order
        if o == "rows":
            seq = [(r, c) for r in range(R) for c in range(C)]
        elif o == "cols":
            seq = [(r, c) for c in range(C) for r in range(R)]
        elif o == "rows_reverse":
            seq = [(r, c) for r in reversed(range(R)) for c in reversed(range(C))]
        elif o == "cols_reverse":
            seq = [(r, c) for c in reversed(range(C)) for r in reversed(range(R))]
        elif o == "serpentine_rows":
            seq = [(r, c) for r in range(R) for c in (range(C) if r % 2 == 0 else reversed(range(C)))]
        elif o == "serpentine_cols":
            seq = [(r, c) for c in range(C) for r in (range(R) if c % 2 == 0 else reversed(range(R)))]
        else:
            raise ValueError("orden de llenado no válido")
        return seq if include_disabled else [p for p in seq if p not in self.disabled]

    @property
    def physical_capacity(self):
        return self.rows * self.cols

    @property
    def capacity(self):
        return self.rows * self.cols - len(self.disabled)

    def positions(self):
        """Lista de posiciones: fila, columna, etiqueta, índice en el recorrido (None si deshabilitada)."""
        order = {p: i for i, p in enumerate(self.path())}
        return [{"row": r, "col": c, "label": self.label(r, c), "fill_index": order.get((r, c)),
                 "enabled": (r, c) not in self.disabled}
                for r in range(self.rows) for c in range(self.cols)]

    def parse(self, text):
        """Etiqueta → (fila, columna), o None. Acepta minúsculas y espacios."""
        text = (text or "").strip().upper().replace(" ", "")
        if not text:
            return None
        for p in self.positions():
            if p["label"].upper() == text:
                return p["row"], p["col"]
        return None


def preview(cfg):
    """Vista previa para el diseñador: etiquetas de ejes, posiciones y recorrido."""
    g = Geometry.from_config(cfg)
    errs = g.errors()
    if errs:
        return {"errors": errs}
    rows, cols = g.axis_labels()
    path = g.path()
    return {"errors": [], "row_labels": rows, "col_labels": cols, "positions": g.positions(),
            "capacity": g.capacity, "physical_capacity": g.physical_capacity,
            "first": [g.label(*p) for p in path[:8]]}
