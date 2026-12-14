// Prueba de extremo a extremo: recorre los flujos principales en un navegador real.
// Uso: BASE_URL=http://127.0.0.1:5173 node e2e/smoke.mjs  (requiere una base de datos vacía y `seed_demo` disponible)
import { execSync } from "node:child_process";
import { mkdirSync } from "node:fs";
import { createHmac } from "node:crypto";
import { createRequire } from "node:module";

const { chromium } = createRequire(import.meta.url)("playwright");

const BASE = process.env.BASE_URL || "http://127.0.0.1:5173";
const SEED = process.env.SEED_CMD; // comando que carga los datos de demostración
const SHOTS = process.env.SHOTS_DIR || "e2e/screenshots";
const PASSWORD = "Prueba-E2E-" + Math.random().toString(36).slice(2, 10);
mkdirSync(SHOTS, { recursive: true });

let failed = 0;
const check = (name, ok, extra = "") => { console.log(`${ok ? "PASS" : "FAIL"}  ${name}${extra ? "  — " + extra : ""}`); if (!ok) failed++; };

// Para probar HTTPS con un nombre interno: CHROMIUM_ARGS="--host-resolver-rules=MAP inventario.bklab.test 127.0.0.1"
// e IGNORE_HTTPS_ERRORS=1 (la validez del certificado se comprueba aparte con scripts/healthcheck.sh).
const browser = await chromium.launch({ executablePath: process.env.CHROME_PATH || undefined, args: (process.env.CHROMIUM_ARGS || "").split("||").filter(Boolean) });
// El navegador usa la zona horaria del laboratorio (la misma TZ del servidor); si no, cerca de medianoche
// la fecha "de hoy" del navegador y la del servidor difieren y se rechazan fechas como "futuras".
const page = await browser.newPage({ ignoreHTTPSErrors: !!process.env.IGNORE_HTTPS_ERRORS, timezoneId: process.env.BROWSER_TZ || "America/Santiago", viewport: { width: 1440, height: 900 }, deviceScaleFactor: Number(process.env.DSF || 1) });
// Tras navegar, esperar a que terminen las cargas iniciales: evita interactuar con una pantalla que aún
// reemplazará su estado con los datos recibidos (fallas intermitentes en equipos lentos).
const _goto = page.goto.bind(page);
page.goto = async (url, opts) => { const r = await _goto(url, opts); await page.waitForLoadState("networkidle").catch(() => {}); return r; };
const errors = [];
page.on("pageerror", (e) => errors.push(String(e)));
page.on("console", (m) => { if (m.type() === "error" && !/status of (400|401|403|409)/.test(m.text())) errors.push(`${m.text()} ${m.location()?.url ?? ""}`.trim()); });
const shot = (n) => page.screenshot({ path: `${SHOTS}/${n}.png` });
// TOTP (RFC 6238) para simular la aplicación del teléfono.
const totp = (secret, offset = 0) => {
  const alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567";
  let bits = ""; for (const ch of secret.toUpperCase()) bits += alphabet.indexOf(ch).toString(2).padStart(5, "0");
  const key = Buffer.from(bits.match(/.{8}/g).map((b) => parseInt(b, 2)));
  const msg = Buffer.alloc(8); msg.writeBigUInt64BE(BigInt(Math.floor(Date.now() / 1000 / 30) + offset));
  const h = createHmac("sha1", key).update(msg).digest(); const o = h[h.length - 1] & 15;
  return String((h.readUInt32BE(o) & 0x7fffffff) % 1e6).padStart(6, "0");
};
const text = (sel) => page.locator(sel).first().innerText();

try {
// 1. Asistente inicial
await page.goto(BASE);
await page.getByText("Configuración inicial").waitFor();
await page.fill('input[name="lab_name"]', "Laboratorio Demo");
await page.fill('input[name="username"]', "admin.e2e");
await page.fill('input[name="email"]', "admin@example.com");
await page.fill('input[name="password"]', "corta");
await page.fill('input[name="password2"]', "corta");
await page.click('button[type="submit"]');
await page.getByRole("alert").waitFor();
check("El asistente rechaza contraseñas débiles", (await text('[role="alert"]')).includes("password"));
await page.fill('input[name="password"]', PASSWORD);
await page.fill('input[name="password2"]', PASSWORD);
await shot("01-asistente");
await page.click('button[type="submit"]');
await page.getByRole("heading", { name: "Dashboard" }).waitFor();
check("El asistente crea al administrador e inicia sesión", true);
await page.getByRole("dialog", { name: "Asistente de puesta en marcha" }).waitFor();
check("Se abre el asistente de puesta en marcha (institución, secciones, correo, respaldos, datos)", true);
await shot("01b-puesta-en-marcha");
await page.getByRole("button", { name: "Omitir asistente" }).click();
await page.getByRole("dialog", { name: /Recorrido/ }).waitFor();
check("Recorrido guiado de bienvenida para el usuario nuevo", true);
await page.getByRole("button", { name: "Omitir", exact: true }).click();
const csrf = async () => (await page.context().cookies()).find((c) => c.name === "csrftoken")?.value ?? "";
const apiPut = async (path, data) => page.request.put(`${BASE}/api${path}`, { data, headers: { "X-CSRFToken": await csrf(), Referer: BASE + "/" } });
// El resto del recorrido usa cuentas nuevas: se desactivan los recorridos para no tapar la pantalla.
check("Personalización por API: desactivar recorridos", (await apiPut("/personalization/", { tours_enabled: false })).ok());

if (SEED) execSync(SEED, { stdio: "inherit" });

// 2. Dashboard con datos reales
await page.reload();
await page.getByText("Productos activos").waitFor();
await page.waitForTimeout(800);
const kpi = async (label) => (await page.locator(".card", { hasText: label }).first().locator(".text-2xl").innerText()).trim();
check("Dashboard: productos activos = 7", (await kpi("Productos activos")) === "7", await kpi("Productos activos"));
check("Dashboard: lotes vencidos con stock = 1", (await kpi("Lotes vencidos con stock")) === "1");
check("Dashboard: lotes sin liberar = 1", (await kpi("Lotes sin liberar")) === "1");
await shot("02-dashboard");

// 3. Persistencia de filtros (recarga y navegación)
await page.selectOption('select[aria-label="Sección"]', { label: "Microbiología" });
await page.waitForTimeout(500);
await page.reload();
await page.getByText("Productos activos").waitFor();
check("Filtro del dashboard persiste tras recargar", (await page.locator('select[aria-label="Sección"] option:checked').innerText()) === "Microbiología");
await page.click('a[href="/inventario"]');
await page.getByRole("heading", { name: "Inventario" }).waitFor();
await page.click('a[href="/"]');
await page.getByText("Productos activos").waitFor();
check("Filtro del dashboard persiste tras navegar", (await page.locator('select[aria-label="Sección"] option:checked').innerText()) === "Microbiología");
await page.selectOption('select[aria-label="Sección"]', "");

// 4. Crear un producto
await page.click('a[href="/productos"]');
await page.getByRole("heading", { name: "Catálogo de reactivos" }).waitFor();
await page.getByRole("button", { name: "Nuevo producto" }).click();
await page.fill('input[name="internal_code"]', "E2E-001");
await page.fill('input[name="name"]', "Reactivo de prueba E2E");
await page.selectOption('select[name="unit"]', { label: "Kit" });
await page.fill('input[name="min_stock"]', "2");
await page.fill('input[name="manufacturer_barcode"]', "07809999000014");
await page.getByRole("button", { name: "Guardar" }).click();
await page.getByText("Cambios guardados.").waitFor();
await page.fill('input[aria-label="Buscar"]', "E2E-001");
await page.getByText("Reactivo de prueba E2E").waitFor();
check("Producto creado y visible en el catálogo", true);
await shot("03-catalogo");

// 4b. Marcas, proveedores y catálogo integrados (versión 1.2.0)
const pick = async (name, label) => {
  await page.click(`button[name="${name}"]`);
  await page.fill('input[aria-label="Buscar opción"]', label);
  await page.getByRole("listbox").getByRole("option", { name: label, exact: false }).first().click();
  if (await page.locator('input[aria-label="Buscar opción"]').count()) await page.keyboard.press("Escape");
};
await page.click('a[href="/marcas"]');
await page.getByRole("heading", { name: "Marcas" }).waitFor();
await page.getByRole("button", { name: "Nueva marca" }).click();
await page.fill('input[name="name"]', "Illumina");
await page.fill('input[name="country"]', "Estados Unidos");
await page.getByRole("button", { name: "Guardar" }).click();
await page.getByText("Cambios guardados.").waitFor();
await page.getByRole("button", { name: "Nueva marca" }).click();
await page.fill('input[name="name"]', "  ILLUMINA ");
await page.getByRole("button", { name: "Guardar" }).click();
await page.getByText(/Ya existe la marca/).waitFor();
check("Marcas: se crea una marca y se rechaza el duplicado (mayúsculas y espacios)", true);
await page.getByRole("button", { name: "Cancelar" }).click();
await page.click('a[href="/proveedores"]');
await page.getByRole("heading", { name: "Proveedores" }).waitFor();
await page.locator("tbody tr", { hasText: "Proveedor Demo Diagnóstica SpA" }).getByRole("button", { name: "Editar" }).click();
await pick("brands", "Illumina");
await page.click('button[name="brands"]');
await page.fill('input[aria-label="Buscar opción"]', "QIAGEN");
await page.getByRole("button", { name: /Crear la marca «QIAGEN»/ }).click();
await page.getByText(/Marca «QIAGEN» creada/).waitFor();
await page.getByRole("button", { name: "Guardar" }).click();
await page.getByText("Cambios guardados.").waitFor();
await page.locator("tbody tr", { hasText: "Insumos Demo Ltda." }).getByRole("button", { name: "Editar" }).click();
await pick("brands", "QIAGEN");
await Promise.all([
  page.waitForResponse((r) => /\/api\/suppliers\/\d+\/$/.test(r.url()) && r.request().method() !== "GET"),
  page.getByRole("button", { name: "Guardar" }).click(),
]);
const supRow = await page.locator("tbody tr", { hasText: "Proveedor Demo Diagnóstica SpA" }).innerText();
check("Proveedores: varias marcas por proveedor (columna «Marcas comercializadas»)", supRow.includes("Illumina") && supRow.includes("QIAGEN"), supRow);
const qiagen = (await (await page.request.get(`${BASE}/api/brands/?search=QIAGEN`)).json()).results[0];
check("Una misma marca con varios proveedores", qiagen.supplier_names.length === 2, JSON.stringify(qiagen.supplier_names));
await shot("03b-proveedores-marcas");

await page.click('a[href="/listas"]');
await page.getByRole("heading", { name: "Equipos", exact: true }).waitFor();
const equiposSection = page.locator("section", { has: page.getByRole("heading", { name: "Equipos", exact: true }) });
await equiposSection.getByRole("button", { name: "Agregar equipo" }).click();
await page.fill('input[name="label"]', "NovaSeq 6000");
await page.getByRole("button", { name: "Guardar" }).click();
await page.getByText("NovaSeq 6000").waitFor();
check("Categorías y listas: agregar un equipo", true);
await shot("03c-listas");

await page.click('a[href="/productos"]');
await page.getByRole("heading", { name: "Catálogo de reactivos" }).waitFor();
await page.getByRole("button", { name: "Nuevo producto" }).click();
check("Formulario: sin Fabricante, Criticidad, temperaturas mínima/máxima, punto ni tiempo de reposición",
  (await page.locator('[name="manufacturer"], [name="criticality"], [name="temp_min"], [name="temp_max"], [name="reorder_point"], [name="lead_time_days"]').count()) === 0);
await page.fill('input[name="internal_code"]', "E2E-NGS");
await page.fill('input[name="name"]', "Kit de secuenciación E2E");
await page.selectOption('select[name="unit"]', { label: "Kit" });
await pick("brand", "Illumina");
await page.click('button[name="suppliers"]');
const supOptions = await page.getByRole("listbox").getByRole("option").allInnerTexts();
check("Marca primero: solo se ofrecen los proveedores que la comercializan", supOptions.length === 1 && supOptions[0].includes("DemoDiag"), JSON.stringify(supOptions));
await page.getByRole("listbox").getByRole("option").first().click();
if (await page.locator('input[aria-label="Buscar opción"]').count()) await page.keyboard.press("Escape");
const prefHint = await page.locator("label", { has: page.locator('button[name="preferred_supplier"]') }).last().innerText();
check("Proveedor preferente y tiempo de reposición del proveedor", prefHint.includes("DemoDiag") && prefHint.includes("15 días"), prefHint);
await pick("storage_temperature", "2 a 8");
await pick("equipment", "NovaSeq 6000");
await pick("equipment", "MiSeq");
await pick("methodologies", "Secuenciación NGS");
await page.getByRole("button", { name: "Guardar" }).click();
await page.getByText("Cambios guardados.").waitFor();
const ngs = (await (await page.request.get(`${BASE}/api/products/?search=E2E-NGS`)).json()).results[0];
check("Reactivo con marca, proveedor preferente, temperatura, 2 equipos y metodología",
  ngs.brand_name === "Illumina" && ngs.supplier_details[0].is_preferred && ngs.storage_temperature_label === "2 a 8 °C" && ngs.equipment_labels.length === 2 && ngs.methodology_labels.length === 1, JSON.stringify(ngs));
await page.getByRole("button", { name: "Nuevo producto" }).click();
await pick("suppliers", "InsuDemo");
await page.click('button[name="brand"]');
const brandOptions = await page.getByRole("listbox").getByRole("option").allInnerTexts();
check("Proveedor primero: solo se ofrecen sus marcas", brandOptions.some((b) => b.includes("QIAGEN")) && !brandOptions.some((b) => b.includes("Illumina")), JSON.stringify(brandOptions));
await page.keyboard.press("Escape");
check("Escape cierra la lista sin cerrar el formulario", await page.getByRole("button", { name: "Cancelar" }).isVisible());
await page.getByRole("button", { name: "Cancelar" }).click();
await shot("03d-catalogo-relaciones");

// 5. Ingreso por escaneo de códigos de barras (borrador → revisión → confirmación)
const iso = (d) => new Date(Date.now() + d * 864e5).toLocaleDateString("sv-SE");
const yymmddIn = (days) => { const x = new Date(Date.now() + days * 864e5); return String(x.getFullYear()).slice(2) + String(x.getMonth() + 1).padStart(2, "0") + String(x.getDate()).padStart(2, "0"); };
const scanIn = async (code, gsThen) => {
  await page.locator('input[name="scan"]').fill(code);
  if (gsThen) { await page.keyboard.press("Control+BracketRight"); await page.keyboard.type(gsThen); }
  await page.keyboard.press("Enter");
  await page.waitForTimeout(900); // más que la ventana de doble lectura del lector (700 ms)
};
await page.click('a[href="/ingresos"]');
await page.getByRole("button", { name: "Registrar ingreso" }).first().click();
await page.waitForURL(/\/ingresos\/recepcion\/\d+/);
await page.selectOption('select[name="section"]', { label: "Biología Molecular" });
await page.waitForTimeout(600);
await page.selectOption('select[name="default_location"]', { label: "BM-REF01 · Refrigerador 01" });
await page.fill('input[name="document_number"]', "F-E2E-1");
await page.locator('input[name="document_number"]').blur();
await page.waitForTimeout(400);
check("Recepción: el campo de escaneo tiene el foco", await page.locator('input[name="scan"]').evaluate((el) => el === document.activeElement));
// GS1 DataMatrix con separador FNC1 enviado como Ctrl+] (como lo hace un lector USB)
await scanIn(`]d20107809999000014${"17" + yymmddIn(20)}10E2E-PRONTO`);
await page.locator('[data-testid="scan-feedback"]').getByText(/(Reconocido|Revise): Reactivo de prueba E2E/).waitFor();
check("Escaneo GS1 reconocido con confirmación visual", true);
await scanIn(`]d20107809999000014${"17" + yymmddIn(20)}10E2E-PRONTO`);
await scanIn(`0107809999000014${"17" + yymmddIn(300)}10E2E-TARDE`, "91INTERNO");
const rxRows = page.locator('[data-testid="reception-table"] tbody tr');
check("Mismo lote se agrupa y lote distinto crea otra fila", (await rxRows.count()) === 2 && (await rxRows.first().innerText()).includes("E2E-PRONTO"), await rxRows.first().innerText());
for (let i = 0; i < 4; i++) { await rxRows.nth(1).getByRole("button", { name: "Aumentar cantidad" }).click(); await page.waitForTimeout(250); }
await scanIn(`]d20107809999000014${"17" + yymmddIn(20)}10E2E-PRONTO`);
check("Tercer escaneo suma una unidad", (await text('[data-testid="count-Escaneos"]')) === "4");
await page.getByRole("button", { name: "Deshacer último escaneo" }).click();
await page.waitForTimeout(500);
check("Deshacer último escaneo", (await text('[data-testid="count-Escaneos"]')) === "3" && (await rxRows.first().innerText()).includes("2"));
// Código desconocido: ventana con opciones; se cancela la lectura
await scanIn("XYZ-DESCONOCIDO-9");
await page.getByRole("dialog", { name: "Código no reconocido" }).waitFor();
check("Código no reconocido abre la ventana de identificación", true);
await page.getByRole("button", { name: "Cancelar la lectura" }).click();
await page.waitForTimeout(500);
// Código ambiguo sin separadores (ejemplo real 1): se ofrecen las interpretaciones
await scanIn("010880613210152110H731B17270726");
await page.getByRole("dialog", { name: "Producto no reconocido" }).waitFor();
check("Producto no reconocido muestra lo extraído del código", (await text('[role="dialog"]')).includes("08806132101521"));
await page.keyboard.press("Escape");
await page.waitForTimeout(300);
check("Producto no reconocido queda marcado en la tabla", (await rxRows.count()) === 3 && (await rxRows.nth(2).innerText()).includes("no reconocido"), await rxRows.nth(2).innerText());
await rxRows.nth(2).getByRole("button", { name: "Eliminar fila" }).click();
await page.getByRole("dialog", { name: "Confirmar" }).getByRole("button", { name: "Sí, continuar" }).click();
await page.waitForTimeout(500);
await page.reload();
await page.locator('[data-testid="reception-table"]').waitFor();
await page.waitForTimeout(500);
check("Borrador recuperado tras recargar la página", (await rxRows.count()) === 2 && (await text('[data-testid="count-Unidades"]')) === "7");
await shot("04-ingreso-escaneo");
await page.locator("main").getByRole("button", { name: "Confirmar ingreso" }).first().click();
await page.getByRole("dialog", { name: "Resumen de la recepción" }).waitFor();
await shot("04b-resumen-ingreso");
await page.getByRole("dialog").getByRole("button", { name: "Confirmar ingreso" }).dblclick();
await page.getByText(/Ingreso confirmado el/).waitFor();
const confirmed = await (await page.request.get(`${BASE}/api/lots/?search=E2E-PRONTO`)).json();
check("Ingreso por escaneo confirmado una sola vez (doble clic)", confirmed.results.length === 1 && Number(confirmed.results[0].total) === 2, JSON.stringify(confirmed.results.map((l) => l.total)));

// 6. Consumo por código: producto ambiguo → selección; FEFO; duplicado
await page.click('a[href="/consumos"]');
await page.locator('input[name="code"]').waitFor();
await page.waitForTimeout(600);
const scan = async (code) => { await page.fill('input[name="code"]', code); await page.keyboard.press("Enter"); };
await scan("07809999000014");
await page.getByText("Seleccione el lote").waitFor();
check("Código ambiguo: solicita seleccionar lote", (await page.locator('[role="dialog"] tbody tr').count()) === 2);
check("El lote recomendado (FEFO) aparece primero", (await page.locator('[role="dialog"] tbody tr').first().innerText()).includes("E2E-PRONTO"));
await page.locator('[role="dialog"] tbody tr').nth(1).getByRole("button", { name: "Descontar" }).click();
await page.getByText("Advertencia de rotación (FEFO)").waitFor();
await shot("05-advertencia-fefo");
check("Advertencia FEFO muestra el lote recomendado", (await text('[role="dialog"]')).includes("E2E-PRONTO"));
await page.getByRole("button", { name: "Usar lote recomendado" }).click();
await page.locator('[data-testid="scan-feedback"]').waitFor();
check("Consumo del lote recomendado", (await text('[data-testid="scan-feedback"]')).includes("E2E-PRONTO"), await text('[data-testid="scan-feedback"]'));

// Escaneo GS1 inequívoco del mismo lote, inmediatamente: advertencia de duplicado
const d = new Date(Date.now() + 20 * 864e5);
const yymmdd = String(d.getFullYear()).slice(2) + String(d.getMonth() + 1).padStart(2, "0") + String(d.getDate()).padStart(2, "0");
await scan(`010780999900001417${yymmdd}10E2E-PRONTO`);
await page.getByText("Posible escaneo duplicado").waitFor();
check("GS1 reconocido y escaneo duplicado detectado", true);
await page.getByRole("button", { name: "Sí, descontar otra vez" }).click();
await page.getByText(/Saldo en BM-REF01: 0/).waitFor();
check("Segundo descuento confirmado deja saldo 0", true);
await page.waitForTimeout(3500);
await scan(`010780999900001417${yymmdd}10E2E-PRONTO`);
await page.getByText(/sin existencias disponibles|Stock insuficiente/).waitFor();
check("Sin stock: el consumo se rechaza (nunca negativo)", true);
await scan("L-NO-EXISTE");
await page.getByText(/Código no reconocido/).waitFor();
check("Código desconocido informa un error comprensible", true);
// Lote en cuarentena (PCR2402 de los datos demo)
await scan("(01)07800000000017(10)PCR2402");
await page.getByText(/En cuarentena.*no puede\s+consumirse/).waitFor();
check("Lote en cuarentena bloqueado", true);
check("Lista de sesión muestra 2 consumos", (await page.getByText("Consumos de esta sesión (2)").count()) === 1);
await shot("06-consumos");

// 7. Lote vencido bloqueado para consumo rutinario
await scan("AG-0398-inexistente");
await page.waitForTimeout(300);
const lots = await page.request.get(`${BASE}/api/lots/?search=AG-0398`);
const expired = (await lots.json()).results[0];
await scan(expired.internal_code);
await page.getByText(/venció el/).waitFor();
check("Lote vencido bloqueado para consumo rutinario", true);

// 8. Movimientos y reversión
await page.click('a[href="/movimientos"]');
await page.getByRole("heading", { name: "Movimientos" }).waitFor();
await page.locator("tbody tr").first().getByRole("button", { name: "Revertir movimiento" }).click();
await page.fill('textarea[name="justification"]', "Prueba E2E de reversión");
await page.getByRole("button", { name: "Revertir", exact: true }).click();
await page.getByText("Movimiento revertido").waitFor();
await page.waitForTimeout(500);
check("Reversión genera movimiento compensatorio", (await page.locator("tbody tr").first().innerText()).includes("Reversión"));
await shot("07-movimientos");

// 9. Liberación de lote
await page.click('a[href="/lotes"]');
await page.getByRole("heading", { name: "Lotes y vencimientos" }).waitFor();
await page.fill('input[aria-label="Buscar"]', "PCR2402");
await page.locator("tbody tr", { hasText: "PCR2402" }).getByRole("button", { name: "Cambiar estado de calidad" }).click();
await page.selectOption('select[name="status"]', "approved");
await page.getByRole("button", { name: "Confirmar cambio" }).click();
await page.getByText("Estado del lote actualizado.").waitFor();
await page.waitForTimeout(500);
check("Lote liberado queda Aprobado", (await page.locator("tbody tr", { hasText: "PCR2402" }).innerText()).includes("Aprobado"));
await page.locator("tbody tr", { hasText: "PCR2402" }).getByRole("button", { name: "Trazabilidad" }).click();
await page.getByText("Movimientos (1)").waitFor();
check("Trazabilidad del lote disponible", true);
await shot("08-lotes-trazabilidad");
await page.keyboard.press("Escape");

// 9b. Fase 3: transferencia completa
await page.click('a[href="/transferencias"]');
await page.getByRole("heading", { name: "Transferencias" }).waitFor();
await page.getByRole("button", { name: "Nueva transferencia" }).click();
await page.selectOption('select[name="origin"]', { label: "Biología Molecular" });
await page.selectOption('select[name="dest"]', { label: "Bodega central" });
await page.waitForTimeout(600);
const opt = await page.locator('select[aria-label="Existencia"] option', { hasText: "E2E-TARDE" }).first().getAttribute("value");
await page.selectOption('select[aria-label="Existencia"]', opt);
await page.fill('input[aria-label="Cantidad"]', "2");
await page.getByRole("button", { name: "Solicitar transferencia" }).click();
await page.getByText(/Transferencia TRF-\d+ solicitada/).waitFor();
const step = async (button, toastText) => {
  await page.locator("tbody tr").first().locator("button.font-mono").click();
  await page.getByRole("button", { name: button, exact: true }).click();
  await page.getByText(toastText).waitFor();
  await page.waitForTimeout(400);
};
await step("Aprobar", "Transferencia aprobada.");
await step("Despachar", /en tránsito/);
const stockOf = async (search) => (await (await page.request.get(`${BASE}/api/stock/?search=${search}`)).json()).results;
check("En tránsito: el stock salió del origen y aún no está en destino", (await stockOf("E2E-TARDE")).reduce((a, r) => a + Number(r.quantity), 0) === 3);
await page.locator("tbody tr").first().locator("button.font-mono").click();
await page.selectOption('select[aria-label="Ubicación de destino"]', { label: "BOD-EST01 · Estantería A" });
await shot("13-transferencia");
await page.getByRole("button", { name: "Confirmar recepción" }).click();
await page.getByText("Transferencia recibida.").waitFor();
const after = await stockOf("E2E-TARDE");
check("Transferencia recibida: 3 en origen + 2 en destino", after.length === 2 && after.reduce((a, r) => a + Number(r.quantity), 0) === 5, JSON.stringify(after.map((r) => [r.location_code, r.quantity])));

// 9c. Inventario físico con ajuste
await page.click('a[href="/inventario-fisico"]');
await page.getByRole("heading", { name: "Inventario físico" }).waitFor();
await page.getByRole("button", { name: "Nuevo inventario" }).click();
await page.selectOption('select[name="section"]', { label: "Hematología" });
await page.uncheck('input[name="blind"]');
await page.getByRole("button", { name: "Iniciar conteo" }).click();
await page.getByText(/Inventario físico INV-\d+/).waitFor();
const rows = page.locator('[role="dialog"] tbody tr');
const n = await rows.count();
for (let i = 0; i < n; i++) {
  const row = rows.nth(i);
  const expected = Number((await row.locator("td").nth(2).innerText()).replace(",", "."));
  const lot = await row.getAttribute("data-lot");
  await row.locator('input[aria-label="Conteo"]').fill(String(lot === "ED5520" ? expected - 1 : expected));
  await row.locator('input[aria-label="Conteo"]').blur();
  await page.waitForTimeout(350);
}
await page.locator('[role="dialog"] tr[data-lot="ED5520"] input[aria-label="Justificación"]').fill("Rack dañado descartado sin registrar");
await page.locator('[role="dialog"] tr[data-lot="ED5520"] input[aria-label="Justificación"]').blur();
await page.waitForTimeout(400);
await shot("14-inventario-fisico");
await page.getByRole("button", { name: "Finalizar conteo" }).click();
await page.getByText("Conteo finalizado y enviado a aprobación.").waitFor();
await page.getByRole("button", { name: "Aprobar y ajustar" }).click();
await page.getByText(/Inventario aprobado/).waitFor();
check("Inventario físico: ajuste aplicado (ED5520 5 → 4)", Number((await stockOf("ED5520"))[0].quantity) === 4);
await page.keyboard.press("Escape");

// 9d. Reactivo abierto y uso parcial
await page.click('a[href="/abiertos"]');
await page.getByRole("heading", { name: "Reactivos abiertos" }).waitFor();
await page.getByRole("button", { name: "Registrar apertura" }).click();
await page.locator('[role="dialog"] select').first().selectOption({ label: "Hematología" });
await page.waitForTimeout(600);
const hc = await page.locator('select[name="balance"] option', { hasText: "HC7781" }).first().getAttribute("value");
await page.selectOption('select[name="balance"]', hc);
await page.fill('input[name="initial_amount"]', "5");
await page.fill('input[name="amount_unit"]', "mL");
await page.locator('[role="dialog"] button[type="submit"]').click();
await page.getByText(/Reactivo abierto registrado como AB-\d+/).waitFor();
await page.getByRole("button", { name: "Registrar uso" }).first().click();
await page.fill('input[name="amount"]', "1.5");
await page.locator('[role="dialog"]').getByRole("button", { name: "Registrar uso" }).click();
await page.getByText("Uso registrado.").waitFor();
await page.waitForTimeout(500);
check("Reactivo abierto: remanente 3,5 de 5 mL", (await page.locator("tbody tr").first().innerText()).includes("3,5 / 5 mL"), await page.locator("tbody tr").first().innerText());
await shot("15-reactivos-abiertos");

// 9e. Notificaciones y etiquetas
await page.click('a[href="/notificaciones"]');
await page.getByRole("heading", { name: "Notificaciones" }).waitFor();
await page.getByRole("button", { name: "Actualizar ahora" }).click();
await page.getByText(/alerta\(s\) nueva\(s\)/).waitFor();
await page.getByText(/Reactivo vencido con existencias/).first().waitFor();
check("Alertas generadas (vencidos, por vencer)", true);
await page.waitForTimeout(400);
await shot("16-notificaciones");
const anyLot = (await (await page.request.get(`${BASE}/api/lots/?search=E2E-TARDE`)).json()).results[0];
const pdf = await page.request.get(`${BASE}/api/labels/?lots=${anyLot.id}&copies=2`);
check("Etiquetas: PDF generado", pdf.status() === 200 && (await pdf.body()).subarray(0, 4).toString() === "%PDF");

// 9f. Solicitud de compra → aprobación → orden de compra → recepción contra la orden (versión 1.3.0)
// Regla de aprobación creada como lo haría un administrador: el propio administrador aprueba Biología Molecular
// (con autoaprobación habilitada solo en esta regla, porque la prueba usa un único usuario).
const apiPost = async (path, data) => page.request.post(`${BASE}/api${path}`, { data, headers: { "X-CSRFToken": await csrf(), Referer: BASE + "/" } });
const meE2E = await (await page.request.get(`${BASE}/api/auth/me/`)).json();
const bmSec = (await (await page.request.get(`${BASE}/api/sections/?search=Biología`)).json()).results[0];
const ruleRes = await apiPost("/approval-rules/", { name: "E2E Biología Molecular", level: 1, mode: "any", sections: [bmSec.id], approver_users: [meE2E.id], allow_self_approval: true });
check("Flujos de aprobación: regla creada", ruleRes.status() === 201, String(ruleRes.status()));
await page.click('a[href="/mis-solicitudes"]');
await page.getByRole("heading", { name: "Mis solicitudes de compra" }).waitFor();
await page.getByRole("button", { name: "Nueva solicitud" }).click();
await page.selectOption('select[name="section"]', { label: "Biología Molecular" });
await page.fill('textarea[name="justification"]', "Reposición por consumo de la semana");
await page.locator('[data-line="0"] button[aria-label="Producto"]').click();
await page.fill('input[aria-label="Buscar opción"]', "DEMO-0001");
await page.getByRole("listbox").getByRole("option", { name: "DEMO-0001", exact: false }).first().click();
await page.locator('[data-line="0"] input[aria-label="Cantidad"]').fill("2");
await page.getByRole("button", { name: "Enviar para aprobación" }).click();
await page.getByText(/Solicitud SC-\d{4}-\d{4} enviada a aprobación/).waitFor();
await page.waitForURL(/\/solicitudes\/\d+/);
await page.getByRole("heading", { name: /Solicitud de compra SC-/ }).waitFor();
const badgeText = await page.locator('a[href="/solicitudes-por-aprobar"]').innerText();
check("Menú: contador de solicitudes por aprobar", /1/.test(badgeText), badgeText);
await shot("17a-solicitud-detalle");
await page.getByRole("button", { name: "Aprobar solicitud" }).click();
await page.getByRole("button", { name: "Confirmar aprobación" }).click();
await page.getByText("Solicitud aprobada.").waitFor();
await page.click('a[href="/solicitudes-aprobadas"]');
await page.getByRole("heading", { name: "Solicitudes aprobadas" }).waitFor();
await page.getByRole("button", { name: "Generar orden de compra" }).first().click();
await page.getByRole("dialog").getByRole("checkbox").first().check();
await page.selectOption('[role="dialog"] select[name="supplier"]', { label: "DemoDiag" });
await page.getByRole("button", { name: /Crear orden con 1 producto/ }).click();
await page.getByText(/Orden OC-\d+ creada/).waitFor();
await page.click('a[href="/ordenes"]');
await page.getByRole("heading", { name: "Órdenes de compra" }).waitFor();
await page.locator("tbody tr").first().locator("button.font-mono").click();
await page.getByRole("button", { name: "Enviar a aprobación" }).click();
await page.getByText("Orden enviada a aprobación.").waitFor();
await page.getByRole("button", { name: "Aprobar", exact: true }).click();
await page.getByText("Orden aprobada.").waitFor();
await shot("17-orden-compra");
const ocPdf = await page.request.get(`${BASE}/api/purchase-orders/1/pdf/`);
check("Orden de compra: PDF generado", ocPdf.status() === 200 && (await ocPdf.body()).subarray(0, 4).toString() === "%PDF");
await page.keyboard.press("Escape");
await page.click('a[href="/ingresos"]');
await page.getByRole("heading", { name: "Ingresos" }).waitFor();
await page.getByRole("button", { name: "Registrar ingreso" }).first().click();
await page.waitForURL(/\/ingresos\/recepcion\/\d+/);
await page.selectOption('select[name="section"]', { label: "Biología Molecular" });
await page.waitForTimeout(500);
await page.selectOption('select[name="purchase_order"]', { index: 1 });
await page.waitForTimeout(500);
await page.getByRole("button", { name: "Cargar pendientes" }).click();
await page.waitForTimeout(800);
const poRow = page.locator('[data-testid="reception-table"] tbody tr').first();
check("Recepción: la orden precarga producto y cantidad pendiente", (await poRow.innerText()).includes("2"), await poRow.innerText());
await poRow.getByRole("button", { name: "Editar" }).click();
await page.fill('[role="dialog"] input[name="lot_number"]', "PCR-OC-1");
await page.fill('[role="dialog"] input[name="expiry_date"]', iso(250));
const conOpt = await page.locator('[role="dialog"] select[name="location"] option', { hasText: "BM-CON01" }).first().getAttribute("value");
await page.selectOption('[role="dialog"] select[name="location"]', conOpt);
await page.getByRole("button", { name: "Guardar cambios" }).click();
await page.waitForTimeout(600);
await page.locator("main").getByRole("button", { name: "Confirmar ingreso" }).first().click();
await page.getByRole("dialog").getByRole("button", { name: "Confirmar ingreso" }).click();
await page.getByText(/Ingreso confirmado el/).waitFor();
const order = await (await page.request.get(`${BASE}/api/purchase-orders/1/`)).json();
check("Orden de compra queda Recibida tras el ingreso", order.status === "received", order.status);

// 9g. Evaluación y liberación del lote recibido (ingresó en cuarentena)
await page.click('a[href="/calidad"]');
await page.getByRole("heading", { name: "Control de calidad" }).waitFor();
await page.getByRole("button", { name: "Nueva evaluación" }).click();
await page.waitForTimeout(600);
const evOpt = await page.locator('select[name="lot"] option', { hasText: "PCR-OC-1" }).getAttribute("value");
await page.selectOption('select[name="lot"]', evOpt);
await page.fill('input[name="methodology"]', "RT-PCR en paralelo con lote anterior");
await page.getByRole("button", { name: "Iniciar evaluación" }).click();
await page.getByText(/Evaluación iniciada/).waitFor();
await page.locator("tbody tr").first().locator("button.font-mono").click();
await page.fill('textarea[name="acceptance_criteria"]', "Diferencia de Ct ≤ 1 ciclo");
await page.fill('textarea[name="obtained_results"]', "Ct 24,1 (nuevo) / 24,3 (referencia)");
await page.fill('textarea[name="conclusion"]', "Cumple criterios de aceptación");
await page.getByRole("button", { name: "Enviar a revisión" }).click();
await page.getByText("Evaluación enviada a revisión.").waitFor();
await page.locator("tbody tr", { hasText: "Pendiente de revisión" }).first().waitFor();
await page.locator("tbody tr").first().locator("button.font-mono").click();
await shot("18-evaluacion-lote");
await page.getByRole("button", { name: "Aprobar y liberar lote" }).click();
await page.getByText("Lote liberado para consumo.").waitFor();
const released = (await (await page.request.get(`${BASE}/api/lots/?search=PCR-OC-1`)).json()).results[0];
check("Evaluación aprobada libera el lote", released.quality_status === "approved", released.quality_status);
const evPdf = await page.request.get(`${BASE}/api/quality-evaluations/1/pdf/`);
check("Evaluación de lote: informe PDF generado", evPdf.status() === 200 && (await evPdf.body()).subarray(0, 4).toString() === "%PDF");

// 9h. Fase 5: informes
await page.click('a[href="/informes"]');
await page.getByRole("heading", { name: "Informes" }).waitFor();
await page.getByText(/registro\(s\)/).first().waitFor();
check("Informe de inventario con vista previa", (await page.locator("tbody tr").count()) > 5);
await page.selectOption('select[name="report"]', "issues");
await page.getByRole("columnheader", { name: "Stock anterior" }).waitFor();
await shot("19-informes");
for (const [fmt, magic] of [["pdf", "%PDF"], ["xlsx", "PK"], ["csv", "\ufeffFecha"]]) {
  const res = await page.request.get(`${BASE}/api/reports/issues/?output=${fmt}`);
  check(`Informe de egresos exportado a ${fmt.toUpperCase()}`, res.status() === 200 && (await res.body()).toString("utf8").startsWith(magic));
}

// 9i. Estadísticas y predicción
await page.click('a[href="/estadisticas"]');
await page.getByRole("heading", { name: "Estadísticas" }).waitFor();
await page.getByText("Consumo del período").waitFor();
await page.waitForTimeout(700);
await shot("20-estadisticas");
await page.getByRole("tab", { name: "Productos (ABC/XYZ)" }).click();
await page.getByRole("columnheader", { name: "ABC" }).waitFor();
check("Estadísticas: clasificación ABC/XYZ por producto", (await page.locator("tbody tr").count()) > 3);
await page.getByRole("tab", { name: "Predicción y reposición" }).click();
await page.getByRole("columnheader", { name: "Cant. recomendada" }).waitFor();
await page.locator("tbody tr button").first().click();
check("Predicción: explicación del cálculo y confiabilidad limitada (historia insuficiente)", (await page.locator("tbody").innerText()).includes("Confiabilidad limitada") && /Consumo promedio|Sin consumo registrado/.test(await page.locator("tbody tr").first().innerText()));
await shot("21-prediccion");

// 9j. Importación masiva
await page.click('a[href="/importar"]');
await page.getByRole("heading", { name: "Importación masiva" }).waitFor();
const csvBad = "Código;Nombre;Unidad;Stock mínimo\nIMP-1;Reactivo importado uno;kit;2\nIMP-2;Reactivo importado dos;unidad-inexistente;1\n";
await page.setInputFiles('input[name="file"]', { name: "productos.csv", mimeType: "text/csv", buffer: Buffer.from(csvBad) });
await page.getByText("Fila 3:").waitFor();
check("Importación: error por fila y botón de importar bloqueado", await page.getByRole("button", { name: /Importar 2 fila/ }).isDisabled());
await shot("22-importacion");
await page.setInputFiles('input[name="file"]', { name: "productos.csv", mimeType: "text/csv", buffer: Buffer.from(csvBad.replace("unidad-inexistente", "caja")) });
await page.getByText("2 válida(s)").waitFor();
await page.getByRole("button", { name: /Importar 2 fila/ }).click();
await page.getByText(/Importación completada: 2 registro/).waitFor();
const imported = await (await page.request.get(`${BASE}/api/products/?search=IMP-`)).json();
check("Importación: 2 productos creados", imported.count === 2);

// 9k. Respaldos y tokens de API
await page.click('a[href="/configuracion"]');
await page.getByRole("heading", { name: "Respaldos" }).waitFor();
await page.getByRole("button", { name: "Respaldar ahora" }).click();
await page.getByText(/Respaldo labstock-.*creado y verificado/).waitFor({ timeout: 60000 });
await page.getByRole("button", { name: "Verificar integridad" }).first().click();
await page.getByText("Archivo íntegro.").waitFor();
check("Respaldo manual creado y verificado", true);
await page.getByRole("button", { name: "Nuevo token" }).click();
await page.fill('input[name="token_name"]', "Integración LIS (E2E)");
await page.getByLabel("inventory.view", { exact: true }).check();
await page.getByRole("button", { name: "Crear token" }).click();
const key = await page.locator('[data-testid="token-key"]').inputValue();
const ctx = await (await import("node:module")).createRequire(import.meta.url)("playwright").request.newContext({ ignoreHTTPSErrors: !!process.env.IGNORE_HTTPS_ERRORS });
const viaToken = await ctx.get(`${BASE}/api/stock/`, { headers: { Authorization: `Bearer ${key}` } });
const denied = await ctx.get(`${BASE}/api/movements/`, { headers: { Authorization: `Bearer ${key}` } });
check("Token de API: accede a lo permitido y se le niega lo demás", viaToken.status() === 200 && denied.status() === 403, `${viaToken.status()}/${denied.status()}`);
await page.getByRole("button", { name: "Ya la copié" }).click();
await shot("23-respaldos-tokens");

// 10. Inventario, auditoría, usuarios, modo oscuro
await page.click('a[href="/inventario"]');
await page.getByRole("heading", { name: "Inventario" }).waitFor();
await page.waitForTimeout(600);
await shot("09-inventario");
await page.click('a[href="/auditoria"]');
await page.locator("tbody").getByText("Cambio de estado de lote").first().waitFor();
check("Auditoría registra la liberación del lote", true);
await shot("10-auditoria");
await page.click('a[href="/usuarios"]');
await page.getByText("Roles y matriz de permisos").waitFor();
await page.getByRole("button", { name: "Editar rol Usuario operador" }).click();
await page.getByText("Registrar consumos").waitFor();
await shot("11-roles");
await page.keyboard.press("Escape");
await page.getByRole("button", { name: "Cambiar a modo oscuro" }).click();
await page.click('a[href="/"]');
await page.getByText("Productos activos").waitFor();
await page.waitForTimeout(800);
await shot("12-dashboard-oscuro");
check("Modo oscuro activo", await page.evaluate(() => document.documentElement.classList.contains("dark")));

// 11. Cierre de sesión e inicio con credenciales incorrectas
await page.getByRole("button", { name: "Cerrar sesión" }).click();
await page.locator('input[name="username"]').waitFor();
await page.fill('input[name="username"]', "admin.e2e");
await page.fill('input[name="password"]', "incorrecta");
await page.click('button[type="submit"]');
await page.getByText("Usuario o contraseña incorrectos.").waitFor();
check("Credenciales incorrectas rechazadas", true);
await page.fill('input[name="password"]', PASSWORD);
await page.click('button[type="submit"]');
await page.getByText("Productos activos").waitFor();
check("Inicio de sesión correcto", true);

// 12. Verificación en dos pasos
await page.getByRole("link", { name: "Seguridad de la cuenta" }).click();
await page.getByRole("button", { name: "Configurar" }).click();
const secret = await page.locator('[data-testid="totp-secret"]').innerText();
check("2FA: se muestra el código QR", await page.locator('[aria-label="Código QR de configuración"] svg').count() === 1);
await page.fill('input[name="code"]', totp(secret));
await page.getByRole("button", { name: "Activar" }).click();
await page.locator('[aria-label="Códigos de recuperación"]').waitFor();
const recovery = await page.locator('[aria-label="Códigos de recuperación"] li').allInnerTexts();
check("2FA: activado con 10 códigos de recuperación", recovery.length === 10);
await shot("24-2fa");
await page.getByRole("button", { name: "Ya los guardé" }).click();
await page.getByText("Activa.").waitFor();
await page.getByRole("button", { name: "Cerrar sesión" }).click();
await page.fill('input[name="username"]', "admin.e2e");
await page.fill('input[name="password"]', PASSWORD);
await page.click('button[type="submit"]');
await page.locator('input[name="code"]').waitFor();
await page.fill('input[name="code"]', "000000" === totp(secret, 1) ? "111111" : "000000");
await page.click('button[type="submit"]');
await page.getByText("Código incorrecto.").waitFor();
await page.fill('input[name="code"]', totp(secret, 1));
await page.click('button[type="submit"]');
await page.getByText("Productos activos").waitFor();
check("2FA: el inicio de sesión exige el código y lo acepta", true);

// 12b. Personalización sin programar
await page.goto(`${BASE}/personalizacion`);
await page.getByRole("button", { name: "Nuevo campo" }).click();
await page.getByLabel("Nombre visible").fill("Familia de reactivo");
await page.getByLabel("Columna en listados").check();
await page.getByLabel("Disponible en filtros").check();
await page.getByRole("button", { name: "Guardar" }).click();
await page.getByText("familia_de_reactivo").waitFor();
check("Personalización: crear un campo personalizado de producto", true);
await shot("26-personalizacion-campos");
await page.goto(`${BASE}/productos`);
await page.getByRole("columnheader", { name: "Familia de reactivo" }).waitFor();
await page.getByRole("button", { name: "Editar" }).first().click();
await page.getByRole("dialog").getByLabel("Familia de reactivo").fill("PCR");
await page.getByRole("button", { name: "Guardar" }).click();
await page.getByRole("cell", { name: "PCR", exact: true }).first().waitFor();
check("Campo personalizado: columna en el listado y valor guardado desde el formulario", true);
await page.goto(`${BASE}/personalizacion?tab=terminologia`);
await page.getByRole("button", { name: "Agregar término" }).click();
await page.getByLabel("Término del sistema").fill("Reactivo");
await page.getByLabel("Término propio").fill("Insumo");
await page.getByRole("button", { name: "Guardar terminología" }).click();
await page.getByRole("link", { name: "Catálogo de insumos" }).waitFor();
check("Terminología: el menú usa los términos del laboratorio", true);
check("Terminología: se restablece", (await apiPut("/personalization/", { terminology: {} })).ok());
await page.goto(`${BASE}/personalizacion?tab=modulos`);
await page.getByRole("button", { name: "Nuevo módulo" }).click();
await page.getByLabel("Nombre").first().fill("Mantención de equipos");
await page.getByRole("button", { name: "Guardar" }).click();
await page.getByRole("link", { name: "Mantención de equipos" }).first().waitFor();
await page.goto(`${BASE}/m/mantencion_de_equipos`);
await page.getByRole("button", { name: "Nuevo registro" }).click();
await page.getByRole("button", { name: "Guardar" }).click();
await page.getByRole("button", { name: "REG-00001" }).click();
await page.getByRole("dialog").getByRole("button", { name: "Cerrar", exact: true }).nth(1).click();
await page.getByText("Estado: Cerrado.").waitFor();
check("Módulo propio: crear registro numerado y cambiar su estado", true);
await shot("27-modulo-propio");
await page.keyboard.press("Escape");
await page.goto(`${BASE}/tableros`);
await page.getByRole("button", { name: "Nuevo tablero" }).click();
await page.getByLabel("Nombre").first().fill("Tablero E2E");
await page.getByRole("button", { name: "Guardar" }).click();
await page.getByRole("heading", { name: "Lotes con existencias" }).waitFor();
await page.waitForTimeout(800);
check("Tablero propio: indicador calculado", /\d/.test(await page.locator(".card", { hasText: "Lotes con existencias" }).first().innerText()));
await shot("28-tablero");
await page.goto(`${BASE}/historial-configuracion`);
await page.getByRole("cell", { name: "Familia de reactivo v1" }).waitFor();
check("Historial de configuración: registra los cambios con versión", true);

// 13. Centro de ayuda
await page.click('a[href="/consumos"]');
await page.getByRole("link", { name: "Ayuda de esta pantalla" }).click();
await page.locator('[id="122-registrar-un-consumo"]').waitFor();
check("Ayuda contextual: abre el manual en la sección de la pantalla", page.url().includes("/ayuda/12_MANUAL_USUARIO"));
await page.fill('input[aria-label="Buscar en la ayuda"]', "codigos recuperacion");
await page.getByText(/resultado\(s\) para/).waitFor();
check("Ayuda: el buscador encuentra secciones (sin tildes)", (await page.locator('section a', { hasText: "Verificación en dos pasos" }).count()) > 0);
await page.locator('section a', { hasText: "Verificación en dos pasos" }).first().click();
await page.locator('[id="66-verificación-en-dos-pasos"]').waitFor();
await page.getByRole("button", { name: "Nuevo artículo" }).click();
await page.fill('input[name="title"]', "Recepción de reactivos refrigerados");
await page.fill('input[name="module"]', "Ingresos");
await page.fill('textarea[name="body"]', "1. Medir la temperatura del contenedor.\n2. Registrar el ingreso antes de 30 minutos.");
await page.getByRole("button", { name: "Guardar" }).click();
await page.getByRole("link", { name: "Recepción de reactivos refrigerados" }).click();
await page.getByText("Medir la temperatura del contenedor.").waitFor();
check("Ayuda: el administrador publica un procedimiento propio", true);
const xlsx = await ctx.get(`${BASE}/manuales/protocolo_validacion.xlsx`);
const pdfDoc = await ctx.get(`${BASE}/manuales/pdf/12_MANUAL_USUARIO.pdf`);
check("Ayuda: protocolo de validación y manuales PDF descargables", xlsx.status() === 200 && pdfDoc.status() === 200 && (await pdfDoc.body()).subarray(0, 4).toString() === "%PDF");
await shot("25-ayuda");

} catch (e) {
  await shot("error");
  check("Ejecución completa del recorrido", false, String(e).split("\n")[0]);
}
await page.waitForTimeout(8000);
check("Los avisos emergentes desaparecen solos", (await page.locator('[aria-live="polite"] > div').count()) === 0);
check("Sin errores de JavaScript en consola", errors.length === 0, errors.slice(0, 3).join(" | "));
await browser.close();
console.log(failed ? `\n${failed} verificación(es) fallida(s)` : "\nTodas las verificaciones pasaron");
process.exit(failed ? 1 : 0);
