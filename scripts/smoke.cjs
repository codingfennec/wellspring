#!/usr/bin/env node
/**
 * Playwright smoke test for the Wellspring vertical slice.
 * Boots start.sh, asserts /api/health 200, and that the SPA shell renders
 * at desktop and mobile widths with no console errors or overflow.
 * Run from /home/anas: NODE_PATH=/home/anas/node_modules node scripts/smoke.cjs
 */
const { spawn, spawnSync } = require("node:child_process");
const { chromium } = require("playwright");

const PORT = process.env.SMOKE_PORT || "8123";
const ROOT = __dirname + "/..";
const BASE = `http://127.0.0.1:${PORT}`;

const failures = [];
function check(name, ok, detail = "") {
  console.log(`${ok ? "PASS" : "FAIL"}  ${name}${detail ? ` — ${detail}` : ""}`);
  if (!ok) failures.push(name);
}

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

// The studio only mounts behind a session; every visit signs in first.
async function loginAs(page, username, password = "wellspring-demo") {
  await page.fill('input[name="username"]', username);
  await page.fill('input[name="password"]', password);
  await page.click('button[type="submit"]');
  await page.waitForSelector('[aria-label="Toggle inspector"]', { timeout: 10000 });
}

async function main() {
  // Ensure a deterministic demo world so throughput assertions hold exactly.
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
    const health = await waitForHealth();
    check("GET /api/health → 200", health.status === "ok" && health.db_ok === true, JSON.stringify(health));

    const browser = await chromium.launch();
    const consoleErrors = [];

    async function visit(width, height, label) {
      const page = await browser.newPage({ viewport: { width, height } });
      page.on("console", (m) => {
        if (m.type() === "error") consoleErrors.push(`${label}: ${m.text()}`);
      });
      page.on("pageerror", (e) => consoleErrors.push(`${label}: ${e.message}`));
      const res = await page.goto(BASE, { waitUntil: "networkidle" });
      check(`${label}: page 200`, res.status() === 200, `status ${res.status()}`);
      await page.waitForSelector("text=Wellspring", { timeout: 10000 });
      await loginAs(page, "worldsmith");
      const overflow = await page.evaluate(
        () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
      );
      check(`${label}: no horizontal overflow`, overflow <= 0, `overflow ${overflow}px`);
      await page.close();
    }

    await visit(1280, 800, "desktop 1280");
    await visit(390, 844, "mobile 390");

    // Exercise the recipe expansion view: linear chain, then the cyclic scenario.
    async function visitFlows(width, height, label) {
      const page = await browser.newPage({ viewport: { width, height } });
      page.on("console", (m) => {
        if (m.type() === "error") consoleErrors.push(`${label}: ${m.text()}`);
      });
      page.on("pageerror", (e) => consoleErrors.push(`${label}: ${e.message}`));
      await page.goto(BASE, { waitUntil: "networkidle" });
      await loginAs(page, "worldsmith");
      if (width < 768) await page.click('[aria-label="Open navigation"]');
      await page.click('button[title="Faucets, sinks, recipes"]');
      await page.waitForSelector("text=Recipe graph expansion", { timeout: 10000 });
      await page.click("text=Expand graph");
      await page.waitForSelector("text=bake_bread", { timeout: 10000 });
      check(`${label}: flows expansion renders edges`, true);
      await page.selectOption("select", "cyclic");
      await page.click("text=Expand graph");
      await page.waitForSelector("text=cycle", { timeout: 10000 });
      check(`${label}: cyclic scenario flags cycle`, true);
      const overflow = await page.evaluate(
        () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
      );
      check(`${label}: flows view no overflow`, overflow <= 0, `overflow ${overflow}px`);
      await page.close();
    }

    await visitFlows(1280, 800, "desktop flows");
    await visitFlows(390, 844, "mobile flows");

    // Exercise the metrics dashboard: seeded shard renders all five metric
    // groups, and selecting a resource opens the inspector with faucets,
    // sinks, and recipes.
    async function visitMetrics(width, height, label) {
      const page = await browser.newPage({ viewport: { width, height } });
      page.on("console", (m) => {
        if (m.type() === "error") consoleErrors.push(`${label}: ${m.text()}`);
      });
      page.on("pageerror", (e) => consoleErrors.push(`${label}: ${e.message}`));
      await page.goto(BASE, { waitUntil: "networkidle" });
      await loginAs(page, "worldsmith");
      if (width < 768) await page.click('[aria-label="Open navigation"]');
      await page.click('button[title="Inflation & velocity"]');
      await page.waitForSelector("text=Balance metrics", { timeout: 10000 });
      await page.waitForSelector("text=Inflation index", { timeout: 10000 });
      await page.waitForSelector("text=Sink → faucet ratio", { timeout: 10000 });
      await page.waitForSelector("text=Top flow edges", { timeout: 10000 });
      await page.waitForSelector("text=dead resources", { timeout: 10000 });
      check(`${label}: dashboard shows all five metric groups`, true);
      await page.waitForSelector("text=Inflationary", { timeout: 10000 });
      check(`${label}: seeded verdict banner renders`, true);
      // Select a resource row → inspector opens with faucets/sinks/recipes.
      await page.click('tbody tr:has-text("iron_ore")');
      await page.waitForSelector('aside[aria-label="Inspector"]', { timeout: 10000 });
      await page.waitForSelector("text=Iron Mine", { timeout: 10000 });
      await page.waitForSelector("text=Ore Weathering", { timeout: 10000 });
      await page.waitForSelector("text=smelt_iron", { timeout: 10000 });
      check(`${label}: resource selection opens inspector detail`, true);
      await page.click('[aria-label="Close inspector"]');
      await page.waitForSelector('aside[aria-label="Inspector"]', { state: "detached", timeout: 10000 });
      check(`${label}: inspector closes`, true);
      const overflow = await page.evaluate(
        () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
      );
      check(`${label}: metrics view no overflow`, overflow <= 0, `overflow ${overflow}px`);
      await page.close();
    }

    await visitMetrics(1280, 800, "desktop metrics");
    await visitMetrics(390, 844, "mobile metrics");

    // Exercise the simulation runner: trigger a run on the seeded world,
    // poll until done, and confirm the conservation verdict renders.
    async function visitSimulations(width, height, label) {
      const page = await browser.newPage({ viewport: { width, height } });
      page.on("console", (m) => {
        if (m.type() === "error") consoleErrors.push(`${label}: ${m.text()}`);
      });
      page.on("pageerror", (e) => consoleErrors.push(`${label}: ${e.message}`));
      await page.goto(BASE, { waitUntil: "networkidle" });
      await loginAs(page, "worldsmith");
      if (width < 768) await page.click('[aria-label="Open navigation"]');
      await page.click('button[title="Runs & snapshots"]');
      await page.waitForSelector("text=Run a simulation", { timeout: 10000 });
      await page.selectOption("select", "emberfall");
      await page.click("text=Run simulation");
      await page.waitForSelector("text=Conservation holds", { timeout: 20000 });
      check(`${label}: simulation run completes with conservation`, true);
      await page.waitForSelector("text=dead resource", { timeout: 10000 });
      check(`${label}: snapshot flags dead resources`, true);
      const overflow = await page.evaluate(
        () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
      );
      check(`${label}: simulations view no overflow`, overflow <= 0, `overflow ${overflow}px`);
      await page.close();
    }

    await visitSimulations(1280, 800, "desktop simulations");
    await visitSimulations(390, 844, "mobile simulations");

    // Exercise the flow canvas: the seeded graph renders with per-edge
    // throughput, and clicking a node pins it into the inspect strip.
    async function visitCanvas(width, height, label) {
      const page = await browser.newPage({ viewport: { width, height } });
      page.on("console", (m) => {
        if (m.type() === "error") consoleErrors.push(`${label}: ${m.text()}`);
      });
      page.on("pageerror", (e) => consoleErrors.push(`${label}: ${e.message}`));
      await page.goto(BASE, { waitUntil: "networkidle" });
      await loginAs(page, "worldsmith");
      if (width < 768) await page.click('[aria-label="Open navigation"]');
      await page.click('button[title="Flow graph"]');
      await page.waitForSelector("text=Flow canvas", { timeout: 10000 });
      await page.selectOption("select", "emberfall");
      await page.waitForSelector('svg[aria-label^="Resource flow graph"]', { timeout: 10000 });
      await page.waitForSelector("text=Iron Mine", { timeout: 10000 });
      await page.waitForSelector("text=120", { timeout: 10000 });
      check(`${label}: canvas renders seeded graph with throughput`, true);
      await page.click("svg >> text=Iron Mine");
      await page.waitForSelector("text=iron_mine", { timeout: 10000 });
      check(`${label}: clicking a node pins it into inspect`, true);
      const overflow = await page.evaluate(
        () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
      );
      check(`${label}: canvas view no overflow`, overflow <= 0, `overflow ${overflow}px`);
      await page.close();
    }

    await visitCanvas(1280, 800, "desktop canvas");
    await visitCanvas(390, 844, "mobile canvas");

    // Exercise the change log: capture two versions with different ranges,
    // then verify the chronological log, expandable diffs, and pairwise compare.
    async function visitChangelog(width, height, label) {
      const page = await browser.newPage({ viewport: { width, height } });
      page.on("console", (m) => {
        if (m.type() === "error") consoleErrors.push(`${label}: ${m.text()}`);
      });
      page.on("pageerror", (e) => consoleErrors.push(`${label}: ${e.message}`));
      await page.goto(BASE, { waitUntil: "networkidle" });
      await loginAs(page, "worldsmith");
      if (width < 768) await page.click('[aria-label="Open navigation"]');
      await page.click('button[title="Runs & snapshots"]');
      await page.waitForSelector("text=Run a simulation", { timeout: 10000 });
      // Target the main form's range inputs (the counterfactual panel below has
      // its own copies) and widen the window on the second run so the two
      // versions genuinely differ — identical windows would diff to nothing.
      const start = page.getByLabel("Start (epoch s)").first();
      const end = page.getByLabel("End (epoch s)").first();
      const startVal = Number(await start.inputValue());
      await end.fill(String(startVal + 3600));
      await page.click("text=Run simulation");
      await page.waitForSelector("text=Conservation holds", { timeout: 20000 });
      await end.fill(String(startVal + 7200));
      await page.click("text=Run simulation");
      await page.waitForSelector("text=Conservation holds", { timeout: 20000 });
      check(`${label}: two versions captured`, true);
      // Open the change log.
      if (width < 768) await page.click('[aria-label="Open navigation"]');
      await page.click('button[title="Snapshot versions"]');
      await page.waitForSelector("text=Version history", { timeout: 10000 });
      await page.waitForSelector("text=/\\d+ changes/", { timeout: 10000 });
      check(`${label}: changelog lists versions with change counts`, true);
      // Expand the newer version's diff → entry rows with signed deltas.
      await page.click('button[title*="Compared against"]');
      await page.waitForSelector("text=Net stock", { timeout: 10000 });
      check(`${label}: expanding a version shows diff entries`, true);
      // Pairwise compare defaults to the two newest versions.
      await page.waitForSelector("text=Compare any two versions", { timeout: 10000 });
      await page.waitForSelector("text=Δ", { timeout: 10000 });
      check(`${label}: pairwise compare renders the delta table`, true);
      const overflow = await page.evaluate(
        () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
      );
      check(`${label}: changelog view no overflow`, overflow <= 0, `overflow ${overflow}px`);
      await page.close();
    }

    await visitChangelog(1280, 800, "desktop changelog");
    await visitChangelog(390, 844, "mobile changelog");

    // Exercise the cross-shard comparison: the two seeded ecologies render a
    // union resource table with signed deltas and mismatch markers.
    async function visitCompare(width, height, label) {
      const page = await browser.newPage({ viewport: { width, height } });
      page.on("console", (m) => {
        if (m.type() === "error") consoleErrors.push(`${label}: ${m.text()}`);
      });
      page.on("pageerror", (e) => consoleErrors.push(`${label}: ${e.message}`));
      await page.goto(BASE, { waitUntil: "networkidle" });
      await loginAs(page, "worldsmith");
      if (width < 768) await page.click('[aria-label="Open navigation"]');
      await page.click('button[title="Shard vs shard"]');
      await page.waitForSelector("text=Ecology comparison", { timeout: 10000 });
      // Both seeded shards are selected by default; the union table shows
      // resources from each ecology with a mismatch marker.
      await page.waitForSelector('text=iron_ore', { timeout: 10000 });
      await page.waitForSelector('text=fish', { timeout: 10000 });
      await page.waitForSelector('text=only in', { timeout: 10000 });
      check(`${label}: comparison renders union table with mismatch markers`, true);
      await page.waitForSelector("text=Inflation index", { timeout: 10000 });
      await page.waitForSelector("text=Dead resources", { timeout: 10000 });
      check(`${label}: metric cards and dead-set panel render`, true);
      // Swap the shards → the faucet-total delta flips sign (−221 → +221).
      await page.click('button[title="Swap the two shards"]');
      await page.waitForSelector("text=+221", { timeout: 10000 });
      check(`${label}: shard swap re-renders the comparison`, true);
      const overflow = await page.evaluate(
        () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
      );
      check(`${label}: compare view no overflow`, overflow <= 0, `overflow ${overflow}px`);
      await page.close();
    }

    await visitCompare(1280, 800, "desktop compare");
    await visitCompare(390, 844, "mobile compare");

    // Exercise the model transfer: export the seeded shard as JSON, import it
    // into a fresh shard through the UI, and confirm malformed documents are
    // rejected with a clear validation error.
    async function visitTransfer(width, height, label) {
      const page = await browser.newPage({ viewport: { width, height } });
      page.on("console", (m) => {
        if (m.type() === "error") consoleErrors.push(`${label}: ${m.text()}`);
      });
      page.on("pageerror", (e) => consoleErrors.push(`${label}: ${e.message}`));
      await page.goto(BASE, { waitUntil: "networkidle" });
      await loginAs(page, "worldsmith");
      if (width < 768) await page.click('[aria-label="Open navigation"]');
      await page.click('button[title="Export & import models"]');
      await page.waitForSelector("text=Model transfer", { timeout: 10000 });
      const shardSelect = page.locator("main select").first();
      await shardSelect.waitFor({ timeout: 10000 });
      check(`${label}: transfer view lists seeded shards`, await shardSelect.inputValue() === "emberfall");

      // Download the JSON export — the blob download fires a real download event.
      const download = page.waitForEvent("download", { timeout: 10000 });
      await page.click("text=Download file");
      const file = await download;
      check(`${label}: export downloads a model file`, file.suggestedFilename() === "emberfall_model.json", file.suggestedFilename());

      // Round-trip through the UI: paste the export, import under a fresh key.
      const modelText = await page.evaluate(() =>
        fetch("/api/shards/emberfall/export?format=json").then((r) => r.text()),
      );
      await page.fill('textarea[aria-label="Model document"]', modelText);
      const targetKey = width < 768 ? "smoke_import_mobile" : "smoke_import_desktop";
      await page.fill('input[placeholder="empty = the model\'s own key"]', targetKey);
      // Scope to <main>: the rail's "Export & import models" hint also matches.
      await page.locator('main button:has-text("Import model")').first().click();
      await page.waitForSelector(`text=imported ${targetKey}`, { timeout: 10000 });
      check(`${label}: model import creates a fresh shard`, true);

      // Malformed document → clear validation error, no crash.
      await page.fill('textarea[aria-label="Model document"]', "{oops");
      await page.locator('main button:has-text("Import model")').first().click();
      await page.waitForSelector('[role="alert"]:has-text("JSON parse error")', { timeout: 10000 });
      check(`${label}: malformed import reports a validation error`, true);

      const overflow = await page.evaluate(
        () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
      );
      check(`${label}: transfer view no overflow`, overflow <= 0, `overflow ${overflow}px`);
      await page.close();
    }

    await visitTransfer(1280, 800, "desktop transfer");
    await visitTransfer(390, 844, "mobile transfer");

    // E2E persistence: sign in as the editor, ingest one event through the UI,
    // reload the page, and confirm both the session and the event survived.
    async function visitPersistence(width, height, label) {
      const page = await browser.newPage({ viewport: { width, height } });
      page.on("console", (m) => {
        if (m.type() === "error") consoleErrors.push(`${label}: ${m.text()}`);
      });
      page.on("pageerror", (e) => consoleErrors.push(`${label}: ${e.message}`));
      await page.goto(BASE, { waitUntil: "networkidle" });
      await loginAs(page, "worldsmith");
      if (width < 768) await page.click('[aria-label="Open navigation"]');
      await page.click('button[title="CSV & JSON events"]');
      await page.waitForSelector("text=Event ingest", { timeout: 10000 });
      await page.fill('input[placeholder="empty = default shard"]', "emberfall");
      await page.fill(
        "textarea",
        '[{"timestamp":"2026-01-15T09:00:00Z","actor":"smoke_runner","resource":"iron_ore","delta":5,"reason":"smoke"}]',
      );
      await page.click("text=Ingest JSON");
      await page.waitForSelector("text=1 inserted", { timeout: 10000 });
      check(`${label}: editor ingest persists through the UI`, true);
      await page.reload({ waitUntil: "networkidle" });
      // Session survived the reload: studio mounts, not the login screen.
      await page.waitForSelector('[aria-label="Toggle inspector"]', { timeout: 10000 });
      check(`${label}: session survives page reload`, true);
      if (width < 768) await page.click('[aria-label="Open navigation"]');
      await page.click('button[title="CSV & JSON events"]');
      await page.waitForSelector("text=smoke_runner", { timeout: 10000 });
      check(`${label}: ingested event visible after reload`, true);
      const overflow = await page.evaluate(
        () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
      );
      check(`${label}: ingest view no overflow`, overflow <= 0, `overflow ${overflow}px`);
      await page.close();
    }

    await visitPersistence(1280, 800, "desktop persistence");
    await visitPersistence(390, 844, "mobile persistence");

    // Viewer gating: scout sees read-only notes instead of write forms, and
    // signing out returns to the login screen.
    async function visitViewer(width, height, label) {
      const page = await browser.newPage({ viewport: { width, height } });
      page.on("console", (m) => {
        if (m.type() === "error") consoleErrors.push(`${label}: ${m.text()}`);
      });
      page.on("pageerror", (e) => consoleErrors.push(`${label}: ${e.message}`));
      await page.goto(BASE, { waitUntil: "networkidle" });
      await loginAs(page, "scout");
      await page.waitForSelector('text=viewer', { timeout: 10000 });
      check(`${label}: viewer role chip renders`, true);
      if (width < 768) await page.click('[aria-label="Open navigation"]');
      await page.click('button[title="CSV & JSON events"]');
      await page.waitForSelector("text=Viewer role — event ingest is editor-only", { timeout: 10000 });
      const ingestButtons = await page.locator('button:has-text("Ingest JSON")').count();
      check(`${label}: viewer sees no ingest form`, ingestButtons === 0, `found ${ingestButtons}`);
      if (width < 768) await page.click('[aria-label="Open navigation"]');
      await page.click('button[title="Runs & snapshots"]');
      await page.waitForSelector("text=Viewer role — running simulations and counterfactuals is editor-only", { timeout: 10000 });
      const runButtons = await page.locator('button:has-text("Run simulation")').count();
      check(`${label}: viewer sees no run form`, runButtons === 0, `found ${runButtons}`);
      await page.click('[aria-label="Sign out"]');
      await page.waitForSelector("text=Demo accounts", { timeout: 10000 });
      check(`${label}: sign out returns to the login screen`, true);
      const overflow = await page.evaluate(
        () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
      );
      check(`${label}: viewer view no overflow`, overflow <= 0, `overflow ${overflow}px`);
      await page.close();
    }

    await visitViewer(1280, 800, "desktop viewer");
    await visitViewer(390, 844, "mobile viewer");

    check("no console errors / uncaught exceptions", consoleErrors.length === 0, consoleErrors.join(" | "));
    await browser.close();
  } catch (err) {
    check("smoke run", false, err.message);
    console.error(serverLog.slice(-2000));
  } finally {
    server.kill("SIGTERM");
  }

  if (failures.length) {
    console.error(`\n${failures.length} failure(s): ${failures.join(", ")}`);
    process.exit(1);
  }
  console.log("\nSmoke test passed.");
}

main();