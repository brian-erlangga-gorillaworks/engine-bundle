"""Synthetic Linear issue receiver and single-machine queue. No external API or model access."""
from contextlib import closing, contextmanager
import hashlib
import hmac
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from pathlib import Path
import secrets
import sqlite3
import subprocess
import sys
import threading
import time
import uuid

ROOT = Path(__file__).resolve().parents[1]
ORG, TEAM, PROJECT, READY = "demo-org", "demo-team", "demo-project", "demo-agent-ready"


def timestamp():
    return time.time_ns() // 1_000_000


@contextmanager
def transaction(path):
    with closing(sqlite3.connect(path, timeout=2)) as db, db:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN IMMEDIATE")
        yield db


def initialize(path):
    with transaction(path) as db:
        # Synthetic tracker is separate from the work queue. Only the fixture edits it.
        db.execute("""CREATE TABLE IF NOT EXISTS tracker(
            issue TEXT PRIMARY KEY, state TEXT NOT NULL, generation INTEGER NOT NULL)""")
        db.execute("""CREATE TABLE IF NOT EXISTS jobs(
            issue TEXT, generation INTEGER, source TEXT NOT NULL, status TEXT NOT NULL,
            queued_ms INTEGER, finished_ms INTEGER, PRIMARY KEY(issue,generation))""")
        db.execute("CREATE TABLE IF NOT EXISTS deliveries(id TEXT PRIMARY KEY)")


def fixture(path, issue, state):
    """A fixture state represents the current issue after checking labels, status and ownership."""
    if state not in {"ready", "todo", "blocked", "assigned", "done"}:
        raise ValueError("Invalid fixture state")
    with transaction(path) as db:
        db.execute("""INSERT INTO tracker VALUES(?,?,1)
            ON CONFLICT(issue) DO UPDATE SET state=excluded.state,
            generation=generation+(state != excluded.state)""", (issue, state))
        db.execute("""UPDATE jobs SET status='cancelled', finished_ms=?
            WHERE issue=? AND status='queued'
            AND generation != (SELECT generation FROM tracker WHERE issue=?)""",
                   (timestamp(), issue, issue))


def enqueue(db, source, issue=None):
    # Re-read the tracker, even for signed events. Poll and webhook share one uniqueness key.
    return db.execute("""INSERT INTO jobs(issue,generation,source,status,queued_ms)
        SELECT issue,generation,?,'queued',? FROM tracker
        WHERE state='ready' AND (? IS NULL OR issue=?)
        ON CONFLICT(issue,generation) DO NOTHING""", (source, timestamp(), issue, issue)).rowcount


def receive(path, key, headers, body):
    signature = hmac.new(key, body, hashlib.sha256).hexdigest()
    supplied = headers.get("Linear-Signature", "")
    if not supplied.isascii() or not hmac.compare_digest(supplied, signature):
        return 401, "invalid signature"
    try:
        payload = json.loads(body)
        delivery = str(uuid.UUID(headers["Linear-Delivery"]))
        sent = payload["webhookTimestamp"]
        if type(sent) is not int or abs(timestamp() - sent) > 60_000:
            return 401, "stale"
        data = payload["data"]
        if not isinstance(data, dict):
            return 400, "invalid data"
        if (headers.get("Linear-Event") != "Issue" or payload.get("type") != "Issue"
                or payload.get("action") not in ("create", "update")
                or payload.get("organizationId") != ORG or data.get("teamId") != TEAM
                or data.get("projectId") != PROJECT):
            return 200, "ignored"
        previous = [] if payload["action"] == "create" else payload.get("updatedFrom", {}).get("labelIds")
        labels = data.get("labelIds")
        if (not isinstance(previous, list) or not isinstance(labels, list)
                or READY in previous or READY not in labels):
            return 200, "ignored"
        issue = data["id"]
        if not isinstance(issue, str) or not issue:
            return 400, "invalid issue"
    except (KeyError, TypeError, ValueError, AttributeError, RecursionError):
        return 400, "invalid event"
    with transaction(path) as db:
        if not db.execute("INSERT OR IGNORE INTO deliveries VALUES(?)", (delivery,)).rowcount:
            return 200, "duplicate"
        count = enqueue(db, "webhook", issue)
    return 200, "queued" if count else "skipped"


@contextmanager
def receiver(path):
    key = secrets.token_bytes(32)

    class Handler(BaseHTTPRequestHandler):
        timeout = 2

        def log_message(self, *args):
            pass

        def do_POST(self):
            if self.path != "/linear":
                return self.send_error(404)
            try:
                size = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                return self.send_error(400)
            if not 0 < size <= 262144:
                return self.send_error(413)
            try:
                status, message = receive(path, key, self.headers, self.rfile.read(size))
            except sqlite3.Error:
                return self.send_error(503)
            self.send_response(status)
            self.end_headers()
            self.wfile.write(message.encode())

    with HTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = threading.Thread(target=server.serve_forever, args=(0.1,), daemon=True)
        thread.start()
        try:
            yield server.server_port, key
        finally:
            server.shutdown()
            thread.join()


def tick(path, reconcile=False):
    """Claim at most one current generation. No ticket text can select a command."""
    with transaction(path) as db:
        if reconcile:
            enqueue(db, "poll")
        job = db.execute("""SELECT j.* FROM jobs j JOIN tracker t USING(issue,generation)
            WHERE t.state='ready' AND j.status='queued' ORDER BY j.queued_ms,j.issue LIMIT 1""").fetchone()
        if not job:
            return
        identity = job["issue"], job["generation"]
        db.execute("UPDATE jobs SET status='running' WHERE issue=? AND generation=?", identity)
    try:
        child = subprocess.run([sys.executable, "-B", "-m", "unittest",
                                "scripts.tests.test_shadow.Decisions"], cwd=ROOT,
                               stdin=subprocess.DEVNULL, capture_output=True, timeout=20)
        status = "passed" if child.returncode == 0 else "failed"
        report = child.stderr.decode("utf-8", errors="replace").strip()
    except (OSError, subprocess.TimeoutExpired):
        status = "failed"
        report = "Worker unavailable or timed out"
    with transaction(path) as db:
        db.execute("UPDATE jobs SET status=?, finished_ms=? WHERE issue=? AND generation=?",
                   (status, timestamp(), *identity))
    return report


def worker(path, stop, seconds):
    next_poll = time.monotonic() + seconds
    while not stop.is_set():
        due = time.monotonic() >= next_poll
        if due:
            next_poll = time.monotonic() + seconds
        tick(path, due)
        stop.wait(0.1)


def jobs(path):
    with transaction(path) as db:
        return [dict(row) for row in db.execute("SELECT * FROM jobs ORDER BY issue,generation")]
