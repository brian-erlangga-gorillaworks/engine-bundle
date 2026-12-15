import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.dirname(HERE)
ROOT = os.path.dirname(SCRIPTS)
sys.path.insert(0, SCRIPTS)
import gwstack_review as gr  # noqa: E402


def cfg(**extra):
    c = json.loads(json.dumps(gr.DEFAULTS))
    c.update(base="main", feature="feature/pdf", never_into=["main", "master"], strict_paths=[], **extra)
    return c


class ClassifyTest(unittest.TestCase):
    def test_low_needs_ai_verdict(self) -> None:
        self.assertEqual(gr.classify(["web/a.tsx"], 40, cfg(), ai="low")["tier"], "low")
        self.assertEqual(gr.classify(["web/a.tsx"], 40, cfg())["tier"], "risky")

    def test_risky_paths_size_and_ai(self) -> None:
        for files, lines, ai in [(["src/auth/login.ts"], 10, "low"), ([".env.local"], 1, "low"),
                                 (["api/billing/charge.py"], 5, "low"), (["db/migrations/0003.sql"], 5, "low"),
                                 (["web/a.tsx"], 900, "low"), (["web/a.tsx"], 10, "risky")]:
            v = gr.classify(files, lines, cfg(), ai=ai)
            self.assertEqual(v["tier"], "risky", files)
            self.assertEqual(v["humans"], 1)

    def test_project_risky_paths_from_config(self) -> None:
        c = cfg(risky_paths={"submission": ["src/submission/**"]})
        self.assertEqual(gr.classify(["src/submission/send.ts"], 5, c, ai="low")["tier"], "risky")
        self.assertEqual(gr.classify(["src/auth/x.ts"], 5, c, ai="low")["tier"], "low")  # the project replaced the list

    def test_eval_moves(self) -> None:
        watch = ["prompts/**"]
        same = gr.classify(["prompts/extract.md"], 5, cfg(), eval_watch=watch, eval_result=(False, "unchanged"), ai="low")
        moved = gr.classify(["prompts/extract.md"], 5, cfg(), eval_watch=watch, eval_result=(True, "changed"), ai="low")
        self.assertEqual(same["tier"], "low")
        self.assertEqual(moved["tier"], "risky")

    def test_never_more_than_one_human(self) -> None:
        repo = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, repo)
        subprocess.run([sys.executable, os.path.join(SCRIPTS, "gwstack.py"), "--repo", repo, "init"], capture_output=True, check=True)
        path = os.path.join(repo, ".engine", "config.yaml")
        text = open(path).read().replace("  auto_merge: true", "  auto_merge: true\n  max_humans: 2")
        open(path, "w").write(text)
        self.assertEqual(gr.review_config(repo)["max_humans"], 1)


class MergeTest(unittest.TestCase):
    PR = {"base": "feature/pdf", "head_sha": "abc", "draft": False, "owner": "brian"}

    def test_low_merges_with_no_human(self) -> None:
        v = gr.classify(["web/a.tsx"], 40, cfg(), ai="low")
        ok, why = gr.merge_decision(self.PR, [], 40, True, [], cfg(), v)
        self.assertTrue(ok, why)

    def test_never_into_main(self) -> None:
        v = gr.classify(["web/a.tsx"], 40, cfg(), ai="low")
        ok, why = gr.merge_decision({**self.PR, "base": "main"}, [], 40, True, [], cfg(), v)
        self.assertFalse(ok)
        self.assertIn("never", why)

    def test_red_checks_block(self) -> None:
        v = gr.classify(["web/a.tsx"], 40, cfg(), ai="low")
        self.assertFalse(gr.merge_decision(self.PR, [], 40, False, [], cfg(), v)[0])

    def test_risky_waits_for_one_approval_at_head(self) -> None:
        v = gr.classify(["src/auth/x.ts"], 40, cfg(), ai="low")
        self.assertFalse(gr.merge_decision(self.PR, [], 40, True, [], cfg(), v)[0])
        stale = [{"state": "APPROVED", "user": "brian", "commit_id": "old"}]
        self.assertFalse(gr.merge_decision(self.PR, [], 40, True, stale, cfg(), v)[0])
        other = [{"state": "APPROVED", "user": "someone", "commit_id": "abc"}]
        self.assertFalse(gr.merge_decision(self.PR, [], 40, True, other, cfg(), v)[0])
        good = [{"state": "APPROVED", "user": "brian", "commit_id": "abc"}]
        self.assertTrue(gr.merge_decision(self.PR, [], 40, True, good, cfg(), v)[0])


class OutcomeTest(unittest.TestCase):
    def test_stats_and_advice(self) -> None:
        repo = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, repo)
        for i in range(12):
            gr.log_outcome(repo, "merged", f"#{i}", "low" if i < 4 else "risky", reasons=["auth: x"] if i >= 4 else [])
        st = gr.stats(gr.read_outcomes(repo), 0.5)
        self.assertEqual(st["auto_share"], round(4 / 12, 3))
        self.assertTrue(any("narrow" in a for a in st["advice"]))
        self.assertEqual(st["top_risky_reasons"][0], ("auth", 8))
        gr.log_outcome(repo, "reverted", "#1")
        st = gr.stats(gr.read_outcomes(repo), 0.5)
        self.assertEqual(st["came_back"]["low"], 1)
        self.assertTrue(any("came back" in a for a in st["advice"]))


if __name__ == "__main__":
    unittest.main()
