"""No external registry, credentials, project data or SDK required."""
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import gwstack_nuget as nu
import gwstack_proof as proof


class OfflineRestore(unittest.TestCase):
    label = "checks.6"
    assets = "Example/obj/project.assets.json"
    name = "example.lib.1.0.0.nupkg"
    prefix = ["codex", "sandbox", "-c", 'default_permissions="local_checks"', "--"]

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.repo = self.base / "repo"
        self.root = self.base / "libs & tools"
        (self.repo / self.assets).parent.mkdir(parents=True)
        self.feed = self.root / "feed"
        self.feed.mkdir(parents=True)
        self.blob = b"local package"
        (self.feed / self.name).write_bytes(self.blob)
        self.manifest = self.root / "packages.json"
        self.sha = hashlib.sha256(self.blob).hexdigest()
        self.manifest.write_text(json.dumps({self.name: self.sha}))
        self.rule = dict(root=str(self.root), sha256=hashlib.sha256(self.manifest.read_bytes()).hexdigest(),
                         jobs={self.label: [self.assets]})
        self.cfg = dict(provider="codex", repo=str(self.repo), engine=str(ROOT),
                        state_dir=str(self.base / "state"),
                        codex=dict(offline_nuget=self.rule, loopback_read_roots=[str(self.root)]))
        self.env = {"NUGET_PACKAGES": "old", "RestoreSources": "https://example.invalid",
                    "NuGetPackageSourceCredentials_local": "unavailable", "PATH": "tools"}
        platform = patch.object(nu.sys, "platform", "linux")
        platform.start()
        self.addCleanup(platform.stop)

    def lane(self):
        return nu.isolated(self.cfg, self.repo, self.label, self.env, self.prefix)

    def restored(self, env):
        cache = Path(env["NUGET_PACKAGES"])
        folder = cache / "example.lib/1.0.0"
        folder.mkdir(parents=True)
        (folder / self.name).write_bytes(self.blob)
        return {"libraries": {"Example.Lib/1.0.0": {"path": "example.lib/1.0.0", "type": "package"}},
                "packageFolders": {str(cache): {}},
                "project": {"restore": {"sources": {str(self.feed): {}}}}}

    def test_isolates_cache_and_preserves_caller(self):
        proof.ticket_policy(self.cfg, [(self.label, [], 0)])
        with self.lane() as env:
            self.assertEqual(env["PATH"], "tools")
            self.assertNotIn("NuGetPackageSourceCredentials_local", env)
            self.assertNotIn("RestoreSources", env)
            config = Path(env["RestoreConfigFile"])
            self.assertEqual([x.get("value") for x in ET.parse(config).iter("add")], [str(self.feed)])
            with self.lane() as other:
                self.assertNotEqual(env["NUGET_PACKAGES"], other["NUGET_PACKAGES"])
                (self.repo / self.assets).write_text(json.dumps(self.restored(other)))
            (self.repo / self.assets).write_text(json.dumps(self.restored(env)))
        self.assertFalse(config.exists())
        self.assertEqual(self.env["NUGET_PACKAGES"], "old")

    def test_rejects_bad_inputs_before_ticket(self):
        jobs = [(self.label, [], 0)]
        with self.assertRaises(nu.Stop):
            proof.ticket_policy(self.cfg, [("unknown", [], 0)])
        with self.assertRaises(nu.Stop):
            proof.ticket_policy(self.cfg, [(self.label, [], 42)])
        with patch.dict(self.rule, sha256="0" * 64), self.assertRaises(nu.Stop):
            nu.preflight(self.cfg, jobs)
        with patch.dict(self.rule, jobs={self.label: ["../obj/project.assets.json"]}), self.assertRaises(nu.Stop):
            nu.preflight(self.cfg, jobs)
        with patch.dict(self.cfg["codex"], loopback_read_roots=[]), self.assertRaises(nu.Stop):
            nu.preflight(self.cfg, jobs)
        (self.feed / "extra.nupkg").write_bytes(b"extra")
        with self.assertRaises(nu.Stop):
            nu.preflight(self.cfg, jobs)
        (self.feed / "extra.nupkg").unlink()
        (self.feed / self.name).write_bytes(b"replaced")
        with self.assertRaises(nu.Stop):
            nu.preflight(self.cfg, jobs)
        (self.feed / self.name).unlink()
        with self.assertRaises(nu.Stop):
            nu.preflight(self.cfg, jobs)

    def test_duplicate_manifest(self):
        entry = json.dumps(self.name) + ":" + json.dumps(self.sha)
        self.manifest.write_text("{" + entry + "," + entry + "}")
        with self.assertRaises(nu.Stop):
            nu.inventory(self.root, hashlib.sha256(self.manifest.read_bytes()).hexdigest())

    def test_package_link(self):
        (self.feed / self.name).unlink()
        outside = self.base / "outside"
        outside.write_bytes(self.blob)
        try:
            (self.feed / self.name).symlink_to(outside)
        except OSError:
            self.skipTest("Filesystem does not support symbolic links")
        with self.assertRaises(nu.Stop):
            nu.inventory(self.root, hashlib.sha256(self.manifest.read_bytes()).hexdigest())

    def test_invalid_reports_hold_even_after_success(self):
        for case in ("missing", "foreign", "wrong-cache", "corruption", "undeclared", "traversal", "unused"):
            with self.subTest(case=case), self.assertRaises(nu.Stop), self.lane() as env:
                asset = self.restored(env)
                cache = Path(env["NUGET_PACKAGES"])
                if case == "missing":
                    continue
                if case == "foreign":
                    asset["project"]["restore"]["sources"]["https://example.invalid"] = {}
                if case == "wrong-cache":
                    asset["packageFolders"] = {"other": {}}
                if case == "corruption":
                    (cache / "example.lib/1.0.0" / self.name).write_bytes(b"changed")
                if case == "undeclared":
                    (cache / "other.nupkg").write_bytes(b"extra")
                if case == "traversal":
                    asset["libraries"]["Example.Lib/1.0.0"]["path"] = "../escape"
                if case == "unused":
                    asset["libraries"] = {}
                (self.repo / self.assets).write_text(json.dumps(asset))

    def test_no_unwrapped_run_or_masked_test_failure(self):
        with self.assertRaises(nu.Stop), nu.isolated(self.cfg, self.repo, self.label, self.env, []):
            self.fail("unsandboxed launch")
        with self.assertRaisesRegex(proof.CheckFailed, "assertion"), self.lane() as env:
            raise proof.CheckFailed("assertion failed")
        self.assertFalse(Path(env["NUGET_PACKAGES"]).parent.exists())
        with nu.isolated(self.cfg, self.repo, "checks.7", self.env, self.prefix) as other:
            self.assertIs(other, self.env)

    def test_proof_run_withholds_receipt_on_missing_restore_or_failed_test(self):
        jobs = [(self.label, ["dotnet", "test"], 0)]

        def program(argv, checkout, env, timeout, label, prefix):
            self.assertEqual(prefix, self.prefix)
            self.assertNotEqual(env["NUGET_PACKAGES"], self.env["NUGET_PACKAGES"])
            (self.repo / self.assets).write_text(json.dumps(self.restored(env)))
            return 0, None

        def run():
            return proof.run(self.cfg, "feature/demo", "sha", "digest",
                             env=self.env, prefix=self.prefix)

        with patch.object(proof.ship, "pin"), patch.object(proof.gwstack, "load_config", return_value={}), \
                patch.object(proof, "plan", return_value=(jobs, 1, "digest")), \
                patch.object(proof, "_job", side_effect=program) as proc:
            with patch.dict(self.rule, jobs={"checks.99": [self.assets]}), self.assertRaises(nu.Stop):
                run()
            proc.assert_not_called()
            self.assertEqual(run()["checks"][0]["id"], self.label)
            proc.side_effect = None
            proc.return_value = (0, None)
            with self.assertRaises(nu.Stop):
                run()  # prior assets are stale, no matching fresh cache
            proc.return_value = (1, None)
            with self.assertRaises(proof.CheckFailed):
                run()
