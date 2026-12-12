"""QUICKSTART.md names only files, settings and ledger findings that exist, with their real defaults.
Run: python3 -m unittest discover -s scripts/tests"""
from __future__ import annotations

import os
import re
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
from engine_config import read  # noqa: E402

with open(os.path.join(ROOT, "QUICKSTART.md"), encoding="utf-8") as _fh:
    TEXT = _fh.read()
CONFIG = read(os.path.join(ROOT, "templates", "engine", "config.yaml"))


def lookup(key: str) -> object:
    node: object = CONFIG
    for part in key.split("."):
        assert isinstance(node, dict) and part in node, key
        node = node[part]
    return node


class QuickstartTest(unittest.TestCase):
    def test_every_engine_path_exists(self) -> None:
        paths = set(re.findall(r"`((?:skills|templates|scripts)/[^`<]+)`", TEXT))
        paths |= set(re.findall(r"\]\(([\w./]+\.md)\)", TEXT))
        self.assertGreaterEqual(len(paths), 8)
        for path in paths:
            self.assertTrue(os.path.exists(os.path.join(ROOT, path)), path)

    def test_settings_exist_with_the_defaults_it_states(self) -> None:
        stated = re.findall(r"`((?:flow|cut|review|codebase)\.[\w.]+)` \((\w+)", TEXT)
        self.assertGreaterEqual(len(stated), 3)
        for key, value in stated:
            default = lookup(key)
            if value.isdigit():
                self.assertEqual(default, int(value), key)
            elif value in ("true", "false"):
                self.assertIs(default, value == "true", key)
            else:
                self.fail(f"{key}: no default stated")

    def test_ledger_findings_and_ci_jobs_are_real(self) -> None:
        with open(os.path.join(ROOT, "scripts", "engine_ledger.py"), encoding="utf-8") as fh:
            ledger = fh.read()
        kinds = re.findall(r"`([a-z]+-[a-z]+)`: ", TEXT)
        self.assertGreaterEqual(len(kinds), 3)
        for kind in kinds:
            self.assertRegex(ledger, rf"\n  {kind}\s", kind)
        with open(os.path.join(ROOT, "templates", "ci", "engine-checks.yml"), encoding="utf-8") as fh:
            ci = fh.read()
        for job in ("engine-pr-size", "engine-file-size", "engine-summary"):
            self.assertIn(f"`{job}`", TEXT)
            self.assertIn(f"\n  {job}:\n", ci)

    def test_named_commands_labels_and_headings_exist(self) -> None:
        def read(name: str) -> str:
            with open(os.path.join(ROOT, name), encoding="utf-8") as fh:
                return fh.read()
        kickoff, playbook = read("KICKOFF.md"), read("skills/coordinator-playbook/SKILL.md")
        for command in ("`Continue: <ticket> [<n> rounds]`", "`Continue: <ticket>, <direction>`", "`Stop`", "`Go`", "`status`"):
            self.assertIn(command, kickoff + playbook, command)
            self.assertIn(command, TEXT, command)
        self.assertIn("`Pause for handoff`", read("HANDOFF.md"))
        self.assertIn("`Adopt`", kickoff)
        for name in ("`Pause for handoff`", "`Adopt`"):
            self.assertIn(name, TEXT, name)
        config = read("templates/engine/config.yaml")
        for label in ("agent-ready", "agent-blocked", "needs-dev"):
            self.assertIn(f"`{label}`", TEXT)
            self.assertIn(label, config, label)
        for page in ("README.md", "docs/GUIDE.md"):
            self.assertIn("\n## Settings you will want to know\n", read(page), page)
        self.assertIn("| `flow.max_parallel_tickets` |", read("docs/GUIDE.md"))
        self.assertIn('"Settings you will want to know"', TEXT)
        state = read("templates/briefs/STATE.md")
        for heading in ("Waiting on the owner", "Ledger:"):
            self.assertIn(heading, state, heading)
            self.assertIn(f"`{heading}`", TEXT, heading)
        for commit in ("engine: add team overlay", "engine: start run <feature"):
            self.assertIn(commit, read("skills/engine-setup/SKILL.md"), commit)
            self.assertIn(f"`{commit}", TEXT, commit)

    def test_it_names_only_releases_that_contain_it(self) -> None:
        with open(os.path.join(ROOT, "CHANGELOG.md"), encoding="utf-8") as fh:
            parts = re.split(r"^## \[([^\]]+)\]", fh.read(), flags=re.M)
        sections = dict(zip(parts[1::2], parts[2::2]))
        self.assertIn("QUICKSTART.md", sections.get("v1.12.0", ""))  # the release that first shipped it
        for version in set(re.findall(r"\bv\d+\.\d+\.\d+\b", TEXT)):
            self.assertIn("QUICKSTART.md", sections.get(version, ""), version)
        self.assertIn("`git ls-tree <tag> QUICKSTART.md templates/ci/engine-checks.yml`", TEXT)

    def test_readme_links_it_once_at_the_top(self) -> None:
        with open(os.path.join(ROOT, "README.md"), encoding="utf-8") as fh:
            head = fh.read().split("\n## ", 1)[0]
        self.assertIn("[QUICKSTART.md](QUICKSTART.md)", head)

    def test_it_stays_one_page(self) -> None:
        self.assertLessEqual(len(TEXT.split()), 700)


if __name__ == "__main__":
    unittest.main()
