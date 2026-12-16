// Prueba de extremo a extremo de la ventana «Acerca de» (1.7.1; en el flujo del menú plegable desde 1.9.0) en un navegador real.
// Uso: BASE_URL=http://127.0.0.1:5183 node e2e/about.mjs  (base de datos vacía; ver e2e/run.sh about)
//
// Comprueba el apilamiento REAL (no el DOM de jsdom): para cada pantalla se pregunta al navegador qué elemento queda
// pintado encima en una malla de puntos (document.elementFromPoint). Dentro de la ventana debe responder siempre la
// propia ventana; fuera de ella, el fondo oscuro. Así se detecta cualquier gráfico, tooltip, botón, campo, menú o
// aviso de la pantalla de origen que quede por encima, sin depender de comparar imágenes.
// Guarda capturas en e2e/screenshots/acerca-de-*.png.
import { mkdirSync } from "node:fs";
import { createRequire } from "node:module";

const { chromium } = createRequire(import.meta.url)("playwright");
const BASE = process.env.BASE_URL || "http://127.0.0.1:5173";
const SHOTS = process.env.SHOTS_DIR || "e2e/screenshots";
const PASSWORD = "Prueba-E2E-" + Math.random().toString(36).slice(2, 10);
const REPO = "https://github.com/jpincheira/BK-LabStock";
mkdirSync(SHOTS, { recursive: true });

let failed = 0;
const check = (name, ok, extra = "") => { console.log(`${ok ? "PASS" : "FAIL"}  ${name}${extra ? "  — " + extra : ""}`); if (!ok) failed++; };
const browser = await chromium.launch({ executablePath: process.env.CHROME_PATH || undefined });
const context = await browser.newContext({ timezoneId: process.env.BROWSER_TZ || "America/Santiago", viewport: { width: 1440, height: 900 }, deviceScaleFactor: Number(process.env.DSF || 1) });
const page = await context.newPage();
const _goto = page.goto.bind(page);
page.goto = async (url, opts) => { const r = await _goto(url, opts); await page.waitForLoadState("networkidle").catch(() => {}); return r; };
page.setDefaultTimeout(15000);
const errors = [];
page.on("pageerror", (e) => errors.push(String(e)));
page.on("console", (m) => { if (m.type() === "error" && !/status of (400|401|403|404|409)/.test(m.text())) errors.push(`${m.text()} ${m.location()?.url ?? ""}`.trim()); });
// Caso 10 (sin Internet): se registra y se bloquea toda solicitud que no vaya al propio servidor.
const external = [];
await context.route((url) => !url.href.startsWith(BASE) && !/^(data|blob|about):/.test(url.href), (route) => { external.push(route.request().url()); return route.abort(); });
const navigations = [];
page.on("framenavigated", (f) => { if (f === page.mainFrame()) navigations.push(f.url()); });

const shot = (n, opts = {}) => page.screenshot({ path: `${SHOTS}/acerca-de-${n}.png`, ...opts });
const csrf = async () => (await context.cookies()).find((c) => c.name === "csrftoken")?.value ?? "";
const api = async (method, path, data) => {
  const r = await page.request.fetch(`${BASE}/api${path}`, { method, data, headers: { "X-CSRFToken": await csrf(), Referer: BASE + "/" } });
  const body = r.headers()["content-type"]?.includes("json") ? await r.json() : null;
  if (!r.ok()) throw new Error(`${method} ${path} → ${r.status()} ${JSON.stringify(body)}`);
  return body;
};
const inDays = (n) => new Date(Date.now() + n * 864e5).toLocaleDateString("sv-SE");

const dialog = page.getByRole("dialog", { name: "Acerca de" });
const panel = page.locator('[data-testid="about-panel"]');
const trigger = page.getByRole("button", { name: "Acerca de", exact: true });
/** Abre con el ratón, o con el teclado (sin mover el puntero: conserva tooltips y menús abiertos en el fondo). */
const openAbout = async ({ keyboard = false } = {}) => {
  if (keyboard) { await trigger.focus(); await page.keyboard.press("Enter"); } else await trigger.click();
  await panel.waitFor();
  await page.getByTestId("about-version").waitFor();
};
const closeAbout = async () => { await page.keyboard.press("Escape"); await dialog.waitFor({ state: "detached" }); };

/** Malla de puntos: dentro de la ventana debe quedar encima la ventana; fuera, la capa modal (fondo oscuro). */
const stacking = () => page.evaluate(() => {
  const panel = document.querySelector('[data-testid="about-panel"]');
  const layer = document.querySelector('[data-testid="about-layer"]');
  const r = panel.getBoundingClientRect();
  const describe = (el) => el ? `${el.tagName.toLowerCase()}${el.className && typeof el.className === "string" ? "." + el.className.split(" ").slice(0, 2).join(".") : ""}` : "nada";
  const inside = [], outside = [];
  const N = 24;
  for (let i = 0; i <= N; i++) for (let j = 0; j <= N; j++) {
    const x = r.left + 2 + ((r.width - 4) * i) / N, y = r.top + 2 + ((r.height - 4) * j) / N;
    if (y < 0 || y >= innerHeight || x < 0 || x >= innerWidth) continue;
    if ((i === 0 || i === N) && (j === 0 || j === N)) continue; // esquinas redondeadas: ahí se ve el fondo
    const el = document.elementFromPoint(x, y);
    if (!panel.contains(el)) inside.push(`${Math.round(x)},${Math.round(y)} ${describe(el)}`);
  }
  for (let i = 0; i <= 40; i++) for (let j = 0; j <= 30; j++) {
    const x = 1 + ((innerWidth - 2) * i) / 40, y = 1 + ((innerHeight - 2) * j) / 30;
    if (x >= r.left - 1 && x <= r.right + 1 && y >= r.top - 1 && y <= r.bottom + 1) continue;
    const el = document.elementFromPoint(x, y);
    if (!layer.contains(el) || panel.contains(el)) outside.push(`${Math.round(x)},${Math.round(y)} ${describe(el)}`);
  }
  return { inside, outside };
});
const expectOnTop = async (name) => {
  const s = await stacking();
  check(`${name}: ningún elemento del fondo queda sobre la ventana`, s.inside.length === 0, s.inside.slice(0, 4).join(" | "));
  check(`${name}: el fondo oscuro cubre toda la pantalla (menú lateral, barra superior y contenido)`, s.outside.length === 0, s.outside.slice(0, 4).join(" | "));
};
/** El punto central de un elemento del fondo responde la capa modal, no el elemento: no se puede pulsar. */
const covered = (locator) => locator.evaluate((el) => {
  const r = el.getBoundingClientRect();
  const top = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
  return !!top && !!document.querySelector('[data-testid="about-layer"]')?.contains(top) && !el.contains(top);
});

try {
  // 0. Instalación nueva
  await page.goto(BASE);
  await page.getByText("Configuración inicial").waitFor();
  await page.fill('input[name="lab_name"]', "Laboratorio Clínico Demo");
  await page.fill('input[name="username"]', "admin.about");
  await page.fill('input[name="email"]', "admin@example.com");
  await page.fill('input[name="password"]', PASSWORD);
  await page.fill('input[name="password2"]', PASSWORD);
  await page.click('button[type="submit"]');
  await page.getByRole("dialog", { name: "Asistente de puesta en marcha" }).waitFor();
  await page.getByRole("button", { name: "Omitir asistente" }).click();
  await page.getByRole("button", { name: "Omitir", exact: true }).click();
  await api("PUT", "/personalization/", { tours_enabled: false });
  await api("PUT", "/settings/", { duplicate_scan_seconds: 0 });

  // 1. Datos mínimos: una sección, una bodega y tres productos con ingresos y consumos (dan contenido al gráfico)
  const sec = await api("POST", "/sections/", { code: "BM", name: "Biología Molecular" });
  const site = await api("POST", "/organization/nodes/", { code: "LC", name: "Laboratorio Central", kind: "site" });
  const store = await api("POST", "/organization/units/", { code: "BOD-01", name: "Bodega central", equipment_type: "warehouse", node: site.id, usage_mode: "general", purpose: "reagents" });
  const freezer = await api("POST", "/organization/units/", { code: "CONG-01", name: "Congelador 01", equipment_type: "freezer", node: site.id, usage_mode: "general", purpose: "samples", temperature_label: "−20 °C", temp_min: -25, temp_max: -15 });
  const kit = (await api("GET", "/units/")).results.find((u) => u.code === "kit");
  const locStore = (await api("GET", `/organization/stock-location/?unit=${store.id}`)).location;
  const lots = [];
  for (const [code, name, lotNumber, qty] of [["EA-HPV", "EuroArray HPV", "EA-2601", 40], ["DSDNA", "Anti-dsDNA ELISA", "DS-778", 25], ["PL-200", "Puntas de micropipeta 200 µL", "TIP-01", 100]]) {
    const p = await api("POST", "/products/", { internal_code: code, name, unit: kit.id, sections: [sec.id] });
    await api("POST", "/receipts/", { section: sec.id, items: [{ product: p.id, location: locStore, lot_number: lotNumber, quantity: qty, expiry_date: inDays(200) }] });
    lots.push((await api("GET", "/lots/?page_size=100")).results.find((l) => l.lot_number === lotNumber));
  }
  const outCount = async () => (await api("GET", "/movements/?type=OUT&page_size=1")).count;
  const version = (await api("GET", "/about/")).version;

  // 2. Consumos reales por escaneo (también alimentan el gráfico mensual)
  await page.goto(`${BASE}/consumos`);
  const code = page.locator('input[name="code"]');
  await code.waitFor();
  for (const lot of lots) {
    const before = await outCount();
    await code.fill(lot.internal_code); await page.keyboard.press("Enter");
    for (let i = 0; i < 60 && (await outCount()) === before; i++) await page.waitForTimeout(150);
  }
  check("Preparación: los consumos por escaneo funcionan con la ventana cerrada", (await outCount()) === 3, String(await outCount()));

  // ------------------------------------------------------------------ Caso 1: dashboard con gráfico y tooltip activo
  await page.goto(BASE);
  await page.getByText("Ingresos y egresos por mes").waitFor();
  const bar = page.locator(".recharts-bar-rectangle").first();
  await bar.waitFor();
  await page.waitForTimeout(1200); // animación de entrada del gráfico
  const chart = page.locator(".recharts-wrapper").first();
  const tooltip = chart.locator(".recharts-tooltip-wrapper");
  await chart.evaluate((el) => el.scrollIntoView({ block: "center" })); // el gráfico queda justo donde se abrirá la ventana
  await page.waitForTimeout(300);
  const cb = await chart.boundingBox();
  const bb = await bar.boundingBox();
  const scrolled = await page.evaluate(() => scrollY);
  await page.mouse.move(bb.x + bb.width / 2, bb.y + bb.height / 2);
  await tooltip.waitFor();
  await page.waitForTimeout(400);
  check("Dashboard: el tooltip del gráfico está activo antes de abrir la ventana", (await tooltip.evaluate((el) => getComputedStyle(el).visibility)) === "visible");
  await openAbout({ keyboard: true }); // el puntero sigue sobre la barra: el tooltip permanece
  const pb = await panel.boundingBox();
  const overlap = Math.max(0, Math.min(cb.x + cb.width, pb.x + pb.width) - Math.max(cb.x, pb.x)) * Math.max(0, Math.min(cb.y + cb.height, pb.y + pb.height) - Math.max(cb.y, pb.y));
  check("Dashboard: la ventana se abre encima del gráfico «Ingresos y egresos por mes» (líneas, barras y etiquetas debajo)", overlap > 40000 && (await chart.locator(".recharts-cartesian-axis-tick").count()) > 0, `${Math.round(overlap)} px² superpuestos`);
  await expectOnTop("Dashboard (con tooltip activo)");
  check("Dashboard: el gráfico queda cubierto y no se puede pulsar", await covered(chart));
  check("Dashboard: la página de fondo no se desplaza con la rueda mientras la ventana está abierta", await (async () => { await page.mouse.wheel(0, 400); await page.waitForTimeout(200); await page.mouse.wheel(0, -900); await page.waitForTimeout(200); return (await page.evaluate(() => scrollY)) === scrolled; })());
  await page.waitForTimeout(250);
  await shot("01-dashboard-claro");

  // Contenido y diseño de la ventana
  const text = await panel.innerText();
  check("Contenido: identificación, autoría, IA, repositorio y pie", ["Acerca de", "BK-LabStock", "Gestión de inventario y muestras", `Versión ${version}`,
    "Conceptualización y dirección del proyecto por", "TM. Jorge Pincheira Torres", "Desarrollo asistido por IA", "ChatGPT", "Claude", "Repositorio en GitHub",
    "github.com/jpincheira/BK-LabStock", "Jorge Pincheira Torres", "Chile"].every((t) => text.includes(t)), text.replace(/\n+/g, " · "));
  check("Contenido: sin los elementos retirados (eslogan, actualizaciones, información técnica, enlaces extra)", !/(Buscar actualizaciones|Información técnica|Copiar información|Versiones publicadas|Reportar un problema|Documentación|Sistema integral|OpenAI|Anthropic)/.test(text)
    && (await panel.getByRole("button").count()) === 1 && (await panel.getByRole("link").count()) === 1);
  check("Versión: aparece una sola vez y es la que informa el servidor", (text.match(new RegExp(version.replace(/\./g, "\\."), "g")) ?? []).length === 1 && (await page.getByTestId("about-version").innerText()) === `Versión ${version}`);
  check("Versión: la versión del menú lateral coincide con el servidor", (await page.locator('[data-testid="sidebar-version"]').innerText()) === `BK-LabStock · v${version}`);
  const repo = panel.getByRole("link", { name: /Repositorio en GitHub/ });
  check("Repositorio: una sola fila-enlace que abre en una pestaña nueva de forma segura", (await repo.getAttribute("href")) === REPO && (await repo.getAttribute("target")) === "_blank" && /noopener/.test(await repo.getAttribute("rel")) && /noreferrer/.test(await repo.getAttribute("rel")));
  const geo = await panel.evaluate((el) => { const r = el.getBoundingClientRect(); const logo = el.querySelector("img").getBoundingClientRect(); return { w: r.width, h: r.height, cx: r.left + r.width / 2, cy: r.top + r.height / 2, logo: logo.height, scroll: el.scrollHeight > el.clientHeight + 1, vw: innerWidth, vh: innerHeight }; });
  check("Diseño: ancho máximo de 460 px y logotipo de 56 a 60 px", geo.w <= 460 && geo.w >= 420 && geo.logo >= 56 && geo.logo <= 60, JSON.stringify(geo));
  check("Diseño: centrada horizontal y verticalmente", Math.abs(geo.cx - geo.vw / 2) <= 1 && Math.abs(geo.cy - geo.vh / 2) <= 1, JSON.stringify(geo));
  check("Diseño: en escritorio no hay barra de desplazamiento interna", !geo.scroll);
  const opaque = () => panel.evaluate((el) => { const c = getComputedStyle(el); const m = /rgba?\(([^)]+)\)/.exec(c.backgroundColor)[1].split(",").map((x) => parseFloat(x)); return { alpha: m.length < 4 ? 1 : m[3], opacity: Number(c.opacity), color: c.backgroundColor }; });
  let o = await opaque();
  check("Modo claro: el cuerpo de la ventana es completamente opaco", o.alpha === 1 && o.opacity === 1, JSON.stringify(o));
  check("Accesibilidad: role=dialog, aria-modal y título accesible", (await dialog.getAttribute("aria-modal")) === "true" && (await dialog.getAttribute("aria-labelledby")) === "about-title" && (await page.locator("#about-title").innerText()) === "Acerca de");
  check("Fondo: el contenido de la aplicación queda inerte y la página no se desplaza", (await page.evaluate(() => document.getElementById("root").inert === true && getComputedStyle(document.body).overflow === "hidden")));

  // ------------------------------------------------------------------ Caso 7: teclado
  const focusIn = () => page.evaluate(() => { const a = document.activeElement; return a?.getAttribute("aria-label") || a?.getAttribute("data-testid") || a?.tagName; });
  const seen = [];
  for (let i = 0; i < 5; i++) { await page.keyboard.press("Tab"); seen.push(await page.evaluate(() => !!document.querySelector('[data-testid="about-panel"]').contains(document.activeElement))); }
  check("Teclado: Tab recorre la ventana sin salir de ella", seen.every(Boolean), JSON.stringify(seen));
  const back = [];
  for (let i = 0; i < 5; i++) { await page.keyboard.press("Shift+Tab"); back.push(await page.evaluate(() => !!document.querySelector('[data-testid="about-panel"]').contains(document.activeElement))); }
  check("Teclado: Shift+Tab tampoco sale de la ventana", back.every(Boolean), JSON.stringify(back));
  await closeAbout();
  check("Teclado: Escape cierra y devuelve el foco al acceso que abrió la ventana", (await page.evaluate(() => document.activeElement?.getAttribute("title"))) === "Acerca de", String(await focusIn()));
  check("Cierre: la aplicación vuelve a responder y a desplazarse", await page.evaluate(() => document.getElementById("root").inert === false && getComputedStyle(document.body).overflow !== "hidden"));
  await openAbout();
  await page.mouse.click(30, 880);
  await dialog.waitFor({ state: "detached" });
  check("Cierre: un clic fuera de la ventana la cierra", true);
  await openAbout();
  await panel.getByRole("button", { name: "Cerrar" }).click();
  await dialog.waitFor({ state: "detached" });
  check("Cierre: el icono X la cierra", true);
  await page.locator('[data-testid="sidebar-version"]').click();
  await panel.waitFor();
  check("Menú lateral: el nombre y la versión bajo «Acerca de» también abren la ventana", true);
  await closeAbout();

  // ------------------------------------------------------------------ Caso 6: modo oscuro
  await page.getByRole("button", { name: "Cambiar a modo oscuro" }).click();
  const bd = await bar.boundingBox();
  await page.mouse.move(bd.x + bd.width / 2, bd.y + bd.height / 2);
  await page.waitForTimeout(300);
  await openAbout({ keyboard: true });
  o = await opaque();
  check("Modo oscuro: el cuerpo de la ventana es completamente opaco", o.alpha === 1 && o.opacity === 1, JSON.stringify(o));
  const contrast = await panel.evaluate((el) => {
    const lum = (c) => { const [r, g, b] = /rgba?\(([^)]+)\)/.exec(c)[1].split(",").slice(0, 3).map((v) => { v = parseFloat(v) / 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; }); return 0.2126 * r + 0.7152 * g + 0.0722 * b; };
    const bg = lum(getComputedStyle(el).backgroundColor);
    const ratios = [];
    for (const node of el.querySelectorAll("h2, h3, p, span, a")) {
      if (node.closest("[aria-hidden]")) continue; // separadores decorativos
      if (!node.childNodes.length || ![...node.childNodes].some((n) => n.nodeType === 3 && n.textContent.trim())) continue;
      const fg = lum(getComputedStyle(node).color);
      ratios.push(Number(((Math.max(fg, bg) + 0.05) / (Math.min(fg, bg) + 0.05)).toFixed(2)));
    }
    return ratios;
  });
  check("Modo oscuro: todos los textos tienen contraste suficiente (≥ 4,5:1)", contrast.length >= 8 && contrast.every((c) => c >= 4.5), JSON.stringify(contrast));
  await expectOnTop("Modo oscuro (dashboard con tooltip activo)");
  await page.waitForTimeout(250);
  await shot("02-dashboard-oscuro");
  await closeAbout();
  await page.getByRole("button", { name: "Cambiar a modo claro" }).click();
  const lightContrast = async () => { await openAbout(); const r = await panel.evaluate((el) => {
    const lum = (c) => { const [r, g, b] = /rgba?\(([^)]+)\)/.exec(c)[1].split(",").slice(0, 3).map((v) => { v = parseFloat(v) / 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; }); return 0.2126 * r + 0.7152 * g + 0.0722 * b; };
    const bg = lum(getComputedStyle(el).backgroundColor);
    return [...el.querySelectorAll("h2, h3, p, span, a")].filter((n) => !n.closest("[aria-hidden]") && [...n.childNodes].some((c) => c.nodeType === 3 && c.textContent.trim())).map((n) => { const fg = lum(getComputedStyle(n).color); return Number(((Math.max(fg, bg) + 0.05) / (Math.min(fg, bg) + 0.05)).toFixed(2)); });
  }); await closeAbout(); return r; };
  const lc = await lightContrast();
  check("Modo claro: todos los textos tienen contraste suficiente (≥ 4,5:1)", lc.length >= 8 && lc.every((c) => c >= 4.5), JSON.stringify(lc));

  // ------------------------------------------------------------------ Caso 2: inventario (tabla, filtros, botones)
  await page.goto(`${BASE}/inventario`);
  await page.getByText("EuroArray HPV").first().waitFor();
  const search = page.locator('main input[type="search"], main input.input').first();
  await search.fill("Euro");
  await page.waitForTimeout(600);
  await openAbout();
  await expectOnTop("Inventario");
  check("Inventario: tabla, filtros y botones quedan cubiertos", (await covered(page.locator("main table").first())) && (await covered(search)) && (await covered(page.locator("main button").first())));
  await closeAbout();
  check("Inventario: el filtro escrito se conserva al cerrar", (await search.inputValue()) === "Euro");

  // ------------------------------------------------------------------ Casos 3 y 13: formulario con lector de códigos
  await page.goto(`${BASE}/consumos`);
  await code.waitFor();
  await code.fill("BORRADOR-123");
  const selects = page.locator("main select");
  const selectValues = () => selects.evaluateAll((els) => els.map((e) => e.value));
  const beforeValues = await selectValues();
  const outBefore = await outCount();
  await openAbout();
  await expectOnTop("Formulario de consumos");
  check("Formulario: campos, selectores y botones quedan cubiertos", (await covered(code)) && (await covered(page.locator("main button").first())));
  await shot("03-formulario");
  // Un clic en la posición exacta del campo no lo activa: lo recibe el fondo (y cierra la ventana, sin tocar el campo).
  const cbx = await code.boundingBox();
  await page.evaluate(() => { window.__clicks = 0; document.getElementById("root").addEventListener("click", () => window.__clicks++, true); document.getElementById("root").addEventListener("mousedown", () => window.__clicks++, true); });
  await page.mouse.click(cbx.x + cbx.width / 2, cbx.y + cbx.height / 2);
  await dialog.waitFor({ state: "detached" });
  check("Formulario: un clic sobre un campo del fondo no llega al campo", (await page.evaluate(() => window.__clicks)) === 0);
  await openAbout();
  // No se puede dar foco a los campos del fondo, ni siquiera por programa (los lectores reenfocan el campo de escaneo).
  check("Formulario: los campos del fondo no pueden recibir foco", await page.evaluate(() => { const i = document.querySelector('input[name="code"]'); i.focus(); return document.activeElement !== i && !!document.querySelector('[data-testid="about-panel"]').contains(document.activeElement); }));
  // Lectura de un código real con la ventana abierta: el lector «teclea» el código y pulsa Enter.
  await page.waitForTimeout(400); // deja actuar a los temporizadores que reenfocan el campo de escaneo
  await page.keyboard.type(lots[0].internal_code, { delay: 5 });
  await page.keyboard.press("Enter");
  await page.waitForTimeout(1200);
  check("Lector: una lectura con «Acerca de» abierto no registra consumos", (await outCount()) === outBefore, `${outBefore} → ${await outCount()}`);
  check("Lector: la lectura no cierra la ventana ni escribe en el campo del fondo", (await panel.count()) === 1 && (await code.inputValue()) === "BORRADOR-123", await code.inputValue());
  // También en «Almacenar muestras» e «Ingresos», que reenfocan su campo de escaneo.
  await closeAbout();
  check("Formulario: los datos escritos y las selecciones se conservan al cerrar", (await code.inputValue()) === "BORRADOR-123" && JSON.stringify(await selectValues()) === JSON.stringify(beforeValues));
  check("Formulario: al cerrar, el campo vuelve a aceptar escritura", await (async () => { await code.fill("BORRADOR-456"); return (await code.inputValue()) === "BORRADOR-456"; })());
  await code.fill("");

  // ------------------------------------------------------------------ Caso 4: almacenamiento de muestras
  let rackId = null;
  try {
    const tpl = (await api("GET", "/samples/templates/")).results?.[0] ?? (await api("GET", "/samples/templates/"))[0];
    const rack = await api("POST", "/samples/racks/", { template: tpl.id, equipment: freezer.id, section: sec.id, name: "Rack E2E" });
    rackId = rack.id;
  } catch (e) { console.log(`INFO  No se pudo crear un rack por la API (${String(e).slice(0, 160)}); se prueba la lista de racks.`); }
  for (const [name, path, ready] of [["Almacenar muestras", "/muestras/almacenar", "main"], ["Buscar muestras", "/muestras/buscar", "main input"], ["Racks", rackId ? `/muestras/racks?rack=${rackId}` : "/muestras/racks", "main"]]) {
    await page.goto(`${BASE}${path}`);
    await page.locator(ready).first().waitFor();
    await page.waitForTimeout(500);
    await openAbout();
    await expectOnTop(`Muestras › ${name}`);
    const first = page.locator("main button, main input, main select").first();
    if (await first.count()) check(`Muestras › ${name}: los controles quedan cubiertos`, await covered(first));
    if (name === "Almacenar muestras") {
      const before = (await api("GET", "/samples/items/?page_size=1")).count ?? 0;
      await page.waitForTimeout(400);
      await page.keyboard.type("MUESTRA-0001", { delay: 5 }); await page.keyboard.press("Enter");
      await page.waitForTimeout(800);
      check("Muestras › Almacenar: una lectura con la ventana abierta no almacena nada", ((await api("GET", "/samples/items/?page_size=1")).count ?? 0) === before && (await panel.count()) === 1);
    }
    if (name === "Racks") await shot("04-muestras-racks");
    await closeAbout();
  }

  // ------------------------------------------------------------------ Caso 5: menús desplegables y avisos
  await page.goto(`${BASE}/consumos`);
  await code.waitFor();
  await page.getByRole("button", { name: /Notificaciones/ }).first().click();
  const bell = page.getByRole("dialog", { name: "Notificaciones recientes" });
  await bell.waitFor();
  await code.evaluate((el) => el.blur());
  await page.evaluate(() => { const i = document.querySelector('input[name="code"]'); i.value = ""; });
  await code.fill("NO-EXISTE-999"); // provoca un aviso emergente de error
  await page.keyboard.press("Enter");
  await page.waitForTimeout(500);
  const bellOpen = await bell.count();
  const toast = page.locator('[aria-live="polite"] > div');
  const toasts = await toast.count();
  await openAbout({ keyboard: true });
  await expectOnTop("Menú de notificaciones y avisos abiertos");
  if (bellOpen && (await bell.count())) check("Menús: el menú de notificaciones abierto queda detrás del fondo", await covered(bell));
  else console.log("INFO  El menú de notificaciones se cerró al escanear; se comprueba el resto.");
  if (toasts && (await toast.count())) check("Avisos: el aviso emergente de la pantalla queda detrás del fondo", await covered(toast.first()));
  await shot("05-menus-y-avisos");
  await closeAbout();
  await page.keyboard.press("Escape");

  // ------------------------------------------------------------------ Caso 11: menú lateral contraído
  await page.goto(BASE);
  await page.getByText("Ingresos y egresos por mes").waitFor();
  await page.getByRole("button", { name: "Contraer o expandir el menú" }).click();
  check("Menú contraído: el acceso «Acerca de» sigue disponible, sin la versión", (await trigger.count()) === 1 && (await page.locator('[data-testid="sidebar-version"]').count()) === 0);
  await openAbout();
  await expectOnTop("Menú lateral contraído");
  const g2 = await panel.evaluate((el) => { const r = el.getBoundingClientRect(); return { cx: r.left + r.width / 2, cy: r.top + r.height / 2 }; });
  check("Menú contraído: la ventana sigue centrada en la pantalla", Math.abs(g2.cx - 720) <= 1 && Math.abs(g2.cy - 450) <= 1, JSON.stringify(g2));
  await closeAbout();
  await page.getByRole("button", { name: "Contraer o expandir el menú" }).click();

  // ------------------------------------------------------------------ Caso 12: resoluciones
  await openAbout();
  for (const [name, w, h] of [["escritorio 1920 × 1080", 1920, 1080], ["notebook 1366 × 768", 1366, 768], ["tablet 768 × 1024", 768, 1024], ["móvil 390 × 844", 390, 844], ["móvil pequeño 320 × 568", 320, 568], ["móvil apaisado 640 × 320", 640, 320]]) {
    await page.setViewportSize({ width: w, height: h });
    await page.waitForTimeout(250);
    const g = await panel.evaluate((el) => { const r = el.getBoundingClientRect(); return { x: r.left, y: r.top, r: r.right, b: r.bottom, w: r.width, hscroll: el.scrollWidth > el.clientWidth + 1, vscroll: el.scrollHeight > el.clientHeight + 1, page: document.documentElement.scrollWidth > innerWidth }; });
    check(`Resolución ${name}: la ventana cabe completa, sin desbordamiento horizontal`, g.x >= 0 && g.r <= w && g.y >= 0 && g.b <= h && g.w <= 460 && !g.hscroll, JSON.stringify(g));
    if (h >= 568 && w >= 390) check(`Resolución ${name}: sin desplazamiento interno`, !g.vscroll);
    if (h < 400) {
      check(`Resolución ${name}: con poca altura el contenido se alcanza con desplazamiento interno`, g.vscroll && (await panel.evaluate((el) => { el.scrollTop = el.scrollHeight; return el.scrollTop > 0; })));
      await panel.evaluate((el) => { el.scrollTop = 0; });
    }
    await expectOnTop(`Resolución ${name}`);
    if (w === 390) await shot("06-movil");
    if (w === 768) await shot("07-tablet");
  }
  await page.setViewportSize({ width: 1440, height: 900 });
  await closeAbout();

  // ------------------------------------------------------------------ Caso 9: personalización institucional
  const png = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAEAAAABACAIAAAAlC+aJAAAAUElEQVR4nO3PQQ0AIBDAsAP/nuGNAvZoFSzZOjPvZncAv5kBagaoGaBmgJoBagaoGaBmgJoBagaoGaBmgJoBagaoGaBmgJoBagaoGaD2AUcYAX+3GwYpAAAAAElFTkSuQmCC";
  const prev = await api("GET", "/personalization/");
  await api("PUT", "/personalization/", { theme: { ...(prev.theme ?? {}), logo: png } });
  const prevName = (await api("GET", "/settings/")).app_name;
  await api("PUT", "/settings/", { app_name: "Inventario Hospital Regional" });
  await page.goto(BASE);
  await page.getByText("Ingresos y egresos por mes").waitFor();
  await openAbout();
  const custom = await panel.innerText();
  check("Personalización: con nombre institucional propio se conserva la identificación de BK-LabStock y los créditos", custom.includes("BK-LabStock") && custom.includes("TM. Jorge Pincheira Torres") && custom.includes("ChatGPT") && custom.includes("Claude") && custom.includes(`Versión ${version}`) && (await repo.getAttribute("href")) === REPO, custom.replace(/\n+/g, " · "));
  check("Personalización: se usa el logotipo institucional configurado, con el tamaño del diseño", (await panel.locator("img").getAttribute("src")).startsWith("data:image/png") && (await panel.locator("img").evaluate((el) => el.getBoundingClientRect().height)) <= 60);
  await expectOnTop("Personalización institucional");
  await shot("08-personalizacion-institucional");
  await closeAbout();
  await api("PUT", "/personalization/", { theme: prev.theme ?? {} });
  await api("PUT", "/settings/", { app_name: prevName });

  // ------------------------------------------------------------------ Caso 13 (1.9.0): menú plegable y «Acerca de» en el flujo del menú
  await page.goto(BASE);
  await page.getByText("Ingresos y egresos por mes").waitFor();
  await page.evaluate(() => localStorage.removeItem("labstock:nav-groups"));
  await page.reload();
  await page.getByText("Ingresos y egresos por mes").waitFor();
  const nav = page.locator('[data-testid="sidebar-nav"]');
  const layoutInfo = await page.evaluate(() => {
    const aside = document.querySelector("aside"), navEl = aside.querySelector("nav"), about = navEl.querySelector('[data-testid="about-entry"]');
    const items = [...navEl.querySelectorAll("a, [data-testid='about-entry'] button[title]")].map((e) => e.textContent.trim());
    return { children: [...aside.children].map((c) => c.tagName), inNav: !!about, pos: about && getComputedStyle(about).position, last2: items.slice(-2) };
  });
  check("Menú 1.9.0: «Acerca de» es el último elemento, justo después de «Ayuda»", JSON.stringify(layoutInfo.last2) === JSON.stringify(["Ayuda", "Acerca de"]), JSON.stringify(layoutInfo.last2));
  check("Menú 1.9.0: sin contenedor inferior fijo; «Acerca de» está dentro del menú y no es fixed ni sticky", layoutInfo.inNav && layoutInfo.pos === "static" && JSON.stringify(layoutInfo.children) === JSON.stringify(["DIV", "NAV"]), JSON.stringify(layoutInfo));
  const aboutY = async () => (await trigger.boundingBox()).y;
  const y0 = await aboutY();
  await nav.evaluate((el) => { el.scrollTop = 0; });
  const y1 = await aboutY();
  await nav.evaluate((el) => { el.scrollTop = el.scrollHeight; });
  const y2 = await aboutY();
  check("Menú 1.9.0: «Acerca de» se desplaza junto con las demás opciones", y1 !== y2 || (await nav.evaluate((el) => el.scrollHeight <= el.clientHeight)), `${y0} ${y1} ${y2}`);
  await openAbout();
  check("Menú 1.9.0: «Acerca de» abre la misma ventana modal desde su nueva ubicación", (await dialog.getAttribute("aria-modal")) === "true");
  await closeAbout();
  const group = (k) => page.locator(`[data-testid="nav-group"][data-group="${k}"]`);
  const head = (k) => group(k).locator("button").first();
  await head("Administración").click();
  await head("Abastecimiento").click();
  check("Grupos: se contraen de forma independiente", (await group("Administración").getAttribute("data-expanded")) === "0" && (await group("Abastecimiento").getAttribute("data-expanded")) === "0" && (await group("Análisis").getAttribute("data-expanded")) === "1");
  check("Grupos: un grupo contraído oculta sus opciones", (await page.getByRole("link", { name: "Usuarios y permisos" }).count()) === 0);
  await shot("09-menu-plegable");
  await page.reload();
  await page.getByText("Ingresos y egresos por mes").waitFor();
  check("Grupos: la preferencia se conserva al recargar el navegador", (await group("Administración").getAttribute("data-expanded")) === "0" && (await group("Abastecimiento").getAttribute("data-expanded")) === "0");
  await page.goto(`${BASE}/usuarios`);
  await page.waitForTimeout(300);
  check("Grupos: al navegar a una página de un grupo contraído, el grupo se expande", (await group("Administración").getAttribute("data-expanded")) === "1");
  await page.getByRole("button", { name: "Contraer o expandir el menú" }).click();
  check("Menú compacto: los grupos conservan su estado y «Acerca de» sigue accesible", (await group("Abastecimiento").getAttribute("data-expanded")) === "0" && (await trigger.count()) === 1);
  check("Menú compacto: cada opción conserva su tooltip", (await page.getByRole("link", { name: "Usuarios y permisos" }).getAttribute("title")) === "Usuarios y permisos");
  await head("Abastecimiento").click();
  check("Menú compacto: el submenú se abre desde el icono del grupo", (await page.getByRole("link", { name: "Órdenes de compra" }).count()) === 1);
  const overlapCompact = await page.evaluate(() => { const a = document.querySelector("aside").getBoundingClientRect(); const n = document.querySelector("aside nav"); return { w: a.width, hscroll: n.scrollWidth > n.clientWidth + 1 }; });
  check("Menú compacto: sin desplazamiento horizontal ni superposiciones", overlapCompact.w <= 60 && !overlapCompact.hscroll, JSON.stringify(overlapCompact));
  await page.evaluate(() => { document.documentElement.classList.add("dark"); scrollTo(0, 0); });
  await shot("10-menu-compacto-oscuro");
  await page.evaluate(() => document.documentElement.classList.remove("dark"));
  await page.getByRole("button", { name: "Contraer o expandir el menú" }).click();
  await page.locator('[data-testid="nav-collapse-all"]').click();
  check("«Contraer todo»: contrae todos los grupos", (await page.locator('[data-testid="nav-group"][data-expanded="1"]').count()) === 0);
  await page.reload();
  await page.locator('[data-testid="nav-group"][data-group="Administración"][data-expanded="1"]').waitFor();
  check("«Contraer todo»: se conserva al recargar, salvo el grupo de la página activa", (await page.locator('[data-testid="nav-group"][data-expanded="1"]').count()) === 1 && (await group("Administración").getAttribute("data-expanded")) === "1");
  await shot("11-menu-contraido");
  await page.evaluate(() => localStorage.removeItem("labstock:nav-groups"));
  await page.goto(BASE);
  await page.getByText("Ingresos y egresos por mes").waitFor();

  // ------------------------------------------------------------------ Casos 8 y 10, y cierre
  check("Sin Internet: la ventana no solicita ningún recurso externo (iconos y datos son locales)", external.length === 0, external.slice(0, 3).join(" | "));
  const navBefore = navigations.length;
  await page.goto(BASE);
  await page.getByText("Ingresos y egresos por mes").waitFor();
  const navAfterLoad = navigations.length;
  await openAbout(); await closeAbout();
  check("Abrir y cerrar no recarga la página", navigations.length === navAfterLoad && navAfterLoad === navBefore + 1);
  check("Sin errores de JavaScript en consola", errors.length === 0, errors.slice(0, 3).join(" | "));
} catch (e) {
  check("Ejecución completa del recorrido", false, String(e).slice(0, 500));
  await page.screenshot({ path: `${SHOTS}/error.png` }).catch(() => {});
}
await browser.close();
console.log(failed ? `\n${failed} verificación(es) fallida(s)` : "\nTodas las verificaciones pasaron");
process.exit(failed ? 1 : 0);
