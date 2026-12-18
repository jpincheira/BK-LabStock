import { fireEvent, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { Boxes } from "lucide-react";
import { authValue, renderApp } from "./helpers";
import { QuickFind } from "../pages/Operations";

vi.mock("../auth", () => ({ useAuth: () => authValue(["inventory.view"]) }));

describe("Búsqueda y accesos rápidos", () => {
  it("Ctrl K considera tildes, permisos y favoritos del usuario", () => {
    localStorage.clear();
    renderApp(<QuickFind groups={[{ key: "Op", group: "Op", items: [
      { to: "/inventario", label: "Inventario físico", icon: Boxes, perm: "inventory.view", _pos: 1 }
    ] }]} />);
    fireEvent.keyDown(document, { key: "k", ctrlKey: true });
    const box = screen.getByLabelText("Nombre de módulo o código");
    fireEvent.change(box, { target: { value: "fisico" } });
    expect(screen.getByText("Inventario físico")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Favorito Inventario/ }));
    expect(localStorage.getItem("labstock:favorites:1")).toBe('["/inventario"]');
    fireEvent.change(box, { target: { value: "0007" } });
    expect(screen.queryByText(/código LIS/)).toBeNull();
    expect(screen.getByText(/Producto, código o lote/)).toHaveAttribute("href", "/inventario?search=0007");
  });
});
