"""Motor de fórmulas y condiciones, seguro: un analizador propio (no usa eval ni ast de Python) que solo
admite literales, campos, operadores aritméticos, comparaciones, lógica y una lista cerrada de funciones.

La misma gramática está implementada en el frontend (src/formula.ts) para evaluar condiciones al vuelo.

Ejemplos:  precio / determinaciones        dias(vencimiento, hoy())        si(stock < 5, "Bajo", "OK")
           requiere_frio y temperatura > 8   no vacio(lote)                 sumar_dias(apertura, 30)
"""
import datetime
import re
from decimal import Decimal, InvalidOperation

MAX_LENGTH = 500
MAX_DEPTH = 40
KEYWORDS = {"y": "and", "and": "and", "o": "or", "or": "or", "no": "not", "not": "not"}
CONSTANTS = {"verdadero": True, "true": True, "falso": False, "false": False, "nulo": None, "null": None}
TOKEN = re.compile(r"""\s*(?:(?P<num>\d+(?:[.,]\d+)?)|(?P<str>"[^"]*"|'[^']*')|(?P<op>==|!=|<=|>=|&&|\|\||[-+*/%<>=!(),])|(?P<id>[A-Za-z_áéíóúñÁÉÍÓÚÑ][\wáéíóúñÁÉÍÓÚÑ.]*))""")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


class FormulaError(Exception):
    pass


def tokenize(text):
    if len(text) > MAX_LENGTH:
        raise FormulaError(f"La fórmula supera los {MAX_LENGTH} caracteres.")
    pos, out = 0, []
    text = text.rstrip()
    while pos < len(text):
        m = TOKEN.match(text, pos)
        if not m or m.end() == pos:
            raise FormulaError(f"Carácter no válido en la posición {pos + 1}: «{text[pos:pos + 10]}».")
        pos = m.end()
        kind = m.lastgroup
        value = m.group(kind)
        if kind == "id" and value.lower() in KEYWORDS:
            kind, value = "op", KEYWORDS[value.lower()]
        elif kind == "op" and value in ("&&", "||", "!"):
            value = {"&&": "and", "||": "or", "!": "not"}[value]
        elif kind == "op" and value == "=":
            value = "=="
        out.append((kind, value))
    return out


class Parser:
    """Descenso recursivo. Produce un árbol de tuplas: ("num", v), ("str", v), ("const", v), ("var", nombre),
    ("call", nombre, [args]), ("un", op, x), ("bin", op, a, b)."""

    def __init__(self, text):
        self.tokens, self.i, self.depth = tokenize(text), 0, 0

    def peek(self):
        return self.tokens[self.i] if self.i < len(self.tokens) else (None, None)

    def take(self, value=None):
        tok = self.peek()
        if value is not None and tok[1] != value:
            raise FormulaError(f"Se esperaba «{value}».")
        self.i += 1
        return tok

    def parse(self):
        if not self.tokens:
            raise FormulaError("La fórmula está vacía.")
        node = self.expr()
        if self.i != len(self.tokens):
            raise FormulaError(f"Sobra «{self.peek()[1]}» al final de la fórmula.")
        return node

    def expr(self):
        self.depth += 1
        if self.depth > MAX_DEPTH:
            raise FormulaError("La fórmula es demasiado compleja.")
        node = self.and_()
        while self.peek()[1] == "or":
            self.take()
            node = ("bin", "or", node, self.and_())
        self.depth -= 1
        return node

    def and_(self):
        node = self.not_()
        while self.peek()[1] == "and":
            self.take()
            node = ("bin", "and", node, self.not_())
        return node

    def not_(self):
        if self.peek()[1] == "not":
            self.take()
            return ("un", "not", self.not_())
        return self.cmp()

    def cmp(self):
        node = self.add()
        if self.peek()[1] in ("==", "!=", "<", "<=", ">", ">="):
            op = self.take()[1]
            node = ("bin", op, node, self.add())
        return node

    def add(self):
        node = self.mul()
        while self.peek()[1] in ("+", "-"):
            op = self.take()[1]
            node = ("bin", op, node, self.mul())
        return node

    def mul(self):
        node = self.unary()
        while self.peek()[1] in ("*", "/", "%"):
            op = self.take()[1]
            node = ("bin", op, node, self.unary())
        return node

    def unary(self):
        if self.peek()[1] == "-":
            self.take()
            return ("un", "-", self.unary())
        if self.peek()[1] == "+":
            self.take()
            return self.unary()
        return self.primary()

    def primary(self):
        kind, value = self.take()
        if kind == "num":
            return ("num", Decimal(value.replace(",", ".")))
        if kind == "str":
            return ("str", value[1:-1])
        if kind == "op" and value == "(":
            node = self.expr()
            self.take(")")
            return node
        if kind == "id":
            if value.lower() in CONSTANTS:
                return ("const", CONSTANTS[value.lower()])
            if self.peek()[1] == "(":
                self.take("(")
                args = []
                if self.peek()[1] != ")":
                    args.append(self.expr())
                    while self.peek()[1] == ",":
                        self.take()
                        args.append(self.expr())
                self.take(")")
                name = value.lower()
                if name not in FUNCTIONS:
                    raise FormulaError(f"Función desconocida: {value}.")
                return ("call", name, args)
            return ("var", value)
        raise FormulaError("Fórmula incompleta." if kind is None else f"No se esperaba «{value}».")


def _date(v):
    if isinstance(v, datetime.datetime):
        return v.date()
    if isinstance(v, datetime.date):
        return v
    if isinstance(v, str) and DATE_RE.match(v[:10]):
        try:
            return datetime.date.fromisoformat(v[:10])
        except ValueError:
            return None
    return None


def _num(v):
    if v is None or isinstance(v, bool):
        return None if v is None else Decimal(int(v))
    if isinstance(v, Decimal):
        return v
    if isinstance(v, (int, float)):
        return Decimal(str(v))
    if isinstance(v, str):
        try:
            return Decimal(v.replace(",", "."))
        except InvalidOperation:
            return None
    return None


def _truthy(v):
    if isinstance(v, str):
        return v.strip() != ""
    if isinstance(v, (list, dict)):
        return len(v) > 0
    return bool(v)


def _today():
    from django.utils import timezone

    return timezone.localdate()


def _round(x, n=0):
    x = _num(x)
    if x is None:
        return None
    return round(x, int(_num(n) or 0))


FUNCTIONS = {
    "hoy": lambda: _today(),
    # dias(fecha): días desde hoy hasta la fecha · dias(desde, hasta): días entre dos fechas
    "dias": lambda a, b=None: (lambda da, db: (da - db).days if da and db else None)(
        *((_date(a), _today()) if b is None else (_date(b), _date(a)))),
    "sumar_dias": lambda f, n: (lambda d, k: d + datetime.timedelta(days=int(k)) if d and k is not None else None)(_date(f), _num(n)),
    "redondear": _round,
    "min": lambda *a: min([x for x in map(_num, a) if x is not None], default=None),
    "max": lambda *a: max([x for x in map(_num, a) if x is not None], default=None),
    "abs": lambda x: abs(_num(x)) if _num(x) is not None else None,
    "si": None,  # perezosa: se evalúa aparte
    "vacio": lambda x: not _truthy(x),
    "contiene": lambda t, s: str(s or "").lower() in str(t or "").lower(),
    "numero": lambda x: _num(x),
    "texto": lambda x: "" if x is None else str(x),
    "anio": lambda f: _date(f).year if _date(f) else None,
    "mes": lambda f: _date(f).month if _date(f) else None,
}


def _eval(node, ctx):
    kind = node[0]
    if kind in ("num", "str", "const"):
        return node[1]
    if kind == "var":
        name = node[1]
        if name in ctx:
            return ctx[name]
        low = name.lower()
        for k, v in ctx.items():
            if k.lower() == low:
                return v
        raise FormulaError(f"Campo desconocido: {name}.")
    if kind == "call":
        name, args = node[1], node[2]
        if name == "si":
            if len(args) != 3:
                raise FormulaError("si(condición, valor_si, valor_no) requiere 3 argumentos.")
            return _eval(args[1], ctx) if _truthy(_eval(args[0], ctx)) else _eval(args[2], ctx)
        try:
            return FUNCTIONS[name](*[_eval(a, ctx) for a in args])
        except TypeError:
            raise FormulaError(f"Número de argumentos incorrecto en {name}().")
        except (ArithmeticError, ValueError, OverflowError):
            return None
    if kind == "un":
        v = _eval(node[2], ctx)
        if node[1] == "not":
            return not _truthy(v)
        n = _num(v)
        return -n if n is not None else None
    op, a = node[1], _eval(node[2], ctx)
    if op == "and":
        return _truthy(a) and _truthy(_eval(node[3], ctx))
    if op == "or":
        return _truthy(a) or _truthy(_eval(node[3], ctx))
    b = _eval(node[3], ctx)
    if op in ("==", "!="):
        da, db = _date(a), _date(b)
        if da and db:
            eq = da == db
        elif _num(a) is not None and _num(b) is not None and not isinstance(a, str) | isinstance(b, str):
            eq = _num(a) == _num(b)
        elif isinstance(a, bool) or isinstance(b, bool):
            eq = _truthy(a) == _truthy(b)
        else:
            eq = (str(a).strip().lower() if a is not None else None) == (str(b).strip().lower() if b is not None else None)
        return eq if op == "==" else not eq
    if op in ("<", "<=", ">", ">="):
        da, db = _date(a), _date(b)
        if da and db:
            x, y = da, db
        else:
            x, y = _num(a), _num(b)
            if x is None or y is None:
                return False
        return {"<": x < y, "<=": x <= y, ">": x > y, ">=": x >= y}[op]
    da, db = _date(a), _date(b)
    if op == "-" and da and db:
        return (da - db).days
    if op in ("+", "-") and da and _num(b) is not None:
        return da + datetime.timedelta(days=int(_num(b)) * (1 if op == "+" else -1))
    if op == "+" and (isinstance(a, str) and _num(a) is None or isinstance(b, str) and _num(b) is None):
        return f"{'' if a is None else a}{'' if b is None else b}"
    x, y = _num(a), _num(b)
    if x is None or y is None:
        return None
    try:
        return {"+": x + y, "-": x - y, "*": x * y, "/": x / y if y != 0 else None, "%": x % y if y != 0 else None}[op]
    except (ArithmeticError, InvalidOperation):
        return None


def compile_formula(text):
    return Parser(str(text or "")).parse()


def variables(text):
    """Nombres de campos usados por una fórmula (para dependencias y validación)."""
    out = set()

    def walk(node):
        if node[0] == "var":
            out.add(node[1])
        elif node[0] == "call":
            for a in node[2]:
                walk(a)
        elif node[0] == "un":
            walk(node[2])
        elif node[0] == "bin":
            walk(node[2])
            walk(node[3])

    walk(compile_formula(text))
    return out


def evaluate(text, ctx):
    return plain(_eval(compile_formula(text), ctx))


def plain(value):
    """Convierte el resultado a un tipo serializable en JSON (números como int o float, fechas ISO)."""
    if isinstance(value, Decimal):
        value = value.quantize(Decimal("0.0001"))
        return int(value) if value == value.to_integral() else float(value)
    if isinstance(value, datetime.date):
        return value.isoformat()
    return value


def check(text, ctx):
    """Evalúa una condición; una condición vacía se considera verdadera."""
    if not str(text or "").strip():
        return True
    return _truthy(_eval(compile_formula(text), ctx))
