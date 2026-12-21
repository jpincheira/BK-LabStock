import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "../api";
import { GridData, RackGrid } from "../pages/samples/common";
import CsvImport, { CsvPreview } from "../pages/samples/CsvImport";
import { CatalogItem, SOURCE_CLS } from "../pages/samples/SourceRackGrid";
import { renderApp } from "./helpers";

// 1.8.0 — modalidad «Importar desde CSV» de la sesión de almacenamiento (escaneo masivo virtual).
// 1.9.0 — selección gráfica de las muestras en el rack de origen (extractor), solo con el mouse.
const up = vi.hoisted(() => ({ current: null as any }));
vi.mock("../api", async (orig) => ({ ...(await orig<any>()), upload: (...a: any[]) => up.current(...a) }));

const ROWS = "ABCDEFGH";
const label = (seq: number) => `${ROWS[(seq - 1) % 8]}${Math.floor((seq - 1) / 8) + 1}`;
const code = (seq: number) => `M${String(seq).padStart(3, "0")}`;

// ------------------------------------------------------------------ rack de destino (8 × 12, por filas)
const DEST_LABELS = Array.from({ length: 96 }, (_, i) => `${ROWS[Math.floor(i / 12)]}${(i % 12) + 1}`);
function destGrid(occupied: number[] = [], size = 96): GridData {
  const positions = DEST_LABELS.slice(0, size).map((l, i) => ({ id: i + 1, row: Math.floor(i / 12), col: i % 12, label: l, fill_index: i, state: "available", exists: true,
    reserved_for: null, sample: occupied.includes(i + 1) ? { barcode: `PREVIA-${i + 1}`, stored_at: null } : null }));
  return { rack: {}, row_labels: ROWS.slice(0, Math.ceil(size / 12)).split(""), col_labels: Array.from({ length: 12 }, (_, i) => String(i + 1)), shape: "circle",
    orientation: "horizontal", fill_order: "rows", positions, next_position: null, next_position_id: null, next_reason: null, session: null };
}

// ------------------------------------------------------------------ servidor simulado
/** Catálogo de un CSV de 96 posiciones: la muestra n.º k está en la k-ésima posición del extractor (A1=1, B1=2 …).
 * La fila del CSV es distinta del número de orden (el archivo viene por filas), como en el archivo real. */
function catalog96(over: Record<number, Partial<CatalogItem>> = {}): CatalogItem[] {
  return Array.from({ length: 96 }, (_, i) => {
    const seq = i + 1, r = (seq - 1) % 8, c = Math.floor((seq - 1) / 8);
    return { row: 2 + r * 12 + c, code: code(seq), source_position: label(seq), r, c, kind: "sample" as const, message: "", seq, stored: false, stored_at: null, ...over[seq] };
  });
}
const LAYOUT = { rows: 8, cols: 12, row_labels: ROWS.split(""), col_labels: Array.from({ length: 12 }, (_, i) => String(i + 1)), reliable: true, name: "Placa de 96 posiciones (8 × 12)" };

/** Calcula la vista previa como el servidor: ordena SIEMPRE por número de orden canónico, ignora el orden enviado. */
function server(cat: CatalogItem[], opts: { capacity?: number; occupied?: number[] } = {}) {
  return (path: string, form: FormData) => {
    const f = Object.fromEntries(form.entries()) as Record<string, any>;
    if (path.endsWith("csv-commit/")) return Promise.resolve({ result: { ...RESULT, stored: JSON.parse(f.selected ?? "[]").length }, session: { id: 5 } });
    const sel: number[] | null = f.selected ? JSON.parse(f.selected) : null;
    const chosen = cat.filter((i) => i.kind !== "no_sample" && (sel ? sel.includes(i.row) : true)).sort((a, b) => (a.seq ?? 0) - (b.seq ?? 0));
    const free = Array.from({ length: opts.capacity ?? 96 }, (_, i) => i + 1).filter((id) => !(opts.occupied ?? []).includes(id));
    const lim = f.limit ? Number(f.limit) : null;
    let n = 0;
    const rows = chosen.map((i) => {
      if (i.kind !== "sample") return { order: null, row: i.row, code: i.code, source_position: i.source_position, target: null, target_id: null, status: "error", reason: i.kind, message: i.message };
      if (i.stored) return { order: null, row: i.row, code: i.code, source_position: i.source_position, target: null, target_id: null, status: "error", reason: "already_stored", message: `La muestra ${i.code} ya está almacenada.` };
      if (lim !== null && n >= lim) return { order: null, row: i.row, code: i.code, source_position: i.source_position, target: null, target_id: null, status: "deferred", reason: "deferred", message: "" };
      const id = free[n];
      if (!id) return { order: null, row: i.row, code: i.code, source_position: i.source_position, target: null, target_id: null, status: "error", reason: "rack_full", message: "El rack está completo." };
      n += 1;
      return { order: n, row: i.row, code: i.code, source_position: i.source_position, target: DEST_LABELS[id - 1], target_id: id, status: "ready", reason: "", message: "" };
    });
    const ready = rows.filter((r) => r.status === "ready");
    const errors = rows.filter((r) => r.status === "error");
    const missing = errors.filter((r) => r.reason === "rack_full").length;
    return Promise.resolve({
      ...BASE, catalog: cat, source_layout: LAYOUT, rows, selected: sel ? [...sel].sort((a, b) => a - b) : null,
      preview_id: `firma-${sel ? [...sel].sort((a, b) => a - b).join(".") : "todo"}${lim ? `-${lim}` : ""}`,
      summary: { ...BASE.summary, samples: cat.filter((i) => i.kind !== "no_sample").length, ready: ready.length, errors: errors.length, deferred: rows.length - ready.length - errors.length,
        usable_positions: free.length, available: free.length, missing_positions: missing, suggested_limit: missing && missing === errors.length ? ready.length : null,
        first_position: ready[0]?.target ?? null, last_position: ready.at(-1)?.target ?? null },
    });
  };
}

const BASE: CsvPreview = {
  file_name: "2026-12-14 STI - 1.csv", headers: ["General:Pos", "General:Sample Name", "General:Sample Prep Notes"],
  mapping: { code: "General:Sample Name", position: "General:Pos" }, recognized: true, needs_mapping: false, preview_id: "firma-1", csv_order: "", rows: [],
  summary: { total_rows: 96, samples: 96, no_sample: 0, excluded: 0, ready: 0, errors: 0, deferred: 0, available: 96, usable_positions: 96, missing_positions: 0,
    suggested_limit: null, fill_order_label: "Por filas, de izquierda a derecha", fill_mode_label: "Secuencial continuo", next_position: "A1", manual_target: null,
    first_position: null, last_position: null, next_position_after: null, rack: { id: 7, display_name: "14/12/2026 Biología 001", barcode: "R-BM-20261214-001" } },
};
const RESULT = { batch: "b-1", file_name: BASE.file_name, total_rows: 96, stored: 2, no_sample: 94, excluded: 0, deferred: 0, errors: 0,
  first_position: "A3", last_position: "A4", next_position: null, rack: BASE.summary.rack };

const file = () => new File(['"General:Pos";"General:Sample Name"\n"A1";"M001"'], "2026-12-14 STI - 1.csv", { type: "text/csv" });
const sent = (i: number) => { const [path, form] = up.current.mock.calls[i]; return { path, form: Object.fromEntries((form as FormData).entries()) as Record<string, any> }; };
const lastSent = () => sent(up.current.mock.calls.length - 1);
const sel = (i: number) => JSON.parse(sent(i).form.selected ?? "null");
const mount = (props: Partial<Parameters<typeof CsvImport>[0]> = {}) => {
  const fns = { onBusy: vi.fn(), onStored: vi.fn(), onScan: vi.fn(), onFinish: vi.fn() };
  renderApp(<CsvImport sessionId={5} grid={destGrid()} pending={0} {...fns} {...props} />);
  return fns;
};
const choose = () => fireEvent.change(screen.getByTestId("csv-file"), { target: { files: [file()] } });

// ------------------------------------------------------------------ gestos con el mouse
const src = (l: string) => document.querySelector(`[data-src="${l}"]`) as HTMLElement;
const dst = (l: string) => document.querySelector(`[data-testid="dest-panel"] [data-label="${l}"]`) as HTMLElement;
const state = (l: string) => src(l).dataset.state;
const down = (l: string) => fireEvent.pointerDown(src(l), { button: 0, pointerId: 1, pointerType: "mouse" });
const over = (l: string) => fireEvent.pointerOver(src(l), { pointerId: 1, pointerType: "mouse" });
const release = (target: EventTarget = window) => fireEvent.pointerUp(target, { button: 0, pointerId: 1, pointerType: "mouse" });
const click = (l: string) => { down(l); release(); };
const drag = (from: number, to: number) => { down(label(from)); for (let s = from + 1; s <= to; s++) over(label(s)); release(); };
const selectedSeqs = () => [...document.querySelectorAll('[data-testid="source-grid"] [aria-selected="true"]')].map((e) => Number((e as HTMLElement).textContent)).sort((a, b) => a - b);
const count = () => screen.getByTestId("source-count").textContent;
const none = () => fireEvent.click(screen.getByRole("button", { name: /Ninguna/ }));
const settled = async (calls: number) => { await waitFor(() => expect(up.current).toHaveBeenCalledTimes(calls)); await waitFor(() => expect(screen.queryByTestId("dest-recalc")).toBeNull()); };
const ready = async () => { mount(); choose(); await screen.findByTestId("source-grid"); await settled(1); };

beforeEach(() => { up.current = vi.fn(server(catalog96())); localStorage.clear(); });

describe("importar desde CSV: rack de origen", () => {
  it("1–2. un CSV de 96 muestras se dibuja como placa A1…H12 con etiquetas, todas seleccionadas al cargarlo", async () => {
    await ready();
    expect(sent(0).path).toBe("/samples/sessions/5/csv-preview/");
    expect(sent(0).form.selected).toBeUndefined(); // primera lectura: sin selección, como en 1.8.0
    expect(up.current).toHaveBeenCalledTimes(1); // todas elegibles: la vista previa recibida ya es la de la selección
    const grid = screen.getByTestId("source-grid");
    expect(grid.querySelectorAll('[role="gridcell"]')).toHaveLength(96);
    expect([...grid.querySelectorAll('[role="rowheader"]')].map((e) => e.textContent)).toEqual(ROWS.split(""));
    expect([...grid.querySelectorAll('[role="columnheader"]')].map((e) => e.textContent)).toEqual(LAYOUT.col_labels);
    expect(screen.getByText("Rack de origen — Equipo de extracción")).toBeInTheDocument();
    expect(screen.getByText("Rack de destino — Almacenamiento")).toBeInTheDocument();
    expect(screen.getByText("Placa de 96 posiciones (8 × 12)")).toBeInTheDocument();
    expect(state("A1")).toBe("selected");
    expect(src("B1")).toHaveTextContent("2"); // número de orden canónico visible
    expect(src("A2").title).toBe("A2 · M009 · n.º de orden 9 · seleccionada · destino propuesto A9");
    expect(count()).toBe("96 seleccionadas de 96 disponibles");
    expect(screen.getByTestId("csv-store")).toHaveTextContent("Almacenar 96 muestras");
    expect(screen.queryByTestId("csv-rows")).toBeNull(); // la tabla es una vista secundaria opcional
    expect(document.body.textContent).not.toMatch(/Failed|R04/);
  });

  it("alterna entre vista compacta y vista con códigos, y muestra la tabla como vista secundaria", async () => {
    await ready();
    expect(src("A1")).toHaveTextContent(/^1$/);
    await userEvent.click(screen.getByRole("button", { name: /Códigos/ }));
    expect(src("A1")).toHaveTextContent("M001");
    expect(localStorage.getItem("labstock:csv-source-view")).toBe("codes");
    await userEvent.click(screen.getByTestId("csv-table-toggle"));
    const rows = within(screen.getByTestId("csv-rows")).getAllByRole("row").slice(1);
    expect(rows).toHaveLength(96);
    expect(rows[0]).toHaveTextContent("1M001A1A1Seleccionada");
    await userEvent.click(within(rows[1]).getByRole("checkbox"));
    expect(state("B1")).toBe("available");
  });

  it("3. clic: agrega o quita una muestra sin borrar la selección anterior y sin teclas", async () => {
    await ready();
    none();
    click("A1"); click("C1"); click("A3");
    expect(selectedSeqs()).toEqual([1, 3, 17]);
    click("C1");
    expect(selectedSeqs()).toEqual([1, 17]);
    expect(count()).toBe("2 seleccionadas de 96 disponibles");
  });

  it("4, 12. arrastre: agrega lo recorrido; pasar varias veces por la misma posición no la alterna", async () => {
    await ready();
    none();
    await settled(2);
    down("A1"); over("B1"); over("C1"); over("B1"); over("A1"); over("B1"); over("D1");
    expect(src("C1").dataset.drag).toBe("1"); // resaltado temporal durante el arrastre
    expect(selectedSeqs()).toEqual([1, 2, 3, 4]); // retroalimentación inmediata
    expect(up.current).toHaveBeenCalledTimes(2); // ninguna petición por cada posición recorrida
    release();
    expect(selectedSeqs()).toEqual([1, 2, 3, 4]);
    expect(src("C1").dataset.drag).toBeUndefined();
    await settled(3); // una sola petición al terminar el gesto
    expect(sel(2)).toEqual([2, 14, 26, 38]);
  });

  it("5. arrastre que comienza sobre una seleccionada: deselecciona todo lo recorrido", async () => {
    await ready();
    down("A1"); over("B1"); over("C1"); over("D1"); over("C1"); over("B1"); release();
    expect(["A1", "B1", "C1", "D1", "E1"].map(state)).toEqual(["available", "available", "available", "available", "selected"]);
    expect(count()).toBe("92 seleccionadas de 96 disponibles");
  });

  it("13. el arrastre termina aunque se suelte el botón fuera del rack; Escape lo cancela", async () => {
    await ready();
    none();
    drag(1, 3);
    down("A2"); over("B2");
    release(document.body); // fuera del rack
    expect(selectedSeqs()).toEqual([1, 2, 3, 9, 10]);
    down("A3"); over("B3"); over("C3");
    fireEvent.keyDown(window, { key: "Escape" });
    expect(selectedSeqs()).toEqual([1, 2, 3, 9, 10]);
    over("D3"); release(); // el gesto cancelado ya no continúa
    expect(selectedSeqs()).toEqual([1, 2, 3, 9, 10]);
  });

  it("6. modalidad rectangular: un solo gesto de A1 a D3 agrega el bloque, sin borrar lo anterior", async () => {
    await ready();
    none();
    click("H12");
    await userEvent.click(screen.getByTestId("select-mode-rect"));
    down("A1"); over("B2"); over("D3");
    expect(src("C2").dataset.drag).toBe("1");
    release();
    expect(selectedSeqs()).toEqual([1, 2, 3, 4, 9, 10, 11, 12, 17, 18, 19, 20, 96]);
    expect(localStorage.getItem("labstock:csv-select-mode")).toBe("rect");
    // Un bloque que comienza sobre una seleccionada se quita.
    down("B2"); over("C3"); release();
    expect(selectedSeqs()).toEqual([1, 2, 3, 4, 9, 12, 17, 20, 96]);
  });

  it("7. filas y columnas completas: clic en la etiqueta selecciona; si ya estaban todas, las quita", async () => {
    await ready();
    none();
    fireEvent.click(document.querySelector('[data-rowlabel="C"]')!);
    expect(selectedSeqs()).toEqual([3, 11, 19, 27, 35, 43, 51, 59, 67, 75, 83, 91]);
    fireEvent.click(document.querySelector('[data-col="2"]')!);
    expect(selectedSeqs()).toEqual([3, 9, 10, 11, 12, 13, 14, 15, 16, 19, 27, 35, 43, 51, 59, 67, 75, 83, 91]);
    fireEvent.click(document.querySelector('[data-rowlabel="C"]')!);
    expect(selectedSeqs()).toEqual([9, 10, 12, 13, 14, 15, 16]);
  });

  it("selecciona todas, ninguna e invierte la selección desde la barra", async () => {
    await ready();
    none();
    drag(1, 10);
    fireEvent.click(screen.getByRole("button", { name: /Invertir/ }));
    expect(count()).toBe("86 seleccionadas de 96 disponibles");
    expect(state("A1")).toBe("available");
    fireEvent.click(screen.getByRole("button", { name: /Todas/ }));
    expect(count()).toBe("96 seleccionadas de 96 disponibles");
  });

  it("también se puede usar con el teclado como alternativa", async () => {
    await ready();
    none();
    const a1 = src("A1");
    a1.focus();
    fireEvent.keyDown(a1, { key: "ArrowDown" });
    fireEvent.keyDown(document.activeElement!, { key: " " });
    expect(selectedSeqs()).toEqual([2]);
  });
});

describe("importar desde CSV: selección discontinua y orden canónico", () => {
  it("8–9, 15. dos grupos separados (1–10 y 40–49) suman 20; el destino muestra solo esas 20, sin huecos", async () => {
    await ready();
    none();
    drag(1, 10);
    drag(40, 49);
    expect(count()).toBe("20 seleccionadas de 96 disponibles");
    expect(selectedSeqs()).toEqual([...Array.from({ length: 10 }, (_, i) => i + 1), ...Array.from({ length: 10 }, (_, i) => i + 40)]);
    await settled(2); // un solo recálculo para los tres gestos seguidos (debounce)
    expect(screen.getByTestId("sum-selected")).toHaveTextContent("20");
    expect(screen.getByTestId("sum-unselected")).toHaveTextContent("76");
    expect(screen.getByTestId("sum-range")).toHaveTextContent("A1 → B8");
    const proposed = [...document.querySelectorAll('[data-testid="dest-panel"] [data-state="proposed"]')];
    expect(proposed).toHaveLength(20);
    expect(dst("A11").title).toContain("M040"); // la 11.ª propuesta es la muestra n.º 40
    expect(screen.getByTestId("csv-store")).toHaveTextContent("Almacenar 20 muestras");
    expect(screen.getByTestId("csv-store")).toBeEnabled();
    click(label(60)); // se pueden seguir agregando o quitando muestras
    expect(count()).toBe("21 seleccionadas de 96 disponibles");
  });

  it("10–11. seleccionar 40–49 antes que 1–10 no cambia el orden de almacenamiento", async () => {
    await ready();
    none();
    drag(40, 49);
    await settled(2);
    drag(1, 10);
    await settled(3);
    const rowsOf = (seqs: number[]) => seqs.map((s) => catalog96()[s - 1].row);
    expect(sel(2)).toEqual(rowsOf([...Array.from({ length: 10 }, (_, i) => i + 1), ...Array.from({ length: 10 }, (_, i) => i + 40)]).sort((a, b) => a - b));
    const order = DEST_LABELS.slice(0, 20).map((l) => /· (M\d+)/.exec(dst(l).title)![1]);
    expect(order).toEqual([1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 40, 41, 42, 43, 44, 45, 46, 47, 48, 49].map(code));
    await userEvent.click(screen.getByTestId("csv-store"));
    expect(lastSent().path).toBe("/samples/sessions/5/csv-commit/");
    expect(JSON.parse(lastSent().form.selected)).toEqual(sel(2)); // la selección exacta de la vista previa vigente
    expect(lastSent().form.preview_id).toBe(`firma-${sel(2).join(".")}`);
    await screen.findByTestId("csv-result");
  });

  it("14. una muestra quitada sigue visible y se puede reincorporar", async () => {
    await ready();
    click("D5");
    expect(state("D5")).toBe("available");
    expect(src("D5")).toHaveTextContent("36");
    await settled(2);
    expect(screen.getByTestId("sum-unselected")).toHaveTextContent("1");
    expect(screen.getByTestId("sum-errors")).toHaveTextContent("0"); // no seleccionada no es un error
    click("D5");
    await settled(3);
    expect(state("D5")).toBe("selected");
    expect(screen.getByTestId("csv-store")).toHaveTextContent("Almacenar 96 muestras");
  });

  it("muestra en el destino la posición propuesta de la muestra inspeccionada en el origen", async () => {
    await ready();
    fireEvent.pointerEnter(src("B2"));
    expect(screen.getByTestId("csv-selection")).toHaveTextContent("M010 · posición B2 en el extractor · n.º 10 → posición propuesta A10 (n.º 10 del lote)");
    expect(dst("A10").className).toContain("ring-green-500");
    fireEvent.click(dst("A3"));
    expect(screen.getByTestId("csv-selection")).toHaveTextContent("M003");
  });
});

describe("importar desde CSV: recálculo del destino", () => {
  it("21. deshabilita el almacenamiento mientras recalcula: la vista previa anterior ya no vale", async () => {
    let resolve: (v: any) => void = () => {};
    const real = server(catalog96());
    await ready();
    up.current.mockImplementationOnce((p: string, f: FormData) => new Promise((r) => { resolve = () => r(real(p, f)); }));
    click("A1");
    expect(screen.getByTestId("csv-store")).toBeDisabled();
    expect(screen.getByTestId("csv-store")).toHaveTextContent("Almacenar 95 muestras");
    await waitFor(() => expect(up.current).toHaveBeenCalledTimes(2));
    expect(screen.getByTestId("dest-recalc")).toBeInTheDocument();
    await act(async () => resolve(null));
    await waitFor(() => expect(screen.getByTestId("csv-store")).toBeEnabled());
  });

  it("22. una respuesta antigua que llega tarde no sobrescribe una selección más reciente", async () => {
    const real = server(catalog96());
    const pending: (() => void)[] = [];
    await ready();
    up.current.mockImplementation((p: string, f: FormData) => new Promise((r) => pending.push(() => r(real(p, f)))));
    none();
    await waitFor(() => expect(up.current).toHaveBeenCalledTimes(2));
    drag(1, 3);
    await waitFor(() => expect(up.current).toHaveBeenCalledTimes(3));
    await act(async () => pending[1]()); // llega primero la respuesta nueva (3 muestras)…
    await act(async () => pending[0]()); // …y después la antigua (selección vacía)
    await waitFor(() => expect(screen.getByTestId("csv-store")).toBeEnabled());
    expect(screen.getByTestId("csv-store")).toHaveTextContent("Almacenar 3 muestras");
    expect([...document.querySelectorAll('[data-testid="dest-panel"] [data-state="proposed"]')]).toHaveLength(3);
  });

  it("16. con posiciones ya ocupadas en el destino, las propuestas usan las siguientes libres", async () => {
    up.current = vi.fn(server(catalog96(), { occupied: [1, 2, 3] }));
    mount({ grid: destGrid([1, 2, 3]) });
    choose();
    await screen.findByTestId("source-grid");
    await settled(1);
    none();
    drag(1, 2);
    await settled(2);
    expect(dst("A1").dataset.state).toBe("occupied");
    expect(dst("A4").dataset.state).toBe("proposed");
    expect(dst("A5").title).toContain("M002");
  });

  it("17. capacidad insuficiente: lo indica, no almacena y ofrece un lote controlado", async () => {
    up.current = vi.fn(server(catalog96(), { capacity: 24 }));
    const fns = mount({ grid: destGrid([], 24) });
    choose();
    const box = await screen.findByTestId("csv-capacity");
    expect(box).toHaveTextContent("Posiciones faltantes72");
    expect(screen.getByTestId("csv-store")).toBeDisabled();
    expect(state("A4")).toBe("pending"); // la n.º 25 queda pendiente por falta de capacidad
    await userEvent.click(within(box).getByRole("button", { name: /elegir o crear otro rack/ }));
    expect(fns.onFinish).toHaveBeenCalled();
    await userEvent.click(within(box).getByRole("button", { name: /solo las primeras 24/ }));
    await waitFor(() => expect(screen.getByTestId("csv-store")).toBeEnabled());
    expect(lastSent().form.limit).toBe("24");
    expect(screen.getByTestId("csv-store")).toHaveTextContent("Almacenar 24 muestras");
  });

  it("continúa solo con las 8 pendientes de una selección discontinua de 20 en 96", async () => {
    const preview = server(catalog96(), { capacity: 12 });
    up.current = vi.fn((path, form) => path.endsWith("csv-commit/")
      ? Promise.resolve({ result: { ...RESULT, stored: 12, deferred: 8 }, session: { id: 5 } })
      : preview(path, form));
    const onContinue = vi.fn();
    mount({ grid: destGrid([], 12), onContinue });
    choose();
    await settled(1);
    none(); drag(40, 49); drag(1, 10);
    await settled(2);
    await userEvent.click(screen.getByRole("button", { name: /solo las primeras 12/ }));
    await settled(3);
    await userEvent.click(screen.getByTestId("csv-store"));
    await userEvent.click(await screen.findByRole("button", { name: /Continuar con 8 pendientes/ }));
    const carry = onContinue.mock.calls[0][0];
    expect(carry.rows).toEqual(catalog96().slice(41, 49).map((i) => i.row));
    up.current = vi.fn(server(catalog96()));
    mount({ sessionId: 6, continuation: carry });
    await settled(1);
    expect(selectedSeqs()).toEqual([42, 43, 44, 45, 46, 47, 48, 49]);
    expect(lastSent().path).toBe("/samples/sessions/6/csv-preview/");
    expect(lastSent().form.limit).toBeUndefined();
  });

  it("recupera las filas pendientes al recargar y excluye las que ya se guardaron", async () => {
    const preview = server(catalog96({ 42: { stored: true } }));
    up.current = vi.fn(async (path, form) => ({ ...await preview(path, form), selection_key: "opaque" }));
    sessionStorage.setItem("labstock:deferred:opaque", JSON.stringify(catalog96().slice(41, 49).map((i) => i.row)));
    mount(); choose(); await settled(2);
    expect(selectedSeqs()).toEqual([43, 44, 45, 46, 47, 48, 49]);
    await userEvent.click(screen.getByTestId("csv-store"));
    await screen.findByTestId("csv-result");
    expect(sessionStorage.getItem("labstock:deferred:opaque")).toBeNull();
  });

  it("18–19. inválidos en incidencias, ya almacenadas en azul: ninguna se selecciona y no bloquean", async () => {
    const cat = catalog96({
      2: { kind: "no_sample", code: "", seq: null }, 5: { stored: true, stored_at: "Rack anterior · A5" }, 6: { stored: true, stored_at: "Rack anterior · A6" },
      7: { kind: "duplicate_code", message: "El código M007 se repite en el archivo." },
    });
    cat.push({ row: 200, code: "X-1", source_position: "1A", r: null, c: null, kind: "bad_position", message: "Posición del extractor «1A» no válida.", seq: null, stored: false, stored_at: null });
    up.current = vi.fn(server(cat));
    mount();
    choose();
    await screen.findByTestId("source-grid");
    await settled(2); // segunda vista previa: solo las elegibles
    expect(sel(1)).not.toContain(cat[4].row);
    expect(["B1", "E1", "F1", "G1"].map(state)).toEqual(["no_sample", "stored", "stored", "invalid"]);
    expect(src("E1").title).toContain("almacenada en Rack anterior · A5");
    expect(count()).toBe("92 seleccionadas de 92 disponibles");
    click("E1"); click("G1"); // no se pueden seleccionar
    expect(count()).toBe("92 seleccionadas de 92 disponibles");
    const incidents = screen.getByTestId("csv-incidents");
    expect(incidents).toHaveTextContent("X-1");
    expect(incidents).toHaveTextContent("M007");
    expect(screen.getByTestId("sum-stored")).toHaveTextContent("2");
    expect(screen.getByTestId("sum-errors")).toHaveTextContent("2");
    expect(screen.getByTestId("csv-store")).toBeEnabled();
    expect(screen.getByTestId("csv-store")).toHaveTextContent("Almacenar 92 muestras");
  });

  it("20. si se elige un registro que el servidor rechaza, impide almacenar y permite quitarlo", async () => {
    const cat = catalog96({ 7: { kind: "duplicate_code", message: "El código M007 se repite." } });
    up.current = vi.fn(server(cat));
    mount();
    choose();
    const incidents = await screen.findByTestId("csv-incidents");
    await settled(2);
    await userEvent.click(within(incidents).getByRole("checkbox"));
    const errors = await screen.findByTestId("csv-errors");
    expect(errors).toHaveTextContent("M007");
    expect(screen.getByTestId("csv-store")).toBeDisabled();
    await userEvent.click(within(errors).getByRole("button", { name: /Quitar estas 1/ }));
    await waitFor(() => expect(screen.getByTestId("csv-store")).toBeEnabled());
  });

  it("sin muestras seleccionadas el botón queda deshabilitado", async () => {
    await ready();
    none();
    await settled(2);
    expect(screen.getByTestId("csv-store")).toHaveTextContent("Almacenar 0 muestras");
    expect(screen.getByTestId("csv-store")).toBeDisabled();
  });

  it("27. los estados tienen variante clara y oscura y un indicador además del color", async () => {
    for (const k of ["selected", "available", "invalid", "stored", "pending"] as const) expect(SOURCE_CLS[k]).toMatch(/dark:/);
    await ready();
    expect(src("A1").querySelector("svg")).not.toBeNull(); // marca de seleccionada
    expect(screen.getByTestId("source-legend")).toHaveTextContent("Ya almacenada");
  });
});

describe("importar desde CSV: compatibilidad 1.8.0", () => {
  it("la cuadrícula sin vista previa conserva su comportamiento (próxima posición)", () => {
    const g = destGrid();
    renderApp(<RackGrid grid={{ ...g, next_position: "A3", next_position_id: 3 }} />);
    expect((document.querySelector('[data-label="A3"]') as HTMLElement).dataset.state).toBe("next");
    expect(screen.queryByText("Propuesta para el archivo")).toBeNull();
  });

  it("pide el mapeo de columnas solo cuando el archivo es de otro equipo", async () => {
    const real = server(catalog96());
    up.current.mockResolvedValueOnce({ ...BASE, headers: ["Well", "Tube"], mapping: { code: null, position: "Well" }, recognized: false, needs_mapping: true, rows: [], preview_id: undefined, summary: { total_rows: 3 } })
      .mockImplementationOnce(async (p: string, f: FormData) => ({ ...(await real(p, f)), headers: ["Well", "Tube"], mapping: { code: "Tube", position: "Well" }, recognized: false }));
    mount();
    choose();
    const box = await screen.findByTestId("csv-mapping");
    expect(screen.queryByTestId("csv-store")).toBeNull();
    const [codeSel, position] = within(box).getAllByRole("combobox") as HTMLSelectElement[];
    expect(position.value).toBe("Well");
    await userEvent.selectOptions(codeSel, "Tube");
    await userEvent.click(within(box).getByRole("button", { name: "Generar vista previa" }));
    await screen.findByTestId("csv-store");
    expect(JSON.parse(sent(1).form.mapping)).toEqual({ code: "Tube", position: "Well" });
  });

  it("no permite almacenar mientras hay lecturas de escaneo pendientes de confirmar", async () => {
    mount({ pending: 2 });
    choose();
    await screen.findByTestId("csv-summary");
    expect(screen.getByTestId("csv-store")).toBeDisabled();
    expect(screen.getByText(/2 lectura\(s\) de escaneo pendientes/)).toBeInTheDocument();
  });
});

describe("importar desde CSV: confirmación", () => {
  it("almacena solo con la confirmación explícita y muestra el resumen con las cuatro opciones", async () => {
    let finish: (v: any) => void = () => {};
    const fns = mount();
    choose();
    await screen.findByTestId("source-grid");
    await settled(1);
    expect(fns.onStored).not.toHaveBeenCalled(); // seleccionar no almacena
    up.current.mockImplementationOnce(() => new Promise((r) => { finish = r; }));
    await userEvent.click(screen.getByTestId("csv-store"));
    expect(sent(1).path).toBe("/samples/sessions/5/csv-commit/");
    expect(sent(1).form.preview_id).toBe("firma-todo");
    expect(sent(1).form.idempotency_key).toMatch(/^[0-9a-f-]{36}$/);
    expect(sent(1).form.file).toBeInstanceOf(File);
    expect(fns.onBusy).toHaveBeenLastCalledWith(true);
    expect(screen.queryByTestId("csv-result")).toBeNull();
    expect(screen.getByTestId("csv-store")).toBeDisabled(); // protege del doble clic
    finish({ result: RESULT, session: { id: 5, stored_count: 2 } });
    const done = await screen.findByTestId("csv-result");
    expect(done).toHaveTextContent("Importación completada");
    for (const text of ["Muestras almacenadas2", "Registros sin muestra94", "Errores0", "Primera posiciónA3", "Última posiciónA4"]) expect(done).toHaveTextContent(text);
    expect(fns.onStored).toHaveBeenCalledWith({ id: 5, stored_count: 2 });
    expect(fns.onBusy).toHaveBeenLastCalledWith(false);
    expect(within(done).getByRole("link", { name: "Ver el rack" })).toHaveAttribute("href", "/muestras/racks?rack=7");
    await userEvent.click(within(done).getByRole("button", { name: /Continuar escaneando/ }));
    expect(fns.onScan).toHaveBeenCalled();
    await userEvent.click(within(done).getByRole("button", { name: /Finalizar almacenamiento/ }));
    expect(fns.onFinish).toHaveBeenCalled();
    await userEvent.click(within(done).getByRole("button", { name: /Importar otro CSV/ }));
    expect(screen.getByRole("button", { name: /Seleccionar archivo CSV/ })).toBeInTheDocument();
  });

  it("si el rack cambió, recalcula la vista previa con la misma selección y pide revisarla de nuevo", async () => {
    const fns = mount();
    choose();
    await screen.findByTestId("source-grid");
    await settled(1);
    none();
    drag(1, 4);
    await settled(2);
    up.current.mockRejectedValueOnce(new ApiError(409, { code: "conflict", reason: "preview_stale", detail: "El rack cambió." }));
    await userEvent.click(screen.getByTestId("csv-store"));
    expect(await screen.findByText(/El rack cambió después de generar la vista previa/)).toBeInTheDocument();
    await waitFor(() => expect(up.current).toHaveBeenCalledTimes(4));
    expect(sent(3).path).toBe("/samples/sessions/5/csv-preview/");
    expect(sel(3)).toEqual(sel(1));
    expect(fns.onStored).not.toHaveBeenCalled();
  });

  it("ante una pérdida de conexión reintenta con la misma clave de idempotencia", async () => {
    mount();
    choose();
    await screen.findByTestId("source-grid");
    await settled(1);
    up.current.mockRejectedValueOnce(new TypeError("Failed to fetch"));
    await userEvent.click(screen.getByTestId("csv-store"));
    expect(await screen.findByRole("alert")).toHaveTextContent("puede reintentar sin riesgo de duplicarlo");
    expect(screen.queryByTestId("csv-result")).toBeNull();
    await userEvent.click(screen.getByTestId("csv-store"));
    await screen.findByTestId("csv-result");
    expect(sent(2).form.idempotency_key).toBe(sent(1).form.idempotency_key);
  });

  it("muestra el motivo cuando el archivo no se puede leer", async () => {
    up.current.mockRejectedValue(new ApiError(400, { detail: "El archivo está vacío." }));
    mount();
    choose();
    expect(await screen.findByRole("alert")).toHaveTextContent("El archivo está vacío.");
    expect(screen.queryByTestId("csv-store")).toBeNull();
  });
});
