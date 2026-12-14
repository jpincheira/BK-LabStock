import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "../api";
import Consume from "../pages/Consume";
import Dashboard from "../pages/Dashboard";
import { authValue, mockApi, renderApp, TREE } from "./helpers";

const apiMock = vi.hoisted(() => ({ current: null as any }));
const auth = vi.hoisted(() => ({ current: null as any }));
vi.mock("../api", async (orig) => ({ ...(await orig<any>()), api: (...a: any[]) => apiMock.current(...a) }));
vi.mock("../auth", () => ({ useAuth: () => auth.current }));
vi.mock("recharts", () => { const N = ({ children }: any) => <div>{children}</div>; return { Bar: N, BarChart: N, CartesianGrid: N, Legend: N, ResponsiveContainer: N, Tooltip: N, XAxis: N, YAxis: N }; });

const SECTIONS = [{ id: 1, code: "BM", name: "Biología Molecular" }, { id: 2, code: "INM", name: "Inmunología" }];

describe("consumos: sección consumidora", () => {
  const candidate = { id: 9, lot: 7, location: 110, lot_number: "L1", expiry_date: "2027-06-30", state: "approved", days_to_expiry: 200, section_name: null, reservation: "shared", location_path: "Laboratorio Central → Primer piso → Bodega de plásticos", physical: { temperature: "" }, quantity: "100" };
  let api: ReturnType<typeof mockApi>;
  const consumeOk = (body: any) => ({ product_name: "Puntas 200 µL", lot_number: "L1", quantity: "-1", location_code: "BOD-PL", balance_after: "99", consumer_section_name: SECTIONS.find((s) => s.id === Number(body.consumer_section))?.name });
  const setup = (info: any) => {
    let active = info.active;
    api = mockApi({
      "/settings/": { auto_deduct_on_scan: true }, "/option-lists/motivos_egreso/": { items: [{ id: 4, label: "Consumo rutinario", is_active: true, is_default: true }] },
      "/option-lists/equipos/": { items: [] }, "/option-lists/metodologias/": { items: [] },
      "/consumption-sessions/current/": { session: null, movements: [] }, "/consumption-sessions/": { count: 0, results: [] },
      "GET /consumer-sections/": () => ({ ...info, active }),
      "POST /consumer-sections/": ({ body }: any) => { active = body.consumer_section; return { active }; },
      "POST /scan/": { product: { name: "Puntas 200 µL" }, unambiguous: true, candidates: [candidate] },
      "POST /consume/": ({ body }: any) => { if (!body.consumer_section) throw new ApiError(400, { detail: "Seleccione la sección que realiza el consumo.", reason: "consumer_section_required" }); return consumeOk(body); },
      "POST /consume-ok/": ({ body }: any) => ({ product_name: "Puntas 200 µL", lot_number: "L1", quantity: "-1", location_code: "BOD-PL", balance_after: "99", consumer_section_name: SECTIONS.find((s) => s.id === Number(body.consumer_section))?.name }),
    });
    apiMock.current = api.fn;
    auth.current = authValue(["consumption.create"]);
    renderApp(<Consume />);
    return userEvent.setup();
  };
  const scan = async (user: ReturnType<typeof userEvent.setup>) => { await user.type(screen.getByPlaceholderText(/Escanee o escriba/), "PL-200{Enter}"); };
  const consumed = () => api.calls.filter((c) => c.path === "/consume/").map((c) => c.body.consumer_section);

  it("usa la sección predeterminada sin pasos adicionales y la mantiene durante la sesión de escaneo", async () => {
    const user = setup({ sections: SECTIONS, default: 2, active: 2 });
    const select = await screen.findByLabelText("Sección consumidora");
    await waitFor(() => expect(select).toHaveValue("2"));
    await scan(user);
    expect(await screen.findByTestId("scan-feedback")).toHaveTextContent("Consumo de Inmunología");
    await scan(user);
    await waitFor(() => expect(consumed()).toEqual(["2", "2"]));
    expect(select).toHaveValue("2");
  });

  it("permite cambiar la sección consumidora y la nueva queda activa para las siguientes lecturas", async () => {
    const user = setup({ sections: SECTIONS, default: 2, active: 2 });
    const select = await screen.findByLabelText("Sección consumidora");
    await waitFor(() => expect(select).toHaveValue("2"));
    await user.selectOptions(select, "1");
    expect(api.calls.find((c) => c.path === "/consumer-sections/" && c.method === "POST")?.body).toEqual({ consumer_section: 1 });
    await scan(user); await scan(user);
    await waitFor(() => expect(consumed()).toEqual(["1", "1"]));
    expect(screen.getByTestId("scan-feedback")).toHaveTextContent("Consumo de Biología Molecular");
  });

  it("con varias secciones y ninguna predeterminada, el stock compartido pide elegirla una sola vez", async () => {
    const user = setup({ sections: SECTIONS, default: null, active: null });
    const select = await screen.findByLabelText("Sección consumidora");
    await scan(user);
    expect(await screen.findByTestId("scan-feedback")).toHaveTextContent("Seleccione la sección consumidora");
    await user.selectOptions(select, "2");
    await scan(user); await scan(user);
    await waitFor(() => expect(consumed()).toEqual([null, "2", "2"]));
  });

  it("con una sola sección no muestra selector: la sección se asigna sola", async () => {
    setup({ sections: SECTIONS.slice(0, 1), default: 1, active: 1 });
    expect(await screen.findByTestId("consumer-section")).toHaveTextContent("Biología Molecular");
    expect(screen.queryByLabelText("Sección consumidora")).not.toBeInTheDocument();
  });
});

describe("dashboard: filtros independientes y persistentes", () => {
  const data = { active_products: 3, total_units: "40", out_of_stock: 0, below_min: 0, alert_days: 30, expiring_lots: 0, expired_lots: 0, quarantine_lots: 0, month_in: "0", month_out: "0",
    monthly: [], by_section: [], top_consumed: [], low_stock: [], upcoming_expiries: [], expiring: [], critical: [], stock_lines: 1, shared_lines: 1, reserved_lines: 0, filters: {} };
  let api: ReturnType<typeof mockApi>;
  beforeEach(() => {
    api = mockApi({ "/dashboard/": data, "/sections/": { count: 2, results: SECTIONS }, "/categories/": { count: 0, results: [] }, "/brands/": { count: 0, results: [] },
      "/option-lists/temperaturas_almacenamiento/": { items: [] }, "/organization/tree/": TREE });
    apiMock.current = api.fn;
    auth.current = authValue(["dashboard.view", "organization.view"]);
  });
  const dashCalls = () => api.calls.filter((c) => c.path === "/dashboard/").map((c) => c.params);

  it("combina sección y ubicación física, y la actualización automática conserva la selección", async () => {
    const { client } = renderApp(<Dashboard />, "/?section=2&unit=10");
    const section = await screen.findByLabelText("Sección");
    const unit = await screen.findByLabelText("Unidad de almacenamiento");
    await waitFor(() => { expect(section).toHaveValue("2"); expect(unit).toHaveValue("10"); });
    expect(dashCalls().at(-1)).toMatchObject({ section: "2", unit: "10" });
    const before = dashCalls().length;
    await client.refetchQueries({ queryKey: ["dashboard"] }); // lo que hace el temporizador de actualización
    await waitFor(() => expect(dashCalls().length).toBeGreaterThan(before));
    expect(dashCalls().at(-1)).toMatchObject({ section: "2", unit: "10" });
    expect(section).toHaveValue("2"); expect(unit).toHaveValue("10");
  });

  it("cambiar la ubicación no altera el filtro de sección (filtros independientes) y avisa que no hay doble conteo", async () => {
    const user = userEvent.setup();
    renderApp(<Dashboard />, "/?section=2");
    const floor = await screen.findByLabelText("Piso");
    await user.selectOptions(floor, "2");
    await waitFor(() => expect(dashCalls().at(-1)).toMatchObject({ section: "2", floor: "2" }));
    expect(screen.getByLabelText("Sección")).toHaveValue("2");
    // Al elegir piso, las unidades ofrecidas son solo las de ese piso.
    const units = Array.from((screen.getByLabelText("Unidad de almacenamiento") as HTMLSelectElement).options).map((o) => o.text);
    expect(units).toContain("Refrigerador 01"); expect(units).not.toContain("Congelador 03");
    expect(await screen.findByText(/El stock compartido se cuenta una sola vez/)).toBeInTheDocument();
  });
});
