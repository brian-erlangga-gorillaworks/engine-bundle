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
        self.assertEqual(subset["review"]["round_cap"], 9)
        self.assertEqual(subset["ui"]["viewports"], [1440, 390])
        self.assertEqual(subset["flow"]["ticket_branch"], "{feature}--{ticket}")
        self.assertEqual(subset["models"]["roles"]["verifier"]["raise_when"], ["high-risk", "lines-over-400"])
        self.assertEqual(subset["models"]["tiers"]["claude"]["design"], "claude-opus-5-5")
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


class ProfileTest(unittest.TestCase):
    """profile: lite lays templates/engine/profiles/lite.yaml over the team config, under run overrides."""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.team = os.path.join(self.tmp.name, "config.yaml")
        self.run = os.path.join(self.tmp.name, "run.yaml")
        # A team config copied from the template spells out every key: the preset must still win.
        with open(self.team, "w", encoding="utf-8") as fh:
            fh.write(TEAM + "flow:\n  max_parallel_tickets: 10\n")

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def write_run(self, text: str) -> None:
        with open(self.run, "w", encoding="utf-8") as fh:
            fh.write(text)

    def dispatch(self, *args: str) -> str:
        out = io.StringIO()
        with redirect_stdout(out), redirect_stderr(io.StringIO()):
            code = engine_dispatch.main([*args, "--config", self.team, "--run", self.run])
        self.assertEqual(code, 0)
        return out.getvalue()

    def test_preset_parses_the_same_without_pyyaml(self) -> None:
        with open(engine_config.profile_path("lite"), encoding="utf-8") as fh:
            text = fh.read()
        subset = engine_config._SubsetLoader(text).load()
        self.assertEqual(subset["verify"]["comments"], "off")
        if engine_config.yaml is not None:
            self.assertEqual(subset, engine_config.yaml.safe_load(text))

    def test_full_is_the_default_and_changes_nothing(self) -> None:
        cfg = engine_config.load_merged(self.team, None)
        self.assertEqual(cfg["profile"], "full")
        self.assertEqual(cfg["review"]["round_cap"], 2)
        self.assertEqual(cfg["models"]["roles"]["builder"]["tier"], "coding")

    def test_lite_from_run_beats_team_and_loses_to_run_overrides(self) -> None:
        self.write_run("overrides:\n  profile: lite\n  flow:\n    heartbeat_minutes: 45\n")
        cfg = engine_config.load_merged(self.team, self.run)
        self.assertEqual(cfg["profile"], "lite")
        self.assertEqual(cfg["review"]["round_cap"], 3)                  # over the team's 2
        self.assertEqual(cfg["flow"]["max_parallel_tickets"], 4)         # over the team's 10
        self.assertEqual(cfg["flow"]["heartbeat_minutes"], 45)           # the run's own override wins
        self.assertTrue(cfg["models"]["roles"]["verifier"]["cross_family"])  # deep merge keeps other keys
        self.assertEqual(cfg["models"]["tiers"]["claude"]["coding"], "model-code")  # tiers are the team's

    def test_lite_from_team_and_run_can_turn_it_off(self) -> None:
        with open(self.team, "a", encoding="utf-8") as fh:
            fh.write("profile: lite\n")
        self.assertEqual(engine_config.load_merged(self.team, None)["review"]["round_cap"], 3)
        self.write_run("overrides:\n  profile: full\n")
        self.assertEqual(engine_config.load_merged(self.team, self.run)["review"]["round_cap"], 2)

    def test_lite_keeps_every_team_verify_check(self) -> None:
        with open(self.team, "a", encoding="utf-8") as fh:
            fh.write("profile: lite\nverify:\n  formal: required\n  fuzz: checkpoint\n  property_ui: true\n")
        with open(self.team, encoding="utf-8") as fh:
            text = fh.read().replace("  round_cap: 2\n", "  round_cap: 2\n  full_rereview_lines: 0\n")
        with open(self.team, "w", encoding="utf-8") as fh:
            fh.write(text)
        cfg = engine_config.load_merged(self.team, None)
        self.assertEqual(cfg["review"]["full_rereview_lines"], 0)   # every round full stays full
        verify = cfg["verify"]
        self.assertEqual((verify["formal"], verify["fuzz"], verify["property_ui"]), ("required", "checkpoint", True))
        with open(engine_config.profile_path("lite"), encoding="utf-8") as fh:
            preset = engine_config.load_yaml(fh.read())
        self.assertEqual(set(preset["verify"]), {"comments"})       # lite never loosens a merge check

    def test_unknown_profile_is_refused(self) -> None:
        self.write_run("overrides:\n  profile: cheap\n")
        with self.assertRaises(ValueError):
            engine_config.load_merged(self.team, self.run)
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            self.assertEqual(engine_dispatch.main(["T-1", "builder", "--config", self.team, "--run", self.run]), 2)

    def test_lite_dispatch_lines(self) -> None:
        self.write_run("overrides:\n  profile: lite\n")
        fast = engine_config.load_merged(None, None)["models"]["tiers"]["claude"]["fast"]
        self.assertIn(f"tier=fast model={fast} effort=medium", self.dispatch("T-1", "builder", "--lines", "500"))
        self.assertIn(f"tier=fast model={fast} effort=medium", self.dispatch("T-1", "verifier", "--lines", "200"))
        # High-risk keeps an Opus-tier verifier at high effort; so does a large PR (effort only).
        self.assertIn("tier=deep model=claude-opus-5-5 effort=high", self.dispatch("T-1", "verifier", "--risk", "high"))
        self.assertIn("tier=fast", self.dispatch("T-1", "verifier", "--lines", "500"))
        self.assertIn("effort=high", self.dispatch("T-1", "verifier", "--lines", "500"))
        # Risk alone never moves a builder; one failed fix does.
        self.assertIn("tier=fast", self.dispatch("T-1", "builder", "--risk", "high"))
        self.assertIn("tier=escalate model=claude-opus-5-5 effort=high", self.dispatch("T-1", "builder", "--failed", "1"))
        # Codex: Sol is the Opus-class slot; Astra only for the one escalation; 6.3 nowhere
        tiers = engine_config.load_merged(None, None)["models"]["tiers"]["codex"]
        self.assertEqual((tiers["deep"], tiers["escalate"]), ("gpt-6.2-sol", "gpt-6.2-astra"))
        self.assertNotIn("gpt-6.3-astra", tiers.values())
        roles = engine_config.load_merged(self.team, self.run)["models"]["roles"]
        self.assertEqual({roles[r]["tier"] for r in ("coordinator", "planner", "auditor", "designer", "formal-verifier")}, {"coding"})
        self.assertEqual(roles["planner"]["effort"], "high")                  # deep merge keeps the effort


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

    def test_small_normal_risk_builder_uses_fast_tier(self) -> None:
        _, small, _ = self.run_dispatch("T-1", "builder", "--lines", "150")
        self.assertIn("tier=fast model=claude-sonnet-5-5 effort=medium", small)
        self.assertIn("150 lines, not high-risk -> fast/medium", small)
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

    def test_old_design_mockups_key_is_migrated(self) -> None:
        self.assertEqual(engine_config.load_merged(self.team, None)["design"]["source"], "po")
        for value, source in (("false", "off"), ("true", "po")):
            with open(self.team, "w", encoding="utf-8") as fh:
                fh.write(TEAM + f"\ndesign:\n  mockups: {value}\n")
            cfg = engine_config.load_merged(self.team, None)
            self.assertNotIn("mockups", cfg["design"])
            self.assertEqual(cfg["design"]["source"], source)
        with open(self.team, "w", encoding="utf-8") as fh:
            fh.write(TEAM + "\ndesign:\n  mockups: false\n  source: designer\n")
        self.assertEqual(engine_config.load_merged(self.team, None)["design"]["source"], "designer")

    def test_old_parallel_threads_key_is_migrated(self) -> None:
        self.assertEqual(engine_config.load_merged(self.team, None)["flow"]["max_parallel_tickets"], 10)
        for threads, tickets in (("4", 2), ("5", 2), ("1", 1), ("0", 1)):
            with open(self.team, "w", encoding="utf-8") as fh:
                fh.write(TEAM + f"\nflow:\n  max_parallel_threads: {threads}\n")
            cfg = engine_config.load_merged(self.team, None)
            self.assertNotIn("max_parallel_threads", cfg["flow"])
            self.assertEqual(cfg["flow"]["max_parallel_tickets"], tickets)
        with open(self.team, "w", encoding="utf-8") as fh:
            fh.write(TEAM + "\nflow:\n  max_parallel_threads: 4\n  max_parallel_tickets: 3\n")
        self.assertEqual(engine_config.load_merged(self.team, None)["flow"]["max_parallel_tickets"], 3)

    def test_unset_model_prints_line_and_exits_3(self) -> None:
        code, out, err = self.run_dispatch("T-3", "builder", "--platform", "gemini")
        self.assertEqual(code, 3)
        self.assertIn("model=unset", out)
        self.assertIn("models.tiers.gemini.coding", err)

    def test_an_empty_v1_0_tier_means_the_engine_default(self) -> None:
        with open(self.team, "w", encoding="utf-8") as fh:
            fh.write(TEAM.replace("\nreview:", "\n    codex:\n      coding: \"\"\nreview:"))
        code, out, err = self.run_dispatch("T-3", "builder", "--platform", "codex")
        self.assertEqual(code, 0, err)
        self.assertIn("model=gpt-6.2-sol", out)
        with open(self.team, "w", encoding="utf-8") as fh:      # whitespace only is empty too
            fh.write(TEAM.replace("\nreview:", "\n    codex:\n      coding: \"  \"\nreview:"))
        code, out, err = self.run_dispatch("T-3", "builder", "--platform", "codex")
        self.assertEqual(code, 0, err)
        self.assertIn("model=gpt-6.2-sol", out)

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

    def test_old_overlay_builder_line_still_escalates_and_zero_turns_it_off(self) -> None:
        old_line = "  roles:\n    builder: { tier: coding, effort: high, small_tier: fast, small_effort: medium, small_lines_max: 150 }\n"
        with open(self.team, "w", encoding="utf-8") as fh:
            fh.write(TEAM.replace("models:\n", "models:\n" + old_line, 1))
        _, out, _ = self.run_dispatch("T-1", "builder", "--failed", "2")
        self.assertIn("tier=strongest", out)
        with open(self.team, "w", encoding="utf-8") as fh:
            fh.write(TEAM.replace("models:\n", "models:\n" + old_line.replace(" }", ", escalate_after_failures: 0 }"), 1))
        _, off, _ = self.run_dispatch("T-1", "builder", "--failed", "9")
        self.assertIn("tier=coding model=model-code effort=high", off)

    def test_quoted_zero_is_off_and_a_non_number_exits_2(self) -> None:
        line = '  roles:\n    builder: { tier: coding, effort: high, escalate_after_failures: "0" }\n'
        with open(self.team, "w", encoding="utf-8") as fh:
            fh.write(TEAM.replace("models:\n", "models:\n" + line, 1))
        _, out, _ = self.run_dispatch("T-1", "builder")
        self.assertIn("tier=coding model=model-code effort=high", out)
        with open(self.team, "w", encoding="utf-8") as fh:
            fh.write(TEAM.replace("models:\n", "models:\n" + line.replace('"0"', "soon"), 1))
        code, _, err = self.run_dispatch("T-1", "builder", "--failed", "2")
        self.assertEqual(code, 2)
        self.assertIn("must be a whole number", err)

    def test_negative_numbers_exit_2(self) -> None:
        code, _, err = self.run_dispatch("T-1", "builder", "--failed", "-1")
        self.assertEqual(code, 2)
        self.assertIn("--failed must be 0 or more", err)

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
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertRegex(proc.stdout, r"^engine-file-size: 0 new over 10, 0 already over, base [0-9a-f]{7}, head [0-9a-f]+\n$")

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

    def test_odd_names_are_not_skipped(self) -> None:
        for name in ("caf\u00e9.txt", "sp ace.txt", "ta\tb.txt", 'qu"ote.txt'):
            _write(os.path.join(self.repo, "src", name), 11)
        self.commit()
        proc = self.run_check("--max", "10")
        self.assertEqual(proc.returncode, 1, proc.stderr)
        for name in ("caf\u00e9.txt", "sp ace.txt", "ta\tb.txt", 'qu"ote.txt'):
            self.assertIn(f"src/{name} lines=11 was=new", proc.stdout)
        self.assertIn("engine-file-size: 4 new over 10, 0 already over", proc.stdout)

    def test_names_git_reads_as_patterns_are_plain_names(self) -> None:
        for name in (":colon.txt", "glob*[x].txt", "[id].txt"):
            _write(os.path.join(self.repo, "src", name), 11)
        self.commit()
        proc = self.run_check("--max", "10")
        self.assertEqual(proc.returncode, 1, proc.stderr)
        for name in (":colon.txt", "glob*[x].txt", "[id].txt"):
            self.assertIn(f"src/{name} lines=11 was=new added=11 kind=new-over", proc.stdout)

    def test_a_name_that_is_not_utf8_does_not_end_the_check(self) -> None:
        with open(os.path.join(os.fsencode(self.repo), b"src", b"caf\xe9.txt"), "w", encoding="utf-8") as fh:
            fh.write("x\n" * 11)
        self.commit()
        proc = subprocess.run([self.SCRIPT, self.base, "--max", "10"], cwd=self.repo, capture_output=True, check=False)
        self.assertEqual(proc.returncode, 1, proc.stderr)
        self.assertIn(b"src/caf\xe9.txt lines=11 was=new", proc.stdout)

    def test_an_ignore_pattern_matches_the_file_name_not_a_folder(self) -> None:
        _write(os.path.join(self.repo, "a.min.dir", "logic.txt"), 11)
        _write(os.path.join(self.repo, "src", "app.min.js"), 11)
        self.commit()
        proc = self.run_check("--max", "10")
        self.assertIn("a.min.dir/logic.txt lines=11", proc.stdout)
        self.assertNotIn("app.min.js", proc.stdout)

    def test_a_moved_file_is_compared_with_its_old_path(self) -> None:
        _git(self.repo, "mv", "src/big.txt", "src/moved.txt")
        with open(os.path.join(self.repo, "src", "moved.txt"), "a", encoding="utf-8") as fh:
            fh.write("one more\n")
        self.commit()
        proc = self.run_check("--max", "10")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("src/moved.txt lines=31 was=30 added=1 kind=already-over", proc.stdout)

    def test_wrong_config_types_exit_2(self) -> None:
        cfg = os.path.join(self.repo, "team.yaml")
        for body in ('codebase:\n  file_lines_ignore: "*.txt"\n', "codebase:\n  max_file_lines: true\n"):
            with open(cfg, "w", encoding="utf-8") as fh:
                fh.write(body)
            self.assertEqual(self.run_check("--config", cfg).returncode, 2, body)

    def test_symlinks_and_submodules_are_skipped(self) -> None:
        sub = self.tmp.name + "-sub"
        os.makedirs(sub)
        try:
            _git(sub, "init", "-q", "-b", "main")
            _write(os.path.join(sub, "s.txt"), 50)
            _git(sub, "add", "-A")
            _git(sub, "commit", "-q", "-m", "sub")
            _git(self.repo, "-c", "protocol.file.allow=always", "submodule", "add", "-q", sub, "sm")
            os.symlink("big.txt", os.path.join(self.repo, "src", "link.txt"))
            self.commit()
            proc = self.run_check("--max", "10")
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertIn("engine-file-size: 0 new over 10, 0 already over", proc.stdout)
        finally:
            subprocess.run(["rm", "-rf", sub], check=True)

    def test_team_config_is_found_from_a_subfolder_and_a_missing_run_file_exits_2(self) -> None:
        os.makedirs(os.path.join(self.repo, ".engine"))
        with open(os.path.join(self.repo, ".engine", "config.yaml"), "w", encoding="utf-8") as fh:
            fh.write("codebase:\n  max_file_lines: 10\n")
        _write(os.path.join(self.repo, "src", "new.txt"), 11)
        self.commit()
        proc = subprocess.run([self.SCRIPT, self.base], cwd=os.path.join(self.repo, "src"), capture_output=True, text=True, check=False)
        self.assertEqual(proc.returncode, 1, proc.stderr)
        self.assertIn("engine-file-size: 1 new over 10", proc.stdout)
        missing = self.run_check("--run", ".engine/runs/nope/run.yaml")
        self.assertEqual(missing.returncode, 2)
        self.assertIn("no such run file", missing.stderr)

    def test_bad_base_exits_2_and_says_what_to_do(self) -> None:
        proc = subprocess.run([self.SCRIPT, "no-such-ref"], cwd=self.repo, capture_output=True, text=True, check=False)
        self.assertEqual(proc.returncode, 2)
        self.assertIn("fetch the feature branch and pass it as origin/<branch>", proc.stderr)


class WorktreeAuditTest(unittest.TestCase):
    SCRIPT = os.path.join(SCRIPTS, "engine-worktree-audit.sh")

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        tmp = self.tmp.name
        origin, self.repo = os.path.join(tmp, "origin.git"), os.path.join(tmp, "repo")
        _git(tmp, "init", "-q", "--bare", "-b", "main", origin)
        _git(tmp, "clone", "-q", origin, self.repo)
        _write(os.path.join(self.repo, "a.txt"), 1)
        with open(os.path.join(self.repo, ".gitignore"), "w", encoding="utf-8") as fh:
            fh.write("local.env\n")
        _git(self.repo, "add", "-A")
        _git(self.repo, "commit", "-q", "-m", "base")
        _git(self.repo, "push", "-q", "-u", "origin", "HEAD:main")

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def add(self, name: str, *extra: str) -> str:
        path = os.path.join(self.tmp.name, name)
        _git(self.repo, "worktree", "add", "-q", *extra, path)
        return path

    def audit(self, *args: str) -> dict[str, str]:
        proc = subprocess.run([self.SCRIPT, "--repo", self.repo, *args], capture_output=True, text=True, check=False)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return {os.path.basename(ln.split(" branch=")[0]): ln for ln in proc.stdout.strip().splitlines()}

    def test_verdicts_and_nothing_removed(self) -> None:
        pushed = self.add("pushed", "-b", "pushed")
        _git(pushed, "push", "-q", "-u", "origin", "pushed")
        dirty = self.add("dirty", "-b", "dirty")
        _write(os.path.join(dirty, "wip.txt"), 1)
        ignored = self.add("ignored", "-b", "ignored")
        _write(os.path.join(ignored, "local.env"), 1)
        local = self.add("local", "-b", "local")
        _write(os.path.join(local, "b.txt"), 1)
        _git(local, "add", "-A")
        _git(local, "commit", "-q", "-m", "local only")
        detached = self.add("detached", "--detach")
        gone = self.add("gone", "-b", "gone")
        subprocess.run(["rm", "-rf", gone], check=True)

        by = self.audit("--days", "0")
        self.assertEqual(len(by), 7)
        self.assertTrue(by["repo"].endswith("verdict=keep:main"))
        self.assertTrue(by["pushed"].endswith("dirty=0 ignored=0 unpushed=0 age_days=0 verdict=candidate"))
        self.assertTrue(by["dirty"].endswith("verdict=keep:dirty"))
        self.assertIn("dirty=0 ignored=1", by["ignored"])
        self.assertTrue(by["ignored"].endswith("verdict=keep:ignored-files"))
        self.assertIn("unpushed=1", by["local"])
        self.assertTrue(by["local"].endswith("verdict=keep:unpushed"))
        self.assertIn("branch=detached", by["detached"])
        self.assertTrue(by["detached"].endswith("verdict=candidate"))
        self.assertTrue(by["gone"].endswith("verdict=missing"))
        self.assertTrue(self.audit()["pushed"].endswith("verdict=keep:recent"))
        for path in (pushed, dirty, ignored, local, detached):
            self.assertTrue(os.path.isdir(path))

    def test_hidden_untracked_files_still_keep_a_worktree(self) -> None:
        _git(self.repo, "config", "status.showUntrackedFiles", "no")
        dirty = self.add("dirty", "-b", "dirty")
        _git(dirty, "push", "-q", "-u", "origin", "dirty")
        _write(os.path.join(dirty, "wip.txt"), 1)
        ignored = self.add("ignored", "-b", "ignored")
        _git(ignored, "push", "-q", "-u", "origin", "ignored")
        _write(os.path.join(ignored, "local.env"), 1)
        by = self.audit("--days", "0")
        self.assertTrue(by["dirty"].endswith("verdict=keep:dirty"), by["dirty"])
        self.assertTrue(by["ignored"].endswith("verdict=keep:ignored-files"), by["ignored"])
        proc = subprocess.run(["git", "-c", "status.showUntrackedFiles=normal", "worktree", "remove", dirty],
                              cwd=self.repo, capture_output=True, text=True, check=False)
        self.assertNotEqual(proc.returncode, 0)
        self.assertTrue(os.path.isfile(os.path.join(dirty, "wip.txt")))

    def test_a_fresh_checkout_of_an_old_commit_is_recent(self) -> None:
        when = "2020-01-01T00:00:00"
        env = dict(os.environ, GIT_AUTHOR_DATE=when, GIT_COMMITTER_DATE=when)
        who = "t" + chr(64) + "example.invalid"
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=" + who, "-c", "commit.gpgsign=false", "commit", "-q",
                        "--allow-empty", "-m", "old"], cwd=self.repo, env=env, check=True)
        _git(self.repo, "push", "-q", "origin", "HEAD:main")
        self.add("old", "--detach")
        self.assertTrue(self.audit()["old"].endswith("verdict=keep:recent"))

    def test_an_unreadable_worktree_is_never_a_candidate(self) -> None:
        broken = self.add("broken", "-b", "broken")
        _git(broken, "push", "-q", "-u", "origin", "broken")
        git_dir = _git(broken, "rev-parse", "--absolute-git-dir")
        with open(os.path.join(git_dir, "index"), "w", encoding="utf-8") as fh:
            fh.write("not an index")
        self.assertTrue(self.audit("--days", "0")["broken"].endswith("dirty=? ignored=? unpushed=? age_days=? verdict=keep:unreadable"))

    def test_locked_and_merged_branches(self) -> None:
        locked = self.add("locked", "-b", "locked")
        _git(self.repo, "worktree", "lock", locked)
        merged = self.add("merged", "-b", "merged")
        _git(merged, "push", "-q", "-u", "origin", "merged")
        _git(self.repo, "push", "-q", "origin", "--delete", "merged")
        _git(self.repo, "fetch", "-q", "--prune")
        by = self.audit("--days", "0")
        self.assertTrue(by["locked"].endswith("verdict=keep:locked"))
        self.assertTrue(by["merged"].endswith("unpushed=0 age_days=0 verdict=candidate"))

    def test_not_a_repo_exits_2(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proc = subprocess.run([self.SCRIPT, "--repo", tmp], capture_output=True, text=True, check=False)
            self.assertEqual(proc.returncode, 2)
