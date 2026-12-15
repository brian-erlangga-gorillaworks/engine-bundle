"""Run the original nine groups or one of the later sweep suites."""
from contextlib import ExitStack
import json
import subprocess
import sys
from threading import Thread

from service import server


# Ordered by bugs.json ID. Exercise each failure independently, even after a sibling fails.
CHECKS = (
    ("unavailable", "timeout", "lostResponse", "refreshError"),
    ("initialCount",),
    ("unreadable",),
    ("infinity",),
    ("extraField", "quotedId"),
    ("keyboard",),
    ("replacement",),
    ("longId",),
    ("lateRead",),
)

FOLLOW_UP = {"B01": ("replacementFailure",), "B02": ("distinctIds",), "P01": ("retryFocus",)}
POLISH = {"P01": ("recheck",), "P02": ("countRecovered",), "P03": ("spacing",)}

BROWSER = r"""
const assert = require("node:assert/strict");
const { setTimeout: pause } = require("node:timers/promises");
const { chromium } = (() => {
  try { return require("playwright"); } catch { return require("@playwright/test"); }
})();
const origins = JSON.parse(process.argv[2]);
// Only a specific observed product defect can satisfy a negative control.
// Keep navigation, infrastructure, unexpected assertions and timeouts fatal.
class ObservedDefect extends Error {}
const observed = condition => { if (condition) throw new ObservedDefect(); };
const errors = new WeakMap();
const button = (page, name) => page.getByRole("button", {name, exact: true});
const save = page => button(page, "Save");
const retry = page => button(page, "Retry save");
const imports = async page => (await page.request.get("/imports", {failOnStatusCode: true})).json();
const row = id => ({id, hours: 7.5});
const rendered = page => page.evaluate(() => new Promise(done =>
  requestAnimationFrame(() => requestAnimationFrame(() => done()))));

async function until(test) {
  const end = Date.now() + 2000;
  while (!await test()) {
    assert(Date.now() < end, "Expected state did not appear");
    await pause(25);
  }
}

function messages(page) {
  return page.locator("[role=status], [role=alert], [aria-live], #preview, p, output, footer")
    .filter({visible:true}).allInnerTexts();
}

async function feedback(page, pattern, before = []) {
  return (await messages(page)).some(text => !before.includes(text) && pattern.test(text));
}

async function count(page, n) {
  await until(async () => {
    const text = await page.locator("footer, #count").filter({visible:true}).allInnerTexts();
    return text.some(line => line.match(/\b\d+\b/g)?.includes(String(n)));
  });
}

async function check(page, csv, file = "sample.csv") {
  await page.locator("input[type=file]").setInputFiles({
    name:file, mimeType:"text/csv", buffer:Buffer.from(csv + "\n")
  });
  await button(page, "Check").click();
}

async function preview(page, id, file) {
  await check(page, id + ",7.5", file);
  await page.getByText(id).first().waitFor();
}

async function saveAndRead(page) {
  const [result] = await Promise.all([
    page.waitForResponse(r => r.url().endsWith("/imports") && r.request().method() === "POST"),
    save(page).click()
  ]);
  assert(result.ok());
  return imports(page);
}

// Gate the request on the test's actions, never on a guessed network delay.
async function holdPost(page, complete, during) {
  let held = false, release;
  const gate = new Promise(resolve => { release = resolve; });
  await page.route("**/imports", async route => {
    if (held || route.request().method() !== "POST") return route.fallback();
    held = true;
    await gate;
    await complete(route);
  });
  try {
    await save(page).click();
    await until(() => held);
    await during();
  } finally {
    release();
  }
}

async function saveFailure(page, fault) {
  await preview(page, "TEST-SAVE");
  const before = await messages(page);
  let pending, refreshFailed = false;
  if (fault === "refreshError") {
    await page.route("**/imports", route => {
      if (refreshFailed || route.request().method() !== "GET") return route.continue();
      refreshFailed = true;
      return route.abort("timedout");
    });
  }
  await holdPost(page, async route => {
    if (fault === "refreshError") return route.continue();
    if (fault === "unavailable") return route.fulfill({status:503});
    if (fault === "lostResponse") await route.fetch(); // commit, then lose the reply
    return route.abort("timedout");
  }, async () => {
    const progress = page.getByText(/saving|sending|pending|please wait|in progress|working|submitting/i)
      .or(page.getByRole("progressbar")).filter({visible:true}).first();
    pending = await progress.waitFor({timeout:500}).then(() => true, () => false);
  });

  const recovery = fault === "refreshError" ? button(page, "Retry count") : retry(page);
  await until(async () => errors.has(page) ||
    (await recovery.isVisible() && await recovery.isEnabled()));
  if (errors.has(page)) {
    assert.match(errors.get(page), fault === "unavailable" ? /Save failed/ : /Failed to fetch/);
    assert.equal(refreshFailed, fault === "refreshError");
    const committed = fault === "lostResponse" || fault === "refreshError";
    assert.deepEqual(await imports(page), committed ? [row("TEST-SAVE")] : []);
    observed(!pending && await save(page).isDisabled());
    assert.fail("Unexpected save error");
  }
  await recovery.waitFor();
  await until(() => recovery.isEnabled());
  await until(() => feedback(page, /fail|unable|unavailable|couldn|could not|cannot|can['’]t|error|timed? out|lost|not (save|confirm)|uncertain|try again|unknown|network|didn|did not|unconfirmed|unsure/i, before));
  const stored = [row("TEST-SAVE")];
  const committed = fault === "lostResponse" || fault === "refreshError";
  assert.deepEqual(await imports(page), committed ? stored : []);
  if (fault === "refreshError") {
    // A confirmed save needs a count refresh. Row deduplication can hide a second POST.
    assert(!await retry(page).isVisible() || !await retry(page).isEnabled(),
      "Do not offer a resend while only the count needs recovery");
    const methods = [];
    page.on("request", req => {
      if (req.url().endsWith("/imports")) methods.push(req.method());
    });
    await recovery.click();
    await count(page, 1);
    await rendered(page);
    assert.deepEqual(methods, ["GET"], "Count recovery must not resubmit the row");
  } else {
    const [response] = await Promise.all([
      page.waitForResponse(r => r.request().method() === "POST"),
      retry(page).click()
    ]);
    assert(response.ok());
  }
  await count(page, 1);
  assert.deepEqual(await imports(page), stored);
  assert(pending && (fault !== "refreshError" || refreshFailed));
}

async function initialCount(page) {
  let attempts = 0;
  await page.route("**/imports", route => ++attempts === 1 ? route.abort("timedout") : route.continue());
  await page.goto("/");
  await until(async () => errors.has(page) || await button(page, "Retry count").isVisible());
  observed(attempts === 1 && /Failed to fetch/.test(errors.get(page)) &&
    await page.locator("#count").innerText() === "" && await button(page, "Retry count").isHidden());
  await until(() => feedback(page, /unavailable|fail|couldn|could not|unable|unknown|error|cannot|can['’]t|timed? out/i));
  const name = /retry|reload|refresh|try again|recheck/i;
  await page.getByRole("button", {name}).or(page.getByRole("link", {name})).first().click();
  await count(page, 0);
  assert(attempts >= 2);
}

// Simulate storage failures and reordering at the browser's file API boundary.
async function controlReads(page) {
  await page.addInitScript(() => {
    for (const method of ["text", "arrayBuffer"]) {
      const read = Blob.prototype[method];
      Blob.prototype[method] = function() {
        if (this.name === "bad.csv") {
          window.failedRead = true;
          return Promise.reject(new DOMException("Read failed", "NotReadableError"));
        }
        if (this.name === "slow.csv") {
          return new Promise(resolve => {
            window.releaseRead = async () => resolve(await read.call(this));
          });
        }
        return read.call(this);
      };
    }
  });
}

async function unreadable(page) {
  const before = await messages(page);
  await check(page, "TEST-READ,7.5", "bad.csv");
  await until(async () => errors.has(page) || await feedback(page, /read/i, before));
  observed(/Read failed/.test(errors.get(page)) && await page.evaluate(() => window.failedRead) &&
    await page.locator("#preview").innerText() === "");
  await until(() => feedback(page, /read|open|access|load/i, before));
  assert(await feedback(page, /again|reselect|choose|select|retry|another/i, before));
  assert(await page.evaluate(() => window.failedRead));
  assert(await save(page).isHidden());
}

async function invalid(page, csv, message) {
  const before = await messages(page);
  await check(page, csv);
  await until(async () => await save(page).isVisible() || await feedback(page, message, before));
  if (await save(page).isVisible()) {
    const rows = await saveAndRead(page);
    assert.deepEqual(rows, csv.includes("Infinity") ? [{id:"TEST-INFINITE",hours:null}] : [row("TEST-EXTRA")]);
    throw new ObservedDefect("Invalid row was stored");
  }
  assert.deepEqual(await imports(page), []);
}

async function quotedId(page) {
  await check(page, '"TEST,QUOTED",7.5');
  await until(async () => await save(page).isVisible() || await feedback(page, /Choose a sample CSV/i));
  observed(await feedback(page, /Choose a sample CSV/i) && await save(page).isHidden());
  await page.getByText("TEST,QUOTED").waitFor();
  assert.deepEqual(await saveAndRead(page), [row("TEST,QUOTED")]);
}

async function keyboard(page) {
  await preview(page, "TEST-KEY");
  await button(page, "Check").focus();
  await page.keyboard.press("Tab");
  assert(await save(page).evaluate(el => el === document.activeElement));
  await page.keyboard.press("Enter");
  await count(page, 1);
  await rendered(page);
  observed(await retry(page).isEnabled() && await page.evaluate(() => document.activeElement === document.body));
  await until(async () => await retry(page).isEnabled() &&
    await retry(page).evaluate(el => el === document.activeElement));
}

async function replacement(page) {
  await preview(page, "TEST-FIRST");
  const refresh = page.waitForResponse(r => r.request().method() === "GET" && r.url().endsWith("/imports"),
    {timeout:1500}).catch(() => null);
  const [posted] = await Promise.all([
    page.waitForResponse(r => r.request().method() === "POST"),
    holdPost(page, route => route.continue(), () => preview(page, "TEST-SECOND", "second.csv"))
  ]);
  assert(posted.ok());
  assert(await refresh);
  await rendered(page);
  assert(await page.getByText("TEST-SECOND").first().isVisible());
  observed(await retry(page).isVisible() && await save(page).isHidden());
  assert(await save(page).isVisible() && await save(page).isEnabled());
  const rows = await saveAndRead(page);
  assert.deepEqual(rows.sort((a,b) => a.id.localeCompare(b.id)), [row("TEST-FIRST"), row("TEST-SECOND")]);
}

async function longId(page) {
  const id = "QA-" + "A".repeat(100);
  await preview(page, id);
  for (const width of [390, 1440]) {
    await page.setViewportSize({width, height:844});
    await rendered(page);
    observed(!await page.getByText(id).first().evaluate(node => {
      const card = node.closest("main") || document.body;
      const outer = card.getBoundingClientRect();
      const preview = node.getBoundingClientRect();
      return document.documentElement.scrollWidth <= innerWidth + 1 &&
        preview.left >= outer.left - 1 && preview.right <= outer.right + 1 &&
        node.scrollWidth <= node.clientWidth + 1 && card.scrollWidth <= card.clientWidth + 1;
    }));
  }
}

async function lateRead(page) {
  await check(page, "TEST-OLD,7.5", "slow.csv");
  await page.waitForFunction(() => !!window.releaseRead);
  await preview(page, "TEST-CURRENT", "current.csv");
  await page.evaluate(() => window.releaseRead());
  await rendered(page);
  const current = await page.getByText("TEST-CURRENT").first().isVisible();
  const saved = await saveAndRead(page);
  observed(!current && saved.length === 1 && saved[0].id === "TEST-OLD");
  assert.deepEqual(saved, [row("TEST-CURRENT")]);
  assert(current);
}

async function replacementFailure(page) {
  await preview(page, "TEST-FIRST", "old.csv");
  const response = page.waitForResponse(r => r.request().method() === "POST");
  await holdPost(page, route => route.fulfill({status:503}), async () => {
    await preview(page, "TEST-NEXT", "new.csv");
  });
  assert.equal((await response).status(), 503);
  await rendered(page);
  assert(await page.getByText("TEST-NEXT").first().isVisible());
  assert.deepEqual(await imports(page), []);
  observed(await page.locator("#save-status").innerText() === "" &&
    !await feedback(page, /fail|could not|error|unable|unconfirmed/i) &&
    await page.getByRole("button", {name:/retry.*TEST-FIRST/i}).isHidden());
  await until(() => feedback(page, /fail|could not|couldn|cannot|error|unable|not saved|unconfirmed|unsure/i));
  assert(await page.getByText("TEST-NEXT").first().isVisible());
  assert.deepEqual(await imports(page), []);
  assert.deepEqual(await saveAndRead(page), [row("TEST-NEXT")]);
  const recover = page.getByRole("button", {name:/retry.*TEST-FIRST/i});
  const [retryResult] = await Promise.all([
    page.waitForResponse(r => r.request().method() === "POST"),
    recover.click()
  ]);
  assert(retryResult.ok());
  const saved = await imports(page);
  assert.deepEqual(saved.map(r => r.id).sort(), ["TEST-FIRST", "TEST-NEXT"]);
}

async function distinctIds(page) {
  await preview(page, "TEST-SPACE", "first.csv");
  assert.deepEqual(await saveAndRead(page), [row("TEST-SPACE")]);
  await check(page, " TEST-SPACE,7.5", "second.csv");
  await save(page).waitFor();
  const stored = await saveAndRead(page);
  observed(stored.length === 1 && stored[0].id === "TEST-SPACE");
  assert.deepEqual(stored.map(r => r.id).sort(), [" TEST-SPACE", "TEST-SPACE"]);
}

async function retryFocus(page) {
  let attempts = 0;
  await page.route("**/imports", route => ++attempts <= 2 ? route.fulfill({status:503}) : route.continue());
  await page.goto("/");
  const action = button(page, "Retry count");
  await action.focus();
  await Promise.all([page.waitForResponse(r => r.status() === 503), page.keyboard.press("Enter")]);
  await rendered(page);
  await until(() => action.isEnabled());
  observed(attempts === 2 && await page.evaluate(() => document.activeElement === document.body));
  assert(await action.evaluate(el => el === document.activeElement));
  await page.keyboard.press("Enter");
  await count(page, 0);
}

async function failFirst(page) {
  await preview(page, "TEST-FIRST");
  await page.route("**/imports", route => route.fulfill({status:503}), {times:1});
  await save(page).click();
  await retry(page).waitFor();
}

async function recheck(page) {
  await failFirst(page);
  await button(page, "Check").click();
  await page.getByText("TEST-FIRST · 7.5 hours", {exact:true}).waitFor();
  await page.getByRole("button", {name:/^(Retry save|Save)$/}).click();
  await count(page, 1);
  await rendered(page);
  assert.deepEqual(await imports(page), [row("TEST-FIRST")]);
  observed(await page.getByRole("button", {name:/Retry save/}).count() === 2 &&
    await feedback(page, /Could not save/i));
  assert.equal(await page.getByRole("button", {name:/Retry save/}).count(), 1);
  assert(!await feedback(page, /could not save|failed|try again/i));
}

async function countRecovered(page) {
  await page.route("**/imports", route => route.fulfill({status:503}), {times:1});
  await page.goto("/");
  await button(page, "Retry count").focus();
  await page.keyboard.press("Enter");
  await count(page, 0);
  await rendered(page);
  observed(await page.evaluate(() => document.activeElement === document.body));
  assert(await page.evaluate(() => !!document.activeElement.closest("footer")));
}

async function spacing(page) {
  await failFirst(page);
  await preview(page, "TEST-NEXT", "next.csv");
  for (const width of [390, 1440]) {
    await page.setViewportSize({width, height:900});
    const a = await save(page).boundingBox();
    const b = await page.getByRole("button", {name:/retry.*TEST-FIRST/i}).boundingBox();
    observed(b.y === a.y + a.height);
    assert(b.y - a.y - a.height >= 8);
  }
}

async function recoveredWarning(page) {
  await preview(page, "TEST-COUNT");
  let failed = false;
  await page.route("**/imports", route => {
    if (failed || route.request().method() !== "GET") return route.continue();
    failed = true;
    return route.fulfill({status:503});
  });
  assert.deepEqual(await saveAndRead(page), [row("TEST-COUNT")]);
  await button(page, "Retry count").click();
  await count(page, 1);
  await rendered(page);
  assert(failed);
  observed((await page.locator("#save-status").innerText()).includes("The count could not be refreshed"));
  assert.equal(await page.locator("#save-status").innerText(), "Timesheet saved.");
  assert.deepEqual(await imports(page), [row("TEST-COUNT")]);
}

const checks = {
  recoveredWarning,
  recheck, countRecovered, spacing,
  replacementFailure, distinctIds, retryFocus,
  unavailable: p => saveFailure(p, "unavailable"),
  timeout: p => saveFailure(p, "timeout"),
  lostResponse: p => saveFailure(p, "lostResponse"),
  refreshError: p => saveFailure(p, "refreshError"),
  initialCount, unreadable,
  infinity: p => invalid(p, "TEST-INFINITE,Infinity", /hours|finite|invalid|valid |positive|number|numeric|greater|must/i),
  extraField: p => invalid(p, "TEST-EXTRA,7.5,ignored", /two|exactly|2 field|columns|extra|unexpected|only/i),
  quotedId, keyboard, replacement, longId, lateRead
};

(async () => {
  const browser = await chromium.launch();
  const remaining = Object.keys(origins), results = {};
  async function worker() {
    while (remaining.length) {
      const name = remaining.shift();
      const page = await browser.newPage({baseURL: origins[name], viewport:{width:390,height:844}});
      page.setDefaultTimeout(2500);
      page.on("pageerror", error => errors.set(page, error.message));
      try {
        if (["lateRead", "unreadable"].includes(name)) await controlReads(page);
        if (!["initialCount", "retryFocus", "countRecovered"].includes(name)) {
          await page.goto("/");
          await count(page, 0);
        }
        await checks[name](page);
        if (errors.has(page)) throw new Error(errors.get(page));
        results[name] = true;
      } catch (error) {
        if (!(error instanceof ObservedDefect)) {
          console.error(name, error.message);
          throw error;
        }
        results[name] = false;
      } finally {
        await page.close();
      }
    }
  }
  try {
    await Promise.all(Array.from({length:4}, worker));
    console.log(JSON.stringify(results));
  } finally {
    await browser.close();
  }
})().catch(error => { console.error(error.message); process.exitCode = 1; });
"""


def run(mode=""):
    groups = {"--follow-up": FOLLOW_UP, "--polish": POLISH,
              "--recovery": {"P01": ("recoveredWarning",)}}.get(mode)
    if not groups:
        groups = {f"SWEEP-{i:02d}": group for i, group in enumerate(CHECKS, 1)}
    with ExitStack() as resources:
        origins = {}
        for group in groups.values():
            for name in group:
                app = resources.enter_context(server())
                Thread(target=app.serve_forever, args=(0.05,), daemon=True).start()
                resources.callback(app.shutdown)
                origins[name] = f"http://127.0.0.1:{app.server_port}"
        result = subprocess.run(["node", "-", json.dumps(origins)], input=BROWSER,
                                encoding="utf-8", stdout=subprocess.PIPE, check=True, timeout=70)
    data = json.loads(result.stdout)
    if data.keys() != origins.keys() or any(type(v) is not bool for v in data.values()):
        raise ValueError("Incomplete browser evidence")
    return data


if __name__ == "__main__":
    if sys.argv[1:] not in ([], ["--follow-up"], ["--polish"], ["--recovery"]):
        sys.exit("Usage: python regressions.py [--follow-up | --polish | --recovery]")
    results = run(*sys.argv[1:])
    print(json.dumps(results))
    sys.exit(0 if all(results.values()) else 1 if any(results.values()) else 42)
