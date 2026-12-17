"""Offline publication and receive contract. Only temporary local repositories."""
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import gwstack_publish as publish


class FirstHandoff(unittest.TestCase):
    def test_review_and_receive(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            git = publish.git
            git(root, "init", "-q", "--bare", "remote.git")
            git(root, "init", "-q", "-b", "main", "product")
            repo, remote = root / "product", str(root / "remote.git")
            git(repo, "config", "user.name", "Offline test")
            git(repo, "config", "user.email", "offline-test")
            git(repo, "commit", "--allow-empty", "-m", "starter")
            git(repo, "push", remote, "main")
            files = ["docs/prd/search.md", ".engine/plan.md", ".engine/golden/golden.yaml",
                     ".engine/mocks/search/v1/index.html"]
            for name in files:
                (repo / name).parent.mkdir(exist_ok=True, parents=True)
                (repo / name).write_text("approved")
            (repo / "unrelated").write_text("not in scope")
            git(repo, "add", "unrelated")
            args = (repo, remote, "notes", "codex/notes", "main", files)
            plan = publish.prepare(*args)[0]
            (repo / files[0]).write_text("revision")
            with self.assertRaisesRegex(ValueError, "Approval differs"):
                publish.publish(*args, plan["approval"])
            (repo / files[0]).write_text("approved")
            receipt = publish.publish(*args, plan["approval"])
            self.assertEqual(git(repo, "diff", "--cached", "--name-only"), "unrelated")
            result = publish.receive(root / "worker", receipt)
            self.assertEqual(result["files"], sorted(files))
            self.assertFalse((root / "worker/unrelated").exists())
            with self.assertRaisesRegex(ValueError, "already exists"):
                publish.publish(*args, plan["approval"])
            with self.assertRaisesRegex(ValueError, "branch moved"):
                publish.receive(root / "second", dict(receipt, commit="0"*40))
            for path in ("../personal", ".env", ".engine/queue.json", "docs/prd/../../secret.md"):
                with self.assertRaises(ValueError):
                    publish.read_files(repo, files + [path])
