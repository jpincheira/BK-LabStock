// Prueba de extremo a extremo de la modalidad «Importar desde CSV» (1.8.0) en un navegador real.
// Uso: e2e/run.sh samples-csv   (base de datos vacía). Guarda capturas en e2e/screenshots/muestras-csv-*.png.
// Recorre: escanear 5 → importar el CSV anonimizado del extractor (96 registros, 89 muestras, 7 «No Sample»,
// notas «Failed R04») → seguir escaneando → segunda importación → capacidad insuficiente → finalizar; modo oscuro.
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

  // 3. Importar desde CSV: vista previa.
  await page.locator('[data-testid="mode-csv"]').click();
  await loadCsv("2026-12-14 STI - 1.csv", readFileSync(FIXTURE));
  const sm = await page.locator('[data-testid="csv-summary"]').innerText();
  check("Vista previa: 96 registros, 89 muestras, 7 sin muestra", /Registros leídos\s*96/.test(sm) && /Muestras detectadas\s*89/.test(sm) && /Registros sin muestra\s*7/.test(sm), sm.replace(/\s+/g, " ").slice(0, 160));
  check("Vista previa: continúa desde la próxima posición del rack (F1)", /Próxima posición\s*F1/.test(sm));
  check("Vista previa: formato reconocido sin mapeo manual", (await page.locator('[data-testid="csv-mapping"]').count()) === 0);
  const first = await page.locator('[data-testid="csv-rows"] tbody tr').evaluateAll((rows) => rows.slice(0, 4).map((r) => [...r.querySelectorAll("td")].map((td) => td.textContent)));
  check("Vista previa: orden A1, C1, D1 del extractor (B1 «No Sample» omitido) → F1, G1, H1, A2 del rack",
    JSON.stringify(first.map((r) => [r[2], r[3]])) === JSON.stringify([["A1", "F1"], ["C1", "G1"], ["D1", "H1"], ["E1", "A2"]]), JSON.stringify(first));
  check("Vista previa: sin advertencias por «Failed R04»", !/Failed|R04/.test(await page.locator("main").innerText()));
  const states = await page.locator('[data-testid="rack-grid"] button[data-state]').evaluateAll((els) => els.map((e) => e.getAttribute("data-state")));
  check("Cuadrícula: 5 ocupadas y 89 propuestas", states.filter((s) => s === "occupied").length === 5 && states.filter((s) => s === "proposed").length === 89);
  await page.locator('[data-testid="csv-rows"] tbody tr').nth(1).click();
  check("Tabla → rack: la fila destaca su posición propuesta", (await page.locator('[data-testid="csv-selection"]').innerText()).includes(`G1 ← ${order[1]}`));
  check("Vista previa: no guarda nada", (await api("GET", `/samples/racks/${rack.id}/`)).summary.occupied === 5);
  const btn = page.locator('[data-testid="csv-store"]');
  check("Botón principal: «Almacenar 89 muestras»", (await btn.innerText()).includes("Almacenar 89 muestras"));
  await shot("01-vista-previa");

  // 4. Confirmar.
  await btn.click();
  await page.locator('[data-testid="csv-result"]').waitFor();
  const done = await page.locator('[data-testid="csv-result"]').innerText();
  check("Resultado: 89 almacenadas, F1 → F12, próxima G12", /Muestras almacenadas\s*89/.test(done) && /Primera posición\s*F1/.test(done) && /Última posición\s*F12/.test(done) && /Próxima posición\s*G12/.test(done), done.replace(/\s+/g, " ").slice(0, 220));
  const ok = (await api("GET", `/samples/items/lookup/?code=${order[0]}`)).sample;
  check("Búsqueda: la primera muestra del extractor está en F1 del rack", ok.location.position === "F1" && ok.location.rack.id === rack.id);
  await shot("02-resultado");

  // 5. Continuar escaneando en la misma sesión: el cursor sigue.
  await page.getByRole("button", { name: /Continuar escaneando/ }).click();
  await page.locator('[data-testid="scan-input"]').waitFor();
  await scan("MAN-6");
  check("Escaneo tras la importación: continúa en G12", (await page.locator('[data-testid="scan-feedback"]').innerText()).includes("G12"));
  check("Contador de la sesión: 95", (await page.locator("text=Registradas en esta sesión").locator("..").innerText()).includes("95"));
  check("Lecturas recientes: las importadas se distinguen como CSV", (await page.locator('[data-testid="recent-scans"]').getByText("CSV").count()) > 0);

  // 6. Segunda importación: solo quedan 1 posición; capacidad insuficiente → no almacena nada.
  await page.locator('[data-testid="mode-csv"]').click();
  await loadCsv("segundo.csv", Buffer.from('"General:Pos";"General:Sample Name";"General:Sample Prep Notes"\n"A1";"SEG-1";"Abort"\n"B1";"SEG-2";"Error"\n"C1";"SEG-3";""\n'));
  const cap = await page.locator('[data-testid="csv-capacity"]').innerText();
  check("Capacidad insuficiente: 3 detectadas, 1 utilizable, 2 faltantes", /Posiciones utilizables\s*1/.test(cap) && /Posiciones faltantes\s*2/.test(cap));
  check("Capacidad insuficiente: no se puede almacenar el lote", await btn.isDisabled());
  await shot("03-capacidad-insuficiente");
  await page.getByRole("button", { name: /solo las primeras 1/ }).click();
  await page.waitForFunction(() => !document.querySelector('[data-testid="csv-capacity"]'));
  check("Lote controlado: «Almacenar 1 muestra»", (await btn.innerText()).includes("Almacenar 1 muestra") && await btn.isEnabled());
  await btn.click();
  await page.locator('[data-testid="csv-result"]').waitFor();
  check("Lote controlado: SEG-1 en H12 y 2 pendientes para otro rack", /Pendientes para otro rack\s*2/.test(await page.locator('[data-testid="csv-result"]').innerText()) && (await api("GET", "/samples/items/lookup/?code=SEG-1")).sample.location.position === "H12");

  // 7. Finalizar: resumen de la sesión con las importaciones.
  await page.getByRole("button", { name: /Finalizar almacenamiento/ }).last().click();
  await page.locator('[data-testid="session-summary"]').waitFor();
  const summary = await page.locator('[data-testid="session-summary"]').innerText();
  check("Resumen: 96 muestras en la sesión (5 + 89 + 1 + 1) e importaciones listadas", /Muestras incorporadas\s*96/.test(summary) && summary.includes("2026-12-14 STI - 1.csv (89)"));
  await shot("04-resumen-sesion");

  // 8. Rack diferente al extractor (9 × 9 = 81 < 89) en modo oscuro: la vista previa lo advierte.
  await page.goto(`${BASE}/muestras/almacenar?rack=${small.id}`);
  await page.getByRole("button", { name: "Iniciar almacenamiento" }).click();
  await page.locator('[data-testid="mode-csv"]').click();
  await page.evaluate(() => document.documentElement.classList.add("dark"));
  await loadCsv("2026-12-14 STI - 1.csv", readFileSync(FIXTURE));
  const rows = await page.locator('[data-testid="csv-rows"] tbody tr').count();
  check("Otro rack: las 89 ya almacenadas se informan como error real", (await page.locator('[data-testid="csv-errors"]').innerText()).includes("89 registro(s)") && rows === 89);
  await shot("05-modo-oscuro");
} catch (e) {
  await shot("error");
  check("Ejecución completa del recorrido de importación CSV", false, String(e).split("\n")[0]);
}
check("Sin errores de JavaScript en consola", errors.length === 0, errors.slice(0, 3).join(" | "));
await browser.close();
console.log(failed ? `\n${failed} verificación(es) fallida(s)` : "\nTodas las verificaciones pasaron");
process.exit(failed ? 1 : 0);
