import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { LEGACY_ROUTES, NAV } from "../nav";
import { countsText, filterTree, flatten, NO_FILTERS, temperatureBand, TreeNode } from "../pages/organization/common";
import Explorer from "../pages/organization/Explorer";
import { SectionModePicker } from "../pages/Products";
import { authValue, mockApi, OPTIONS, renderApp, TREE } from "./helpers";

const apiMock = vi.hoisted(() => ({ current: null as any }));
const auth = vi.hoisted(() => ({ current: null as any }));
vi.mock("../api", async (orig) => ({ ...(await orig<any>()), api: (...a: any[]) => apiMock.current(...a) }));
vi.mock("../auth", () => ({ useAuth: () => auth.current }));

const tree = TREE as unknown as TreeNode[];
const names = (nodes: TreeNode[]) => flatten(nodes).map((x) => x.node.name);

describe("menú «Organización del laboratorio»", () => {
  it("agrupa secciones, infraestructura, unidades y ubicaciones en un único módulo", () => {
    const group = NAV.find((g) => g.group === "Organización del laboratorio");
    expect(group?.items.map((i) => i.label)).toEqual(["Secciones", "Infraestructura física", "Unidades de almacenamiento", "Ubicaciones y compartimentos"]);
  });
  it("retira «Ubicaciones» y «Secciones» del Catálogo y «Equipos y ubicaciones» de Muestras, con redirección", () => {
    const routes = NAV.flatMap((g) => g.items.map((i) => i.to));
    for (const old of ["/ubicaciones", "/secciones", "/muestras/ubicaciones"]) {
      expect(routes).not.toContain(old);
      expect(LEGACY_ROUTES[old]).toMatch(/^\/organizacion\//);
    }
    expect(NAV.flatMap((g) => g.items.map((i) => i.label))).not.toContain("Equipos y ubicaciones");
    expect(new Set(routes).size).toBe(routes.length);
  });
});

describe("árbol de ubicaciones: filtros", () => {
  it("sin filtros oculta lo desactivado y lo muestra al pedirlo", () => {
    expect(names(filterTree(tree, NO_FILTERS))).not.toContain("Armario retirado");
    expect(names(filterTree(tree, { ...NO_FILTERS, inactive: true }))).toContain("Armario retirado");
  });
  it("busca por nombre o código sin distinguir tildes y conserva la ruta completa", () => {
    const found = names(filterTree(tree, { ...NO_FILTERS, q: "plasticos" }));
    expect(found).toEqual(["Laboratorio Central", "Primer piso", "Bodega de plásticos"]);
    expect(names(filterTree(tree, { ...NO_FILTERS, q: "est-02" }))).toEqual(["Laboratorio Central", "Primer piso", "Refrigerador 01", "Estante 02"]);
  });
  it("filtra por tipo, temperatura, sección autorizada, finalidad y ocupación de forma combinable", () => {
    expect(names(filterTree(tree, { ...NO_FILTERS, unitType: "freezer" }))).toEqual(["Laboratorio Central", "Segundo piso", "Congelador 03"]);
    expect(names(filterTree(tree, { ...NO_FILTERS, band: "cold" }))).toContain("Refrigerador 01");
    expect(names(filterTree(tree, { ...NO_FILTERS, band: "cold" }))).not.toContain("Bodega de plásticos");
    // Microbiología (3): no está autorizada en el refrigerador compartido, sí en las unidades de uso general.
    const mic = names(filterTree(tree, { ...NO_FILTERS, section: "3" }));
    expect(mic).toContain("Bodega de plásticos"); expect(mic).toContain("Congelador 03"); expect(mic).not.toContain("Refrigerador 01");
    // Biología Molecular (1): ve el refrigerador y el estante heredado, no el estante exclusivo de Inmunología.
    const bm = names(filterTree(tree, { ...NO_FILTERS, section: "1" }));
    expect(bm).toContain("Estante 02"); expect(bm).not.toContain("Estante 03");
    expect(names(filterTree(tree, { ...NO_FILTERS, purpose: "samples" }))).toEqual(["Laboratorio Central", "Segundo piso", "Congelador 03"]);
    expect(names(filterTree(tree, { ...NO_FILTERS, occupancy: "empty", unitType: "fridge" }))).toEqual(["Laboratorio Central", "Primer piso", "Refrigerador 01", "Estante 03"]);
  });
  it("clasifica la temperatura y describe el contenido", () => {
    const unit = (id: number) => flatten(tree).find((x) => x.node.type === "unit" && x.node.id === id)!.node;
    expect(temperatureBand(unit(10))).toBe("cold"); expect(temperatureBand(unit(12))).toBe("frozen"); expect(temperatureBand(unit(11))).toBe("ambient");
    expect(temperatureBand({ ...unit(12), temp_min: -86, temp_max: -70 })).toBe("ultra");
    expect(countsText({ stock: 1, racks: 2, samples: 0 })).toBe("1 existencia · 2 racks");
    expect(countsText({ stock: 0, racks: 0, samples: 0 })).toBe("Vacío");
  });
});

describe("pantalla «Ubicaciones y compartimentos»", () => {
  const contents = {
    path: { text: "Laboratorio Central → Primer piso → Refrigerador 01 → Estante 02" },
    rules: { usage_mode: "shared", usage_label: "Uso compartido", sections: [1, 2], kinds: ["reagents"], temperature: "2–8 °C", conditions: "", active: true, inactive_reason: "" },
    tabs: { reagents: true, samples: false },
    summary: { products: 1, lots: 1, racks: 0, samples: 0, compartments: 0, rack_capacity: 0, rack_occupied: 0, capacity: null },
    products: [{ product_id: 5, product: "EuroArray HPV", internal_code: "EA-HPV", unit: "kit", quantity: "4.000", lots: 1 }],
    lots: [{ balance_id: 9, product_id: 5, product: "EuroArray HPV", lot_id: 7, lot_number: "L1", expiry_date: "2027-06-30", quality_status: "approved", quantity: "4.000", unit: "kit", location_id: 101, location: "Refrigerador 01 / Estante 02", reserved_section: null }],
    racks: [], samples: [], compartments: [], history: [], relocations: [],
  };
  beforeEach(() => {
    auth.current = authValue();
    apiMock.current = mockApi({ "/organization/tree/": TREE, "/organization/options/": OPTIONS, "/organization/contents/": contents }).fn;
  });

  it("expande y contrae niveles, y muestra ruta completa, restricciones y pestañas de contenido", async () => {
    const user = userEvent.setup();
    renderApp(<Explorer />);
    // Primera visita: la infraestructura está abierta; los compartimentos, no.
    expect(await screen.findByText("Refrigerador 01")).toBeInTheDocument();
    expect(screen.queryByText("Estante 02")).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Expandir Refrigerador 01" }));
    expect(screen.getByText("Estante 02")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Contraer Refrigerador 01" }));
    expect(screen.queryByText("Estante 02")).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Expandir Refrigerador 01" }));
    await user.click(screen.getByTestId("tree-compartment:20"));
    expect(await screen.findByTestId("full-path")).toHaveTextContent("Laboratorio Central → Primer piso → Refrigerador 01 → Estante 02");
    expect(screen.getByText("Biología Molecular, Inmunología")).toBeInTheDocument();
    const tabs = await waitFor(() => { const t = screen.getAllByRole("tab").map((x) => x.textContent); expect(t).toContain("Lotes y existencias"); return t; });
    // Unidad solo para reactivos: no se muestran pestañas de racks ni de muestras.
    expect(tabs).toEqual(["Resumen", "Reactivos e insumos", "Lotes y existencias", "Compartimentos", "Historial"]);
    await user.click(screen.getByRole("tab", { name: "Reactivos e insumos" }));
    const row = screen.getByText("EuroArray HPV").closest("tr")!;
    expect(row).toHaveTextContent(/4\s*kit/);
  });

  it("la búsqueda despliega automáticamente las coincidencias", async () => {
    const user = userEvent.setup();
    renderApp(<Explorer />);
    await screen.findByText("Refrigerador 01");
    await user.type(screen.getByLabelText("Buscar ubicación"), "Estante 03");
    expect(screen.getByText("Estante 03")).toBeInTheDocument();
    expect(screen.queryByText("Bodega de plásticos")).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Quitar filtros" }));
    expect(screen.getByText("Bodega de plásticos")).toBeInTheDocument();
  });

  it("sin permisos de administración no ofrece crear, editar ni desactivar", async () => {
    auth.current = authValue(["organization.view", "inventory.view"]);
    const user = userEvent.setup();
    renderApp(<Explorer />, "/?sel=unit:10");
    expect(await screen.findByTestId("full-path")).toHaveTextContent("Refrigerador 01");
    await user.click(screen.getByTestId("tree-unit:10"));
    for (const name of [/Unidad de almacenamiento$/, "Editar", "Desactivar", /Ubicación interior/, /Infraestructura$/])
      expect(screen.queryByRole("button", { name })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Etiqueta/ })).toBeInTheDocument();
  });
});

describe("producto: modalidad de uso explícita", () => {
  const sections = [{ id: 1, name: "Biología Molecular" }, { id: 2, name: "Inmunología" }];
  it("lista vacía = «Todas las secciones»; una = exclusiva; varias = compartida", async () => {
    const user = userEvent.setup();
    const onChange = vi.fn();
    const { rerender } = renderApp(<SectionModePicker value={[]} onChange={onChange} sections={sections} />);
    expect(screen.getByRole("radio", { name: /Todas las secciones/ })).toBeChecked();
    await user.click(screen.getByRole("radio", { name: /Varias secciones/ }));
    expect(screen.getByRole("radio", { name: /Varias secciones/ })).toBeChecked();
    await user.click(screen.getByRole("radio", { name: /Todas las secciones/ }));
    expect(onChange).toHaveBeenLastCalledWith([]);
    rerender(<SectionModePicker value={[1]} onChange={onChange} sections={sections} />);
    expect(screen.getByText(/no se duplican existencias/)).toBeInTheDocument();
  });
  it("abre en la modalidad que corresponde a los datos guardados", () => {
    renderApp(<SectionModePicker value={[1]} onChange={() => {}} sections={sections} />);
    expect(screen.getByRole("radio", { name: /Una sección/ })).toBeChecked();
  });
});
