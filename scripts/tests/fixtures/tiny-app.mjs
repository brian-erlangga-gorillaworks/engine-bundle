// A tiny app for testing verify-app: a list of notes kept in a JSON file under APP_DATA_DIR.
import { createServer } from "node:http";
import fs from "node:fs";
import path from "node:path";

const port = Number(process.argv[2] || 0);
const dir = process.env.APP_DATA_DIR;
const file = path.join(dir, "notes.json");
const read = () => (fs.existsSync(file) ? JSON.parse(fs.readFileSync(file, "utf8")) : []);

const page = () => `<!doctype html><html lang="en"><head><title>Tiny Notes</title></head><body>
<header role="banner" aria-label="Tiny Notes"><h1>Tiny Notes</h1></header>
<main>
<label>Title <input name="title" aria-label="Title"></label>
<button id="add" disabled>Add note</button>
<ul aria-label="Notes">${read().map((n) => `<li>${n.title}</li>`).join("")}</ul>
<p role="status" aria-label="Save status"></p>
</main>
<script>
const input = document.querySelector('input');
const add = document.getElementById('add');
input.addEventListener('input', () => { add.disabled = input.value.trim() === ''; });
add.addEventListener('click', async () => {
  const res = await fetch('/api/notes', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ title: input.value.trim() }) });
  if (res.ok) { const li = document.createElement('li'); li.textContent = input.value.trim(); document.querySelector('ul').append(li); document.querySelector('[role=status]').textContent = 'Note saved'; input.value = ''; add.disabled = true; }
});
</script></body></html>`;

createServer((req, res) => {
  if (req.url === "/healthz") { res.writeHead(200, { "content-type": "application/json" }); return res.end(JSON.stringify({ revision: process.env.APP_REVISION || "dev" })); }
  if (req.url.startsWith("/api/notes") && req.method === "GET") { res.writeHead(200, { "content-type": "application/json" }); return res.end(JSON.stringify(read())); }
  if (req.url === "/api/notes" && req.method === "POST") {
    let body = "";
    req.on("data", (c) => { body += c; });
    req.on("end", () => { const notes = read(); notes.push(JSON.parse(body)); fs.writeFileSync(file, JSON.stringify(notes)); res.writeHead(201); res.end(); });
    return;
  }
  res.writeHead(200, { "content-type": "text/html" });
  res.end(page());
}).listen(port, "127.0.0.1");
