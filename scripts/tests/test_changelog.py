"""CHANGELOG.md stays release notes: dated release headings and a short [Unreleased].
Run: python3 -m unittest discover -s scripts/tests"""
from __future__ import annotations

import os
import re
import subprocess
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
UNRELEASED_MAX_WORDS = 400


def sections() -> list[tuple[str, str, str]]:
    """(heading name, rest of the heading line, body) for each `## [...]` heading, in order."""
    with open(os.path.join(ROOT, "CHANGELOG.md"), encoding="utf-8") as fh:
        parts = re.split(r"^## \[([^\]]+)\](.*)$", fh.read(), flags=re.M)
    return [(parts[i], parts[i + 1], parts[i + 2]) for i in range(1, len(parts), 3)]


class ChangelogTest(unittest.TestCase):
    def test_unreleased_comes_first_and_stays_short(self) -> None:
        name, _, body = sections()[0]
        self.assertEqual(name, "Unreleased")
        words = len(body.split())
        self.assertLessEqual(
            words, UNRELEASED_MAX_WORDS,
            f"[Unreleased] is {words} words; write release notes and keep the reasoning in the PR")

    def test_every_release_heading_has_a_date(self) -> None:
        releases = [(n, rest) for n, rest, _ in sections() if n != "Unreleased"]
        self.assertTrue(releases)
        for name, rest in releases:
            self.assertRegex(name, r"^v\d+\.\d+\.\d+$")
            self.assertRegex(rest, r"^ - \d{4}-\d{2}-\d{2}$", f"{name} needs its tag date")

    def test_dates_match_the_tags(self) -> None:
        """Where the clone has the tags, each tag has a section dated the day its commit was made."""
        try:
            tags = subprocess.run(["git", "-C", ROOT, "tag", "--list", "v*"], capture_output=True,
                                  text=True, check=True).stdout.split()
        except (OSError, subprocess.CalledProcessError):
            tags = []
        if not tags:
            self.skipTest("no tags in this clone")
        dated = {n: rest[3:] for n, rest, _ in sections() if n != "Unreleased"}
        for tag in tags:
            day = subprocess.run(["git", "-C", ROOT, "log", "-1", "--format=%cs", tag], capture_output=True,
                                 text=True, check=True).stdout.strip()
            self.assertEqual(dated.get(tag), day, f"{tag} needs a section dated {day}")

    def test_releases_are_newest_first(self) -> None:
        versions = [tuple(int(x) for x in n[1:].split(".")) for n, _, _ in sections() if n != "Unreleased"]
        self.assertEqual(versions, sorted(versions, reverse=True))


if __name__ == "__main__":
    unittest.main()
