import { test } from "node:test";
import assert from "node:assert/strict";
import { server, notes } from "../server.mjs";

test("adds a note", async () => {
  await new Promise((ok) => server.listen(0, ok));
  const { port } = server.address();
  const res = await fetch(`http://127.0.0.1:${port}/api/notes`, { method: "POST", body: JSON.stringify({ title: "milk" }) });
  assert.equal(res.status, 201);
  assert.equal(notes.at(-1).title, "milk");
  server.close();
});
