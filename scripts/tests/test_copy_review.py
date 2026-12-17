"""Opt-in deferral must fail closed on ambiguous scope, evidence or content."""
from copy import deepcopy
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "runner"))
import gwstack_runner as runner

repair = runner.repair


class CopyReview(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.repo = Path(work.name).resolve()
        self.path = self.repo / "ui" / "heading.txt"
        self.path.parent.mkdir()
        self.cfg = runner.load_config(os.devnull)
        self.cfg.update(repo=str(self.repo), provider="codex")
        self.cfg["codex"].update(focused_repairs=True, review_repairs=True,
                                 defer_copy_review={"ui/heading.txt": "checks.3"})
        self.branch = "feature/preview"
        self.git("init", "-q", "-b", self.branch)
        self.git("config", "user.name", "Offline")
        self.git("config", "user.email", "test@example.invalid")
        self.git("config", "core.autocrlf", "false")
        self.base = self.commit("Current   listing\n")
        self.head = self.commit("Current listing\n")
        self.failure = dict(branch=self.branch, head=self.base, inputs="f"*64,
                            label="checks.3", expected=0, actual=42)
        self.proof = dict(branch=self.branch, head=self.head, inputs="f"*64,
                          checks=[dict(id="e2e", exit=0), dict(id="checks.3", exit=0)])

    def git(self, *args):
        return runner.gwstack.git(str(self.repo), *args).strip()

    def commit(self, text):
        self.path.write_bytes(text.encode())
        self.git("add", ".")
        self.git("commit", "-qm", "fixture")
        return self.git("rev-parse", "HEAD")

    def allows(self):
        return repair.defer_copy_review(self.cfg, self.branch, self.base, self.head, self.failure, self.proof)

    def test_default_and_malformed_bindings_keep_review(self):
        self.assertTrue(self.allows())
        for bad in (None, False, True, [], {}, {"**/*.txt": "checks.3"},
                    {"ui/heading.txt": "checks.1"}, {"ui/heading.txt": "checks.3", "bad": "test"},
                    {"ui/heading.txt": ["checks.3"]}):
            with self.subTest(policy=bad), patch.dict(self.cfg["codex"], defer_copy_review=bad):
                self.assertFalse(self.allows())
        self.cfg["codex"].pop("defer_copy_review")
        self.assertFalse(self.allows())

    def test_no_deferral_for_unbound_or_incomplete_evidence(self):
        for key in ("branch", "inputs", "head", "checks"):
            p = deepcopy(self.proof)
            p.pop(key)
            with self.subTest(missing=key), patch.object(self, "proof", p):
                self.assertFalse(self.allows())
        for fields in (dict(head=self.head), dict(branch="other"), dict(actual=1),
                       dict(expected=42), dict(inputs="a"*64), dict(label="e2e")):
            with patch.dict(self.failure, fields):
                self.assertFalse(self.allows())
        for checks in ([], self.proof["checks"][:1], self.proof["checks"][1:],
                       self.proof["checks"] * 2, [dict(id="e2e", exit=0), dict(id="checks.3", exit=1)]):
            with patch.dict(self.proof, checks=checks):
                self.assertFalse(self.allows())

    def test_extra_files_and_multi_commit_repairs_need_review(self):
        (self.repo / "verify.py").write_text("pass\n")
        self.head = self.commit("Current    listing\n")
        self.proof["head"] = self.head
        self.assertFalse(self.allows())
        self.base = self.head
        self.failure["head"] = self.base
        self.commit("Current   listing\n")
        self.head = self.commit("Current listing\n")
        self.proof["head"] = self.head
        self.assertFalse(self.allows())
        self.git("reset", "--quiet", "--soft", self.base)
        self.git("commit", "-qm", "one commit")
        self.head = self.git("rev-parse", "HEAD")
        self.proof["head"] = self.head
        self.assertTrue(self.allows())

    def test_mode_change_keeps_review(self):
        self.git("update-index", "--chmod=+x", "ui/heading.txt")
        self.git("commit", "--amend", "--no-edit", "-q")
        self.head = self.git("rev-parse", "HEAD")
        self.proof["head"] = self.head
        self.assertFalse(self.allows())

    def test_unavailable_diff_and_strict_or_connected_work_keep_review(self):
        with patch.object(repair.subprocess, "run", side_effect=subprocess.TimeoutExpired("git", 10)):
            self.assertFalse(self.allows())
        for options in (dict(_strict=True), dict(delivery={"enabled": True}),
                        dict(delivery={"publish_tickets": True})):
            with patch.dict(self.cfg, options):
                self.assertFalse(self.allows())
        with patch.object(runner.codex.gwstack_review, "review_config",
                          return_value={"strict_paths": ["ui/**"]}):
            self.assertFalse(self.allows())

    def test_only_canonical_composition_of_accents(self):
        self.assertTrue(repair.cosmetic_copy("Pin\u0303a colada\n", "Pi\u00f1a colada\n"))
        for before, after in (("Pin\u0303a", "Pina"), ("Pin\u0303a", "pi\u00f1a"),
                              ("Pin\u0303a  colada", "Pi\u00f1a colada"),
                              ("Pin\u0303a 2", "Pi\u00f1a 2"), ("A\u0301-B", "\u00c1-B"),
                              ("A\u0301\nB", "\u00c1\nB"), ("\u212a", "K"), ("\ufb01", "fi"),
                              ("Stra\u00dfe", "Strasse"), ("A\u0301\u200b", "\u00c1\u200b")):
            with self.subTest(before=before):
                self.assertFalse(repair.cosmetic_copy(before, after))

    def test_content_boundaries(self):
        self.assertTrue(repair.cosmetic_copy("Open  today\n", "Open today\n"))
        for before, after in (("Open today", "Open today"), ("Open today", "Open  today"),
                              ("No  refund", "Refund"), ("Gate  2", "Gate 3"), ("A  B\nC", "A B\nC"),
                              ("A\t B", "A B"), ("  A B", "A B"), ("A  B ", "A B"),
                              ("A  B", "A B\n"), ("a\x00  b", "a\x00 b"), ("a  {x}", "a {x}"),
                              ("x " * 3000 + "  end", "x " * 3000 + "end")):
            with self.subTest(before=before[:12]):
                self.assertFalse(repair.cosmetic_copy(before, after))
