#!/usr/bin/env node
// verify-app: the engine's control CLI. Starts the product the way a user meets it, drives the
// real UI by role and accessible name, reads state without changing it, captures proof, and
// cleans up. Copied into a product repo at .engine/verify/ by skills/verify-harness.
//
//   verify-app up [--run ID] [--video]      start the app, seed it, open a browser session
//                 [--no-browser]           ...or start and seed it only (the live preview uses this)
//   verify-app doctor                       prove the right app is up and healthy
//   verify-app browser <action> [options]   drive the UI (goto, click, fill, press, select,
//                                           check, expect, snapshot, screenshot, viewport)
//   verify-app api get <path> [k=v ...]     read state through the API (GET only)
//   verify-app trace start | stop --path P  record a replayable trace with screenshots
//   verify-app reset                        restore the seed data between two attempts
//   verify-app down                         stop everything this run started, keep proof
//
// With several runs up at once, pass --run ID to every command (or set VERIFY_APP_RUN).
//
// Every command prints one JSON object and exits 0 on success, 1 when the check or action
// failed, 2 on bad input, 3 when no session is running. Settings: verify.config.json beside
// this file (template: verify.config.example.json).
import { spawn, spawnSync } from "node:child_process";
import { createRequire } from "node:module";
import { createServer } from "node:http";
import { randomBytes } from "node:crypto";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const CONFIG_PATH = process.env.VERIFY_APP_CONFIG || path.join(HERE, "verify.config.json");
// One session file per run, so several runs can be up in one checkout. VERIFY_APP_SESSION
// names the file directly instead (one run per file). Session files hold the browser token:
// they are gitignored (.gitignore beside this file).
const SESSION_ENV = process.env.VERIFY_APP_SESSION || null;
const SESSION_DIR = path.dirname(CONFIG_PATH);   // beside the config, normally .engine/verify/
const RUN_ID = /^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$/;
const ROLES_NEEDING_NAME = new Set(["button", "link", "textbox", "searchbox", "checkbox", "radio", "tab", "row", "menuitem", "option", "combobox", "dialog", "region", "heading", "table", "list", "status", "alert", "form", "cell", "switch"]);

class UsageError extends Error {}

function out(result, code) {
  process.stdout.write(JSON.stringify(result) + "\n");
  process.exit(code);
}

function parseArgs(argv) {
  const positional = [];
  const flags = {};
  for (let i = 0; i < argv.length; i++) {
    const arg = argv[i];
    if (arg.startsWith("--")) {
      const key = arg.slice(2);
      const next = argv[i + 1];
      if (next === undefined || next.startsWith("--")) flags[key] = true;
      else { flags[key] = next; i++; }
    } else positional.push(arg);
  }
  return { positional, flags };
}

function readJson(file) {
  return JSON.parse(fs.readFileSync(file, "utf8"));
}

// Placeholders in any config string: {run} is the run id, {port} a free port picked at `up`, so
// two runs in one container never share a port or a data folder; {head} is the commit checked
// out when `up` ran, so health.expectRevision can demand the build under review.
function substitute(value, ctx) {
  if (typeof value === "string") {
    let result = value.replaceAll("{run}", ctx.runId);
    if (ctx.port != null) result = result.replaceAll("{port}", String(ctx.port));
    if (ctx.head != null) result = result.replaceAll("{head}", ctx.head);
    return result;
  }
  if (Array.isArray(value)) return value.map((v) => substitute(v, ctx));
  if (value && typeof value === "object") return Object.fromEntries(Object.entries(value).map(([k, v]) => [k, substitute(v, ctx)]));
  return value;
}

function readRawConfig() {
  if (!fs.existsSync(CONFIG_PATH)) throw new UsageError(`no config at ${CONFIG_PATH}; copy verify.config.example.json and fill it`);
  const cfg = readJson(CONFIG_PATH);
  for (const key of ["app", "baseUrl", "health", "start"]) {
    if (!cfg[key]) throw new UsageError(`verify.config.json needs "${key}"`);
  }
  return cfg;
}

// The config with {run} and {port} filled for one run.
function loadConfig(ctx) {
  return substitute(readRawConfig(), ctx);
}

function sessionCtx(session) {
  return { runId: session.runId, port: session.port ?? null, head: session.head ?? null };
}

function freePort() {
  return new Promise((resolve, reject) => {
    const srv = createServer();
    srv.unref();
    srv.on("error", reject);
    srv.listen(0, "127.0.0.1", () => {
      const { port } = srv.address();
      srv.close(() => resolve(port));
    });
  });
}

function runEnv(cfg) {
  return { ...process.env, ...(cfg.env || {}) };
}

function loadPlaywright() {
  const req = createRequire(path.join(process.cwd(), "noop.js"));
  for (const name of ["playwright", "@playwright/test"]) {
    try { return req(name); } catch { /* try the next one */ }
  }
  throw new UsageError("playwright is not installed: add @playwright/test as a dev dependency");
}

// On Linux a killed process whose parent never waits for it stays as a zombie, which kill(0)
// still reports; read /proc so zombies count as stopped. Elsewhere fall back to kill(0).
const HAS_PROC = fs.existsSync("/proc/self/stat");
const IS_WIN = process.platform === "win32";

function procStat(pid) {
  try {
    const text = fs.readFileSync(`/proc/${pid}/stat`, "utf8");
    const rest = text.slice(text.lastIndexOf(")") + 2).split(" ");
    return { state: rest[0], pgrp: Number(rest[2]) };
  } catch { return null; }
}

function alive(pid) {
  if (HAS_PROC) { const st = procStat(pid); return Boolean(st && st.state !== "Z"); }
  try { process.kill(pid, 0); return true; } catch { return false; }
}

// Signal the whole process group even when its leader has exited: a start command that is a
// shell backgrounding the server leaves the server in the group after the shell is gone.
function killGroup(pid) {
  let hit = false;
  try { process.kill(-pid, "SIGTERM"); hit = true; } catch { /* no such group */ }
  if (!hit) { try { process.kill(pid, "SIGTERM"); hit = true; } catch { /* already gone */ } }
  return hit;
}

// Windows has no process groups: a detached child's tree is found by parent process id, which
// survives the parent exiting (a cmd.exe start command that leaves its server running). Process
// ids are reused, so creation times decide what is ours: the root only when it was created when
// we started it, and only processes created after it (and, if its id now belongs to another
// process, before that one).
const WIN_SLACK_MS = 10000;
// null when the process list cannot be read (PowerShell blocked by policy, a slow WMI): callers
// then fall back to the process id alone.
function winTree(pid, startedAt) {
  const rows = winProcesses();
  return rows ? winTreeFrom(rows, pid, startedAt) : null;
}

function winProcesses() {
  const res = spawnSync("powershell.exe", ["-NoProfile", "-NonInteractive", "-Command",
    "Get-CimInstance Win32_Process | ForEach-Object { \"$($_.ProcessId) $($_.ParentProcessId) $(([DateTimeOffset]$_.CreationDate).ToUnixTimeMilliseconds())\" }"],
  { encoding: "utf8", windowsHide: true, timeout: 15000 });
  const rows = (res.stdout || "").split(/\r?\n/).map((line) => line.trim().split(/\s+/).map(Number)).filter((r) => r.length === 3 && r.every(Number.isFinite));
  return rows.length ? rows : null;
}

// rows: [pid, parent pid, creation time in ms]. Exported for the tests, which run on any OS.
export function winTreeFrom(rows, pid, startedAt) {
  const born = new Map();
  const children = new Map();
  for (const [child, parent, created] of rows) {
    if (!child || child === parent) continue;
    born.set(child, created || 0);
    if (!children.has(parent)) children.set(parent, []);
    children.get(parent).push(child);
  }
  const since = startedAt ? startedAt - WIN_SLACK_MS : 0;
  const rootBorn = born.get(pid);
  const rootOurs = rootBorn !== undefined && (!startedAt || Math.abs(rootBorn - startedAt) <= WIN_SLACK_MS);
  const until = rootBorn !== undefined && !rootOurs ? rootBorn : Infinity;   // a stranger now holds the id
  const tree = [];
  const queue = [pid];
  while (queue.length) {
    const parent = queue.shift();
    const parentBorn = parent === pid ? since : born.get(parent);
    for (const child of children.get(parent) || []) {
      const t = born.get(child);
      if (tree.includes(child) || t < parentBorn || (parent === pid && t >= until)) continue;
      tree.push(child);
      queue.push(child);
    }
  }
  return { root: rootOurs, tree };
}

// A process id from a session file may now belong to someone else: after a reboot, or when the
// leader exited and the id was reused. Such an id is not ours, so it is never signalled.
function bootedAt() { return Date.now() - os.uptime() * 1000; }

function startTimeMs(pid) {
  if (HAS_PROC) {
    try {
      const rest = fs.readFileSync(`/proc/${pid}/stat`, "utf8").split(") ").pop().split(" ");
      const ticks = Number(rest[19]);   // field 22: start time in clock ticks after boot
      const btime = Number(fs.readFileSync("/proc/stat", "utf8").match(/^btime (\d+)/m)?.[1]);
      return btime && Number.isFinite(ticks) ? btime * 1000 + (ticks / 100) * 1000 : null;
    } catch { return null; }
  }
  if (process.platform === "darwin") {
    const res = spawnSync("ps", ["-o", "lstart=", "-p", String(pid)], { encoding: "utf8" });
    const t = Date.parse((res.stdout || "").trim());
    return Number.isFinite(t) ? t : null;
  }
  return null;
}

export function notOurs(pid, startedAt, { booted = bootedAt(), leaderAlive = alive(pid), started = () => startTimeMs(pid) } = {}) {
  if (!startedAt) return false;   // a session from before start times were recorded
  if (startedAt < booted - 60000) return true;
  if (!leaderAlive) return false;
  const t = started();
  return t !== null && Math.abs(t - startedAt) > 10000;
}

function groupAlive(pid, startedAt) {
  if (!IS_WIN && notOurs(pid, startedAt)) return false;
  if (IS_WIN) { const t = winTree(pid, startedAt); return t ? t.root || t.tree.length > 0 : alive(pid); }
  if (HAS_PROC) {
    if (alive(pid)) return true;
    return fs.readdirSync("/proc").some((d) => /^\d+$/.test(d) && (() => { const st = procStat(d); return st && st.pgrp === pid && st.state !== "Z"; })());
  }
  try { process.kill(-pid, 0); return true; } catch { return alive(pid); }
}

// SIGTERM the group, wait, then SIGKILL whatever is left. True when nothing of it is running.
async function stopGroup(pid, startedAt) {
  if (IS_WIN) {
    // Only the processes winTree says are ours, each by id (no /T: that would follow a reused id).
    const t = winTree(pid, startedAt);
    if (!t) {
      // No process list (PowerShell blocked): the id and the tree Windows still links to it (the
      // shell's server), never an id from an earlier boot, which now belongs to some other program.
      const bootedAt = Date.now() - os.uptime() * 1000;
      if (startedAt && startedAt < bootedAt) return true;
      if (alive(pid)) spawnSync("taskkill", ["/pid", String(pid), "/T", "/F"], { windowsHide: true, stdio: "ignore" });
      for (let i = 0; i < 30 && alive(pid); i++) await sleep(100);
      return !alive(pid);
    }
    const pids = [...(t.root ? [pid] : []), ...t.tree].filter(alive);
    for (const p of pids) spawnSync("taskkill", ["/pid", String(p), "/F"], { windowsHide: true, stdio: "ignore" });
    for (let i = 0; i < 30 && pids.some(alive); i++) await sleep(100);
    return !pids.some(alive);
  }
  if (notOurs(pid, startedAt)) return true;
  if (!groupAlive(pid)) return true;
  killGroup(pid);
  for (let i = 0; i < 30 && groupAlive(pid); i++) await sleep(100);
  if (groupAlive(pid)) {
    try { process.kill(-pid, "SIGKILL"); } catch { try { process.kill(pid, "SIGKILL"); } catch { /* gone */ } }
    for (let i = 0; i < 20 && groupAlive(pid); i++) await sleep(100);
  }
  return !groupAlive(pid);
}

function sessionPath(runId) {
  return SESSION_ENV || path.join(SESSION_DIR, `.session-${runId}.json`);
}

// The session a command acts on: --run, then VERIFY_APP_RUN, then the only one that is up.
function findSessionFile(flags = {}) {
  if (SESSION_ENV) return fs.existsSync(SESSION_ENV) ? SESSION_ENV : null;
  const runId = flags.run || process.env.VERIFY_APP_RUN;
  if (runId) {
    if (!RUN_ID.test(String(runId))) throw new UsageError("--run must start with a letter or digit and hold only letters, digits, dash and underscore");
    const file = sessionPath(String(runId));
    return fs.existsSync(file) ? file : null;
  }
  const files = (fs.existsSync(SESSION_DIR) ? fs.readdirSync(SESSION_DIR) : []).filter((f) => /^\.session-.+\.json$/.test(f));
  if (files.length > 1) throw new UsageError(`${files.length} runs are up: pass --run ID (${files.map((f) => f.slice(9, -5)).join(", ")})`);
  return files.length ? path.join(SESSION_DIR, files[0]) : null;
}

async function stopSession(session) {
  if (session.daemon) await stopGroup(session.daemon.pid, session.daemon.startedAt);
  for (const p of session.processes || []) await stopGroup(p.pid, p.startedAt);
}

async function sleep(ms) {
  await new Promise((r) => setTimeout(r, ms));
}

async function checkHealth(cfg) {
  const url = cfg.health.url;
  const expected = (cfg.health.expect && cfg.health.expect.status) || 200;
  try {
    const res = await fetch(url, { signal: AbortSignal.timeout(5000) });
    const text = await res.text();
    let revision = null;
    if (cfg.health.revisionField) {
      try { revision = JSON.parse(text)[cfg.health.revisionField] ?? null; } catch { revision = null; }
    }
    return { ok: res.status === expected, status: res.status, revision };
  } catch (err) {
    return { ok: false, status: null, error: String(err.cause?.code || err.message) };
  }
}

function runShell(cmd, cwd, env) {
  const res = spawnSync(cmd, { shell: true, cwd, env, encoding: "utf8" });
  return { code: res.status, stderr: (res.stderr || "").slice(-2000) };
}

async function up(flags) {
  const runId = String(flags.run || process.env.VERIFY_APP_RUN || `${Date.now()}-${randomBytes(3).toString("hex")}`);
  if (!RUN_ID.test(runId)) throw new UsageError("--run must start with a letter or digit and hold only letters, digits, dash and underscore");
  const SESSION_PATH = sessionPath(runId);
  if (fs.existsSync(SESSION_PATH)) {
    const prior = readJson(SESSION_PATH);
    const running = prior.daemon ? alive(prior.daemon.pid) : (prior.processes || []).some((p) => groupAlive(p.pid, p.startedAt));
    if (running) throw new UsageError(`run ${prior.runId} is already up; run verify-app down --run ${prior.runId} first`);
    await stopSession(prior);   // a crashed run: stop what it left behind before starting again
    fs.rmSync(SESSION_PATH);
  }
  const raw = readRawConfig();
  const rawText = JSON.stringify(raw);
  const port = rawText.includes("{port}") ? await freePort() : null;
  let head = null;
  if (rawText.includes("{head}")) {
    const rev = spawnSync("git", ["rev-parse", "HEAD"], { cwd: process.cwd(), encoding: "utf8" });
    if (rev.status !== 0) throw new UsageError("{head} is used in verify.config.json but this folder is not a git checkout");
    head = rev.stdout.trim();
  }
  const cfg = substitute(raw, { runId, port, head });
  const env = runEnv(cfg);
  const artifacts = path.resolve(cfg.artifacts || `artifacts/verify/${runId}`);
  fs.mkdirSync(path.join(artifacts, "logs"), { recursive: true });

  const processes = [];
  for (const proc of cfg.start) {
    const log = fs.openSync(path.join(artifacts, "logs", `${proc.name}.log`), "a");
    const child = spawn(proc.cmd, { shell: true, cwd: proc.cwd || process.cwd(), env, detached: true, windowsHide: true, stdio: ["ignore", log, log] });
    child.unref();
    processes.push({ name: proc.name, pid: child.pid, startedAt: Date.now() });
  }
  // Only cleanup entries written with {run} may be removed, so a run can never delete a folder
  // that other runs share.
  const cleanup = (raw.cleanup?.remove || [])
    .filter((d) => typeof d === "string" && path.basename(d).includes("{run}") && !d.split(/[\\/]/).includes(".."))
    .map((d) => path.resolve(substitute(d, { runId, port, head })));
  const session = { runId, port, head, artifacts, cleanup, processes, daemon: null, startedAt: new Date().toISOString() };
  fs.writeFileSync(SESSION_PATH, JSON.stringify(session, null, 2));

  const deadline = Date.now() + 1000 * (cfg.startTimeoutSeconds || 90);
  let health = await checkHealth(cfg);
  while (!health.ok && Date.now() < deadline) {
    // The leader may exit and leave its server running; the cheap check first (Windows' tree query is slow).
    if (!processes.some((p) => alive(p.pid)) && processes.every((p) => !groupAlive(p.pid, p.startedAt))) break;
    await sleep(500);
    health = await checkHealth(cfg);
  }
  if (!health.ok) return abandon(session, { step: "up", error: "app never became healthy", health, logs: path.join(artifacts, "logs") });
  if (cfg.seed) {
    const seeded = runShell(cfg.seed, process.cwd(), env);
    if (seeded.code !== 0) return abandon(session, { step: "seed", error: seeded.stderr });
  }

  if (flags["no-browser"]) {
    return out({ ok: true, runId, url: cfg.baseUrl, revision: health.revision, artifacts, processes: processes.map((p) => p.name), browser: false }, 0);
  }

  const token = randomBytes(16).toString("hex");
  const portFile = path.join(artifacts, `.daemon-${token.slice(0, 12)}.port`);   // unique per daemon, never a stale one
  const daemonArgs = [fileURLToPath(import.meta.url), "__daemon", "--token", token, "--artifacts", artifacts, "--run", runId, "--port-file", portFile];
  if (port != null) daemonArgs.push("--port", String(port));
  if (head != null) daemonArgs.push("--head", head);
  if (flags.video) daemonArgs.push("--video");
  const log = fs.openSync(path.join(artifacts, "logs", "browser.log"), "a");
  const daemon = spawn(process.execPath, daemonArgs, { cwd: process.cwd(), env, detached: true, windowsHide: true, stdio: ["ignore", log, log] });
  daemon.unref();
  session.daemon = { pid: daemon.pid, startedAt: Date.now(), port: 0, token, portFile };
  const browserDeadline = Date.now() + 30000;
  let daemonPort = 0;
  while (!daemonPort && Date.now() < browserDeadline && alive(daemon.pid)) {
    if (fs.existsSync(portFile)) daemonPort = Number(fs.readFileSync(portFile, "utf8")) || 0;
    if (!daemonPort) await sleep(100);
  }
  if (!daemonPort) {
    return abandon(session, { step: "browser", error: "browser session did not start; if logs/browser.log says the browser is missing, run npx playwright install chromium", logs: path.join(artifacts, "logs", "browser.log") });
  }
  session.daemon.port = daemonPort;
  fs.writeFileSync(SESSION_PATH, JSON.stringify(session, null, 2));
  const opened = await callDaemon(session, "goto", { url: cfg.baseUrl });
  return out({ ok: opened.ok, runId, url: cfg.baseUrl, revision: health.revision, artifacts, processes: processes.map((p) => p.name), page: opened }, opened.ok ? 0 : 1);
}

// A failed up: stop everything it started, remove its run data, and keep the session file only
// if something refused to stop, so down can try again.
async function abandon(session, failure) {
  const left = [];
  if (session.daemon && !(await stopGroup(session.daemon.pid, session.daemon.startedAt))) left.push("browser");
  for (const p of session.processes) if (!(await stopGroup(p.pid, p.startedAt))) left.push(p.name);
  for (const target of session.cleanup || []) {
    if (target !== path.resolve(process.cwd()) && path.basename(target).includes(session.runId)) fs.rmSync(target, { recursive: true, force: true });
  }
  if (session.daemon?.portFile) fs.rmSync(session.daemon.portFile, { force: true });
  const file = sessionPath(session.runId);
  if (left.length) fs.writeFileSync(file, JSON.stringify(session, null, 2));
  else fs.rmSync(file, { force: true });
  return out({ ok: false, ...failure, ...(left.length ? { left, note: `run verify-app down --run ${session.runId}` } : {}) }, 1);
}

function loadSession(flags) {
  const file = findSessionFile(flags);
  if (!file) return null;
  return { ...readJson(file), file };
}

async function callDaemon(session, cmd, args) {
  if (!session.daemon) throw new UsageError(`run ${session.runId} was started with --no-browser: start a run without it to drive the UI`);
  const res = await fetch(`http://127.0.0.1:${session.daemon.port}/`, {
    method: "POST",
    headers: { "content-type": "application/json", "x-verify-token": session.daemon.token },
    body: JSON.stringify({ cmd, args }),
    signal: AbortSignal.timeout(120000),
  });
  return res.json();
}

async function doctor(flags) {
  readRawConfig();
  const session = loadSession(flags);
  if (!session) return out({ ok: false, error: "no session: run verify-app up" }, 3);
  const cfg = loadConfig(sessionCtx(session));
  const processes = session.processes.map((p) => ({ name: p.name, alive: groupAlive(p.pid, p.startedAt) }));
  const health = await checkHealth(cfg);
  const browser = !session.daemon
    ? { ok: true, skipped: "started with --no-browser" }
    : alive(session.daemon.pid) ? await callDaemon(session, "identify", { app: cfg.app, marker: cfg.marker || null }) : { ok: false, error: "browser session is gone" };
  const expectedRevision = cfg.health.expectRevision || null;
  const revisionOk = !expectedRevision || health.revision === expectedRevision;
  const ok = processes.every((p) => p.alive) && health.ok && browser.ok && revisionOk;
  return out({ ok, runId: session.runId, url: cfg.baseUrl, processes, health, revisionOk, browser }, ok ? 0 : 1);
}

function locatorArgs(flags) {
  const by = {};
  for (const key of ["role", "name", "label", "text", "component", "testid", "within-role", "within-name", "nth"]) {
    if (flags[key] !== undefined) by[key] = flags[key];
  }
  if (by.role && ROLES_NEEDING_NAME.has(by.role) && by.name === undefined) {
    throw new UsageError(`--role ${by.role} needs --name: find controls by role and accessible name`);
  }
  if (!by.role && !by.label && !by.text && !by.component && !by.testid) {
    throw new UsageError("name the control: --role R --name N, --label L, --text T, --component C or --testid T");
  }
  return by;
}

async function browser(positional, flags) {
  const action = positional[0];
  const args = {};
  switch (action) {
    case "goto": args.url = positional[1] || flags.url; if (!args.url) throw new UsageError("goto needs a path or URL"); break;
    case "click": case "check": case "uncheck": Object.assign(args, locatorArgs(flags)); break;
    case "fill": Object.assign(args, locatorArgs(flags)); if (flags.value === undefined) throw new UsageError("fill needs --value"); args.value = String(flags.value === true ? "" : flags.value); break;
    case "select": Object.assign(args, locatorArgs(flags)); if (flags.option === undefined) throw new UsageError("select needs --option"); args.option = String(flags.option); break;
    case "press": if (!flags.key) throw new UsageError("press needs --key"); args.key = flags.key; break;
    case "expect": Object.assign(args, locatorArgs(flags)); args.absent = Boolean(flags.absent); args.disabled = Boolean(flags.disabled); args.enabled = Boolean(flags.enabled); if (flags.contains) args.contains = String(flags.contains); if (flags.value !== undefined) args.value = String(flags.value); break;
    case "snapshot": if (!flags.path) throw new UsageError("snapshot needs --path"); args.path = path.resolve(flags.path); break;
    case "screenshot": if (!flags.path) throw new UsageError("screenshot needs --path"); args.path = path.resolve(flags.path); args.full = Boolean(flags.full); break;
    case "viewport": args.width = Number(flags.width); args.height = Number(flags.height || 900); if (!args.width) throw new UsageError("viewport needs --width"); break;
    default: throw new UsageError(`unknown browser action: ${action}`);
  }
  if (flags.timeout) args.timeout = Number(flags.timeout);
  const session = loadSession(flags);
  if (!session) return out({ ok: false, error: "no session: run verify-app up" }, 3);
  const result = await callDaemon(session, action, args);
  return out(result, result.ok ? 0 : 1);
}

async function api(positional, flags) {
  if (positional[0] !== "get") throw new UsageError("api supports only get: inspection never changes state");
  const target = positional[1];
  if (!target) throw new UsageError("api get needs a path");
  if (/^[a-z][a-z0-9+.-]*:|^[\\/]{2}/i.test(target)) throw new UsageError("api get takes a path under apiUrl, not a full URL");
  readRawConfig();
  const session = loadSession(flags);
  if (!session) return out({ ok: false, error: "no session: run verify-app up" }, 3);
  const cfg = loadConfig(sessionCtx(session));
  const base = new URL((cfg.apiUrl || cfg.baseUrl).replace(/\/?$/, "/"));
  const url = new URL(target.replace(/^\/+/, ""), base);
  if (url.origin !== base.origin) throw new UsageError("api get may only read from the app's own apiUrl");
  for (const pair of positional.slice(2)) {
    const [k, ...rest] = pair.split("=");
    url.searchParams.set(k, rest.join("="));
  }
  const headers = {};
  for (const [k, v] of Object.entries(cfg.apiHeaders || {})) headers[k] = v.replace(/\$\{(\w+)\}/g, (_, name) => process.env[name] || "");
  const res = await fetch(url, { headers, signal: AbortSignal.timeout(15000) });
  const text = await res.text();
  let body = text;
  try { body = JSON.parse(text); } catch { /* not JSON */ }
  return out({ ok: res.ok, status: res.status, path: url.pathname + url.search, body }, res.ok ? 0 : 1);
}

async function trace(positional, flags) {
  const session = loadSession(flags);
  if (!session) return out({ ok: false, error: "no session: run verify-app up" }, 3);
  const which = positional[0];
  if (which === "start") {
    const result = await callDaemon(session, "traceStart", {});
    return out(result, result.ok ? 0 : 1);
  }
  if (which === "stop") {
    if (!flags.path) throw new UsageError("trace stop needs --path");
    const result = await callDaemon(session, "traceStop", { path: path.resolve(flags.path) });
    return out(result, result.ok ? 0 : 1);
  }
  throw new UsageError("trace start | trace stop --path P");
}

async function reset(flags) {
  if (!readRawConfig().reset) throw new UsageError('verify.config.json has no "reset" command');
  const session = loadSession(flags);
  if (!session) return out({ ok: false, error: "no session: run verify-app up" }, 3);
  const cfg = loadConfig(sessionCtx(session));
  const res = runShell(cfg.reset, process.cwd(), runEnv(cfg));
  if (res.code !== 0) return out({ ok: false, step: "reset", error: res.stderr }, 1);
  const page = session.daemon ? await callDaemon(session, "fresh", { url: cfg.baseUrl }) : null;
  const ok = !page || page.ok !== false;
  return out({ ok, reset: true, page }, ok ? 0 : 1);
}

async function down(flags) {
  const session = loadSession(flags);
  if (!session) return out({ ok: true, stopped: [], note: "no session was running" }, 0);
  const stopped = [];
  const left = [];
  let video = null;
  if (session.daemon && groupAlive(session.daemon.pid, session.daemon.startedAt)) {
    try { video = (await callDaemon(session, "close", {})).video || null; } catch { /* already closing */ }
    for (let i = 0; i < 10 && groupAlive(session.daemon.pid, session.daemon.startedAt); i++) await sleep(100);
    (await stopGroup(session.daemon.pid, session.daemon.startedAt) ? stopped : left).push("browser");
  }
  for (const p of session.processes) {
    const wasUp = groupAlive(p.pid, p.startedAt);
    if (!(await stopGroup(p.pid, p.startedAt))) left.push(p.name);
    else if (wasUp) stopped.push(p.name);
  }
  const removed = [];
  for (const target of session.cleanup || []) {
    if (target === path.resolve(process.cwd()) || !path.basename(target).includes(session.runId)) continue;
    fs.rmSync(target, { recursive: true, force: true });
    removed.push(target);
  }
  if (session.daemon?.portFile) fs.rmSync(session.daemon.portFile, { force: true });
  if (left.length) return out({ ok: false, error: "these did not stop; the session file is kept so down can be run again", left, stopped, removed }, 1);
  fs.rmSync(session.file, { force: true });
  return out({ ok: true, stopped, removed, kept: session.artifacts, video }, 0);
}

// ---------------------------------------------------------------- the browser session daemon

async function daemonMain(flags) {
  const { chromium } = loadPlaywright();
  const cfg = loadConfig({ runId: String(flags.run), port: flags.port ? Number(flags.port) : null, head: flags.head || null });
  const viewport = cfg.viewport || { width: 1440, height: 900 };
  const browserInstance = await chromium.launch({ headless: cfg.headless !== false, ...(cfg.browserPath ? { executablePath: cfg.browserPath } : {}) });
  // The HTTP server would keep this process alive after a SIGTERM: close the browser and exit.
  const quit = () => {
    setTimeout(() => process.exit(0), 2000).unref();
    browserInstance.close().catch(() => {}).finally(() => process.exit(0));
  };
  process.on("SIGTERM", quit);
  process.on("SIGINT", quit);
  const contextOptions = { viewport, locale: cfg.locale || "en-US" };
  if (flags.video) contextOptions.recordVideo = { dir: path.join(flags.artifacts, "video"), size: viewport };
  let context = await browserInstance.newContext(contextOptions);
  let page = await context.newPage();
  let tracing = false;
  const timeout = cfg.actionTimeoutMs || 10000;

  function locate(args) {
    let scope = page;
    if (args["within-role"]) scope = page.getByRole(args["within-role"], { name: args["within-name"], exact: true });
    let loc;
    if (args.role) loc = scope.getByRole(args.role, args.name === undefined ? {} : { name: String(args.name), exact: true });
    else if (args.label) loc = scope.getByLabel(String(args.label), { exact: true });
    else if (args.text) loc = scope.getByText(String(args.text), { exact: true });
    else if (args.component) loc = scope.locator(`[data-component="${String(args.component).replaceAll('"', '\\"')}"]`);
    else loc = scope.getByTestId(String(args.testid));
    if (args.nth !== undefined) loc = loc.nth(Number(args.nth));
    return loc;
  }

  function describe(args) {
    if (args.role) return `${args.role} "${args.name ?? ""}"`;
    if (args.label) return `label "${args.label}"`;
    if (args.text) return `text "${args.text}"`;
    if (args.component) return `component "${args.component}"`;
    return `testid "${args.testid}"`;
  }

  async function withRequests(fn) {
    const seen = [];
    let pending = 0;
    let lastActivity = Date.now();
    const onRequest = (req) => { if (["document", "xhr", "fetch"].includes(req.resourceType())) { pending++; lastActivity = Date.now(); } };
    const onDone = (req) => { if (["document", "xhr", "fetch"].includes(req.resourceType())) { pending = Math.max(0, pending - 1); lastActivity = Date.now(); } };
    const onResponse = (res) => {
      const req = res.request();
      if (["document", "xhr", "fetch"].includes(req.resourceType())) {
        const u = new URL(req.url());
        seen.push({ method: req.method(), path: u.pathname + u.search, status: res.status() });
      }
    };
    page.on("request", onRequest);
    page.on("requestfinished", onDone);
    page.on("requestfailed", onDone);
    page.on("response", onResponse);
    try {
      const extra = await fn();
      // Settle: wait until no page request has been in flight for 300 ms (at most 5 s), so a
      // save the action started is reported with the action, not with the next one.
      const settleBy = Date.now() + 5000;
      await sleep(150);
      while (Date.now() < settleBy && (pending > 0 || Date.now() - lastActivity < 300)) await sleep(50);
      return { ...extra, requests: seen };
    } finally {
      page.off("request", onRequest);
      page.off("requestfinished", onDone);
      page.off("requestfailed", onDone);
      page.off("response", onResponse);
    }
  }

  async function state() {
    return { url: page.url(), title: await page.title() };
  }

  const handlers = {
    async identify({ app, marker }) {
      const title = await page.title();
      let markerFound = null;
      if (marker) markerFound = (await locate(marker).count()) > 0;
      const ok = title.includes(app) || markerFound === true;
      return { ok, title, url: page.url(), markerFound, note: ok ? "app identity confirmed" : `page title "${title}" does not name "${app}" and the marker was not found` };
    },
    async goto({ url }) {
      const target = new URL(url, cfg.baseUrl).toString();
      const r = await withRequests(async () => ({ status: (await page.goto(target, { timeout }))?.status() ?? null }));
      return { ok: r.status === null || r.status < 400, ...r, ...(await state()) };
    },
    async fresh({ url }) {
      await context.clearCookies();
      await page.goto(new URL(url, cfg.baseUrl).toString(), { timeout });
      return { ok: true, ...(await state()) };
    },
    async click(args) {
      const loc = locate(args);
      const r = await withRequests(async () => { await loc.click({ timeout: args.timeout || timeout }); return {}; });
      return { ok: true, action: `click ${describe(args)}`, ...r, ...(await state()) };
    },
    async check(args) {
      await locate(args).check({ timeout: args.timeout || timeout });
      return { ok: true, action: `check ${describe(args)}`, ...(await state()) };
    },
    async uncheck(args) {
      await locate(args).uncheck({ timeout: args.timeout || timeout });
      return { ok: true, action: `uncheck ${describe(args)}`, ...(await state()) };
    },
    async fill(args) {
      const loc = locate(args);
      await loc.fill(args.value, { timeout: args.timeout || timeout });
      return { ok: true, action: `fill ${describe(args)}`, value: await loc.inputValue(), ...(await state()) };
    },
    async select(args) {
      const r = await withRequests(async () => ({ selected: await locate(args).selectOption({ label: args.option }, { timeout: args.timeout || timeout }) }));
      return { ok: true, action: `select ${describe(args)}`, ...r, ...(await state()) };
    },
    async press({ key }) {
      const r = await withRequests(async () => { await page.keyboard.press(key); return {}; });
      return { ok: true, action: `press ${key}`, ...r, ...(await state()) };
    },
    async expect(args) {
      const loc = locate(args);
      const wait = args.timeout || timeout;
      try {
        if (args.absent) {
          await loc.first().waitFor({ state: "detached", timeout: wait }).catch(async () => {
            if ((await loc.count()) > 0 && (await loc.first().isVisible())) throw new Error(`${describe(args)} is still visible`);
          });
          return { ok: true, check: `${describe(args)} absent`, ...(await state()) };
        }
        await loc.first().waitFor({ state: "visible", timeout: wait });
        const found = { count: await loc.count(), text: (await loc.first().innerText().catch(() => "")).slice(0, 500) };
        if (args.contains !== undefined && !found.text.includes(args.contains)) return { ok: false, check: `${describe(args)} contains "${args.contains}"`, found, ...(await state()) };
        if (args.value !== undefined) {
          found.value = await loc.first().inputValue();
          if (found.value !== args.value) return { ok: false, check: `${describe(args)} has value "${args.value}"`, found, ...(await state()) };
        }
        if (args.disabled && (await loc.first().isEnabled())) return { ok: false, check: `${describe(args)} disabled`, found, ...(await state()) };
        if (args.enabled && !(await loc.first().isEnabled())) return { ok: false, check: `${describe(args)} enabled`, found, ...(await state()) };
        return { ok: true, check: describe(args), found, ...(await state()) };
      } catch (err) {
        return { ok: false, check: describe(args), error: String(err.message).split("\n")[0], ...(await state()) };
      }
    },
    async snapshot({ path: file }) {
      fs.mkdirSync(path.dirname(file), { recursive: true });
      const aria = await page.locator("body").ariaSnapshot();
      fs.writeFileSync(file, aria + "\n");
      return { ok: true, path: file, lines: aria.split("\n").length, ...(await state()) };
    },
    async screenshot({ path: file, full }) {
      fs.mkdirSync(path.dirname(file), { recursive: true });
      await page.screenshot({ path: file, fullPage: full });
      return { ok: true, path: file, ...(await state()) };
    },
    async viewport({ width, height }) {
      await page.setViewportSize({ width, height });
      return { ok: true, viewport: { width, height } };
    },
    async traceStart() {
      await context.tracing.start({ screenshots: true, snapshots: true });
      tracing = true;
      return { ok: true, tracing };
    },
    async traceStop({ path: file }) {
      if (!tracing) return { ok: false, error: "no trace running: run verify-app trace start first" };
      fs.mkdirSync(path.dirname(file), { recursive: true });
      await context.tracing.stop({ path: file });
      tracing = false;
      return { ok: true, path: file, open: `npx playwright show-trace ${file}` };
    },
    async close() {
      const video = page.video();
      await context.close();
      await browserInstance.close();
      return { ok: true, video: video ? await video.path() : null };
    },
  };

  const server = createServer((req, res) => {
    if (req.headers["x-verify-token"] !== flags.token) { res.writeHead(403); res.end(); return; }
    let body = "";
    req.on("data", (c) => { body += c; });
    req.on("end", async () => {
      let result;
      try {
        const { cmd, args } = JSON.parse(body);
        const fn = handlers[cmd];
        result = fn ? await fn(args || {}) : { ok: false, error: `unknown command ${cmd}` };
      } catch (err) {
        result = { ok: false, error: String(err.message).split("\n")[0], url: page.url() };
      }
      res.writeHead(200, { "content-type": "application/json" });
      res.end(JSON.stringify(result));
      if (result && result.video !== undefined) setTimeout(() => process.exit(0), 50);
    });
  });
  server.listen(0, "127.0.0.1", () => {
    const tmp = `${flags["port-file"]}.tmp`;   // write then rename, so up never reads a half-written file
    fs.writeFileSync(tmp, String(server.address().port));
    fs.renameSync(tmp, flags["port-file"]);
  });
}

// ---------------------------------------------------------------- entry

async function main() {
  const [command, ...rest] = process.argv.slice(2);
  const { positional, flags } = parseArgs(rest);
  try {
    switch (command) {
      case "__daemon": return await daemonMain(flags);
      case "up": return await up(flags);
      case "doctor": return await doctor(flags);
      case "browser": return await browser(positional, flags);
      case "api": return await api(positional, flags);
      case "trace": return await trace(positional, flags);
      case "reset": return await reset(flags);
      case "down": return await down(flags);
      default: throw new UsageError(`usage: verify-app up | doctor | browser <action> | api get <path> | trace start|stop | reset | down`);
    }
  } catch (err) {
    if (err instanceof UsageError) return out({ ok: false, error: err.message }, 2);
    return out({ ok: false, error: String(err.message).split("\n")[0] }, 1);
  }
}

// Run only as a command, not when a test imports it. Compared by real path, and without case on
// Windows, where the typed path and the module URL can differ in drive-letter case.
function isMain() {
  if (!process.argv[1]) return false;
  const norm = (p) => { try { p = fs.realpathSync(p); } catch { /* keep as given */ } return process.platform === "win32" ? p.toLowerCase() : p; };
  return norm(path.resolve(process.argv[1])) === norm(fileURLToPath(import.meta.url));
}
if (isMain()) main();
