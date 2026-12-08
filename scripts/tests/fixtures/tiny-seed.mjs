// Seed the tiny app with synthetic notes.
import fs from "node:fs";
import path from "node:path";
const dir = process.env.APP_DATA_DIR;
fs.mkdirSync(dir, { recursive: true });
fs.writeFileSync(path.join(dir, "notes.json"), JSON.stringify([{ title: "Seed note A" }, { title: "Seed note B" }]));
