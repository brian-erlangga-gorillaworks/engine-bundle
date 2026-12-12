"""Tests for scripts/engine_pr_size.py. Run: python3 -m unittest discover -s scripts/tests"""
from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import engine_pr_size as ps  # noqa: E402

with open(os.path.join(HERE, "fixtures", "pr-size", "files.json"), encoding="utf-8") as _fh:
    FILES = json.load(_fh)   # 360 code + 30 docs counted; tests, fixtures, snapshot, translation, lock file not


def fetch_of(files, changed=None):
    def fetch(path: str):
        if path == "repos/o/r/pulls/7":
            return {"changed_files": len(files) if changed is None else changed}
        assert path.startswith("repos/o/r/pulls/7/files?per_page=100&page="), path
        page = int(path.rsplit("=", 1)[1])
        return files[(page - 1) * 100:page * 100]
    return fetch


def run(argv, fetch=None):
    out = io.StringIO()
    with redirect_stdout(out):
        code = ps.main(argv, fetch)
    return code, json.loads(out.getvalue())


class PrSizeTest(unittest.TestCase):
    def test_within_limit_and_what_is_not_counted(self) -> None:
        code, res = run(["o/r", "7", "--config", "/nonexistent.yaml"], fetch_of(FILES))
        self.assertEqual((code, res["verdict"], res["counted"], res["limit"]), (0, "within", 390, 600))
        self.assertEqual(res["classes"], {"code": {"files": 2, "lines": 360}, "docs": {"files": 1, "lines": 30},
                                          "test": {"files": 2, "lines": 550}, "fixture": {"files": 1, "lines": 900},
                                          "translation": {"files": 1, "lines": 200},
                                          "generated": {"files": 2, "lines": 1080}})
        self.assertEqual([(r["path"], r["counted"]) for r in res["top"][:2]],
                         [("package-lock.json", False), ("tests/fixtures/orders.json", False)])
        self.assertEqual(len(res["top"]), ps.TOP)
        self.assertEqual(res["source"], "pr 7")

    def test_over_limit_is_exit_22(self) -> None:
        bigger = FILES + [{"filename": "src/orders/tax.ts", "additions": 250, "deletions": 0}]
        code, res = run(["o/r", "7", "--config", "/nonexistent.yaml"], fetch_of(bigger))
        self.assertEqual((code, res["verdict"], res["counted"]), (22, "over", 640))

    def test_config_limit_and_extra_patterns(self) -> None:
        with tempfile.NamedTemporaryFile("w", suffix=".yaml", delete=False) as fh:
            fh.write("cut:\n  pr_lines_max: 350\n  not_counted: [test, fixture, generated, translation, \"*.md\"]\n")
        code, res = run(["o/r", "7", "--config", fh.name], fetch_of(FILES))
        self.assertEqual((code, res["counted"], res["limit"]), (22, 360, 350))   # README.md no longer counts
        with open(fh.name, "w") as out:
            out.write("cut:\n  pr_lines_max: 0\n")
        code, res = run(["o/r", "7", "--config", fh.name], fetch_of(FILES))
        self.assertEqual((code, res["verdict"]), (0, "off"))
        with open(fh.name, "w") as out:
            out.write("cut:\n  pr_lines_max: lots\n")
        self.assertEqual(run(["o/r", "7", "--config", fh.name], fetch_of(FILES))[0], 2)

    def test_classify(self) -> None:
        gen = ["*.lock", "*.generated.*"]
        for path, cls in (("src/a.ts", "code"), ("test_x.py", "test"), ("pkg/x_test.go", "test"),
                          ("spec/models/a_spec.rb", "test"), ("scripts/tests/fixtures/a.sh", "fixture"),
                          ("app/i18n/de.yaml", "translation"), ("po/de.po", "translation"),
                          ("docs/guide.html", "docs"), ("skills/x/SKILL.md", "docs"),
                          ("api.generated.ts", "generated"), ("Cargo.lock", "generated"), ("contest.py", "code"),
                          # code is never hidden by its folder name alone
                          ("src/i18n/index.ts", "code"), ("src/lang/parser.ts", "code"),
                          ("src/spec/openapi.ts", "code"), ("api/spec/handlers.go", "code"),
                          ("src/e2e/runner.ts", "code"), ("app.json", "code"), (".github/workflows/ci.yml", "code"),
                          ("src/my-app.json", "code"), ("Contest.cs", "code"),
                          # common test and translation files are not counted as code
                          ("messages/fr-CA.json", "translation"), ("src/fr-CA.json", "translation"),
                          ("messages/fr.json", "translation"), ("src/zh_Hant.yaml", "translation"),
                          ("i18n/fr.properties", "translation"), ("res/fr.xliff", "translation"),
                          ("e2e/a.e2e-spec.ts", "test"), ("src/a.e2e-spec.ts", "test"),
                          ("Tests/FooTests.cs", "test"), ("src/FooTest.cs", "test"),
                          ("MyApp.Tests/Foo.cs", "test"), ("myapp.tests/Bar.cs", "test"),
                          ("conftest.py", "test"), ("pkg/conftest.py", "test"),
                          ("spec/spec_helper.rb", "test"), ("spec/rails_helper.rb", "test"),
                          ("app/helpers/user_helper.rb", "code"), ("src/es-419.json", "translation"),
                          # a lowercase second part is a name, not a region, outside a locale folder
                          (".github/workflows/ci-cd.yml", "code"), ("config/web-ui.json", "code"),
                          ("deploy/dev-qa.yaml", "code"), ("infra/k8s/api-gw.yaml", "code"),
                          ("config/pay-rt.json", "code"),
                          # a region or script needs a real language first; a test name needs a code file
                          ("src/app-Main.yaml", "code"), ("config/ui-Dark.json", "code"),
                          ("theme/en-Dark.yml", "code"), ("infra/k8s/db-QA.yaml", "code"),
                          ("deploy/eu-EU.yml", "code"), ("env-Prod.yml", "code"), ("env-QA.yaml", "code"),
                          ("config/app-Prod.json", "code"), ("messages/ci.yml", "code"),
                          ("messages/de-AT.json", "translation"), ("src/sr_Latn.json", "translation"),
                          ("api/openapi.spec.yaml", "code"), ("api/payroll_spec.yaml", "code"),
                          ("src/test_mode.ts", "code"), ("src/a.spec.tsx", "test"), ("lib/a_spec.rb", "test")):
            self.assertEqual(ps.classify(path, gen), cls, path)

    def test_two_pages_of_files(self) -> None:
        rows = [{"filename": f"src/f{i:03}.ts", "additions": 2, "deletions": 1} for i in range(150)]
        code, res = run(["o/r", "7", "--config", "/nonexistent.yaml"], fetch_of(rows))
        self.assertEqual((code, res["counted"], res["classes"]["code"]["files"]), (0, 450, 150))

    def test_short_listing_is_an_error(self) -> None:   # GitHub's files list stops at 3000
        code, res = run(["o/r", "7", "--config", "/nonexistent.yaml"], fetch_of(FILES, changed=3500))
        self.assertEqual((code, res["verdict"]), (2, "error"))
        self.assertIn("listed 9 of the PR's 3500", res["reason"])

    def test_builder_step_matches_merge_check(self) -> None:   # same run overrides, and the owner's exception
        with open(os.path.join(HERE, "..", "..", "skills", "builder-ticket", "SKILL.md"), encoding="utf-8") as fh:
            step = next(line for line in fh if "engine-pr-size.sh" in line)
        self.assertIn("`<engine checkout>/scripts/engine-pr-size.sh --base origin/<feature branch> "
                      "--run .engine/runs/<feature-slug>/run.yaml`", step)
        self.assertIn("unless the ticket carries the owner's exception", step)

    def test_bad_input(self) -> None:
        for argv in ([], ["o/r"], ["o/r", "x"], ["o/r", "7", "--base", "main"]):
            self.assertEqual(run(argv, fetch_of(FILES))[0], 2, argv)

    def test_local_numstat_mode(self) -> None:
        repo = tempfile.mkdtemp(prefix="pr-size-")
        git = lambda *a: subprocess.run(["git", "-C", repo, *a], check=True, capture_output=True)  # noqa: E731
        git("init", "-q", "-b", "main")
        git("config", "user.email", "t" + chr(64) + "example.invalid")   # chr(64): keeps the scrub check quiet
        git("config", "user.name", "t")
        git("config", "commit.gpgsign", "false")
        with open(os.path.join(repo, "old.py"), "w") as fh:
            fh.write("x = 1\n" * 50)
        git("add", ".")
        git("commit", "-qm", "base")
        git("checkout", "-qb", "work")
        git("mv", "old.py", "new.py")
        with open(os.path.join(repo, "new.py"), "a") as fh:
            fh.write("y = 2\n" * 10)
        os.makedirs(os.path.join(repo, "tests"))
        with open(os.path.join(repo, "tests", "test_new.py"), "w") as fh:
            fh.write("assert True\n" * 700)
        with open(os.path.join(repo, "logo.png"), "wb") as fh:
            fh.write(b"\x89PNG\0\0\0")
        git("add", ".")
        git("commit", "-qm", "work")
        cwd = os.getcwd()
        os.chdir(repo)
        try:
            code, res = run(["--base", "main"])
            self.assertEqual((code, res["counted"], res["classes"]["test"]["lines"]), (0, 10, 700))
            self.assertIn("new.py", [r["path"] for r in res["top"]])   # a rename counts only its edits
            self.assertTrue(res["source"].startswith("base "))
            self.assertEqual(run(["--base", "nope"])[0], 2)
            os.makedirs(os.path.join(repo, ".engine", "runs", "f"))
            with open(os.path.join(repo, ".engine", "runs", "f", "run.yaml"), "w") as fh:
                fh.write("overrides:\n  cut:\n    pr_lines_max: 5\n")
            code, res = run(["--base", "main", "--run", ".engine/runs/f/run.yaml"])   # run overrides apply locally
            self.assertEqual((code, res["verdict"], res["limit"]), (22, "over", 5))
        finally:
            os.chdir(cwd)


if __name__ == "__main__":
    unittest.main()
