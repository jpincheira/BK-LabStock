// Prueba de extremo a extremo de la modalidad «Importar desde CSV» (1.8.0; selección gráfica con el mouse en 1.9.0).
// Uso: e2e/run.sh samples-csv   (base de datos vacía). Guarda capturas en e2e/screenshots/muestras-csv-*.png.
// Recorre: escanear 5 → importar el CSV anonimizado del extractor (96 registros, 89 muestras, 7 «No Sample», notas
// «Failed R04») → seleccionar con el mouse 40–49 y luego 1–10 → almacenar 20 en orden canónico → reimportar el mismo
// archivo (20 en azul) → rectángulo, filas y columnas → almacenar las 69 restantes → seguir escaneando → capacidad
// insuficiente → finalizar; modo oscuro.
import { execSync } from "node:child_process";
import { mkdirSync, readFileSync } from "node:fs";
import { createRequire } from "node:module";

const { chromium } = createRequire(import.meta.url)("playwright");
const BASE = process.env.BASE_URL || "http://127.0.0.1:5173";
const SEED = process.env.SEED_CMD;
const SHOTS = process.env.SHOTS_DIR || "e2e/screenshots";
const FIXTURE = "backend/tests/fixtures/extractor_96.csv";
const PASSWORD = "Prueba-E2E-" + Math.random().toString(36).slice(2, 10);
mkdirSync(SHOTS, { recursive: true });

let failed = 0;
const check = (name, ok, extra = "") => { console.log(`${ok ? "PASS" : "FAIL"}  ${name}${extra ? "  — " + extra : ""}`); if (!ok) failed++; };

const browser = await chromium.launch({ executablePath: process.env.CHROME_PATH || undefined });
const page = await browser.newPage({ timezoneId: "America/Santiago", viewport: { width: 1440, height: 1000 }, deviceScaleFactor: Number(process.env.DSF || 1) });
const _goto = page.goto.bind(page);
page.goto = async (url, opts) => { const r = await _goto(url, opts); await page.waitForLoadState("networkidle").catch(() => {}); return r; };
page.setDefaultTimeout(15000);
const errors = [];
page.on("pageerror", (e) => errors.push(String(e)));
page.on("console", (m) => { if (m.type() === "error" && !/status of (400|401|403|404|409)/.test(m.text())) errors.push(m.text()); });
const shot = (n) => page.screenshot({ path: `${SHOTS}/muestras-csv-${n}.png`, fullPage: true });
const csrf = async () => (await page.context().cookies()).find((c) => c.name === "csrftoken")?.value ?? "";
const api = async (method, path, data) => {
  const r = await page.request.fetch(`${BASE}/api${path}`, { method, data, headers: { "X-CSRFToken": await csrf(), Referer: BASE + "/" } });
  const body = r.headers()["content-type"]?.includes("json") ? await r.json() : null;
  if (!r.ok()) throw new Error(`${method} ${path} → ${r.status()} ${JSON.stringify(body)}`);
  return body;
};
const confirmed = (code) => page.locator('[data-testid="recent-scans"] li', { hasText: code }).filter({ hasNotText: "pendiente" }).count();
const scan = async (code) => {
  const before = await confirmed(code);
  await page.fill('[data-testid="scan-input"]', code);
  await page.keyboard.press("Enter");
  for (let i = 0; i < 100 && (await confirmed(code)) <= before; i++) await page.waitForTimeout(100);
};
const loadCsv = async (name, buffer) => {
  await page.locator('[data-testid="csv-file"]').setInputFiles({ name, mimeType: "text/csv", buffer });
  await page.locator('[data-testid="csv-summary"]').waitFor();
};
// 1.9.0: rack de origen gráfico y gestos reales del mouse.
const cell = (label) => page.locator(`[data-testid="source-grid"] [data-src="${label}"]`);
const center = async (label) => { const b = await cell(label).boundingBox(); return [b.x + b.width / 2, b.y + b.height / 2]; };
const count = () => page.locator('[data-testid="source-count"]').innerText();
const range = (a, b) => Array.from({ length: b - a + 1 }, (_, i) => a + i);
const dstStates = () => page.locator('[data-testid="dest-panel"] [data-testid="rack-grid"] button[data-state]').evaluateAll((els) => els.map((e) => e.getAttribute("data-state")));
/** {número de orden: posición del extractor} leído del rack de origen (vista compacta). */
const seqLabels = () => page.locator('[data-testid="source-grid"] [data-row]').evaluateAll((els) => Object.fromEntries(els.map((e) => [e.textContent.trim(), e.getAttribute("data-src")]).filter(([t]) => /^\d+$/.test(t))));
/** Presiona sobre la primera posición, recorre las demás y suelta (con el modo de selección activo). */
const dragPath = async (labels) => {
  const [x, y] = await center(labels[0]);
  await page.mouse.move(x, y); await page.mouse.down();
  for (const l of labels.slice(1)) { const [a, b] = await center(l); await page.mouse.move(a, b, { steps: 2 }); }
  await page.mouse.up();
};
const settle = async () => {
  await page.waitForTimeout(350);
  await page.waitForFunction(() => !document.querySelector('[data-testid="dest-recalc"]') && !document.querySelector('[data-testid="csv-store"] .animate-spin'));
  await page.waitForLoadState("networkidle").catch(() => {});
};
// Códigos del fixture en el orden obligatorio del extractor (A1, B1 … H1, A2 …), sin «No Sample».
const ref = Object.fromEntries(readFileSync(FIXTURE, "utf-8").replace(/^﻿/, "").split(/\r?\n/).slice(1).filter(Boolean)
  .map((l) => l.split(";").slice(0, 2).map((c) => c.replace(/"/g, ""))));
const order = [];
for (let c = 1; c <= 12; c++) for (const r of "ABCDEFGH") if (ref[`${r}${c}`] && ref[`${r}${c}`] !== "No Sample") order.push(ref[`${r}${c}`]);

try {
  // 0. Instalación nueva, datos de demostración y escenario: congelador −20 °C, plantilla 8 × 12 por columnas, rack.
  await page.goto(BASE);
  await page.getByText("Configuración inicial").waitFor();
  await page.fill('input[name="lab_name"]', "Laboratorio Demo");
  await page.fill('input[name="username"]', "admin.csv");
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
  const opts = await api("GET", "/samples/options/");
  const sec = opts.sections[0];
  const site = await api("POST", "/organization/nodes/", { code: "SEDE", name: "Sede central", kind: "site" });
  const unit = await api("POST", "/organization/units/", { code: "CONG-01", name: "Congelador 01", equipment_type: "freezer", node: site.id, purpose: "samples", temperature_label: "−20 °C", temp_min: -25, temp_max: -15 });
  const tpl = await api("POST", "/samples/templates/", { name: "Caja 8 × 12 por columnas", rows: 8, cols: 12, naming: "alpha_num", fill_order: "cols", disabled_positions: [] });
  const tpl81 = await api("POST", "/samples/templates/", { name: "Caja 9 × 9 por filas", rows: 9, cols: 9, naming: "alpha_num", fill_order: "rows", disabled_positions: [] });
  const rack = await api("POST", "/samples/racks/", { section: sec.id, template: tpl.id, equipment: unit.id });
  const small = await api("POST", "/samples/racks/", { section: sec.id, template: tpl81.id, equipment: unit.id });

  // 1. Seleccionar rack, verificar ubicación e iniciar la sesión (flujo existente, sin cambios).
  await page.goto(`${BASE}/muestras/almacenar?rack=${rack.id}`);
  await page.getByRole("button", { name: "Iniciar almacenamiento" }).click();
  await page.locator('[data-testid="scan-input"]').waitFor();
  check("Sesión: dos modalidades, «Escanear muestras» activa por defecto", (await page.locator('[data-testid="mode-scan"]').getAttribute("aria-selected")) === "true" && (await page.locator('[data-testid="mode-csv"]').count()) === 1);
  check("Menú: no se agrega un módulo nuevo al menú lateral", (await page.getByRole("link", { name: /Importar desde CSV/ }).count()) === 0);

  // 2. Escaneo individual de 5 muestras (A1 … E1 en un rack por columnas).
  for (let i = 1; i <= 5; i++) await scan(`MAN-${i}`);
  check("Escaneo: 5 muestras A1…E1", (await page.locator('[data-testid="scan-feedback"]').innerText()).includes("E1"));

  // 3. Importar desde CSV (1.9.0): rack de origen gráfico + rack de destino, uno al lado del otro.
  await page.locator('[data-testid="mode-csv"]').click();
  await loadCsv("2026-12-14 STI - 1.csv", readFileSync(FIXTURE));
  await settle();
  const sm = await page.locator('[data-testid="csv-summary"]').innerText();
  check("Resumen: 96 registros, 89 muestras, 7 sin muestra", /Registros leídos:\s*96/.test(sm) && /Muestras detectadas\s*89/.test(sm) && /Registros sin muestra\s*7/.test(sm), sm.replace(/\s+/g, " ").slice(0, 200));
  check("Resumen: continúa desde la próxima posición del rack (F1)", /Próxima posición disponible:\s*F1/.test(sm));
  check("Vista previa: formato reconocido sin mapeo manual", (await page.locator('[data-testid="csv-mapping"]').count()) === 0);
  const srcStates = await page.locator('[data-testid="source-grid"] [data-state]').evaluateAll((els) => els.map((e) => e.getAttribute("data-state")));
  check("Rack de origen: placa de 96 posiciones con 89 seleccionadas y 7 sin muestra", srcStates.length === 96 && srcStates.filter((s) => s === "selected").length === 89 && srcStates.filter((s) => s === "no_sample").length === 7);
  check("Rack de origen: etiquetas de filas A–H y columnas 1–12", (await page.locator('[data-testid="source-grid"] [role="rowheader"]').allInnerTexts()).join("") === "ABCDEFGH" && (await page.locator('[data-testid="source-grid"] [role="columnheader"]').count()) === 12);
  const srcBox = await page.locator('[data-testid="source-rack"]').boundingBox();
  const dstBox = await page.locator('[data-testid="dest-panel"]').boundingBox();
  check("Diseño: los dos racks aparecen uno al lado del otro", Math.abs(srcBox.y - dstBox.y) < 80 && dstBox.x > srcBox.x + srcBox.width - 20, `${Math.round(srcBox.x)},${Math.round(srcBox.y)} / ${Math.round(dstBox.x)},${Math.round(dstBox.y)}`);
  check("Rack de destino: 5 ocupadas y 89 propuestas", (await dstStates()).filter((s) => s === "occupied").length === 5 && (await dstStates()).filter((s) => s === "proposed").length === 89);
  check("Tabla: no es la vista predeterminada", (await page.locator('[data-testid="csv-rows"]').count()) === 0);
  await cell("C1").hover();
  check("Origen → destino: al inspeccionar C1 se ve su posición propuesta (G1)", (await page.locator('[data-testid="csv-selection"]').innerText()).includes(`${order[1]} · posición C1 en el extractor · n.º 2 → posición propuesta G1`));
  check("Vista previa: sin advertencias por «Failed R04»", !/Failed|R04/.test(await page.locator("main").innerText()));
  check("Vista previa: no guarda nada", (await api("GET", `/samples/racks/${rack.id}/`)).summary.occupied === 5);
  const btn = page.locator('[data-testid="csv-store"]');
  check("Botón principal: «Almacenar 89 muestras»", (await btn.innerText()).includes("Almacenar 89 muestras"));
  await shot("01-vista-previa");

  // 4. Selección discontinua solo con el mouse: primero las n.º 40–49 y después las 1–10 (arrastre por recorrido).
  const seqs = await seqLabels();
  await page.getByRole("button", { name: /Ninguna/ }).click();
  await settle();
  check("Deseleccionar todas: 0 seleccionadas y botón deshabilitado", (await count()).startsWith("0 seleccionadas") && await btn.isDisabled());
  const reqs = [];
  page.on("request", (r) => { if (r.url().includes("csv-preview")) reqs.push(r.url()); });
  await dragPath(range(40, 49).map((n) => seqs[n]));
  await settle();
  check("Arrastre: 10 muestras (n.º 40–49)", (await count()).startsWith("10 seleccionadas"), await count());
  await dragPath(range(1, 10).map((n) => seqs[n]));
  check("Selección discontinua: los dos grupos se conservan (20)", (await count()).startsWith("20 seleccionadas"), await count());
  await settle();
  check("Arrastre: la vista previa se recalcula al soltar, no por cada posición recorrida", reqs.length <= 2, String(reqs.length));
  check("Destino: solo 20 posiciones propuestas, sin huecos (F1 → A4)", (await dstStates()).filter((s) => s === "proposed").length === 20 && /Posiciones propuestas:\s*F1 → A4/.test(await page.locator('[data-testid="sum-range"]').innerText()), await page.locator('[data-testid="sum-range"]').innerText());
  check("Botón principal: «Almacenar 20 muestras»", (await btn.innerText()).includes("Almacenar 20 muestras") && await btn.isEnabled());
  // Arrastre repetido sobre las mismas posiciones: no alterna.
  const [x1, y1] = await center(seqs[11]); const [x2, y2] = await center(seqs[12]);
  await page.mouse.move(x1, y1); await page.mouse.down();
  for (let i = 0; i < 3; i++) { await page.mouse.move(x2, y2, { steps: 2 }); await page.mouse.move(x1, y1, { steps: 2 }); }
  await page.mouse.up();
  check("Arrastre repetido: 11 y 12 quedan seleccionadas una sola vez", (await count()).startsWith("22 seleccionadas"), await count());
  // Deselección por arrastre (comienza sobre una seleccionada) que termina fuera del rack.
  const [ox, oy] = await center(seqs[11]);
  await page.mouse.move(ox, oy); await page.mouse.down();
  const [qx, qy] = await center(seqs[12]); await page.mouse.move(qx, qy, { steps: 3 });
  // Sale del rack hacia abajo por la misma columna (pasa por 13–15, no seleccionadas) y suelta fuera de él.
  const legend = await page.locator('[data-testid="source-legend"]').boundingBox();
  await page.mouse.move(qx, legend.y + legend.height + 30, { steps: 6 }); await page.mouse.up();
  check("Deselección por arrastre, soltando fuera del rack: vuelve a 20", (await count()).startsWith("20 seleccionadas"), await count());
  await settle();
  await shot("02-seleccion-discontinua");
  await btn.click();
  await page.locator('[data-testid="csv-result"]').waitFor();
  const done = await page.locator('[data-testid="csv-result"]').innerText();
  check("Resultado: 20 almacenadas, F1 → A4", /Muestras almacenadas\s*20/.test(done) && /Primera posición\s*F1/.test(done) && /Última posición\s*A4/.test(done), done.replace(/\s+/g, " ").slice(0, 220));
  const where = async (code) => (await api("GET", `/samples/items/lookup/?code=${code}`)).sample.location.position;
  check("Orden canónico: n.º 1 → F1, n.º 10 → G2, n.º 40 → H2 (aunque se eligieron primero las 40–49)",
    (await where(order[0])) === "F1" && (await where(order[9])) === "G2" && (await where(order[39])) === "H2", `${await where(order[0])} ${await where(order[9])} ${await where(order[39])}`);
  await shot("03-resultado");

  // 5. Mismo archivo otra vez: las 20 ya almacenadas en azul; bloque rectangular, filas, columnas e invertir.
  await page.getByRole("button", { name: /Importar otro CSV/ }).click();
  await loadCsv("2026-12-14 STI - 1.csv", readFileSync(FIXTURE));
  await settle();
  const again = await page.locator('[data-testid="source-grid"] [data-state]').evaluateAll((els) => els.map((e) => e.getAttribute("data-state")));
  check("Reimportación: 20 ya almacenadas (azul) y 69 seleccionadas", again.filter((s) => s === "stored").length === 20 && again.filter((s) => s === "selected").length === 69, await count());
  check("Reimportación: sin errores bloqueantes", (await page.locator('[data-testid="csv-errors"]').count()) === 0 && await btn.isEnabled());
  await page.getByRole("button", { name: /Ninguna/ }).click();
  await page.locator('[data-testid="select-mode-rect"]').click();
  await dragPath(["A9", "D11"]);
  const block = await page.locator('[data-testid="source-grid"] [data-state="selected"]').evaluateAll((els) => els.map((e) => e.getAttribute("data-src")).sort());
  check("Rectángulo: un solo gesto de A9 a D11 selecciona el bloque de 12", block.join(",") === "A10,A11,A9,B10,B11,B9,C10,C11,C9,D10,D11,D9", block.join(","));
  await page.locator('[data-testid="source-grid"] [data-rowlabel="H"]').click();
  await page.locator('[data-testid="source-grid"] [data-col="11"]').click();
  const afterLines = await page.locator('[data-testid="source-grid"] [data-state="selected"]').count();
  await page.locator('[data-testid="source-grid"] [data-col="11"]').click();
  check("Filas y columnas: clic en H y en 11 agrega; otro clic en 11 la quita", afterLines > 11 && (await page.locator('[data-testid="source-grid"] [data-state="selected"]').count()) < afterLines);
  await settle();
  await shot("04-rectangulo-filas-columnas");
  await page.getByRole("button", { name: /Todas/ }).click();
  await settle();
  check("Seleccionar todas: 69 restantes", (await btn.innerText()).includes("Almacenar 69 muestras"));
  await btn.click();
  await page.locator('[data-testid="csv-result"]').waitFor();
  check("Reimportación: 69 almacenadas sin duplicados", /Muestras almacenadas\s*69/.test(await page.locator('[data-testid="csv-result"]').innerText()) && (await api("GET", `/samples/racks/${rack.id}/`)).summary.occupied === 94);

  // 6. Continuar escaneando en la misma sesión: el cursor sigue.
  await page.getByRole("button", { name: /Continuar escaneando/ }).click();
  await page.locator('[data-testid="scan-input"]').waitFor();
  await scan("MAN-6");
  check("Escaneo tras la importación: continúa en G12", (await page.locator('[data-testid="scan-feedback"]').innerText()).includes("G12"));
  check("Lecturas recientes: las importadas se distinguen como CSV", (await page.locator('[data-testid="recent-scans"]').getByText("CSV").count()) > 0);

  // 7. Segunda importación: solo queda 1 posición; capacidad insuficiente → no almacena nada.
  await page.locator('[data-testid="mode-csv"]').click();
  await loadCsv("segundo.csv", Buffer.from('"General:Pos";"General:Sample Name";"General:Sample Prep Notes"\n"A1";"SEG-1";"Abort"\n"B1";"SEG-2";"Error"\n"C1";"SEG-3";""\n'));
  await settle();
  const cap = await page.locator('[data-testid="csv-capacity"]').innerText();
  check("Capacidad insuficiente: 1 utilizable, 2 faltantes", /Posiciones utilizables\s*1/.test(cap) && /Posiciones faltantes\s*2/.test(cap));
  check("Capacidad insuficiente: no se puede almacenar", await btn.isDisabled());
  check("Capacidad insuficiente: B1 y C1 marcadas como pendientes en el origen", (await cell("B1").getAttribute("data-state")) === "pending" && (await cell("C1").getAttribute("data-state")) === "pending");
  await shot("05-capacidad-insuficiente");
  await page.getByRole("button", { name: /solo las primeras 1/ }).click();
  await page.waitForFunction(() => !document.querySelector('[data-testid="csv-capacity"]'));
  await settle();
  check("Lote controlado: «Almacenar 1 muestra»", (await btn.innerText()).includes("Almacenar 1 muestra") && await btn.isEnabled());
  await btn.click();
  await page.locator('[data-testid="csv-result"]').waitFor();
  check("Lote controlado: SEG-1 en H12 y 2 pendientes para otro rack", /Pendientes para otro rack\s*2/.test(await page.locator('[data-testid="csv-result"]').innerText()) && (await api("GET", "/samples/items/lookup/?code=SEG-1")).sample.location.position === "H12");

  // 8. Finalizar: resumen de la sesión con las importaciones.
  await page.getByRole("button", { name: /Finalizar almacenamiento/ }).last().click();
  await page.locator('[data-testid="session-summary"]').waitFor();
  const summary = await page.locator('[data-testid="session-summary"]').innerText();
  check("Resumen: 96 muestras en la sesión (5 + 20 + 69 + 1 + 1) e importaciones listadas", /Muestras incorporadas\s*96/.test(summary) && summary.includes("2026-12-14 STI - 1.csv (20)") && summary.includes("2026-12-14 STI - 1.csv (69)"), summary.replace(/\s+/g, " ").slice(0, 300));
  await shot("06-resumen-sesion");

  // 9. Otro rack en modo oscuro: las 89 ya almacenadas se ven en azul y no se pueden seleccionar.
  await page.goto(`${BASE}/muestras/almacenar?rack=${small.id}`);
  await page.getByRole("button", { name: "Iniciar almacenamiento" }).click();
  await page.locator('[data-testid="mode-csv"]').click();
  await page.evaluate(() => document.documentElement.classList.add("dark"));
  await loadCsv("2026-12-14 STI - 1.csv", readFileSync(FIXTURE));
  await settle();
  check("Modo oscuro: las 89 se muestran como ya almacenadas y el botón queda deshabilitado", (await page.locator('[data-testid="source-grid"] [data-state="stored"]').count()) === 89 && await btn.isDisabled());
  await cell("A1").click({ force: true }); // aria-disabled: Playwright no la considera accionable, el usuario sí puede hacer clic
  await page.waitForTimeout(300);
  check("Modo oscuro: una ya almacenada no se puede seleccionar", (await count()).startsWith("0 seleccionadas"));
  await shot("07-modo-oscuro");
} catch (e) {
  await shot("error");
  check("Ejecución completa del recorrido de importación CSV", false, String(e).split("\n")[0]);
}
check("Sin errores de JavaScript en consola", errors.length === 0, errors.slice(0, 3).join(" | "));
await browser.close();
console.log(failed ? `\n${failed} verificación(es) fallida(s)` : "\nTodas las verificaciones pasaron");
process.exit(failed ? 1 : 0);
