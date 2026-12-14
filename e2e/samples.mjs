// Prueba de extremo a extremo del módulo «Almacenamiento de muestras» en un navegador real.
// Uso: BASE_URL=http://127.0.0.1:5183 SEED_CMD="… seed_demo" node e2e/samples.mjs  (base de datos vacía)
// Recorre: configuración, unidades de almacenamiento y ubicaciones, diseñador, creación de rack, almacenamiento por escaneo
// (incluidos duplicados y lecturas inválidas), búsqueda y «Ver ubicación», búsqueda múltiple, retiro y
// devolución, traslado, conservación, panel y modo oscuro. Guarda capturas en e2e/screenshots/muestras-*.png.
import { execSync } from "node:child_process";
import { mkdirSync } from "node:fs";
import { createRequire } from "node:module";

const { chromium } = createRequire(import.meta.url)("playwright");
const BASE = process.env.BASE_URL || "http://127.0.0.1:5173";
const SEED = process.env.SEED_CMD;
const SHOTS = process.env.SHOTS_DIR || "e2e/screenshots";
const PASSWORD = "Prueba-E2E-" + Math.random().toString(36).slice(2, 10);
mkdirSync(SHOTS, { recursive: true });

let failed = 0;
const check = (name, ok, extra = "") => { console.log(`${ok ? "PASS" : "FAIL"}  ${name}${extra ? "  — " + extra : ""}`); if (!ok) failed++; };

const browser = await chromium.launch({ executablePath: process.env.CHROME_PATH || undefined });
const page = await browser.newPage({ timezoneId: process.env.BROWSER_TZ || "America/Santiago", viewport: { width: 1440, height: 900 }, deviceScaleFactor: Number(process.env.DSF || 1) });
const _goto = page.goto.bind(page);
page.goto = async (url, opts) => { const r = await _goto(url, opts); await page.waitForLoadState("networkidle").catch(() => {}); return r; };
page.setDefaultTimeout(15000);
const errors = [];
page.on("pageerror", (e) => errors.push(String(e)));
page.on("console", (m) => { if (m.type() === "error" && !/status of (400|401|403|404|409)/.test(m.text())) errors.push(`${m.text()} ${m.location()?.url ?? ""}`.trim()); });
const shot = (n) => page.screenshot({ path: `${SHOTS}/muestras-${n}.png` });
const csrf = async () => (await page.context().cookies()).find((c) => c.name === "csrftoken")?.value ?? "";
const api = async (method, path, data) => {
  const r = await page.request.fetch(`${BASE}/api${path}`, { method, data, headers: { "X-CSRFToken": await csrf(), Referer: BASE + "/" } });
  const body = r.headers()["content-type"]?.includes("json") ? await r.json() : null;
  if (!r.ok()) throw new Error(`${method} ${path} → ${r.status()} ${JSON.stringify(body)}`);
  return body;
};
// Escanea y espera la confirmación del servidor (la lectura deja de estar «pendiente de confirmación»).
const confirmed = (code) => page.locator('[data-testid="recent-scans"] li', { hasText: code }).filter({ hasNotText: "pendiente" }).count();
const scan = async (code) => {
  const before = await confirmed(code);
  await page.fill('[data-testid="scan-input"]', code);
  await page.keyboard.press("Enter");
  for (let i = 0; i < 100 && (await confirmed(code)) <= before; i++) await page.waitForTimeout(100);
};
const feedback = () => page.locator('[data-testid="scan-feedback"]').innerText();

try {
  // 0. Instalación nueva + datos de demostración (secciones)
  await page.goto(BASE);
  await page.getByText("Configuración inicial").waitFor();
  await page.fill('input[name="lab_name"]', "Laboratorio Demo");
  await page.fill('input[name="username"]', "admin.muestras");
  await page.fill('input[name="email"]', "admin@example.com");
  await page.fill('input[name="password"]', PASSWORD);
  await page.fill('input[name="password2"]', PASSWORD);
  await page.click('button[type="submit"]');
  await page.getByRole("dialog", { name: "Asistente de puesta en marcha" }).waitFor();
  await page.getByRole("button", { name: "Omitir asistente" }).click();
  await page.getByRole("button", { name: "Omitir", exact: true }).click();
  await api("PUT", "/personalization/", { tours_enabled: false });
  if (SEED) execSync(SEED, { stdio: "inherit" });
  await page.reload();

  // 1. Menú del módulo
  await page.getByRole("link", { name: "Panel de muestras" }).waitFor();
  check("Menú: grupo «Almacenamiento de muestras» visible para el administrador", (await page.getByText("Almacenamiento de muestras").count()) > 0);

  // 2. Configuración: formato del identificador con vista previa
  await page.goto(`${BASE}/muestras/configuracion`);
  await page.getByText("Vista previa:").waitFor();
  check("Configuración: vista previa del identificador del rack", /\d{2}\/\d{2}\/\d{4} .+ 001/.test(await page.getByText("Vista previa:").innerText()));
  await shot("01-configuracion");

  // 3. Organización del laboratorio (1.7.0): sede → piso, unidad de almacenamiento creada desde la interfaz, compartimento
  const sections = (await api("GET", "/samples/options/")).sections;
  const sec = sections.find((s) => /hemato|bioq|micro|qu[ií]m/i.test(s.name)) ?? sections[0];
  const site = await api("POST", "/organization/nodes/", { code: "SEDE", name: "Sede central", kind: "site" });
  const floor = await api("POST", "/organization/nodes/", { code: "P2", name: "Piso 2", kind: "floor", parent: site.id });
  await page.goto(`${BASE}/muestras/ubicaciones`);
  await page.waitForURL(/\/organizacion\/ubicaciones/);
  check("La ruta anterior «Equipos y ubicaciones» redirige a «Organización del laboratorio»", /\/organizacion\/ubicaciones/.test(page.url()));
  await page.goto(`${BASE}/organizacion/unidades`);
  await page.getByRole("button", { name: "Nueva unidad" }).click();
  const dlg = page.getByRole("dialog");
  await dlg.locator('select[name="equipment_type"]').selectOption("freezer");
  await dlg.locator('input[name="code"]').fill("CONG-01");
  await dlg.locator('input[name="name"]').fill("Congelador 01");
  await dlg.locator('select[name="node"]').selectOption(String(floor.id));
  await dlg.locator('select[name="purpose"]').selectOption("samples");
  await dlg.locator('input[name="temperature_label"]').fill("−20 °C");
  await dlg.locator('input[name="temp_min"]').fill("-25");
  await dlg.locator('input[name="temp_max"]').fill("-15");
  await dlg.getByRole("button", { name: "Guardar" }).click();
  await dlg.waitFor({ state: "detached" });
  const eq = (await api("GET", "/samples/options/")).equipment.find((e) => e.code === "CONG-01");
  check("Unidades: se crea un congelador desde la interfaz y queda disponible para muestras", !!eq);
  const drawer = await api("POST", "/organization/compartments/", { equipment: eq.id, code: "CAJ-02", name: "Cajón 02", kind: "drawer" });
  await page.goto(`${BASE}/organizacion/ubicaciones?sel=unit:${eq.id}`);
  await page.locator('[data-testid="full-path"]').waitFor();
  check("Ubicaciones: ruta completa de la unidad", (await page.locator('[data-testid="full-path"]').innerText()) === "Sede central → Piso 2 → Congelador 01");
  await page.getByRole("button", { name: "Expandir Congelador 01" }).click();
  check("Ubicaciones: ficha con temperatura nominal y compartimentos", (await page.getByText("−20 °C").count()) > 0 && (await page.locator('[data-testid="tree-compartment:' + drawer.id + '"]').count()) > 0);
  await shot("02-unidades-y-ubicaciones");

  // 4. Diseñador: plantilla 8 × 12 con una posición deshabilitada
  await page.goto(`${BASE}/muestras/disenador`);
  await page.getByLabel("Nombre de la plantilla").fill("Caja E2E 8 × 12");
  await page.getByLabel(/^Filas/).fill("8");
  await page.getByLabel(/^Columnas/).fill("12");
  await page.locator('[data-testid="designer-preview"] button').last().click();
  await page.getByText("Posiciones útiles:").waitFor();
  check("Diseñador: vista previa con capacidad útil (95 de 96)", (await page.getByText("Posiciones útiles:").innerText()).includes("95"));
  await shot("03-disenador");
  await page.getByRole("button", { name: "Crear plantilla" }).click();
  await page.getByRole("cell", { name: /Caja E2E 8 × 12/ }).waitFor();
  check("Plantillas: la plantilla nueva queda disponible (versión 1)", true);
  await shot("04-plantillas");

  // 5. Almacenar: crear rack nuevo desde el flujo, verificar ubicación y escanear
  await page.goto(`${BASE}/muestras/almacenar`);
  await page.getByRole("button", { name: /Crear un rack nuevo/ }).click();
  await page.getByLabel("Sección propietaria").selectOption(String(sec.id));
  await page.getByLabel("Plantilla de rack").selectOption({ label: "Caja E2E 8 × 12 (95 posiciones)" });
  await page.getByLabel("Unidad de almacenamiento").selectOption(String(eq.id));
  await page.getByLabel("Compartimento / estante / bandeja").selectOption(String(drawer.id));
  await page.getByText("Identificador que se asignará").waitFor();
  const expectedId = await page.getByText("Identificador que se asignará").locator("..").locator(".text-base").innerText();
  check("Rack: identificador previsto con fecha, sección y correlativo", / 001$/.test(expectedId), expectedId);
  await page.getByRole("button", { name: "Crear rack" }).click();
  await page.getByRole("button", { name: "Iniciar almacenamiento" }).waitFor();
  check("Rack: creado y verificado con su ubicación", (await page.getByText("Congelador 01").count()) > 0);
  await shot("05-verificar-rack");
  await page.getByRole("button", { name: "Iniciar almacenamiento" }).click();
  await page.locator('[data-testid="scan-input"]').waitFor();
  check("Escaneo: el cursor queda en el campo de lectura", await page.evaluate(() => document.activeElement?.getAttribute("data-testid") === "scan-input"));
  const codes = Array.from({ length: 26 }, (_, i) => `E2E${String(3213400 + i)}`);
  for (const c of codes) await scan(c);
  check("Escaneo: 26 muestras almacenadas A1…C2", (await feedback()).includes("C2"));
  await scan(codes[3]);
  const dup = await feedback();
  check("Escaneo: un código ya almacenado no avanza la posición y muestra su ubicación", /ya está almacenada|Ya almacenada/i.test(dup) && dup.includes("A4"), dup.split("\n")[0]);
  await page.getByRole("button", { name: "Omitir lectura" }).click();
  await scan("x");
  check("Escaneo: lectura inválida rechazada", /inválid|no válid|corto/i.test(await feedback()));
  await scan("E2E3213500");
  check("Escaneo: tras los rechazos, la siguiente lectura queda en C3 (sin saltos)", (await feedback()).includes("C3"));
  await shot("06-escaneo");
  await page.getByRole("button", { name: "Finalizar almacenamiento" }).first().click();
  await page.locator('[data-testid="session-summary"]').waitFor();
  const summary = await page.locator('[data-testid="session-summary"]').innerText();
  check("Escaneo: resumen de la sesión (27 almacenadas, A1 a C3)", summary.includes("27") && summary.includes("A1") && summary.includes("C3"));
  await shot("07-resumen-sesion");

  // 6. Buscar y «Ver ubicación»
  await page.goto(`${BASE}/muestras/buscar`);
  await page.fill('[data-testid="search-input"]', codes[13]);
  await page.keyboard.press("Enter");
  await page.locator('[data-testid="search-result"]').waitFor();
  const res = await page.locator('[data-testid="search-result"]').innerText();
  check("Búsqueda: equipo, compartimento, rack y posición exacta (B2)", res.includes("Congelador 01") && res.includes("Cajón 02") && res.includes("B2"));
  await shot("08-busqueda");
  await page.locator('[data-testid="view-location"]').click();
  await page.locator('[data-highlight="1"]').waitFor();
  check("Ver ubicación: abre el rack en su equipo y resalta la posición", (await page.locator('[data-highlight="1"]').getAttribute("data-label")) === "B2");
  const rackView = await page.locator("main").innerText();
  check("Ver ubicación: muestra la ruta física completa del rack (sede, piso, unidad y compartimento)", ["Sede central", "Piso 2", "Congelador 01", "Cajón 02"].every((t) => rackView.includes(t)));
  await shot("09-ver-ubicacion");

  // 7. Búsqueda múltiple
  await page.goto(`${BASE}/muestras/buscar?tab=many`);
  await page.locator("textarea").first().fill(`${codes[0]}\n${codes[20]}\nNO-EXISTE-1`);
  await page.getByRole("button", { name: /Generar lista|Buscar/ }).first().click();
  await page.getByText("NO-EXISTE-1").waitFor();
  check("Búsqueda múltiple: lista de recuperación agrupada y códigos no encontrados", (await page.getByText(codes[20]).count()) > 0);
  await shot("10-lista-recuperacion");

  // 8. Retiro con reserva y devolución a la posición original
  await page.goto(`${BASE}/muestras/retiros?code=${codes[1]}`);
  await page.getByText("Registrar retiro").waitFor();
  await page.getByLabel(/^Motivo/).first().fill("Repetición de análisis");
  await page.getByRole("button", { name: "Registrar retiro" }).click();
  await page.getByRole("cell", { name: codes[1] }).waitFor();
  check("Retiro: la muestra queda retirada y su posición reservada", (await page.getByText("Reservada").count()) > 0);
  await shot("11-retiros");
  await page.getByRole("button", { name: "Devolver" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Registrar devolución" }).click();
  await page.getByRole("dialog").waitFor({ state: "detached" });
  const back = await api("GET", `/samples/items/lookup/?code=${codes[1]}`);
  check("Devolución: vuelve a su posición original (A2)", back.sample.status === "stored" && back.sample.position === "A2");

  // 9. Traslado individual con elección de posición en la cuadrícula
  await page.goto(`${BASE}/muestras/movimientos?code=${codes[25]}`);
  await page.getByLabel("Rack de destino").locator("..").locator("select").first().waitFor();
  const rackSel = page.locator("select").filter({ has: page.locator("option", { hasText: "libres" }) }).first();
  await rackSel.selectOption({ index: 1 });
  await page.locator('[data-testid="rack-grid"] button[data-label="H11"]').click();
  await page.getByLabel("Motivo del traslado").fill("Reorganización");
  await page.getByRole("button", { name: "Confirmar traslado" }).click();
  await page.getByText(/Trasladada/).waitFor();
  check("Traslado: la muestra queda en la posición elegida (H11)", (await api("GET", `/samples/items/lookup/?code=${codes[25]}`)).sample.position === "H11");
  await shot("12-traslado");

  // 10. Racks: detalle con cuadrícula, colores y leyenda
  await page.goto(`${BASE}/muestras/racks`);
  await page.getByRole("button", { name: new RegExp(expectedId.replace(/[/]/g, "\\/")) }).first().click();
  await page.locator('[data-testid="rack-grid"]').waitFor();
  const states = await page.locator('[data-testid="rack-grid"] button[data-state]').evaluateAll((els) => els.map((e) => e.getAttribute("data-state")));
  check("Rack: la cuadrícula muestra ocupadas, próxima, disponibles y bloqueadas", ["occupied", "next", "free", "blocked"].every((k) => states.includes(k)));
  await shot("13-rack-detalle");

  // 11. Conservación, panel y modo oscuro
  await page.goto(`${BASE}/muestras/descarte?tab=history`);
  await page.getByText("Aún no hay descartes.").waitFor();
  check("Descarte: sin eliminaciones automáticas", true);
  await page.goto(`${BASE}/muestras`);
  await page.getByText("Muestras almacenadas").first().waitFor();
  await page.waitForTimeout(600);
  check("Panel: indicadores calculados", (await page.locator(".card", { hasText: "Muestras almacenadas" }).first().innerText()).includes("27"));
  await shot("14-panel");
  await page.evaluate(() => document.documentElement.classList.add("dark"));
  await page.goto(`${BASE}/muestras/racks?rack=${back.sample.location.rack.id}&pos=${back.sample.location.position_id}`);
  await page.locator('[data-highlight="1"]').waitFor();
  await page.evaluate(() => document.documentElement.classList.add("dark"));
  await page.waitForTimeout(300);
  await shot("15-rack-modo-oscuro");

  // 12. Módulo desactivado: se oculta el menú y la API responde 403
  await api("PATCH", "/samples/config/", { enabled: false });
  await page.goto(`${BASE}/`);
  await page.waitForTimeout(500);
  check("Módulo desactivado: el menú oculta sus pantallas", (await page.getByRole("link", { name: "Almacenar muestras" }).count()) === 0);
  const off = await page.request.get(`${BASE}/api/samples/racks/`);
  check("Módulo desactivado: la API responde 403", off.status() === 403);
  await api("PATCH", "/samples/config/", { enabled: true });
} catch (e) {
  await shot("error");
  check("Ejecución completa del recorrido de muestras", false, String(e).split("\n")[0]);
}
check("Sin errores de JavaScript en consola", errors.length === 0, errors.slice(0, 3).join(" | "));
await browser.close();
console.log(failed ? `\n${failed} verificación(es) fallida(s)` : "\nTodas las verificaciones pasaron");
process.exit(failed ? 1 : 0);
