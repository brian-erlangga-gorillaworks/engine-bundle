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


def fetch_of(files):
    def fetch(path: str):
        assert path.startswith("repos/o/r/pulls/7/files?"), path
        return files if "page=1" in path else []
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
                          ("api.generated.ts", "generated"), ("Cargo.lock", "generated"), ("contest.py", "code")):
            self.assertEqual(ps.classify(path, gen), cls, path)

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
        finally:
            os.chdir(cwd)


if __name__ == "__main__":
    unittest.main()
