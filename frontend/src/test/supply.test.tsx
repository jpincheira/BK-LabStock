import { fireEvent, screen, within } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { authValue, mockApi, renderApp } from "./helpers";
import Planning from "../pages/Planning";
import Supply from "../pages/Supply";
import SupplyMessages from "../pages/SupplyMessages";

const mocks = vi.hoisted(() => ({ api: vi.fn(), auth: vi.fn() }));
vi.mock("../api", async (orig) => ({ ...(await orig<any>()), api: mocks.api }));
vi.mock("../auth", () => ({ useAuth: mocks.auth }));

function setup(routes: Record<string, unknown>, perms: string[]) {
  const api = mockApi(routes);
  mocks.api.mockImplementation(api.fn);
  mocks.auth.mockReturnValue(authValue(perms));
}

it("muestra el déficit, la fecha límite y el enlace de compra sin editar el catálogo", async () => {
  const row = { product: 1, name: "Control", unit: "kits", mode: "auto", state: "red", ready: true,
    predictive: true, central: 20, satellite: 4, transit: 0, total: 24, orders: [], deficit: 6,
    rate: 2, lead: 15, slack: -3, coverage: 12, reduction: 20, compatible: 1.6, yellow: 40, critical: 30 };
  setup({ "/supply/planning/": [row, { ...row, product: 2, name: "Segundo", state: "yellow", slack: 0 }] },
    ["supply.plan", "purchasing.request"]);
  renderApp(<Planning />);
  expect(await screen.findByText("Emitir OC hoy")).toBeInTheDocument();
  fireEvent.click(screen.getByText("Control"));
  expect(screen.getByText("Déficit proyectado de 6 kits.")).toBeInTheDocument();
  expect(screen.getByRole("link", { name: "Solicitar compra" })).toHaveAttribute("href", "/mis-solicitudes?nueva=1&producto=1");
  expect(screen.queryByText("Guardar cambios")).toBeNull();
});

it("el pedido pendiente solo admite el corte diario o la desactivación", async () => {
  const rule = { users: [], roles: [], app: true, email: false, frequency: "daily" };
  setup({ "/supply/preferences/": { labels: { pending: "Por preparar", red: "Crítico" }, users: [], roles: [],
    config: { enabled: true, days: [0], weekly: 0, time: "17:30", events: { pending: rule, red: rule } } } }, ["settings.manage"]);
  renderApp(<SupplyMessages />);
  const pending = await screen.findByLabelText("Frecuencia · Por preparar");
  expect(within(pending).getAllByRole("option")).toHaveLength(2);
  expect(within(screen.getByLabelText("Frecuencia · Crítico")).getAllByRole("option")).toHaveLength(4);
  expect(screen.getByLabelText("Hora de corte")).toHaveValue("17:30");
});

it("un operador puede recibir sin ver configuración, preparación ni despacho", async () => {
  setup({ "/supply/": [{ id: 2, order_id: 4, number: "REP-000004", name: "Control", local: 0, sent: 3, pending: 0,
    parcels: [{ id: 2, remaining: 3, state: "sent", lot: "M1" }] }] }, ["inventory.view", "supply.receive"]);
  renderApp(<Supply />);
  expect(await screen.findByRole("button", { name: "Recibir" })).toBeEnabled();
  expect(screen.queryByText("Despachar")).toBeNull();
  expect(screen.queryByText("Avisos")).toBeNull();
});
