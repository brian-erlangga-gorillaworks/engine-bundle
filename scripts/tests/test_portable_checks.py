"""Portable ticket checks retain independent full proof on the trusted checkout."""
import asyncio
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import gwstack_factory as factory
import gwstack_worker as worker
import gwstack_context as intent

r = factory.r
proof = r.proof


class PrivateChecks(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="case lab ")
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.cfg = factory.setup(self.home, 2, False)
        self.repo = Path(self.cfg["repo"]).resolve()
        self.cfg["codex"].update(ticket_checks={"DEMO-2": ["checks.1"], "DEMO-3": ["checks.2"]},
                                 portable_ticket_checks=["checks.1", "checks.2"],
                                 run_sessions=10, daily_sessions=10)
        eng = self.repo / ".engine"
        self.contract = eng / "golden/golden.yaml"
        self.sample = eng / "golden/files/hidden.txt"
        self.sample.parent.mkdir(exist_ok=True)
        self.sample.write_text("fixture only")
        (self.contract.parent / ".gitignore").write_text("files/\n")
        self.contract.write_text("files:\n  - file: files/hidden.txt\n    path: [save]\n"
                                 "    expect: {rows: 1}\n    run: python private.py\n" + factory.CONTRACT)
        (self.repo / "private.py").write_text(
            "from pathlib import Path\nassert Path('.engine/golden/files/hidden.txt').read_text() == 'fixture only'\n")
        # The normal offline suite needs only Python. Opt into the larger Chromium trial
        # with a provisioned external Playwright runtime (never copy node_modules into Git).
        if os.environ.get("GWSTACK_TEST_BROWSER") != "1":
            (self.repo / "alignment.py").write_text(
                "from pathlib import Path\nassert 'padding-left: 32px' not in Path('index.html').read_text(encoding='utf8')\n")
            self.contract.write_text(self.contract.read_text().replace("verify.py visual", "alignment.py"))
            config = eng / "config.yaml"
            config.write_text(config.read_text().replace("verify.py journey", "verify.py service"))
        index = eng / "context.json"
        record = json.loads(index.read_text())
        record["hashes"] = intent.catalog(self.repo)["hashes"]
        r.atomic_json(self.repo / intent.INDEX, record)
        factory.git(self.repo, "add", ".")
        factory.git(self.repo, "commit", "-qm", "private fixture contract")
        self.branch, self.tip = r.ship.feature(self.cfg)
        self.jobs, _, self.digest = proof.plan(self.repo)

    def clone(self):
        target = self.home / "unit"
        r.parallel._clone(str(self.repo), self.branch, self.tip, target)
        return dict(self.cfg, repo=str(target), _ticket="DEMO-2",
                    _ticket_inputs=proof.TicketInputs(str(self.repo), "DEMO-2", ["checks.1"], self.digest))

    def test_portable_does_not_grant_full_or_unassigned_evidence(self):
        unit = self.clone()
        self.assertFalse((Path(unit["repo"]) / ".engine/golden/files/hidden.txt").exists())
        with self.assertRaises(r.ship.Stop):
            proof.plan(unit["repo"])
        for subset in (None, ["files.1"], ["checks.2"], ["checks.1", "checks.2"]):
            with self.assertRaises(r.ship.Stop):
                proof.run(unit, self.branch, self.tip, self.digest, subset=subset)
        with self.assertRaisesRegex(r.ship.Stop, "different ticket"):
            proof._ticket_plan(dict(unit, _ticket="DEMO-3"))
        self.sample.write_text("different")
        with self.assertRaises(r.ship.Stop):
            proof.confirm(unit, self.branch, self.tip, self.digest)
        self.sample.unlink()
        with self.assertRaises(r.ship.Stop):
            proof.plan(self.repo)

    def test_changed_contract_or_driver_holds(self):
        unit = self.clone()
        dest = Path(unit["repo"])
        scope = worker.scope(self.repo)
        worker.confirm_unit_scope(dest, scope, contract_repo=self.repo)
        driver = dest / "verify.py"
        driver.write_text("print('unverified')\n")
        with self.assertRaises(r.ship.Stop):
            worker.confirm_unit_scope(dest, scope, contract_repo=self.repo)
        with self.assertRaisesRegex(r.ship.Stop, "driver changed"):
            proof._ticket_plan(unit)
        driver.write_bytes((self.repo / "verify.py").read_bytes())
        (dest / ".engine/golden/golden.yaml").write_text("checks: []\n")
        with self.assertRaises(r.ship.Stop):
            proof._ticket_plan(unit)

    def test_labels_require_explicit_portable_product_checks(self):
        for name in ("pipeline", "checks.99", "files.1", "e2e"):
            with self.assertRaises(r.ship.Stop):
                proof.portable_checks(self.cfg, [name], self.jobs)
        for arg in (".engine/golden/files/a", ".engine/mocks/test.js", "gwstack_pipeline_eval.py"):
            with self.assertRaises(r.ship.Stop):
                proof.portable_checks(self.cfg, ["checks.1"], [("checks.1", [arg], 0), self.jobs[-1]])

    def test_missing_approval_and_missing_runtime_driver_stop_before_spending(self):
        allowed = self.cfg["codex"].pop("portable_ticket_checks")
        with self.assertRaisesRegex(r.ship.Stop, "Private inputs"):
            r.check_acceptance(self.cfg)
        self.cfg["codex"]["portable_ticket_checks"] = allowed
        unit = self.clone()
        for repo in (self.repo, Path(unit["repo"])):
            (repo / "verify.py").unlink()
        with self.assertRaisesRegex(r.ship.Stop, "driver changed or missing"):
            proof._ticket_plan(unit)

    def test_preflight_rejects_missing_mapping_or_tracked_sample(self):
        proof.ticket_policy(self.cfg, self.jobs)
        ids = self.cfg["codex"]["ticket_checks"]
        check = ids.pop("DEMO-3")
        with self.assertRaisesRegex(r.ship.Stop, "portable checks"):
            r.check_acceptance(self.cfg)
        ids["DEMO-3"] = check
        factory.git(self.repo, "add", "-f", ".engine/golden/files/hidden.txt")
        with self.assertRaisesRegex(r.ship.Stop, "untracked"):
            proof.ticket_policy(self.cfg, self.jobs)

    def test_real_ticket_commands_and_private_final_gate(self):
        seen, commands, notes = [], [], []
        expected = worker.scope(self.repo)
        self.cfg["_unit_scope"] = lambda repo: worker.confirm_unit_scope(repo, expected, contract_repo=self.repo)
        def invoke(cfg, phase, prompt):
            if cfg.get("_ticket"):
                self.assertFalse((Path(cfg["repo"]) / ".engine/golden/files/hidden.txt").exists())
                if phase == "review":
                    seen.append((cfg["_ticket"], cfg["_proof"]["scope"]))
            value, usage = factory.scripted(cfg, phase, prompt)
            if phase == "sweep":
                value["golden"] = {"pass": 3, "total": 3}
            return value, usage
        job = proof._job
        def execute(argv, repo, env, limit, label, prefix):
            commands.append((Path(repo).resolve() == self.repo, label))
            return job(argv, repo, env, limit, label, prefix)
        with patch.object(r.codex, "invoke", side_effect=invoke), \
                patch.object(r.codex, "verification_prefix", return_value=[]), \
                patch.object(proof, "_job", side_effect=execute):
            steps = asyncio.run(r.loop(self.cfg, notify=notes.append))
        self.assertTrue(r.completed(steps), notes)
        self.assertCountEqual(seen, [("DEMO-2", "ticket"), ("DEMO-3", "ticket")])
        self.assertCountEqual([name for main, name in commands if not main], ["checks.1", "checks.2"])
        self.assertIn((True, "files.1"), commands)
        self.assertNotIn((False, "files.1"), commands)


if __name__ == "__main__":
    unittest.main()
