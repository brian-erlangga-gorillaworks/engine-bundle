// Tests for templates/engine/verify/verify-app.mjs against a tiny local app.
// Run: node --test scripts/tests/verify_app.test.mjs   (needs Playwright and a Chromium it can launch)
import { test, before, after } from "node:test";
import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(HERE, "..", "..");
const CLI = path.join(ROOT, "templates", "engine", "verify", "verify-app.mjs");
const work = fs.mkdtempSync(path.join(os.tmpdir(), "verify-app-test-"));

function cliEnv(extra, ...args) {
  const res = spawnSync(process.execPath, [CLI, ...args], {
    cwd: work,
    encoding: "utf8",
    env: { ...process.env, VERIFY_APP_CONFIG: path.join(work, "verify.config.json"), ...extra },
    timeout: 120000,
  });
  let json = null;
  try { json = JSON.parse(res.stdout.trim().split("\n").pop()); } catch { /* left null */ }
  return { code: res.status, json, stderr: res.stderr };
}

const cli = (...args) => cliEnv({}, ...args);

// A stopped command shell alone does not tell us whether its server also exited.
async function assertServerStopped(url) {
  await assert.rejects(fetch(url, { signal: AbortSignal.timeout(3000) }), (err) => err.cause?.code === "ECONNREFUSED");
}

before(() => {
  const base = "http://127.0.0.1:{port}";
  fs.writeFileSync(path.join(work, "verify.config.json"), JSON.stringify({
    app: "Tiny Notes",
    marker: { role: "banner", name: "Tiny Notes" },
    baseUrl: base,
    apiUrl: `${base}/api/`,
    health: { url: `${base}/healthz`, expect: { status: 200 }, revisionField: "revision", expectRevision: "rev-{run}" },
    start: [{ name: "app", cmd: `${JSON.stringify(process.execPath)} ${JSON.stringify(path.join(HERE, "fixtures", "tiny-app.mjs"))} {port}` }],
    env: { APP_DATA_DIR: path.join(work, "data-{run}"), APP_REVISION: "rev-{run}" },
    seed: `${JSON.stringify(process.execPath)} ${JSON.stringify(path.join(HERE, "fixtures", "tiny-seed.mjs"))}`,
    reset: `${JSON.stringify(process.execPath)} ${JSON.stringify(path.join(HERE, "fixtures", "tiny-seed.mjs"))}`,
    artifacts: path.join(work, "artifacts", "{run}"),
    cleanup: { remove: [path.join(work, "data-{run}"), path.join(work, "shared-keep"), path.join(work, "shared-keep", "{run}", "..")] },
    startTimeoutSeconds: 20,
  }));
});

after(() => {
  cli("down");
  fs.rmSync(work, { recursive: true, force: true });
});

test("commands before up report no session", () => {
  const r = cli("doctor");
  assert.equal(r.code, 3);
  assert.match(r.json.error, /no session/);
});

test("a full drive: up, doctor, act, prove, reset, down", (t) => {
  t.after(() => cli("down"));
  const up = cli("up", "--run", "t1");
  assert.equal(up.code, 0, JSON.stringify(up.json) + up.stderr);
  assert.equal(up.json.revision, "rev-t1");

  const doc = cli("doctor");
  assert.equal(doc.code, 0, JSON.stringify(doc.json));
  assert.equal(doc.json.browser.markerFound, true);
  assert.equal(doc.json.revisionOk, true);

  const disabled = cli("browser", "expect", "--role", "button", "--name", "Add note", "--disabled");
  assert.equal(disabled.code, 0, JSON.stringify(disabled.json));

  const fill = cli("browser", "fill", "--role", "textbox", "--name", "Title", "--value", "Release checklist");
  assert.equal(fill.code, 0, JSON.stringify(fill.json));
  assert.equal(fill.json.value, "Release checklist");

  const click = cli("browser", "click", "--role", "button", "--name", "Add note");
  assert.equal(click.code, 0, JSON.stringify(click.json));
  const posts = click.json.requests.filter((r) => r.method === "POST");
  assert.deepEqual(posts, [{ method: "POST", path: "/api/notes", status: 201 }], "exactly one save request");

  const status = cli("browser", "expect", "--role", "status", "--name", "Save status", "--contains", "Note saved");
  assert.equal(status.code, 0, JSON.stringify(status.json));

  const stored = cli("api", "get", "notes");
  assert.equal(stored.code, 0);
  assert.deepEqual(stored.json.body.map((n) => n.title), ["Seed note A", "Seed note B", "Release checklist"]);

  const snap = cli("browser", "snapshot", "--aria", "--path", "artifacts/proof/list.aria.txt");
  assert.equal(snap.code, 0, JSON.stringify(snap.json));
  assert.match(fs.readFileSync(snap.json.path, "utf8"), /Release checklist/);

  const shot = cli("browser", "screenshot", "--path", "artifacts/proof/list.png");
  assert.equal(shot.code, 0);
  assert.ok(fs.statSync(shot.json.path).size > 1000);

  assert.equal(cli("trace", "start").code, 0);
  cli("browser", "goto", "/");
  const tr = cli("trace", "stop", "--path", "artifacts/proof/trace.zip");
  assert.equal(tr.code, 0, JSON.stringify(tr.json));
  assert.ok(fs.existsSync(tr.json.path));

  const reset = cli("reset");
  assert.equal(reset.code, 0, JSON.stringify(reset.json));
  assert.equal(cli("api", "get", "notes").json.body.length, 2);
  assert.equal(cli("browser", "expect", "--text", "Release checklist", "--absent").code, 0);

  const down = cli("down");
  assert.equal(down.code, 0);
  assert.ok(down.json.stopped.includes("app"));
  assert.equal(fs.existsSync(path.join(work, "data-t1")), false, "disposable data removed");
  assert.equal(fs.existsSync(path.join(work, "artifacts", "proof", "list.png")), true, "proof kept");
});

test("a failed check exits 1 and says what was not found", (t) => {
  t.after(() => cli("down"));
  assert.equal(cli("up", "--run", "t2").code, 0);
  const r = cli("browser", "expect", "--role", "button", "--name", "Delete everything", "--timeout", "500");
  assert.equal(r.code, 1);
  assert.equal(r.json.ok, false);
  assert.match(r.json.check, /button "Delete everything"/);
});

test("bad input exits 2 with a hint", () => {
  const noName = cli("browser", "click", "--role", "button");
  assert.equal(noName.code, 2);
  assert.match(noName.json.error, /needs --name/);
  const write = cli("api", "post", "notes");
  assert.equal(write.code, 2);
  assert.match(write.json.error, /only get/);
});

test("two runs side by side get their own port and data", (t) => {
  const a = (cmd, ...rest) => cli(cmd, ...rest, "--run", "pa");
  const b = (cmd, ...rest) => cliEnv({ VERIFY_APP_RUN: "pb" }, cmd, ...rest);
  t.after(() => { a("down"); b("down"); });
  const upA = a("up");
  const upB = b("up");
  assert.equal(upA.code, 0, JSON.stringify(upA.json) + upA.stderr);
  assert.equal(upB.code, 0, JSON.stringify(upB.json) + upB.stderr);
  assert.notEqual(upA.json.url, upB.json.url);
  assert.equal(a("doctor").json.health.revision, "rev-pa");
  assert.equal(b("doctor").json.health.revision, "rev-pb");

  assert.equal(a("browser", "fill", "--role", "textbox", "--name", "Title", "--value", "Only in A").code, 0);
  assert.equal(a("browser", "click", "--role", "button", "--name", "Add note").code, 0);
  assert.equal(b("browser", "expect", "--text", "Only in A", "--absent").code, 0);
  const which = cli("doctor");
  assert.equal(which.code, 2, "with two runs up, a command must name its run");

  assert.equal(a("down").code, 0);
  assert.equal(b("down").code, 0);
  assert.equal(fs.existsSync(path.join(work, "data-pa")), false);
  assert.equal(fs.existsSync(path.join(work, "data-pb")), false);
});

test("a crashed browser session is replaced cleanly, and down leaves nothing running", async (t) => {
  t.after(() => cli("down", "--run", "crash"));
  const first = cli("up", "--run", "crash");
  assert.equal(first.code, 0, JSON.stringify(first.json));
  const session = JSON.parse(fs.readFileSync(path.join(work, ".session-crash.json"), "utf8"));
  process.kill(session.daemon.pid, "SIGKILL");
  const again = cli("up", "--run", "crash");
  assert.equal(again.code, 0, JSON.stringify(again.json));
  assert.equal(cli("doctor", "--run", "crash").code, 0);
  const next = JSON.parse(fs.readFileSync(path.join(work, ".session-crash.json"), "utf8"));
  const down = cli("down", "--run", "crash");
  assert.equal(down.code, 0, JSON.stringify(down.json));
  await assertServerStopped(first.json.url);
  await assertServerStopped(again.json.url);
  for (const pid of [next.daemon.pid, ...next.processes.map((p) => p.pid), ...session.processes.map((p) => p.pid)]) {
    if (process.platform !== "linux") {
      assert.throws(() => process.kill(pid, 0), { code: "ESRCH" });
      continue;
    }
    let state = "gone";
    try { state = fs.readFileSync(`/proc/${pid}/stat`, "utf8").split(") ")[1][0]; } catch { /* gone */ }
    assert.ok(state === "gone" || state === "Z", `pid ${pid} still running (${state})`);
  }
});

test("a start command that backgrounds the server and exits still counts as up", async (t) => {
  const dir = path.join(work, "bg");
  fs.mkdirSync(dir, { recursive: true });
  const cfg = JSON.parse(fs.readFileSync(path.join(work, "verify.config.json"), "utf8"));
  const command = cfg.start[0].cmd;
  cfg.start[0].cmd = process.platform === "win32" ? `start "" /b ${command} >nul 2>&1` : `${command} > /dev/null 2>&1 &`;
  fs.writeFileSync(path.join(dir, "verify.config.json"), JSON.stringify(cfg));
  const bg = (...args) => cliEnv({ VERIFY_APP_CONFIG: path.join(dir, "verify.config.json") }, ...args);
  t.after(() => bg("down"));
  const up = bg("up", "--run", "bg");
  assert.equal(up.code, 0, JSON.stringify(up.json) + up.stderr);
  const doc = bg("doctor");
  assert.equal(doc.code, 0, JSON.stringify(doc.json));
  assert.equal(bg("trace", "start").code, 0);
  assert.equal(bg("trace", "start").code, 1, "a second trace start is a failure");
  const down = bg("down");
  assert.equal(down.code, 0, JSON.stringify(down.json));
  assert.deepEqual(down.json.stopped.sort(), ["app", "browser"]);
  await assertServerStopped(up.json.url);
});

test("run ids that could escape their folder are refused", () => {
  for (const id of ["../x", ".", "..", "-x", "a/b"]) {
    assert.equal(cli("up", "--run", id).code, 2, id);
  }
});

test("api get refuses other hosts; down removes only per-run folders", (t) => {
  t.after(() => cli("down"));
  fs.mkdirSync(path.join(work, "shared-keep"), { recursive: true });
  assert.equal(cli("up", "--run", "t9").code, 0);
  for (const target of ["https://example.invalid/x", "//example.invalid/x"]) {
    const r = cli("api", "get", target);
    assert.equal(r.code, 2, target);
  }
  assert.equal(cli("api", "get", "/notes").code, 0);
  const down = cli("down");
  assert.equal(down.code, 0);
  assert.equal(fs.existsSync(path.join(work, "shared-keep")), true);
  assert.equal(fs.existsSync(path.join(work, "data-t9")), false);
});
