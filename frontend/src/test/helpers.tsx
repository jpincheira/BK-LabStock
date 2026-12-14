import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render } from "@testing-library/react";
import { ReactElement } from "react";
import { MemoryRouter } from "react-router-dom";
import { vi } from "vitest";

type Handler = (opts: { method: string; body?: any; params?: Record<string, any> }) => any;

/** API simulada: rutas exactas → respuesta o función. Registra cada llamada para poder verificar lo enviado. */
export function mockApi(routes: Record<string, any | Handler>) {
  const calls: { path: string; method: string; body?: any; params?: Record<string, any> }[] = [];
  const fn = vi.fn(async (path: string, opts: { method?: string; body?: any; params?: Record<string, any> } = {}) => {
    const method = opts.method ?? "GET";
    calls.push({ path, method, body: opts.body, params: opts.params });
    const hit = routes[`${method} ${path}`] ?? routes[path];
    if (hit === undefined) throw new Error(`Ruta no simulada: ${method} ${path}`);
    return typeof hit === "function" ? hit({ method, body: opts.body, params: opts.params }) : hit;
  });
  return { fn, calls };
}

export function renderApp(ui: ReactElement, route = "/") {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: 0, gcTime: 0 } } });
  return { client, ...render(<QueryClientProvider client={client}><MemoryRouter initialEntries={[route]}>{ui}</MemoryRouter></QueryClientProvider>) };
}

export const authValue = (perms: string[] | "all" = "all", extra: Record<string, any> = {}) => ({
  me: { id: 1, username: "usuario", email: "", first_name: "", last_name: "", is_superuser: perms === "all", permissions: perms === "all" ? [] : perms, default_section: 1, section_ids: null, roles: [] },
  info: { app_name: "BK-LabStock", lab_name: "Laboratorio", primary_color: "#3368c6", needs_setup: false, version: "0.0.0-prueba", theme: {} },
  can: (p: string) => perms === "all" || !p || p.split("|").some((alt) => alt.split("+").every((x) => (perms as string[]).includes(x))),
  refresh: async () => {},
  ...extra,
});

export const TREE = [
  { type: "node", id: 1, code: "LC", name: "Laboratorio Central", kind: "site", kind_label: "Sede", parent_id: null, is_active: true, occupied: true, total: { stock: 3, racks: 1, samples: 2 }, children: [
    { type: "node", id: 2, code: "P1", name: "Primer piso", kind: "floor", kind_label: "Piso", parent_id: 1, is_active: true, occupied: true, total: { stock: 3, racks: 0, samples: 0 }, children: [
      { type: "unit", id: 10, code: "REF-01", name: "Refrigerador 01", unit_type: "fridge", type_label: "Refrigerador", status: "operational", status_label: "Operativo", is_active: true, barcode: null, node_id: 2,
        purpose: "reagents", purpose_label: "Reactivos e insumos", location_id: 100, own: { stock: 0, racks: 0, samples: 0 }, total: { stock: 2, racks: 0, samples: 0 }, occupied: true,
        usage_mode: "shared", usage_label: "Uso compartido", sections: [1, 2], kinds: ["reagents"], temp_min: 2, temp_max: 8, temperature: "2–8 °C", active: true, children: [
          { type: "compartment", id: 20, code: "EST-02", name: "Estante 02", kind: "shelf", kind_label: "Estante", unit_id: 10, parent_id: null, is_active: true, barcode: null, capacity: null, capacity_unit: "", location_id: 101,
            own: { stock: 2, racks: 0, samples: 0 }, total: { stock: 2, racks: 0, samples: 0 }, occupied: true, usage_mode: "shared", usage_label: "Uso compartido", sections: [1, 2], kinds: ["reagents"], temp_min: 2, temp_max: 8, temperature: "2–8 °C", active: true, children: [] },
          { type: "compartment", id: 21, code: "EST-03", name: "Estante 03", kind: "shelf", kind_label: "Estante", unit_id: 10, parent_id: null, is_active: true, barcode: null, capacity: null, capacity_unit: "", location_id: 102,
            own: { stock: 0, racks: 0, samples: 0 }, total: { stock: 0, racks: 0, samples: 0 }, occupied: false, usage_mode: "exclusive", usage_label: "Uso exclusivo", sections: [2], kinds: ["reagents"], temp_min: 2, temp_max: 8, temperature: "2–8 °C", active: true, children: [] },
        ] },
      { type: "unit", id: 11, code: "BOD-PL", name: "Bodega de plásticos", unit_type: "warehouse", type_label: "Bodega", status: "operational", status_label: "Operativo", is_active: true, barcode: null, node_id: 2,
        purpose: "reagents", purpose_label: "Reactivos e insumos", location_id: 110, own: { stock: 1, racks: 0, samples: 0 }, total: { stock: 1, racks: 0, samples: 0 }, occupied: true,
        usage_mode: "general", usage_label: "Uso general", sections: null, kinds: ["reagents"], temp_min: null, temp_max: null, temperature: "", active: true, children: [] },
    ] },
    { type: "node", id: 3, code: "P2", name: "Segundo piso", kind: "floor", kind_label: "Piso", parent_id: 1, is_active: true, occupied: true, total: { stock: 0, racks: 1, samples: 2 }, children: [
      { type: "unit", id: 12, code: "CONG-03", name: "Congelador 03", unit_type: "freezer", type_label: "Congelador", status: "operational", status_label: "Operativo", is_active: true, barcode: null, node_id: 3,
        purpose: "samples", purpose_label: "Muestras biológicas", location_id: null, own: { stock: 0, racks: 1, samples: 2 }, total: { stock: 0, racks: 1, samples: 2 }, occupied: true,
        usage_mode: "general", usage_label: "Uso general", sections: null, kinds: ["samples"], temp_min: -25, temp_max: -15, temperature: "−20 °C", active: true, children: [] },
      { type: "unit", id: 13, code: "ARM-OLD", name: "Armario retirado", unit_type: "cabinet", type_label: "Armario", status: "operational", status_label: "Operativo", is_active: false, barcode: null, node_id: 3,
        purpose: "both", purpose_label: "Reactivos, insumos y muestras", location_id: null, own: { stock: 0, racks: 0, samples: 0 }, total: { stock: 0, racks: 0, samples: 0 }, occupied: false,
        usage_mode: "general", usage_label: "Uso general", sections: null, kinds: ["reagents", "samples"], temp_min: null, temp_max: null, temperature: "", active: false, children: [] },
    ] },
  ] },
];

export const OPTIONS = {
  node_kinds: [{ value: "site", label: "Sede" }, { value: "floor", label: "Piso" }],
  unit_types: [{ value: "fridge", label: "Refrigerador", ambient: false }, { value: "freezer", label: "Congelador", ambient: false }, { value: "warehouse", label: "Bodega", ambient: true }],
  unit_statuses: [{ value: "operational", label: "Operativo" }], compartment_kinds: [{ value: "shelf", label: "Estante" }],
  usage_modes: [{ value: "general", label: "Uso general" }, { value: "shared", label: "Uso compartido" }, { value: "exclusive", label: "Uso exclusivo" }],
  purposes: [{ value: "reagents", label: "Reactivos e insumos" }, { value: "samples", label: "Muestras biológicas" }, { value: "both", label: "Reactivos, insumos y muestras" }],
  temperature_policy: "warn", sections: [{ id: 1, code: "BM", name: "Biología Molecular" }, { id: 2, code: "INM", name: "Inmunología" }, { id: 3, code: "MIC", name: "Microbiología" }],
  help: { section: "Sección: quién usa.", infrastructure: "Infraestructura: dónde está instalada.", unit: "Unidad de almacenamiento: se registra una sola vez.", compartment: "Compartimento: hereda y solo restringe." },
};

export const ABOUT = {
  software: "BK-LabStock", subtitle: "Laboratory Inventory & Sample Management", tagline: "Sistema integral de gestión de laboratorios",
  description: "BK-LabStock es un sistema integral diseñado para optimizar la gestión de reactivos, insumos y muestras biológicas.",
  version: "9.8.7", app_name: "BK-LabStock", customized_name: false,
  author: { role: "Conceptualización, diseño y dirección del proyecto", name: "TM. Jorge Pincheira Torres", country: "Chile" },
  ai: [{ name: "ChatGPT", by: "OpenAI" }, { name: "Claude", by: "Anthropic" }], copyright: { holder: "Jorge Pincheira Torres", since: 2026 },
  footer: ["Diseñado en Chile 🇨🇱", "Desarrollado por profesionales de laboratorio, para laboratorios."],
  links: { repository: "https://github.com/jpincheira/BK-LabStock", releases: "https://github.com/jpincheira/BK-LabStock/releases", issues: "https://github.com/jpincheira/BK-LabStock/issues", documentation: "https://github.com/jpincheira/BK-LabStock#readme" },
  technical: { software: "BK-LabStock", version: "9.8.7", backend_version: "9.8.7", commit: "abc1234" },
};
