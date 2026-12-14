// Prueba de extremo a extremo de «Organización del laboratorio» y «Acerca de» (1.7.0) en un navegador real.
// Uso: BASE_URL=http://127.0.0.1:5183 node e2e/organization.mjs  (base de datos vacía; ver e2e/run.sh organization)
// Recorre: menú nuevo y redirecciones, árbol de ubicaciones, refrigerador compartido por dos secciones, bodega de uso
// general con consumo por sección (100 − 1 − 1), traslado físico, filtros del dashboard, revisión de duplicados y la
// ventana «Acerca de» (claro, oscuro y móvil). Guarda capturas en e2e/screenshots/organizacion-*.png.
import { mkdirSync } from "node:fs";
import { createRequire } from "node:module";

const { chromium } = createRequire(import.meta.url)("playwright");
const BASE = process.env.BASE_URL || "http://127.0.0.1:5173";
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
const shot = (n, opts = {}) => page.screenshot({ path: `${SHOTS}/organizacion-${n}.png`, ...opts });
const csrf = async () => (await page.context().cookies()).find((c) => c.name === "csrftoken")?.value ?? "";
const api = async (method, path, data) => {
  const r = await page.request.fetch(`${BASE}/api${path}`, { method, data, headers: { "X-CSRFToken": await csrf(), Referer: BASE + "/" } });
  const body = r.headers()["content-type"]?.includes("json") ? await r.json() : null;
  if (!r.ok()) throw new Error(`${method} ${path} → ${r.status()} ${JSON.stringify(body)}`);
  return body;
};
const inDays = (n) => new Date(Date.now() + n * 864e5).toLocaleDateString("sv-SE");

try {
  // 0. Instalación nueva
  await page.goto(BASE);
  await page.getByText("Configuración inicial").waitFor();
  await page.fill('input[name="lab_name"]', "Laboratorio Clínico Demo");
  await page.fill('input[name="username"]', "admin.org");
  await page.fill('input[name="email"]', "admin@example.com");
  await page.fill('input[name="password"]', PASSWORD);
  await page.fill('input[name="password2"]', PASSWORD);
  await page.click('button[type="submit"]');
  await page.getByRole("dialog", { name: "Asistente de puesta en marcha" }).waitFor();
  await page.getByRole("button", { name: "Omitir asistente" }).click();
  await page.getByRole("button", { name: "Omitir", exact: true }).click();
  await api("PUT", "/personalization/", { tours_enabled: false });
  await api("PATCH", "/settings/", { duplicate_scan_seconds: 0 }).catch(() => {});

  // 1. Datos: tres secciones, infraestructura, un refrigerador compartido, una bodega general y un congelador de muestras
  const sec = {};
  for (const [code, name] of [["BM", "Biología Molecular"], ["INM", "Inmunología"], ["MIC", "Microbiología"]]) sec[code] = await api("POST", "/sections/", { code, name });
  const site = await api("POST", "/organization/nodes/", { code: "LC", name: "Laboratorio Central", kind: "site" });
  const p1 = await api("POST", "/organization/nodes/", { code: "P1", name: "Primer piso", kind: "floor", parent: site.id });
  const p2 = await api("POST", "/organization/nodes/", { code: "P2", name: "Segundo piso", kind: "floor", parent: site.id });
  const fridge = await api("POST", "/organization/units/", { code: "REF-01", name: "Refrigerador 01", equipment_type: "fridge", node: p1.id, usage_mode: "shared", sections: [sec.BM.id, sec.INM.id], purpose: "reagents", temperature_label: "2–8 °C", temp_min: 2, temp_max: 8 });
  const shelf2 = await api("POST", "/organization/compartments/", { equipment: fridge.id, code: "EST-02", name: "Estante 02", kind: "shelf" });
  const shelf3 = await api("POST", "/organization/compartments/", { equipment: fridge.id, code: "EST-03", name: "Estante 03", kind: "shelf" });
  const store = await api("POST", "/organization/units/", { code: "BOD-PL", name: "Bodega de plásticos", equipment_type: "warehouse", node: p1.id, usage_mode: "general", purpose: "reagents" });
  await api("POST", "/organization/units/", { code: "CONG-03", name: "Congelador 03", equipment_type: "freezer", node: p2.id, usage_mode: "general", purpose: "samples", temperature_label: "−20 °C", temp_min: -25, temp_max: -15 });
  const kit = (await api("GET", "/units/")).results.find((u) => u.code === "kit");
  const product = (internal_code, name, sections, extra = {}) => api("POST", "/products/", { internal_code, name, unit: kit.id, sections, ...extra });
  const euro = await product("EA-HPV", "EuroArray HPV", [sec.BM.id]);
  const dsdna = await product("DSDNA", "Anti-dsDNA ELISA", [sec.INM.id]);
  const tips = await product("PL-200", "Puntas de micropipeta 200 µL", [], { has_expiry: false });
  const loc = async (params) => (await api("GET", `/organization/stock-location/?${new URLSearchParams(params)}`)).location;
  const locShelf2 = await loc({ compartment: shelf2.id }), locShelf3 = await loc({ compartment: shelf3.id }), locStore = await loc({ unit: store.id });
  const receive = (section, prod, location, lot_number, quantity, expiry) => api("POST", "/receipts/", { section, items: [{ product: prod.id, location, lot_number, quantity, expiry_date: expiry }] });
  await receive(sec.BM.id, euro, locShelf2, "EA-2601", 4, inDays(200));
  await receive(sec.INM.id, dsdna, locShelf3, "DS-778", 6, inDays(150));
  await receive(sec.BM.id, tips, locStore, "TIP-01", 100, null);
  const stock = async () => (await api("GET", "/stock/?page_size=100")).results;
  check("Stock compartido: tres existencias, ninguna reservada a una sección", (await stock()).length === 3 && (await stock()).every((r) => r.reservation === "shared"));

  // 2. Menú
  await page.goto(BASE);
  await page.getByRole("link", { name: "Ubicaciones y compartimentos" }).waitFor();
  const menu = await page.locator("aside nav").innerText();
  check("Menú: módulo «Organización del laboratorio» con sus cuatro submenús", ["ORGANIZACIÓN DEL LABORATORIO", "Secciones", "Infraestructura física", "Unidades de almacenamiento", "Ubicaciones y compartimentos"].every((t) => menu.toUpperCase().includes(t.toUpperCase())));
  check("Menú: sin «Ubicaciones» en Catálogo ni «Equipos y ubicaciones» en Muestras", (await page.locator('aside nav a[href="/ubicaciones"]').count()) === 0 && !menu.includes("Equipos y ubicaciones"));
  await page.goto(`${BASE}/ubicaciones`);
  await page.waitForURL(/\/organizacion\/ubicaciones/);
  check("La ruta anterior /ubicaciones redirige al módulo nuevo", true);

  // 3. Árbol: expandir, seleccionar y ver ruta completa y contenido
  await page.getByRole("button", { name: "Expandir todo" }).click();
  await page.locator(`[data-testid="tree-compartment:${shelf2.id}"]`).click();
  await page.locator('[data-testid="full-path"]').waitFor();
  check("Árbol: ruta física completa del estante", (await page.locator('[data-testid="full-path"]').innerText()) === "Laboratorio Central → Primer piso → Refrigerador 01 → Estante 02");
  await page.getByRole("tab", { name: "Lotes y existencias" }).click();
  await page.getByText("EA-2601").waitFor();
  check("Contenido: el estante muestra su lote y que el stock es compartido", (await page.locator('[role="tabpanel"]').innerText()).includes("Compartido"));
  check("Contenido: una unidad solo para reactivos no muestra pestañas de racks ni muestras", (await page.getByRole("tab", { name: "Racks" }).count()) === 0);
  await shot("01-arbol-de-ubicaciones");
  await page.getByLabel("Sección autorizada").selectOption(String(sec.MIC.id));
  const filtered = await page.locator('[aria-label="Árbol de ubicaciones"]').innerText();
  check("Filtro por sección: Microbiología ve la bodega general y no el refrigerador compartido", filtered.includes("Bodega de plásticos") && !filtered.includes("Refrigerador 01"));
  await page.getByRole("button", { name: "Quitar filtros" }).click();

  // 4. Unidades e infraestructura
  await page.goto(`${BASE}/organizacion/unidades`);
  await page.getByText("Bodega de plásticos").waitFor();
  const unitsText = await page.locator("main").innerText();
  check("Unidades: un único Refrigerador 01, compartido por Biología Molecular e Inmunología", (unitsText.match(/Refrigerador 01/g) ?? []).length === 1 && unitsText.includes("Biología Molecular, Inmunología"));
  await shot("02-unidades-de-almacenamiento");
  await page.goto(`${BASE}/organizacion/infraestructura`);
  await page.getByText("Segundo piso").waitFor();
  await shot("03-infraestructura-fisica");

  // 5. Consumo desde la bodega general por dos secciones: un único saldo, consumo registrado por sección
  const lot = (await api("GET", "/lots/?page_size=100")).results.find((l) => l.lot_number === "TIP-01");
  await page.goto(`${BASE}/consumos`);
  const select = page.getByLabel("Sección consumidora");
  await select.waitFor();
  const consumed = async () => (await api("GET", `/movements/?type=OUT&page_size=100`)).count;
  const scan = async (code) => {
    const before = await consumed();
    await page.fill('input[name="code"]', code); await page.keyboard.press("Enter");
    for (let i = 0; i < 80 && (await consumed()) === before; i++) {
      // Lecturas seguidas del mismo lote: el sistema pide confirmar que no es un escaneo duplicado.
      const again = page.getByRole("button", { name: "Sí, descontar otra vez" });
      if (await again.count()) await again.click();
      await page.waitForTimeout(150);
    }
    await page.waitForTimeout(300);
  };
  await select.selectOption(String(sec.BM.id));
  await scan(lot.internal_code);
  check("Consumo: registra la sección consumidora elegida", (await page.locator('[data-testid="scan-feedback"]').innerText()).includes("Consumo de Biología Molecular"), await page.locator('[data-testid="scan-feedback"]').innerText());
  await select.selectOption(String(sec.INM.id));
  await scan(lot.internal_code);
  await scan(lot.internal_code);
  check("Consumo: la sección activa se mantiene entre lecturas", (await page.locator('[data-testid="scan-feedback"]').innerText()).includes("Consumo de Inmunología"));
  await shot("04-consumo-con-seccion-consumidora");
  const tipsStock = (await stock()).filter((r) => r.product === tips.id);
  check("Bodega general: un único saldo físico (100 − 1 − 2 = 97)", tipsStock.length === 1 && Number(tipsStock[0].quantity) === 97, JSON.stringify(tipsStock.map((r) => r.quantity)));
  const report = await api("GET", "/reports/consumption_by_section/");
  const bySection = Object.fromEntries(report.rows.filter((r) => r.includes("Puntas de micropipeta 200 µL")).map((r) => [r[0], r[3]]));
  check("Informe de consumo por sección: Biología Molecular 1 e Inmunología 2", Number(String(bySection["Biología Molecular"]).replace(",", ".")) === 1 && Number(String(bySection["Inmunología"]).replace(",", ".")) === 2, JSON.stringify(bySection));

  // 6. Traslado físico desde Inventario
  await page.goto(`${BASE}/inventario`);
  await page.getByRole("button", { name: /Trasladar EuroArray HPV/ }).click();
  const dlg = page.getByRole("dialog");
  await dlg.getByLabel("Unidad de almacenamiento").selectOption(String(fridge.id));
  await dlg.getByLabel("Ubicación o compartimento").selectOption(String(shelf3.id));
  await dlg.locator('input[name="quantity"]').fill("1");
  await dlg.locator('input[name="reason"]').fill("Reorganización del refrigerador");
  await shot("05-traslado-fisico");
  await dlg.getByRole("button", { name: "Registrar traslado" }).click();
  await dlg.waitFor({ state: "detached" });
  const euroStock = (await stock()).filter((r) => r.product === euro.id);
  check("Traslado: 3 en Estante 02 + 1 en Estante 03, sin crear ni perder stock", euroStock.length === 2 && euroStock.reduce((a, r) => a + Number(r.quantity), 0) === 4 && euroStock.some((r) => r.physical.compartment === "Estante 03" && Number(r.quantity) === 1));
  check("Traslado: las secciones autorizadas del producto no cambian", JSON.stringify((await api("GET", `/products/${euro.id}/`)).sections) === JSON.stringify([sec.BM.id]));
  await page.waitForTimeout(400);
  await shot("06-inventario-con-ruta-fisica");

  // 7. Dashboard: filtros independientes que persisten
  await page.goto(`${BASE}/?section=${sec.INM.id}&unit=${fridge.id}`);
  await page.getByText("El stock compartido se cuenta una sola vez").waitFor();
  check("Dashboard: sección + unidad combinadas", (await page.getByLabel("Sección", { exact: true }).inputValue()) === String(sec.INM.id) && (await page.getByLabel("Unidad de almacenamiento").inputValue()) === String(fridge.id));
  const dash = await api("GET", `/dashboard/?section=${sec.INM.id}&unit=${fridge.id}`);
  check("Dashboard: Inmunología en el refrigerador ve solo sus 6 unidades", Number(dash.total_units) === 6, String(dash.total_units));
  const all = await api("GET", "/dashboard/");
  check("Dashboard consolidado: suma los saldos físicos sin duplicar (4 + 6 + 97 = 107)", Number(all.total_units) === 107, String(all.total_units));
  await page.reload();
  await page.waitForLoadState("networkidle");
  check("Dashboard: los filtros se conservan tras actualizar", (await page.getByLabel("Unidad de almacenamiento").inputValue()) === String(fridge.id));
  await shot("07-dashboard-con-filtros");

  // 8. Posibles duplicados: se listan, no se fusionan
  const twin = await api("POST", "/organization/units/", { code: "REF-01-INV", name: "Refrigerador 01", equipment_type: "fridge", node: p1.id, usage_mode: "exclusive", sections: [sec.BM.id], purpose: "reagents" });
  await page.goto(`${BASE}/organizacion/unidades`);
  await page.getByRole("button", { name: "Revisar posibles duplicados" }).click();
  await page.getByRole("dialog", { name: "Posibles duplicados" }).waitFor();
  await shot("08-revision-de-duplicados");
  check("Duplicados: el par se lista y ambas unidades siguen activas", (await api("GET", "/organization/units/?is_active=true")).filter((u) => u.name === "Refrigerador 01").length === 2);
  await page.getByRole("button", { name: "Son lugares distintos" }).click();
  await page.getByText("No quedan pares por revisar.").waitFor();
  check("Duplicados: «Son lugares distintos» retira el par de la revisión", (await api("GET", "/organization/duplicates/")).length === 0);
  await page.keyboard.press("Escape");
  // Desactivar con contenido: se impide con una explicación.
  const blocked = await page.request.fetch(`${BASE}/api/organization/units/${store.id}/`, { method: "PATCH", data: { is_active: false }, headers: { "X-CSRFToken": await csrf(), Referer: BASE + "/" } });
  check("Desactivación: una unidad con existencias no se puede desactivar", blocked.status() === 400 && (await blocked.json()).reason === "has_contents");
  void twin;

  // 9. «Acerca de»
  await page.waitForTimeout(4500); // deja desaparecer los avisos emergentes antes de las capturas
  check("Barra lateral: versión discreta que coincide con el servidor", (await page.locator('[data-testid="sidebar-version"]').innerText()) === `BK-LabStock · v${(await api("GET", "/about/")).version}`);
  await page.getByRole("button", { name: "Acerca de", exact: true }).click();
  const about = page.getByRole("dialog");
  await about.waitFor();
  const aboutText = await about.innerText();
  check("Acerca de: identidad, autoría y colaboración de IA", ["BK-LabStock", "Laboratory Inventory & Sample Management", "Sistema integral de gestión de laboratorios", "TM. Jorge Pincheira Torres", "ChatGPT — OpenAI", "Claude — Anthropic", "Diseñado en Chile", "Desarrollado por profesionales de laboratorio, para laboratorios."].every((t) => aboutText.includes(t)));
  const repo = about.getByRole("link", { name: /Repositorio oficial/ });
  check("Acerca de: el repositorio abre en una pestaña nueva de forma segura", (await repo.getAttribute("href")) === "https://github.com/jpincheira/BK-LabStock" && (await repo.getAttribute("target")) === "_blank" && (await repo.getAttribute("rel")).includes("noopener"));
  check("Acerca de: sin archivo de licencia en el repositorio no se muestra el enlace", (await about.getByRole("link", { name: /Licencia/ }).count()) === 0);
  await shot("09-acerca-de");
  await about.getByRole("button", { name: "Información técnica" }).click();
  await about.getByRole("button", { name: "Buscar actualizaciones" }).click();
  await about.locator('[role="status"]', { hasText: /última versión|nueva versión disponible|No fue posible comprobar/ }).waitFor({ timeout: 20000 });
  check("Acerca de: «Buscar actualizaciones» informa un estado sin errores", true, (await about.locator('[role="status"]').first().innerText()).trim());
  await page.evaluate(() => document.documentElement.classList.add("dark"));
  await page.waitForTimeout(300);
  await shot("10-acerca-de-oscuro-con-informacion-tecnica");
  await page.setViewportSize({ width: 390, height: 844 });
  await page.waitForTimeout(300);
  const box = await about.locator(".card").boundingBox();
  check("Acerca de: en un teléfono la ventana cabe completa, sin desbordamiento horizontal", box.x >= 0 && box.x + box.width <= 390 && (await about.evaluate((el) => el.scrollWidth <= el.clientWidth + 1)));
  await shot("11-acerca-de-movil");
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.evaluate(() => document.documentElement.classList.remove("dark"));
  await page.keyboard.press("Escape");
  await about.waitFor({ state: "detached" });
  check("Acerca de: se cierra con Escape", true);
  check("Sin errores de JavaScript en consola", errors.length === 0, errors.slice(0, 3).join(" | "));
} catch (e) {
  check("Ejecución completa del recorrido", false, String(e).slice(0, 400));
  await page.screenshot({ path: `${SHOTS}/error.png` }).catch(() => {});
}
await browser.close();
console.log(failed ? `\n${failed} verificación(es) fallida(s)` : "\nTodas las verificaciones pasaron");
process.exit(failed ? 1 : 0);
