"""Tests for scripts/engine_brief_weight.py. Run: python3 -m unittest discover -s scripts/tests"""
from __future__ import annotations

import io
import os
import re
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import engine_brief_weight as bw  # noqa: E402
import engine_router_check as rc  # noqa: E402

# Words each role may load up front. A brief edit that passes one fails here: trim, or raise
# the budget in the same PR with the reason in CHANGELOG.md.
BUDGET = {
    "coordinator": 11320,   # v1.12.0: +19 for the live-preview router row (CHANGELOG)
    "bootstrap": 3600,
    "planner": 3300,
    "designer": 4700,
    "builder": 8400,
    "verifier": 8200,
    "formal-verifier": 2500,
    "auditor": 6700,
    "qa-regression": 3200,
}

DOC = """# Title
Intro words here.

## 1. One
one one

## 2. Two
two
### 2a. Inner
inner

```
## 3. Not a heading
```

## Gate 4. Four
four

## Levels
levels text
"""


class Sections(unittest.TestCase):
    def test_numbers_gates_and_words(self):
        out = bw.sections(DOC, ["2", "4", "levels"])
        self.assertIn("Intro words here.", out)
        self.assertIn("inner", out)          # a subsection goes with its section
        self.assertIn("four", out)
        self.assertIn("levels text", out)
        self.assertNotIn("one one", out)

    def test_fenced_heading_is_not_a_section(self):
        with self.assertRaises(LookupError):
            bw.sections(DOC, ["3"])

    def test_a_number_never_matches_by_prefix(self):
        with self.assertRaises(LookupError):
            bw.sections("# T\n## 10. Ten\nx\n", ["1"])

    def test_unknown_word(self):
        with self.assertRaises(LookupError):
            bw.sections(DOC, ["nope"])


class LoadLine(unittest.TestCase):
    def test_load_wins_and_ends_at_the_sentence(self):
        text = "Read `A.md`.\nEngine: x. Load: `B.md#1`, `skills/c`. Then `D.md` later.\n"
        self.assertEqual(bw.specs(bw.load_line(text)), ["B.md#1", "skills/c"])

    def test_read_fallback(self):
        self.assertEqual(bw.specs(bw.load_line("Engine: x. Read `A.md`, `b/c`.\n")), ["A.md", "b/c"])

    def test_spaces_after_hash_are_selectors(self):
        self.assertEqual(bw.specs("`skills/x#the steps,levels`"), ["skills/x#the steps,levels"])

    def test_placeholders_are_skipped(self):
        self.assertEqual(bw.specs("`<repo>`, `Ready for round N at <sha>`, `a.md`"), ["a.md"])


class Repo(unittest.TestCase):
    def test_every_role_has_a_load_line_that_resolves(self):
        for role in bw.SOURCES:
            row = bw.weigh(role, bw.ROOT, None)
            allowed = {".engine/verify/SKILL.md"}
            self.assertLessEqual(set(row["not_counted"]) - allowed, set(), role)

    def test_budgets(self):
        for role, cap in BUDGET.items():
            words = bw.weigh(role, bw.ROOT, None)["words"]
            self.assertLessEqual(words, cap, f"{role} loads {words} words, budget {cap}")

    def test_gates_and_engine_sections_named_by_loaded_files_are_loaded(self):
        # A rule a thread's own files point to must be loaded, or listed here with the reason it
        # is read on demand. This is what keeps a scoped Load line from silently losing a rule.
        on_demand = {
            ("builder", "gate 6"), ("verifier", "gate 6"),   # verify-ticket: "new push means new proof (Gate 6)", the coordinator's merge gate
            ("builder", "gate 10"), ("verifier", "gate 10"), # PRINCIPLES.md 24 cites it; correct tickets bring skills/correct with them
        }
        # A section a ROUTER.md leaf of the role loads counts as loaded: the leaf's trigger is
        # where the thread reads it (scripts/engine_router_check.py proves the leaves resolve).
        with open(os.path.join(bw.ROOT, "ROUTER.md"), encoding="utf-8") as fh:
            leaves = rc.router_leaves(fh.read())
        for role in ("builder", "verifier"):
            row = bw.weigh(role, bw.ROOT, None)
            loaded = {p["file"]: p["file"].partition("#")[2].split(",") for p in row["parts"]}
            gates = list(next(v for k, v in loaded.items() if k.startswith("gates/")))
            engine = list(next(v for k, v in loaded.items() if k.startswith("ENGINE.md")))
            for _, specs in leaves.get(role, []):
                for spec in specs:
                    path, _, sel = spec.partition("#")
                    if path.startswith("gates/"):
                        gates += sel.split(",")
                    elif path == "ENGINE.md":
                        engine += sel.split(",")
            for name in loaded:
                path = name.partition("#")[0]
                if path.startswith(("gates/", "ENGINE.md", "templates/engine/")):
                    continue
                with open(os.path.join(bw.ROOT, path), encoding="utf-8") as fh:
                    text = fh.read()
                for n in set(re.findall(r"Gate (\d+)", text)):
                    if (role, f"gate {n}") not in on_demand:
                        self.assertIn(n, gates, f"{role}: {path} names Gate {n}, which its Load line leaves out")
                for n in set(re.findall(r"ENGINE\.md`? section (\d+)", text)):
                    self.assertIn(n, engine, f"{role}: {path} names ENGINE.md section {n}, which its Load line leaves out")

    def test_engine_sections_named_by_any_role_are_loaded(self):
        for role in bw.SOURCES:
            row = bw.weigh(role, bw.ROOT, None)
            engine = next((p["file"].partition("#")[2] for p in row["parts"] if p["file"].startswith("ENGINE.md")), None)
            if engine is None or engine == "":
                continue                                   # loads the whole file
            sel = engine.split(",")
            for p in row["parts"]:
                path = p["file"].partition("#")[0]
                if path.startswith(("ENGINE.md", "templates/engine/")):
                    continue
                with open(os.path.join(bw.ROOT, path), encoding="utf-8") as fh:
                    text = fh.read()
                for n in set(re.findall(r"ENGINE\.md`? section (\d+)", text)):
                    self.assertIn(n, sel, f"{role}: {path} names ENGINE.md section {n}, which its Load line leaves out")

    def test_state_template_points_at_the_right_engine_sections(self):
        with open(os.path.join(bw.ROOT, "templates", "briefs", "STATE.md"), encoding="utf-8") as fh:
            text = fh.read()
        with open(os.path.join(bw.ROOT, "ENGINE.md"), encoding="utf-8") as fh:
            engine = fh.read()
        self.assertIn("A step this platform cannot do (`ENGINE.md` section 6)", text)
        self.assertIn("**A step a platform cannot do**", bw.sections(engine, ["6"]))

    def test_every_role_has_a_budget(self):
        self.assertEqual(set(BUDGET), set(bw.SOURCES))

    def test_product_repo_files(self):
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, ".engine", "lessons"))
            os.makedirs(os.path.join(d, ".engine", "verify"))
            for name, words in (("RULES.md", 10), ("lessons/a.md", 5), ("lessons/b.md", 5), ("verify/SKILL.md", 20)):
                with open(os.path.join(d, ".engine", name), "w") as fh:
                    fh.write("w " * words)
            row = bw.weigh("builder", bw.ROOT, d)
            self.assertEqual(row["not_counted"], [])
            files = {p["file"]: p["words"] for p in row["parts"]}
            self.assertEqual(files[os.path.join(".engine", "lessons", "a.md")], 5)
            self.assertEqual(files[os.path.join(".engine", "verify", "SKILL.md")], 20)


class Cli(unittest.TestCase):
    def run_cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = bw.main(list(args))
        return code, out.getvalue(), err.getvalue()

    def test_max(self):
        code, out, _ = self.run_cli("--role", "builder", "--max", "100")
        self.assertEqual(code, 1)
        self.assertIn("over 100 words: builder", out)
        self.assertEqual(self.run_cli("--role", "builder", "--max", "100000")[0], 0)

    def test_bad_repo(self):
        self.assertEqual(self.run_cli("--repo", "/no/such/folder")[0], 2)

    def test_bad_selector_is_input_error(self):
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, "roles"))
            with open(os.path.join(d, "roles", "coordinator.md"), "w") as fh:
                fh.write("Load: `x.md#9`.\n")
            with open(os.path.join(d, "x.md"), "w") as fh:
                fh.write("# X\n## 1. One\n")
            code, _, err = self.run_cli("--root", d, "--role", "coordinator")
        self.assertEqual(code, 2)
        self.assertIn("no section '9'", err)


if __name__ == "__main__":
    unittest.main()
