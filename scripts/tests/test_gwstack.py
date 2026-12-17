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
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = tmp.name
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
            "5\t5\tExampleApp.Services/PdfTimesheet/Reader.cs",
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

    def test_departments_need_qa_but_aliases_are_optional(self) -> None:
        self.edit("departments.yaml", "room: qa", "room: code")
        self.edit("departments.yaml", "name: backend", "name: backend\n    labels: backend")
        out = self.check()[1]
        self.assertIn("QA is always a department", out)
        self.assertIn("backend labels must be a list", out)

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
        self.edit("config.yaml", "review_rounds: 4", "review_rounds: 9")
        self.assertIn("review_rounds over 6", self.check()[1])

    def test_dispatch_lines(self) -> None:
        self.assertIn("model=claude-sonnet-5-5 effort=medium", run("--repo", self.repo, "dispatch", "owner", "--department", "frontend")[1])
        self.assertIn("model=claude-opus-5-5", run("--repo", self.repo, "dispatch", "qa", "--department", "qa")[1])
        self.assertIn("model=claude-fable-5-2 effort=high", run("--repo", self.repo, "dispatch", "owner", "--escalate")[1])
        self.edit("config.yaml", "platforms: [claude]", "platforms: [claude, codex]")
        out = run("--repo", self.repo, "dispatch", "qa")[1]
        self.assertIn("platform=codex model=gpt-6.3-astra effort=high", out)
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

    def test_lead_brief_is_written(self) -> None:
        with open(os.path.join(self.repo, ".engine", "lead.md"), encoding="utf-8") as fh:
            self.assertIn("Linear (<linear project>) is your context, not your script", fh.read())

    def test_golden_playtest_scenario_needs_no_file(self) -> None:
        self.write("golden/golden.yaml", "files:\n  - scenario: finish the tutorial\n    path: [spawn, checkpoint]\n")
        code, out = self.check()
        self.assertEqual(code, 0, out)
        self.write("golden/golden.yaml", "files:\n  - scenario: finish the tutorial\n")
        self.assertIn("golden: scenario 'finish the tutorial' has no path to drive", self.check()[1])

    def test_subset_yaml_loader_reads_templates(self) -> None:
        with open(os.path.join(gwstack.TEMPLATES, "departments.yaml"), encoding="utf-8") as fh:
            text = fh.read()
        deps = gwstack._SubsetLoader(text).load()["departments"]
        self.assertNotIn("labels", deps[0])
        self.assertEqual(deps[0]["color"], "#5b8def")
        with open(os.path.join(gwstack.TEMPLATES, "config.yaml"), encoding="utf-8") as fh:
            cfg = gwstack._SubsetLoader(fh.read()).load()
        self.assertEqual(cfg["models"]["lite"]["qa"]["claude"], "claude-opus-5-5")


class SprintFlowTest(unittest.TestCase):
    """flow and strict_paths in check, commit-size, and one reused worktree per department."""

    def setUp(self) -> None:
        import subprocess
        tmp = tempfile.TemporaryDirectory(prefix="gw café ")
        self.addCleanup(tmp.cleanup)
        # Git expands Windows 8.3 aliases and resolves symlinks in the temp path.
        self.base = os.path.realpath(tmp.name)
        self.remote = os.path.join(self.base, "remote.git")
        self.repo = os.path.join(self.base, "app")
        sh = lambda *a, cwd=None: subprocess.run(list(a), cwd=cwd, check=True, capture_output=True)
        self.sh = sh
        sh("git", "init", "-q", "--bare", "-b", "main", self.remote)
        sh("git", "clone", "-q", self.remote, self.repo)
        self.git("commit", "-q", "--allow-empty", "-m", "base")
        self.git("push", "-q", "origin", "HEAD:main", "HEAD:feature/demo")
        self.assertEqual(run("--repo", self.repo, "init")[0], 0)
        path = os.path.join(self.repo, ".engine", "config.yaml")
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text.replace('feature: ""', 'feature: "feature/demo"'))

    def git(self, *a: str, repo: str | None = None) -> None:
        self.sh("git", "-C", repo or self.repo, "-c", "user.email=test", "-c", "user.name=t", *a)

    def test_flow_defaults_to_sprint_and_is_checked(self) -> None:
        cfg = gwstack.load_config(self.repo)
        self.assertEqual(cfg["flow"], "sprint")
        self.assertEqual(cfg["limits"]["commit_lines"], 150)
        self.assertEqual(gwstack.check_config({**cfg, "flow": "fast"})[0], "config: flow must be one of sprint, strict")
        self.assertIn("config: strict_paths must be a list of globs", gwstack.check_config({**cfg, "strict_paths": "src/auth"}))

    def test_commit_size(self) -> None:
        with open(os.path.join(self.repo, "app.py"), "w") as fh:
            fh.write("x = 1\n" * 200)
        self.git("add", "app.py")
        self.git("commit", "-q", "-m", "big")
        code, out = run("--repo", self.repo, "commit-size")
        self.assertEqual(code, 1, out)
        self.assertIn("200 counted lines (limit 150)", out)

    def test_worktree_is_made_once_and_reused(self) -> None:
        code, out = run("--repo", self.repo, "worktree", "ensure", "frontend")
        self.assertEqual(code, 0, out)
        self.assertIn("created", out)
        path = os.path.join(self.base, "app-gw", "frontend")
        self.assertTrue(os.path.isdir(path))
        code, out = run("--repo", self.repo, "worktree", "ensure", "frontend")
        self.assertEqual((code, out.strip()), (0, f"reused {path}"))
        self.assertEqual(run("--repo", self.repo, "worktree", "path", "lead")[1].strip(), os.path.join(self.base, "app-gw", "lead"))

    def test_worktree_refuses_unknown_slot(self) -> None:
        with self.assertRaises(SystemExit):
            run("--repo", self.repo, "worktree", "ensure", "nobody")
        with self.assertRaises(SystemExit):
            run("--repo", self.repo, "worktree", "ensure", "frontend", "--slot", "2")

    def test_prune_protects_running_and_locked_checkouts(self) -> None:
        import subprocess
        from unittest.mock import patch
        self.git("add", ".engine")
        self.git("commit", "-qm", "configured")
        self.git("push", "-q", "origin", "HEAD:feature/demo")
        active, locked, busy, spare = (os.path.join(self.base, n) for n in ("active", "blocked", "busy", "spare"))
        for path in (active, locked, busy, spare):
            self.git("worktree", "add", "-q", "--detach", path, "origin/feature/demo")
        self.git("worktree", "lock", locked)
        git = gwstack.git
        def run_git(repo, *args, **kwargs):
            if args == ("worktree", "remove", busy):
                raise subprocess.CalledProcessError(1, args, stderr="busy")
            return git(repo, *args, **kwargs)
        with patch.object(gwstack, "git", side_effect=run_git) as calls:
            self.assertEqual(run("--repo", active, "worktree", "prune")[0], 0)
            self.assertFalse(any(c.args[1:3] in (("worktree", "prune"), ("worktree", "remove"))
                                 for c in calls.call_args_list))
            code, out = run("--repo", active, "worktree", "prune", "--apply")
        self.assertEqual(code, 0, out)
        self.assertIn("locked worktree", out)
        self.assertIn("could not remove: busy", out)
        self.assertFalse(os.path.exists(spare))
        for path in (active, locked, busy):
            self.assertTrue(os.path.isdir(path), path)

    def test_prune_keeps_work_and_removes_only_on_apply(self) -> None:
        run("--repo", self.repo, "worktree", "ensure", "frontend")
        spare, dirty, unpushed = (os.path.join(self.base, n) for n in ("spare", "dirty", "unpushed"))
        for p in (spare, dirty, unpushed):
            self.git("worktree", "add", "-q", "--detach", p, "origin/feature/demo")
        with open(os.path.join(dirty, "wip.txt"), "w") as fh:
            fh.write("wip\n")
        self.git("commit", "-q", "--allow-empty", "-m", "local only", repo=unpushed)
        code, out = run("--repo", self.repo, "worktree", "prune")
        self.assertEqual(code, 0, out)
        self.assertIn(f"would remove {spare}", out)
        self.assertIn(f"keep    {dirty}  # uncommitted changes", out)
        self.assertIn(f"keep    {unpushed}  # commits not on any remote branch", out)
        self.assertIn("in use", out)
        self.assertTrue(os.path.isdir(spare))
        code, out = run("--repo", self.repo, "worktree", "prune", "--apply")
        self.assertEqual(code, 0, out)
        self.assertFalse(os.path.exists(spare))
        for p in (dirty, unpushed, os.path.join(self.base, "app-gw", "frontend")):
            self.assertTrue(os.path.isdir(p), p)


class ModesTest(unittest.TestCase):
    MODES = ["/spec <idea>", "/mock", "/ticket", "/ticket next", "/ship", "/ship fix: ...", "/sweep",
             "/sweep --report-only", "/sweep --fix", "/gwstack status", "/gwstack pause", "/gwstack dashboard"]
    OLD_WORDS = ["go", "audit", "polish", "next"]

    def test_help_prints_every_mode(self) -> None:
        code, out = run("help")
        self.assertEqual(code, 0)
        for mode in self.MODES:
            self.assertIn(f"`{mode}`", out)

    def test_help_lists_skills_and_heavy_checks(self) -> None:
        out = run("help")[1]
        for name in ("interrogate", "formal-check", "independent-audit", "use <check> on", "pipeline eval"):
            self.assertIn(name, out)
        self.assertLessEqual(len(out.splitlines()), 60)

    def test_router_routes_every_mode(self) -> None:
        with open(os.path.join(gwstack.ROOT, "skills", "gwstack", "SKILL.md"), encoding="utf-8") as fh:
            text = fh.read()
        for spell in ("spec", "mock", "ticket", "ship", "sweep"):
            self.assertIn(f"`skills/{spell}`", text)
        for word in self.OLD_WORDS + ["/gwstack status", "/gwstack pause", "/gwstack dashboard"]:
            self.assertIn(f"`{word}`", text)

    def test_swarm_size_checked(self) -> None:
        cfg = gwstack.load_config(tempfile.gettempdir() + "/no-such-repo")
        self.assertEqual(cfg["swarm"]["max_agents"], 6)
        for width in ("auto", 40):
            self.assertFalse(any("max_agents" in e for e in gwstack.check_config({**cfg, "swarm": {"max_agents": width}})))
        self.assertIn("config: swarm.max_agents must be auto or a positive integer",
                      gwstack.check_config({**cfg, "swarm": {"max_agents": 0}}))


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

    PAGES = ["README.md", "ENGINE.md", "runner/README.md"] + [
        f"skills/{d}/SKILL.md" for d in sorted(os.listdir(os.path.join(gwstack.ROOT, "skills")))
        if d.startswith("gwstack") or d in ("spec", "mock", "ticket", "ship", "sweep", "evals")]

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
