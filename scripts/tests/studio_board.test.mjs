// Run: node --test scripts/tests/studio_board.test.mjs
// Install Playwright and Chromium in the working folder, or set NODE_PATH to their location.
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { createServer } from "node:http";
import { createRequire } from "node:module";
import { join } from "node:path";
import { test } from "node:test";

const board = new URL("../../board/", import.meta.url);
const requireFromCwd = createRequire(join(process.cwd(), "studio-test.cjs"));

function findChromium() {
  for (const name of ["playwright", "@playwright/test"]) {
    let packagePath;
    try {
      packagePath = requireFromCwd.resolve(name);
    } catch (error) {
      if (error.code !== "MODULE_NOT_FOUND") throw error;
      continue;
    }
    return requireFromCwd(packagePath).chromium;
  }
  return null;
}

const chromium = findChromium();
const noPlaywright = !chromium && "Install Playwright in the working directory or on NODE_PATH";

async function launch(t) {
  try {
    return await chromium.launch();
  } catch (error) {
    if (!error.message.includes("Executable doesn't exist")) throw error;
    t.skip("Install Chromium with npx playwright install chromium");
    return null;
  }
}

async function serveStudio(t, snapshot, extraAssets = []) {
  const assets = new Map(
    await Promise.all([
      ["/", "studio.html", "text/html"],
      ["/studio.css", "studio.css", "text/css"],
      ["/studio.js", "studio.js", "text/javascript"],
      ["/studio-loops.js", "studio-loops.js", "text/javascript"],
      ["/studio-overview.js", "studio-overview.js", "text/javascript"],
      ["/studio-overview.css", "studio-overview.css", "text/css"],
    ].map(async ([route, file, type]) => [
      route, { type, body: await readFile(new URL(file, board)) },
    ])),
  );
  for (const [route, asset] of extraAssets) assets.set(route, asset);
  const server = createServer((request, response) => {
    if (request.method !== "GET") {
      response.writeHead(405, { Allow: "GET" }).end();
    } else if (request.url === "/api/snapshot") {
      response.writeHead(200, {
        "Content-Type": "application/json",
        "Cache-Control": "no-store",
      }).end(JSON.stringify(snapshot));
    } else if (assets.has(request.url)) {
      const { type, body } = assets.get(request.url);
      response.writeHead(200, { "Content-Type": type + "; charset=utf-8" }).end(body);
    } else {
      response.writeHead(404).end();
    }
  });
  await new Promise((resolve, reject) => {
    server.once("error", reject);
    server.listen(0, "127.0.0.1", resolve);
  });
  t.after(() => new Promise((resolve) => {
    server.close(resolve);
    server.closeAllConnections();
  }));
  return "http://127.0.0.1:" + server.address().port;
}

test("Studio opens the bundled demo and inspects a desktop desk", { skip: noPlaywright, timeout: 15000 }, async (t) => {
  const browser = await launch(t);
  if (!browser) return;
  t.after(() => browser.close());

  const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } });
  page.setDefaultTimeout(6000);
  const errors = [];
  page.on("pageerror", (error) => errors.push(error.message));
  await page.goto(new URL("studio.html", board).href);
  await page.getByText("Illustrative snapshot", { exact: true }).waitFor();

  const frontend = page.getByRole("button", { name: /^Frontend · 2 workers$/ });
  await frontend.click();
  assert.equal(await frontend.getAttribute("aria-pressed"), "true");
  assert.equal(await page.locator("#roster .worker").count(), 2);

  const office = page.locator(".office").filter({ has: frontend });
  await office.getByRole("button", { name: /^Inspect Mira\b/ }).click();
  await page.locator("#stage").getByRole("heading", { name: "Mira" }).waitFor();
  assert.deepEqual(errors, []);
});

test("Studio separates active desks from the mobile roster and keeps inspection through refresh", { skip: noPlaywright, timeout: 25000 }, async (t) => {
  const browser = await launch(t);
  if (!browser) return;
  t.after(() => browser.close());

  const workers = [
    ["Ada", "QA", "active"],
    ["Bea", "QA", "active"],
    ["Cora", "QA", "active"],
    ["Dana", "QA", "active"],
    ["Eli", "Backend", "active"],
    ["Fia", "Backend", "active"],
    ["Gia", "Backend", "completed"],
    ["Hao", "Backend", "completed"],
  ].map(([name, department, status], index) => ({
    id: "worker-" + (index + 1),
    name,
    department,
    role: name === "Dana" ? "Verifier" : "Builder",
    status,
    model: "test-model",
    task: "Initial assignment",
  }));
  const snapshot = {
    repo: "studio-smoke",
    feature: "synthetic-studio-branch",
    displayName: "Synthetic Studio",
    scope: "root and descendants",
    asOf: "2026-01-01T00:00:00Z",
    pc: { workerCount: 8, activeCount: 6, rootThreadId: "synthetic-root" },
    workers,
    items: [
      { id: "DEMO-3", title: "Verify uploaded timesheet", status: "blocked", department: "QA" },
      { id: "DEMO-1", title: "Finished fixture", status: "done", department: "QA" },
    ],
    loops: [
      {
        id: "current-round", issue: "DEMO-3", status: "verifying", active: true,
        round: 2, sha: "123abc4", reds: 0, ambers: 1,
        seats: [{ id: "worker-4", role: "Verifier", active: true, source: "native-pc" }],
        provenance: { status: "native-pc", active: "native-pc" },
      },
      {
        id: "saved-round", issue: "DEMO-1", status: "waiting", active: false,
        round: 1, sha: "789def0", reds: 2, ambers: 0,
        seats: [{ id: "former-verifier", role: "Verifier", active: false, source: "saved-state" }],
        provenance: { status: "saved-state", active: "saved-state" },
      },
    ],
    events: [],
    proofs: [],
  };

  const origin = await serveStudio(t, snapshot);

  const page = await browser.newPage({
    viewport: { width: 390, height: 900 },
    isMobile: true,
    hasTouch: true,
  });
  page.setDefaultTimeout(6000);
  const errors = [];
  page.on("pageerror", (error) => errors.push(error.message));
  await page.goto(origin);
  await page.getByText("Local Codex", { exact: true }).waitFor();
  await page.getByRole("heading", { level: 1, name: "Synthetic Studio" }).waitFor();
  assert.equal(await page.locator("#project").textContent(), "studio-smoke · This chat and its child agents");

  const loops = page.locator("#loops");
  await loops.getByRole("heading", { name: "Verification loops" }).waitFor();
  await page.locator("#loopStatus").filter({ hasText: /^1 active verification loop$/ }).waitFor();
  const activeRound = loops.locator(".loop").filter({ hasText: "DEMO-3" });
  const savedRound = loops.locator(".loop").filter({ hasText: "DEMO-1" });
  await activeRound.getByText(/Round 2/).waitFor();
  await activeRound.getByText(/123abc4/).waitFor();
  await activeRound.getByText("Active · Local Codex turn", { exact: true }).waitFor();
  await activeRound.getByText("1 amber", { exact: true }).waitFor();
  await activeRound.getByRole("button", { name: /Dana/ }).click();
  await page.locator("#stage").getByRole("heading", { name: "Dana" }).waitFor();
  await savedRound.getByText("Recorded · Waiting", { exact: true }).waitFor();
  await savedRound.getByText(/Round 1/).waitFor();
  await savedRound.getByText(/789def0/).waitFor();
  await savedRound.getByText("2 red", { exact: true }).waitFor();
  assert.equal(await savedRound.getByRole("button", { name: /former-verifier/i }).count(), 0);
  await page.getByRole("button", { name: "All teams" }).click();

  const backend = page.getByRole("button", { name: "Backend · 2 active / 4 assigned" });
  await backend.click();
  const backendOffice = page.locator(".office").filter({ has: backend });
  const roster = page.locator("#roster .worker");
  assert.equal(await backend.locator(".room-count").textContent(), "2 active / 4 assigned");
  assert.equal(await backendOffice.locator(".station").count(), 2);
  assert.equal(await backendOffice.locator(".room .lit").count(), 2);
  assert.equal(await backendOffice.getByRole("button", { name: /^Inspect (Gia|Hao)\b/ }).count(), 0);
  assert.equal(await roster.count(), 4);
  assert.match(await roster.filter({ hasText: "Gia" }).textContent(), /completed/i);

  const completed = page.getByRole("button", { name: /^2\s*Completed$/ });
  await completed.click();
  assert.equal(await completed.getAttribute("aria-pressed"), "true");
  assert.equal(await roster.count(), 2);
  await roster.getByRole("button", { name: "Gia" }).waitFor();
  await roster.getByRole("button", { name: "Hao" }).waitFor();
  assert.equal(await backendOffice.getByRole("button", { name: /^Inspect (Gia|Hao)\b/ }).count(), 0);
  await page.getByRole("button", { name: "All teams" }).click();

  const qa = page.getByRole("button", { name: "QA · 4 active / 4 assigned" });
  await qa.click();
  const office = page.locator(".office").filter({ has: qa });
  const firstPage = office.getByRole("button", { name: /^Next desks in QA · Showing 1–3 of 4$/ });
  await firstPage.waitFor();
  assert.equal(await office.locator(".station").count(), 3);
  await firstPage.click();

  const secondPage = office.getByRole("button", { name: /^Next desks in QA · Showing 4–4 of 4$/ });
  await secondPage.waitFor();
  assert.equal(await office.locator(".station").count(), 1);
  await office.getByRole("button", { name: /^Inspect Dana\b/ }).click();

  const inspector = page.locator("#stage");
  await inspector.getByRole("heading", { name: "Dana" }).waitFor();
  await inspector.getByText(/test-model/).waitFor();
  await inspector.getByText("Initial assignment").waitFor();
  workers[3].task = "Updated assignment";
  snapshot.asOf = "2026-01-01T00:00:02Z";

  await inspector.getByText("Updated assignment").waitFor();
  await inspector.getByRole("heading", { name: "Dana" }).waitFor();
  assert.equal(await qa.getAttribute("aria-pressed"), "true");
  assert.equal(await secondPage.isVisible(), true);
  await secondPage.click();
  await firstPage.waitFor();
  assert.equal(await office.locator(".station").count(), 3);

  snapshot.runState = "paused";
  snapshot.asOf = "2026-01-01T00:00:04Z";
  snapshot.items = [
    { id: "DEMO-1", title: "Finished fixture", status: "done", department: "QA" },
    { id: "DEMO-2", title: "DEMO-2", status: "blocked", department: "QA" },
    { id: "DEMO-3", title: "Verify uploaded timesheet", status: "blocked", department: "QA" },
  ];
  await page.getByRole("status").filter({ hasText: /^Paused$/ }).waitFor();
  await page.locator("#pauseInfo").filter({ hasText: /Production work paused/i }).waitFor();
  await page.getByRole("button", { name: "QA · 3 issues" }).waitFor();
  await inspector.getByRole("heading", { name: "Verify uploaded timesheet" }).waitFor();
  await page.locator("#loopStatus").filter({ hasText: /Production paused/i }).waitFor();
  await savedRound.getByText(/789def0/).waitFor();
  await savedRound.getByText("2 red", { exact: true }).waitFor();
  assert.equal(await activeRound.locator(".loop-seat").count(), 0);
  assert.equal(await page.locator("#floor .station").count(), 0);
  assert.equal(await page.locator(".metrics button").count(), 0);
  assert.equal(await roster.count(), 0);
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true);
  assert.deepEqual(errors, []);
});

test("Run overview reports issue progress separately from proof and opens local screenshots", { skip: noPlaywright, timeout: 30000 }, async (t) => {
  const browser = await launch(t);
  if (!browser) return;
  t.after(() => browser.close());

  const briefText = [
    "Feature: Synthetic upload",
    "Tracked issues: 2 of 2 closed",
    "Workflow proof: pending",
  ].join("\n");
  const snapshot = {
    dashboardMode: "run",
    repo: "overview-smoke",
    feature: "synthetic-upload",
    displayName: "Synthetic upload",
    asOf: "2026-01-01T00:00:00Z",
    pc: { workerCount: 1, activeCount: 1, rootThreadId: "synthetic-overview" },
    items: [
      { id: "DEMO-21", title: "Add upload control", status: "done", department: "Frontend" },
      { id: "DEMO-22", title: "Show imported rows", status: "done", department: "QA" },
    ],
    workers: [{ id: "test-verifier", name: "Dana", department: "QA", role: "Verifier", status: "active" }],
    events: [],
    proofs: [{ title: "Persist imported rows", issue: "DEMO-22", status: "pending", kind: "persisted-result" }],
    loops: [{
      id: "overview-verification", issue: "DEMO-22", status: "verifying", active: true,
      seats: [{ id: "test-verifier", role: "Verifier", active: true, source: "native-pc" }],
      provenance: { status: "native-pc", active: "native-pc" },
    }],
    brief: {
      version: 1,
      text: briefText,
      stage: { label: "Evidence under review", source: "saved snapshot", capturedAt: "2026-01-01T00:00:00Z" },
      delivery: {
        available: true, source: "saved issue inventory", scope: "Synthetic upload", capturedAt: "2026-01-01T00:00:00Z",
        observed: 2, total: 2, done: 2, open: 0, excluded: 0, percent: 100, byStatus: [{ status: "Done", count: 2 }],
      },
      proof: {
        status: "pending", counts: { proven: 0, pending: 1, failed: 0 },
        uiWorkflow: "unavailable", persistedResult: "pending", endToEnd: "unavailable",
        demo: { status: "pending", label: "Demo pending", reason: "Persisted result still pending" },
        receipts: [{ title: "Persist imported rows", kind: "persisted-result", status: "pending", issue: "DEMO-22" }],
      },
      blockers: [], nextActions: [], decisions: [], links: [],
    },
    gallery: [
      {
        id: "wide-capture", title: "Upload screen", url: "/api/screenshots/wide-capture", caption: "Synthetic overview fixture",
        issue: "DEMO-21", scope: "Local browser fixture", revision: "123456789012abcdef",
        capturedAt: "2026-01-01T00:00:00Z", width: 2, height: 2,
      },
      {
        id: "phone-capture", title: "Imported rows", url: "/api/screenshots/phone-capture", caption: "Second synthetic view",
        issue: "DEMO-22", scope: "Synthetic phone <i>local</i>", revision: "89abcdef0123456789",
        capturedAt: "2026-01-01T00:00:02Z", width: 2, height: 2,
      },
      { id: "external-capture", title: "External image", url: "https://outside.invalid/image.png" },
    ],
  };

  // Two generated 2×2 solid-color PNGs, served from the fixture's loopback origin.
  const screenshots = [
    ["/api/screenshots/wide-capture", "iVBORw0KGgoAAAANSUhEUgAAAAIAAAACCAIAAAD91JpzAAAAEElEQVR4nGNQa74FRAwQCgAnkgYNW3vTrgAAAABJRU5ErkJggg=="],
    ["/api/screenshots/phone-capture", "iVBORw0KGgoAAAANSUhEUgAAAAIAAAACCAIAAAD91JpzAAAAEElEQVR4nGNQPLYSiBggFAAprgZB6VB0sQAAAABJRU5ErkJggg=="],
  ].map(([route, base64]) => [route, { type: "image/png", body: Buffer.from(base64, "base64") }]);
  const origin = await serveStudio(t, snapshot, screenshots);

  for (const [width, height] of [[1440, 1000], [390, 900]]) {
    const mobile = width === 390;
    const context = await browser.newContext({
      viewport: { width, height },
      isMobile: mobile,
      hasTouch: mobile,
      permissions: ["clipboard-read", "clipboard-write"],
    });
    try {
      const page = await context.newPage();
      page.setDefaultTimeout(6000);
      const errors = [];
      const requests = [];
      page.on("pageerror", (error) => errors.push(error.message));
      page.on("request", (request) => requests.push(request.url()));
      await page.route("**/*", (route) => new URL(route.request().url()).origin === origin
        ? route.continue()
        : route.abort());
      await page.goto(origin);
      await page.getByRole("heading", { level: 1, name: "Synthetic upload" }).waitFor();

      const overview = page.locator("#overview");
      await overview.waitFor();
      assert.equal(await page.locator("#showOverview").getAttribute("aria-pressed"), "true");
      assert.equal(await page.locator("#floorView").isVisible(), false);

      const delivery = overview.locator("#delivery");
      assert.match(await delivery.textContent(), /2\s+of\s+2/i);
      assert.match(await delivery.textContent(), /100\s*%/);
      assert.doesNotMatch(await delivery.textContent(), /workflow (?:passed|proven|verified)/i);
      await overview.getByText("Persist imported rows", { exact: true }).waitFor();
      const proof = overview.locator("#proofSummary");
      assert.match(await proof.textContent(), /Saved result pending/i);
      assert.match(await proof.textContent(), /End-to-end unavailable/i);

      const gallery = overview.locator("#galleryStrip");
      const image = overview.locator("img#galleryImage, #galleryImage img");
      await image.waitFor();
      assert.match(await image.getAttribute("src"), /wide-capture$/);
      await gallery.getByRole("button", { name: /Imported rows/ }).click();
      assert.match(await image.getAttribute("src"), /phone-capture$/);
      await page.waitForFunction(() => {
        const screenshot = document.querySelector("img#galleryImage, #galleryImage img");
        return screenshot?.complete && screenshot.naturalWidth === 2 && screenshot.naturalHeight === 2;
      });
      const meta = overview.locator("#galleryMeta");
      assert.match(await meta.textContent(), /Synthetic phone/);
      assert.match(await meta.textContent(), /89abcdef0123/);
      assert.equal(await meta.locator("i").count(), 0);
      assert.equal(await gallery.getByRole("button", { name: /External image/ }).count(), 0);

      await overview.locator("#openShot").click();
      const dialog = page.locator("#shotDialog");
      await dialog.waitFor();
      assert.match(await dialog.locator("img").getAttribute("src"), /phone-capture$/);
      await page.keyboard.press("ArrowLeft");
      assert.match(await dialog.locator("img").getAttribute("src"), /wide-capture$/);
      await page.keyboard.press("Escape");
      await dialog.waitFor({ state: "hidden" });

      await overview.locator("#copyBrief").click();
      await page.locator("#copyState").filter({ hasText: /^Copied$/ }).waitFor();
      const copied = await page.evaluate(() => navigator.clipboard.readText());
      assert.equal(copied.replace(/\r\n/g, "\n"), briefText);

      await page.locator("#showFloor").click();
      await page.locator("#floorView").waitFor();
      await page.locator("#loopStatus").filter({ hasText: /^1 active verification loop$/ }).waitFor();
      await page.locator("#showOverview").click();
      await overview.waitFor();
      assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true);
      assert.deepEqual(errors, []);
      assert.ok(requests.every((url) => new URL(url).origin === origin));
    } finally {
      await context.close();
    }
  }
});
