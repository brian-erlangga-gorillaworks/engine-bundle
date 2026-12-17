"""Host candidate reconstruction without a network, credentials or model calls."""
import base64
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

sys.path[:0] = [str(Path(__file__).resolve().parents[2]/name) for name in ("runner", "scripts")]
import gwstack_return as host
import gwstack_parallel as parallel
import gwstack_worker as worker


class HostReturn(unittest.TestCase):
    def git(self, *args, data=None):
        return subprocess.check_output(["git", "-C", str(self.repo), "-c", "user.name=test",
            "-c", "user.email=test@localhost", *args], input=data).decode().strip()

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.repo = self.root / "host"
        self.repo.mkdir()
        self.git("init", "-q", "-b", "feature")
        (self.repo / "app.txt").write_bytes(b"old")
        (self.repo / "other.txt").write_bytes(b"preserved")
        (self.repo / ".engine").mkdir()
        (self.repo / ".engine/plan.md").write_text(
            "## Milestone 1\n| ID | Linear | Touches |\n| T002 | DEMO-1 | app.txt |\n", encoding="utf8")
        self.git("add", ".")
        self.git("commit", "-q", "-m", "current base")
        self.base = self.git("rev-parse", "HEAD")
        grant, tip = "4"*64, "1"*40
        entry = [self.git("rev-parse", "HEAD:app.txt"), self.git("hash-object", "--stdin", data=b"new"),
                 base64.b64encode(b"new").decode()]
        packet = dict(grant=grant, phase="verify", tip=tip, ticket="DEMO-1", files={"app.txt": entry})
        (self.root / (tip+".json")).write_text(json.dumps(packet), encoding="utf8")
        item = dict(tip=tip, sha=host.digest(packet))
        self.session = SimpleNamespace(root=self.root, grant=grant, pending=None,
            scope={"DEMO-1": dict(key="T002", paths=["app.txt"])}, accepted={"DEMO-1": item},
            attempts=[dict(item, ticket="DEMO-1", status="pass")], overlay={"app.txt": b"new"},
            source={"app.txt": b"old"}, validate=Mock())
        self.reply = dict(state="returned", closed=True, qa_ready=False, grant=grant)

    def project(self, live=lambda *args: True):
        return host.candidate(self.session, self.reply, "DEMO-1", self.repo, "feature", self.base, live)

    def test_only_detached_unverified_candidate_and_retry(self):
        record = self.project()
        self.assertEqual(record, self.project())
        self.assertEqual((record["ticket"], record["tracker_id"]), ("T002", "DEMO-1"))
        self.assertTrue(self.git("show", "-s", "--format=%s", record["head"]).startswith("DEMO-1 "))
        self.assertFalse(record["qa_ready"])
        self.assertEqual(record["rounds"], [])
        self.assertEqual(self.git("show", record["head"]+":app.txt"), "new")
        self.assertEqual(self.git("show", record["head"]+":other.txt"), "preserved")
        self.assertEqual(self.git("rev-parse", record["head"]+"^"), self.base)
        self.assertEqual(self.git("rev-parse", "HEAD"), self.base)
        self.assertEqual(self.git("status", "--porcelain"), "")

    def test_new_test_must_be_explicitly_absent_and_bound(self):
        self._check_addition("tests/new.spec.ts", "new_tests")

    def test_new_product_must_be_explicitly_absent_and_bound(self):
        self._check_addition("service/Ledger.cs", "new_sources")

    def test_filtered_worker_independently_rechecks_additions(self):
        repo = self.repo
        (repo/"src").mkdir()
        (repo/"src/seed.ts").write_bytes(b"seed")
        (repo/"tests").mkdir()
        (repo/"tests/seed.ts").write_bytes(b"seed")
        (repo/".engine/plan.md").write_text(
            "## Milestone 0\n| ID | Title | Team | Blocked by | State | Linear | Touches |\n"
            "| T1 | Invoice | web | | todo | DEMO-1 | src/invoice.ts, tests/invoice.spec.ts, app.txt |\n")
        self.git("add",".")
        opts = dict(repo=str(repo), codex=dict(ticket_checks={"T1":["checks.1"]}))
        additions = dict(new_sources={"DEMO-1":["src/invoice.ts"]}, new_tests={"DEMO-1":["tests/invoice.spec.ts"]})
        channel = SimpleNamespace(**additions)
        with patch.object(worker.r.proof, "portable_only", return_value=True):
            self.assertEqual(worker.return_additions(opts), additions)
            worker.check_return_binding(opts, additions, channel)
            with self.assertRaises(ValueError):
                worker.check_return_binding(opts, additions, None)
            changed = dict(additions, new_sources={"DEMO-1":["src/other.ts"]})
            with self.assertRaises(ValueError):
                worker.check_return_binding(opts, changed, SimpleNamespace(**changed))
            (repo/"src/invoice.ts").write_bytes(b"untracked")
            with self.assertRaises(ValueError):
                worker.check_return_binding(opts, additions, channel)
            self.git("add", "src/invoice.ts")
            with self.assertRaises(ValueError):
                worker.check_return_binding(opts, additions, channel)

    def _check_addition(self, path, field):
        directory = (self.repo / path).parent
        directory.mkdir()
        (directory / "seed.spec.ts").write_bytes(b"seed")
        plan = self.repo / ".engine/plan.md"
        plan.write_text(plan.read_text().replace("app.txt", path))
        self.git("add", ".")
        self.git("commit", "-qm", "declare new test")
        self.base = self.git("rev-parse", "HEAD")
        s = self.session
        item = s.accepted["DEMO-1"]
        packet_path = s.root / (item["tip"] + ".json")
        packet = json.loads(packet_path.read_bytes())
        entry = packet["files"].pop("app.txt")
        entry[0] = host.files.ZERO
        packet["files"][path] = entry
        packet_path.write_text(json.dumps(packet))
        item["sha"] = s.attempts[0]["sha"] = host.digest(packet)
        s.scope["DEMO-1"].update(paths=[path], **{field:[path]})
        s.overlay = {path: b"new"}
        s.source.clear()
        with self.assertRaises(ValueError):
            self.project()
        setattr(s, field, {"DEMO-1": [path]})
        rec = self.project()
        self.assertEqual(self.git("show", rec["head"] + ":" + path), "new")
        self.assertFalse((self.repo / path).exists())
        self.assertFalse(rec["qa_ready"])
        (self.repo / path).write_bytes(b"already here")
        self.git("add", ".")
        self.git("commit", "-qm", "someone else landed it")
        self.base = self.git("rev-parse", "HEAD")
        with self.assertRaises(ValueError):
            self.project()

    def test_only_base_plan_can_bind_scope(self):
        entry = self.session.scope["DEMO-1"]
        entry["key"] = "DEMO-1"
        (self.repo / ".engine/plan.md").write_text(
            "## Milestone 1\n| ID | Touches |\n| DEMO-1 | app.txt |\n", encoding="utf8")
        with self.assertRaises(ValueError):
            self.project()
        entry.update(key="T002", paths=["app.txt", "other.txt"])
        with self.assertRaises(ValueError):
            self.project()
        self.assertFalse(self.git("for-each-ref", "refs/gwstack"))

    def test_reject_withdrawal_and_drift(self):
        with self.assertRaises(ValueError):
            self.project(Mock(side_effect=[True, True, False]))
        self.assertFalse(self.git("for-each-ref", "refs/gwstack"))
        self.session.overlay["app.txt"] = b"forged"
        with self.assertRaises(ValueError):
            self.project()
        self.session.overlay["app.txt"] = b"new"
        self.session.attempts[0]["status"] = "regression"
        with self.assertRaises(ValueError):
            self.project()
        self.session.attempts[0]["status"] = "pass"
        self.reply["closed"] = False
        with self.assertRaises(ValueError):
            self.project()
        self.reply["closed"] = True
        self.git("commit", "--allow-empty", "-qm", "moved")
        with self.assertRaises(ValueError):
            self.project()

    def operator(self, check=lambda *args: True):
        batch = host.OperatorBatch(self.session, self.reply, self.repo, "feature", self.base, check)
        config = dict(repo=str(self.repo), base_branch="main", protected_branches=["main"], provider="codex",
                      codex=dict(ticket_checks={"T002": ["checks.1"]}),
                      delivery=dict(tickets=["DEMO-1"], publish_tickets=True, feature="feature"))
        return batch, config, [("T002", ["app.txt"])]

    def lane(self, cfg):
        repo = self.root / "lane"
        self.git("clone", "-q", "--no-local", "--no-tags", str(self.repo), str(repo))
        subprocess.run(["git", "-C", str(repo), "remote", "remove", "origin"], check=True)
        return dict(cfg, repo=str(repo), _ticket="T002", _allowed_paths=["app.txt"])

    def test_import_is_local_unreviewed_and_consumes_no_model_session(self):
        check = Mock(return_value=True)
        batch, cfg, picks = self.operator(check)
        batch.prepare(cfg, "feature", self.base, picks)
        with self.assertRaises(ValueError):
            batch.confirm_live()
        lane = self.lane(cfg)
        step = batch.import_lane(lane, "T002", self.base)
        batch.confirm_live()
        check.return_value = False
        with self.assertRaises(ValueError):
            batch.confirm_live()
        check.return_value = True
        self.assertEqual(step["sessions"], 0)
        self.assertEqual(step["report"]["changed_files"], ["app.txt"])
        self.assertEqual(Path(lane["repo"], "app.txt").read_bytes(), b"new")
        self.assertEqual(self.git("rev-parse", "HEAD"), self.base)
        self.assertFalse(self.git("for-each-ref", "refs/gwstack/reviewed"))
        with self.assertRaises(ValueError):
            batch.import_lane(lane, "T002", self.base)
        with self.assertRaises(ValueError):
            batch.prepare(cfg, "feature", self.base, picks)

    def test_no_partial_scope_or_worker_authority(self):
        batch, cfg, picks = self.operator()
        for invalid in [dict(cfg, desk={"project": "test"}), dict(cfg, provider="other"),
                        dict(cfg, codex=dict(cfg["codex"], portable_build_only=True)),
                        dict(cfg, delivery=dict(cfg["delivery"], tickets=["DEMO-1", "DEMO-2"]))]:
            with self.assertRaises(ValueError):
                batch.prepare(invalid, "feature", self.base, picks)
        with self.assertRaises(ValueError):
            batch.prepare(cfg, "feature", "a"*40, picks)
        with self.assertRaises(ValueError):
            batch.prepare(cfg, "feature", self.base, [("T002", ["other.txt"])])
        self.assertFalse(self.git("for-each-ref", "refs/gwstack"))

    def test_revoked_or_changed_return_never_advances_checkout(self):
        check = Mock(return_value=True)
        batch, cfg, picks = self.operator(check)
        batch.prepare(cfg, "feature", self.base, picks)
        lane = self.lane(cfg)
        with self.assertRaises(ValueError):
            batch.import_lane(dict(lane, repo=cfg["repo"]), "T002", self.base)
        check.return_value = False
        with self.assertRaises(ValueError):
            batch.import_lane(lane, "T002", self.base)
        check.return_value = True
        self.session.attempts[0]["status"] = "regression"
        with self.assertRaises(ValueError):
            batch.import_lane(lane, "T002", self.base)
        self.assertEqual(Path(lane["repo"], "app.txt").read_bytes(), b"old")
        self.assertEqual(self.git("rev-parse", "HEAD"), self.base)

    def test_repaired_candidate_has_one_parent_before_review(self):
        batch, cfg, picks = self.operator()
        batch.prepare(cfg, "feature", self.base, picks)
        worker = self.lane(cfg)
        previous = batch.import_lane(worker, "T002", self.base)["report"]["head"]
        lane = Path(worker["repo"])
        def git(*args):
            return subprocess.check_output(["git", "-C", str(lane), *args]).decode().strip()

        git("config", "user.name", "test")
        git("config", "user.email", "test@localhost")
        (lane / "app.txt").write_bytes(b"repaired")
        git("commit", "-qam", "fix")
        tip = git("rev-parse", "HEAD")
        run = lambda root: parallel._project_repair(worker, root, "feature", self.base, previous, tip, "T002")
        with self.assertRaises(parallel.ship.Stop):
            run(self.repo)
        git("remote", "add", "origin", str(self.repo))
        with self.assertRaises(parallel.ship.Stop):
            run(self.root)
        self.assertEqual(git("rev-parse", "HEAD"), tip)
        git("remote", "remove", "origin")
        repaired = run(self.root)
        self.assertEqual(git("show", "-s", "--format=%P", repaired), self.base)
        self.assertEqual(git("rev-parse", "HEAD^{tree}"), git("rev-parse", tip + "^{tree}"))
        self.assertEqual(git("rev-parse", "refs/gwstack/attempts/" + tip), tip)
        self.assertEqual(self.git("rev-parse", "HEAD"), self.base)
