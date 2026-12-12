"""Tests for scripts/engine_router_check.py. Run: python3 -m unittest discover -s scripts/tests"""
from __future__ import annotations

import io
import json
import os
import re
import sys
import tempfile
import unittest
from contextlib import redirect_stdout

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import engine_router_check as rc  # noqa: E402

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

SKILL = """# Skill
Opening words.

## 1. Always
always words

## 2. Sometimes
sometimes words
### 2a. Inner
inner words

## Never
never words
"""

ROUTER = """# ROUTER.md
Intro.

## builder

| When | Load |
|---|---|
| A trigger the thread can see | {leaf} |
"""


def fake_root(load: str, leaf: str, baseline: list[str], skill: str = SKILL) -> str:
    """A tiny engine root. The baseline specs are frozen against SKILL (the "v1.10" text);
    `skill` is the text the check then runs on."""
    root = tempfile.mkdtemp()
    for d in ("templates/briefs", "skills/thing", "scripts"):
        os.makedirs(os.path.join(root, d), exist_ok=True)
    with open(os.path.join(root, "skills/thing/SKILL.md"), "w") as fh:
        fh.write(SKILL)
    units = sorted(set().union(*(rc.spec_units(b, root) for b in baseline)))
    with open(os.path.join(root, "skills/thing/SKILL.md"), "w") as fh:
        fh.write(skill)
    with open(os.path.join(root, "templates/briefs/BUILDER.md"), "w") as fh:
        fh.write(f"# Brief: builder\n\nLoad: {load}. Then work.\n")
    with open(os.path.join(root, "ROUTER.md"), "w") as fh:
        fh.write(ROUTER.format(leaf=leaf))
    with open(os.path.join(root, "scripts/router-baseline.json"), "w") as fh:
        json.dump({"units": {"builder": units}}, fh)
    return root


class RouterCheck(unittest.TestCase):
    def test_this_repo_passes(self):
        res = rc.check(REPO)
        self.assertEqual(res["problems"], [])
        roles = {r["role"] for r in res["roles"]}
        self.assertEqual(roles, {"builder", "verifier", "coordinator"})
        for r in res["roles"]:
            self.assertGreater(r["with_leaves"], r["core"])

    def test_core_plus_leaf_covers_the_baseline(self):
        root = fake_root("`ROUTER.md#builder`, `skills/thing#1,never`", "`skills/thing#2`", ["skills/thing"])
        self.assertEqual(rc.check(root)["problems"], [])

    def test_headings_in_code_fences_and_number_selectors(self):
        text = "# T\n## 1. One\n```\n## 2. Quoted\n```\n## 30. Thirty\n"
        self.assertEqual([t for _, _, t in rc.heads(text)], ["T", "1. One", "30. Thirty"])
        self.assertIn("1. One", rc.covered(text, ["1"]))
        with self.assertRaises(LookupError):      # "3" never falls back to "30."
            rc.covered(text, ["3"])
        with self.assertRaises(LookupError):      # nor "1" to "10." once section 1 is gone
            rc.covered("# T\n## 10. Owner commands\n", ["1"])
        with self.assertRaises(LookupError):      # a quoted heading is not a section
            rc.covered(text, ["2"])

    def test_a_lost_section_is_named(self):
        root = fake_root("`ROUTER.md#builder`, `skills/thing#1`", "`skills/thing#2`", ["skills/thing"])
        problems = rc.check(root)["problems"]
        self.assertEqual(len(problems), 1)
        self.assertIn("lost skills/thing/SKILL.md section 'Never'", problems[0])

    def test_a_subsection_goes_with_its_section(self):
        root = fake_root("`ROUTER.md#builder`, `skills/thing#1,never`", "`skills/thing#2a`", ["skills/thing"])
        problems = rc.check(root)["problems"]
        self.assertEqual(problems, ["builder: lost skills/thing/SKILL.md section '2. Sometimes' (loaded in v1.10.0; add it to the core or a leaf)"])

    def test_a_deleted_section_is_named(self):
        # The section and its Load selector both go: nothing in the core or leaves points at it any
        # more, yet the frozen baseline still names it.
        gone = SKILL.replace("## Never\nnever words\n", "")
        root = fake_root("`ROUTER.md#builder`, `skills/thing#1`", "`skills/thing#2`", ["skills/thing"], skill=gone)
        problems = rc.check(root)["problems"]
        self.assertEqual(len(problems), 1)
        self.assertIn("section 'Never' (loaded in v1.10.0) is gone from its file", problems[0])

    def test_a_heading_merged_into_a_leaf_is_named(self):
        # Only the heading line goes: its text now sits under section 2, a leaf. Still reported.
        merged = SKILL.replace("## Never\n", "")
        root = fake_root("`ROUTER.md#builder`, `skills/thing#1`", "`skills/thing#2`", ["skills/thing"], skill=merged)
        self.assertTrue(any("'Never' (loaded in v1.10.0) is gone" in p for p in rc.check(root)["problems"]))

    def test_a_new_section_is_not_a_loss(self):
        grown = SKILL + "\n## Brand new\nnew words\n"
        root = fake_root("`ROUTER.md#builder`, `skills/thing#1,never`", "`skills/thing#2`", ["skills/thing"], skill=grown)
        self.assertEqual(rc.check(root)["problems"], [])

    def test_a_leaf_with_a_missing_section_fails(self):
        root = fake_root("`ROUTER.md#builder`, `skills/thing`", "`skills/thing#9`", ["skills/thing"])
        self.assertIn("builder: leaf `skills/thing#9`: no section '9'", rc.check(root)["problems"])

    def test_a_leaf_with_a_missing_file_fails(self):
        root = fake_root("`ROUTER.md#builder`, `skills/thing`", "`skills/nothing`", ["skills/thing"])
        self.assertTrue(any("leaf `skills/nothing`" in p for p in rc.check(root)["problems"]))

    def test_a_leaf_that_loads_nothing_fails(self):
        root = fake_root("`ROUTER.md#builder`, `skills/thing`", "nothing here", ["skills/thing"])
        self.assertIn("builder: leaf 'A trigger the thread can see' loads nothing", rc.check(root)["problems"])

    def test_the_load_line_must_name_the_router(self):
        root = fake_root("`skills/thing`", "`skills/thing#2`", ["skills/thing"])
        self.assertIn("builder: its Load line does not name `ROUTER.md#builder`", rc.check(root)["problems"])

    def test_engine_paths_count_by_path(self):
        root = fake_root("`ROUTER.md#builder`, `skills/thing`", "`.engine/lessons/`", ["skills/thing", ".engine/lessons/"])
        self.assertEqual(rc.check(root)["problems"], [])
        root = fake_root("`ROUTER.md#builder`, `skills/thing`", "`skills/thing#2`", ["skills/thing", ".engine/lessons/"])
        self.assertIn("builder: lost .engine/lessons section '*' (loaded in v1.10.0; add it to the core or a leaf)", rc.check(root)["problems"])

    def test_exit_codes(self):
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(rc.main(["--root", REPO]), 0)
        self.assertIn("ok: every leaf resolves", out.getvalue())
        root = fake_root("`ROUTER.md#builder`, `skills/thing#1`", "`skills/thing#2`", ["skills/thing"])
        with redirect_stdout(io.StringIO()):
            self.assertEqual(rc.main(["--root", root]), 1)
        with redirect_stdout(io.StringIO()):
            self.assertEqual(rc.main(["--root", tempfile.mkdtemp()]), 2)

    def _mutated_repo(self, edit):
        """A copy of this repo's rule files with ROUTER.md changed by edit(text) -> text."""
        import shutil
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp)
        for name in os.listdir(REPO):
            if name in (".git", "evals", "codex"):
                continue
            src = os.path.join(REPO, name)
            (shutil.copytree if os.path.isdir(src) else shutil.copy)(src, os.path.join(tmp, name))
        path = os.path.join(tmp, "ROUTER.md")
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(edit(text))
        return tmp

    def test_a_role_with_no_router_section_fails(self):
        def drop(t):
            return re.sub(r"\n## coordinator\n.*?(?=\n## )", "\n", t, flags=re.S | re.I)
        root = self._mutated_repo(drop)
        problems = rc.check(root)["problems"]
        self.assertIn("coordinator: in router-baseline.json but has no section in ROUTER.md", problems)

    def test_dropping_the_greenfield_leaf_fails(self):
        root = self._mutated_repo(lambda t: "\n".join(l for l in t.splitlines() if "codebase-mode#greenfield" not in l))
        problems = rc.check(root)["problems"]
        self.assertTrue(any(p.startswith("builder: lost skills/codebase-mode/SKILL.md section 'Greenfield") for p in problems), problems)
        self.assertTrue(any(p.startswith("verifier: lost skills/codebase-mode/SKILL.md section 'Greenfield") for p in problems), problems)

    def test_dropping_a_coordinator_triggered_read_fails(self):
        root = self._mutated_repo(lambda t: "\n".join(l for l in t.splitlines() if "cost-usage-guard#1b" not in l))
        self.assertTrue(any("cost-usage-guard/SKILL.md section '1b." in p for p in rc.check(root)["problems"]))

    def test_dropping_a_coordinator_leaf_cut_from_its_core_fails(self):
        # Rows holding each spec are dropped; the unit is the section the check must then miss.
        for spec, unit in (("`skills/cost-usage-guard#1`", "cost-usage-guard/SKILL.md section '1. Model routing"),
                           ("`PRINCIPLES.md#architecture,verification`", "PRINCIPLES.md section 'Verification"),
                           ("`ENGINE.md#5`", "ENGINE.md section '5. Which role"),
                           ("`skills/engine-board", "engine-board/SKILL.md section 'Drift check"),
                           ("`skills/findings-log`", "findings-log/SKILL.md section 'After each merge"),
                           ("`skills/explain`", "explain/SKILL.md section 'Teach"),
                           ("`skills/bug-intake`", "bug-intake/SKILL.md section 'Who runs it"),
                           ("`skills/worktree-cleanup`", "worktree-cleanup/SKILL.md section 'When"),
                           ("`skills/review-loop-runner#2`", "review-loop-runner/SKILL.md section '2. Rounds"),
                           ("`skills/review-loop-runner#3`", "review-loop-runner/SKILL.md section '3. One PR"),
                           ("`skills/review-loop-runner#3b`", "review-loop-runner/SKILL.md section '3b. When"),
                           ("`skills/review-loop-runner#4`", "review-loop-runner/SKILL.md section '4. Triage"),
                           ("`skills/coordinator-playbook#2`", "coordinator-playbook/SKILL.md section '2. The run"),
                           ("`ENGINE.md#4`", "ENGINE.md section '4. The run"),
                           ("`skills/coordinator-playbook#4`", "coordinator-playbook/SKILL.md section '4. Drift")):
            root = self._mutated_repo(lambda t: "\n".join(l for l in t.splitlines() if spec not in l))
            problems = rc.check(root)["problems"]
            self.assertTrue(any(p.startswith("coordinator: lost") and unit in p for p in problems), (spec, problems))

    def test_dropping_a_builder_leaf_cut_from_its_core_fails(self):
        for spec, unit in (("`gates/QUALITY-GATES.md#1`", "QUALITY-GATES.md section 'Gate 1."),
                           ("`gates/QUALITY-GATES.md#3`", "QUALITY-GATES.md section 'Gate 3."),
                           ("`gates/QUALITY-GATES.md#9`", "QUALITY-GATES.md section 'Gate 9."),
                           ("`skills/comment-pass`", "comment-pass/SKILL.md section 'Keep-list"),
                           ("`skills/verify-ticket#levels`", "verify-ticket/SKILL.md section 'Levels"),
                           ("`skills/codebase-mode#file size`", "codebase-mode/SKILL.md section 'File size")):
            root = self._mutated_repo(lambda t: "\n".join(l for l in t.splitlines() if spec not in l))
            problems = rc.check(root)["problems"]
            self.assertTrue(any(p.startswith("builder: lost") and unit in p for p in problems), (spec, problems))

    def test_dropping_a_verifier_leaf_cut_from_its_core_fails(self):
        for spec, unit in (("`gates/QUALITY-GATES.md#9`", "QUALITY-GATES.md section 'Gate 9."),
                           ("`skills/verify-ticket#levels`", "verify-ticket/SKILL.md section 'Levels"),
                           ("`skills/verify-ticket#verifier's extra duties`", "verify-ticket/SKILL.md section 'Verifier's extra"),
                           ("`skills/codebase-mode#file size`", "codebase-mode/SKILL.md section 'File size")):
            root = self._mutated_repo(lambda t: "\n".join(l for l in t.splitlines() if spec not in l))
            problems = rc.check(root)["problems"]
            self.assertTrue(any(p.startswith("verifier: lost") and unit in p for p in problems), (spec, problems))

    def test_dropping_a_leaf_that_holds_moved_text_fails(self):
        for spec, role in (("pr-review-gate#2b", "verifier"), ("builder-ticket#2b", "builder"),
                           ("pr-review-gate#1a", "verifier"), ("pr-review-gate#1b", "verifier"),
                           ("pr-review-gate#2a", "verifier"), ("pr-review-gate#3b", "verifier"), ("coordinator-playbook#11", "coordinator"),
                           ("coordinator-playbook#3a", "coordinator"), ("coordinator-playbook#3b", "coordinator"),
                           ("review-loop-runner#1b", "coordinator")):
            root = self._mutated_repo(lambda t: "\n".join(l for l in t.splitlines() if spec not in l))
            problems = rc.check(root)["problems"]
            self.assertTrue(any(p.startswith(f"{role}: lost") and "moved out of a v1.10.0 section" in p for p in problems), problems)

    def test_a_table_under_another_heading_is_not_a_leaf(self):
        text = ROUTER.format(leaf="`skills/x#1`") + "\n## Leaf format\n\n| When | Load |\n|---|---|\n| example | `skills/y` |\n"
        self.assertEqual([s for _, s in rc.router_leaves(text)["builder"]], [["skills/x#1"]])


if __name__ == "__main__":
    unittest.main()
