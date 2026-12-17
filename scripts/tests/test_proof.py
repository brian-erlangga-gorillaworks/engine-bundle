"""Independent gate behavior with real programs and synthetic, private fixtures."""
import contextlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import gwstack_proof as proof  # noqa: E402


class ProofTest(unittest.TestCase):
    def test_missing_nested_runtime_does_not_request_product_repair(self):
        for message, expected in (("FileNotFoundError: [Errno 2] No such file or directory: 'node'", "Node.js"),
                                  ("Error: spawn dotnet ENOENT", ".NET"),
                                  ("sh: 1: python3: not found", "Python")):
            script = f"import sys;sys.stderr.write('private ' + {message!r});sys.exit(1)"
            with self.assertRaises(proof.ship.Stop) as stopped:
                proof._execute([sys.executable, "-c", script], self.repo, proof.environment(), 10, "checks.1")
            self.assertIn(expected, str(stopped.exception))
            self.assertNotIn("private", str(stopped.exception))
        argv = [sys.executable, "-c", "open('node.config.json')"]
        self.assertEqual(proof._execute(argv,self.repo,proof.environment(),10,"checks.1"),1)

    def test_missing_browser_is_setup_failure_not_a_product_repair(self):
        script = ("import sys;sys.stderr.write('sensitive data' + 'x'*8170 + "
                  "\"Cannot find module '@playwright/test'\" + 'z'*250000);sys.exit(1)")
        with self.assertRaisesRegex(proof.ship.Stop, "Playwright test package") as stopped:
            proof._execute([sys.executable,"-c",script],self.repo,proof.environment(),10,"checks.2")
        self.assertNotIsInstance(stopped.exception, proof.CheckFailed)
        self.assertNotIn("sensitive data",str(stopped.exception))
        for code in (0,42):
            self.assertEqual(proof._execute([sys.executable,"-c",
                f"import sys;sys.stderr.write('ordinary assertion failed');sys.exit({code})"],
                self.repo,proof.environment(),10,"checks.2"),code)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="proof fixture ")
        self.addCleanup(tmp.cleanup)
        self.repo = Path(tmp.name)
        self.eng = self.repo / ".engine"
        self.golden = self.eng / "golden"
        (self.golden / "files").mkdir(parents=True)
        (self.golden / ".gitignore").write_text("files/\n")
        self.sample = self.golden / "files/private.txt"
        self.sample.write_text("private value")
        self.contract = self.golden / "golden.yaml"
        self.contract.write_text(
            "files:\n  - file: files/private.txt\n    path: [read]\n    expect: {count: 0}\n"
            "checks:\n  - kind: regression\n    check: read count\n"
            "    broken_run: python verify.py broken\n    run: python verify.py fixed\n")
        self.config = self.eng / "config.yaml"
        self.config.write_text(
            "branch: {base: main, feature: feature/demo}\ncommands:\n"
            "  e2e: python verify.py smoke\n  golden: python3 verify.py {case}\n")
        (self.repo / "verify.py").write_text(
            "import sys\nfrom pathlib import Path\n"
            "assert sys.argv[1] in ('smoke','files.1','fixed','broken')\n"
            "raw = Path('.engine/golden/files/private.txt').read_text()\nprint(raw)\n"
            "count = 1 if sys.argv[1]=='broken' else 0\n"
            "if count != 0: sys.exit(42)\n")
        self.cfg = dict(repo=str(self.repo), base_branch="main", protected_branches=["main"])

    def commit(self):
        def git(*args):
            return subprocess.check_output(["git", "-c", "user.name=test", "-c", "user.email=test", *args],
                                           cwd=self.repo, text=True).strip()
        git("init", "-q", "-b", "feature/demo")
        git("add", ".")
        git("commit", "-qm", "proof fixture")
        return git("rev-parse", "HEAD")

    def test_isolated_lanes_run_concurrently_and_preserve_order_and_controls(self):
        # Only self-contained, committed inputs are available in isolated checkouts.
        self.contract.write_text("checks:\n" + self.contract.read_text().split("checks:\n")[1])
        self.config.write_text(self.config.read_text() + "  test: python verify.py smoke\n")
        head = self.commit()
        self.cfg["verification_lanes"] = dict(workers=2, jobs=["test", "e2e", "checks.1"], prevention=True)
        barrier = threading.Barrier(2)
        paths = set()
        def job(argv, repo, env, limit, label, prefix):
            self.assertNotEqual(Path(repo), self.repo)
            if label in ("test", "e2e"):
                paths.add(repo)
                barrier.wait(10)
            return (42 if label.endswith(".broken") else 0), None
        with patch.object(proof, "_job", side_effect=job):
            evidence = proof.run(self.cfg, "feature/demo", head, proof.plan(self.repo)[2])
        self.assertEqual(len(paths), 2)
        self.assertTrue(all(not Path(path).exists() for path in paths))
        self.assertEqual([row["id"] for row in evidence["checks"]], [j[0] for j in proof.plan(self.repo)[0]])

    def test_priority_requires_two_passes_and_a_failure_never_retries_to_green(self):
        self.contract.write_text("checks:\n" + self.contract.read_text().split("checks:\n")[1])
        head = self.commit()
        self.cfg["verification_lanes"] = dict(workers=2, jobs=["e2e", "checks.1"], prevention=True,
                                              priority=["checks.1"])
        fingerprint = proof.plan(self.repo)[2]
        for outcomes in ([1], [0, 1], [0, 0]):
            ran = []
            def job(argv, repo, env, limit, label, prefix):
                ran.append(label)
                if label == "checks.1":
                    return outcomes[ran.count(label) - 1], None
                return (42 if label.endswith(".broken") else 0), None
            with patch.object(proof, "_job", side_effect=job):
                if 1 in outcomes:
                    with self.assertRaises(proof.CheckFailed):
                        proof.run(self.cfg, "feature/demo", head, fingerprint)
                else:
                    result = proof.run(self.cfg, "feature/demo", head, fingerprint)
                    self.assertEqual(result["checks"][1]["repeat_exit"], 0)
            self.assertEqual(ran, ["checks.1.broken"] + ["checks.1"] * len(outcomes)
                             + ([] if 1 in outcomes else ["e2e"]))

    def test_isolated_lanes_validate_jobs_and_prioritize_whole_rules(self):
        policy = dict(workers=2, jobs=["e2e", "layout"], prevention=True)
        jobs = [("prevent.save.A.broken", [], 42), ("prevent.save", [], 0),
                ("prevent.retry.B.broken", [], 42), ("prevent.retry", [], 0),
                ("e2e", [], 0), ("layout", [], 0)]
        batches = list(proof.verification_batches(jobs, policy, {"prevent.retry"}))
        self.assertEqual(batches[0], [jobs[2:4]])
        self.assertEqual(batches[1], [jobs[:2], [jobs[4]]])
        with self.assertRaises(proof.ship.Stop):
            list(proof.verification_batches(jobs, dict(policy, jobs=["unknown"]), set()))
        for width in (5, "auto"):
            self.assertGreaterEqual(proof.lane_policy(dict(verification_lanes=dict(policy, workers=width)))["workers"], 1)
        for bad in (dict(policy, workers=0), dict(policy, jobs=["e2e","e2e"]), dict(policy, prevention=1)):
            with self.assertRaises(proof.ship.Stop):
                proof.lane_policy(dict(verification_lanes=bad))

    def test_complete_case_coverage_and_cli_recheck(self):
        head = self.commit()
        args = ["--repo", str(self.repo), "--branch", "feature/demo", "--head", head]
        with contextlib.redirect_stdout(io.StringIO()) as out, patch.object(proof, "ThreadPoolExecutor") as pool:
            self.assertEqual(proof.main([*args, "--run"]), 0)
            pool.assert_not_called()
        self.assertNotIn("private", out.getvalue())
        value = json.loads(out.getvalue())
        self.assertEqual(value["cases"], 2)
        self.assertEqual([c["exit"] for c in value["checks"]], [0, 0, 42, 0])
        self.sample.write_text("different")
        with contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertEqual(proof.main([*args, "--expect", value["inputs"]]), 1)
        self.assertIn("inputs changed", err.getvalue())

    def test_dirty_product_after_test_never_gets_a_receipt(self):
        (self.repo / "verify.py").write_text("from pathlib import Path\nPath('changed').touch()\n")
        head = self.commit()
        with self.assertRaisesRegex(proof.ship.Stop, "Uncommitted"):
            proof.run(self.cfg, "feature/demo", head, proof.plan(self.repo)[2])

    def test_only_intended_failure_is_a_negative_control(self):
        with patch.object(proof.ship, "pin"):
            for code in (0, 1, 2):
                with self.subTest(code=code), patch.object(proof, "_execute", side_effect=[0, 0, code]):
                    with self.assertRaisesRegex(proof.ship.Stop, "expected 42"):
                        proof.run(self.cfg, "feature/demo", "head", proof.plan(self.repo)[2])

    def test_no_implicit_coverage_for_path_only_or_unconfigured_e2e(self):
        for commands, reason in [("test: echo ok", "commands.e2e"), ("e2e: echo ok", "files.1")]:
            self.config.write_text(f"commands:\n  {commands}\n")
            with self.assertRaisesRegex(proof.ship.Stop, reason):
                proof.plan(self.repo)

    def test_plan_expands_all_configured_checks_in_order(self):
        with self.config.open("a") as f:
            f.write("  build: node build.js\n  test: node test.js\n  lint: node lint.js\n"
                    "  e2e_full: node full.js\n  install: skip\n  run: skip\n")
        self.assertEqual([job[0] for job in proof.plan(self.repo)[0]],
                         ["lint", "build", "test", "e2e", "e2e_full", "files.1", "checks.1.broken", "checks.1"])

    def test_parallel_jobs_must_overlap_between_serial_steps(self):
        self.config.write_text("branch: {base: main, feature: feature/demo}\ncommands:\n"
                               "  e2e: python rendezvous.py before\nverification_parallel: [checks.1, checks.2]\n")
        self.contract.write_text("checks:\n" + "".join(
            f"  - kind: command\n    check: {name}\n    run: python rendezvous.py {name}\n"
            for name in ("first", "second", "after")))
        # The second process cannot finish until the first starts. The first must finish last.
        (self.repo / "rendezvous.py").write_text("""import sys, time
from pathlib import Path
folder = Path('.engine/sweep')
folder.mkdir(exist_ok=True)
name = sys.argv[1]
if name == 'after':
    assert (folder / 'first.done').exists() and (folder / 'second.done').exists()
elif name in ('first', 'second'):
    assert (folder / 'before.done').exists()
    (folder / name).touch()
    peer = 'second.done' if name == 'first' else 'first'
    while not (folder / peer).exists():
        time.sleep(0.01)
(folder / (name + '.done')).touch()
""")
        head = self.commit()
        self.cfg["verification_timeout_seconds"] = 10
        result = proof.run(self.cfg, "feature/demo", head, proof.plan(self.repo)[2])
        self.assertEqual([r["id"] for r in result["checks"]], ["e2e", "checks.1", "checks.2", "checks.3"])

    def test_invalid_parallel_groups_block_planning(self):
        base = self.config.read_text() + "  lint: echo lint\n  test: echo test\n  build: echo build\n"
        for value in ("true", "null", "e2e", "[e2e]", "[e2e, 1]", "[e2e, e2e]", "[e2e, missing]",
                      "[files.1, e2e]", "[e2e, checks.1]", "[checks.1.broken, checks.1]",
                      "[lint, build, test, e2e, files.1]"):
            self.config.write_text(base + f"verification_parallel: {value}\n")
            with self.subTest(value=value), self.assertRaisesRegex(proof.ship.Stop, "verification_parallel"):
                proof.plan(self.repo)

    def test_preflight_whole_group_then_pin_before_next_job(self):
        self.config.write_text(self.config.read_text() + "verification_parallel: [e2e, files.1]\n")
        args = (self.cfg, "feature/demo", "head", proof.plan(self.repo)[2])
        with patch.object(proof.ship, "pin"), patch.object(proof, "_job") as job:
            with self.assertRaisesRegex(proof.ship.Stop, "files.1 is outside"):
                proof.run(*args, guard=lambda cmd: "files.1" in cmd)
            job.assert_not_called()
        with patch.object(proof.ship, "pin", side_effect=[None, proof.ship.Stop("HEAD moved")]), \
                patch.object(proof, "_job", return_value=(0, None)) as job:
            with self.assertRaisesRegex(proof.ship.Stop, "HEAD moved"):
                proof.run(*args)
            self.assertEqual(job.call_count, 2)

    def test_parallel_failures_are_deterministic_and_stop_later_checks(self):
        self.config.write_text(self.config.read_text() + "verification_parallel: [e2e, files.1]\n")
        second = threading.Event()

        def fail(argv, repo, env, limit, label, prefix):
            self.assertEqual((env, limit, prefix), ({"test": "1"}, 900, ["sandbox"]))
            if label == "files.1":
                second.set()
                return 2, None
            self.assertTrue(second.wait(5))
            return 1, None

        with patch.object(proof.ship, "pin"), patch.object(proof, "_job", side_effect=fail) as job:
            with self.assertRaisesRegex(proof.ship.Stop, "e2e returned exit 1"):
                proof.run(self.cfg, "feature/demo", "head", proof.plan(self.repo)[2],
                          env={"test": "1"}, prefix=["sandbox"])
            self.assertEqual(job.call_count, 2)

    def test_parallel_golden_failures_keep_order_and_only_observed_defects(self):
        self.config.write_text(self.config.read_text() +
                               "verification_parallel: [checks.1, checks.2, checks.3, checks.4]\n")
        self.contract.write_text("checks:\n" + "".join(
            f"  - kind: command\n    check: item {i}\n    run: python verify.py {i}\n"
            for i in range(1, 6)))
        args = self.cfg, "feature/demo", "head", proof.plan(self.repo)[2]
        for codes, expected in [((42, 0, 42, 42), ("checks.3", "checks.4")),
                                ((42, 1, 42, 0), ()), ((1, 42, 0, 0), ()), ((42, 0, 0, 0), ())]:
            finished = threading.Event()

            def job(argv, repo, env, limit, label, prefix):
                if label == "e2e":
                    return 0, None
                if label == "checks.4":
                    finished.set()
                if label == "checks.1":
                    self.assertTrue(finished.wait(5))
                return codes[int(label[-1])-1], None

            with self.subTest(codes=codes), patch.object(proof.ship, "pin"), \
                    patch.object(proof, "_job", side_effect=job) as observed:
                with self.assertRaises(proof.CheckFailed) as caught:
                    proof.run(*args)
                self.assertEqual(caught.exception.label, "checks.1")
                self.assertEqual(caught.exception.actual, codes[0])
                self.assertEqual(caught.exception.sibling_checks, expected)
                self.assertCountEqual([c.args[4] for c in observed.call_args_list],
                                      ["e2e", "checks.1", "checks.2", "checks.3", "checks.4"])

    def test_golden_setup_error_cannot_be_hidden_by_a_parallel_defect(self):
        def check(job):
            if job[0] == "checks.1":
                failure = proof.CheckFailed("red")
                failure.label, failure.actual = job[0], 42
                raise failure
            raise proof.ship.Stop("test host unavailable")

        with self.assertRaisesRegex(proof.ship.Stop, "test host unavailable"):
            proof._parallel_checks(check, [("checks.1", [], 0), ("checks.2", [], 0)])

    def test_missing_or_nested_blank_expectations_and_path_escape(self):
        for expect in ("", "    expect: {x: [null]}\n", "    expect: {x: {y: ''}}\n"):
            self.contract.write_text("files:\n  - scenario: walk\n    path: [go]\n" + expect)
            with self.assertRaisesRegex(proof.ship.Stop, "blank"):
                proof.plan(self.repo)
        self.contract.write_text("files:\n  - file: ../config.yaml\n    real: false\n"
                                 "    path: [read]\n    expect: {x: false}\n")
        with self.assertRaisesRegex(proof.ship.Stop, "out-of-scope"):
            proof.plan(self.repo)

    def test_no_shell_expansion_or_hanging_checks(self):
        with self.assertRaises(proof.ship.Stop):
            proof._command("echo ok && echo failed", "test")
        with self.assertRaisesRegex(proof.ship.Stop, "timed out"):
            proof._execute([sys.executable, "-c", "import time; time.sleep(60)"], self.repo, None, 0.2, "slow")

    def test_playwright_rejects_skips_empty_expected_failures_and_retries(self):
        test = {"status": "expected", "expectedStatus": "passed", "results": [{"status": "passed"}]}
        stats = dict(expected=1, unexpected=0, flaky=0, skipped=0)
        report = dict(stats=stats, errors=[], suites=[{"suites": [{"specs": [{"tests": [test]}]}]}])
        self.assertEqual(proof.playwright_count(report, "pdf"), 1)
        for change in (dict(suites=[]), dict(errors=[{}]), dict(stats=dict(stats, skipped=1)),
                       dict(stats=dict(stats, flaky=1))):
            with self.assertRaises(proof.ship.Stop):
                proof.playwright_count({**report, **change}, "pdf")
        test.update(expectedStatus="failed", results=[{"status": "failed"}])
        with self.assertRaises(proof.ship.Stop):
            proof.playwright_count(report, "pdf")

    @unittest.skipUnless(shutil.which("node"), "Node required for the Playwright CLI fixture")
    def test_fbo_fixme_returns_zero_but_cannot_pass(self):
        fake = self.repo / "node_modules/@playwright/test/cli.js"
        fake.parent.mkdir(parents=True)
        fake.write_text("console.log(JSON.stringify({suites:[],errors:[],stats:{expected:0,skipped:1}}))")
        with self.assertRaisesRegex(proof.ship.Stop, "Playwright"):
            proof._job(["node", str(fake), "test"], self.repo, os.environ, 10, "existingTime", [])
