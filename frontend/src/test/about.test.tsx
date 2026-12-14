import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { AboutEntry, FRONTEND_VERSION, technicalRows, technicalText } from "../components/About";
import { ABOUT, authValue, mockApi, renderApp } from "./helpers";

const apiMock = vi.hoisted(() => ({ current: null as any }));
const auth = vi.hoisted(() => ({ current: null as any }));
vi.mock("../api", async (orig) => ({ ...(await orig<any>()), api: (...a: any[]) => apiMock.current(...a) }));
vi.mock("../auth", () => ({ useAuth: () => auth.current }));

let api: ReturnType<typeof mockApi>;
const open = async (about: any = ABOUT, update: any = { status: "up_to_date", installed: "9.8.7", latest: "9.8.7" }) => {
  api = mockApi({ "/about/": about, "POST /about/check-updates/": typeof update === "function" ? update : () => update });
  apiMock.current = api.fn;
  const user = userEvent.setup();
  renderApp(<AboutEntry open navy={false} />);
  await user.click(await screen.findByRole("button", { name: "Acerca de" }));
  await screen.findByRole("dialog");
  return user;
};

describe("«Acerca de»", () => {
  beforeEach(() => { auth.current = authValue(["inventory.view"]); }); // usuario sin permisos administrativos

  it("la barra lateral muestra la versión instalada que informa el servidor y abre la ventana", async () => {
    const user = await open();
    expect(screen.getByTestId("about-version")).toHaveTextContent("Versión 9.8.7");
    await user.keyboard("{Escape}");
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    const discreet = screen.getByTestId("sidebar-version");
    expect(discreet).toHaveTextContent("BK-LabStock · v9.8.7");
    await user.click(discreet);
    expect(await screen.findByRole("dialog")).toBeInTheDocument();
  });

  it("muestra identidad, descripción, autoría, colaboración de IA y pie", async () => {
    await open();
    expect(screen.getByRole("heading", { name: "BK-LabStock" })).toBeInTheDocument();
    for (const text of ["Laboratory Inventory & Sample Management", "Sistema integral de gestión de laboratorios", "Conceptualización, diseño y dirección del proyecto",
      "TM. Jorge Pincheira Torres", "Chile", "Desarrollo asistido por inteligencia artificial", "Diseñado en Chile 🇨🇱", "Desarrollado por profesionales de laboratorio, para laboratorios."])
      expect(screen.getByText(text)).toBeInTheDocument();
    expect(screen.getByText("ChatGPT").parentElement).toHaveTextContent("ChatGPT — OpenAI");
    expect(screen.getByText("Claude").parentElement).toHaveTextContent("Claude — Anthropic");
    expect(screen.getByText(/© 2026.*Jorge Pincheira Torres/)).toBeInTheDocument();
  });

  it("los enlaces son correctos y se abren en una pestaña nueva de forma segura; sin archivo de licencia no hay enlace", async () => {
    await open();
    const repo = screen.getByRole("link", { name: /Repositorio oficial/ });
    expect(repo).toHaveAttribute("href", "https://github.com/jpincheira/BK-LabStock");
    for (const [name, href] of [[/Versiones publicadas/, ABOUT.links.releases], [/Reportar un problema/, ABOUT.links.issues], [/Documentación/, ABOUT.links.documentation]] as const)
      expect(screen.getByRole("link", { name })).toHaveAttribute("href", href);
    for (const link of screen.getAllByRole("link")) {
      expect(link).toHaveAttribute("target", "_blank");
      expect(link.getAttribute("rel")).toContain("noopener");
    }
    expect(screen.queryByRole("link", { name: /Licencia/ })).not.toBeInTheDocument();
  });

  it("muestra el enlace de licencia solo si el servidor informa un archivo real", async () => {
    await open({ ...ABOUT, links: { ...ABOUT.links, license: "https://github.com/jpincheira/BK-LabStock/blob/main/LICENSE" } });
    expect(screen.getByRole("link", { name: /Licencia/ })).toHaveAttribute("href", expect.stringContaining("/blob/main/LICENSE"));
  });

  it("conserva los créditos aunque la institución personalice el nombre", async () => {
    await open({ ...ABOUT, app_name: "Inventario Hospital Regional", customized_name: true });
    expect(screen.getByRole("heading", { name: "BK-LabStock" })).toBeInTheDocument();
    expect(screen.getByText("TM. Jorge Pincheira Torres")).toBeInTheDocument();
    expect(screen.getByText(/Instalado como «Inventario Hospital Regional»/)).toBeInTheDocument();
  });

  it("la información técnica es desplegable, omite lo desconocido y se copia al portapapeles", async () => {
    const user = await open();
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, "clipboard", { value: { writeText }, configurable: true });
    const toggle = screen.getByRole("button", { name: "Información técnica" });
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    expect(screen.queryByText("Commit")).not.toBeInTheDocument();
    await user.click(toggle);
    expect(screen.getByText("Commit").nextSibling).toHaveTextContent("abc1234");
    expect(screen.getByText("Versión frontend").nextSibling).toHaveTextContent(FRONTEND_VERSION!);
    expect(screen.queryByText("Fecha de compilación")).not.toBeInTheDocument(); // dato no disponible: se omite
    await user.click(screen.getByRole("button", { name: "Copiar información técnica" }));
    expect(await screen.findByText("Copiada al portapapeles.")).toBeInTheDocument();
    const copied = writeText.mock.calls[0][0] as string;
    expect(copied).toContain("Versión: 9.8.7"); expect(copied).toContain("Commit: abc1234");
    expect(copied).not.toMatch(/password|token|secret|contraseña|localhost|\d+\.\d+\.\d+\.\d+/i);
  });

  it("solo incluye en la información técnica las claves de versión y compilación", () => {
    const rows = technicalRows({ ...ABOUT, technical: { ...ABOUT.technical, database_url: "postgres://u:p@10.0.0.5/db", secret_key: "x" } } as any, "9.8.7");
    expect(rows.map(([k]) => k)).toEqual(["Software", "Versión", "Versión backend", "Versión frontend", "Commit"]);
    expect(technicalText(rows)).not.toContain("postgres");
  });

  it.each([
    [{ status: "up_to_date", installed: "9.8.7", latest: "9.8.7" }, "Está utilizando la última versión."],
    [{ status: "update_available", installed: "9.8.7", latest: "10.0.0", url: "https://github.com/jpincheira/BK-LabStock/releases/tag/v10.0.0" }, "Hay una nueva versión disponible: 10.0.0."],
    [{ status: "unavailable", installed: "9.8.7" }, "No fue posible comprobar actualizaciones."],
  ])("«Buscar actualizaciones» es manual y muestra el estado %#", async (update, text) => {
    const user = await open(ABOUT, update);
    expect(api.calls.some((c) => c.path === "/about/check-updates/")).toBe(false); // nada se consulta al abrir
    await user.click(screen.getByRole("button", { name: "Buscar actualizaciones" }));
    expect(await screen.findByText(text, { exact: false })).toBeInTheDocument();
    const call = api.calls.find((c) => c.path === "/about/check-updates/")!;
    expect(call.method).toBe("POST"); expect(call.body).toBeUndefined(); // no se envía ningún dato
    if (update.status === "update_available") expect(screen.getByRole("link", { name: /Ver la versión/ })).toHaveAttribute("href", update.url);
  });

  it("sin conexión informa que no fue posible comprobar y la ventana sigue funcionando", async () => {
    const user = await open(ABOUT, () => { throw new Error("Failed to fetch"); });
    await user.click(screen.getByRole("button", { name: "Buscar actualizaciones" }));
    expect(await screen.findByText("No fue posible comprobar actualizaciones.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Buscar actualizaciones" })).toBeEnabled();
  });

  it("se cierra con el botón y admite navegación por teclado", async () => {
    const user = await open();
    expect(screen.getByRole("button", { name: "Cerrar" })).toHaveFocus();
    await user.tab();
    expect(screen.getByRole("link", { name: /Repositorio oficial/ })).toHaveFocus();
    await user.click(screen.getByRole("button", { name: "Cerrar" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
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
