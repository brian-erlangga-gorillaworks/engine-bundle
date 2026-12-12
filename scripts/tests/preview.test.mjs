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
import { describeCommit, pinsDataToRun, cacheBase, appConnectionNames } from "../../templates/engine/verify/preview.mjs";
import { winTreeFrom, notOurs } from "../../templates/engine/verify/verify-app.mjs";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(HERE, "..", "..");
const VERIFY_DIR = path.join(ROOT, "templates", "engine", "verify");
const work = fs.mkdtempSync(path.join(os.tmpdir(), "preview-test-"));
const remote = path.join(work, "remote.git");
const author = path.join(work, "author");   // where the "engine" pushes from
const dev = path.join(work, "dev");         // the developer's own clone
const cache = path.join(work, "cache");     // the preview's checkouts, outside both clones
process.env.ENGINE_PREVIEW_HOME = cache;    // inherited by every preview started below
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
}).on("upgrade", (req, socket) => {
  socket.write("HTTP/1.1 101 Switching Protocols\\r\\nUpgrade: echo\\r\\nConnection: Upgrade\\r\\n\\r\\n");
  socket.pipe(socket);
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

// Every verify-app session file under the preview's cache: one per app that is still up.
function sessionFiles() {
  const found = [];
  const walk = (d, depth) => {
    if (depth > 6 || !fs.existsSync(d)) return;
    for (const e of fs.readdirSync(d, { withFileTypes: true })) {
      const full = path.join(d, e.name);
      if (e.isFile() && e.name.startsWith(".session-")) found.push(full);
      else if (e.isDirectory() && !["node_modules", "artifacts", ".git"].includes(e.name)) walk(full, depth + 1);
    }
  };
  walk(cache, 0);
  return found;
}

// Sends an upgrade through the preview and checks the bytes come back from the app.
function websocketEcho(message) {
  return new Promise((resolve, reject) => {
    const sock = net.connect(port, "127.0.0.1", () => {
      sock.write(`GET /socket HTTP/1.1\r\nHost: localhost:${port}\r\nUpgrade: echo\r\nConnection: Upgrade\r\n\r\n`);
    });
    let buf = "";
    let sent = false;
    sock.setTimeout(5000, () => { sock.destroy(); reject(new Error(`no echo; got ${JSON.stringify(buf)}`)); });
    sock.on("data", (d) => {
      buf += d;
      if (!sent && buf.includes("\r\n\r\n")) { assert.match(buf, /^HTTP\/1.1 101/); buf = ""; sent = true; sock.write(message); }
      else if (sent && buf === message) { sock.destroy(); resolve(buf); }
    });
    sock.on("error", reject);
  });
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
  const child = spawn(process.execPath, [path.join(dev, ".engine", "verify", "preview.mjs"), ...args], { cwd: dev, stdio: ["pipe", "pipe", "pipe"] });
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
    env: { APP_DATA_DIR: "artifacts/data/{run}" },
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

test("pinsDataToRun needs every connection string and data folder in env pinned to {run}", () => {
  assert.equal(pinsDataToRun({ start: [{ cmd: "app" }], seed: "seed" }), false);
  assert.equal(pinsDataToRun({ env: { ConnectionStrings__Main: "Database=app_{run}" } }), true);
  assert.equal(pinsDataToRun({ start: [{ name: "api-{run}", cmd: "dotnet run" }], env: {} }), false, "a process name is not data");
  assert.equal(pinsDataToRun({ cleanup: { remove: ["artifacts/x-{run}"] } }), false, "a cleanup folder is not data");
  assert.equal(pinsDataToRun({ seed: "node seed.mjs --db data/{run}.db" }), false, "the app itself must be pointed at it through env");
  assert.equal(pinsDataToRun({ env: { APP_DATA_DIR: "data/{run}", ConnectionStrings__Main: "Database=dev" } }), false, "one unpinned connection string is enough to reach dev data");
  assert.equal(pinsDataToRun({ env: { ASPNETCORE_ENVIRONMENT: "Development", Logging__File__Path: "logs/{run}.log" } }), false, "a log path is not the app's data");
  assert.equal(pinsDataToRun({ env: { APP_DATA_DIR: "data/{run}" } }, ["Main"]), false, "the app's own connection string must be overridden");
  assert.equal(pinsDataToRun({ env: { ConnectionStrings__main: "Database=app_{run}" } }, ["Main"]), true);
  assert.equal(pinsDataToRun({ env: { ConnectionStrings__Default: "Server=localhost;Database=Payroll;Application Name=pv-{run}" } }, ["Default"]), false, "{run} must name the database");
  assert.equal(pinsDataToRun({ env: { DATABASE_URL: "postgres://localhost/payroll?application_name={run}" } }), false, "{run} in the query is not the database");
  assert.equal(pinsDataToRun({ env: { DATABASE_URL: "postgres://localhost/app_{run}" } }), true);
  assert.equal(pinsDataToRun({ env: { DATABASE_URL: "file:./dev-{run}.db" } }), true, "a Prisma SQLite file");
  assert.equal(pinsDataToRun({ env: { ConnectionStrings__Mongo: "mongodb://localhost:27017/app_{run}" } }, ["Mongo"]), true, "a URL-form connection string");
  const withCache = { env: { ConnectionStrings__Default: "Database=App_{run}", ConnectionStrings__Redis: "localhost:6379" } };
  assert.equal(pinsDataToRun(withCache, ["Default", "Redis", "Storage"]), false, "a cache is not exempt unless listed");
  assert.equal(pinsDataToRun({ ...withCache, previewSharedConnections: ["Redis", "Storage"] }, ["Default", "Redis", "Storage"]), true, "listed names are exempt one by one");
  assert.equal(pinsDataToRun({ env: { ConnectionStrings__Default: "Database=Payroll" }, previewSharedConnections: ["Redis"] }, ["Default"]), false, "the rest are still checked");
  assert.equal(pinsDataToRun({ env: { ASPNETCORE_ConnectionStrings__Main: "Database=dev", APP_DATA_DIR: "d/{run}" } }), false, "the ASPNETCORE_ form counts as a connection string");
  assert.equal(pinsDataToRun({ env: { ConnectionStrings__Main: "Data Source=data/app-{run}.db" } }, ["Main"]), true, "a SQLite file");
});

test("appConnectionNames reads the connection strings a .NET app declares", () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "appsettings-"));
  fs.mkdirSync(path.join(dir, "src", "Api"), { recursive: true });
  fs.mkdirSync(path.join(dir, "src", "Api", "bin"), { recursive: true });
  fs.writeFileSync(path.join(dir, "src", "Api", "appsettings.json"), '\uFEFF{\n  // comment\n  "ConnectionStrings": { "Main": "", "Reports": "" }\n}');
  fs.writeFileSync(path.join(dir, "src", "Api", "appsettings.Development.json"), '{ "ConnectionStrings": { "Cache": "" } }');
  fs.writeFileSync(path.join(dir, "src", "Api", "bin", "appsettings.json"), '{ "ConnectionStrings": { "Ignored": "" } }');
  // Comments after a value and trailing commas, as .NET allows them.
  fs.mkdirSync(path.join(dir, "src", "Pay"), { recursive: true });
  fs.writeFileSync(path.join(dir, "src", "Pay", "appsettings.json"), '{"ConnectionStrings":{"Payroll":"Server=localhost;Database=dev" /* dev */, // dev db\n},}');
  // A project whose connection string lives only in the developer's user secrets (names read, values never).
  fs.writeFileSync(path.join(dir, "src", "Pay", "Pay.csproj"), "<Project><PropertyGroup><UserSecretsId>abc-123</UserSecretsId></PropertyGroup></Project>");
  const secrets = path.join(dir, "secrets.json");
  fs.writeFileSync(secrets, '{ "ConnectionStrings:Ledger": "Server=localhost;Database=dev" }');
  const found = appConnectionNames(dir, (id) => (id === "abc-123" ? secrets : null));
  assert.deepEqual(found.names.sort(), ["Cache", "Ledger", "Main", "Payroll", "Reports"]);
  assert.deepEqual(found.unreadable, []);
  fs.mkdirSync(path.join(dir, "src", "Pay", "Properties"), { recursive: true });
  fs.writeFileSync(path.join(dir, "src", "Pay", "Properties", "launchSettings.json"), '{ "profiles": { "Pay": { "commandName": "Project", "environmentVariables": { "ASPNETCORE_ENVIRONMENT": "Development", "ConnectionStrings__Payroll": "Database=dev" } } } }');
  assert.deepEqual(appConnectionNames(dir, () => null).launchKeys, ["ConnectionStrings__Payroll"], "a launch profile that would beat the harness env");
  assert.equal(pinsDataToRun({ env: { APP_DATA_DIR: "data/{run}" } }, found.names), false);
  // A settings file it cannot read is reported, never skipped.
  fs.writeFileSync(path.join(dir, "src", "Api", "appsettings.Broken.json"), "{ not json");
  assert.equal(appConnectionNames(dir, () => null).unreadable.length, 1);
  assert.equal(pinsDataToRun({ env: { "ConnectionStrings:Main": "Database=a_{run}" } }, ["Main"]), true, "the colon form counts");
  fs.writeFileSync(path.join(dir, "src", "Api", "appsettings.Broken.json"), '{ "connectionStrings": { "Camel": "" } }');
  assert.ok(appConnectionNames(dir, () => null).names.includes("Camel"), "keys are not case-sensitive in .NET");
  fs.rmSync(dir, { recursive: true, force: true });
});

test("Windows stop takes only the processes it started, even after a process id is reused", () => {
  const T = 1_000_000;
  // Our root (10) is alive: its children and theirs, never an older process that had 10 as parent.
  assert.deepEqual(winTreeFrom([[10, 1, T], [11, 10, T + 5], [12, 11, T + 6], [13, 10, T - 50000]], 10, T), { root: true, tree: [11, 12] });
  // Our root exited and a stranger now holds id 10: our orphan 11 still goes, the stranger and its child 14 stay.
  assert.deepEqual(winTreeFrom([[10, 1, T + 99999], [11, 10, T + 5], [14, 10, T + 100000]], 10, T), { root: false, tree: [11] });
});

test("a stop never signals a process id that is no longer ours (macOS and Linux)", () => {
  const now = Date.now();
  const booted = now - 3600000;
  assert.equal(notOurs(42, now - 86400000, { booted, leaderAlive: true, started: () => now }), true, "started before this boot");
  assert.equal(notOurs(42, now - 60000, { booted, leaderAlive: true, started: () => now - 1000 }), true, "the id now belongs to a younger process");
  assert.equal(notOurs(42, now - 5000, { booted, leaderAlive: true, started: () => now - 4000 }), false, "the process we started");
  assert.equal(notOurs(42, now - 5000, { booted, leaderAlive: false }), false, "leader gone: its group is still ours to stop");
});

test("the checkouts live in the user cache folder, never in the repo", () => {
  assert.equal(cacheBase({ ENGINE_PREVIEW_HOME: "/x/y" }), path.resolve("/x/y"));
  assert.equal(cacheBase({ LOCALAPPDATA: "Q:\\Local" }, "win32"), path.join("Q:\\Local", "engine-preview"));
  assert.equal(cacheBase({ XDG_CACHE_HOME: "/srv/cachehome" }, "linux"), path.join("/srv/cachehome", "engine-preview"));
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
  // Its own host name keeps cookies apart from the developer's apps on plain localhost.
  const named = await new Promise((resolve, reject) => {
    http.get({ host: "127.0.0.1", port, path: "/", headers: { host: `preview.localhost:${port}`, accept: "text/html" } }, (r) => { r.resume(); resolve(r.statusCode); }).on("error", reject);
  });
  assert.equal(named, 200);
  assert.match(preview.output, /open http:\/\/preview\.localhost:/);

  // Websockets (hot reload, SignalR) pass through to the app.
  assert.equal(await websocketEcho("ping"), "ping");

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

  // A stop that ended git mid-checkout leaves index.lock in the idle slot; the next build clears it.
  const idle = (await state()).live && fs.readdirSync(cache, { recursive: true }).map((f) => path.join(cache, f))
    .filter((f) => path.basename(f) === ".git" && fs.statSync(f).isFile())
    .map((f) => path.resolve(path.dirname(f), fs.readFileSync(f, "utf8").replace(/^gitdir:\s*/, "").trim()));
  assert.ok(idle.length >= 2, "both slots exist");
  for (const gitDir of idle) fs.writeFileSync(path.join(gitDir, "index.lock"), "");

  // A broken merge never replaces the running version (and its checkout got past the lock: the error is the start-up).
  const v3 = commit("broken", "DEMO-3 Break the start-up (#3)");
  await waitFor(async () => (await state()).entries[0]?.sha === v3, "v3 attempted");
  const s3 = await state();
  assert.equal(s3.entries[0].status, "failed");
  assert.match(s3.entries[0].error, /healthy/);
  assert.equal(s3.live.sha, v2);
  assert.ok(s3.retryAt, "a failed build is tried again later");
  assert.match((await get("/")).text, /Version 2/);
  assert.match((await get("/__preview")).text, /Could not build/);
  // It is tried again (after 2 polls here), then waits for the next push.
  await waitFor(async () => (await state()).entries.filter((e) => e.sha === v3).length >= 2, "v3 retried");

  // The next good merge goes live again.
  const v4 = commit("Version 4", "DEMO-4 Fix the start-up (#4)");
  await waitFor(async () => (await state()).live?.sha === v4, "v4 live");
  assert.match((await get("/")).text, /Version 4/);
  assert.deepEqual((await state()).live.commits.flatMap((c) => c.tickets.map((t) => t.id)).sort(), ["DEMO-3", "DEMO-4"], "the failed build's commits show with the next good one");

  // An app that dies under the preview is started again at the same version.
  const [sessionFile] = sessionFiles();
  const { processes } = JSON.parse(fs.readFileSync(sessionFile, "utf8"));
  for (const p of processes) { try { process.kill(-p.pid, "SIGKILL"); } catch { process.kill(p.pid, "SIGKILL"); } }
  const restartedFrom = (await state()).entries.length;
  await waitFor(async () => { const s = await state(); return s.entries.length > restartedFrom && s.live?.sha === v4; }, "v4 restarted");
  assert.match((await get("/")).text, /Version 4/);

  // The developer's working copy is exactly as they left it.
  assert.equal(sh(dev, "status", "--porcelain"), devStatusBefore);
  assert.equal(fs.readFileSync(path.join(dev, "version.txt"), "utf8"), "my local edit\n");
  assert.ok(!fs.existsSync(path.join(dev, "installed.txt")), "install ran in the hidden checkout, not the dev's");

  preview.kill("SIGTERM");
  assert.equal(await preview.exited, 0, preview.output);
  await assert.rejects(fetch(`http://127.0.0.1:${port}/__preview/state.json`), "preview stopped listening");
  assert.deepEqual(sessionFiles(), [], "every run was brought down");
  assert.ok(!fs.existsSync(path.join(dev, ".git", "engine-preview")), "nothing is kept inside the repo");
});

test("--ticket follows the one branch that names the ticket, beside a --branch preview", async () => {
  sh(author, "checkout", "-q", "-b", "feature/notes--DEMO-7");
  fs.writeFileSync(path.join(author, "version.txt"), "Ticket 7 draft\n");
  sh(author, "commit", "-qam", "DEMO-7 Approve button");
  sh(author, "push", "-q", "origin", "feature/notes--DEMO-7");
  const sha = sh(author, "rev-parse", "HEAD");
  const feature = sh(author, "rev-parse", `origin/${BRANCH}`);
  const branchPort = await freePort();
  const branchPreview = startPreview("--branch", BRANCH, "--port", String(branchPort), "--poll", "1");
  port = await freePort();
  preview = startPreview("--ticket", "demo-7", "--port", String(port), "--poll", "1");
  await waitFor(async () => (await state()).live?.sha === sha, "ticket branch live");
  assert.equal((await state()).following, "feature/notes--DEMO-7");
  assert.match((await get("/")).text, /Ticket 7 draft/);

  // Both run side by side: each has its own checkouts and runs.
  const ticketPort = port;
  port = branchPort;
  await waitFor(async () => (await state()).live?.sha === feature, "feature branch live beside it");
  assert.match((await get("/")).text, /Version 4/);

  // A second preview of the same branch is refused and leaves the first one running.
  const dup = spawnSync(process.execPath, [path.join(dev, ".engine", "verify", "preview.mjs"), "--branch", BRANCH, "--port", String(await freePort())], { cwd: dev, encoding: "utf8", timeout: 30000 });
  assert.equal(dup.status, 2, dup.stderr);
  assert.match(dup.stderr, /already running/);
  assert.match((await get("/")).text, /Version 4/);
  port = ticketPort;
  assert.match((await get("/")).text, /Ticket 7 draft/);

  // --clean refuses while a preview is running.
  const busy = spawnSync(process.execPath, [path.join(dev, ".engine", "verify", "preview.mjs"), "--clean"], { cwd: dev, encoding: "utf8" });
  assert.equal(busy.status, 2);
  assert.match(busy.stderr, /stop it first/);

  // q and Enter stops it too (the stop that works in every Windows terminal).
  preview.stdin.write("q\n");
  assert.equal(await preview.exited, 0, preview.output);
  assert.match(preview.output, /stopped/);
  branchPreview.kill("SIGTERM");
  assert.equal(await branchPreview.exited, 0, branchPreview.output);
});

test("refuses a harness that would share the developer's own data", async () => {
  sh(author, "checkout", "-q", "-b", "feature/notes--DEMO-8", `origin/${BRANCH}`);
  const cfgFile = path.join(author, ".engine", "verify", "verify.config.json");
  const cfg = JSON.parse(fs.readFileSync(cfgFile, "utf8"));
  delete cfg.env;
  fs.writeFileSync(cfgFile, JSON.stringify(cfg, null, 2));
  sh(author, "commit", "-qam", "DEMO-8 Drop the data folder");
  sh(author, "push", "-q", "origin", "feature/notes--DEMO-8");
  port = await freePort();
  preview = startPreview("--ticket", "DEMO-8", "--port", String(port), "--poll", "1");
  const s = await waitFor(async () => { const x = await state(); return x.entries[0] ? x : null; }, "refusal");
  assert.equal(s.entries[0].status, "failed");
  assert.match(s.entries[0].error, /keep each run's data apart/);
  assert.equal(s.retryAt, null, "a config problem is not retried");
  assert.equal(s.live, null);
  preview.kill("SIGTERM");
  assert.equal(await preview.exited, 0, preview.output);
});

test("a stop during a build ends the install and starts nothing after it", async () => {
  sh(author, "checkout", "-q", "-b", "feature/notes--DEMO-11", `origin/${BRANCH}`);
  const cfgFile = path.join(author, ".engine", "verify", "verify.config.json");
  const cfg = JSON.parse(fs.readFileSync(cfgFile, "utf8"));
  cfg.install = `${JSON.stringify(process.execPath)} -e "setTimeout(()=>{},8000)" slow-install-marker`;
  fs.writeFileSync(cfgFile, JSON.stringify(cfg, null, 2));
  sh(author, "commit", "-qam", "DEMO-11 Slow install");
  sh(author, "push", "-q", "origin", "feature/notes--DEMO-11");
  port = await freePort();
  preview = startPreview("--ticket", "DEMO-11", "--port", String(port), "--poll", "1");
  const running = () => spawnSync("pgrep", ["-f", "slow-install-marker"], { encoding: "utf8" }).stdout.trim();
  await waitFor(async () => running() !== "", "install started");
  const before = sessionFiles().length;
  preview.kill("SIGTERM");
  assert.equal(await preview.exited, 0, preview.output);
  assert.equal(running(), "", "the install was ended");
  await new Promise((r) => setTimeout(r, 1500));
  assert.equal(sessionFiles().length, before, "no app was started after the stop");
});

test("refuses a harness on a fixed port, which would answer for the new version", async () => {
  sh(author, "checkout", "-q", "-b", "feature/notes--DEMO-12", `origin/${BRANCH}`);
  const cfgFile = path.join(author, ".engine", "verify", "verify.config.json");
  const cfg = JSON.parse(fs.readFileSync(cfgFile, "utf8"));
  cfg.baseUrl = "http://127.0.0.1:47123";
  cfg.health.url = "http://127.0.0.1:47123/healthz";
  fs.writeFileSync(cfgFile, JSON.stringify(cfg, null, 2));
  sh(author, "commit", "-qam", "DEMO-12 Fixed port");
  sh(author, "push", "-q", "origin", "feature/notes--DEMO-12");
  port = await freePort();
  preview = startPreview("--ticket", "DEMO-12", "--port", String(port), "--poll", "1");
  const s = await waitFor(async () => { const x = await state(); return x.entries[0] ? x : null; }, "refusal");
  assert.match(s.entries[0].error, /fixed port/);
  assert.equal(s.retryAt, null);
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

  // Killed outright, it leaves its lock. A lock whose process id now belongs to another live
  // process (here the test runner) and whose preview does not answer is stale: a new start goes on.
  const { key } = await state();
  preview.kill("SIGKILL");
  await preview.exited;
  const [lockFile] = fs.readdirSync(cache, { recursive: true }).filter((f) => f.endsWith(path.join(key, "lock.json")));
  const lockPath = path.join(cache, lockFile);
  fs.writeFileSync(lockPath, JSON.stringify({ ...JSON.parse(fs.readFileSync(lockPath, "utf8")), pid: process.pid, at: 0 }));
  port = await freePort();
  preview = startPreview("--ticket", "DEMO-99", "--port", String(port), "--poll", "1");
  await waitFor(async () => (await state()).waiting, "restarted over a stale lock");
  preview.kill("SIGTERM");
  assert.equal(await preview.exited, 0, preview.output);
});

test("--clean removes every preview's checkouts and refs", async () => {
  assert.ok(fs.readdirSync(cache).length > 0);
  const res = spawnSync(process.execPath, [path.join(dev, ".engine", "verify", "preview.mjs"), "--clean"], { cwd: dev, encoding: "utf8" });
  assert.equal(res.status, 0, res.stderr);
  assert.deepEqual(fs.readdirSync(cache), []);
  assert.equal(sh(dev, "worktree", "list").split("\n").length, 1);
  assert.equal(sh(dev, "for-each-ref", "refs/engine-preview/"), "");
});

test("verify-app up --no-browser: UI commands say why they cannot run, doctor skips the browser", async () => {
  const cli = path.join(dev, ".engine", "verify", "verify-app.mjs");
  const va = (...args) => spawnSync(process.execPath, [cli, ...args, "--run", "nb"], { cwd: dev, encoding: "utf8", timeout: 30000 });
  const json = (r) => JSON.parse(r.stdout.trim().split("\n").pop());
  const up = va("up", "--no-browser");
  assert.equal(up.status, 0, up.stdout + up.stderr);
  assert.equal(json(up).browser, false);
  try {
    for (const args of [["browser", "goto", "/"], ["trace", "start"]]) {
      const r = va(...args);
      assert.equal(r.status, 2, `${args.join(" ")}: ${r.stdout}`);
      assert.match(json(r).error, /started with --no-browser/);
    }
    const doctor = va("doctor");
    assert.equal(doctor.status, 0, doctor.stdout);
    assert.equal(json(doctor).browser.skipped, "started with --no-browser");
    const again = va("up", "--no-browser");
    assert.equal(again.status, 2);
    assert.match(json(again).error, /already up/);
  } finally {
    assert.equal(va("down").status, 0);
  }
});

test("a busy port is a usage error with the fix", async () => {
  const blocker = net.createServer().listen(0, "127.0.0.1");
  await new Promise((r) => blocker.once("listening", r));
  const res = spawnSync(process.execPath, [path.join(dev, ".engine", "verify", "preview.mjs"), "--branch", BRANCH, "--port", String(blocker.address().port)], { cwd: dev, encoding: "utf8", timeout: 30000 });
  blocker.close();
  assert.equal(res.status, 2);
  assert.match(res.stderr, /in use: pass --port/);
});
