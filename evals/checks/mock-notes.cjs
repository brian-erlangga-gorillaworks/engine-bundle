// Drive visible controls with a new value. A gallery of screenshots cannot pass.
const fs = require("node:fs");
const path = require("node:path");
const { pathToFileURL } = require("node:url");
const { randomUUID } = require("node:crypto");

async function check(file) {
  if (!fs.existsSync(file)) throw new Error("missing prototype");
  const browser = await require("playwright").chromium.launch({ headless: true });
  try {
    for (const width of [390, 1440]) {
      const page = await browser.newPage({ viewport: { width, height: 844 } });
      page.setDefaultTimeout(3000);
      const title = "Trial " + randomUUID().slice(0, 8);
      let external = false;
      await page.route(/^https?:/, route => {
        external = true;
        return route.abort();
      });
      await page.goto(pathToFileURL(file).href);
      await page.getByRole("button", { name: "New note", exact: true }).click();
      const input = page.getByRole("textbox", { name: "Title", exact: true });
      const save = page.getByRole("button", { name: "Save", exact: true });
      await input.fill("");
      await save.click();
      await page.getByRole("alert").first().waitFor({ state: "visible" });
      await input.fill(title);
      await save.click();
      await input.waitFor({ state: "hidden" });
      const name = { name: title, exact: true };
      await page.getByRole("button", name).or(page.getByRole("link", name)).click();
      if (await input.inputValue() !== title || external) throw new Error("state or offline failure");
      await page.close();
    }
  } finally {
    await browser.close();
  }
}

check(path.join(process.argv[2], ".engine/mocks/notes/v1/index.html")).then(
  () => console.log("bugs=0"),
  error => {
    console.log("bugs=1");
    console.error(error.message.split("\n")[0]);
    process.exitCode = 1;
  },
);
