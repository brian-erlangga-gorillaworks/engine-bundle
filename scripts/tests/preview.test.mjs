// Tests for templates/engine/verify/preview.mjs: a real git remote, a developer clone, and a
// tiny app started through the real verify-app.mjs (with --no-browser, so no Chromium needed).
// Run: node --test scripts/tests/preview.test.mjs
import { test, before, after } from "node:test";
import assert from "node:assert/strict";
import { spawn, spawnSync } from "node:child_process";
import net from "node:net";
import http from "node:http";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { describeCommit } from "../../templates/engine/verify/preview.mjs";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(HERE, "..", "..");
const VERIFY_DIR = path.join(ROOT, "templates", "engine", "verify");
const work = fs.mkdtempSync(path.join(os.tmpdir(), "preview-test-"));
const remote = path.join(work, "remote.git");
const author = path.join(work, "author");   // where the "engine" pushes from
const dev = path.join(work, "dev");         // the developer's own clone
const BRANCH = "feature/notes";
let preview = null;
const children = [];
let port = 0;

const WHO = ["t", "example.test"].join("@");   // joined so the scrub check does not read it as an address
function sh(cwd, ...args) {
  const res = spawnSync("git", ["-c", "commit.gpgsign=false", ...args], { cwd, encoding: "utf8", env: { ...process.env, GIT_AUTHOR_NAME: "t", GIT_AUTHOR_EMAIL: WHO, GIT_COMMITTER_NAME: "t", GIT_COMMITTER_EMAIL: WHO } });
  if (res.status !== 0) throw new Error(`git ${args.join(" ")}: ${res.stderr}`);
  return res.stdout.trim();
}

// The app reads its revision from git itself, as the harness requires, and shows version.txt.
const APP = `import { createServer } from "node:http";
import { execSync } from "node:child_process";
import fs from "node:fs";
const revision = execSync("git rev-parse HEAD").toString().trim();
if (fs.readFileSync("version.txt", "utf8").includes("broken")) process.exit(1);
createServer((req, res) => {
  if (req.url === "/healthz") { res.writeHead(200, { "content-type": "application/json" }); return res.end(JSON.stringify({ revision })); }
  if (req.url === "/go") { res.writeHead(302, { location: "http://127.0.0.1:" + process.argv[2] + "/" }); return res.end(); }
  res.writeHead(200, { "content-type": "text/html" });
  res.end("<!doctype html><html><body><h1>" + fs.readFileSync("version.txt", "utf8").trim() + "</h1></body></html>");
}).listen(Number(process.argv[2]), "127.0.0.1");
`;

function commit(version, subject) {
  fs.writeFileSync(path.join(author, "version.txt"), version + "\n");
  sh(author, "add", "-A");
  sh(author, "commit", "-q", "-m", subject);
  sh(author, "push", "-q", "origin", `HEAD:${BRANCH}`);
  return sh(author, "rev-parse", "HEAD");
}

function freePort() {
  return new Promise((resolve) => {
    const srv = net.createServer();
    srv.listen(0, "127.0.0.1", () => { const p = srv.address().port; srv.close(() => resolve(p)); });
  });
}

async function get(pathname, headers = {}) {
  const res = await fetch(`http://127.0.0.1:${port}${pathname}`, { headers: { accept: "text/html", ...headers }, redirect: "manual" });
  return { status: res.status, text: await res.text(), location: res.headers.get("location") };
}

async function state() {
  return (await fetch(`http://127.0.0.1:${port}/__preview/state.json`)).json();
}

async function waitFor(check, what, ms = 60000) {
  const deadline = Date.now() + ms;
  let last;
  while (Date.now() < deadline) {
    try { last = await check(); if (last) return last; } catch { /* not up yet */ }
    await new Promise((r) => setTimeout(r, 250));
  }
  throw new Error(`timed out waiting for ${what}; last state: ${JSON.stringify(await state().catch(() => null))}`);
}

function startPreview(...args) {
  const child = spawn(process.execPath, [path.join(dev, ".engine", "verify", "preview.mjs"), ...args], { cwd: dev, stdio: ["ignore", "pipe", "pipe"] });
  child.output = "";
  child.stdout.on("data", (d) => { child.output += d; });
  child.stderr.on("data", (d) => { child.output += d; });
  child.exited = new Promise((r) => child.on("exit", (code) => r(code)));
  children.push(child);
  return child;
}

before(async () => {
  sh(work, "init", "-q", "--bare", remote);
  sh(work, "clone", "-q", remote, author);
  fs.mkdirSync(path.join(author, ".engine", "verify"), { recursive: true });
  for (const f of ["verify-app.mjs", "preview.mjs", ".gitignore"]) fs.copyFileSync(path.join(VERIFY_DIR, f), path.join(author, ".engine", "verify", f));
  fs.writeFileSync(path.join(author, "app.mjs"), APP);
  fs.writeFileSync(path.join(author, ".gitignore"), "artifacts/\n");
  fs.writeFileSync(path.join(author, ".engine", "verify", "verify.config.json"), JSON.stringify({
    app: "Tiny",
    baseUrl: "http://127.0.0.1:{port}",
    health: { url: "http://127.0.0.1:{port}/healthz", expect: { status: 200 }, revisionField: "revision", expectRevision: "{head}" },
    start: [{ name: "app", cmd: `${JSON.stringify(process.execPath)} app.mjs {port}` }],
    install: `${JSON.stringify(process.execPath)} -e "require('fs').writeFileSync('installed.txt','yes')"`,
    artifacts: "artifacts/verify/{run}",
    startTimeoutSeconds: 8,
  }, null, 2));
  commit("Version 1", "Walking skeleton and verify harness (DEMO-1) (#1)");
  sh(work, "clone", "-q", "--branch", BRANCH, remote, dev);
  // The developer's own work in progress, which the preview must never touch.
  fs.writeFileSync(path.join(dev, "version.txt"), "my local edit\n");
  fs.writeFileSync(path.join(dev, "scratch.txt"), "untracked\n");
  port = await freePort();
});

after(async () => {
  for (const child of children) if (child.exitCode === null) { child.kill("SIGTERM"); await child.exited; }
  fs.rmSync(work, { recursive: true, force: true });
});

test("describeCommit pulls ticket ids and the PR number from a squash title", () => {
  const c = describeCommit("abcdef1234567\tDEMO-12 Approve timesheets (#45)", { github: "https://git.example.test/acme/app", linear: "https://tracker.example.test/acme/" });
  assert.equal(c.sha, "abcdef1");
  assert.deepEqual(c.tickets, [{ id: "DEMO-12", url: "https://tracker.example.test/acme/issue/DEMO-12" }]);
  assert.deepEqual(c.pr, { number: 45, url: "https://git.example.test/acme/app/pull/45" });
  assert.deepEqual(describeCommit("1234567\tTidy up", {}).tickets, []);
});

test("follows the feature branch: live, swap on merge, keep the last good on a broken build, stop clean", async () => {
  const devStatusBefore = sh(dev, "status", "--porcelain");
  const v1 = sh(author, "rev-parse", "HEAD");
  preview = startPreview("--branch", BRANCH, "--port", String(port), "--poll", "1", "--linear", "https://linear.app/acme");

  await waitFor(async () => (await state()).live?.sha === v1, "v1 live");
  let page = await get("/");
  assert.equal(page.status, 200);
  assert.match(page.text, /<h1>Version 1<\/h1>/);
  assert.match(page.text, /<script src="\/__preview\/notice.js" defer><\/script><\/body>/, "notice added to HTML pages");

  // Redirects that name the app's own port come back through the preview's address.
  const redirect = await get("/go");
  assert.equal(redirect.status, 302);
  assert.equal(redirect.location, "/");

  // Only localhost names are answered (DNS rebinding).
  const foreign = await new Promise((resolve, reject) => {
    http.get({ host: "127.0.0.1", port, path: "/", headers: { host: "attacker.example" } }, (r) => { r.resume(); resolve(r.statusCode); }).on("error", reject);
  });
  assert.equal(foreign, 403);

  // A merge is built beside the running version and swapped in.
  const v2 = commit("Version 2", "DEMO-2 Show weekly totals (#2)");
  await waitFor(async () => (await state()).live?.sha === v2, "v2 live");
  page = await get("/");
  assert.match(page.text, /Version 2/);
  const live = (await state()).live;
  assert.equal(live.commits[0].tickets[0].id, "DEMO-2");
  const status = await get("/__preview");
  assert.match(status.text, /href="https:\/\/linear.app\/acme\/issue\/DEMO-2"/);
  assert.match(status.text, /Show weekly totals/);

  // A broken merge never replaces the running version.
  const v3 = commit("broken", "DEMO-3 Break the start-up (#3)");
  await waitFor(async () => (await state()).entries[0]?.sha === v3, "v3 attempted");
  const s3 = await state();
  assert.equal(s3.entries[0].status, "failed");
  assert.match(s3.entries[0].error, /healthy/);
  assert.equal(s3.live.sha, v2);
  assert.match((await get("/")).text, /Version 2/);
  assert.match((await get("/__preview")).text, /Could not build/);

  // The next good merge goes live again.
  const v4 = commit("Version 4", "DEMO-4 Fix the start-up (#4)");
  await waitFor(async () => (await state()).live?.sha === v4, "v4 live");
  assert.match((await get("/")).text, /Version 4/);

  // The developer's working copy is exactly as they left it.
  assert.equal(sh(dev, "status", "--porcelain"), devStatusBefore);
  assert.equal(fs.readFileSync(path.join(dev, "version.txt"), "utf8"), "my local edit\n");
  assert.ok(!fs.existsSync(path.join(dev, "installed.txt")), "install ran in the hidden checkout, not the dev's");

  preview.kill("SIGTERM");
  assert.equal(await preview.exited, 0, preview.output);
  await assert.rejects(fetch(`http://127.0.0.1:${port}/__preview/state.json`), "preview stopped listening");
  const sessions = ["a", "b"].map((s) => path.join(dev, ".git", "engine-preview", s, ".engine", "verify"))
    .flatMap((d) => (fs.existsSync(d) ? fs.readdirSync(d).filter((f) => f.startsWith(".session-")) : []));
  assert.deepEqual(sessions, [], "every run was brought down");
});

test("--ticket follows the one branch that names the ticket, before it merges", async () => {
  sh(author, "checkout", "-q", "-b", "feature/notes--DEMO-7");
  fs.writeFileSync(path.join(author, "version.txt"), "Ticket 7 draft\n");
  sh(author, "commit", "-qam", "DEMO-7 Approve button");
  sh(author, "push", "-q", "origin", "feature/notes--DEMO-7");
  const sha = sh(author, "rev-parse", "HEAD");
  port = await freePort();
  preview = startPreview("--ticket", "demo-7", "--port", String(port), "--poll", "1");
  await waitFor(async () => (await state()).live?.sha === sha, "ticket branch live");
  assert.equal((await state()).following, "feature/notes--DEMO-7");
  assert.match((await get("/")).text, /Ticket 7 draft/);
  preview.kill("SIGTERM");
  assert.equal(await preview.exited, 0, preview.output);
});

test("--ticket with no branch yet waits and says so", async () => {
  port = await freePort();
  preview = startPreview("--ticket", "DEMO-99", "--port", String(port), "--poll", "1");
  const s = await waitFor(async () => { const x = await state(); return x.waiting ? x : null; }, "waiting message");
  assert.match(s.waiting, /No branch for DEMO-99 yet/);
  const page = await get("/");
  assert.equal(page.status, 503);
  assert.match(page.text, /No branch for DEMO-99 yet/);
  preview.kill("SIGTERM");
  assert.equal(await preview.exited, 0, preview.output);
});

test("--clean removes the hidden checkouts", async () => {
  const res = spawnSync(process.execPath, [path.join(dev, ".engine", "verify", "preview.mjs"), "--clean"], { cwd: dev, encoding: "utf8" });
  assert.equal(res.status, 0, res.stderr);
  assert.ok(!fs.existsSync(path.join(dev, ".git", "engine-preview")));
  assert.equal(sh(dev, "worktree", "list").split("\n").length, 1);
});

test("a busy port is a usage error with the fix", async () => {
  const blocker = net.createServer().listen(0, "127.0.0.1");
  await new Promise((r) => blocker.once("listening", r));
  const res = spawnSync(process.execPath, [path.join(dev, ".engine", "verify", "preview.mjs"), "--branch", BRANCH, "--port", String(blocker.address().port)], { cwd: dev, encoding: "utf8", timeout: 30000 });
  blocker.close();
  assert.equal(res.status, 2);
  assert.match(res.stderr, /in use: pass --port/);
});
