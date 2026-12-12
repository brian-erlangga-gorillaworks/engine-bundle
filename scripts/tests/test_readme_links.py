"""README.md and docs/GUIDE.md: every link, heading anchor and engine path they name exists.
Run: python3 -m unittest discover -s scripts/tests"""
from __future__ import annotations

import os
import re
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
PAGES = ("README.md", "QUICKSTART.md", "docs/GUIDE.md")


def read(name: str) -> str:
    with open(os.path.join(ROOT, name), encoding="utf-8") as fh:
        return fh.read()


def anchors(text: str) -> set[str]:
    """GitHub's heading ids: lower case, punctuation dropped, spaces to hyphens."""
    heads = re.findall(r"^#+ (.+)$", text, flags=re.M)
    return {re.sub(r"[^\w\- ]", "", h.strip().lower()).replace(" ", "-") for h in heads}


class ReadmeLinksTest(unittest.TestCase):
    def test_links_and_anchors_resolve(self) -> None:
        checked = 0
        for page in PAGES:
            base = os.path.dirname(page)
            for target in re.findall(r"\]\(([^)\s]+)\)", read(page)):
                if target.startswith("http"):
                    continue
                path, _, anchor = target.partition("#")
                full = os.path.normpath(os.path.join(base, path)) if path else page
                self.assertTrue(os.path.exists(os.path.join(ROOT, full)), f"{page}: {target}")
                if anchor:
                    self.assertIn(anchor, anchors(read(full)), f"{page}: {target}")
                checked += 1
        self.assertGreaterEqual(checked, 15)

    def test_engine_paths_exist(self) -> None:
        for page in ("README.md", "QUICKSTART.md", "docs/GUIDE.md"):
            for path in re.findall(r"`((?:skills|scripts|templates|board|examples)/[\w./-]+)", read(page)):
                self.assertTrue(os.path.exists(os.path.join(ROOT, path)), f"{page}: {path}")

    def test_readme_stays_an_entry_page(self) -> None:
        self.assertLessEqual(len(read("README.md").split()), 1500)


if __name__ == "__main__":
    unittest.main()
