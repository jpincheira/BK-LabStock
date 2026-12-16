import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useNavigate } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import Layout from "../components/Layout";
import { GROUPS_KEY } from "../components/SidebarNav";
import { NAV } from "../nav";
import { ABOUT, authValue, mockApi, renderApp } from "./helpers";

// 1.9.0 — menú lateral con grupos plegables y «Acerca de» dentro del flujo del menú, después de «Ayuda».
const apiMock = vi.hoisted(() => ({ current: null as any }));
const auth = vi.hoisted(() => ({ current: null as any }));
const perso = vi.hoisted(() => ({ current: {} as any }));
vi.mock("../api", async (orig) => ({ ...(await orig<any>()), api: (...a: any[]) => apiMock.current(...a) }));
vi.mock("../auth", () => ({ useAuth: () => auth.current }));
vi.mock("../custom", async (orig) => ({ ...(await orig<any>()), usePersonalization: () => perso.current }));

function Go() {
  const nav = useNavigate();
  return <div>{["/", "/muestras/racks", "/usuarios", "/ayuda"].map((p) => <button key={p} type="button" onClick={() => nav(p)}>ir {p}</button>)}</div>;
}

const groupEl = (key: string) => document.querySelector(`[data-group="${key}"]`) as HTMLElement;
const header = (key: string) => within(groupEl(key)).getAllByRole("button")[0];
const expanded = (key: string) => groupEl(key).dataset.expanded === "1";
const stored = () => JSON.parse(localStorage.getItem(GROUPS_KEY) || "{}");

const mount = (route = "/") => {
  apiMock.current = mockApi({
    "/about/": ABOUT, "/samples/status/": { enabled: true }, "/custom-modules/": [], "/notifications/unread-count/": { count: 0 }, "/notifications/": [],
    "/purchase-requests/counters/": { to_approve: 0, purchasing: 0, corrections: 0 },
  }).fn;
  return renderApp(<Layout><Go /></Layout>, route);
};

beforeEach(() => { localStorage.clear(); auth.current = authValue("all"); perso.current = {}; });

describe("menú lateral plegable", () => {
  it("cada grupo tiene nombre, icono e indicador, y se expande o contrae de forma independiente", async () => {
    mount();
    const keys = [...document.querySelectorAll('[data-testid="nav-group"]')].map((e) => (e as HTMLElement).dataset.group);
    expect(keys).toEqual(NAV.map((g) => g.group)); // nombres y orden sin cambios
    expect(header("Análisis")).toHaveAttribute("aria-expanded", "true"); // sin preferencia: todo expandido, como antes
    expect(header("Análisis").querySelectorAll("svg").length).toBe(2); // icono del grupo + indicador
    await userEvent.click(header("Análisis"));
    expect(expanded("Análisis")).toBe(false);
    expect(screen.queryByRole("link", { name: "Estadísticas" })).toBeNull();
    expect(expanded("Catálogo")).toBe(true); // independiente
    await userEvent.click(header("Catálogo"));
    await userEvent.click(header("Análisis"));
    expect([expanded("Análisis"), expanded("Catálogo")]).toEqual([true, false]);
    expect(stored()).toMatchObject({ "Análisis": true, "Catálogo": false });
  });

  it("23. la preferencia se conserva al cambiar de página, recargar y contraer el menú horizontalmente", async () => {
    const view = mount();
    await userEvent.click(header("Administración"));
    await userEvent.click(header("Abastecimiento"));
    await userEvent.click(screen.getByRole("button", { name: "ir /ayuda" }));
    expect([expanded("Administración"), expanded("Abastecimiento")]).toEqual([false, false]);
    // Contracción horizontal: preferencia independiente, los grupos no cambian.
    await userEvent.click(screen.getByRole("button", { name: "Contraer o expandir el menú" }));
    expect(localStorage.getItem("labstock:sidebar")).toBe("closed");
    expect([expanded("Administración"), expanded("Abastecimiento")]).toEqual([false, false]);
    await userEvent.click(screen.getByRole("button", { name: "Contraer o expandir el menú" }));
    expect(localStorage.getItem("labstock:sidebar")).toBe("open");
    expect(stored()).toEqual({ "Administración": false, "Abastecimiento": false });
    // Recargar o volver a abrir la aplicación.
    view.unmount();
    mount();
    expect([expanded("Administración"), expanded("Abastecimiento"), expanded("Operación")]).toEqual([false, false, true]);
  });

  it("el grupo de la página activa se expande solo al navegar hacia ella", async () => {
    localStorage.setItem(GROUPS_KEY, JSON.stringify({ "Almacenamiento de muestras": false, "Administración": false }));
    mount();
    expect(expanded("Almacenamiento de muestras")).toBe(false);
    expect(header("Almacenamiento de muestras").querySelector(".rounded-full")).toBeNull(); // sin indicador: no es la página activa
    await userEvent.click(screen.getByRole("button", { name: "ir /muestras/racks" }));
    await waitFor(() => expect(expanded("Almacenamiento de muestras")).toBe(true));
    expect(screen.getByRole("link", { name: "Racks" })).toHaveAttribute("aria-current", "page");
    expect(stored()["Almacenamiento de muestras"]).toBe(true);
    expect(expanded("Administración")).toBe(false);
  });

  it("abre expandido el grupo de la página con la que se inicia la aplicación", async () => {
    localStorage.setItem(GROUPS_KEY, JSON.stringify({ "Administración": false }));
    mount("/usuarios");
    await waitFor(() => expect(expanded("Administración")).toBe(true));
  });

  it("«Contraer todo» contrae todos los grupos con una sola acción discreta", async () => {
    mount("/ayuda");
    await userEvent.click(screen.getByTestId("nav-collapse-all"));
    expect(NAV.every((g) => !expanded(g.group))).toBe(true);
    expect(screen.getByTestId("nav-collapse-all")).toBeDisabled();
    expect(Object.values(stored()).every((v) => v === false)).toBe(true);
  });

  it("24. modo compacto: iconos con tooltip, grupos accesibles y sin textos superpuestos", async () => {
    localStorage.setItem("labstock:sidebar", "closed");
    localStorage.setItem(GROUPS_KEY, JSON.stringify({ "Análisis": false }));
    mount();
    expect(document.querySelector("aside")!.className).toContain("w-14");
    const link = screen.getByRole("link", { name: "Inventario" });
    expect(link).toHaveAttribute("title", "Inventario");
    expect(link.querySelector(".truncate")).toBeNull(); // solo el icono (el nombre queda para lectores de pantalla)
    expect(header("Análisis")).toHaveAttribute("title", "Análisis (expandir)");
    expect(screen.queryByRole("link", { name: "Estadísticas" })).toBeNull();
    await userEvent.click(header("Análisis")); // el submenú se abre desde el icono del grupo
    expect(screen.getByRole("link", { name: "Estadísticas" })).toHaveAttribute("title", "Estadísticas");
    await userEvent.click(screen.getByRole("link", { name: "Estadísticas" }));
    expect(screen.getByRole("link", { name: "Estadísticas" })).toHaveAttribute("aria-current", "page");
  });

  it("26. conserva permisos y personalización: rutas, nombres y módulos ocultos no cambian", async () => {
    auth.current = authValue(["inventory.view", "samples.view"]);
    perso.current = { modules: { "/inventario": { label: "Existencias" }, "/lotes": { enabled: false } } };
    mount();
    expect(screen.getByRole("link", { name: "Existencias" })).toHaveAttribute("href", "/inventario");
    expect(screen.queryByRole("link", { name: "Lotes y vencimientos" })).toBeNull();
    expect(screen.queryByRole("link", { name: "Usuarios y permisos" })).toBeNull();
    expect(groupEl("Administración")).toBeNull(); // un grupo sin módulos autorizados no aparece
    expect(screen.getByRole("link", { name: "Panel de muestras" })).toHaveAttribute("href", "/muestras");
  });
});

describe("«Acerca de» en el menú", () => {
  it("25. está en el flujo del menú, inmediatamente después de «Ayuda», sin pie fijo, y abre la ventana", async () => {
    mount();
    const nav = screen.getByTestId("sidebar-nav");
    const about = screen.getByRole("button", { name: "Acerca de" });
    expect(nav.contains(about)).toBe(true); // se desplaza con las demás opciones
    const help = screen.getByRole("link", { name: "Ayuda" });
    const items = [...nav.querySelectorAll("a, [data-testid='about-entry'] button[title]")];
    expect(items.indexOf(about)).toBe(items.indexOf(help) + 1); // justo después de «Ayuda»
    expect(items.at(-1)).toBe(about); // último elemento de navegación
    const aside = document.querySelector("aside")!;
    expect([...aside.children].map((c) => c.tagName)).toEqual(["DIV", "NAV"]); // encabezado + menú: sin contenedor inferior propio
    expect(aside.querySelector(".border-t")).toBeNull();
    await waitFor(() => expect(screen.getByTestId("sidebar-version")).toHaveTextContent("BK-LabStock · v9.8.7"));
    await userEvent.click(about);
    expect(await screen.findByRole("dialog", { name: "Acerca de" })).toBeInTheDocument();
    fireEvent.keyDown(document, { key: "Escape" });
  });

  it("es accesible desde el menú compacto, sin la versión", async () => {
    localStorage.setItem("labstock:sidebar", "closed");
    mount();
    const about = screen.getByRole("button", { name: "Acerca de" });
    expect(about).toHaveAttribute("title", "Acerca de");
    expect(screen.queryByTestId("sidebar-version")).toBeNull();
    await userEvent.click(about);
    expect(await screen.findByRole("dialog", { name: "Acerca de" })).toBeInTheDocument();
  });
});
