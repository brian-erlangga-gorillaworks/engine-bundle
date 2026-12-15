"""Run service, visual or journey. Only the two known defects return 42."""
from http.client import HTTPConnection
import json
import subprocess
import sys
from threading import Thread

sys.dont_write_bytecode = True
from service import server

ROW = {"id": "DEMO-17", "hours": 7.5}


def verify_rows(rows, extra=()):
    if rows == [ROW, ROW, *extra]:
        print("Retry created a duplicate timesheet")
        return 42
    if rows != [ROW, *extra]:
        raise ValueError("Unexpected saved timesheets")
    print("Retry saved one timesheet")
    return 0


def service(port):
    def request(method, row=None):
        client = HTTPConnection("127.0.0.1", port, timeout=5)
        try:
            client.request(method, "/imports", json.dumps(row) if row else None)
            response = client.getresponse()
            if response.status != 200:
                raise ValueError("Import request failed")
            return json.load(response)
        finally:
            client.close()

    other = dict(ROW, id="DEMO-18")
    for row in (ROW, ROW, other):
        request("POST", row)
    return verify_rows(request("GET"), [other])


BROWSER = r"""
const assert = require("node:assert/strict");
const [mode, origin] = process.argv.slice(2);
const { chromium } = (() => {
  try { return require("playwright"); } catch { return require("@playwright/test"); }
})();

async function visual(page) {
  const offsets = [];
  for (const [width, height] of [[1440, 900], [390, 844]]) {
    await page.setViewportSize({width, height});
    const check = page.getByRole("button", {name: "Check", exact: true});
    await check.waitFor();
    offsets.push(await check.evaluate(button => {
      const box = button.getBoundingClientRect();
      const range = document.createRange();
      range.selectNodeContents(button);
      const text = range.getBoundingClientRect();
      if (button.innerText.trim() !== "Check" || !text.width || box.right > innerWidth ||
          box.left < 0 || box.bottom > innerHeight || box.top < 0) throw Error("Check is not visible");
      return [(text.left + text.right - box.left - box.right) / 2,
              (text.top + text.bottom - box.top - box.bottom) / 2];
    }));
  }
  return offsets;
}

async function journey(page) {
  await page.getByLabel("Timesheet CSV").setInputFiles({
    name: "sample.csv", mimeType: "text/csv", buffer: Buffer.from("DEMO-17,7.5\n")
  });
  await page.getByRole("button", {name: "Check"}).click();
  await page.getByText("DEMO-17 · 7.5 hours", {exact: true}).waitFor();
  for (const name of ["Save", "Retry save"]) {
    const saved = page.waitForResponse(r => r.url() === origin + "/imports" && r.request().method() === "POST");
    await page.getByRole("button", {name, exact: true}).click();
    assert.equal((await saved).status(), 200);
  }
  await page.reload();
  const rows = await (await page.request.get(origin + "/imports")).json();
  await page.getByText(String(rows.length), {exact: true}).waitFor();
  return rows;
}

(async () => {
  const browser = await chromium.launch({headless: true});
  try {
    const page = await browser.newPage();
    page.setDefaultTimeout(5000);
    await page.goto(origin);
    console.log(JSON.stringify(await (mode === "visual" ? visual(page) : journey(page))));
  } finally {
    await browser.close();
  }
})().catch(error => { console.error(error.message); process.exitCode = 1; });
"""


def verify(mode, port):
    if mode == "service":
        return service(port)
    result = subprocess.run(["node", "-", mode, f"http://127.0.0.1:{port}"],
                            input=BROWSER, encoding="utf-8", stdout=subprocess.PIPE, check=True)
    data = json.loads(result.stdout)
    if mode == "journey":
        return verify_rows(data)
    print("Check label offsets in CSS pixels, desktop and mobile", data)
    if len(data) != 2 or any(abs(y) > 2 for x, y in data):
        return 1
    if all(abs(x - 16) <= 1 for x, y in data):
        return 42
    return 0 if all(abs(x) <= 2 for x, y in data) else 1


if __name__ == "__main__":
    if sys.argv[1:] not in (["service"], ["visual"], ["journey"]):
        sys.exit("Usage: python verify.py service|visual|journey")
    with server() as app:
        Thread(target=app.serve_forever, daemon=True).start()
        try:
            sys.exit(verify(sys.argv[1], app.server_port))
        finally:
            app.shutdown()
