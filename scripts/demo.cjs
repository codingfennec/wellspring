#!/usr/bin/env node
/**
 * Records the ~10s Wellspring demo (docs/demo.webm) with Playwright video
 * capture: sign in → ingest an event → run a simulation → flow canvas →
 * counterfactual diff → shard comparison.
 * Run from /home/anas:
 *   NODE_PATH=/home/anas/node_modules node scripts/demo.cjs
 */
const { spawn, spawnSync } = require("node:child_process");
const { chromium } = require("playwright");
const fs = require("node:fs");
const path = require("node:path");

const PORT = process.env.DEMO_PORT || "8132";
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
    page.on("pageerror", (e) => console.log("pageerror:", e.message));

    // Sign in as the editor.
    await page.goto(BASE);
    await page.fill('input[name="username"]', "worldsmith");
    await page.fill('input[name="password"]', "wellspring-demo");
    await page.click('button[type="submit"]');
    await page.waitForSelector('[aria-label="Toggle inspector"]', { timeout: 10000 });

    // Ingest: one timestamped event into the seeded shard.
    await page.click('button[title="CSV & JSON events"]');
    await page.waitForSelector("text=Event ingest", { timeout: 10000 });
    await page.fill('input[placeholder="empty = default shard"]', "emberfall");
    // Timestamp inside the simulation's default window (last hour) so the run
    // shows the ingested event as applied, not skipped.
    const eventTs = new Date(Date.now() - 60_000).toISOString();
    await page.fill(
      "textarea",
      JSON.stringify([{ timestamp: eventTs, actor: "demo_runner", resource: "iron_ore", delta: 5, reason: "demo" }]),
    );
    await page.click("text=Ingest JSON");
    await page.waitForSelector("text=1 inserted", { timeout: 10000 });
    await page.waitForTimeout(700);

    // Simulation: run the engine over the seeded world; conservation holds.
    await page.click('button[title="Runs & snapshots"]');
    await page.waitForSelector("text=Run a simulation", { timeout: 10000 });
    await page.locator("main select").first().selectOption("emberfall");
    await page.click("text=Run simulation");
    await page.waitForSelector("text=Conservation holds", { timeout: 20000 });
    await page.waitForTimeout(900);

    // Reload so the counterfactual panel picks up the fresh baseline snapshot.
    await page.reload({ waitUntil: "networkidle" });
    await page.waitForSelector('[aria-label="Toggle inspector"]', { timeout: 10000 });
    await page.click('button[title="Runs & snapshots"]');

    // Counterfactual: scale a faucet 0.8× and diff against the baseline run.
    await page.click('button:has-text("+ Add faucets")');
    await page.locator("select").last().selectOption({ index: 1 });
    await page.click("text=Run counterfactual");
    await page.waitForSelector("text=Counterfactual diff", { timeout: 20000 });
    // The diff card renders below the run panel — bring it into view.
    await page.locator("text=Counterfactual diff").scrollIntoViewIfNeeded();
    await page.waitForTimeout(1800);

    // Flow canvas: the gather → craft → consume network with throughput.
    await page.click('button[title="Flow graph"]');
    await page.waitForSelector('svg[aria-label^="Resource flow graph"]', { timeout: 10000 });
    await page.waitForTimeout(1800);

    // Compare: the two seeded ecologies side by side.
    await page.click('button[title="Shard vs shard"]');
    await page.waitForSelector('text=iron_ore', { timeout: 10000 });
    await page.waitForSelector('text=fish', { timeout: 10000 });
    await page.waitForTimeout(1400);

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