"""Loopback-only, in-memory timesheet import demo."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path


def server():
    rows = {}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def reply(self, body, mime="application/json"):
            self.send_response(200)
            self.send_header("Content-Type", mime)
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path == "/":
                self.reply(Path(__file__).with_name("index.html").read_bytes(), "text/html; charset=utf-8")
            elif self.path == "/imports":
                self.reply(json.dumps(list(rows.values())).encode())
            else:
                self.send_error(404)

        def do_POST(self):
            if self.path != "/imports":
                return self.send_error(404)
            row = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            rows.setdefault(row["id"], row)
            self.reply(b"{}")

    return ThreadingHTTPServer(("127.0.0.1", 0), Handler)


if __name__ == "__main__":
    with server() as app:
        print(f"http://127.0.0.1:{app.server_port}/", flush=True)
        app.serve_forever()
