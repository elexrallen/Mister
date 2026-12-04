// Regresión: panel "Temporada" en Hoy. Sirve public/ desde disco vía page.route
// (sin servidor) y sustituye los datos por un fixture con season_mode.
const fs = require("fs");
const path = require("path");
const { chromium } = require("playwright");

const ROOT = path.resolve(__dirname, "..");
const PUB = path.join(ROOT, "public");
const BASE = path.join(PUB, "data", "leagues", "laliga-patio", "latest_data.json");

const TYPES = { ".html": "text/html", ".js": "text/javascript", ".css": "text/css",
  ".json": "application/json", ".svg": "image/svg+xml", ".png": "image/png",
  ".webmanifest": "application/manifest+json" };

function fixture(seasonMode) {
  const data = JSON.parse(fs.readFileSync(BASE, "utf8"));
  if (seasonMode === undefined) delete data.season_mode;
  else data.season_mode = seasonMode;
  data.league.rules.economy = { ...data.league.rules.economy,
    expected_gw_cash: 3800000, source: "ledger_real" };
  return JSON.stringify(data);
}

const PROTECT = {
  status: "ok", stance: "proteger", p_title: 0.97, p_top3: 1, lead: 222,
  lead_per_gw_needed: 9.7, jornadas_jugadas: 15, jornadas_restantes: 23, total_jornadas: 38,
  second_name: "Francisco",
  stance_why: "222 pts de ventaja con 23 jornadas: Francisco necesitaría +9.7/jornada",
  threats: [{ uc: "15399113", name: "Francisco", p_title: 0.03, gap: -222 }],
  series: { jornadas: [1, 2, 3, 4], me: [60, 120, 190, 250], second: [55, 100, 150, 200] },
  clause_exposure: [{ player_id: "58954", name: "K. Mbappé", clause: 30000000,
    threats: ["Francisco"], line_left_without_starter: true }],
  weights: { xi_reliability: 1, deny_threats: 1, clause_depth: 1, churn_brake: 1 },
};
const THIN = { ...PROTECT, status: "thin", stance: "consolidar", jornadas_jugadas: 2,
  stance_why: "Historial corto (2 jornadas): enfoque neutral",
  weights: { xi_reliability: 0, deny_threats: 0, clause_depth: 0, churn_brake: 0 } };

async function load(browser, body) {
  const ctx = await browser.newContext({ serviceWorkers: "block", viewport: { width: 412, height: 900 } });
  const page = await ctx.newPage();
  const errors = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  page.on("console", (m) => { if (m.type() === "error") errors.push(m.text()); });
  await page.route("**/*", (route) => {
    const url = new URL(route.request().url());
    if (url.host !== "app.test") return route.fulfill({ status: 200, body: "window.tailwind = window.tailwind || {};", contentType: "text/javascript" });
    if (url.pathname.endsWith("latest_data.json")) {
      return route.fulfill({ status: 200, body, contentType: "application/json" });
    }
    const file = path.join(PUB, decodeURIComponent(url.pathname === "/" ? "/index.html" : url.pathname));
    if (!file.startsWith(PUB) || !fs.existsSync(file)) return route.fulfill({ status: 404, body: "" });
    return route.fulfill({ status: 200, body: fs.readFileSync(file),
      contentType: TYPES[path.extname(file)] || "application/octet-stream" });
  });
  await page.goto("http://app.test/");
  await page.waitForFunction(() => document.getElementById("kpi-rank").textContent !== "—", null, { timeout: 15000 });
  const visible = await page.locator("#season-panel").isVisible();
  const out = await page.evaluate(() => {
    const b = document.getElementById("campaign-banner");
    const k = document.getElementById("tactical-kpis");
    return { hidden: b.hidden, text: b.textContent.replace(/\s+/g, " "), svg: !!b.querySelector("svg"),
      kpis: k.textContent.replace(/\s+/g, " "),
      title: document.getElementById("actions-title").textContent };
  });
  await ctx.close();
  return { ...out, visible, errors };
}

function assert(cond, msg) { if (!cond) { console.error("FAIL:", msg); process.exit(1); } }

(async () => {
  const browser = await chromium.launch();
  try {
    const p = await load(browser, fixture(PROTECT));
    assert(!p.hidden && p.visible, "panel temporada visible de verdad en Hoy");
    assert(p.kpis.includes("Título 97%"), `97% título en la franja: ${p.kpis}`);
    assert(p.text.includes("PROTEGER"), "chip PROTEGER");
    assert(p.kpis.includes("+222 sobre Francisco"), `ventaja al 2º en la franja: ${p.kpis}`);
    assert(!p.text.includes("97%"), "el panel no repite el % de la franja");
    assert(p.text.includes("Mbappé"), "expuesto a cláusula");
    assert(!/blind/i.test(p.text), "nunca sugiere blindar");
    assert(p.text.includes("3.8 M") || p.text.includes("3,8 M"), `ingreso real en: ${p.text}`);
    assert(p.svg, "sparkline svg");
    assert(p.title === "Movimientos para asegurar", `título: ${p.title}`);
    assert(p.errors.length === 0, `errores consola: ${p.errors.join(" | ")}`);

    const t = await load(browser, fixture(THIN));
    assert(t.text.includes("Historial corto"), `thin: ${t.text}`);

    const n = await load(browser, fixture(undefined));
    assert(!n.text.includes("PROTEGER") && !n.text.includes("título"), "sin season_mode: sin panel temporada");
    assert(n.kpis.includes("Título —"), `sin season_mode la franja no inventa título: ${n.kpis}`);
    assert(n.title === "Movimientos para acercarte", `título por defecto: ${n.title}`);
    assert(n.errors.length === 0, `errores consola sin season_mode: ${n.errors.join(" | ")}`);
  } finally {
    await browser.close();
  }
  console.log("OK");
})();
