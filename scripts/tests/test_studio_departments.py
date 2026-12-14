"""Per-repo departments (.engine/departments.yaml) and the coordinator status file feed the Studio."""
from __future__ import annotations

from argparse import Namespace
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))

from engine_studio_departments import label_map, load_departments, parse_departments  # noqa: E402
from engine_studio_snapshot import department  # noqa: E402
import engine_studio_live as live  # noqa: E402

NOW = datetime(2026, 12, 14, 2, 0, tzinfo=timezone.utc)
GAME = """departments:
  - name: Gameplay
    room: code
    color: "#83D7C5"
    labels: [department:gameplay, mechanics]
    owns: ["src/game/**"]
    model: sonnet
  - name: Art
    room: art
  - name: QA
    room: qa
"""


def iso(at):
    return at.strftime("%Y-%m-%dT%H:%M:%SZ")


class DepartmentsTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.repo = Path(temp.name)
        subprocess.run(["git", "init", "--quiet", str(self.repo)], check=True)
        run = self.repo / ".engine" / "runs" / "game" / "run.yaml"
        run.parent.mkdir(parents=True)
        run.write_text("feature:\n  slug: game\nrepos:\n  - feature_branch: main\n    primary: true\n", encoding="utf-8")

    def write(self, relative, body):
        path = self.repo / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body, encoding="utf-8")

    def test_defaults_without_a_file_match_the_original_floor(self):
        names = [row["name"] for row in load_departments(self.repo)]
        self.assertEqual(names, ["Frontend", "Backend", "Design", "QA", "Coordination", "Unassigned"])
        self.assertEqual(department("", [{"name": "Department: Frontend"}]), "Frontend")

    def test_repo_file_defines_rooms_labels_and_ignores_engine_fields(self):
        self.write(".engine/departments.yaml", GAME)
        rows = load_departments(self.repo)
        self.assertEqual([(r["name"], r["room"]) for r in rows],
                         [("Gameplay", "code"), ("Art", "art"), ("QA", "qa"), ("Unassigned", "data")])
        self.assertEqual(rows[0]["color"], "#83d7c5")
        mapping = label_map(rows)
        self.assertEqual(department("", [{"name": "Mechanics"}], mapping), "Gameplay")
        self.assertEqual(department("", [{"name": "frontend"}], mapping), "Unassigned")
        self.assertEqual(department("art", (), mapping), "Art")

    def test_malformed_files_are_errors(self):
        for bad in ({}, {"departments": []}, {"departments": [{"name": "Unassigned"}]},
                    {"departments": [{"name": "A", "room": "castle"}]},
                    {"departments": [{"name": "A"}, {"name": "a"}]},
                    {"departments": [{"name": "A", "color": "red"}]}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                parse_departments(bad)

    def snapshot(self):
        args = Namespace(repo=self.repo.resolve(), run="game", issues=None, state=None, pickup=None,
                         feature_name=None, paused=False, codex_root=None, codex_project=None, codex_pc=False,
                         codex_home=None, codex_assignments=None, proofs=None)
        return live.live_snapshot(args, None)

    def test_status_file_lights_desks_in_repo_departments(self):
        self.write(".engine/departments.yaml", GAME)
        fresh, old = iso(datetime.now(timezone.utc)), iso(datetime.now(timezone.utc) - timedelta(hours=3))
        self.write(".engine/status.json", json.dumps({
            "updated_at": fresh, "run": {"feature": "game", "state": "running"},
            "agents": [
                {"id": "gameplay-1", "role": "owner", "department": "gameplay", "ticket": "DEMO-7",
                 "state": "working", "started_at": fresh, "updated_at": fresh, "model": "sonnet"},
                {"id": "qa-1", "role": "qa", "department": "QA", "ticket": "DEMO-7", "state": "working",
                 "updated_at": old},
                {"id": "ghost", "department": "Nowhere", "state": "done", "updated_at": fresh},
                {"id": "../bad", "state": "working"},
            ],
            "tickets": [{"id": "DEMO-7", "title": "Jump arc", "department": "Gameplay", "state": "In Review",
                         "round": 2, "pr": "https://example.com/acme/game/pull/3"}],
        }))
        snap = self.snapshot()
        self.assertEqual([d["name"] for d in snap["departments"]], ["Gameplay", "Art", "QA", "Unassigned"])
        workers = {w["name"]: (w["department"], w["status"]) for w in snap["workers"]}
        self.assertEqual(workers, {"gameplay-1": ("Gameplay", "active"), "qa-1": ("QA", "offline"),
                                   "ghost": ("Unassigned", "done")})
        self.assertEqual(snap["items"][0]["status"], "In Review · round 2")
        self.assertNotIn("runState", snap)

    def test_status_from_every_worktree_is_merged_newest_wins(self):
        git = ["git", "-C", str(self.repo), "-c", "user.name=t", "-c", "user.email=t@localhost", "-c", "commit.gpgsign=false"]
        subprocess.run([*git, "commit", "--allow-empty", "-qm", "init"], check=True)
        other = self.repo.parent / (self.repo.name + "-qa")
        subprocess.run([*git, "worktree", "add", "-q", "--detach", str(other)], check=True)
        self.addCleanup(subprocess.run, [*git, "worktree", "remove", "--force", str(other)], capture_output=True)
        now = datetime.now(timezone.utc)
        older, newer = iso(now - timedelta(minutes=5)), iso(now)
        self.write(".engine/status.json", json.dumps({"updated_at": newer, "run": {"state": "running"}, "agents": [
            {"id": "planner", "role": "planner", "state": "done", "updated_at": newer},
            {"id": "qa-1", "role": "qa", "department": "QA", "state": "waiting", "updated_at": older}]}))
        (other / ".engine").mkdir()
        (other / ".engine" / "status.json").write_text(json.dumps({"updated_at": older, "agents": [
            {"id": "qa-1", "role": "qa", "department": "QA", "state": "working", "updated_at": newer,
             "note": "reality check"}]}), encoding="utf-8")
        workers = {w["name"]: w["status"] for w in self.snapshot()["workers"]}
        self.assertEqual(workers, {"planner": "done", "qa-1": "active"})

    def test_paused_status_pauses_the_view(self):
        self.write(".engine/status.json", json.dumps({"run": {"state": "paused"}, "agents": []}))
        self.assertEqual(self.snapshot()["runState"], "paused")

    def test_check_in_accepts_repo_departments_only(self):
        self.write(".engine/departments.yaml", GAME)
        base = [sys.executable, "-B", str(SCRIPTS / "engine_studio_live.py"), "check-in", "--repo", str(self.repo),
                "--run", "game", "--worker", "art-1", "--role", "designer", "--status", "active"]
        ok = subprocess.run([*base, "--department", "art"], capture_output=True, text=True)
        self.assertEqual(ok.returncode, 0, ok.stderr)
        bad = subprocess.run([*base, "--department", "Frontend"], capture_output=True, text=True)
        self.assertNotEqual(bad.returncode, 0)
        self.assertIn("Gameplay, Art, QA, Unassigned", bad.stderr)


if __name__ == "__main__":
    unittest.main()
