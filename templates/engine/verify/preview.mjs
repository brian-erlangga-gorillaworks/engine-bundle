#!/usr/bin/env node
// preview: keeps a local run of the app on the feature branch up to date on a developer's
// machine, so people see the engine's changes as they land and can steer it early.
// Copied into a product repo at .engine/verify/ by skills/verify-harness, beside verify-app.mjs.
//
//   node .engine/verify/preview.mjs --branch <feature branch>      follow the feature branch
//   node .engine/verify/preview.mjs --ticket <ID>                  follow one ticket's branch before it merges
//   node .engine/verify/preview.mjs --clean                        stop every preview of this clone, remove its checkouts
//
// Options: --port 4400 (the one address to open), --poll 60 (seconds between checks),
// --remote origin, --linear <https://linear.app/your-workspace> (links tickets), --no-notice,
// --allow-shared-data (start a harness whose data is not pinned to its run; see below).
// Stop it with Ctrl+C, or type q and Enter.
//
// It never touches your working copy: it builds in two hidden checkouts in your user cache folder
// (ENGINE_PREVIEW_HOME overrides it) and starts each through verify-app (isolated ports, the
// harness's synthetic seed data). A new version is built beside the running one and swapped in
// only once it is healthy, so the page never goes blank and a broken build leaves the last good
// one running. Each branch or ticket has its own checkouts, so a --branch and a --ticket preview
// can run side by side on different ports. It refuses to start a harness whose env does not pin
// the app's connection strings and data folders to {run} (a best-effort check of what it can see:
// env keys, appsettings*.json and user-secret names), so a preview never opens your dev database.
// It listens on 127.0.0.1 only. http://preview.localhost:<port>/__preview lists every version.
import { spawn, spawnSync } from "node:child_process";
import { createServer, request as httpRequest } from "node:http";
import { request as httpsRequest } from "node:https";
import { createHash } from "node:crypto";
import net from "node:net";
import tls from "node:tls";
import os from "node:os";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const TICKET_ID = /\b[A-Z][A-Z\d]{1,9}-\d+\b/g;
const SLOTS = ["a", "b"];
const LOCAL_HOSTS = new Set(["localhost", "127.0.0.1", "[::1]", "::1"]);
const MAX_ENTRIES = 50;
const MAX_ATTEMPTS = 3;   // builds of one commit before it waits for the next push
// Where an app reads its database or data folder from: .NET connection strings, the common URL
// form, and data folders. The harness env must set at least one, each pinned to {run}; the same
// keys in the developer's own shell are dropped.
const CONNECTION_KEY = /^((ASPNETCORE|DOTNET)_)?ConnectionStrings(__|:)|^(SQL|SQLAZURE|MYSQL|POSTGRESQL|CUSTOM)CONNSTR_|^DATABASE_URL$|_DATA_DIR$/i;

class UsageError extends Error {}

function parseArgs(argv) {
  const flags = {};
  for (let i = 0; i < argv.length; i++) {
    const arg = argv[i];
    if (!arg.startsWith("--")) throw new UsageError(`unexpected argument ${arg}`);
    const key = arg.slice(2);
    const next = argv[i + 1];
    if (next === undefined || next.startsWith("--")) flags[key] = true;
    else { flags[key] = next; i++; }
  }
  return flags;
}

const running = new Set();   // children in flight, so a stop can end them instead of waiting
let halted = false;          // once stopping, nothing new starts except the stop's own commands

// Ends a child and everything it started: its process group, or its tree on Windows.
function killTree(child) {
  if (child.exitCode !== null || !child.pid) return;
  if (process.platform === "win32") spawnSync("taskkill", ["/pid", String(child.pid), "/T", "/F"], { windowsHide: true, stdio: "ignore" });
  else { try { process.kill(-child.pid, "SIGKILL"); } catch { try { child.kill("SIGKILL"); } catch { /* gone */ } } }
}

// Runs a command without blocking the proxy; resolves with its exit code and output.
function run(cmd, args, opts = {}) {
  const { duringStop, ...spawnOpts } = opts;
  if (halted && !duringStop) return Promise.resolve({ code: -1, stdout: "", stderr: "the preview is stopping" });
  return new Promise((resolve) => {
    const child = spawn(cmd, args, { ...spawnOpts, stdio: ["ignore", "pipe", "pipe"], windowsHide: true, detached: process.platform !== "win32" });
    running.add(child);
    child.on("exit", () => running.delete(child));
    let stdout = "";
    let stderr = "";
    child.stdout.on("data", (d) => { stdout += d; });
    child.stderr.on("data", (d) => { stderr += d; });
    child.on("error", (err) => resolve({ code: -1, stdout, stderr: String(err.message) }));
    child.on("close", (code) => resolve({ code, stdout, stderr }));
  });
}

async function git(cwd, ...args) {
  const res = await run("git", args, { cwd });
  if (res.code !== 0) throw new Error(`git ${args[0]} failed: ${res.stderr.trim().split("\n").pop()}`);
  return res.stdout.trim();
}

function escapeHtml(text) {
  return String(text).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
}

function lastJson(text) {
  try { return JSON.parse(text.trim().split("\n").pop()); } catch { return null; }
}

// A child env without the harness variables a developer may have set for their own runs: each
// checkout must use its own verify.config.json and session files.
// Connection strings in the developer's own shell are dropped too: the harness's env sets the
// ones the preview uses, pinned to its run.
function childEnv() {
  const env = { ...process.env };
  for (const key of Object.keys(env)) {
    if (["VERIFY_APP_CONFIG", "VERIFY_APP_RUN", "VERIFY_APP_SESSION"].includes(key) || CONNECTION_KEY.test(key)) delete env[key];
  }
  return env;
}

function shortHash(text) {
  return createHash("sha256").update(text).digest("hex").slice(0, 10);
}

// The user cache folder, outside the repo, so editors, watchers and tests never see the checkouts.
export function cacheBase(env = process.env, platform = process.platform) {
  if (env.ENGINE_PREVIEW_HOME) return path.resolve(env.ENGINE_PREVIEW_HOME);
  if (platform === "win32") return path.join(env.LOCALAPPDATA || path.join(os.homedir(), "AppData", "Local"), "engine-preview");
  if (platform === "darwin") return path.join(os.homedir(), "Library", "Caches", "engine-preview");
  return path.join(env.XDG_CACHE_HOME || path.join(os.homedir(), ".cache"), "engine-preview");
}

// True when the harness keeps each run's data apart: at least one value in its env holds {run}
// (a connection string, a data folder), and every connection string it sets does. env wins over
// the app's own settings and user secrets, so that is what keeps a preview off the developer's
// dev database. {run} only in a process name or a cleanup folder does not count.
// appNames: the connection string names the app's own settings declare (.NET appsettings*.json
// ConnectionStrings); each needs its pinned ConnectionStrings__<Name> in env, or the app falls
// back to appsettings.Development.json or the developer's user secrets.
// Where {run} must sit for a value to name its own database: a connection string's database or
// file keys, a URL's path (not its query), anywhere in a data folder.
export function namesRunDatabase(key, value) {
  const v = String(value);
  if (/_DATA_DIR$/i.test(key)) return v.includes("{run}");
  if (/^DATABASE_URL$/i.test(key) || /^[a-z][a-z0-9+.-]*:\/\//i.test(v) || /^file:/i.test(v)) {   // any URL form, e.g. a Mongo or Postgres URI
    if (/^file:/i.test(v)) return v.split("?")[0].includes("{run}");   // file:./dev-{run}.db
    const m = v.match(/^[a-z][a-z0-9+.-]*:\/\/[^/?#]*(\/[^?#]*)/i);
    return Boolean(m && m[1].includes("{run}"));
  }
  return v.split(";").some((part) => {
    const [k, ...rest] = part.split("=");
    return /^\s*(database|initial catalog|filename|attachdbfilename|data source|dbname)\s*$/i.test(k) && rest.join("=").includes("{run}");
  });
}

// cfg.previewSharedConnections: connection names that hold no person's data and may stay shared
// (a local cache, a storage emulator), listed in verify.config.json and checked at review. They are
// exempt one by one; the rest are still checked.
export function pinsDataToRun(cfg, appNames = []) {
  const env = cfg?.env && typeof cfg.env === "object" ? Object.entries(cfg.env) : [];
  const shared = new Set((cfg?.previewSharedConnections || []).map((n) => String(n).toLowerCase()));
  const nameOf = (k) => k.replace(/^((ASPNETCORE|DOTNET)_)?ConnectionStrings(__|:)/i, "").toLowerCase();
  const connections = env.filter(([k]) => CONNECTION_KEY.test(k) && !shared.has(nameOf(k)));
  const missing = appNames.filter((name) => !shared.has(name.toLowerCase()) && !env.some(([k, v]) => /^((ASPNETCORE|DOTNET)_)?ConnectionStrings(__|:)/i.test(k) && nameOf(k) === name.toLowerCase() && namesRunDatabase(k, v)));
  return connections.length > 0 && connections.every(([k, v]) => namesRunDatabase(k, v)) && missing.length === 0;
}

// Reads JSON the way .NET reads appsettings and secrets.json: comments and trailing commas allowed.
export function parseJsonc(text) {
  let out = "";
  let inString = false;
  for (let i = 0; i < text.length; i++) {
    const c = text[i];
    if (inString) {
      out += c;
      if (c === "\\") { out += text[++i] ?? ""; continue; }
      if (c === '"') inString = false;
    } else if (c === '"') { inString = true; out += c; }
    else if (c === "/" && text[i + 1] === "/") { while (i < text.length && text[i] !== "\n") i++; out += "\n"; }
    else if (c === "/" && text[i + 1] === "*") { i += 2; while (i < text.length && !(text[i] === "*" && text[i + 1] === "/")) i++; i++; }
    else out += c;
  }
  return JSON.parse(out.replace(/^﻿/, "").replace(/,(\s*[}\]])/g, "$1"));
}

// Connection string names in a settings object: nested ("ConnectionStrings": {...}) or flat
// ("ConnectionStrings:Main", as user secrets store them). Names only, never values.
function connectionNamesIn(json) {
  const names = [];
  for (const key of Object.keys(json || {})) {
    // Configuration keys are not case-sensitive in .NET: connectionStrings reads the same.
    if (/^connectionstrings$/i.test(key) && json[key] && typeof json[key] === "object") names.push(...Object.keys(json[key]));
    const m = key.match(/^ConnectionStrings:(.+)$/i);
    if (m) names.push(m[1]);
  }
  return names;
}

function userSecretsFile(id, env = process.env, platform = process.platform) {
  return platform === "win32"
    ? path.join(env.APPDATA || path.join(os.homedir(), "AppData", "Roaming"), "Microsoft", "UserSecrets", id, "secrets.json")
    : path.join(os.homedir(), ".microsoft", "usersecrets", id, "secrets.json");
}

// The connection string names a .NET app can read: its appsettings*.json files and, for each
// project with a UserSecretsId, the developer's own secrets.json (key names only, never values,
// never logged). A settings file it cannot read is reported, so the guard never passes blind.
export function appConnectionNames(dir, secretsFile = userSecretsFile) {
  const names = new Set();
  const unreadable = [];
  const launchKeys = [];   // connection keys a launch profile sets: under dotnet run they beat the harness env
  const readNames = (file) => {
    try { for (const n of connectionNamesIn(parseJsonc(fs.readFileSync(file, "utf8")))) names.add(n); }
    catch { unreadable.push(file); }
  };
  const walk = (d, depth) => {
    let entries = [];
    try { entries = fs.readdirSync(d, { withFileTypes: true }); } catch { return; }
    for (const e of entries) {
      const full = path.join(d, e.name);
      if (e.isDirectory() && depth < 5 && !/^(node_modules|bin|obj|\.git|artifacts|dist|build)$/i.test(e.name)) walk(full, depth + 1);
      else if (e.isFile() && /^appsettings(\..+)?\.json$/i.test(e.name)) readNames(full);
      else if (e.isFile() && /^launchSettings\.json$/i.test(e.name)) {
        try {
          for (const profile of Object.values(parseJsonc(fs.readFileSync(full, "utf8")).profiles || {})) {
            for (const key of Object.keys(profile?.environmentVariables || {})) if (CONNECTION_KEY.test(key)) launchKeys.push(key);
          }
        } catch { unreadable.push(full); }
      }
      else if (e.isFile() && /\.(cs|fs|vb)proj$|\.props$/i.test(e.name)) {   // Directory.Build.props too
        const id = fs.readFileSync(full, "utf8").match(/<UserSecretsId>\s*([^<\s]+)\s*<\/UserSecretsId>/i)?.[1];
        const file = id && secretsFile(id);
        if (file && fs.existsSync(file)) readNames(file);
      }
    }
  };
  walk(dir, 0);
  return { names: [...names], unreadable, launchKeys: [...new Set(launchKeys)] };
}

function pidAlive(pid) {
  if (!Number.isInteger(pid) || pid <= 0) return false;
  try { process.kill(pid, 0); return true; } catch (err) { return err.code === "EPERM"; }
}

// A lock is live when its process exists and its preview answers on its port with the same key,
// or it was written in the last 30 seconds (that preview may still be binding its port).
async function lockLive(held) {
  if (!pidAlive(held.pid)) return false;
  if (Date.now() - (held.at || 0) < 30000) return true;
  try {
    const res = await fetch(`http://127.0.0.1:${held.port}/__preview/state.json`, { signal: AbortSignal.timeout(2000) });
    return (await res.json()).key === held.key;
  } catch { return false; }
}

function canConnect(url) {
  return new Promise((resolve) => {
    const target = new URL(url);
    const port = Number(target.port || (target.protocol === "https:" ? 443 : 80));
    const sock = net.connect(port, target.hostname.replace(/^\[|\]$/g, ""));
    const done = (ok) => { sock.destroy(); resolve(ok); };
    sock.setTimeout(2000, () => done(false));
    sock.once("connect", () => done(true));
    sock.once("error", () => done(false));
  });
}

function isLoopback(hostname) {
  return hostname === "localhost" || hostname === "::1" || /^127\./.test(hostname);
}

function githubBase(remoteUrl) {
  const m = remoteUrl.match(/github\.com[:/]([^/]+)\/([^/]+?)(?:\.git)?\/?$/);
  return m ? `https://github.com/${m[1]}/${m[2]}` : null;
}

export function describeCommit(line, links) {
  const [sha, ...rest] = line.split("\t");
  const subject = rest.join("\t");
  const tickets = [...new Set(subject.match(TICKET_ID) || [])];
  const pr = subject.match(/\(#(\d+)\)\s*$/)?.[1] || null;
  return {
    sha: sha.slice(0, 7),
    subject,
    tickets: tickets.map((id) => ({ id, url: links.linear ? `${links.linear.replace(/\/$/, "")}/issue/${id}` : null })),
    pr: pr ? { number: Number(pr), url: links.github ? `${links.github}/pull/${pr}` : null } : null,
  };
}

class Preview {
  constructor(flags) {
    this.remote = String(flags.remote || "origin");
    for (const key of ["port", "poll", "remote", "branch", "ticket", "linear"]) {
      if (flags[key] === true) throw new UsageError(`--${key} needs a value`);
    }
    this.port = Number(flags.port || 4400);
    this.pollMs = 1000 * Math.max(1, Number(flags.poll || 60));
    this.notice = !flags["no-notice"];
    this.linear = typeof flags.linear === "string" ? flags.linear : null;
    this.branch = typeof flags.branch === "string" ? flags.branch : null;
    this.ticket = typeof flags.ticket === "string" ? flags.ticket.toUpperCase() : null;
    if (!Number.isInteger(this.port) || this.port < 1 || this.port > 65535) throw new UsageError("--port must be a port number");
    this.allowSharedData = Boolean(flags["allow-shared-data"]);
    this.active = null;     // { slot, sha, url }
    this.building = null;   // { slot, sha }
    this.lastSeen = null;   // the last sha that went live; later lists of changes start from it
    this.failed = null;     // { sha, attempts, nextAt, commits, final } the tip that did not start
    this.entries = [];      // newest first
    this.waiting = null;    // why there is nothing to show yet
    this.stopping = false;
  }

  async init() {
    this.root = await git(process.cwd(), "rev-parse", "--show-toplevel");
    const url = await git(this.root, "remote", "get-url", this.remote).catch(() => "");
    this.links = { github: githubBase(url), linear: this.linear };
    // One folder per clone; inside it, one per branch or ticket followed.
    this.repoHome = path.join(cacheBase(), `${path.basename(this.root)}-${shortHash(path.resolve(this.root).toLowerCase())}`);
  }

  // Where this preview keeps its checkouts, lock and tip ref; separate for each branch or ticket.
  instance() {
    if (!this.branch && !this.ticket) throw new UsageError("pass --branch <feature branch> or --ticket <ID>");
    this.key = shortHash(this.branch ? `branch:${this.branch}` : `ticket:${this.ticket}`);
    this.home = path.join(this.repoHome, this.key);
    this.tipRef = `refs/engine-preview/${this.key}`;
  }

  // One preview per branch or ticket: a second one would stop the first one's app. The lock file
  // is created exclusively; a lock left by a crash or a reboot (its process id may now belong to
  // something else) is stale unless that preview still answers on its port.
  async takeLock() {
    fs.mkdirSync(this.home, { recursive: true });
    const file = path.join(this.home, "lock.json");
    const mine = JSON.stringify({ pid: process.pid, port: this.port, key: this.key, following: this.branch || this.ticket, at: Date.now() });
    for (let attempt = 0; attempt < 2; attempt++) {
      try {
        fs.writeFileSync(file, mine, { flag: "wx" });
        this.lockFile = file;
        return;
      } catch (err) { if (err.code !== "EEXIST") throw err; }
      let held = null;
      try { held = JSON.parse(fs.readFileSync(file, "utf8")); } catch { /* half written or unreadable */ }
      if (held && await lockLive(held)) {
        throw new UsageError(`a preview of ${held.following} is already running (process ${held.pid}, http://${this.hostLabel()}.localhost:${held.port}); open that one, or stop it first`);
      }
      // Replace the stale lock in one step, then read it back: of two starts that both found it
      // stale, only the one whose write landed last goes on.
      const tmp = `${file}.${process.pid}`;
      fs.writeFileSync(tmp, mine);
      fs.renameSync(tmp, file);
      await new Promise((r) => setTimeout(r, 200));
      try {
        if (JSON.parse(fs.readFileSync(file, "utf8")).pid === process.pid) { this.lockFile = file; return; }
      } catch { /* replaced again */ }
    }
    throw new UsageError(`another preview of ${this.branch || this.ticket} is starting at the same moment; try again`);
  }

  releaseLock() {
    if (!this.lockFile) return;
    try {
      const held = JSON.parse(fs.readFileSync(this.lockFile, "utf8"));
      if (held.pid === process.pid) fs.rmSync(this.lockFile, { force: true });
    } catch { /* already gone */ }
  }

  slotPath(slot) { return path.join(this.home, slot); }

  // Its own host name, so the browser keeps its cookies apart from the developer's own apps on
  // localhost (cookies ignore the port) and from a --ticket preview beside it.
  hostLabel() { return this.ticket ? this.ticket.toLowerCase() : "preview"; }

  address(p = "") { return `http://${this.hostLabel()}.localhost:${this.port}${p}`; }

  async verifyApp(slot, ...args) {
    const dir = this.slotPath(slot);
    const cli = path.join(dir, ".engine", "verify", "verify-app.mjs");
    if (!fs.existsSync(cli)) return { code: 3, json: { ok: false, error: "no verify harness in this version" } };
    const res = await run(process.execPath, [cli, ...args, "--run", `pv-${this.key}-${slot}`], { cwd: dir, env: childEnv(), duringStop: args[0] === "down" });
    return { code: res.code, json: lastJson(res.stdout), stderr: res.stderr };
  }

  async stopSlot(slot) {
    if (fs.existsSync(this.slotPath(slot))) await this.verifyApp(slot, "down");
  }

  // Which remote branch to follow: the feature branch, or the one branch that names the ticket.
  async resolveRef() {
    if (this.branch) return this.branch;
    const heads = (await git(this.root, "ls-remote", "--heads", this.remote)).split("\n").filter(Boolean)
      .map((l) => l.split("\t")[1].replace(/^refs\/heads\//, ""));
    // The id as a whole word: feature/notes--DEMO-7 and claude/demo-7-approve match DEMO-7, DEMO-70 does not.
    const id = this.ticket.replace(/[^A-Z\d-]/g, "");
    const named = new RegExp(`(^|[^a-z0-9])${id}($|[^0-9])`, "i");
    const hits = heads.filter((h) => named.test(h));
    if (hits.length === 1) return hits[0];
    if (hits.length === 0) { this.waiting = `No branch for ${this.ticket} yet. It appears once its builder pushes.`; return null; }
    if (this.ref && hits.includes(this.ref)) return this.ref;   // a second branch appeared: keep following the first
    throw new UsageError(`more than one branch names ${this.ticket}: ${hits.join(", ")}; pass --branch`);
  }

  async fetchTip() {
    const ref = await this.resolveRef();
    if (!ref) return null;
    this.ref = ref;
    await git(this.root, "fetch", "--quiet", "--no-tags", "--no-write-fetch-head", this.remote, `+refs/heads/${ref}:${this.tipRef}`);
    return git(this.root, "rev-parse", this.tipRef);
  }

  async checkout(slot, sha) {
    const dir = this.slotPath(slot);
    if (!fs.existsSync(path.join(dir, ".git"))) {
      fs.mkdirSync(this.home, { recursive: true });
      await git(this.root, "-c", "core.longpaths=true", "worktree", "add", "--force", "--detach", dir, sha);
    } else {
      // A stop that ended git mid-checkout leaves index.lock behind; nothing else uses this slot
      // (the per-branch lock is ours), so it is stale. If the checkout still fails, start the slot over.
      try {
        const gitDir = path.resolve(dir, await git(dir, "rev-parse", "--git-dir"));
        fs.rmSync(path.join(gitDir, "index.lock"), { force: true });
        await git(dir, "-c", "core.longpaths=true", "checkout", "--quiet", "--force", "--detach", sha);
      } catch {
        await git(this.root, "worktree", "remove", "--force", dir).catch(() => "");
        fs.rmSync(dir, { recursive: true, force: true });
        await git(this.root, "worktree", "prune");
        await git(this.root, "-c", "core.longpaths=true", "worktree", "add", "--force", "--detach", dir, sha);
        return;
      }
      await git(dir, "-c", "core.longpaths=true", "clean", "-fdq");   // keeps ignored folders (dependencies, build output) for a faster build
    }
  }

  async commitsSince(from, to) {
    const range = from ? `${from}..${to}` : `-1 ${to}`;
    const out = await git(this.root, "log", "--first-parent", "--format=%H%x09%s", ...range.split(" ")).catch(() => "");
    return out.split("\n").filter(Boolean).slice(0, 30).map((l) => describeCommit(l, this.links));
  }

  record(entry) {
    this.entries.unshift(entry);
    this.entries.length = Math.min(this.entries.length, MAX_ENTRIES);
    const what = entry.commits.map((c) => c.tickets.map((t) => t.id).join(" ") || c.subject).join(", ") || entry.sha;
    const retry = entry.retryAt ? ` Trying again at ${new Date(entry.retryAt).toLocaleTimeString()}.` : "";
    const line = entry.status === "live" ? `Live at ${entry.sha.slice(0, 7)}: ${what}` : `Build of ${entry.sha.slice(0, 7)} failed (${entry.error}); still showing ${this.active ? this.active.sha.slice(0, 7) : "nothing"}. Log: ${entry.log || "none"}.${retry}`;
    process.stdout.write(`[preview] ${new Date().toLocaleTimeString()} ${line}\n`);
  }

  async build(sha) {
    const slot = this.active?.slot === "a" ? "b" : "a";
    this.building = { slot, sha };
    const retrying = this.failed?.sha === sha;
    // Listed since the last version that went live, so commits of a failed build show with the next good one.
    const commits = retrying ? this.failed.commits : await this.commitsSince(this.lastSeen, sha);
    const entry = { sha, at: new Date().toISOString(), commits, status: "failed", error: null, log: null, final: false };
    try {
      await this.stopSlot(slot);
      if (this.stopping) return;
      await this.checkout(slot, sha);
      if (this.stopping) return;
      const dir = this.slotPath(slot);
      const configFile = path.join(dir, ".engine", "verify", "verify.config.json");
      if (!fs.existsSync(configFile)) {
        entry.error = "this version has no verify harness yet (it arrives with the harness ticket)";
        entry.final = true;
        return;
      }
      const cfg = JSON.parse(fs.readFileSync(configFile, "utf8"));
      if (![cfg.baseUrl, cfg.health?.url].every((u) => String(u || "").includes("{port}"))) {
        entry.error = "the harness uses a fixed port (baseUrl and health.url need {port}), so two versions cannot run side by side and the running one would answer for the new one. Fix verify.config.json";
        entry.final = true;
        return;
      }
      const app = appConnectionNames(dir);
      if (!this.allowSharedData && app.unreadable.length) {
        entry.error = `cannot read ${app.unreadable.map((f) => path.basename(f)).join(", ")} to check which databases the app uses, so it will not start it. Fix the file, or pass --allow-shared-data`;
        entry.final = true;
        return;
      }
      const noProfile = (cfg.start || []).every((p) => !/\bdotnet\s+run\b/i.test(p.cmd || "") || /--no-launch-profile\b/.test(p.cmd));
      if (!this.allowSharedData && app.launchKeys.length && !noProfile) {
        entry.error = `a launch profile sets ${app.launchKeys.join(", ")}, which under dotnet run overrides the harness env; add --no-launch-profile to the start command`;
        entry.final = true;
        return;
      }
      if (!this.allowSharedData && !pinsDataToRun(cfg, app.names)) {
        entry.error = "the harness does not keep each run's data apart: its env must set the app's connection strings (ConnectionStrings__<Name> for each name in appsettings and your user secrets), DATABASE_URL or *_DATA_DIR, each with {run} in it, or the app could use your own dev data. Fix verify.config.json, or pass --allow-shared-data";
        entry.final = true;
        return;
      }
      if (!fs.readFileSync(path.join(dir, ".engine", "verify", "verify-app.mjs"), "utf8").includes("no-browser")) {
        entry.error = "this version's .engine/verify/verify-app.mjs is older than the preview (no --no-browser); the harness Maintain step copies in the current one";
        entry.final = true;
        return;
      }
      const install = cfg.install;
      if (install) {
        const res = await run(install, [], { cwd: dir, env: childEnv(), shell: true });
        if (res.code !== 0) { entry.error = `install failed: ${res.stderr.trim().split("\n").pop() || `exit ${res.code}`}`; return; }
      }
      const up = await this.verifyApp(slot, "up", "--no-browser");
      if (up.code !== 0 || !up.json?.url) {
        entry.error = up.json?.error || `verify-app up exited ${up.code}`;
        entry.log = up.json?.logs || null;
        return;
      }
      // The health check must have been answered by this build, not by another copy on the same port.
      const revision = up.json.revision ? String(up.json.revision) : null;
      if (revision && !(sha.startsWith(revision) || revision.startsWith(sha))) {
        await this.stopSlot(slot);
        entry.error = `the app that answered the health check is at ${revision.slice(0, 7)}, not this version (is another copy running on the harness's port?)`;
        return;
      }
      if (this.stopping) { await this.stopSlot(slot); return; }
      const previous = this.active;
      this.lastSeen = sha;
      entry.status = "live";
      this.record(entry);   // before the swap, so the state never shows a live version without its changes
      this.active = { slot, sha, url: up.json.url };
      if (this.failed?.sha === sha) this.failed = null;   // a restart of another version keeps the count
      this.waiting = null;
      if (previous && previous.slot !== slot) await this.stopSlot(previous.slot);
    } catch (err) {
      entry.error = String(err.message).split("\n")[0];
    } finally {
      this.building = null;
      if (entry.status !== "live") {
        // A failure can be a flaky install or a slow start: try the same commit again, waiting
        // longer each time, then wait for the next push.
        const attempts = (retrying ? this.failed.attempts : 0) + 1;
        const again = !entry.final && attempts < MAX_ATTEMPTS && !this.stopping;
        const nextAt = again ? Date.now() + this.pollMs * 2 ** attempts : null;
        this.failed = { sha, attempts, nextAt, commits };
        entry.retryAt = nextAt ? new Date(nextAt).toISOString() : null;
        this.record(entry);
      }
    }
  }

  // The live app can die under the preview (a crash, a reboot of its database): rebuild it.
  async activeAnswers() {
    return !this.active || canConnect(this.active.url);
  }

  async tick() {
    if (this.building || this.stopping) return;
    try {
      const sha = await this.fetchTip();
      if (!sha) return;
      if (sha !== this.active?.sha && sha !== this.failed?.sha) return await this.build(sha);
      if (sha === this.failed?.sha && this.failed.nextAt && Date.now() >= this.failed.nextAt) return await this.build(sha);
      if (this.active && !(await this.activeAnswers())) {
        process.stdout.write(`[preview] the app at ${this.active.sha.slice(0, 7)} stopped answering; starting it again\n`);
        const dead = this.active;
        this.active = null;
        await this.stopSlot(dead.slot);
        this.restart = { sha: dead.sha, attempts: 0, nextAt: 0 };
      }
      // The last good version, while nothing is live and the tip cannot start: keep trying it, with
      // its own count, so a newer tip's failure record is never mixed with it.
      if (!this.active && this.restart && Date.now() >= this.restart.nextAt) {
        const keep = this.failed;
        const r = this.restart;
        this.lastSeen = null;
        await this.build(r.sha);
        this.failed = keep;
        if (this.active) this.restart = null;
        else { r.attempts++; r.nextAt = Date.now() + Math.min(this.pollMs * 2 ** r.attempts, 600000); }
      }
    } catch (err) {
      if (err instanceof UsageError) throw err;
      process.stdout.write(`[preview] check failed: ${String(err.message).split("\n")[0]}; trying again in ${this.pollMs / 1000}s\n`);
    }
  }

  state() {
    const current = this.entries.find((e) => e.status === "live" && e.sha === this.active?.sha) || null;
    return {
      key: this.key,
      following: this.ref || this.branch || this.ticket,
      live: this.active ? { sha: this.active.sha, since: current?.at || null, commits: current?.commits || [] } : null,
      building: this.building ? { sha: this.building.sha } : null,
      retryAt: this.failed?.nextAt ? new Date(this.failed.nextAt).toISOString() : null,
      waiting: this.waiting,
      entries: this.entries,
    };
  }

  // ------------------------------------------------------------ the one address the dev opens

  statusPage() {
    const s = this.state();
    const link = (url, text) => (url ? `<a href="${escapeHtml(url)}">${escapeHtml(text)}</a>` : escapeHtml(text));
    const commitLine = (c) => {
      const tickets = c.tickets.map((t) => link(t.url, t.id)).join(" ");
      const pr = c.pr ? ` (${link(c.pr.url, `PR ${c.pr.number}`)})` : "";
      let plain = c.subject.replace(/\s*\(#\d+\)\s*$/, "");
      for (const t of c.tickets) plain = plain.replace(new RegExp(`^${t.id}[:\\s]+|\\s*\\(${t.id}\\)`, "g"), "");
      const subject = escapeHtml(plain.trim() || c.subject);
      return `<li>${tickets ? `${tickets} ` : ""}${subject}${pr} <span class="sha">${c.sha}</span></li>`;
    };
    const rows = s.entries.map((e) => `<section class="${e.status}">
<h3>${e.status === "live" ? "Built" : "Could not build"} <span class="sha">${escapeHtml(e.sha.slice(0, 7))}</span> <time datetime="${e.at}">${escapeHtml(new Date(e.at).toLocaleString())}</time></h3>
${e.error ? `<p class="error">This version did not start: ${escapeHtml(e.error)}${e.log ? `. Log: <code>${escapeHtml(e.log)}</code>` : ""}</p>` : ""}
<ul>${e.commits.map(commitLine).join("") || "<li>No new commits</li>"}</ul></section>`).join("\n");
    const now = s.live
      ? `<p class="now">Showing <span class="sha">${escapeHtml(s.live.sha.slice(0, 7))}</span>. <a href="/">Open the app</a></p>`
      : `<p class="now">Nothing running yet. ${escapeHtml(s.waiting || "The first build is in progress.")}</p>`;
    return `<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="refresh" content="15"><title>Preview: ${escapeHtml(s.following)}</title><style>
body{font:16px/1.5 system-ui,sans-serif;max-width:46rem;margin:0 auto;padding:1.5rem 1rem;color:#1a1a1a;background:#fff}
h1{font-size:1.4rem;margin:0 0 .25rem}h2{font-size:1.15rem;margin:1.25rem 0 0}h3{font-size:1rem;margin:0 0 .25rem}
section{border-top:1px solid #d0d0d0;padding:.75rem 0}.failed h3{color:#a4161a}.error{color:#a4161a;margin:.25rem 0}
.sha{font-family:ui-monospace,monospace;color:#555}time{color:#555;font-weight:normal}ul{margin:.25rem 0;padding-left:1.25rem}
a{color:#0b5cad}a:focus-visible{outline:3px solid #0b5cad;outline-offset:2px}.now{font-size:1.05rem}
</style></head><body><main><h1>Preview of ${escapeHtml(s.following)}</h1>${now}
${s.building ? `<p>Building <span class="sha">${escapeHtml(s.building.sha.slice(0, 7))}</span>. It replaces the current version once it starts.</p>` : ""}
${!s.building && s.retryAt ? `<p>Trying the failed version again at <time datetime="${s.retryAt}">${escapeHtml(new Date(s.retryAt).toLocaleTimeString())}</time>.</p>` : ""}
<h2>What changed</h2>${rows || "<p>No versions yet.</p>"}</main></body></html>`;
  }

  noticeScript() {
    return `(() => {
  const seen = ${JSON.stringify(this.active?.sha || null)};
  const failedAtLoad = ${JSON.stringify(this.entries[0]?.status === "failed" ? this.entries[0].sha : null)};
  let shown = false;
  const names = (commits) => commits.map((c) => c.tickets.map((t) => t.id).join(" ") || c.subject).slice(0, 3).join(", ");
  async function check() {
    try {
      const s = await (await fetch("/__preview/state.json", { cache: "no-store" })).json();
      if (shown) return;
      const latest = s.entries[0];
      if (s.live && s.live.sha !== seen) { shown = true; show("New version" + (names(s.live.commits) ? ": " + names(s.live.commits) : ""), true); }
      else if (latest && latest.status === "failed" && latest.sha !== failedAtLoad) { shown = true; show((names(latest.commits) || "The latest merge") + " did not start. You are still on the last version.", false); }
    } catch { /* the preview is restarting */ }
  }
  function show(message, canReload) {
    const box = document.createElement("div");
    box.setAttribute("role", "status");
    box.style.cssText = "position:fixed;left:16px;bottom:16px;z-index:2147483647;max-width:min(26rem,calc(100vw - 32px));background:#1f2937;color:#fff;font:15px/1.4 system-ui,sans-serif;padding:12px 14px;border-radius:8px;box-shadow:0 4px 16px rgba(0,0,0,.3);display:flex;gap:10px;align-items:center;flex-wrap:wrap";
    const text = document.createElement("span");
    text.textContent = message;
    const reload = document.createElement("button");
    reload.type = "button";
    reload.textContent = "Reload";
    reload.style.cssText = "font:inherit;background:#fff;color:#1f2937;border:0;border-radius:6px;padding:6px 12px;cursor:pointer";
    reload.onclick = () => location.reload();
    const log = document.createElement("a");
    log.href = "/__preview";
    log.textContent = "What changed";
    log.style.color = "#fff";
    for (const el of [reload, log]) { el.onfocus = () => { el.style.outline = "3px solid #93c5fd"; el.style.outlineOffset = "2px"; }; el.onblur = () => { el.style.outline = ""; }; }
    box.append(text, ...(canReload ? [reload] : []), log);
    document.body.append(box);
  }
  check();
  setInterval(check, 10000);
})();`;
  }

  hostAllowed(req) {
    const host = (req.headers.host || "").toLowerCase().replace(/:\d+$/, "");
    return LOCAL_HOSTS.has(host) || /^[a-z0-9-]+\.localhost$/.test(host);
  }

  serve() {
    const server = createServer((req, res) => {
      if (!this.hostAllowed(req)) { res.writeHead(403, { "content-type": "text/plain" }); return res.end("preview answers on localhost only\n"); }
      const url = req.url || "/";
      if (url === "/__preview" || url === "/__preview/") {
        res.writeHead(200, { "content-type": "text/html; charset=utf-8", "cache-control": "no-store" });
        return res.end(this.statusPage());
      }
      if (url === "/__preview/state.json") {
        res.writeHead(200, { "content-type": "application/json", "cache-control": "no-store" });
        return res.end(JSON.stringify(this.state()));
      }
      if (url.startsWith("/__preview/notice.js")) {
        res.writeHead(200, { "content-type": "text/javascript", "cache-control": "no-store" });
        return res.end(this.noticeScript());
      }
      if (!this.active) {
        res.writeHead(503, { "content-type": "text/html; charset=utf-8", "retry-after": "5", "cache-control": "no-store" });
        return res.end(`<!doctype html><html lang="en"><head><meta charset="utf-8"><meta http-equiv="refresh" content="5"><title>Starting preview</title></head><body style="font:16px/1.5 system-ui,sans-serif;padding:2rem"><main><h1>Starting the preview</h1><p>${escapeHtml(this.waiting || "The first build is in progress. This page reloads on its own.")}</p><p><a href="/__preview">See progress</a></p></main></body></html>`);
      }
      this.forward(req, res);
    });
    server.on("upgrade", (req, socket, head) => {
      if (!this.active || !this.hostAllowed(req)) return socket.destroy();
      const target = new URL(this.active.url);
      const secure = target.protocol === "https:";
      const port = Number(target.port || (secure ? 443 : 80));
      const hostname = target.hostname.replace(/^\[|\]$/g, "");
      const onConnect = () => {
        const lines = [`${req.method} ${req.url} HTTP/1.1`];
        for (let i = 0; i < req.rawHeaders.length; i += 2) {
          const name = req.rawHeaders[i];
          lines.push(`${name}: ${name.toLowerCase() === "host" ? target.host : req.rawHeaders[i + 1]}`);
        }
        upstream.write(lines.join("\r\n") + "\r\n\r\n");
        if (head?.length) upstream.write(head);
        upstream.pipe(socket);
        socket.pipe(upstream);
      };
      // A dev certificate on loopback is not trusted by node; the target is always this machine.
      const upstream = secure
        ? tls.connect({ port, host: hostname, servername: net.isIP(hostname) ? undefined : hostname, rejectUnauthorized: !isLoopback(hostname) }, onConnect)
        : net.connect(port, hostname, onConnect);
      upstream.on("error", () => socket.destroy());
      socket.on("error", () => upstream.destroy());
    });
    return new Promise((resolve, reject) => {
      server.once("error", (err) => reject(err.code === "EADDRINUSE" ? new UsageError(`port ${this.port} is in use: pass --port <another>`) : err));
      server.listen(this.port, "127.0.0.1", () => { this.server = server; resolve(); });
    });
  }

  forward(req, res) {
    const target = new URL(this.active.url);
    const origin = target.origin;
    const headers = { ...req.headers, host: target.host };
    const wantsHtml = this.notice && req.method === "GET" && /text\/html/.test(req.headers.accept || "");
    if (wantsHtml) headers["accept-encoding"] = "identity";   // so the notice can be added to the page
    const secure = target.protocol === "https:";
    const hostname = target.hostname.replace(/^\[|\]$/g, "");
    const options = { hostname, port: target.port || (secure ? 443 : 80), method: req.method, path: req.url, headers };
    if (secure) options.rejectUnauthorized = !isLoopback(hostname);
    const upstream = (secure ? httpsRequest : httpRequest)(options, (up) => {
      const out = { ...up.headers };
      if (typeof out.location === "string") {
        try {
          const loc = new URL(out.location);
          if (loc.origin === origin) out.location = loc.pathname + loc.search + loc.hash;
        } catch { /* a relative location stays as it is */ }
      }
      const isHtml = /text\/html/.test(out["content-type"] || "") && !out["content-encoding"];
      if (!wantsHtml || !isHtml) {
        res.writeHead(up.statusCode, out);
        return up.pipe(res);
      }
      const chunks = [];
      up.on("data", (c) => chunks.push(c));
      up.on("end", () => {
        let body = Buffer.concat(chunks).toString("utf8");
        const tag = `<script src="/__preview/notice.js" defer></script>`;
        body = /<\/body>/i.test(body) ? body.replace(/<\/body>(?![\s\S]*<\/body>)/i, `${tag}</body>`) : body + tag;
        delete out["content-length"];
        delete out["transfer-encoding"];
        delete out["content-security-policy"];   // a local preview only; the app's own CSP is checked in review
        const buf = Buffer.from(body, "utf8");
        out["content-length"] = String(buf.length);
        res.writeHead(up.statusCode, out);
        res.end(buf);
      });
    });
    upstream.on("error", (err) => {
      if (!res.headersSent) res.writeHead(502, { "content-type": "text/plain" });
      res.end(`the preview's app did not answer (${err.code || err.message}); see /__preview\n`);
    });
    req.pipe(upstream);
  }

  async start() {
    await this.init();
    this.instance();
    await this.takeLock();   // before anything is stopped: never stop another running preview's app
    await this.serve();
    for (const slot of SLOTS) await this.stopSlot(slot);   // left over from a preview that was killed
    process.stdout.write(`[preview] open ${this.address()}  (what changed: ${this.address("/__preview")}; in Safari use http://localhost:${this.port}). Stop: q and Enter, or Ctrl+C\n`);
    const loop = async () => {
      try { await this.tick(); } catch (err) { await this.shutdown(err); return; }
      if (!this.stopping) this.timer = setTimeout(loop, this.pollMs);
    };
    await loop();
  }

  async shutdown(err) {
    if (this.stopping) {
      // A second Ctrl+C: end what is in flight and leave now; the next start or --clean stops the rest.
      for (const child of running) killTree(child);
      process.exit(err ? 2 : 130);
    }
    this.stopping = true;
    halted = true;
    clearTimeout(this.timer);
    this.server?.close();
    // Never wait out a build: end the install or start in flight, then bring both slots down
    // (verify-app writes its session before it waits for health, so down finds what up started).
    for (const child of running) killTree(child);
    for (let i = 0; i < 50 && this.building; i++) await new Promise((r) => setTimeout(r, 100));
    if (this.lockFile) for (const slot of SLOTS) await this.stopSlot(slot);   // only slots this preview owns
    this.releaseLock();
    if (err) {
      process.stderr.write(`[preview] ${err.message}\n`);
      process.exit(err instanceof UsageError ? 2 : 1);
    }
    process.stdout.write("[preview] stopped\n");
    process.exit(0);
  }

  // Removes every preview of this clone. Refuses while one is running, so it never pulls the
  // checkout out from under a live app.
  async clean() {
    await this.init();
    const keys = fs.existsSync(this.repoHome) ? fs.readdirSync(this.repoHome) : [];
    for (const key of keys) {
      let held = null;
      try { held = JSON.parse(fs.readFileSync(path.join(this.repoHome, key, "lock.json"), "utf8")); } catch { /* no lock */ }
      if (held && await lockLive(held)) throw new UsageError(`the preview of ${held.following} is running (process ${held.pid}); stop it first`);
    }
    for (const key of keys) {
      this.key = key;
      this.home = path.join(this.repoHome, key);
      for (const slot of SLOTS) {
        await this.stopSlot(slot);
        if (fs.existsSync(this.slotPath(slot))) await git(this.root, "worktree", "remove", "--force", this.slotPath(slot)).catch(() => "");
      }
      await git(this.root, "update-ref", "-d", `refs/engine-preview/${key}`).catch(() => "");
    }
    await git(this.root, "worktree", "prune").catch(() => "");
    fs.rmSync(this.repoHome, { recursive: true, force: true });
    process.stdout.write(`[preview] removed ${keys.length} preview${keys.length === 1 ? "" : "s"} and their checkouts\n`);
  }
}

async function main() {
  let preview;
  try {
    const flags = parseArgs(process.argv.slice(2));
    preview = new Preview(flags);
    if (flags.clean) return await preview.clean();
    // SIGBREAK is Ctrl+Break on Windows, SIGHUP a closed terminal; q and Enter works everywhere.
    for (const sig of ["SIGINT", "SIGTERM", "SIGBREAK", "SIGHUP"]) process.on(sig, () => preview.shutdown());
    process.stdin.setEncoding("utf8");
    process.stdin.on("data", (text) => { if (/^\s*q(uit)?\s*$/i.test(text)) preview.shutdown(); });
    process.stdin.on("error", () => { /* no terminal attached */ });
    await preview.start();
  } catch (err) {
    if (preview && !preview.stopping && preview.server) return preview.shutdown(err);
    process.stderr.write(`[preview] ${err.message}\n`);
    process.exit(err instanceof UsageError ? 2 : 1);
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
