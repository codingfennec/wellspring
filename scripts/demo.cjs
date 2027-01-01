#!/usr/bin/env node
/**
 * Records the ~10s Wellspring demo (docs/demo.webm) with Playwright video
 * capture: sign in → canvas → metrics → transfer (export + copy).
 * Run from /home/anas:
 *   NODE_PATH=/home/anas/node_modules node scripts/demo.cjs
 */
const { spawn, spawnSync } = require("node:child_process");
const { chromium } = require("playwright");
const fs = require("node:fs");
const path = require("node:path");

const PORT = process.env.DEMO_PORT || "8131";
const ROOT = __dirname + "/..";
const BASE = `http://127.0.0.1:${PORT}`;

async function waitForHealth(timeoutMs = 30000) {
  const deadline = Date.now() + timeoutMs;
  while (Date.now() < deadline) {
    try {
      const res = await fetch(`${BASE}/api/health`);
      if (res.status === 200) return await res.json();
    } catch {}
    await new Promise((r) => setTimeout(r, 300));
  }
  throw new Error("health endpoint never came up");
}

async function main() {
  spawnSync(".venv/bin/python", ["-m", "backend.seed", "--reset"], { cwd: ROOT, stdio: "ignore" });
  const server = spawn("bash", ["start.sh"], {
    cwd: ROOT,
    env: { ...process.env, PORT },
    stdio: ["ignore", "pipe", "pipe"],
  });
  let serverLog = "";
  server.stdout.on("data", (d) => (serverLog += d));
  server.stderr.on("data", (d) => (serverLog += d));

  try {
    await waitForHealth();
    const browser = await chromium.launch();
    const context = await browser.newContext({
      viewport: { width: 1280, height: 720 },
      recordVideo: { dir: path.join(ROOT, "data", "demo-video"), size: { width: 1280, height: 720 } },
    });
    const page = await context.newPage();

    await page.goto(BASE);
    await page.fill('input[name="username"]', "worldsmith");
    await page.fill('input[name="password"]', "wellspring-demo");
    await page.click('button[type="submit"]');
    await page.waitForSelector('[aria-label="Toggle inspector"]', { timeout: 10000 });
    await page.waitForTimeout(1500);

    // Canvas: the gather → craft → consume network.
    await page.click('text=Canvas');
    await page.waitForSelector("svg", { timeout: 10000 });
    await page.waitForTimeout(2000);

    // Metrics: balance verdict + resource table.
    await page.click('text=Metrics');
    await page.waitForTimeout(1500);

    // Transfer: export the shard model, then import it into a fresh shard.
    await page.click('text=Transfer');
    await page.waitForSelector('select', { timeout: 10000 });
    await page.waitForTimeout(800);

    // Export the model, paste it into the import box, import into a fresh shard.
    page.on("response", (r) => {
      if (r.url().includes("/api/models/import")) console.log("import →", r.status());
    });
    page.on("console", (m) => {
      if (m.type() === "error") console.log("console:", m.text());
    });
    page.on("pageerror", (e) => console.log("pageerror:", e.message));
    const exported = await (await fetch(`${BASE}/api/shards/emberfall/export?format=json`)).text();
    await page.fill('textarea[aria-label="Model document"]', exported);
    console.log("textarea len:", await page.$eval('textarea[aria-label="Model document"]', (t) => t.value.length));
    await page.fill('input[placeholder="empty = the model\'s own key"]', "demo-imported");
    const btn = page.getByRole("button", { name: "Import model", exact: true });
    console.log("buttons:", await btn.count());
    await btn.first().click();
    try {
      await page.waitForSelector('text=imported demo-imported', { timeout: 10000 });
    } catch (err) {
      const panelText = await page.evaluate(() => document.body.innerText.slice(-600));
      console.error("import did not succeed; page tail:\n" + panelText);
      throw err;
    }
    await page.waitForTimeout(2000);

    const video = page.video();
    await context.close();
    await browser.close();

    const src = await video.path();
    const dest = path.join(ROOT, "docs", "demo.webm");
    fs.mkdirSync(path.dirname(dest), { recursive: true });
    fs.copyFileSync(src, dest);
    console.log(`Recorded demo → ${dest} (${fs.statSync(dest).size} bytes)`);
  } finally {
    server.kill("SIGTERM");
  }
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});