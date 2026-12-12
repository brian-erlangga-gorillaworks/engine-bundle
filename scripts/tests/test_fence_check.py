"""Tests for scripts/engine_fence_check.py. Run: python3 -m unittest discover -s scripts/tests"""
from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import engine_fence_check as fc  # noqa: E402

LOOP = """## Goal
Fix the lint warnings in the timesheet import screens.

## Loop
Type: chore
Repo: demo/app, base feature/import
Scope fence: {fence}
{extra}Verify: V1
Design: none, a clean-up
Hard stops: none
"""


def ticket(fence: str, extra: str = "", shared: str = "") -> str:
    return LOOP.format(fence=fence, extra=extra) + (f"\nShared contract: {shared}\n" if shared else "")


def run(description: str, files: list[str], *extra: str) -> tuple[int, str, str]:
    with tempfile.TemporaryDirectory() as tmp:
        issue = os.path.join(tmp, "DEMO-9.md")
        with open(issue, "w", encoding="utf-8") as fh:
            fh.write(description)
        lst = os.path.join(tmp, "files.txt")
        with open(lst, "w", encoding="utf-8") as fh:
            fh.write("\n".join(files) + "\n")
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = fc.main([issue, "--files", lst, *extra])
    return code, out.getvalue(), err.getvalue()


class FenceCheckTest(unittest.TestCase):
    def test_a_lint_ticket_that_spills_into_other_screens_is_caught(self):
        files = [f"web/src/features/import/f{i}.tsx" for i in range(3)] + \
                [f"web/src/features/vms/v{i}.tsx" for i in range(40)] + ["web/src/shared/ui/Button.tsx"]
        code, out, _ = run(ticket("`web/src/features/import/`"), files)
        self.assertEqual(code, 1)
        self.assertEqual(sum(1 for l in out.splitlines() if l.startswith("outside fence: ")), 41)
        self.assertIn("44 files changed, 41 outside the fence", out)

    def test_inside_the_fence_passes(self):
        code, out, _ = run(ticket("`web/src/features/import/`, hook: `web/src/app/routes.ts`, the import route"),
                           ["web/src/features/import/a.ts", "web/src/app/routes.ts"])
        self.assertEqual(code, 0, out)

    def test_a_folder_without_a_slash_is_a_prefix_not_a_partial_name(self):
        code, out, _ = run(ticket("`web/src/import`"), ["web/src/import/a.ts", "web/src/import-old/b.ts"])
        self.assertEqual(code, 1)
        self.assertIn("outside fence: web/src/import-old/b.ts", out)
        self.assertNotIn("web/src/import/a.ts", out)          # the folder's own files are inside
        for fence in ("`./payroll/`", "`/payroll/`", "`././payroll/a.py`"):   # a leading ./ or / is the repo root
            self.assertEqual(run(ticket(fence), ["payroll/a.py"])[0], 0, fence)
        code, out, _ = run(ticket("`web/src/import/`"), ["web/src/import/a.ts", "web/src/import-old/b.ts"])
        self.assertEqual(code, 1)
        self.assertIn("outside fence: web/src/import-old/b.ts", out)

    def test_globs_bare_paths_and_list_fences(self):
        fence = "\n- `web/src/**/*.test.ts`\n- `web/src/features/import/`\n- `package.json`"
        code, out, _ = run(ticket(fence), ["web/src/a/b.test.ts", "web/src/features/import/x.ts", "package.json"])
        self.assertEqual(code, 0, out)

    def test_the_ticket_can_allow_more_but_a_shared_changes_row_cannot(self):
        files = ["web/src/features/import/a.ts", "web/src/shared/format.ts", "web/src/shared/dates.ts",
                 ".engine/runs/import/shared-changes/DEMO-9.md", ".engine/feature-map/import.md",
                 ".engine/runs/import/shared-changes/DEMO-8.md"]
        code, out, _ = run(ticket("`web/src/features/import/`", extra="Outside fence allowed: `web/src/shared/format.ts`, the rounding fix\n"), files)
        self.assertEqual(code, 1)
        self.assertEqual([l for l in out.splitlines() if l.startswith("outside")],
                         ["outside fence: web/src/shared/dates.ts", "outside fence: .engine/runs/import/shared-changes/DEMO-8.md"])
        # A Shared contract line allows nothing: the contract's files go on the allow line.
        code, out, _ = run(ticket("`web/src/features/import/`", shared="yes"), ["web/src/shared/dates.ts"])
        self.assertEqual(code, 1, out)

    def test_brownfield_items_written_whole_in_backticks(self):
        fence = ("`src/import/new.py`, `hook: src/app/routes.py, register the route`, "
                 "`change: src/pay/rate.py, the overtime rate`, `fix: src/pay/round.py`")
        code, out, _ = run(ticket(fence), ["src/import/new.py", "src/app/routes.py", "src/pay/rate.py", "src/pay/round.py"])
        self.assertEqual(code, 0, out)
        code, out, _ = run(ticket("`fix: src/pay/rate.py, the rounding`"), ["src/pay/rate.py", "src/pay/other.py"])
        self.assertEqual(code, 1)
        self.assertIn("outside fence: src/pay/other.py", out)

    def test_reasons_on_the_allow_line_never_widen_it(self):
        extra = "Outside fence allowed: `package.json`, because the lockfile and src/db/schema.sql need it\n"
        code, out, _ = run(ticket("`src/import/`", extra=extra, shared="none; the types in src/types.ts stay the same"),
                           ["package.json", "src/db/schema.sql", "src/types.ts"])
        self.assertEqual(code, 1)
        self.assertEqual(sorted(l for l in out.splitlines() if l.startswith("outside")),
                         ["outside fence: src/db/schema.sql", "outside fence: src/types.ts"])
        self.assertEqual(run(ticket("`src/import/`", extra="Outside fence allowed: none\n"), ["src/import/a.py"])[0], 0)

    def test_globs_stay_in_one_folder_and_double_star_spans_folders(self):
        cases = [("`src/**/*.py`", "src/a.py", 0), ("`src/**/*.py`", "src/x/y/a.py", 0), ("`**/*.py`", "a.py", 0),
                 ("`*.md`", "docs/x.md", 1), ("`*.md`", "x.md", 0), ("`src/*/index.ts`", "src/a/b/index.ts", 1),
                 ("`src/a?b.py`", "src/axb.py", 0), ("`src/a?b.py`", "src/a/b.py", 1)]
        for fence, path, want in cases:
            self.assertEqual(run(ticket(fence), [path])[0], want, (fence, path))

    def test_every_whole_repo_pattern_is_refused(self):
        for fence in ("`*/**`", "`?*`", "`**/*`", "`./`", "`/`", "`**/*.*`"):
            self.assertEqual(run(ticket(fence), ["a.ts"])[0], 2, fence)
        # The allow line cannot hold the repo either: that would let any spill through.
        code, _, err = run(ticket("`web/src/features/import/`", extra="Outside fence allowed: `**` (the lint fixer)\n"),
                           ["web/src/features/vms/v1.tsx"])
        self.assertEqual(code, 2)
        self.assertIn("Outside fence allowed", err)

    def test_a_file_glob_never_allows_a_folder_it_happens_to_match(self):
        self.assertFalse(fc.allows("*.*", ".github/workflows/ci.yml"))
        self.assertFalse(fc.allows("docs.*", "docs.old/secret.md"))
        self.assertTrue(fc.allows("src/*/", "src/a/b.py"))
        self.assertFalse(fc.allows("src/*/", "src/b.py"))

    def test_the_ticket_id_comes_from_the_flag_or_the_file_name(self):
        with tempfile.TemporaryDirectory() as tmp:
            issue = os.path.join(tmp, "scratch-ticket.md")
            with open(issue, "w", encoding="utf-8") as fh:
                fh.write(ticket("`src/import/`"))
            lst = os.path.join(tmp, "files.txt")
            with open(lst, "w", encoding="utf-8") as fh:
                fh.write(".engine/runs/r1/shared-changes/DEMO-7.md\n")
            with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                self.assertEqual(fc.main([issue, "--files", lst]), 2)
                self.assertEqual(fc.main([issue, "--files", lst, "--ticket", "DEMO-7"]), 0)

    def test_prose_on_a_fence_line_with_code_spans_never_widens_it(self):
        code, out, _ = run(ticket("`src/pay/rate.py` only; nothing else under src/"), ["src/auth/login.py"])
        self.assertEqual(code, 1, out)
        self.assertEqual(run(ticket("`src/pay/`, not web/ (other features)"), ["web/app.ts"])[0], 2)
        # A fence with no code span names nothing, so its "never" can't widen it: the planner fixes it.
        self.assertEqual(run(ticket("web/src/features/import/ only; never web/src/shared/"), ["web/src/shared/B.tsx"])[0], 2)

    def test_an_excluded_path_is_written_with_a_bang(self):
        fence = "`web/src/`, `!web/src/shared/`"
        self.assertEqual(run(ticket(fence), ["web/src/a.ts"])[0], 0)
        code, out, _ = run(ticket(fence), ["web/src/a.ts", "web/src/shared/b.ts"])
        self.assertEqual(code, 1)
        self.assertIn("outside fence: web/src/shared/b.ts", out)
        # Only the allow line lets an excluded file back in.
        allow = "Outside fence allowed: `web/src/shared/b.ts`, the one export it needs\n"
        self.assertEqual(run(ticket(fence, extra=allow), ["web/src/a.ts", "web/src/shared/b.ts"])[0], 0)
        # An exclusion never names a path: a fence of exclusions only names nothing.
        self.assertEqual(run(ticket("`!web/src/shared/`"), ["a.ts"])[0], 2)
        self.assertEqual(fc.entries(fc.coded("`a/`, `! b/`, `hook:`")), (["a/"], ["b/"]))

    def test_keep_out_words_on_the_fence_line_are_bad_input(self):
        spill = ["web/src/features/import/a.tsx", "web/src/shared/ui/Button.tsx"]
        for words in ("only, never", "; not", "(except", ", excluding", ", don't touch", ", avoid"):
            code, _, err = run(ticket(f"`web/src/features/import/` {words} `web/src/shared/`"), spill)
            self.assertEqual(code, 2, words)
            self.assertIn("`!path`", err)
        # Naming words that merely sound like it are fine.
        for fence in ("`web/src/features/import/` and the one hook outside the folder: `web/src/app/routes.ts`",
                      "`src/pay/`, without the UI, and the API route `src/api/pay.ts`",
                      "`src/notebook/`, `src/another/`", "the knot parser `src/knot/`"):
            self.assertEqual(run(ticket(fence), [])[0], 0, fence)

    def test_bad_arguments_are_bad_input(self):
        with tempfile.TemporaryDirectory() as tmp:
            issue = os.path.join(tmp, "DEMO-9.md")
            with open(issue, "w", encoding="utf-8") as fh:
                fh.write(ticket("`src/import/`"))
            for argv in ([issue, "--bse", "origin/x"], [issue, "--base", "a", "--files", issue], [issue]):
                with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                    self.assertEqual(fc.main(argv), 2, argv)

    def test_a_loop_quoted_in_a_code_block_is_not_the_loop(self):
        desc = "## Notes\n```\n## Loop\nScope fence: `**`\n```\n" + ticket("`src/import/`")
        self.assertEqual(run(desc, ["src/import/a.py"])[0], 0)

    def test_bad_fences_are_bad_input(self):
        for fence in ("the import screens", "`*`", "`.`", "`**`", "`*/**`"):
            code, _, err = run(ticket(fence), ["a.ts"])
            self.assertEqual(code, 2, fence)
            self.assertIn("planner", err)
        code, _, err = run("## Loop\nType: chore\n", ["a.ts"])
        self.assertEqual(code, 2)

    def test_git_diff_leaves_out_a_merge_in_and_counts_both_sides_of_a_rename(self):
        with tempfile.TemporaryDirectory() as repo:
            def git(*a):
                subprocess.run(["git", "-C", repo, *a], check=True, capture_output=True)
            git("init", "-q", "-b", "feature")
            git("config", "user.email", "fixture")
            git("config", "user.name", "fixture")
            os.makedirs(os.path.join(repo, "src/import"))
            os.makedirs(os.path.join(repo, "src/vms"))
            for p in ("src/import/a.ts", "src/vms/old.ts"):
                with open(os.path.join(repo, p), "w") as fh:
                    fh.write("x\n")
            git("add", ".")
            git("commit", "-qm", "base")
            git("checkout", "-qb", "ticket")
            with open(os.path.join(repo, "src/import/a.ts"), "w") as fh:
                fh.write("y\n")
            git("commit", "-qam", "ticket work")
            git("checkout", "-q", "feature")
            with open(os.path.join(repo, "src/vms/other.ts"), "w") as fh:
                fh.write("z\n")
            git("add", ".")
            git("commit", "-qm", "another ticket")
            git("checkout", "-q", "ticket")
            git("merge", "-q", "--no-edit", "feature")
            issue = os.path.join(repo, "..", os.path.basename(repo) + "-DEMO-9.md")
            with open(issue, "w") as fh:
                fh.write(ticket("`src/import/`"))
            try:
                out = io.StringIO()
                with redirect_stdout(out):
                    self.assertEqual(fc.main([issue, "--base", "feature", "--repo", repo, "--ticket", "DEMO-9"]), 0, out.getvalue())
                # The feature branch moves on after the merge-in: the three dots still leave its files out.
                git("checkout", "-q", "feature")
                with open(os.path.join(repo, "src/vms/later.ts"), "w") as fh:
                    fh.write("w\n")
                git("add", ".")
                git("commit", "-qm", "a later ticket")
                git("checkout", "-q", "ticket")
                out = io.StringIO()
                with redirect_stdout(out):
                    self.assertEqual(fc.main([issue, "--base", "feature", "--repo", repo, "--ticket", "DEMO-9"]), 0, out.getvalue())
                git("mv", "src/vms/old.ts", "src/import/old.ts")
                git("commit", "-qm", "move a vms file into the fence")
                out = io.StringIO()
                with redirect_stdout(out):
                    self.assertEqual(fc.main([issue, "--base", "feature", "--repo", repo, "--ticket", "DEMO-9", "--json"]), 1)
                self.assertEqual(json.loads(out.getvalue())["outside"], ["src/vms/old.ts"])
            finally:
                os.remove(issue)

    def test_a_v2_ticket_may_add_its_properties(self):
        files = ["web/src/features/import/Review.tsx", ".engine/verify/properties.ts", ".engine/feature-map/import.md"]
        code, out, _ = run(ticket("`web/src/features/import/`", extra="Outside fence allowed: none\n"), files)
        self.assertEqual(code, 0, out)
        # The rest of the harness needs the allow line, which the planner writes for the first UI ticket.
        files = [".engine/verify/ui-check.mjs", "package.json", "package-lock.json"]
        code, out, _ = run(ticket("`web/src/features/import/`"), files)
        self.assertEqual((code, out.count("outside fence: ")), (1, 3))
        extra = "Outside fence allowed: `.engine/verify/`, `package.json`, `package-lock.json` (axe-core)\n"
        self.assertEqual(run(ticket("`web/src/features/import/`", extra=extra), files)[0], 0)

    def test_only_the_tickets_own_shared_changes_file_is_free(self):
        files = [".engine/runs/r/shared-changes/DEMO-9.md", ".engine/runs/r/notes/DEMO-9.md",
                 ".engine/runs/r/shared-changes/DEMO-9.md.d/x.sh", ".engine/runs/r/shared-changes/DEMO-10.md"]
        code, out, _ = run(ticket("`src/import/`"), files)
        self.assertEqual(code, 1)
        self.assertEqual(sorted(l[len("outside fence: "):] for l in out.splitlines() if l.startswith("outside")), sorted(files[1:]))

    def test_a_new_item_names_its_path(self):
        self.assertEqual(run(ticket("`new: src/import/parse.py, the parser`"), ["src/import/parse.py"])[0], 0)

    def test_a_ticket_saved_as_json_and_a_bad_base(self):
        with tempfile.TemporaryDirectory() as tmp:
            for i, data in enumerate(({"identifier": "DEMO-9", "description": ticket("`src/import/`")},
                                      {"issue": {"identifier": "DEMO-9", "description": ticket("`src/import/`")}})):
                path = os.path.join(tmp, f"t{i}.json")
                with open(path, "w", encoding="utf-8") as fh:
                    json.dump(data, fh)
                lst = os.path.join(tmp, "files.txt")
                with open(lst, "w", encoding="utf-8") as fh:
                    fh.write("src/import/a.py\nsrc/vms/b.py\n.engine/runs/r/shared-changes/DEMO-9.md\n")
                out = io.StringIO()
                with redirect_stdout(out):
                    self.assertEqual(fc.main([path, "--files", lst, "--json"]), 1)
                got = json.loads(out.getvalue())
                self.assertEqual((got["ticket"], got["outside"]), ("DEMO-9", ["src/vms/b.py"]))
            # A base that git can't resolve is bad input, never "0 files changed".
            subprocess.run(["git", "init", "-q", tmp], check=True)
            err = io.StringIO()
            with redirect_stdout(io.StringIO()), redirect_stderr(err):
                self.assertEqual(fc.main([path, "--base", "origin/no-such-branch", "--repo", tmp]), 2)
            self.assertIn("failed", err.getvalue())

    def test_ready_check_blocks_a_fence_that_names_nothing(self):
        import engine_ready_check as rc
        miss = rc.check({"labels": [], "description": ticket("the whole front end"), "priority": 2,
                         "milestone": "M1", "id": "DEMO-9"}, {"ui": "ui", "bug": "bug"})[1]
        self.assertIn("loop-scope-fence", [p for p, _, _ in miss])


if __name__ == "__main__":
    unittest.main()
