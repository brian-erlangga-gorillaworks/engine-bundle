"""Source desk and Build & QA data come from Git and the run's QA files, and never show secrets."""
from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))

from engine_studio_departments import load_departments  # noqa: E402
from engine_studio_source import file_diff, qa_snapshot, shot_bytes, source_snapshot  # noqa: E402
from engine_studio_status import read_status  # noqa: E402


class SourceDeskTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.repo = Path(temp.name).resolve()
        self.git("init", "-q", "-b", "feature/x")
        (self.repo / ".engine").mkdir()
        (self.repo / ".engine" / "departments.yaml").write_text(
            "departments:\n  - {name: web, room: code, owns: [web/**]}\n  - {name: qa, room: qa, owns: [e2e/**]}\n",
            encoding="utf-8")
        for name in ("web/app.ts", "e2e/flow.spec.ts", ".env", "notes.md"):
            (self.repo / name).parent.mkdir(exist_ok=True)
            (self.repo / name).write_text("one\ntwo\n", encoding="utf-8")
        self.git("add", "-A")
        self.git("commit", "-qm", "start")
        (self.repo / "web/app.ts").write_text("one\nTWO\nthree\n", encoding="utf-8")
        (self.repo / ".env").write_text("TOKEN=private-value\n", encoding="utf-8")

    def git(self, *args):
        subprocess.run(["git", "-C", str(self.repo), "-c", "user.name=t", "-c", "user.email=t@localhost",
                        "-c", "commit.gpgsign=false", *args], check=True, capture_output=True)

    def test_files_departments_counts_and_diff(self):
        now = datetime.now(timezone.utc)
        deps = load_departments(self.repo)
        files = {f["path"]: f for f in source_snapshot(self.repo, deps, now)["files"]}
        self.assertNotIn(".env", files)
        self.assertFalse(any(path.startswith(".engine/") for path in files))
        self.assertEqual((files["web/app.ts"]["department"], files["web/app.ts"]["state"],
                          files["web/app.ts"]["added"], files["web/app.ts"]["removed"]), ("web", "uncommitted", 2, 1))
        self.assertEqual((files["e2e/flow.spec.ts"]["department"], files["e2e/flow.spec.ts"]["state"]), ("qa", "committed"))
        self.assertEqual(files["notes.md"]["department"], "Unassigned")
        diff = file_diff(self.repo, deps, files["web/app.ts"]["id"], now)
        self.assertIn("+TWO", diff)
        self.assertIsNone(file_diff(self.repo, deps, "0" * 16, now))

    def test_active_worktrees_keeps_this_checkout_and_the_newest(self):
        import os
        from engine_studio_status import active_worktrees
        old, new = self.repo.parent / (self.repo.name + "-old"), self.repo.parent / (self.repo.name + "-new")
        for tree, branch in ((old, "old"), (new, "new")):
            self.git("worktree", "add", "-q", "-b", branch, str(tree))
            self.addCleanup(lambda t=tree: subprocess.run(["git", "-C", str(self.repo), "worktree", "remove", "--force", str(t)],
                                                          capture_output=True))
        stamp = datetime.now(timezone.utc).timestamp()
        for tree, age in ((old, 3600), (new, 0)):
            git_dir = Path((tree / ".git").read_text(encoding="utf-8").split(":", 1)[1].strip())
            for name in ("index", "HEAD"):
                os.utime(git_dir / name, (stamp - age, stamp - age))
        self.assertEqual(active_worktrees(self.repo, limit=1), [self.repo, new.resolve()])
        self.assertEqual(len(active_worktrees(self.repo)), 3)

    def test_cards_screenshot_and_reports(self):
        shots = self.repo / "artifacts" / "verify" / "run-7"
        (shots / "logs").mkdir(parents=True)
        (shots / "logs" / "app.log").write_text("", encoding="utf-8")
        (shots / "review.png").write_bytes(b"\x89PNG\r\n\x1a\nfake")
        now = datetime.now(timezone.utc)
        stamp = now.strftime("%Y-%m-%dT%H:%M:%SZ")
        (self.repo / ".engine" / "status.json").write_text(json.dumps({
            "updated_at": stamp, "run": {"state": "running"},
            "agents": [{"id": "qa-1", "role": "qa", "department": "qa", "state": "done", "updated_at": stamp, "note": "3/3 passed"},
                       {"id": "web-1", "role": "owner", "department": "web", "state": "failed", "updated_at": stamp}],
            "followups": [{"text": "Total clipped on phone", "ticket": "DEMO-3", "at": stamp}]}), encoding="utf-8")
        status = read_status(self.repo, {"qa": "qa", "web": "web"}, now=now, stall_minutes=120)
        qa = qa_snapshot(self.repo, status, now)
        self.assertEqual([c["title"] for c in qa["cards"]], ["Last commit", "App session", "Run"])
        self.assertEqual(qa["cards"][1]["value"], "stopped")
        self.assertEqual(shot_bytes(self.repo, qa["shot"]["id"]), (b"\x89PNG\r\n\x1a\nfake", "image/png"))
        self.assertEqual(sorted(r["badge"] for r in qa["reports"]), ["Failed", "Notes", "Passed"])


if __name__ == "__main__":
    unittest.main()
