// Tests for templates/engine/verify/ui-check.mjs against two fixture pages.
// Run: node --test scripts/tests/ui_check.test.mjs
// Needs Playwright with a Chromium it can launch, and axe-core resolvable from the current
// folder (npm i axe-core). The detector is not run here: it downloads a package.
import { test } from "node:test";
import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(HERE, "..", "..");
const CLI = path.join(ROOT, "templates", "engine", "verify", "ui-check.mjs");
const FIX = path.join(HERE, "fixtures", "ui-check");

function run(...args) {
  const res = spawnSync(process.execPath, [CLI, ...args], { encoding: "utf8", timeout: 120000 });
  const lines = res.stdout.trim().split("\n").filter(Boolean).map((l) => JSON.parse(l));
  return { code: res.status, lines, summary: lines.at(-1), rows: lines.slice(0, -1) };
}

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
