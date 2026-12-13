"""Exercise the explicit local Studio proof feed."""
from __future__ import annotations

import json
from pathlib import Path, PureWindowsPath
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from engine_studio_proofs import MAX_BYTES, MAX_ROWS, ProofFeedError, load_proofs


BASE = {"title": "Build receipt", "kind": "build", "issue": "DEMO-42",
        "revision": "0123456789abcdef", "status": "proven"}
GITHUB_HOST = "github.com"
LINEAR_HOST = "linear.app"
REPO_LINK = f"https://{GITHUB_HOST}/example/repository"
ISSUE_LINK = f"https://{LINEAR_HOST}/example/issue/{BASE['issue']}"
EXAMPLE_EMAIL = "demo" + "@" + "example.invalid"
EXAMPLE_PATH = str(PureWindowsPath("C:/", "Users", "example", "proof.png"))


class StudioProofsTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "owner-proof.json"

    def read(self, rows):
        self.path.write_text(json.dumps(rows), encoding="utf-8")
        return load_proofs(self.path)

    def test_reads_explicit_metadata_with_all_statuses_and_keeps_order(self):
        first = {**BASE, "url": f"{REPO_LINK}/actions/runs/52/job/601#step:2:13"}
        second = {**BASE, "title": "Vérification du flux", "kind": "ui-workflow",
                  "status": "pending", "revision": "candidate-2"}
        third = {**BASE, "kind": "persisted-result", "status": "failed", "url": None}
        self.assertEqual(self.read([first, second, third]), [first, {**second, "url": None}, third])
        self.assertEqual(self.read([]), [])

    def test_accepts_repo_local_proof_without_an_issue(self):
        proof = {"title": "Keyboard workflow", "kind": "ui-workflow",
                 "revision": BASE["revision"], "status": "proven"}
        commit_url = f"{REPO_LINK}/commit/{proof['revision']}"
        self.assertEqual(self.read([proof]), [{**proof, "issue": "", "url": None}])
        self.assertEqual(self.read([{**proof, "url": commit_url}]),
                         [{**proof, "issue": "", "url": commit_url}])
        for local_proof in (proof, {**proof, "issue": ""}):
            with self.assertRaisesRegex(ProofFeedError, "unapproved evidence URL"):
                self.read([{**local_proof, "url": ISSUE_LINK}])

    def test_accepts_approved_evidence_links(self):
        for url in (
            f"{REPO_LINK}/pull/9#issuecomment-23",
            f"{REPO_LINK}/pull/9/checks",
            f"{REPO_LINK}/commit/{BASE['revision']}",
            f"{ISSUE_LINK}/run-proof#comment-00000000-0000-0000-0000-000000000001",
        ):
            with self.subTest(url=url):
                self.assertEqual(self.read([{**BASE, "url": url}])[0]["url"], url)

    def test_rejects_links_outside_the_approved_evidence_routes(self):
        for url in (
            f"https://{GITHUB_HOST}.evil.invalid/example/repository/pull/9",
            f"https://{GITHUB_HOST}@evil.invalid/example/repository/pull/9",
            f"https://{GITHUB_HOST}:443/example/repository/pull/9",
            f"http://{GITHUB_HOST}/example/repository/pull/9",
            f"//{GITHUB_HOST}/example/repository/pull/9",
            "data:image/png,image",
            "file:///private/proof.png",
            f"{REPO_LINK}/blob/main/proof.png",
            f"{REPO_LINK}/actions/runs/52/artifacts/9",
            f"https://{GITHUB_HOST}/example/../pull/9",
            f"{REPO_LINK}/pull/9?next=https://evil.invalid",
            f"{REPO_LINK}/pull/9#javascript:evil",
            f"{REPO_LINK}/pull/9\n",
            f"https://{LINEAR_HOST}/example/issue/DEMO-43/unrelated-issue",
            f"{ISSUE_LINK}/%2e%2e",
        ):
            with self.subTest(url=url):
                with self.assertRaisesRegex(ProofFeedError, "unapproved evidence URL"):
                    self.read([{**BASE, "url": url}])

    def test_rejects_invalid_rows_without_echoing_private_contents(self):
        for invalid in (
            {**BASE, "html": "<video>"},
            {**BASE, "title": "Proof <img>"},
            {**BASE, "title": "Paste https://example.invalid"},
            {**BASE, "title": f"Report for {EXAMPLE_EMAIL}"},
            {**BASE, "title": f"Opened {EXAMPLE_PATH}"},
            {**BASE, "title": "password=private"},
            {**BASE, "title": "broken\nline"},
            {**BASE, "title": "\ud800"},
            {**BASE, "kind": "video"},
            {**BASE, "kind": []},
            {**BASE, "status": True},
            {**BASE, "issue": "../DEMO-42"},
            {**BASE, "revision": "../private"},
            {**BASE, "revision": {"path": "private"}},
            {key: value for key, value in BASE.items() if key != "revision"},
            None,
        ):
            with self.subTest(row=invalid):
                with self.assertRaisesRegex(ProofFeedError, "^Proof row 2"):
                    self.read([BASE, invalid])

    def test_rejects_invalid_json_duplicate_and_oversized_feeds(self):
        for raw in (
            b"not json",
            b"[\xff]",
            b'{"proofs":[]}',
            b'[{"title":"first","title":"second"}]',
            b"[" * 2000 + b"]" * 2000,
            b" " * (MAX_BYTES + 1),
        ):
            with self.subTest(size=len(raw)):
                self.path.write_bytes(raw)
                with self.assertRaises(ProofFeedError):
                    load_proofs(self.path)
        with self.assertRaises(ProofFeedError):
            self.read([BASE] * (MAX_ROWS + 1))

    def test_rejects_network_paths_before_accessing_the_path(self):
        for source in ("//remote.invalid/share/proof.json", r"\\remote.invalid\share\proof.json"):
            with self.subTest(source=source), patch.object(Path, "is_file", side_effect=AssertionError):
                with self.assertRaisesRegex(ProofFeedError, "local file path"):
                    load_proofs(source)

    def test_rejects_missing_file_or_directory(self):
        for source in (self.path, self.path.parent):
            with self.subTest(source=source):
                with self.assertRaisesRegex(ProofFeedError, "Cannot read"):
                    load_proofs(source)


if __name__ == "__main__":
    unittest.main()
