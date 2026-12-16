"""Real Git and runner. Only the model and verification sandbox are substituted."""
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_ship

r = test_ship.r


class BuilderHoldTest(unittest.TestCase):
    def setUp(self):
        self.f = test_ship.ShipTest()
        self.addCleanup(self.f.doCleanups)
        self.f.setUp()
        self.f.plan("todo")
        self.f.git("commit", "-qam", "Pending local task")
        self.start = self.f.git("rev-parse", "HEAD")

    def check_hold(self, outcome, owner):
        f = self.f
        def respond(*args):
            report, usage = f.codex_response(*args)
            report.update(outcome=outcome, needs_owner=owner, summary="Retry behavior is ambiguous.")
            return report, usage
        steps = f.codex_loop(respond)
        self.assertFalse(r.completed(steps))
        self.assertEqual([x[0] for x in f.calls], ["ship"])
        self.assertEqual(f.git("rev-parse", "HEAD"), self.start)
        self.assertEqual(f.git("diff", "--cached", "--name-only"), "")
        self.assertTrue((f.repo / "search.py").is_file())
        self.assertIn("todo", (f.eng / "plan.md").read_text())
        self.assertFalse((f.state / "qa-delivery.json").exists())
        logged = json.loads((f.state / "runs.jsonl").read_text())
        self.assertEqual(logged["report"]["summary"], "Retry behavior is ambiguous.")
        self.assertEqual(logged["report"]["needs_owner"], owner)
        self.assertEqual(logged["report"]["outcome"], "blocked")
        self.assertFalse(logged["ok"])
        self.assertEqual(logged["sessions"], 1)
        saved = json.loads((f.eng / "report.json").read_text())
        self.assertEqual(saved["checkout_issue"], "uncommitted")
        self.assertEqual(saved["outcome"], "blocked")
        state = json.loads((f.state / "ship.json").read_text())
        self.assertEqual(state["state"], "stopped")
        for message in (state["reason"], saved["summary"], f.pings[-1], r.format_result(r.ship_summary(steps))):
            self.assertIn("Retry behavior is ambiguous.", message)
            self.assertIn(owner, message)
            self.assertIn("Uncommitted changes", message)

    def test_blocked_builder_keeps_primary_reason(self):
        self.check_hold("blocked", "")

    def test_owner_question_survives_dirty_checkout(self):
        self.check_hold("done", "Which retry policy should apply?")

    def test_stale_blocker_cannot_replace_revision_error(self):
        def stale(*args):
            report, usage = self.f.codex_response(*args)
            report.update(outcome="blocked", summary="stale explanation", head="0"*40)
            return report, usage
        steps = self.f.codex_loop(stale)
        self.assertIn("stale Codex report", steps[-1]["report"]["summary"])
        self.assertNotIn("stale explanation", str(steps))

    def test_browser_regression_count_at_commit_and_review(self):
        f = self.f
        config = f.eng / "config.yaml"
        config.write_text(config.read_text().replace("python verify.py smoke", "node verify/search.cjs search"))
        (f.repo / "verify").mkdir()
        (f.repo / "verify/search.cjs").write_text("// frozen driver\n")
        f.git("add", ".")
        f.git("commit", "-qm", "Declare browser verification")
        head = f.git("rev-parse", "HEAD")
        (f.repo / "test").mkdir()
        paths = ["server.mjs", "test/notes.test.mjs", "verify/mutations.cjs"]
        for name, size in zip(paths, [447, 200, 244]):
            (f.repo / name).write_text("// change\n" * size)
        report = dict(changed_files=paths, summary="Exercise mutation cases")
        policy = r.codex.gwstack_review.review_config(str(f.repo))
        tip = r.codex.commit(f.cfg, "feature/search", head, report, policy)
        files, size = r.codex.gwstack_review.git_files(str(f.repo), head, tip)
        self.assertEqual(sorted(files), paths)
        self.assertEqual(size, 447)
        self.assertEqual(policy["max_auto_lines"], 600)
        policy["strict_paths"] = ["verify/**"]
        self.assertIn("strict path", str(r.codex.gwstack_review.risk_reasons(files, size, policy)))

    def test_other_scripts_remain_counted_and_size_limit_still_applies(self):
        f = self.f
        cfg = {"commands":{"e2e":"node verify/search.cjs search"}}
        rows = "244\t0\tverify/mutations.cjs\n"
        self.assertEqual(r.gwstack.counted_lines(rows), (244, 0))
        for path in ("src/verify/a.cjs", "verify/app.mjs", "verify/sub/app.cjs", "verify/other.py"):
            self.assertEqual(r.gwstack.counted_lines(rows + "601\t0\t" + path, cfg), (601, 244))
        (f.repo / "server.mjs").write_text("// product\n"*601)
        with self.assertRaisesRegex(r.ship.Stop, "601 changed lines"):
            r.codex.commit(f.cfg, "feature/search", self.start,
                           dict(changed_files=["server.mjs"], summary="Large"),
                           r.codex.gwstack_review.review_config(str(f.repo)))
        self.assertEqual(f.git("diff", "--cached", "--name-only"), "")
