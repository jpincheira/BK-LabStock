import { fireEvent, screen, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { authValue, mockApi, renderApp } from "./helpers";
import Costs from "../pages/Costs";
import { NAV } from "../nav";

const mocks = vi.hoisted(() => ({ api: vi.fn(), auth: vi.fn() }));
vi.mock("../api", async (orig) => ({ ...(await orig<any>()), api: mocks.api }));
vi.mock("../auth", () => ({ useAuth: mocks.auth }));

const row = { id:7, name:"Control", section:1, section_name:"Lab", outputs:2, sale_price:"90",
  total:"50", unit_cost:25, margin:65, created_at:"2026-01-01",
  lines:[{product:8, code:"X", name:"Reactivo", unit:"determinaciones", divisor:1, quantity:"2", price:"25", subtotal:"50"}] };
function setup(perms: string[]) {
  const api = mockApi({
    "/cost-sheets/":[row], "/products/":[], "/sections/":[{id:1,name:"Lab"}],
    "POST /cost-sheets/7/preview/":row, "PATCH /cost-sheets/7/":row,
  });
  mocks.api.mockImplementation(api.fn);
  mocks.auth.mockReturnValue(authValue(perms));
  renderApp(<Costs/>);
  return api.calls;
}

it("oculta la gestión técnica y conserva los grupos con módulos", () => {
  expect(NAV.every(g=>g.items.length && g.group !== "Gestión técnica")).toBe(true);
  const paths = NAV.flatMap(g=>g.items.map(i=>i.to));
  expect(paths).not.toContain("/equipos");
  expect(paths).not.toContain("/temperaturas");
});

it("permite consultar sin mostrar creación ni edición", async () => {
  setup(["products.view_prices"]);
  fireEvent.click(await screen.findByText("Ver ficha"));
  expect(screen.queryByText("Editar ficha")).toBeNull();
  expect(screen.queryByText("Nueva ficha")).toBeNull();
});

it("precarga la modalidad antigua, permite cancelar y actualiza la misma ficha", async () => {
  const calls = setup(["products.view_prices","costs.edit"]);
  fireEvent.click(await screen.findByText("Editar ficha"));
  expect(screen.getByDisplayValue("Control")).toBeInTheDocument();
  expect(screen.getByLabelText("Unidad de consumo")).toHaveValue("kit");
  fireEvent.click(screen.getByText("Cancelar"));
  expect(calls.some(c=>c.method==="PATCH")).toBe(false);
  fireEvent.click(screen.getByText("Editar ficha"));
  fireEvent.change(screen.getByLabelText("Cantidad por grupo"), {target:{value:"3"}});
  fireEvent.click(screen.getByText("Actualizar precios desde catálogo"));
  await waitFor(()=>expect(calls.some(c=>c.path.endsWith("/preview/") && c.body.refresh_prices)).toBe(true));
  fireEvent.click(screen.getByText("Guardar cambios"));
  await waitFor(()=>expect(calls.filter(c=>c.method==="PATCH")).toEqual([
    expect.objectContaining({path:"/cost-sheets/7/",body:expect.objectContaining({
      refresh_prices:true, inputs:[{product:"8", quantity:"3", per_kit:true}],
    })}),
  ]));
});
