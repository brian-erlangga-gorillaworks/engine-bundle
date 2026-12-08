#!/usr/bin/env node
// ui-check: the automatic part of the engine's UI gate. Opens each page at each width in
// headless Chromium and reports what a person would hit: accessibility failures (axe-core,
// WCAG 2.2 A and AA), a page that scrolls sideways, controls the keyboard cannot reach or
// that show no focus, and (optional) the generic look a design detector flags. Takes the
// screenshots too, so the check and the picture come from the same render.
//
// The designer runs it on prototypes from the engine checkout
// (templates/engine/verify/ui-check.mjs); builders, verifiers and QA run the copy in the
// product repo's .engine/verify/ on the running app. Proof, not judgement: what it cannot
// see (wording, layout choices, the task) stays with the critique in skills/design-step.
//
//   ui-check <target ...> [options]
//     target                  a local .html file or an http(s) URL; add ?lang=..&state=..
//                             to reach one language and one state of a prototype
//     --widths 1440,390       viewport widths in CSS px (default: 1440,390)
//     --shots DIR             write a full-page PNG per target and width into DIR
//     --detector impeccable   also run the impeccable detector (Apache-2.0) once per target;
//                             off by default. Findings are amber, never red.
//     --detector-version V    pin the detector version (default 4.13.2)
//     --ignore a,b            rule ids to leave out (axe ids or detector ids), each a
//                             decision recorded in the design note or .engine/RULES.md
//     --max-tabs N            stop the keyboard walk after N presses (default 150)
//
// Prints one JSON object per target and width, then a summary line. Exit 0 when no red,
// 1 when any red, 2 on bad input, 3 when it cannot run (Playwright or axe-core missing,
// browser will not start). Needs Playwright and axe-core (MPL 2.0) installed where it runs:
// `npm i -D @playwright/test axe-core`. Never point it at production or real data.
import { createRequire } from "node:module";
import { spawnSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { pathToFileURL } from "node:url";

const DEFAULT_WIDTHS = [1440, 390];
const DEFAULT_DETECTOR_VERSION = "4.13.2";
const AXE_TAGS = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"];
const RED_IMPACTS = new Set(["critical", "serious"]);
const VIEW_HEIGHT = 900;

class UsageError extends Error {}
class CannotRun extends Error {}

function parseArgs(argv) {
  const targets = [];
  const flags = {};
  for (let i = 0; i < argv.length; i++) {
    const arg = argv[i];
    if (arg === "-h" || arg === "--help") { flags.help = true; continue; }
    if (arg.startsWith("--")) {
      const key = arg.slice(2);
      const next = argv[i + 1];
      if (next === undefined || next.startsWith("--")) throw new UsageError(`--${key} needs a value`);
      if (key === "ignore" && (/\.html?([?#]|$)/i.test(next) || /^https?:\/\//i.test(next))) {
        throw new UsageError(`--ignore ${next}: that looks like a target; leave --ignore out when there is nothing to ignore`);
      }
      flags[key] = next;
      i++;
    } else targets.push(arg);
  }
  return { targets, flags };
}

function parseOptions({ targets, flags }) {
  const known = new Set(["help", "widths", "shots", "detector", "detector-version", "ignore", "max-tabs"]);
  for (const key of Object.keys(flags)) if (!known.has(key)) throw new UsageError(`unknown option --${key}`);
  if (flags.help) return { help: true };
  if (targets.length === 0) throw new UsageError("give at least one target: a .html file or an http(s) URL");

  const widths = flags.widths ? flags.widths.split(",").map((w) => Number(w.trim())) : DEFAULT_WIDTHS;
  for (const w of widths) {
    if (!Number.isInteger(w) || w < 200 || w > 4000) throw new UsageError(`bad width: ${w} (whole CSS px, 200 to 4000)`);
  }
  const detector = flags.detector ?? "off";
  if (!["off", "impeccable"].includes(detector)) throw new UsageError("--detector is impeccable or off");
  const detectorVersion = flags["detector-version"] ?? DEFAULT_DETECTOR_VERSION;
  if (!/^\d+\.\d+\.\d+$/.test(detectorVersion)) throw new UsageError("--detector-version must be an exact version such as 4.13.2");
  const maxTabs = flags["max-tabs"] ? Number(flags["max-tabs"]) : 150;
  if (!Number.isInteger(maxTabs) || maxTabs < 1) throw new UsageError("--max-tabs must be a whole number above 0");
  const ignore = new Set((flags.ignore ?? "").split(",").map((s) => s.trim()).filter(Boolean));

  return {
    targets: targets.map(resolveTarget),
    widths,
    shots: flags.shots ? path.resolve(flags.shots) : null,
    detector,
    detectorVersion,
    ignore,
    maxTabs,
  };
}

function resolveTarget(raw) {
  if (/^https?:\/\//i.test(raw)) return { label: raw, url: raw, detectorTarget: raw, name: raw };
  // A local file may carry ?query and #hash to pick a language and a state.
  const cut = raw.search(/[?#]/);
  const file = cut === -1 ? raw : raw.slice(0, cut);
  const suffix = cut === -1 ? "" : raw.slice(cut);
  const abs = path.resolve(file);
  if (!fs.existsSync(abs) || !fs.statSync(abs).isFile()) throw new UsageError(`no such file: ${file}`);
  return { label: raw, url: pathToFileURL(abs).href + suffix, detectorTarget: abs, name: path.basename(abs) + suffix };
}

function loadDeps() {
  const req = createRequire(path.join(process.cwd(), "noop.js"));
  let playwright = null;
  for (const name of ["playwright", "@playwright/test"]) {
    try { playwright = req(name); break; } catch { /* try the next one */ }
  }
  if (!playwright) throw new CannotRun("playwright is not installed: npm i -D @playwright/test");
  let axeSource;
  try { axeSource = fs.readFileSync(req.resolve("axe-core/axe.min.js"), "utf8"); }
  catch { throw new CannotRun("axe-core is not installed: npm i -D axe-core"); }
  return { playwright, axeSource };
}

function slug(text) {
  return text.replace(/^[a-z]+:\/\//i, "").replace(/[^A-Za-z0-9._-]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 120) || "page";
}

async function runAxe(page, axeSource, ignore) {
  await page.addScriptTag({ content: axeSource });
  const result = await page.evaluate(async (tags) => {
    // eslint-disable-next-line no-undef
    const r = await axe.run(document, { runOnly: { type: "tag", values: tags }, resultTypes: ["violations"] });
    return r.violations.map((v) => ({
      id: v.id,
      impact: v.impact,
      help: v.help,
      count: v.nodes.length,
      where: v.nodes.slice(0, 3).map((n) => n.target.join(" ")),
    }));
  }, AXE_TAGS);
  const red = [];
  const amber = [];
  for (const v of result) {
    if (ignore.has(v.id)) continue;
    const finding = { check: "axe", rule: v.id, impact: v.impact, what: v.help, count: v.count, where: v.where };
    (RED_IMPACTS.has(v.impact) ? red : amber).push(finding);
  }
  return { red, amber };
}

async function checkReflow(page, width) {
  const { scrollWidth, clientWidth } = await page.evaluate(() => ({
    scrollWidth: document.documentElement.scrollWidth,
    clientWidth: document.documentElement.clientWidth,
  }));
  if (scrollWidth > clientWidth + 1) {
    return [{ check: "reflow", rule: "no-sideways-scroll", what: `the page scrolls sideways at ${width}px: content is ${scrollWidth}px wide in a ${clientWidth}px window. Wide tables scroll inside their own box, never the page.` }];
  }
  return [];
}

// Walks the page with Tab. Each stop must change how the element (or its parent, for
// :focus-within styles) looks; each visible control must be reached. The walk ends when
// focus comes back to an element it has already met or leaves the page.
async function checkKeyboard(page, maxTabs) {
  await page.evaluate(() => {
    let n = 0;
    const visible = (el) => {
      const s = getComputedStyle(el);
      const r = el.getBoundingClientRect();
      return s.visibility !== "hidden" && s.display !== "none" && r.width > 0 && r.height > 0;
    };
    const sel = "a[href], button, input:not([type=hidden]), select, textarea, summary, [tabindex], [contenteditable=''], [contenteditable=true]";
    // An open modal dialog makes everything outside it inert without an inert attribute.
    const modal = document.querySelector("dialog:modal");
    const forms = new Map();
    for (const el of document.querySelectorAll(sel)) {
      const ti = el.getAttribute("tabindex");
      if (el.matches(":disabled") || (ti !== null && Number(ti) < 0) || el.closest("[inert]") || el.closest("[aria-hidden=true]") || !visible(el)) continue;
      if (modal && !modal.contains(el)) continue;
      el.setAttribute("data-ui-check-id", String(n++));
      // Tab stops on one radio per group; the arrow keys move inside it.
      if (el.matches("input[type=radio][name]")) {
        const form = el.form || document;
        if (!forms.has(form)) forms.set(form, forms.size);
        el.setAttribute("data-ui-check-group", `${forms.get(form)}:${el.name}`);
      }
    }
    // Start the walk at the top of the page, or of the open modal: a focusable marker that is
    // not in the Tab order, so the first Tab lands on the first control.
    const start = document.createElement("span");
    start.setAttribute("tabindex", "-1");
    start.setAttribute("data-ui-check-start", "");
    start.style.cssText = "position:absolute;width:0;height:0;overflow:hidden;outline:none";
    const root = modal || document.body;
    root.insertBefore(start, root.firstChild);
    start.focus({ preventScroll: true });
  });

  const look = (el) => {
    const pick = (node) => {
      if (!node) return "";
      const s = (node.ownerDocument.defaultView || window).getComputedStyle(node);
      return [s.outlineStyle, s.outlineWidth, s.outlineColor, s.boxShadow, s.borderColor, s.backgroundColor, s.color, s.textDecorationLine].join("|");
    };
    return pick(el) + "||" + pick(el.parentElement);
  };

  const red = [];
  const amber = [];
  const reached = new Set();
  const seen = new Set();
  const reachedGroups = new Set();
  const opaqueSeen = new Set();
  let presses = 0;
  let stoppedEarly = false;
  for (; presses < maxTabs; presses++) {
    await page.keyboard.press("Tab");
    const stop = await page.evaluate((lookSrc) => {
      // Follow focus into open shadow roots and same-origin frames.
      let el = document.activeElement;
      for (;;) {
        if (el && el.shadowRoot && el.shadowRoot.activeElement) { el = el.shadowRoot.activeElement; continue; }
        if (el && (el.tagName === "IFRAME" || el.tagName === "FRAME")) {
          let inner = null;
          try { inner = el.contentDocument; } catch { inner = null; }
          if (!inner) return { opaque: true, tag: el.tagName.toLowerCase(), name: el.getAttribute("title") || el.getAttribute("src") || "" };
          const next = inner.activeElement;
          if (next && next !== inner.body && next !== inner.documentElement) { el = next; continue; }
        }
        break;
      }
      if (!el || el === document.body || el === document.documentElement) return null;
      // eslint-disable-next-line no-new-func
      const lookFn = new Function("el", `return (${lookSrc})(el)`);
      const focused = lookFn(el);
      el.blur();
      const blurred = lookFn(el);
      el.focus({ preventScroll: true });
      const id = el.getAttribute("data-ui-check-id");
      const group = el.getAttribute("data-ui-check-group");
      // Every stop gets its own walk key, so two controls with the same name never look like a loop.
      if (!el.hasAttribute("data-ui-check-walk")) {
        window.__uiCheckWalk = (window.__uiCheckWalk || 0) + 1;
        el.setAttribute("data-ui-check-walk", String(window.__uiCheckWalk));
      }
      const name = (el.getAttribute("aria-label") || el.textContent || el.getAttribute("name") || el.tagName).trim().replace(/\s+/g, " ").slice(0, 60);
      return { key: el.getAttribute("data-ui-check-walk"), id, group, name, tag: el.tagName.toLowerCase(), changes: focused !== blurred };
    }, look.toString());
    // Focus left the page (past the last control), or the page has nothing to focus.
    if (!stop) { if (seen.size > 0 || presses >= 2) break; continue; }
    if (stop.opaque) {
      // A cross-origin frame: focus is inside it and cannot be followed. Keep pressing Tab.
      const key = `opaque:${stop.name}`;
      if (!opaqueSeen.has(key)) {
        opaqueSeen.add(key);
        amber.push({ check: "keyboard", rule: "frame-not-walked", what: `could not walk inside ${stop.tag} "${stop.name}" (another origin); check its keyboard path by hand` });
      }
      continue;
    }
    if (seen.has(stop.key)) break;
    seen.add(stop.key);
    if (stop.id !== null) reached.add(stop.id);
    if (stop.group) reachedGroups.add(stop.group);
    if (!stop.changes) {
      red.push({ check: "focus", rule: "focus-visible", what: `no visible focus on ${stop.tag} "${stop.name}": nothing about it or its container changes when it takes focus (WCAG 2.4.7)` });
    }
  }
  if (presses >= maxTabs) stoppedEarly = true;

  const missed = await page.evaluate(([ids, groups]) => {
    const out = [];
    for (const el of document.querySelectorAll("[data-ui-check-id]")) {
      const group = el.getAttribute("data-ui-check-group");
      if (group && groups.includes(group)) continue;
      if (!ids.includes(el.getAttribute("data-ui-check-id"))) {
        out.push(`${el.tagName.toLowerCase()} "${(el.getAttribute("aria-label") || el.textContent || el.getAttribute("name") || "").trim().replace(/\s+/g, " ").slice(0, 60)}"`);
      }
    }
    return out;
  }, [[...reached], [...reachedGroups]]);
  if (stoppedEarly) {
    amber.push({ check: "keyboard", rule: "walk-stopped", what: `stopped after ${maxTabs} Tab presses; raise --max-tabs to walk the whole page` });
  } else if (missed.length) {
    red.push({ check: "keyboard", rule: "not-reachable", what: `${missed.length} visible control(s) the Tab key never reaches (WCAG 2.1.1)`, where: missed.slice(0, 5) });
  }
  return { red, amber };
}

function runDetector(target, version, ignore) {
  const res = spawnSync("npx", ["--yes", `impeccable@${version}`, "detect", "--json", target.detectorTarget], {
    encoding: "utf8",
    timeout: 170000,
    env: { ...process.env, DO_NOT_TRACK: "1", IMPECCABLE_TELEMETRY: "off" },
  });
  // Exit 0 = clean, 2 = findings, anything else = the scan did not run.
  if (res.status !== 0 && res.status !== 2) {
    return [{ check: "detector", rule: "did-not-run", what: `impeccable@${version} did not run (exit ${res.status ?? "timeout"}); no detector result for this target` }];
  }
  let findings = [];
  try { findings = JSON.parse(res.stdout || "[]"); } catch {
    return [{ check: "detector", rule: "did-not-run", what: "impeccable output was not JSON; no detector result for this target" }];
  }
  return findings
    .filter((f) => !ignore.has(f.antipattern))
    .map((f) => ({ check: "detector", rule: f.antipattern, what: `${f.name}: ${f.snippet ?? f.description}`, kind: f.category }));
}

async function main() {
  let opts;
  try { opts = parseOptions(parseArgs(process.argv.slice(2))); }
  catch (e) {
    if (e instanceof UsageError) { console.log(JSON.stringify({ ok: false, error: e.message })); process.exit(2); }
    throw e;
  }
  if (opts.help) {
    const src = fs.readFileSync(new URL(import.meta.url), "utf8").split("\n");
    console.log(src.slice(1, 28).map((l) => l.replace(/^\/\/ ?/, "")).join("\n"));
    process.exit(0);
  }

  let deps;
  try { deps = loadDeps(); }
  catch (e) { console.log(JSON.stringify({ ok: false, error: e.message })); process.exit(3); }

  if (opts.shots) fs.mkdirSync(opts.shots, { recursive: true });
  let browser;
  try { browser = await deps.playwright.chromium.launch(); }
  catch (e) {
    console.log(JSON.stringify({ ok: false, error: `browser did not start: ${e.message.split("\n")[0]}; run npx playwright install chromium` }));
    process.exit(3);
  }

  let redTotal = 0;
  let amberTotal = 0;
  // Two targets with the same file name (two index.html files) get -2, -3 so no picture is lost.
  const shotNames = new Map();
  for (const target of opts.targets) {
    const base = slug(target.name);
    const count = (shotNames.get(base) ?? 0) + 1;
    shotNames.set(base, count);
    target.shotBase = count === 1 ? base : `${base}-${count}`;
  }
  try {
    for (const target of opts.targets) {
      const detectorFindings = opts.detector === "impeccable" ? runDetector(target, opts.detectorVersion, opts.ignore) : [];
      for (const width of opts.widths) {
        const context = await browser.newContext({ viewport: { width, height: VIEW_HEIGHT }, reducedMotion: "reduce" });
        const page = await context.newPage();
        const row = { target: target.label, width, red: [], amber: [] };
        try {
          const response = await page.goto(target.url, { waitUntil: "load", timeout: 30000 });
          if (response && !response.ok()) throw new Error(`HTTP ${response.status()}`);
          await page.waitForLoadState("networkidle", { timeout: 5000 }).catch(() => {});
          if (opts.shots) {
            row.shot = path.join(opts.shots, `${target.shotBase}-${width}.png`);
            await page.screenshot({ path: row.shot, fullPage: true });
          }
          const axe = await runAxe(page, deps.axeSource, opts.ignore);
          row.red.push(...axe.red);
          row.amber.push(...axe.amber);
          if (!opts.ignore.has("no-sideways-scroll")) row.red.push(...await checkReflow(page, width));
          const kb = await checkKeyboard(page, opts.maxTabs);
          row.red.push(...kb.red.filter((f) => !opts.ignore.has(f.rule)));
          row.amber.push(...kb.amber);
          // The detector reads the page once, not per width: report it on the first width only.
          if (width === opts.widths[0]) row.amber.push(...detectorFindings);
        } catch (e) {
          row.red.push({ check: "load", rule: "page-did-not-load", what: `could not open ${target.label}: ${e.message.split("\n")[0]}` });
        } finally {
          await context.close();
        }
        redTotal += row.red.length;
        amberTotal += row.amber.length;
        console.log(JSON.stringify(row));
      }
    }
  } finally {
    await browser.close();
  }
  console.log(JSON.stringify({ ok: redTotal === 0, red: redTotal, amber: amberTotal, targets: opts.targets.length, widths: opts.widths }));
  process.exit(redTotal === 0 ? 0 : 1);
}

main().catch((e) => {
  console.log(JSON.stringify({ ok: false, error: e.message }));
  process.exit(3);
});
