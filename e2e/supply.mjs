// Circuito de reposición en una instalación temporal. Uso desde e2e/run.sh supply.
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
const shot = (n, opts = {}) => page.screenshot({ path: `${SHOTS}/abastecimiento-${n}.png`, ...opts });
const csrf = async () => (await page.context().cookies()).find((c) => c.name === "csrftoken")?.value ?? "";
const api = async (method, path, data) => {
  const r = await page.request.fetch(`${BASE}/api${path}`, { method, data, headers: { "X-CSRFToken": await csrf(), Referer: BASE + "/" } });
  const body = r.headers()["content-type"]?.includes("json") ? await r.json() : null;
  if (!r.ok()) throw new Error(`${method} ${path} → ${r.status()} ${JSON.stringify(body)}`);
  return body;
};


try {
  // 0. Instalación nueva
  await page.goto(BASE);
  await page.getByText("Configuración inicial").waitFor();
  await page.fill('input[name="lab_name"]', "Laboratorio Clínico Demo");
  await page.fill('input[name="username"]', "admin.supply");
  await page.fill('input[name="email"]', "admin@example.com");
  await page.fill('input[name="password"]', PASSWORD);
  await page.fill('input[name="password2"]', PASSWORD);
  await page.click('button[type="submit"]');
  await page.getByRole("dialog", { name: "Asistente de puesta en marcha" }).waitFor();
  await page.getByRole("button", { name: "Omitir asistente" }).click();
  await page.getByRole("button", { name: "Omitir", exact: true }).click();
  await api("PUT", "/personalization/", { tours_enabled: false });
  await api("PUT", "/settings/", { duplicate_scan_seconds: 0 });

  const section = await api("POST", "/sections/", { code: "BM", name: "Biología Molecular" });
  const unit = async (code, name, role) => api("POST", "/organization/units/", { code, name, equipment_type: "warehouse",
    purpose: "reagents", supply_role: role, usage_mode: role === "central" ? "general" : "exclusive",
    sections: role === "central" ? [] : [section.id] });
  const central = await unit("BC", "Bodega central", "central");
  const satellite = await unit("BM1", "Bodega Molecular", "satellite");
  const kit = (await api("GET", "/units/")).results.find(u => u.code === "kit");
  const product = await api("POST", "/products/", { internal_code: "BM-01", name: "Kit de extracción", unit: kit.id,
    sections: [section.id], has_expiry: false });
  await api("POST", "/receipts/", {section: section.id, items: [
    {product: product.id, location: central.location_id, lot_number: "TEST01", quantity: 12}]});
  await page.goto(BASE + "/reposiciones");
  const btn = name => page.getByRole("button", {name, exact:true});
  await page.getByRole("tab", {name:"Reglas de stock"}).click();
  await btn("Nueva regla").click();
  for (const [label, option] of [
    ["Sección de destino", "Biología Molecular"], ["Producto", "BM-01"],
    ["Bodega central", "BC"], ["Bodega satélite", "BM1"]
  ]) {
    await btn(label).click();
    await page.getByRole("listbox").getByRole("option", {name:option}).click();
  }
  await page.getByLabel("Mínimo local").fill("3");
  await page.getByLabel("Reponer hasta").fill("6");
  await btn("Guardar regla").click();
  await page.getByRole("dialog").waitFor({state:"hidden"});
  check("La regla genera automáticamente una solicitud", (await api("GET","/supply/")).length === 1);
  await page.getByRole("tab", {name:"Pendientes"}).click();
  await btn("Preparar").waitFor();
  await shot("pendientes");
  const action = async name => {
    await btn(name).click();
    const dialog = page.getByRole("dialog");
    await dialog.getByRole("button",{name, exact:true}).click();
    await dialog.waitFor({state:"hidden"});
  };
  await action("Preparar");
  await action("Despachar");
  await page.getByRole("tab",{name:"Por recibir"}).click();
  await action("Recibir");
  check("La reposición quedó cerrada", (await api("GET","/supply/")).length === 0);
  const stats = (await api("GET","/supply/planning/"))[0];
  check("El total se conserva", Number(stats.total) === 12 && Number(stats.satellite) === 6);
  await page.getByRole("tab", {name:"Avisos"}).click();
  await page.getByLabel("Hora de corte").fill("18:15");
  await btn("Guardar avisos").click();
  await page.getByText("Preferencias guardadas.").waitFor();
  check("El corte está activo y conserva la hora", (await api("GET","/supply/preferences/")).config.time === "18:15"
    && await page.getByLabel("Activar avisos de abastecimiento").isChecked());
  await shot("avisos");
  await page.goto(BASE + "/planificacion");
  await btn("Revisar").click();
  await page.getByLabel("Planificación por producto").selectOption("auto");
  await btn("Guardar cambios").click();
  await page.getByText("Planificación guardada.").waitFor();
  await shot("planificacion");
  check("Automático con respaldo manual", (await api("GET","/supply/planning/"))[0].mode === "auto");
  check("Sin errores en el navegador", !errors.length, errors.join(" · "));
} catch (e) {
  await shot("error").catch(() => {});
  console.error(e, errors);
  failed++;
} finally {
  await browser.close();
}
if (failed) process.exitCode = 1;
