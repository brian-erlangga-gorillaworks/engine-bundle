"""Synthetic events only. Never contact a live tracker."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "runner"))
import trigger_pilot as pilot
from rehearse_triggers import event, post, rehearse


class TriggerPilot(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "pilot.db"
        pilot.initialize(self.path)
        pilot.fixture(self.path, "DEMO-1", "ready")

    def test_http_authentication_and_scope(self):
        with pilot.receiver(self.path) as endpoint:
            payload = event("DEMO-1")
            self.assertEqual(post((endpoint[0], b"incorrect"), payload)[0], 401)
            for delta in (-120000, 120000):
                self.assertEqual(post(endpoint, dict(payload, webhookTimestamp=pilot.timestamp()+delta))[0], 401)
            for change in (dict(organizationId="another"), dict(type="Comment"), dict(action="remove"),
                           dict(updatedFrom={"title": "old"}), dict(updatedFrom={"labelIds": [pilot.READY]}),
                           dict(data=dict(payload["data"], teamId="elsewhere")),
                           dict(data=dict(payload["data"], projectId="elsewhere")),
                           dict(data=dict(payload["data"], labelIds=[]))):
                self.assertEqual(post(endpoint, dict(payload, **change)), (200, "ignored"))
            self.assertEqual(pilot.jobs(self.path), [])
            self.assertEqual(post(endpoint, dict(payload, action="create")), (200, "queued"))

    def test_removed_before_start_then_added_again(self):
        with pilot.receiver(self.path) as endpoint:
            self.assertEqual(post(endpoint, event("DEMO-1")), (200, "queued"))
            pilot.fixture(self.path, "DEMO-1", "todo")
            with patch.object(pilot.subprocess, "run") as run:
                pilot.tick(self.path, True)
                run.assert_not_called()
            pilot.fixture(self.path, "DEMO-1", "ready")
            self.assertEqual(post(endpoint, event("DEMO-1")), (200, "queued"))
            self.assertEqual([row["status"] for row in pilot.jobs(self.path)], ["cancelled", "queued"])

    def test_racing_polls_claim_once_and_repeat_is_idle(self):
        with patch.object(pilot.subprocess, "run") as run:
            run.return_value.returncode = 0
            with ThreadPoolExecutor(max_workers=4) as pool:
                list(pool.map(lambda _: pilot.tick(self.path, True), range(4)))
            pilot.initialize(self.path)
            pilot.tick(self.path, True)
            run.assert_called_once()
        self.assertEqual([row["status"] for row in pilot.jobs(self.path)], ["passed"])

    def test_timeout_holds_instead_of_repeating_work(self):
        with patch.object(pilot.subprocess, "run", side_effect=subprocess.TimeoutExpired("test", 20)) as run:
            pilot.tick(self.path, True)
            pilot.tick(self.path, True)
            run.assert_called_once()
        self.assertEqual(pilot.jobs(self.path)[0]["status"], "failed")

    def test_worker_end_to_end(self):
        report = rehearse(self.path, 2)
        self.assertEqual(len(report["jobs"]), 2)
        self.assertTrue(all(row["status"] == "passed" for row in report["jobs"]))
