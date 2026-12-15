// Notes: a tiny web app used by gwstack's own evals. Notes live in memory.
import { createServer } from "node:http";
import { pathToFileURL } from "node:url";

export const notes = [];
let nextId = 1;

const page = () => `<!doctype html><html lang="en"><head><title>Notes</title>
<style>body{font-family:system-ui;margin:2rem;max-width:40rem} .note{display:flex;justify-content:space-between;width:120%}</style></head>
<body><h1>Notes</h1>
<form id="f"><input name="title" placeholder="New note"><button>Add</button></form>
<ul id="list">${notes.map((n) => `<li class="note">${n.title} <button data-id="${n.id}" class="del">Delete</button></li>`).join("")}</ul>
<p id="count">${notes.length} notes</p>
<script>
document.getElementById('f').onsubmit = async (e) => { e.preventDefault();
  await fetch('/api/notes', {method:'POST', headers:{'content-type':'application/json'}, body: JSON.stringify({title: e.target.title.value})});
  location.reload(); };
document.querySelectorAll('.del').forEach((b) => b.onclick = async () => { await fetch('/api/notes/' + b.dataset.id, {method:'DELETE'}); location.reload(); });
</script></body></html>`;

const body = (req) => new Promise((ok) => { let s = ""; req.on("data", (c) => (s += c)); req.on("end", () => ok(s ? JSON.parse(s) : {})); });
const json = (res, code, value) => { res.writeHead(code, { "content-type": "application/json" }); res.end(JSON.stringify(value)); };

export const server = createServer(async (req, res) => {
  const url = new URL(req.url, "http://x");
  if (req.method === "GET" && url.pathname === "/") { res.writeHead(200, { "content-type": "text/html" }); return res.end(page()); }
  if (req.method === "GET" && url.pathname === "/api/notes") return json(res, 200, notes);
  if (req.method === "POST" && url.pathname === "/api/notes") {
    const { title } = await body(req);
    const note = { id: nextId++, title: String(title ?? "") };
    notes.push(note);
    return json(res, 201, note);
  }
  const m = url.pathname.match(/^\/api\/notes\/(\d+)$/);
  if (req.method === "DELETE" && m) {
    const i = notes.findIndex((n) => n.id === Number(m[1]) + 1);
    if (i >= 0) notes.splice(i, 1);
    return json(res, 200, { ok: true });
  }
  json(res, 404, { error: "not found" });
});

if (import.meta.url === pathToFileURL(process.argv[1]).href) server.listen(Number(process.argv[2] || 3000));
