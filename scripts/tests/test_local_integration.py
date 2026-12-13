import contextlib
import copy
import base64
import hashlib
import http.server
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import engine_local_integration as lane


ADAPTER = """
import json, sys, urllib.request
request = json.load(sys.stdin)
route = "identity" if sys.argv[1] == "identity" else "acceptance"
with urllib.request.urlopen("http://127.0.0.1:PORT/" + route, timeout=3) as response:
    print(response.read().decode())
"""


class ActivationTest(unittest.TestCase):
    def test_aggregate_template_requires_an_attestation_capable_engine_pin(self):
        workflow = Path(lane.__file__).resolve().parents[1] / "templates/ci/engine-checks.yml"
        config = {"repo": "example/sample", "target": "feature/demo", "legacy_prs": [41],
                  "hosted_checks": dict.fromkeys(("engine-pr-size", "engine-file-size", "engine-summary"), 15368)}
        source = {"type": "file", "encoding": "base64", "content": base64.b64encode(b"old engine").decode()}

        def fetch(path):
            if path == "repos/example/sample":
                return {"allow_squash_merge": True}
            if "/pulls?" in path:
                return [{"number": 41}]
            self.assertEqual(path, "repos/example/engine/contents/scripts/engine_local_integration.py?ref=v1")
            return source

        with patch.object(lane, "git", return_value=workflow.read_bytes()), patch.object(
            lane, "read", return_value={"engine": {"repo": "https://github.com/example/engine", "version": "v1"}}
        ):
            with self.assertRaisesRegex(ValueError, "attestation command"):
                lane.activation(config, "a" * 40, Path("run.yaml"), fetch)
            source["content"] = base64.b64encode(Path(lane.__file__).read_bytes()).decode()
            lane.activation(config, "a" * 40, Path("run.yaml"), fetch)


class LocalIntegrationTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.product = self.root / "product"
        self.product.mkdir()
        old_cwd = Path.cwd()
        os.chdir(self.product)
        self.addCleanup(os.chdir, old_cwd)

        self.live = {}
        live = self.live

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200)
                self.end_headers()
                self.wfile.write(json.dumps(live[self.path]).encode())

            def log_message(self, *_args):
                pass

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)

        self.adapter = self.root / "adapter.py"
        self.adapter.write_text(ADAPTER.replace("PORT", str(server.server_port)), encoding="utf-8")
        self.roster = self.root / "cases.json"
        self.write(self.roster, {"version": "demo-v1", "cases": {"upload": ["en", "fr"], "reject": ["saved"]},
                                 "excluded": ["legacy"]})
        self.opt = {
            "version": 1, "approval": "https://example.com/owner", "repo": "example/sample",
            "target": "feature/demo", "case_set_sha256": self.hash(self.roster),
            "adapter_sha256": self.hash(self.adapter), "hosted_checks": {"test": 15368, "lint": 15368},
            "hosted_attestors": {"lint": "test"},
            "final_reviewers": ["final-reviewer"], "max_lines": 10, "target_guard": "exclusive-writer",
            "guard_evidence": "https://example.com/policy", "legacy_prs": [41], "legacy_tickets": ["DEMO-99"]
        }
        self.run_file = Path(".engine/runs/demo/run.yaml")
        self.run_file.parent.mkdir(parents=True)
        self.config = Path(".engine/config.yaml")
        self.run_file.write_text(
            "feature:\n  slug: demo\nlocal_integration:\n"
            + "".join(f"  {key}: {json.dumps(value)}\n" for key, value in self.opt.items()
                      if key not in ("hosted_checks", "hosted_attestors"))
            + "  hosted_checks: {test: 15368, lint: 15368}\n  hosted_attestors: {lint: test}\n",
            encoding="utf-8"
        )
        self.config.write_text("# use engine defaults\n", encoding="utf-8")
        Path("shared.py").write_text("".join(f"# line {i}\n" for i in range(40)), encoding="utf-8")
        self.git("init", "-q")
        self.git("config", "user.name", "Example")
        self.git("config", "user.email", "example@example.com")
        self.git("config", "core.autocrlf", "false")
        self.git("add", ".")
        self.git("commit", "-qm", "base")
        self.base = self.rev()
        self.remote_base = self.base
        self.plan_file = self.root / "plan.json"
        self.plan = {"base": self.base, "tickets": []}
        self.write(self.plan_file, self.plan)
        self.pr = None
        self.remote_reads = []
        self.jobs = []
        self.reviews = []
        self.annotations = {}
        self.run_check_ids = []
        target = lane.target
        target_stub = patch.object(lane, "target", lambda opt, base, fetch=self.fetch: target(opt, base, fetch))
        target_stub.start()
        self.addCleanup(target_stub.stop)
        for func in ("activation", "pr_gate"):
            original = getattr(lane, func)
            stub = patch.object(lane, func, lambda *a, original=original, **kw: original(*a, fetch=self.fetch, **kw))
            stub.start()
            self.addCleanup(stub.stop)

    @staticmethod
    def write(path, data):
        path.write_text(json.dumps(data), encoding="utf-8")

    @staticmethod
    def hash(path):
        return hashlib.sha256(path.read_bytes()).hexdigest()

    def git(self, *args):
        return subprocess.check_output(["git", *args], text=True, stderr=subprocess.PIPE).strip()

    def rev(self, ref="HEAD"):
        return self.git("rev-parse", ref)

    def cli(self, action, *extra):
        argv = ["engine_local_integration", action, "--run", str(self.run_file), "--config", str(self.config),
                "--plan", str(self.plan_file), "--cases", str(self.roster), "--adapter", str(self.adapter), *extra]
        output = io.StringIO()
        with patch.object(sys, "argv", argv), contextlib.redirect_stdout(output):
            code = lane.main()
        lines = output.getvalue().splitlines()
        self.notices = lines[:-1]
        return code, json.loads(lines[-1]) if lines else None

    def integrate(self, number, shared=False, depends=False):
        start = self.plan["tickets"][-1]["integrated"] if self.plan["tickets"] else self.base
        review_base = start if depends else self.base
        self.git("checkout", "-qb", f"ticket-{number}", review_base)
        if shared:
            file = Path("shared.py")
            old = "# line 2\n" if number == 1 else "# line 33\n"
            file.write_text(file.read_text(encoding="utf-8").replace(old, f"# new {number}\n"), encoding="utf-8")
        else:
            Path(f"src{number}.py").write_text(f"value = {number}\n", encoding="utf-8")
        self.git("add", ".")
        self.git("commit", "-qm", f"ticket {number}")
        head = self.rev()
        self.git("checkout", "-q", "--detach", start)
        self.git("merge", "-q", "--no-ff", "-m", f"integrate {number}", head)
        integrated = self.rev()
        self.plan["tickets"].append({
            "id": f"DEMO-{number}", "base": review_base, "head": head, "integrated": integrated,
            "builder": f"builder-{number}", "builder_login": f"builder-{number}",
            "verifier": f"verifier-{number}", "review": "https://example.com/review",
            "summary": {"rounds": 1, "findings": {"red": 0, "amber": 0, "red_open": 0, "amber_open": 0},
                        "fresh_start": False, "high_risk": False, "shared_contract": False,
                        "codebase": {"contract_changed": False}, "verified_at": head},
            "owner_yes": None,
        })
        self.write(self.plan_file, self.plan)
        self.live["/identity"] = {
            "head": integrated, "artifact": "a" * 64, "runtime": "b" * 64, "session": f"launch-{number}"
        }
        self.live["/acceptance"] = {"integration": "pass",
                                    "cases": {"upload": {"en": "pass", "fr": "pass"}, "reject": {"saved": "pass"}}}
        return integrated

    def fetch(self, path):
        self.remote_reads.append(path)
        if "/branches/" in path:
            return {"commit": {"sha": self.remote_base}}
        if path.endswith("/commits/" + "e" * 40):
            return {"parents": [{"sha": self.base}], "commit": {"tree": {"sha": self.rev("HEAD^{tree}")}}}
        if "/check-runs?" in path:
            return {"check_runs": self.jobs}
        if "/annotations?" in path:
            check = int(path.split("/check-runs/")[1].split("/")[0])
            return self.annotations.get(check, [])
        if "/actions/runs/17/jobs?" in path:
            return {"jobs": [{"run_id": 17, "check_run_url": f"https://api.github.com/repos/example/sample/check-runs/{i}"}
                             for i in self.run_check_ids]}
        if "/reviews?" in path:
            return self.reviews
        if path.endswith("/pulls/42"):
            return self.pr
        if "/pulls?" in path:
            return [{"number": 41}]
        if path == "repos/example/sample":
            return {"allow_squash_merge": True}
        self.fail(f"Unexpected hosted API request {path}")

    def publication(self, manifest):
        head = manifest["head"]
        source = {"sha": head, "repo": {"full_name": self.opt["repo"]}}
        target = {"ref": self.opt["target"], "sha": self.base, "repo": source["repo"]}
        self.pr = {"head": source, "base": target, "draft": False, "state": "open", "number": 42,
                   "mergeable": True, "mergeable_state": "clean", "user": {"login": "coordinator"},
                   "body": "```engine-local-integration\n" + json.dumps(manifest) + "\n```"}
        self.reviews = [{"id": 1, "state": "APPROVED", "commit_id": head,
                         "user": {"login": "final-reviewer"}, "body": "engine-local-proof: " + manifest["proof"]}]
        self.jobs = [
            {"name": name, "id": i, "app": {"id": app}, "head_sha": head, "status": "completed", "conclusion": "success",
             "details_url": f"https://github.com/example/sample/actions/runs/17/job/{100 + i}",
             "pull_requests": [{"number": 42, "head": source, "base": target}]}
            for i, (name, app) in enumerate(self.opt["hosted_checks"].items(), 1)
        ]
        self.annotations = {1: [{"title": lane.PROOF_ANNOTATION, "annotation_level": "notice",
                                 "message": manifest["proof"]}]}
        self.run_check_ids = [1, 2]

    def test_two_local_tickets_and_a_single_final_pr(self):
        self.assertEqual(self.cli("preflight", "--estimated-lines", "2")[0], 0)
        first = self.integrate(1)
        code, report = self.cli("prove", "--previous", lane.ZERO)
        self.assertEqual(code, 0, report)
        head = self.integrate(2)
        self.plan["tickets"][1]["summary"]["verified_at"] = first
        self.write(self.plan_file, self.plan)
        self.assertIn("stale", self.cli("prove", "--previous", first)[1]["reason"])
        self.plan["tickets"][1]["summary"]["verified_at"] = self.plan["tickets"][1]["head"]
        self.write(self.plan_file, self.plan)

        self.live["/acceptance"]["cases"]["upload"]["fr"] = "fail"
        code, report = self.cli("prove", "--previous", first)
        self.assertEqual((code, report["acceptance"]["passed"], report["acceptance"]["total"]), (1, 1, 2))
        self.assertEqual(self.rev("refs/engine/local-integration/demo/tested"), first)
        self.assertNotIn("pulls/42", " ".join(self.remote_reads))
        self.live["/acceptance"]["cases"]["upload"]["fr"] = "pass"
        code, report = self.cli("prove", "--previous", first)
        self.assertEqual((code, report["head"], report["integrated_tickets"]), (0, head, 2))
        self.assertEqual(report["acceptance"]["excluded"], ["legacy"])
        self.assertEqual(self.rev("refs/engine/local-integration/demo/tested"), head)
        self.assertEqual(self.cli("report")[1]["acceptance"]["passed"], 2)
        self.publication(report["manifest"])

        event = self.root / "event.json"
        self.write(event, {"pull_request": self.pr})
        self.assertEqual(self.cli("ci", "--event", str(event), "--annotate")[0], 0)
        self.assertTrue(self.notices[0].endswith(report["manifest"]["proof"]))
        legacy = {**self.pr, "number": 41}
        self.write(event, {"pull_request": legacy})
        self.assertEqual(self.cli("ci", "--event", str(event))[0], 2)
        self.write(event, {"pull_request": {**legacy, "body": "ordinary per-ticket PR"}})
        self.assertEqual(self.cli("ci", "--event", str(event))[0], 3)

        missing = self.jobs.pop()
        self.assertIn("missing required", self.cli("check-pr", "--pr", "42")[1]["reason"])
        self.jobs.append(missing)
        wrong_base = copy.deepcopy(missing)
        wrong_base["id"] += 10
        wrong_base["pull_requests"][0]["base"]["sha"] = "d" * 40
        self.jobs.append(wrong_base)
        self.assertIn("stale", self.cli("check-pr", "--pr", "42")[1]["reason"])
        self.jobs.pop()
        self.run_check_ids = [1]
        self.assertIn("different workflow run", self.cli("check-pr", "--pr", "42")[1]["reason"])
        self.run_check_ids = [1, 2]
        current_annotation = self.annotations[1][0]["message"]
        self.annotations[1][0]["message"] = "a" * 64
        self.assertIn("current proof annotation", self.cli("check-pr", "--pr", "42")[1]["reason"])
        self.annotations[1][0]["message"] = current_annotation
        self.assertEqual(self.cli("check-pr", "--pr", "42")[1]["verdict"], "ready")
        self.remote_base = "c" * 40
        self.assertEqual(self.cli("check-pr", "--pr", "42")[1]["verdict"], "unscored")
        self.pr.update(merged=True, merge_commit_sha="e" * 40)
        code, squash = self.cli("verify-squash", "--pr", "42")
        self.assertEqual(code, 0, squash)
        self.assertEqual(squash["merged_sha"], "e" * 40)
        self.assertEqual({p.split("/pulls/")[1].split("/")[0] for p in self.remote_reads if "/pulls/" in p}, {"42"})

    def test_rebuild_and_interrupted_retry_invalidate_proof(self):
        head = self.integrate(1)
        self.assertEqual(self.cli("prove", "--previous", lane.ZERO)[0], 0)
        self.live["/identity"]["session"] = "new-launch"
        self.assertEqual(self.cli("report")[1]["verdict"], "unscored")
        with patch.object(lane, "adapter", side_effect=ValueError("interrupted")):
            self.assertEqual(self.cli("prove", "--previous", head)[0], 2)
        self.assertEqual(self.rev("refs/engine/local-integration/demo/tested"), head)
        self.assertEqual(self.cli("report")[1]["verdict"], "unscored")
        self.assertEqual(self.cli("prove", "--previous", lane.ZERO)[0], 2)
        self.assertEqual(self.cli("prove", "--previous", head)[0], 0)

    def test_unapproved_roster_and_partial_cells(self):
        self.integrate(1)
        del self.live["/acceptance"]["cases"]["upload"]["fr"]
        code, result = self.cli("prove", "--previous", lane.ZERO)
        self.assertEqual((code, result["verdict"], result["acceptance"]["cells"]["upload"]["fr"]), (0, "provisional", "unrun"))
        self.roster.write_text("{}", encoding="utf-8")
        self.assertEqual(self.cli("report")[1]["verdict"], "unscored")

    def test_clean_disjoint_hunks_in_one_file_keep_the_review(self):
        self.integrate(1, shared=True)
        head = self.integrate(2, shared=True)
        code, report = self.cli("prove", "--previous", lane.ZERO)
        self.assertEqual((code, report.get("head")), (0, head), report)
        Path("unreviewed.py").write_text("unreviewed = True\n", encoding="utf-8")
        self.git("add", ".")
        self.git("commit", "--amend", "--no-edit")
        self.plan["tickets"][-1]["integrated"] = self.rev()
        self.write(self.plan_file, self.plan)
        self.assertIn("integrated change differs", self.cli("prove", "--previous", head)[1]["reason"])

    def test_provisional_dependency_then_full_acceptance(self):
        first = self.integrate(1)
        self.live["/acceptance"]["cases"]["reject"]["saved"] = "blocked"
        code, report = self.cli("prove", "--previous", lane.ZERO)
        self.assertEqual((code, report["verdict"], report["manifest"]), (0, "provisional", None), report)
        self.assertEqual(self.rev("refs/engine/local-integration/demo/integrated"), first)
        self.assertEqual(lane.ref_value("refs/engine/local-integration/demo/tested"), lane.ZERO)
        head = self.integrate(2, depends=True)
        code, report = self.cli("prove", "--previous", first)
        self.assertEqual((code, report["verdict"], report["head"]), (0, "passed", head), report)
