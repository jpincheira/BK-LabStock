import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "../api";
import { GridData, RackGrid } from "../pages/samples/common";
import CsvImport, { CsvPreview } from "../pages/samples/CsvImport";
import { renderApp } from "./helpers";

// 1.8.0 — modalidad «Importar desde CSV» de la sesión de almacenamiento (escaneo masivo virtual).
const up = vi.hoisted(() => ({ current: null as any }));
vi.mock("../api", async (orig) => ({ ...(await orig<any>()), upload: (...a: any[]) => up.current(...a) }));

const pos = (id: number, label: string, extra: any = {}) => ({ id, row: 0, col: id - 1, label, fill_index: id - 1, state: "available", exists: true, reserved_for: null, sample: null, ...extra });
const GRID: GridData = {
  rack: {}, row_labels: ["A"], col_labels: ["1", "2", "3", "4", "5"], shape: "circle", orientation: "horizontal", fill_order: "rows",
  positions: [pos(1, "A1", { sample: { barcode: "PREVIA", stored_at: null } }), pos(2, "A2", { state: "blocked" }), pos(3, "A3"), pos(4, "A4"), pos(5, "A5", { state: "reserved" })],
  next_position: "A3", next_position_id: 3, next_reason: null, session: null,
};
const row = (order: number | null, code: string, source: string, target: string | null, target_id: number | null, extra: any = {}) =>
  ({ order, row: (order ?? 9) + 1, code, source_position: source, target, target_id, status: "ready", reason: "", message: "", ...extra });
const PREVIEW: CsvPreview = {
  file_name: "2026-12-14 STI - 1.csv", headers: ["General:Pos", "General:Sample Name", "General:Sample Prep Notes"],
  mapping: { code: "General:Sample Name", position: "General:Pos" }, recognized: true, needs_mapping: false, preview_id: "firma-1", csv_order: "",
  rows: [row(1, "0090185", "A1", "A3", 3), row(2, "9000074", "C1", "A4", 4)],
  summary: { total_rows: 96, samples: 2, no_sample: 94, excluded: 0, ready: 2, errors: 0, deferred: 0, available: 2, usable_positions: 2, missing_positions: 0,
    suggested_limit: null, fill_order_label: "Por filas, de izquierda a derecha", fill_mode_label: "Secuencial continuo", next_position: "A3", manual_target: null,
    first_position: "A3", last_position: "A4", next_position_after: null, rack: { id: 7, display_name: "14/12/2026 Biología 001", barcode: "R-BM-20261214-001" } },
};
const RESULT = { batch: "b-1", file_name: PREVIEW.file_name, total_rows: 96, stored: 2, no_sample: 94, excluded: 0, deferred: 0, errors: 0,
  first_position: "A3", last_position: "A4", next_position: null, rack: PREVIEW.summary.rack };

const file = () => new File(['"General:Pos";"General:Sample Name"\n"A1";"0090185"'], "2026-12-14 STI - 1.csv", { type: "text/csv" });
const sent = (i: number) => { const [path, form] = up.current.mock.calls[i]; return { path, form: Object.fromEntries((form as FormData).entries()) as Record<string, any> }; };
const mount = (props: Partial<Parameters<typeof CsvImport>[0]> = {}) => {
  const fns = { onBusy: vi.fn(), onStored: vi.fn(), onScan: vi.fn(), onFinish: vi.fn() };
  renderApp(<CsvImport sessionId={5} grid={GRID} pending={0} {...fns} {...props} />);
  return fns;
};
const choose = () => fireEvent.change(screen.getByTestId("csv-file"), { target: { files: [file()] } });

beforeEach(() => { up.current = vi.fn(); });

describe("importar desde CSV: vista previa", () => {
  it("reconoce el formato del extractor sin pedir el mapeo y muestra el plan sin guardar nada", async () => {
    up.current.mockResolvedValue(PREVIEW);
    mount();
    choose();
    const summary = await screen.findByTestId("csv-summary");
    expect(sent(0).path).toBe("/samples/sessions/5/csv-preview/");
    expect(sent(0).form.mapping).toBeUndefined();
    expect(screen.queryByTestId("csv-mapping")).toBeNull();
    for (const text of ["Registros leídos", "96", "Muestras detectadas", "Registros sin muestra", "94", "Por columnas del extractor", "Por filas, de izquierda a derecha · Secuencial continuo"]) expect(within(summary).getAllByText(text).length).toBeGreaterThan(0);
    const rows = within(screen.getByTestId("csv-rows")).getAllByRole("row").slice(1).map((r) => r.textContent);
    expect(rows).toEqual(["10090185A1A3Lista", "29000074C1A4Lista"]); // código con cero inicial intacto
    expect(screen.getByTestId("csv-store")).toHaveTextContent("Almacenar 2 muestras");
    expect(screen.getByTestId("csv-store")).toBeEnabled();
    expect(document.body.textContent).not.toMatch(/Failed|R04|Abort|extracción fallida/i); // sin advertencias del proceso de extracción
    expect(up.current).toHaveBeenCalledTimes(1); // todavía no se ha almacenado nada
  });

  it("distingue en la cuadrícula ocupadas, bloqueadas, reservadas, libres y propuestas, y enlaza tabla y rack", async () => {
    up.current.mockResolvedValue(PREVIEW);
    mount();
    choose();
    await screen.findByTestId("csv-summary");
    const cell = (label: string) => document.querySelector(`[data-label="${label}"]`) as HTMLElement;
    expect(["A1", "A2", "A3", "A4", "A5"].map((l) => cell(l).dataset.state)).toEqual(["occupied", "blocked", "proposed", "proposed", "reserved"]);
    expect(cell("A3")).toHaveTextContent("1");
    expect(cell("A4").title).toContain("9000074");
    expect(screen.getByText("Propuesta para el archivo")).toBeInTheDocument();
    await userEvent.click(screen.getByText("9000074")); // fila → posición
    expect(screen.getByTestId("csv-selection")).toHaveTextContent("Posición A4 ← 9000074 · n.º 2 del lote · posición C1 en el extractor");
    await userEvent.click(cell("A3")); // posición → muestra
    expect(screen.getByTestId("csv-selection")).toHaveTextContent("Posición A3 ← 0090185");
    await userEvent.click(cell("A1")); // una posición ocupada no es una propuesta
    expect(screen.getByTestId("csv-selection")).toHaveTextContent("Seleccione una fila");
  });

  it("la cuadrícula sin vista previa conserva su comportamiento (próxima posición)", () => {
    renderApp(<RackGrid grid={GRID} />);
    expect((document.querySelector('[data-label="A3"]') as HTMLElement).dataset.state).toBe("next");
    expect(screen.queryByText("Propuesta para el archivo")).toBeNull();
  });

  it("pide el mapeo de columnas solo cuando el archivo es de otro equipo", async () => {
    up.current.mockResolvedValueOnce({ ...PREVIEW, headers: ["Well", "Tube"], mapping: { code: null, position: "Well" }, recognized: false, needs_mapping: true, rows: [], preview_id: undefined, summary: { total_rows: 3 } })
      .mockResolvedValueOnce({ ...PREVIEW, headers: ["Well", "Tube"], mapping: { code: "Tube", position: "Well" }, recognized: false });
    mount();
    choose();
    const box = await screen.findByTestId("csv-mapping");
    expect(screen.queryByTestId("csv-store")).toBeNull();
    const [code, position] = within(box).getAllByRole("combobox") as HTMLSelectElement[];
    expect(position.value).toBe("Well");
    await userEvent.selectOptions(code, "Tube");
    await userEvent.click(within(box).getByRole("button", { name: "Generar vista previa" }));
    await screen.findByTestId("csv-store");
    expect(JSON.parse(sent(1).form.mapping)).toEqual({ code: "Tube", position: "Well" });
  });

  it("con errores reales impide almacenar y permite excluirlos explícitamente", async () => {
    const bad = row(null, "9000074", "C1", null, null, { row: 4, status: "error", reason: "already_stored", message: "La muestra 9000074 ya está almacenada en Congelador 01." });
    up.current.mockResolvedValueOnce({ ...PREVIEW, rows: [PREVIEW.rows[0], bad], summary: { ...PREVIEW.summary, ready: 1, errors: 1 } })
      .mockResolvedValueOnce({ ...PREVIEW, rows: [PREVIEW.rows[0]], preview_id: "firma-2", summary: { ...PREVIEW.summary, samples: 1, ready: 1, excluded: 1 } });
    mount();
    choose();
    const errors = await screen.findByTestId("csv-errors");
    expect(errors).toHaveTextContent("ya está almacenada en Congelador 01");
    expect(screen.getByTestId("csv-store")).toBeDisabled();
    await userEvent.click(within(errors).getByRole("button", { name: /Excluir estos 1 registro/ }));
    await waitFor(() => expect(screen.getByTestId("csv-store")).toBeEnabled());
    expect(JSON.parse(sent(1).form.excluded)).toEqual([4]);
    expect(screen.getByTestId("csv-store")).toHaveTextContent("Almacenar 1 muestra");
  });

  it("con capacidad insuficiente no almacena y ofrece otro rack o un lote controlado", async () => {
    const full = row(null, "9000074", "C1", null, null, { row: 4, status: "error", reason: "rack_full", message: "El rack está completo." });
    up.current.mockResolvedValueOnce({ ...PREVIEW, rows: [PREVIEW.rows[0], full], summary: { ...PREVIEW.summary, ready: 1, errors: 1, usable_positions: 1, missing_positions: 1, suggested_limit: 1 } })
      .mockResolvedValueOnce({ ...PREVIEW, rows: [PREVIEW.rows[0], { ...full, status: "deferred", reason: "deferred" }], summary: { ...PREVIEW.summary, ready: 1, deferred: 1 } });
    const fns = mount();
    choose();
    const box = await screen.findByTestId("csv-capacity");
    expect(box).toHaveTextContent("Posiciones faltantes1");
    expect(screen.getByTestId("csv-store")).toBeDisabled();
    expect(screen.queryByTestId("csv-errors")).toBeNull();
    await userEvent.click(within(box).getByRole("button", { name: /elegir o crear otro rack/ }));
    expect(fns.onFinish).toHaveBeenCalled();
    await userEvent.click(within(box).getByRole("button", { name: /solo las primeras 1/ }));
    await waitFor(() => expect(screen.getByTestId("csv-store")).toBeEnabled());
    expect(sent(1).form.limit).toBe("1");
  });

  it("no permite almacenar mientras hay lecturas de escaneo pendientes de confirmar", async () => {
    up.current.mockResolvedValue(PREVIEW);
    mount({ pending: 2 });
    choose();
    await screen.findByTestId("csv-summary");
    expect(screen.getByTestId("csv-store")).toBeDisabled();
    expect(screen.getByText(/2 lectura\(s\) de escaneo pendientes/)).toBeInTheDocument();
  });
});

describe("importar desde CSV: confirmación", () => {
  it("almacena el lote aceptado y solo entonces muestra el resumen con las cuatro opciones", async () => {
    let finish: (v: any) => void = () => {};
    up.current.mockResolvedValueOnce(PREVIEW).mockImplementationOnce(() => new Promise((r) => { finish = r; }));
    const fns = mount();
    choose();
    await userEvent.click(await screen.findByTestId("csv-store"));
    expect(sent(1).path).toBe("/samples/sessions/5/csv-commit/");
    expect(sent(1).form.preview_id).toBe("firma-1");
    expect(sent(1).form.idempotency_key).toMatch(/^[0-9a-f-]{36}$/);
    expect(sent(1).form.file).toBeInstanceOf(File);
    expect(fns.onBusy).toHaveBeenLastCalledWith(true); // el escaneo y la finalización quedan deshabilitados mientras tanto
    expect(screen.queryByTestId("csv-result")).toBeNull(); // sin mensaje de éxito antes de la respuesta del servidor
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
    expect(document.body.textContent).not.toMatch(/Failed|R04/);
  });

  it("si el rack cambió, recalcula la vista previa y pide revisarla de nuevo", async () => {
    up.current.mockResolvedValueOnce(PREVIEW)
      .mockRejectedValueOnce(new ApiError(409, { code: "conflict", reason: "preview_stale", detail: "El rack cambió." }))
      .mockResolvedValueOnce({ ...PREVIEW, preview_id: "firma-2" });
    const fns = mount();
    choose();
    await userEvent.click(await screen.findByTestId("csv-store"));
    expect(await screen.findByText(/El rack cambió después de generar la vista previa/)).toBeInTheDocument();
    await waitFor(() => expect(up.current).toHaveBeenCalledTimes(3));
    expect(sent(2).path).toBe("/samples/sessions/5/csv-preview/");
    expect(fns.onStored).not.toHaveBeenCalled();
    expect(screen.queryByTestId("csv-result")).toBeNull();
  });

  it("ante una pérdida de conexión reintenta con la misma clave de idempotencia", async () => {
    up.current.mockResolvedValueOnce(PREVIEW).mockRejectedValueOnce(new TypeError("Failed to fetch")).mockResolvedValueOnce({ result: RESULT, session: {} });
    mount();
    choose();
    await userEvent.click(await screen.findByTestId("csv-store"));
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
