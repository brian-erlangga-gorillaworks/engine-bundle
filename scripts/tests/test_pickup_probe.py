"""The signed-in relay must never dispatch a different issue or launch twice."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "runner"))
import pickup_probe as probe


class PickupTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.scope = dict(id="DEMO-1", uuid=str(uuid.uuid4()), teamId="team", projectId="demo")
        self.issue = dict(self.scope, labels=["agent-ready"], statusType="unstarted", status="Todo",
                          archivedAt=None, delegateId=None, assigneeId=None)

    def run_probe(self, **overrides):
        return probe.pickup(self.folder, self.scope, dict(self.issue, **overrides))

    def test_pinned_scope(self):
        for key in self.scope:
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.run_probe(**{key: "unrelated"})
        self.assertFalse(list(self.folder.iterdir()))

    def test_ineligible(self):
        for changes in (dict(labels=[]), dict(labels=["agent-ready", "agent-blocked"]),
                        dict(status="Done"), dict(statusType="completed"),
                        dict(assigneeId="person"), dict(delegateId="agent"), dict(archivedAt="time")):
            with self.subTest(changes=changes):
                self.assertEqual(self.run_probe(**changes)["jobs"], [])
        del self.issue["assigneeId"]
        self.assertFalse(self.run_probe()["eligible"])

    def test_single_use_including_relabel(self):
        self.assertFalse(self.run_probe(labels=[])["executed"])
        with patch.object(probe.pilot.subprocess, "run") as run:
            run.return_value.returncode = 0
            run.return_value.stderr = b"OK"
            with ThreadPoolExecutor(max_workers=3) as pool:
                results = list(pool.map(lambda _: self.run_probe(), range(3)))
            self.assertEqual(sum(r["executed"] for r in results), 1)
            self.run_probe(labels=[])
            repeat = self.run_probe()
            self.assertFalse(repeat["executed"])
            self.assertEqual([job["status"] for job in repeat["jobs"]], ["passed"])
            run.assert_called_once()
