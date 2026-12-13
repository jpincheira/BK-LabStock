/** Geometría de racks en el navegador (misma lógica que backend/apps/samples/geometry.py) para la vista previa
 * instantánea del diseñador. El servidor vuelve a validar y genera las posiciones definitivas. */

export interface GeometryCfg {
  rows: number; cols: number; naming: string; fill_order: string; row_prefix?: string; col_prefix?: string;
  separator?: string; seq_digits?: number; disabled_positions?: [number, number][];
}

export const NAMINGS: [string, string][] = [
  ["alpha_num", "Filas alfabéticas y columnas numéricas (A1, A2, B1)"],
  ["num_num", "Filas y columnas numéricas (1-1, 1-2)"],
  ["num_alpha", "Filas numéricas y columnas alfabéticas (1A, 1B)"],
  ["sequential", "Numeración secuencial (001, 002, 003)"],
];
export const FILL_ORDERS: [string, string][] = [
  ["rows", "Por filas, de izquierda a derecha"],
  ["cols", "Por columnas, de arriba hacia abajo"],
  ["rows_reverse", "Por filas en sentido inverso"],
  ["cols_reverse", "Por columnas en sentido inverso"],
  ["serpentine_rows", "En zigzag por filas"],
  ["serpentine_cols", "En zigzag por columnas"],
];
export const fillLabel = (o: string) => FILL_ORDERS.find(([k]) => k === o)?.[1] ?? o;

export function alpha(index: number): string {
  let out = "";
  let n = index + 1;
  while (n > 0) { const rem = (n - 1) % 26; out = String.fromCharCode(65 + rem) + out; n = Math.floor((n - 1) / 26); }
  return out;
}

export function rowLabel(g: GeometryCfg, r: number) { return `${g.row_prefix ?? ""}${g.naming === "alpha_num" ? alpha(r) : r + 1}`; }
export function colLabel(g: GeometryCfg, c: number) { return `${g.col_prefix ?? ""}${g.naming === "num_alpha" ? alpha(c) : c + 1}`; }

export function axisLabels(g: GeometryCfg): [string[], string[]] {
  if (g.naming === "sequential") return [Array.from({ length: g.rows }, (_, i) => String(i + 1)), Array.from({ length: g.cols }, (_, i) => String(i + 1))];
  return [Array.from({ length: g.rows }, (_, r) => rowLabel(g, r)), Array.from({ length: g.cols }, (_, c) => colLabel(g, c))];
}

export function label(g: GeometryCfg, r: number, c: number) {
  if (g.naming === "sequential") {
    const n = r * g.cols + c + 1;
    const digits = Math.max(g.seq_digits ?? 3, String(g.rows * g.cols).length);
    return `${g.row_prefix ?? ""}${String(n).padStart(digits, "0")}`;
  }
  if (g.naming === "num_num") return `${rowLabel(g, r)}${g.separator ?? "-"}${colLabel(g, c)}`;
  return `${rowLabel(g, r)}${colLabel(g, c)}`;
}

export function path(g: GeometryCfg): [number, number][] {
  const R = Array.from({ length: g.rows }, (_, i) => i);
  const C = Array.from({ length: g.cols }, (_, i) => i);
  const rr = [...R].reverse(); const cr = [...C].reverse();
  let seq: [number, number][] = [];
  switch (g.fill_order) {
    case "cols": seq = C.flatMap((c) => R.map((r) => [r, c] as [number, number])); break;
    case "rows_reverse": seq = rr.flatMap((r) => cr.map((c) => [r, c] as [number, number])); break;
    case "cols_reverse": seq = cr.flatMap((c) => rr.map((r) => [r, c] as [number, number])); break;
    case "serpentine_rows": seq = R.flatMap((r) => (r % 2 === 0 ? C : cr).map((c) => [r, c] as [number, number])); break;
    case "serpentine_cols": seq = C.flatMap((c) => (c % 2 === 0 ? R : rr).map((r) => [r, c] as [number, number])); break;
    default: seq = R.flatMap((r) => C.map((c) => [r, c] as [number, number]));
  }
  const off = new Set((g.disabled_positions ?? []).map(([r, c]) => `${r},${c}`));
  return seq.filter(([r, c]) => !off.has(`${r},${c}`));
}

export function capacity(g: GeometryCfg) { return g.rows * g.cols - (g.disabled_positions?.length ?? 0); }
