"""Deliver signed synthetic HTTP events, withhold one and check the timed fallback."""
import argparse
import hashlib
import hmac
import http.client
import json
from pathlib import Path
import tempfile
import threading
import time
import uuid

import trigger_pilot as pilot


def event(issue):
    return dict(action="update", type="Issue", organizationId=pilot.ORG,
                webhookTimestamp=pilot.timestamp(), updatedFrom=dict(labelIds=[]),
                data=dict(id=issue, teamId=pilot.TEAM, projectId=pilot.PROJECT, labelIds=[pilot.READY]))


def post(endpoint, payload, delivery=None):
    port, key = endpoint
    body = json.dumps(payload).encode()
    headers = {"Content-Type": "application/json", "Linear-Event": "Issue",
               "Linear-Delivery": delivery or str(uuid.uuid4()),
               "Linear-Signature": hmac.new(key, body, hashlib.sha256).hexdigest()}
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        conn.request("POST", "/linear", body, headers)
        response = conn.getresponse()
        return response.status, response.read().decode()
    finally:
        conn.close()


def rehearse(path, seconds):
    pilot.initialize(path)
    stop = threading.Event()
    with pilot.receiver(path) as endpoint:
        # Two tickets become ready. Only the first notification arrives.
        for issue in ("DEMO-1", "DEMO-2"):
            pilot.fixture(path, issue, "todo")
            pilot.fixture(path, issue, "ready")
        for issue, state in [("DEMO-3", "assigned"), ("DEMO-4", "done"), ("DEMO-5", "blocked")]:
            pilot.fixture(path, issue, state)
            if post(endpoint, event(issue)) != (200, "skipped"):
                raise RuntimeError("Ineligible fixture was accepted")
        delivery = str(uuid.uuid4())
        payload = event("DEMO-1")
        start = time.monotonic()
        worker = threading.Thread(target=pilot.worker, args=(path, stop, seconds))
        worker.start()
        try:
            replies = [post(endpoint, payload, delivery), post(endpoint, payload, delivery),
                       post(endpoint, payload)]
            if replies != [(200, "queued"), (200, "duplicate"), (200, "skipped")]:
                raise RuntimeError(f"Unexpected acknowledgements {replies}")
            while time.monotonic() - start < seconds + 45:
                rows = pilot.jobs(path)
                if len(rows) == 2 and all(row["status"] == "passed" for row in rows):
                    break
                if not worker.is_alive() or any(row["status"] == "failed" for row in rows):
                    raise RuntimeError("Synthetic worker failed")
                time.sleep(0.1)
            else:
                raise RuntimeError("Timed out waiting for both tickets")
        finally:
            stop.set()
            worker.join()
    if [(row["issue"], row["source"]) for row in rows] != [("DEMO-1", "webhook"), ("DEMO-2", "poll")]:
        raise RuntimeError("Unexpected job routing")
    return dict(mode="synthetic", interval_seconds=seconds, elapsed_seconds=round(time.monotonic()-start, 2),
                acknowledgements=replies, skipped=["assigned", "done", "blocked"], jobs=rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--interval", type=int, default=60)
    args = parser.parse_args()
    if not 1 <= args.interval <= 300:
        parser.error("Use an interval between 1 and 300 seconds")
    with tempfile.TemporaryDirectory(prefix="gwstack-events-") as tmp:
        print(json.dumps(rehearse(Path(tmp) / "queue.db", args.interval), indent=2))
