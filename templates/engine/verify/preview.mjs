#!/usr/bin/env node
// preview: keeps a local run of the app on the feature branch up to date on a developer's
// machine, so people see the engine's changes as they land and can steer it early.
// Copied into a product repo at .engine/verify/ by skills/verify-harness, beside verify-app.mjs.
//
//   node .engine/verify/preview.mjs --branch <feature branch>      follow the feature branch
//   node .engine/verify/preview.mjs --ticket <ID>                  follow one ticket's branch before it merges
//   node .engine/verify/preview.mjs --clean                        stop runs, remove its checkouts
//
// Options: --port 4400 (the one address to open), --poll 60 (seconds between checks),
// --remote origin, --linear <https://linear.app/your-workspace> (links tickets), --no-notice.
//
// It never touches your working copy: it builds in two hidden checkouts under the repo's git
// folder and starts each through verify-app (same isolated ports and synthetic seed data). A new
// version is built beside the running one and swapped in only once it is healthy, so the page
// never goes blank and a broken build leaves the last good one running. It listens on
// 127.0.0.1 only. http://localhost:<port>/__preview lists every version it has run.
import { spawn } from "node:child_process";
import { createServer, request as httpRequest } from "node:http";
import net from "node:net";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const TICKET_ID = /\b[A-Z][A-Z0-9]{1,9}-\d+\b/g;
const SLOTS = ["a", "b"];
const LOCAL_HOSTS = new Set(["localhost", "127.0.0.1", "[::1]", "::1"]);
const MAX_ENTRIES = 50;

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

// Runs a command without blocking the proxy; resolves with its exit code and output.
function run(cmd, args, opts = {}) {
  return new Promise((resolve) => {
    const child = spawn(cmd, args, { ...opts, stdio: ["ignore", "pipe", "pipe"], windowsHide: true });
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
function childEnv() {
  const env = { ...process.env };
  for (const key of ["VERIFY_APP_CONFIG", "VERIFY_APP_RUN", "VERIFY_APP_SESSION"]) delete env[key];
  return env;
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
    this.port = Number(flags.port || 4400);
    this.pollMs = 1000 * Math.max(1, Number(flags.poll || 60));
    this.notice = !flags["no-notice"];
    this.linear = typeof flags.linear === "string" ? flags.linear : null;
    this.branch = typeof flags.branch === "string" ? flags.branch : null;
    this.ticket = typeof flags.ticket === "string" ? flags.ticket.toUpperCase() : null;
    if (!Number.isInteger(this.port) || this.port < 1 || this.port > 65535) throw new UsageError("--port must be a port number");
    this.active = null;     // { slot, sha, url }
    this.building = null;   // { slot, sha }
    this.lastSeen = null;   // the last sha a build was tried for, live or failed
    this.entries = [];      // newest first
    this.waiting = null;    // why there is nothing to show yet
    this.stopping = false;
  }

  async init() {
    this.root = await git(process.cwd(), "rev-parse", "--show-toplevel");
    this.common = path.resolve(this.root, await git(this.root, "rev-parse", "--git-common-dir"));
    this.home = path.join(this.common, "engine-preview");
    const url = await git(this.root, "remote", "get-url", this.remote).catch(() => "");
    this.links = { github: githubBase(url), linear: this.linear };
  }

  slotPath(slot) { return path.join(this.home, slot); }

  async verifyApp(slot, ...args) {
    const dir = this.slotPath(slot);
    const cli = path.join(dir, ".engine", "verify", "verify-app.mjs");
    if (!fs.existsSync(cli)) return { code: 3, json: { ok: false, error: "no verify harness in this version" } };
    const res = await run(process.execPath, [cli, ...args, "--run", `preview-${slot}`], { cwd: dir, env: childEnv() });
    return { code: res.code, json: lastJson(res.stdout), stderr: res.stderr };
  }

  async stopSlot(slot) {
    if (fs.existsSync(this.slotPath(slot))) await this.verifyApp(slot, "down");
  }

  // Which remote branch to follow: the feature branch, or the one branch that names the ticket.
  async resolveRef() {
    if (this.branch) return this.branch;
    if (!this.ticket) throw new UsageError("pass --branch <feature branch> or --ticket <ID>");
    const heads = (await git(this.root, "ls-remote", "--heads", this.remote)).split("\n").filter(Boolean)
      .map((l) => l.split("\t")[1].replace(/^refs\/heads\//, ""));
    // The id as a whole word: feature/notes--DEMO-7 and claude/demo-7-approve match DEMO-7, DEMO-70 does not.
    const id = this.ticket.replace(/[^A-Z0-9-]/g, "");
    const named = new RegExp(`(^|[^a-z0-9])${id}($|[^0-9])`, "i");
    const hits = heads.filter((h) => named.test(h));
    if (hits.length === 1) return hits[0];
    if (hits.length === 0) { this.waiting = `No branch for ${this.ticket} yet. It appears once its builder pushes.`; return null; }
    throw new UsageError(`more than one branch names ${this.ticket}: ${hits.join(", ")}; pass --branch`);
  }

  async fetchTip() {
    const ref = await this.resolveRef();
    if (!ref) return null;
    this.ref = ref;
    await git(this.root, "fetch", "--quiet", "--no-tags", this.remote, `+refs/heads/${ref}:refs/engine-preview/tip`);
    return git(this.root, "rev-parse", "refs/engine-preview/tip");
  }

  async checkout(slot, sha) {
    const dir = this.slotPath(slot);
    if (!fs.existsSync(path.join(dir, ".git"))) {
      fs.mkdirSync(this.home, { recursive: true });
      await git(this.root, "worktree", "add", "--force", "--detach", dir, sha);
    } else {
      await git(dir, "checkout", "--quiet", "--force", "--detach", sha);
      await git(dir, "clean", "-fdq");   // keeps ignored folders (dependencies, build output) for a faster build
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
    const line = entry.status === "live" ? `Live at ${entry.sha.slice(0, 7)}: ${what}` : `Build of ${entry.sha.slice(0, 7)} failed (${entry.error}); still showing ${this.active ? this.active.sha.slice(0, 7) : "nothing"}. Log: ${entry.log || "none"}`;
    process.stdout.write(`[preview] ${new Date().toLocaleTimeString()} ${line}\n`);
  }

  async build(sha) {
    const slot = this.active?.slot === "a" ? "b" : "a";
    this.building = { slot, sha };
    const commits = await this.commitsSince(this.lastSeen, sha);
    this.lastSeen = sha;
    const entry = { sha, at: new Date().toISOString(), commits, status: "failed", error: null, log: null };
    try {
      await this.stopSlot(slot);
      await this.checkout(slot, sha);
      const dir = this.slotPath(slot);
      const configFile = path.join(dir, ".engine", "verify", "verify.config.json");
      if (!fs.existsSync(configFile)) {
        entry.error = "this version has no verify harness yet (it arrives with the harness ticket)";
        return;
      }
      const install = JSON.parse(fs.readFileSync(configFile, "utf8")).install;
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
      if (this.stopping) { await this.stopSlot(slot); return; }
      const previous = this.active;
      entry.status = "live";
      this.record(entry);   // before the swap, so the state never shows a live version without its changes
      this.active = { slot, sha, url: up.json.url };
      this.waiting = null;
      if (previous) await this.stopSlot(previous.slot);
    } catch (err) {
      entry.error = String(err.message).split("\n")[0];
    } finally {
      this.building = null;
      if (entry.status !== "live") this.record(entry);
    }
  }

  async tick() {
    if (this.building || this.stopping) return;
    try {
      const sha = await this.fetchTip();
      if (sha && sha !== this.lastSeen) await this.build(sha);
    } catch (err) {
      if (err instanceof UsageError) throw err;
      process.stdout.write(`[preview] check failed: ${String(err.message).split("\n")[0]}; trying again in ${this.pollMs / 1000}s\n`);
    }
  }

  state() {
    const current = this.entries.find((e) => e.status === "live" && e.sha === this.active?.sha) || null;
    return {
      following: this.ref || this.branch || this.ticket,
      live: this.active ? { sha: this.active.sha, since: current?.at || null, commits: current?.commits || [] } : null,
      building: this.building ? { sha: this.building.sha } : null,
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
  setInterval(check, 10000);
})();`;
  }

  hostAllowed(req) {
    const host = (req.headers.host || "").toLowerCase().replace(/:\d+$/, "");
    return LOCAL_HOSTS.has(host);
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
      const upstream = net.connect(Number(target.port || 80), target.hostname, () => {
        const lines = [`${req.method} ${req.url} HTTP/1.1`];
        for (let i = 0; i < req.rawHeaders.length; i += 2) {
          const name = req.rawHeaders[i];
          lines.push(`${name}: ${name.toLowerCase() === "host" ? target.host : req.rawHeaders[i + 1]}`);
        }
        upstream.write(lines.join("\r\n") + "\r\n\r\n");
        if (head?.length) upstream.write(head);
        upstream.pipe(socket);
        socket.pipe(upstream);
      });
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
    const upstream = httpRequest({ hostname: target.hostname, port: target.port, method: req.method, path: req.url, headers }, (up) => {
      const out = { ...up.headers };
      if (typeof out.location === "string" && out.location.startsWith(origin)) out.location = out.location.slice(origin.length) || "/";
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
    for (const slot of SLOTS) await this.stopSlot(slot);   // a previous preview that was killed
    await this.serve();
    process.stdout.write(`[preview] open http://localhost:${this.port}  (what changed: http://localhost:${this.port}/__preview)\n`);
    const loop = async () => {
      try { await this.tick(); } catch (err) { await this.shutdown(err); return; }
      if (!this.stopping) this.timer = setTimeout(loop, this.pollMs);
    };
    await loop();
  }

  async shutdown(err) {
    if (this.stopping) return;
    this.stopping = true;
    clearTimeout(this.timer);
    this.server?.close();
    while (this.building) await new Promise((r) => setTimeout(r, 200));
    for (const slot of SLOTS) await this.stopSlot(slot);
    if (err) {
      process.stderr.write(`[preview] ${err.message}\n`);
      process.exit(err instanceof UsageError ? 2 : 1);
    }
    process.stdout.write("[preview] stopped\n");
    process.exit(0);
  }

  async clean() {
    await this.init();
    for (const slot of SLOTS) {
      await this.stopSlot(slot);
      if (fs.existsSync(this.slotPath(slot))) await git(this.root, "worktree", "remove", "--force", this.slotPath(slot));
    }
    await git(this.root, "update-ref", "-d", "refs/engine-preview/tip").catch(() => "");
    fs.rmSync(this.home, { recursive: true, force: true });
    process.stdout.write("[preview] removed its checkouts\n");
  }
}

async function main() {
  let preview;
  try {
    const flags = parseArgs(process.argv.slice(2));
    preview = new Preview(flags);
    if (flags.clean) return await preview.clean();
    for (const sig of ["SIGINT", "SIGTERM"]) process.on(sig, () => preview.shutdown());
    await preview.start();
  } catch (err) {
    if (preview && !preview.stopping && preview.server) return preview.shutdown(err);
    process.stderr.write(`[preview] ${err.message}\n`);
    process.exit(err instanceof UsageError ? 2 : 1);
  }
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) main();
