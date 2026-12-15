// Tests for templates/engine/verify/ui-check.mjs against two fixture pages.
// Run: node --test scripts/tests/ui_check.test.mjs
// Needs Playwright with a Chromium it can launch, and axe-core resolvable from the current
// folder (npm i axe-core). The detector is not run here: it downloads a package.
import { test } from "node:test";
import http from "node:http";
import assert from "node:assert/strict";
import { spawn, spawnSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(HERE, "..", "..");
const CLI = path.join(ROOT, "templates", "engine", "verify", "ui-check.mjs");
const FIX = path.join(HERE, "fixtures", "ui-check");

function runEnv(env, ...args) {
  const res = spawnSync(process.execPath, [CLI, ...args], { encoding: "utf8", timeout: 120000, env: { ...process.env, ...env } });
  const lines = res.stdout.trim().split("\n").filter(Boolean).map((l) => JSON.parse(l));
  return { code: res.status, lines, summary: lines.at(-1), rows: lines.slice(0, -1) };
}

const run = (...args) => runEnv({}, ...args);

const rules = (row, colour) => row[colour].map((f) => f.rule);

test("a clean page passes at both default widths and writes screenshots", () => {
  const shots = fs.mkdtempSync(path.join(os.tmpdir(), "ui-check-shots-"));
  const r = run(path.join(FIX, "good.html"), "--shots", shots);
  assert.equal(r.code, 0, JSON.stringify(r.lines));
  assert.deepEqual(r.rows.map((row) => row.width), [1440, 390]);
  for (const row of r.rows) {
    assert.deepEqual(row.red, []);
    assert.ok(fs.existsSync(row.shot), `missing ${row.shot}`);
  }
  assert.deepEqual(fs.readdirSync(shots).sort(), ["good.html-1440.png", "good.html-390.png"]);
  assert.equal(r.summary.ok, true);
});

test("a broken page is red for each failure a user would hit", () => {
  const r = run(path.join(FIX, "bad.html"));
  assert.equal(r.code, 1);
  const [wide, phone] = r.rows;
  for (const row of [wide, phone]) {
    for (const rule of ["color-contrast", "html-has-lang", "label", "focus-visible", "not-reachable"]) {
      assert.ok(rules(row, "red").includes(rule), `${row.width}: expected ${rule} in ${JSON.stringify(row.red)}`);
    }
  }
  // The page only scrolls sideways on the phone.
  assert.ok(!rules(wide, "red").includes("no-sideways-scroll"));
  assert.ok(rules(phone, "red").includes("no-sideways-scroll"));
  const missed = phone.red.find((f) => f.rule === "not-reachable");
  assert.deepEqual(missed.where, ['a "After the trap"']);
  assert.equal(r.summary.ok, false);
});

test("--ignore leaves out a rule the design note accepted", () => {
  const r = run(path.join(FIX, "bad.html"), "--widths", "390", "--ignore", "color-contrast,no-sideways-scroll");
  assert.equal(r.rows.length, 1);
  assert.ok(!rules(r.rows[0], "red").includes("color-contrast"));
  assert.ok(!rules(r.rows[0], "red").includes("no-sideways-scroll"));
  assert.ok(rules(r.rows[0], "red").includes("label"));
});

test("a file target keeps its language and state query", () => {
  const r = run(`${path.join(FIX, "good.html")}?lang=fr-CA&state=empty`, "--widths", "390");
  assert.equal(r.code, 0, JSON.stringify(r.lines));
  assert.match(r.rows[0].target, /\?lang=fr-CA&state=empty$/);
});

test("bad input exits 2 with a reason", () => {
  for (const args of [[], ["nope.html"], [path.join(FIX, "good.html"), "--widths", "12"], [path.join(FIX, "good.html"), "--detector", "other"], [path.join(FIX, "good.html"), "--detector-version", "latest"], [path.join(FIX, "good.html"), "--colour", "red"]]) {
    const r = run(...args);
    assert.equal(r.code, 2, `args ${args.join(" ")}`);
    assert.equal(r.summary.ok, false);
    assert.ok(r.summary.error);
  }
});

test("standard controls pass: radio group, disabled fieldset, shadow DOM, same-origin frame, open modal", () => {
  const r = run(path.join(FIX, "widgets.html"), path.join(FIX, "dialog.html"), "--widths", "1440");
  assert.equal(r.code, 0, JSON.stringify(r.lines));
  for (const row of r.rows) assert.deepEqual(row.red, [], `${row.target}: ${JSON.stringify(row.red)}`);
});

test("the keyboard walk goes inside shadow roots and same-origin frames", () => {
  const r = run(path.join(FIX, "widgets-no-focus.html"), "--widths", "1440");
  assert.equal(r.code, 1);
  const names = r.rows[0].red.filter((f) => f.rule === "focus-visible").map((f) => f.what.match(/"([^"]+)"/)[1]);
  assert.deepEqual(names, ["Inside one", "Inside two", "Help one", "Help two"]);
  assert.ok(!rules(r.rows[0], "red").includes("not-reachable"));
});

test("two targets with the same file name keep both screenshots", () => {
  const shots = fs.mkdtempSync(path.join(os.tmpdir(), "ui-check-shots-"));
  const r = run(path.join(FIX, "good.html"), path.join(FIX, "same-name", "good.html"), "--widths", "390", "--shots", shots);
  assert.equal(r.code, 0, JSON.stringify(r.lines));
  assert.deepEqual(fs.readdirSync(shots).sort(), ["good.html-2-390.png", "good.html-390.png"]);
});

test("--ignore followed by a target is refused, so no screen is skipped silently", () => {
  const r = run("--ignore", path.join(FIX, "good.html"), path.join(FIX, "bad.html"));
  assert.equal(r.code, 2);
  assert.match(r.summary.error, /looks like a target/);
});

test("focus drawn on a pseudo-element or a wrapper counts; links in a closed disclosure are not required", () => {
  const r = run(path.join(FIX, "focus-styles.html"), "--widths", "1440,390");
  assert.equal(r.code, 0, JSON.stringify(r.lines));
});

test("a style change that draws nothing is not visible focus", () => {
  const r = run(path.join(FIX, "fake-focus.html"), "--widths", "1440");
  assert.equal(r.code, 1);
  assert.deepEqual(rules(r.rows[0], "red"), ["focus-visible"]);
});

test("a page served with a strict Content-Security-Policy is still checked", async () => {
  const body = fs.readFileSync(path.join(FIX, "good.html"));
  const server = http.createServer((req, res) => {
    res.writeHead(200, { "content-type": "text/html", "content-security-policy": "default-src 'self'; script-src 'self'" });
    res.end(body);
  });
  await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
  try {
    const url = `http://127.0.0.1:${server.address().port}/`;
    const res = await new Promise((resolve) => {
      const child = spawn(process.execPath, [CLI, url, "--widths", "1440"], { stdio: ["ignore", "pipe", "pipe"] });
      let out = "";
      child.stdout.on("data", (d) => { out += d; });
      child.on("close", (code) => resolve({ code, out }));
    });
    assert.equal(res.code, 0, res.out);
  } finally {
    server.close();
  }
});

test("detector findings are amber, run once per file, and a bad output never stops the run", (t) => {
  const work = fs.mkdtempSync(path.join(os.tmpdir(), "ui-check-detector-"));
  t.after(() => fs.rmSync(work, { recursive: true, force: true }));
  const count = path.join(work, "count");
  const output = path.join(work, "out.json");
  const good = path.join(work, "a & b.html");
  fs.copyFileSync(path.join(FIX, "good.html"), good);
  const env = {
    // Replicate an inherited Windows desktop PATH longer than cmd.exe's limit.
    PATH: [path.join(FIX, "fakebin"), process.env.PATH, ...(process.platform === "win32"
      ? Array(Math.ceil(8300 / (work.length + 1))).fill(work) : [])].join(path.delimiter),
    npm_config_offline: "true",
    UI_CHECK_EXPECTED_TARGET: good, UI_CHECK_FAKE_COUNT: count, UI_CHECK_FAKE_DETECTOR: output,
  };

  fs.writeFileSync(output, JSON.stringify([{ antipattern: "overused-font", name: "Overused font", snippet: "Primary font: inter", category: "slop" }]));
  let r = runEnv(env, `${good}?state=a`, `${good}?state=b`, "--widths", "390", "--detector", "impeccable");
  assert.equal(r.code, 0, JSON.stringify(r.lines));
  assert.deepEqual(r.rows.map((row) => rules(row, "amber")), [["overused-font"], []]);
  assert.equal(fs.readFileSync(count, "utf8").trim().split("\n").length, 1);

  r = runEnv(env, good, "--widths", "390", "--detector", "impeccable", "--ignore", "overused-font");
  assert.deepEqual(rules(r.rows[0], "amber"), []);

  fs.writeFileSync(output, JSON.stringify({ findings: [] }));
  r = runEnv(env, good, "--widths", "390", "--detector", "impeccable");
  assert.equal(r.code, 0, JSON.stringify(r.lines));
  assert.deepEqual(rules(r.rows[0], "amber"), ["did-not-run"]);

  r = runEnv({ ...env, UI_CHECK_FAKE_EXIT: "1" }, good, "--widths", "390", "--detector", "impeccable");
  assert.equal(r.code, 0, JSON.stringify(r.lines));
  assert.deepEqual(rules(r.rows[0], "amber"), ["did-not-run"]);
});

test("focus drawn far from the control counts: a whole-card link, a search box ringed by its wrapper", () => {
  const r = run(path.join(FIX, "focus-far.html"), "--widths", "1440,390");
  assert.equal(r.code, 0, JSON.stringify(r.lines));
});

test("smooth scrolling does not hide missing focus", () => {
  const r = run(path.join(FIX, "smooth-scroll.html"), "--widths", "1440");
  assert.equal(r.code, 1);
  assert.equal(r.rows[0].red.filter((f) => f.rule === "focus-visible").length, 4);
});

test("a page that changes by itself is left to a person, never passed", () => {
  const r = run(path.join(FIX, "moving.html"), "--widths", "1440");
  assert.ok(rules(r.rows[0], "amber").includes("focus-unstable"), JSON.stringify(r.rows[0]));
});

test("--help shows the exit codes", () => {
  const res = spawnSync(process.execPath, [CLI, "--help"], { encoding: "utf8" });
  assert.equal(res.status, 0);
  assert.match(res.stdout, /3 when it cannot run/);
});
