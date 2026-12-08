"""Tests for the engine scripts. Run: python3 -m unittest discover -s scripts/tests"""
from __future__ import annotations

import io
import os
import subprocess
import sys
import tempfile
import textwrap
import unittest
from contextlib import redirect_stderr, redirect_stdout

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.dirname(HERE)
ROOT = os.path.dirname(SCRIPTS)
sys.path.insert(0, SCRIPTS)

import engine_config  # noqa: E402
import engine_dispatch  # noqa: E402

TEAM = textwrap.dedent(
    """
    models:
      tiers:
        claude:
          strongest: model-strong   # comment
          coding: model-code
          small: model-small
          design: model-design
    review:
      round_cap: 2
    """
)


class SubsetLoaderTest(unittest.TestCase):
    def test_parses_engine_template_same_as_pyyaml(self) -> None:
        with open(os.path.join(ROOT, "templates", "engine", "config.yaml"), encoding="utf-8") as fh:
            text = fh.read()
        subset = engine_config._SubsetLoader(text).load()
        self.assertEqual(subset["review"]["round_cap"], 3)
        self.assertEqual(subset["ui"]["viewports"], [1440, 390])
        self.assertEqual(subset["flow"]["ticket_branch"], "{feature}--{ticket}")
        self.assertEqual(subset["models"]["roles"]["verifier"]["raise_when"], ["high-risk", "lines-over-400"])
        self.assertEqual(subset["models"]["tiers"]["claude"]["design"], "claude-fable-5-2")
        self.assertEqual(subset["models"]["platforms"], ["claude"])
        self.assertIs(subset["review"]["human_review"]["red_found_in_loop"], False)
        if engine_config.yaml is not None:
            self.assertEqual(subset, engine_config.yaml.safe_load(text))

    def test_block_list_and_hash_inside_quotes(self) -> None:
        data = engine_config._SubsetLoader('a:\n  - x\n  - "y # not a comment"\nb: 1\n').load()
        self.assertEqual(data, {"a": ["x", "y # not a comment"], "b": 1})


    def test_run_template_list_of_maps(self) -> None:
        with open(os.path.join(ROOT, "templates", "engine", "run", "run.yaml"), encoding="utf-8") as fh:
            text = fh.read()
        subset = engine_config._SubsetLoader(text).load()
        self.assertEqual(subset["repos"][0]["primary"], True)
        self.assertEqual(subset["repos"][0]["feature_branch"], "<branch name>")
        self.assertEqual(subset["overrides"], {})
        if engine_config.yaml is not None:
            self.assertEqual(subset, engine_config.yaml.safe_load(text))


class MergeTest(unittest.TestCase):
    def test_team_and_run_override_defaults(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            team = os.path.join(tmp, "config.yaml")
            run = os.path.join(tmp, "run.yaml")
            with open(team, "w", encoding="utf-8") as fh:
                fh.write(TEAM)
            with open(run, "w", encoding="utf-8") as fh:
                fh.write("overrides:\n  review:\n    round_cap: 1\n")
            cfg = engine_config.load_merged(team, run)
        self.assertEqual(cfg["review"]["round_cap"], 1)
        self.assertEqual(cfg["review"]["merge_when"], "no-red")  # default kept
        self.assertEqual(cfg["models"]["tiers"]["claude"]["coding"], "model-code")
        self.assertEqual(cfg["models"]["tiers"]["codex"]["coding"], "gpt-6.2-sol")  # default kept


class DispatchTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.team = os.path.join(self.tmp.name, "config.yaml")
        with open(self.team, "w", encoding="utf-8") as fh:
            fh.write(TEAM)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def run_dispatch(self, *args: str) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = engine_dispatch.main([*args, "--config", self.team])
        return code, out.getvalue().strip(), err.getvalue().strip()

    def test_builder_normal(self) -> None:
        code, out, _ = self.run_dispatch("T-1", "builder")
        self.assertEqual(code, 0)
        self.assertEqual(out, "T-1 builder platform=claude tier=coding model=model-code effort=high because builder base coding/high")

    def test_builder_high_risk_stays_on_coding_tier(self) -> None:
        _, out, _ = self.run_dispatch("T-1", "builder", "--risk", "high", "--lines", "80")
        self.assertIn("tier=coding model=model-code effort=high", out)

    def test_small_low_risk_builder_uses_fast_tier(self) -> None:
        _, small, _ = self.run_dispatch("T-1", "builder", "--lines", "150")
        self.assertIn("tier=fast model=claude-sonnet-5-5 effort=medium", small)
        self.assertIn("150 lines, low-risk -> fast/medium", small)
        _, bigger, _ = self.run_dispatch("T-1", "builder", "--lines", "151")
        self.assertIn("tier=coding", bigger)
        _, unknown, _ = self.run_dispatch("T-1", "builder")
        self.assertIn("tier=coding", unknown)  # size unknown: no downgrade

    def test_verifier_raises_on_lines_or_risk(self) -> None:
        _, low, _ = self.run_dispatch("T-2", "verifier", "--lines", "400")
        self.assertIn("effort=medium", low)
        _, big, _ = self.run_dispatch("T-2", "verifier", "--lines", "401")
        self.assertIn("effort=high because verifier base coding/medium; 401 lines -> high", big)
        _, risky, _ = self.run_dispatch("T-2", "verifier", "--risk", "high")
        self.assertIn("high-risk -> high", risky)

    def test_verifier_goes_cross_family_only_when_both_platforms_are_listed(self) -> None:
        _, same, _ = self.run_dispatch("T-2", "verifier")
        self.assertIn("platform=claude", same)
        with open(self.team, "w", encoding="utf-8") as fh:
            fh.write(TEAM.replace("\nreview:", "\n  platforms: [claude, codex]\nreview:"))
        _, cross, _ = self.run_dispatch("T-2", "verifier")
        self.assertIn("T-2 verifier platform=codex tier=coding model=gpt-6.2-sol effort=medium", cross)
        self.assertIn("cross-family -> codex", cross)
        _, back, _ = self.run_dispatch("T-2", "verifier", "--platform", "codex")
        self.assertIn("platform=claude tier=coding model=model-code", back)
        _, builder, _ = self.run_dispatch("T-2", "builder")
        self.assertIn("platform=claude", builder)

    def test_effort_level_moves_every_effort_but_keeps_raised_verifiers(self) -> None:
        with open(self.team, "w", encoding="utf-8") as fh:
            fh.write(TEAM.replace("\nreview:", "\n  effort_level: lean\nreview:"))
        _, builder, _ = self.run_dispatch("T-6", "builder")
        self.assertIn("effort=medium", builder)
        self.assertIn("effort level lean -> medium", builder)
        _, clerical, _ = self.run_dispatch("T-6", "clerical")
        self.assertIn("effort=low", clerical)  # never below low
        _, risky, _ = self.run_dispatch("T-6", "verifier", "--risk", "high")
        self.assertIn("effort=high", risky)
        self.assertIn("kept: high-risk verifier", risky)
        _, formal, _ = self.run_dispatch("T-6", "formal-verifier", "--risk", "high")
        self.assertIn("effort=high", formal)
        self.assertIn("kept: high-risk formal-verifier", formal)
        _, big, _ = self.run_dispatch("T-6", "verifier", "--lines", "401")
        self.assertIn("effort=high", big)
        self.assertIn("kept: raised verifier", big)
        _, plain, _ = self.run_dispatch("T-6", "verifier")
        self.assertIn("effort=low", plain)
        with open(self.team, "w", encoding="utf-8") as fh:
            fh.write(TEAM.replace("\nreview:", "\n  effort_level: max\nreview:"))
        _, planner, _ = self.run_dispatch("T-6", "planner")
        self.assertIn("effort=xhigh", planner)
        with open(self.team, "w", encoding="utf-8") as fh:
            fh.write(TEAM.replace("\nreview:", "\n  effort_level: cheap\nreview:"))
        self.assertEqual(self.run_dispatch("T-6", "planner")[0], 2)

    def test_old_reviewer_name_dispatches_verifier(self) -> None:
        code, out, err = self.run_dispatch("T-2", "reviewer")
        self.assertEqual(code, 0)
        self.assertTrue(out.startswith("T-2 verifier platform=claude tier=coding"))
        self.assertIn("now 'verifier'", err)

    def test_old_reviewer_key_in_team_config_is_migrated(self) -> None:
        with open(self.team, "w", encoding="utf-8") as fh:
            fh.write(TEAM.replace("\nreview:", "\n  roles:\n    reviewer: { tier: strongest, effort: low }\nreview:"))
        cfg = engine_config.load_merged(self.team, None)
        self.assertNotIn("reviewer", cfg["models"]["roles"])
        self.assertEqual(cfg["models"]["roles"]["verifier"]["tier"], "strongest")
        _, out, _ = self.run_dispatch("T-2", "verifier")
        self.assertIn("tier=strongest", out)
        self.assertIn("effort=low", out)

    def test_unset_model_prints_line_and_exits_3(self) -> None:
        with open(self.team, "w", encoding="utf-8") as fh:
            fh.write(TEAM.replace("\nreview:", "\n    codex:\n      coding: \"\"\nreview:"))
        code, out, err = self.run_dispatch("T-3", "builder", "--platform", "codex")
        self.assertEqual(code, 3)
        self.assertIn("model=unset", out)
        self.assertIn("models.tiers.codex.coding", err)

    def test_unknown_role_exits_2(self) -> None:
        code, out, err = self.run_dispatch("T-4", "wizard")
        self.assertEqual(code, 2)
        self.assertEqual(out, "")
        self.assertIn("unknown role", err)

    def test_shell_wrapper(self) -> None:
        proc = subprocess.run(
            [os.path.join(SCRIPTS, "engine-dispatch.sh"), "T-5", "planner", "--config", self.team],
            capture_output=True, text=True, check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stdout.strip(), "T-5 planner platform=claude tier=strongest model=model-strong effort=high because planner base strongest/high")


if __name__ == "__main__":
    unittest.main()


class ScrubCheckTest(unittest.TestCase):
    SCRIPT = os.path.join(SCRIPTS, "scrub-check.sh")

    def scan(self, files: dict[str, str], deny: str | None = None) -> subprocess.CompletedProcess:
        tmp = tempfile.mkdtemp()
        for name, body in files.items():
            with open(os.path.join(tmp, name), "w", encoding="utf-8") as fh:
                fh.write(body)
        args = [self.SCRIPT, tmp]
        if deny is not None:
            deny_path = os.path.join(tempfile.mkdtemp(), "deny.txt")
            with open(deny_path, "w", encoding="utf-8") as fh:
                fh.write(deny)
            args += ["--deny", deny_path]
        return subprocess.run(args, capture_output=True, text=True, check=False)

    def test_clean_text_passes(self) -> None:
        proc = self.scan({"a.md": "Encode as UTF-8. Ticket <id> on branch <feature>--<id>.\n"})
        self.assertEqual(proc.returncode, 0, proc.stdout)

    def test_each_builtin_check_fires(self) -> None:
        # Built from parts so this file does not trip the scan it tests.
        samples = {
            "Tracker ticket ids": "see " + "ABC" + "-123",
            "Personal machine paths": "open " + "/Users" + "/sam/code",
            "Email addresses": "mail someone" + "@" + "example.org",
            "claude.ai artifact links": "https://claude" + ".ai/artifact/abc",
            "Linear workspace links": "https://linear" + ".app/acme/project/x",
            "GitHub org links": "https://github" + ".com/acme/app",
        }
        for label, text in samples.items():
            with self.subTest(label=label):
                proc = self.scan({"a.md": text + "\n"})
                self.assertEqual(proc.returncode, 1)
                self.assertIn(label, proc.stdout)

    def test_allowed_token_does_not_hide_another_id_on_the_line(self) -> None:
        proc = self.scan({"a.md": "DEMO-1 and UTF-8 next to " + "XYZ" + "-42\n"})
        self.assertEqual(proc.returncode, 1)
        self.assertIn("XYZ", proc.stdout)
        self.assertNotIn("DEMO-1", proc.stdout)

    def test_denylist_reports_location_without_echoing_the_name(self) -> None:
        proc = self.scan({"a.md": "Built for Acme Widgets.\n"}, deny="# company names\nacme widgets\n")
        self.assertEqual(proc.returncode, 1)
        self.assertIn("line 2 of the denylist", proc.stdout)
        self.assertNotIn("Acme", proc.stdout)


class EscalationTest(unittest.TestCase):
    setUp = DispatchTest.setUp
    tearDown = DispatchTest.tearDown
    run_dispatch = DispatchTest.run_dispatch

    def test_two_failed_runs_move_the_builder_up(self) -> None:
        _, once, _ = self.run_dispatch("T-1", "builder", "--failed", "1")
        self.assertIn("tier=coding model=model-code effort=high", once)
        _, twice, _ = self.run_dispatch("T-1", "builder", "--failed", "2")
        self.assertIn("tier=strongest model=model-strong effort=xhigh", twice)
        self.assertIn("2 failed runs of this brief -> strongest/xhigh", twice)

    def test_risk_alone_still_does_not_escalate(self) -> None:
        _, out, _ = self.run_dispatch("T-1", "builder", "--risk", "high")
        self.assertIn("tier=coding", out)
        self.assertNotIn("failed runs", out)

    def test_lean_does_not_lower_an_escalated_builder(self) -> None:
        with open(self.team, "w", encoding="utf-8") as fh:
            fh.write(TEAM.replace("models:\n", "models:\n  effort_level: lean\n", 1))
        _, plain, _ = self.run_dispatch("T-1", "builder")
        self.assertIn("effort=medium", plain)
        _, out, _ = self.run_dispatch("T-1", "builder", "--failed", "2")
        self.assertIn("effort=xhigh", out)
        self.assertIn("effort level lean, kept: escalated builder", out)

    def test_role_without_the_setting_ignores_failed(self) -> None:
        _, out, _ = self.run_dispatch("T-2", "verifier", "--failed", "5")
        self.assertIn("tier=coding", out)
        self.assertNotIn("failed runs", out)


def _git(cwd: str, *args: str) -> str:
    who = "t" + chr(64) + "example.invalid"  # built at run time so the scrub check sees no address
    env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL=who, GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL=who)
    proc = subprocess.run(["git", "-c", "commit.gpgsign=false", *args], cwd=cwd, env=env, capture_output=True, text=True, check=True)
    return proc.stdout.strip()


def _write(path: str, lines: int) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("".join(f"line {i}\n" for i in range(lines)))


class FileSizeTest(unittest.TestCase):
    SCRIPT = os.path.join(SCRIPTS, "engine-file-size.sh")

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = self.tmp.name
        _git(self.repo, "init", "-q", "-b", "main")
        _write(os.path.join(self.repo, "src", "small.txt"), 5)
        _write(os.path.join(self.repo, "src", "big.txt"), 30)
        _write(os.path.join(self.repo, "src", "untouched.txt"), 40)
        _git(self.repo, "add", "-A")
        _git(self.repo, "commit", "-q", "-m", "base")
        self.base = _git(self.repo, "rev-parse", "HEAD")

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def run_check(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run([self.SCRIPT, self.base, *args], cwd=self.repo, capture_output=True, text=True, check=False)

    def commit(self) -> None:
        _git(self.repo, "add", "-A")
        _git(self.repo, "commit", "-q", "-m", "change")

    def test_clean_branch_passes(self) -> None:
        _write(os.path.join(self.repo, "src", "small.txt"), 8)
        self.commit()
        proc = self.run_check("--max", "10")
        self.assertEqual((proc.returncode, proc.stdout), (0, ""), proc.stderr)

    def test_new_and_grown_files_fail_and_name_the_fix(self) -> None:
        _write(os.path.join(self.repo, "src", "small.txt"), 12)
        _write(os.path.join(self.repo, "src", "new.txt"), 11)
        self.commit()
        proc = self.run_check("--max", "10")
        self.assertEqual(proc.returncode, 1, proc.stderr)
        self.assertIn("src/small.txt lines=12 was=5 added=7 kind=grew-past fix: move the new logic into its own file", proc.stdout)
        self.assertIn("src/new.txt lines=11 was=new added=11 kind=new-over", proc.stdout)
        self.assertNotIn("untouched", proc.stdout)

    def test_file_already_over_is_listed_but_does_not_fail(self) -> None:
        _write(os.path.join(self.repo, "src", "big.txt"), 31)
        self.commit()
        proc = self.run_check("--max", "10")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("src/big.txt lines=31 was=30 added=1 kind=already-over", proc.stdout)

    def test_ignore_patterns_limit_from_config_and_off(self) -> None:
        _write(os.path.join(self.repo, "deps.lock"), 50)
        _write(os.path.join(self.repo, "src", "new.txt"), 11)
        self.commit()
        cfg = os.path.join(self.repo, "team.yaml")
        with open(cfg, "w", encoding="utf-8") as fh:
            fh.write("codebase:\n  max_file_lines: 10\n")
        proc = self.run_check("--config", cfg)
        self.assertEqual(proc.returncode, 1, proc.stderr)
        self.assertNotIn("deps.lock", proc.stdout)
        self.assertIn("src/new.txt", proc.stdout)
        self.assertEqual(self.run_check("--config", cfg, "--max", "0").returncode, 0)

    def test_bad_base_exits_2(self) -> None:
        proc = subprocess.run([self.SCRIPT, "no-such-ref"], cwd=self.repo, capture_output=True, text=True, check=False)
        self.assertEqual(proc.returncode, 2)


class WorktreeAuditTest(unittest.TestCase):
    SCRIPT = os.path.join(SCRIPTS, "engine-worktree-audit.sh")

    def test_verdicts_and_nothing_removed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            origin, repo = os.path.join(tmp, "origin.git"), os.path.join(tmp, "repo")
            _git(tmp, "init", "-q", "--bare", "-b", "main", origin)
            _git(tmp, "clone", "-q", origin, repo)
            _write(os.path.join(repo, "a.txt"), 1)
            _git(repo, "add", "-A")
            _git(repo, "commit", "-q", "-m", "base")
            _git(repo, "push", "-q", "-u", "origin", "HEAD:main")
            trees = {name: os.path.join(tmp, name) for name in ("pushed", "dirty", "local")}
            for name, path in trees.items():
                _git(repo, "worktree", "add", "-q", "-b", name, path)
            _git(trees["pushed"], "push", "-q", "-u", "origin", "pushed")
            _git(trees["dirty"], "push", "-q", "-u", "origin", "dirty")
            _write(os.path.join(trees["dirty"], "wip.txt"), 1)
            proc = subprocess.run([self.SCRIPT, "--repo", repo, "--days", "0"], capture_output=True, text=True, check=False)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            lines = proc.stdout.strip().splitlines()
            self.assertEqual(len(lines), 4)
            self.assertIn("verdict=keep:main", lines[0])
            by = {ln.split(" branch=")[1].split(" ")[0]: ln for ln in lines[1:]}
            self.assertIn("ahead=0", by["pushed"])
            self.assertTrue(by["pushed"].endswith("verdict=candidate"))
            self.assertTrue(by["dirty"].endswith("verdict=keep:dirty"))
            self.assertIn("ahead=no-upstream", by["local"])
            self.assertTrue(by["local"].endswith("verdict=keep:unpushed"))
            recent = subprocess.run([self.SCRIPT, "--repo", repo], capture_output=True, text=True, check=False)
            self.assertIn("branch=pushed dirty=0 ahead=0 age_days=0 verdict=keep:recent", recent.stdout)
            for path in trees.values():
                self.assertTrue(os.path.isdir(path))

    def test_not_a_repo_exits_2(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proc = subprocess.run([self.SCRIPT, "--repo", tmp], capture_output=True, text=True, check=False)
            self.assertEqual(proc.returncode, 2)
