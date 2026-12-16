import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { useState } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { AboutEntry, aiIcon, FRONTEND_VERSION } from "../components/About";
import SidebarNav from "../components/SidebarNav";
import { NAV } from "../nav";
import { ABOUT, authValue, mockApi, renderApp } from "./helpers";

const apiMock = vi.hoisted(() => ({ current: null as any }));
const auth = vi.hoisted(() => ({ current: null as any }));
vi.mock("../api", async (orig) => ({ ...(await orig<any>()), api: (...a: any[]) => apiMock.current(...a) }));
vi.mock("../auth", () => ({ useAuth: () => auth.current }));

let api: ReturnType<typeof mockApi>;
let onScan: ReturnType<typeof vi.fn>;

/** Pantalla de origen de ejemplo: barra lateral `sticky` con el acceso y un formulario con campo de escaneo. */
function Screen({ sidebarOpen = true }: { sidebarOpen?: boolean }) {
  const [code, setCode] = useState("");
  return (
    <div>
      <aside className="sticky top-0"><AboutEntry open={sidebarOpen} navy={false} /></aside>
      <main>
        <input aria-label="Código" value={code} onChange={(e) => setCode(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter") onScan(code); }} />
        <select aria-label="Sección" defaultValue="b"><option value="a">A</option><option value="b">B</option></select>
        <button type="button">Registrar</button>
      </main>
    </div>
  );
}

const open = async (about: any = ABOUT, ui = <Screen />) => {
  api = mockApi({ "/about/": about });
  apiMock.current = api.fn;
  const user = userEvent.setup();
  const view = renderApp(ui);
  await user.click(await screen.findByRole("button", { name: "Acerca de" }));
  const dialog = await screen.findByRole("dialog", { name: "Acerca de" });
  await within(dialog).findByTestId("about-version");
  return { user, dialog, panel: within(dialog).getByTestId("about-panel"), view };
};

describe("«Acerca de»", () => {
  beforeEach(() => { auth.current = authValue(["inventory.view"]); onScan = vi.fn(); }); // usuario sin permisos administrativos
  afterEach(() => { vi.useRealTimers(); });

  it("la barra lateral muestra la versión instalada que informa el servidor y abre la ventana", async () => {
    const { user } = await open();
    expect(screen.getByTestId("about-version")).toHaveTextContent(/^Versión 9\.8\.7$/);
    await user.keyboard("{Escape}");
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    const discreet = screen.getByTestId("sidebar-version");
    expect(discreet).toHaveTextContent("BK-LabStock · v9.8.7");
    await user.click(discreet);
    expect(await screen.findByRole("dialog", { name: "Acerca de" })).toBeInTheDocument();
  });

  it("muestra exclusivamente identificación, versión, autoría, IA, repositorio y pie", async () => {
    const { panel } = await open();
    for (const text of ["Acerca de", "BK-LabStock", "Gestión de inventario y muestras", "Versión 9.8.7", "Conceptualización y dirección del proyecto por",
      "TM. Jorge Pincheira Torres", "Desarrollo asistido por IA", "ChatGPT", "Claude", "Repositorio en GitHub", "github.com/jpincheira/BK-LabStock", "Chile"])
      expect(within(panel).getByText(text)).toBeInTheDocument();
    expect(within(panel).getByText(`© ${new Date().getFullYear() > 2026 ? `2026–${new Date().getFullYear()}` : "2026"} Jorge Pincheira Torres`)).toBeInTheDocument();
    expect(within(panel).getByRole("img", { name: "Bandera de Chile" })).toBeInTheDocument();
    // El número de versión no se repite y no quedan elementos del diseño anterior.
    expect(panel.textContent!.match(/9\.8\.7/g)).toHaveLength(1);
    expect(panel.textContent).not.toMatch(/Buscar actualizaciones|Información técnica|Copiar|Versiones publicadas|Reportar un problema|Documentación|Sistema integral|OpenAI|Anthropic|abc1234/);
    expect(within(panel).getAllByRole("button")).toHaveLength(1); // solo el cierre
    expect(within(panel).getAllByRole("link")).toHaveLength(1); // solo el repositorio
    expect(panel.querySelector("[class*='gradient']")).toBeNull();
    expect(panel.className).toContain("max-w-[460px]");
  });

  it("no consulta actualizaciones: la única llamada es GET /about/", async () => {
    await open();
    expect(api.calls.map((c) => `${c.method} ${c.path}`)).toEqual(["GET /about/"]);
  });

  it("el repositorio es una sola fila-enlace que se abre en una pestaña nueva de forma segura", async () => {
    const { panel } = await open();
    const repo = within(panel).getByRole("link", { name: /Repositorio en GitHub/ });
    expect(repo).toHaveAttribute("href", "https://github.com/jpincheira/BK-LabStock");
    expect(repo).toHaveAttribute("target", "_blank");
    expect(repo.getAttribute("rel")).toContain("noopener");
    expect(repo.getAttribute("rel")).toContain("noreferrer");
  });

  it("no depende de recursos externos: el logotipo y los iconos son locales", async () => {
    const { panel } = await open();
    for (const img of panel.querySelectorAll("img")) expect(img.getAttribute("src")).toMatch(/^(\/|data:)/);
    expect(panel.innerHTML).not.toMatch(/(src|href)="https?:\/\/(?!github\.com\/jpincheira\/BK-LabStock")/);
  });

  it("los iconos de IA solo aparecen si existe un SVG local autorizado; si no, se muestran los nombres", () => {
    expect(aiIcon("ChatGPT", {})).toBeUndefined();
    expect(aiIcon("ChatGPT", { chatgpt: "<svg/>" })).toBe("<svg/>");
    expect(aiIcon("Claude", { chatgpt: "<svg/>" })).toBeUndefined();
  });

  it("conserva la identificación de BK-LabStock y los créditos con un nombre institucional propio", async () => {
    auth.current = authValue(["inventory.view"], { info: { ...authValue().info, app_name: "Inventario Hospital Regional" } }); // el logotipo institucional se comprueba en e2e/about.mjs
    const { panel } = await open({ ...ABOUT, app_name: "Inventario Hospital Regional", customized_name: true });
    expect(within(panel).getByText("BK-LabStock")).toBeInTheDocument();
    expect(within(panel).getByText("TM. Jorge Pincheira Torres")).toBeInTheDocument();
    expect(within(panel).getByText("ChatGPT")).toBeInTheDocument();
    expect(within(panel).getByText("Versión 9.8.7")).toBeInTheDocument();
  });

  it("se dibuja en un portal de <body>, fuera de la barra lateral y de su contexto de apilamiento", async () => {
    const { dialog, panel, view } = await open();
    expect(dialog.parentElement).toBe(document.body);
    expect(view.container.contains(dialog)).toBe(false);
    expect(document.querySelector("aside")!.contains(dialog)).toBe(false);
    expect(dialog).toHaveAttribute("aria-modal", "true");
    expect(dialog).toHaveAttribute("aria-labelledby", "about-title");
    expect(dialog).toHaveClass("modal-layer");
    expect(panel).toHaveClass("modal-panel");
  });

  it("deja inerte la pantalla de fondo, bloquea el desplazamiento y lo restaura todo al cerrar", async () => {
    const { user, view } = await open();
    expect(view.container.inert).toBe(true);
    expect(document.body.style.overflow).toBe("hidden");
    await user.click(screen.getByRole("button", { name: "Cerrar" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(view.container.inert).toBe(false);
    expect(document.body.style.overflow).toBe("");
    expect(screen.getByRole("button", { name: "Acerca de" })).toHaveFocus(); // el foco vuelve a quien abrió la ventana
  });

  it("se cierra con Escape y con un clic en el fondo, no con un clic dentro de la ventana", async () => {
    const { user, dialog, panel } = await open();
    fireEvent.mouseDown(panel);
    fireEvent.mouseDown(within(panel).getByText("TM. Jorge Pincheira Torres"));
    expect(screen.getByRole("dialog")).toBeInTheDocument();
    fireEvent.mouseDown(dialog);
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    await user.click(screen.getByRole("button", { name: "Acerca de" }));
    await screen.findByRole("dialog");
    await user.keyboard("{Escape}");
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
  });

  it("mantiene el foco dentro de la ventana con Tab y Shift+Tab", async () => {
    const { user, panel } = await open();
    const close = within(panel).getByRole("button", { name: "Cerrar" });
    const repo = within(panel).getByRole("link", { name: /Repositorio en GitHub/ });
    expect(panel).toHaveFocus();
    await user.tab(); expect(close).toHaveFocus();
    await user.tab(); expect(repo).toHaveFocus();
    await user.tab(); expect(close).toHaveFocus(); // da la vuelta: no sale hacia la pantalla de fondo
    await user.tab({ shift: true }); expect(repo).toHaveFocus();
    await user.tab({ shift: true }); expect(close).toHaveFocus();
  });

  it("una lectura de código de barras con la ventana abierta no llega a la pantalla de fondo ni cierra la ventana", async () => {
    const globalShortcut = vi.fn();
    window.addEventListener("keydown", globalShortcut);
    const { user, panel } = await open();
    await user.keyboard("7801234567890{Enter}");
    expect(onScan).not.toHaveBeenCalled();
    expect(globalShortcut).not.toHaveBeenCalled(); // tampoco llega a atajos globales
    expect(screen.getByLabelText("Código")).toHaveValue("");
    expect(screen.getByRole("dialog")).toBeInTheDocument();
    expect(panel).toHaveFocus();
    // Si algo devuelve el foco al campo de escaneo (como hacen las pantallas de lectura), la ventana lo recupera.
    screen.getByLabelText("Código").focus();
    expect(panel.contains(document.activeElement)).toBe(true);
    window.removeEventListener("keydown", globalShortcut);
  });

  it("conserva los datos del formulario de fondo al abrir y cerrar", async () => {
    api = mockApi({ "/about/": ABOUT });
    apiMock.current = api.fn;
    const user = userEvent.setup();
    renderApp(<Screen />);
    await user.type(screen.getByLabelText("Código"), "BORRADOR-1");
    await user.selectOptions(screen.getByLabelText("Sección"), "a");
    await user.click(await screen.findByRole("button", { name: "Acerca de" }));
    await screen.findByRole("dialog");
    await user.keyboard("{Escape}");
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(screen.getByLabelText("Código")).toHaveValue("BORRADOR-1");
    expect(screen.getByLabelText("Sección")).toHaveValue("a");
    expect(onScan).not.toHaveBeenCalled();
  });

  it("con el menú lateral contraído el acceso sigue disponible, sin la versión", async () => {
    await open(ABOUT, <Screen sidebarOpen={false} />);
    expect(screen.queryByTestId("sidebar-version")).not.toBeInTheDocument();
    expect(screen.getByTestId("about-version")).toHaveTextContent("Versión 9.8.7");
  });

  it("si el servidor no responde, la ventana se abre igual e informa el problema", async () => {
    api = mockApi({ "/about/": () => { throw new Error("Failed to fetch"); } });
    apiMock.current = api.fn;
    const user = userEvent.setup();
    renderApp(<Screen />);
    await user.click(await screen.findByRole("button", { name: "Acerca de" }));
    expect(await screen.findByText("No fue posible cargar la información de la versión.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Cerrar" })).toBeInTheDocument();
  });
});

describe("1.9.0 — ubicación en el menú", () => {
  beforeEach(() => { auth.current = authValue(["inventory.view"]); onScan = vi.fn(); localStorage.clear(); });

  const groups = NAV.map((g) => ({ key: g.group, group: g.group, icon: g.icon, items: g.items.filter((i) => !i.perm).map((i) => ({ ...i, _pos: 0 })) })).filter((g) => g.items.length);

  it("«Acerca de» es el último elemento del menú, justo después de «Ayuda», y abre la misma ventana modal", async () => {
    api = mockApi({ "/about/": ABOUT });
    apiMock.current = api.fn;
    const user = userEvent.setup();
    renderApp(<aside><SidebarNav groups={groups} open navy={false} /></aside>);
    const nav = screen.getByTestId("sidebar-nav");
    const entries = [...nav.querySelectorAll("a, button[title='Acerca de']")].map((e) => e.textContent);
    expect(entries.slice(-2)).toEqual(["Ayuda", "Acerca de"]);
    await user.click(screen.getByRole("button", { name: "Acerca de" }));
    const dialog = await screen.findByRole("dialog", { name: "Acerca de" });
    expect(dialog).toHaveAttribute("aria-modal", "true");
    expect(within(dialog).getByText("TM. Jorge Pincheira Torres")).toBeInTheDocument();
  });

  it("en el menú compacto conserva el icono y el acceso, sin la versión", async () => {
    api = mockApi({ "/about/": ABOUT });
    apiMock.current = api.fn;
    renderApp(<aside><SidebarNav groups={groups} open={false} navy /></aside>);
    const about = screen.getByRole("button", { name: "Acerca de" });
    expect(about.querySelector("svg")).not.toBeNull();
    expect(about.className).toContain("nav-link");
    expect(screen.queryByTestId("sidebar-version")).toBeNull();
  });
});

describe("versión: una sola fuente", () => {
  const root = join(__dirname, "..", "..", "..");
  const backend = /^APP_VERSION\s*=\s*"([^"]+)"/m.exec(readFileSync(join(root, "backend", "config", "settings.py"), "utf-8"))![1];
  it("el frontend compilado lleva la misma versión que el backend", () => {
    expect(FRONTEND_VERSION).toBe(backend);
    expect(JSON.parse(readFileSync(join(root, "frontend", "package.json"), "utf-8")).version).toBe(backend);
  });
  it("ningún archivo fuente del frontend lleva el número de versión escrito como valor", () => {
    // Los comentarios pueden mencionar en qué versión se introdujo algo; lo que no debe existir es el valor en código.
    const literal = new RegExp(`["'\`>]\\s*v?${backend.replace(/\./g, "\\.")}\\s*["'\`<]`);
    const walk = (dir: string): string[] => readdirSync(dir).flatMap((f) => { const p = join(dir, f); return statSync(p).isDirectory() ? (f === "test" ? [] : walk(p)) : /\.(tsx?|css)$/.test(f) ? [p] : []; });
    const offenders = walk(join(root, "frontend", "src")).filter((p) => literal.test(readFileSync(p, "utf-8")));
    expect(offenders).toEqual([]);
  });
});
