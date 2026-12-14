"""scripts/gwstack.py: init, check, dispatch, status and hours.
Run: python3 -m unittest discover -s scripts/tests"""
from __future__ import annotations

import contextlib
import datetime as dt
import io
import json
import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import gwstack  # noqa: E402

PLAN = """# Plan: demo

## Milestone 0: walking skeleton
Upload, see, save.

| Id | Title | Department | Blocked by | State | PR |
|---|---|---|---|---|---|
| T1 | Save endpoint | backend | | todo | |
| T2 | Upload screen | frontend | T1 | todo | |

## Milestone 1: errors shown

| Id | Title | Department | Blocked by | State | PR |
|---|---|---|---|---|---|
| T3 | Error banner | frontend | T2 | todo | |

## Follow-ups
| T9 | not a ticket row | nowhere | | | |
"""


def run(*args: str) -> tuple[int, str]:
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        code = gwstack.main(list(args))
    return code, out.getvalue()


class GwstackTest(unittest.TestCase):
    def setUp(self) -> None:
        self.repo = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.repo)
        self.assertEqual(run("--repo", self.repo, "init")[0], 0)
        self.write("plan.md", PLAN)
        self.write("golden/files/sample-01.pdf", "synthetic sample")

    def write(self, name: str, text: str) -> None:
        with open(os.path.join(self.repo, ".engine", name), "w", encoding="utf-8") as fh:
            fh.write(text)

    def edit(self, name: str, old: str, new: str) -> None:
        path = os.path.join(self.repo, ".engine", name)
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
        self.assertIn(old, text)
        self.write(name, text.replace(old, new))

    def check(self) -> tuple[int, str]:
        return run("--repo", self.repo, "check")

    def test_templates_pass_check(self) -> None:
        code, out = self.check()
        self.assertEqual(code, 0, out)

    def test_init_never_overwrites(self) -> None:
        self.write("config.yaml", "version: 2\nmode: full\n")
        code, out = run("--repo", self.repo, "init")
        self.assertEqual(code, 0)
        self.assertIn("kept", out)
        self.assertEqual(gwstack.load_config(self.repo)["mode"], "full")

    def test_no_ticket_cap(self) -> None:
        rows = "".join(f"| T{n} | Piece {n} | backend | | todo | |\n" for n in range(10, 80))
        self.write("plan.md", PLAN.replace("| T3 | Error banner | frontend | T2 | todo | |\n", "| T3 | Error banner | frontend | T2 | todo | |\n" + rows))
        self.assertEqual(self.check()[0], 0)

    def test_counted_lines_skip_tests_and_generated(self) -> None:
        numstat = "\n".join([
            "120\t30\tsrc/api/import.ts",
            "200\t0\tsrc/api/import.test.ts",
            "80\t0\ttests/test_reader.py",
            "40\t2\te2e/pdf-import.spec.ts",
            "900\t900\tpackage-lock.json",
            "10\t0\tsrc/locales/fr.json",
            "-\t-\tdocs/sample.pdf",
            "5\t5\tFBO.Services/PdfTimesheet/Reader.cs",
        ])
        self.assertEqual(gwstack.counted_lines(numstat), (160, 2132))

    def test_pr_size_on_a_git_repo(self) -> None:
        import subprocess
        git = lambda *a: subprocess.run(["git", "-C", self.repo, *a], check=True, capture_output=True)
        git("init", "-q", "-b", "main")
        git("-c", "user.email=test", "-c", "user.name=t", "commit", "-q", "--allow-empty", "-m", "base")
        git("checkout", "-q", "-b", "work")
        with open(os.path.join(self.repo, "app.py"), "w") as fh:
            fh.write("x = 1\n" * 700)
        git("add", "app.py")
        git("-c", "user.email=test", "-c", "user.name=t", "commit", "-q", "-m", "big")
        code, out = run("--repo", self.repo, "pr-size", "--base", "main")
        self.assertEqual(code, 1)
        self.assertIn("700 counted lines", out)
        self.assertIn("split it", out)

    def test_plan_needs_milestone_zero(self) -> None:
        self.write("plan.md", PLAN.replace("## Milestone 0", "## Milestone 2"))
        self.assertIn("milestone 0", self.check()[1])

    def test_plan_unknown_department_and_follow_ups_ignored(self) -> None:
        self.write("plan.md", PLAN.replace("| T3 | Error banner | frontend", "| T3 | Error banner | mobile"))
        out = self.check()[1]
        self.assertIn("T3 department 'mobile'", out)
        self.assertNotIn("T9", out)

    def test_departments_need_qa_and_own_label(self) -> None:
        self.edit("departments.yaml", "room: qa", "room: code")
        self.edit("departments.yaml", "labels: [department:backend]", "labels: [backend]")
        out = self.check()[1]
        self.assertIn("QA is always a department", out)
        self.assertIn("backend labels must include department:backend", out)

    def test_lite_mode_caps_building_departments(self) -> None:
        extra = "  - name: data\n    room: data\n    labels: [department:data]\n"
        path = os.path.join(self.repo, ".engine", "departments.yaml")
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(extra)
        self.assertIn("3 building departments; lite mode allows 2", self.check()[1])
        self.edit("config.yaml", "mode: lite", "mode: full")
        self.assertEqual(self.check()[0], 0)

    def test_parallel_capped(self) -> None:
        self.edit("departments.yaml", "parallel: 1", "parallel: 5")
        self.assertIn("frontend parallel must be 1 to 3", self.check()[1])

    def test_review_rounds_capped(self) -> None:
        self.edit("config.yaml", "review_rounds: 2", "review_rounds: 9")
        self.assertIn("review_rounds over 3", self.check()[1])

    def test_dispatch_lines(self) -> None:
        self.assertIn("model=claude-sonnet-5-5 effort=medium", run("--repo", self.repo, "dispatch", "owner", "--department", "frontend")[1])
        self.assertIn("model=claude-opus-5-5", run("--repo", self.repo, "dispatch", "qa", "--department", "qa")[1])
        self.assertIn("model=claude-fable-5-2 effort=high", run("--repo", self.repo, "dispatch", "owner", "--escalate")[1])
        self.edit("config.yaml", "platforms: [claude]", "platforms: [claude, codex]")
        out = run("--repo", self.repo, "dispatch", "qa")[1]
        self.assertIn("platform=codex model=gpt-6.2-sol", out)
        self.assertIn("other platform", out)

    def test_status_agent_ticket_run(self) -> None:
        self.assertEqual(run("--repo", self.repo, "status", "agent", "fe-1", "--role", "owner", "--department", "frontend", "--ticket", "T2")[0], 0)
        self.assertEqual(run("--repo", self.repo, "status", "ticket", "T2", "--state", "in_review", "--round", "1")[0], 0)
        self.assertEqual(run("--repo", self.repo, "status", "agent", "fe-1", "--state", "done")[0], 0)
        self.assertEqual(run("--repo", self.repo, "status", "followup", "Rename the button", "--ticket", "T2")[0], 0)
        status = gwstack.load_status(self.repo)
        agent = status["agents"][0]
        self.assertEqual((agent["role"], agent["state"], agent["ticket"]), ("owner", "done", "T2"))
        self.assertTrue(agent["updated_at"].endswith("Z"))
        self.assertEqual(status["tickets"][0]["round"], 1)
        self.assertEqual(status["followups"][0]["ticket"], "T2")
        self.assertEqual(self.check()[0], 0)

    def test_status_rejects_bad_values(self) -> None:
        self.assertEqual(run("--repo", self.repo, "status", "agent", "fe-1", "--role", "builder")[0], 1)
        with self.assertRaises(SystemExit):
            run("--repo", self.repo, "status", "agent", "Frontend Agent", "--role", "owner")
        self.assertEqual(run("--repo", self.repo, "status", "run", "--state", "stopped")[0], 1)
        self.assertEqual(run("--repo", self.repo, "status", "run", "--state", "stopped", "--stop-reason", "no merge for 2 hours")[0], 0)

    def test_hours_today(self) -> None:
        at = dt.datetime(2026, 12, 14, 12, 0, tzinfo=dt.timezone.utc)
        status = {"agents": [
            {"id": "a", "state": "working", "started_at": "2026-12-14T10:00:00Z", "updated_at": "2026-12-14T11:00:00Z"},
            {"id": "b", "state": "done", "started_at": "2026-12-13T23:00:00Z", "updated_at": "2026-12-14T01:30:00Z"},
            {"id": "c", "state": "done", "started_at": "2026-12-13T01:00:00Z", "updated_at": "2026-12-13T02:00:00Z"},
        ]}
        self.assertEqual(gwstack.agent_hours_today(status, at), 3.5)

    def test_golden_file_must_exist_and_real_files_stay_ignored(self) -> None:
        os.remove(os.path.join(self.repo, ".engine", "golden", "files", "sample-01.pdf"))
        self.assertIn("files/sample-01.pdf is listed but not", self.check()[1])
        self.edit("golden/golden.yaml", "file: files/sample-01.pdf", "file: sample-01.pdf")
        self.write("golden/sample-01.pdf", "%PDF")
        self.assertIn("real file outside the gitignored folder", self.check()[1])
        self.edit("golden/golden.yaml", "real: true", "real: false")
        self.assertEqual(self.check()[0], 0)

    def test_subset_yaml_loader_reads_templates(self) -> None:
        with open(os.path.join(gwstack.TEMPLATES, "departments.yaml"), encoding="utf-8") as fh:
            text = fh.read()
        deps = gwstack._SubsetLoader(text).load()["departments"]
        self.assertEqual(deps[0]["labels"], ["department:frontend"])
        self.assertEqual(deps[0]["color"], "#5b8def")
        with open(os.path.join(gwstack.TEMPLATES, "config.yaml"), encoding="utf-8") as fh:
            cfg = gwstack._SubsetLoader(fh.read()).load()
        self.assertEqual(cfg["models"]["lite"]["qa"]["claude"], "claude-opus-5-5")


class ScanV1Test(unittest.TestCase):
    def test_lists_v1_files_and_keeps_harness(self) -> None:
        repo = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, repo)
        for d in (".engine/runs/pdf", ".engine/verify", ".engine/lessons"):
            os.makedirs(os.path.join(repo, d))
        with open(os.path.join(repo, ".engine", "config.yaml"), "w") as fh:
            fh.write("profile: lite\n")
        code, out = run("--repo", repo, "scan-v1")
        self.assertEqual(code, 0)
        self.assertIn("remove .engine/config.yaml", out)
        self.assertIn("remove .engine/runs", out)
        self.assertIn("keep   .engine/verify", out)
        self.assertNotIn("CONTRACT", out)

    def test_v2_repo_is_clean(self) -> None:
        repo = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, repo)
        run("--repo", repo, "init")
        self.assertIn("no gwstack v1 files", run("--repo", repo, "scan-v1")[1])


class AliasTest(unittest.TestCase):
    def test_bstack_script_still_runs(self) -> None:
        import subprocess
        repo = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, repo)
        script = os.path.join(gwstack.ROOT, "scripts", "bstack.py")
        out = subprocess.run([sys.executable, script, "--repo", repo, "init"], capture_output=True, text=True)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertTrue(os.path.exists(os.path.join(repo, ".engine", "config.yaml")))

    def test_bstack_skill_points_to_gwstack(self) -> None:
        with open(os.path.join(gwstack.ROOT, "skills", "bstack", "SKILL.md"), encoding="utf-8") as fh:
            self.assertIn("skills/gwstack/SKILL.md", fh.read())


class DocsLinksTest(unittest.TestCase):
    """Every engine path named in backticks or links in the core pages exists."""

    PAGES = ["README.md", "ENGINE.md"] + [f"skills/{d}/SKILL.md" for d in sorted(os.listdir(os.path.join(gwstack.ROOT, "skills"))) if d.startswith("gwstack")]

    def test_paths_exist(self) -> None:
        import re
        for page in self.PAGES:
            with open(os.path.join(gwstack.ROOT, page), encoding="utf-8") as fh:
                text = fh.read()
            for path in re.findall(r"`((?:skills|scripts|templates|board)/[A-Za-z0-9_./-]+)`", text):
                self.assertTrue(os.path.exists(os.path.join(gwstack.ROOT, path.rstrip("/"))), f"{page}: {path}")
            for target in re.findall(r"\]\(([^)\s#]+)", text):
                if not target.startswith("http"):
                    full = os.path.normpath(os.path.join(os.path.dirname(page), target))
                    self.assertTrue(os.path.exists(os.path.join(gwstack.ROOT, full)), f"{page}: {target}")


if __name__ == "__main__":
    unittest.main()
