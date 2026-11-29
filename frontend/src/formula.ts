/**
 * Motor de fórmulas y condiciones (misma gramática que backend/apps/custom/formula.py).
 * Se usa para mostrar u ocultar campos y calcular valores mientras se completa un formulario;
 * el servidor vuelve a validar y calcular todo al guardar.
 */
export class FormulaError extends Error {}

type Tok = [kind: "num" | "str" | "op" | "id" | null, value: string | null];
type Node =
  | ["num", number] | ["str", string] | ["const", any] | ["var", string]
  | ["call", string, Node[]] | ["un", string, Node] | ["bin", string, Node, Node];

const KEYWORDS: Record<string, string> = { y: "and", and: "and", o: "or", or: "or", no: "not", not: "not" };
const CONSTANTS: Record<string, any> = { verdadero: true, true: true, falso: false, false: false, nulo: null, null: null };
const TOKEN = /\s*(?:(\d+(?:[.,]\d+)?)|("[^"]*"|'[^']*')|(==|!=|<=|>=|&&|\|\||[-+*/%<>=!(),])|([A-Za-z_áéíóúñÁÉÍÓÚÑ][\wáéíóúñÁÉÍÓÚÑ.]*))/y;
const DATE_RE = /^\d{4}-\d{2}-\d{2}/;
const DAY = 86_400_000;

function tokenize(text: string): Tok[] {
  if (text.length > 500) throw new FormulaError("La fórmula supera los 500 caracteres.");
  text = text.trimEnd();
  const out: Tok[] = [];
  let pos = 0;
  while (pos < text.length) {
    TOKEN.lastIndex = pos;
    const m = TOKEN.exec(text);
    if (!m || m.index !== pos || TOKEN.lastIndex === pos) throw new FormulaError(`Carácter no válido en la posición ${pos + 1}.`);
    pos = TOKEN.lastIndex;
    if (m[1] !== undefined) out.push(["num", m[1]]);
    else if (m[2] !== undefined) out.push(["str", m[2]]);
    else if (m[3] !== undefined) {
      const v = m[3];
      out.push(["op", v === "&&" ? "and" : v === "||" ? "or" : v === "!" ? "not" : v === "=" ? "==" : v]);
    } else if (m[4] !== undefined) {
      const low = m[4].toLowerCase();
      out.push(KEYWORDS[low] ? ["op", KEYWORDS[low]] : ["id", m[4]]);
    }
  }
  return out;
}

const FUNCS = new Set(["hoy", "dias", "sumar_dias", "redondear", "min", "max", "abs", "si", "vacio", "contiene", "numero", "texto", "anio", "mes"]);

class Parser {
  i = 0;
  depth = 0;
  toks: Tok[];
  constructor(text: string) { this.toks = tokenize(text); }
  peek(): Tok { return this.toks[this.i] ?? [null, null]; }
  take(value?: string): Tok {
    const t = this.peek();
    if (value !== undefined && t[1] !== value) throw new FormulaError(`Se esperaba «${value}».`);
    this.i++;
    return t;
  }
  parse(): Node {
    if (!this.toks.length) throw new FormulaError("La fórmula está vacía.");
    const n = this.expr();
    if (this.i !== this.toks.length) throw new FormulaError(`Sobra «${this.peek()[1]}» al final de la fórmula.`);
    return n;
  }
  expr(): Node {
    if (++this.depth > 40) throw new FormulaError("La fórmula es demasiado compleja.");
    let n = this.and();
    while (this.peek()[1] === "or") { this.take(); n = ["bin", "or", n, this.and()]; }
    this.depth--;
    return n;
  }
  and(): Node {
    let n = this.not();
    while (this.peek()[1] === "and") { this.take(); n = ["bin", "and", n, this.not()]; }
    return n;
  }
  not(): Node {
    if (this.peek()[1] === "not") { this.take(); return ["un", "not", this.not()]; }
    return this.cmp();
  }
  cmp(): Node {
    const n = this.add();
    const op = this.peek()[1];
    if (op && ["==", "!=", "<", "<=", ">", ">="].includes(op)) { this.take(); return ["bin", op, n, this.add()]; }
    return n;
  }
  add(): Node {
    let n = this.mul();
    while (this.peek()[1] === "+" || this.peek()[1] === "-") { const op = this.take()[1]!; n = ["bin", op, n, this.mul()]; }
    return n;
  }
  mul(): Node {
    let n = this.unary();
    while (["*", "/", "%"].includes(this.peek()[1] ?? "")) { const op = this.take()[1]!; n = ["bin", op, n, this.unary()]; }
    return n;
  }
  unary(): Node {
    if (this.peek()[1] === "-") { this.take(); return ["un", "-", this.unary()]; }
    if (this.peek()[1] === "+") { this.take(); return this.unary(); }
    return this.primary();
  }
  primary(): Node {
    const [kind, value] = this.take();
    if (kind === "num") return ["num", Number(value!.replace(",", "."))];
    if (kind === "str") return ["str", value!.slice(1, -1)];
    if (kind === "op" && value === "(") { const n = this.expr(); this.take(")"); return n; }
    if (kind === "id") {
      const low = value!.toLowerCase();
      if (low in CONSTANTS) return ["const", CONSTANTS[low]];
      if (this.peek()[1] === "(") {
        this.take("(");
        const args: Node[] = [];
        if (this.peek()[1] !== ")") {
          args.push(this.expr());
          while (this.peek()[1] === ",") { this.take(); args.push(this.expr()); }
        }
        this.take(")");
        if (!FUNCS.has(low)) throw new FormulaError(`Función desconocida: ${value}.`);
        return ["call", low, args];
      }
      return ["var", value!];
    }
    throw new FormulaError(kind === null ? "Fórmula incompleta." : `No se esperaba «${value}».`);
  }
}

class D { constructor(public t: number) {} toString() { return new Date(this.t).toISOString().slice(0, 10); } }
const today = () => { const n = new Date(); return new D(Date.UTC(n.getFullYear(), n.getMonth(), n.getDate())); };
function toDate(v: any): D | null {
  if (v instanceof D) return v;
  if (typeof v === "string" && DATE_RE.test(v)) { const t = Date.parse(v.slice(0, 10) + "T00:00:00Z"); return isNaN(t) ? null : new D(t); }
  return null;
}
function toNum(v: any): number | null {
  if (v === null || v === undefined) return null;
  if (typeof v === "boolean") return v ? 1 : 0;
  if (typeof v === "number") return isFinite(v) ? v : null;
  if (typeof v === "string" && v.trim() !== "") { const n = Number(v.replace(",", ".")); return isNaN(n) ? null : n; }
  return null;
}
const truthy = (v: any) => typeof v === "string" ? v.trim() !== "" : Array.isArray(v) ? v.length > 0 : v && typeof v === "object" && !(v instanceof D) ? Object.keys(v).length > 0 : !!v;

function lookup(ctx: Record<string, any>, name: string) {
  if (name in ctx) return ctx[name];
  const low = name.toLowerCase();
  for (const k of Object.keys(ctx)) if (k.toLowerCase() === low) return ctx[k];
  throw new FormulaError(`Campo desconocido: ${name}.`);
}

function call(name: string, a: any[]): any {
  switch (name) {
    case "hoy": return today();
    case "dias": {
      const [x, y] = a.length < 2 ? [toDate(a[0]), today()] : [toDate(a[1]), toDate(a[0])];
      return x && y ? Math.round((x.t - y.t) / DAY) : null;
    }
    case "sumar_dias": { const d = toDate(a[0]), n = toNum(a[1]); return d && n !== null ? new D(d.t + Math.trunc(n) * DAY) : null; }
    case "redondear": { const x = toNum(a[0]); if (x === null) return null; const f = 10 ** Math.trunc(toNum(a[1]) ?? 0); return Math.round(x * f) / f; }
    case "min": case "max": { const ns = a.map(toNum).filter((x): x is number => x !== null); return ns.length ? (name === "min" ? Math.min(...ns) : Math.max(...ns)) : null; }
    case "abs": { const x = toNum(a[0]); return x === null ? null : Math.abs(x); }
    case "vacio": return !truthy(a[0]);
    case "contiene": return String(a[0] ?? "").toLowerCase().includes(String(a[1] ?? "").toLowerCase());
    case "numero": return toNum(a[0]);
    case "texto": return a[0] === null || a[0] === undefined ? "" : String(a[0]);
    case "anio": { const d = toDate(a[0]); return d ? new Date(d.t).getUTCFullYear() : null; }
    case "mes": { const d = toDate(a[0]); return d ? new Date(d.t).getUTCMonth() + 1 : null; }
  }
  throw new FormulaError(`Función desconocida: ${name}.`);
}

function ev(n: Node, ctx: Record<string, any>): any {
  switch (n[0]) {
    case "num": case "str": case "const": return n[1];
    case "var": return lookup(ctx, n[1]);
    case "call":
      if (n[1] === "si") {
        if (n[2].length !== 3) throw new FormulaError("si(condición, valor_si, valor_no) requiere 3 argumentos.");
        return truthy(ev(n[2][0], ctx)) ? ev(n[2][1], ctx) : ev(n[2][2], ctx);
      }
      return call(n[1], n[2].map((a) => ev(a, ctx)));
    case "un": { const v = ev(n[2], ctx); if (n[1] === "not") return !truthy(v); const x = toNum(v); return x === null ? null : -x; }
  }
  const [, op, an, bn] = n;
  const a = ev(an, ctx);
  if (op === "and") return truthy(a) && truthy(ev(bn, ctx));
  if (op === "or") return truthy(a) || truthy(ev(bn, ctx));
  const b = ev(bn, ctx);
  const da = toDate(a), db = toDate(b);
  if (op === "==" || op === "!=") {
    let eq: boolean;
    if (da && db) eq = da.t === db.t;
    else if (toNum(a) !== null && toNum(b) !== null && typeof a !== "string" && typeof b !== "string") eq = toNum(a) === toNum(b);
    else if (typeof a === "boolean" || typeof b === "boolean") eq = truthy(a) === truthy(b);
    else eq = (a === null || a === undefined ? null : String(a).trim().toLowerCase()) === (b === null || b === undefined ? null : String(b).trim().toLowerCase());
    return op === "==" ? eq : !eq;
  }
  if (["<", "<=", ">", ">="].includes(op)) {
    let x: number | null, y: number | null;
    if (da && db) { x = da.t; y = db.t; } else { x = toNum(a); y = toNum(b); if (x === null || y === null) return false; }
    return op === "<" ? x < y : op === "<=" ? x <= y : op === ">" ? x > y : x >= y;
  }
  if (op === "-" && da && db) return Math.round((da.t - db.t) / DAY);
  if ((op === "+" || op === "-") && da && toNum(b) !== null) return new D(da.t + Math.trunc(toNum(b)!) * DAY * (op === "+" ? 1 : -1));
  if (op === "+" && ((typeof a === "string" && toNum(a) === null) || (typeof b === "string" && toNum(b) === null))) return `${a ?? ""}${b ?? ""}`;
  const x = toNum(a), y = toNum(b);
  if (x === null || y === null) return null;
  switch (op) {
    case "+": return x + y;
    case "-": return x - y;
    case "*": return x * y;
    case "/": return y === 0 ? null : x / y;
    case "%": return y === 0 ? null : x % y;
  }
  return null;
}

const cache = new Map<string, Node>();
function compile(text: string): Node {
  let n = cache.get(text);
  if (!n) { n = new Parser(text).parse(); cache.set(text, n); }
  return n;
}

const plain = (v: any) => (v instanceof D ? v.toString() : typeof v === "number" ? Math.round(v * 10000) / 10000 : v);

export function evaluate(text: string, ctx: Record<string, any>): any {
  return plain(ev(compile(text), ctx));
}

/** Evalúa una condición; vacía = verdadera; si no puede evaluarse se considera verdadera (el servidor decide). */
export function check(text: string | undefined | null, ctx: Record<string, any>): boolean {
  if (!text || !text.trim()) return true;
  try { return truthy(ev(compile(text), ctx)); } catch { return true; }
}

export function validate(text: string): string | null {
  try { new Parser(text).parse(); return null; } catch (e) { return (e as Error).message; }
}
