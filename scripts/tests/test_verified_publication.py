"""Exercise the builder handoff through a real local remote and a fake GitHub."""
import asyncio
import json
from pathlib import Path
import subprocess
import os
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "runner"))
import gwstack_runner as runner

gate = runner.prgate
pub, qa = gate.publication, gate.qa


def clean(**more):
    return dict(dict(verdict="clean", stage="Local", risk="low", branch="gw/test", head="a"*40,
                     summary="Checked retries", red=[], yellow=[], blue=[], resolved=[]), **more)


class Policy(unittest.TestCase):
    def test_no_missing_stale_or_colored_approval(self):
        for row in [None, {}, clean(red=["one"]), clean(yellow=["one"]),
                    clean(head="c"*40), clean(branch="gw/else"), clean(verdict="blocked"),
                    clean(blue=0), clean(stage="PR"), clean(risk="unknown")]:
            self.assertFalse(qa.approved([row] if row is not None else [], "gw/test", "a"*40, "Local"))
        # Blue findings are reported follow-ups and do not hold a change.
        self.assertTrue(qa.approved([clean(blue=["rename helper"])], "gw/test", "a"*40, "Local"))
        self.assertFalse(qa.valid(clean(verdict="changes", blue=["rename helper"]), {}))
        self.assertFalse(qa.valid({"verdict": "clean"}, {}))

    def test_no_silent_disappearance(self):
        rows = [clean(verdict="changes", yellow=["bad label"])]
        self.assertFalse(qa.valid(clean(), qa.previous(rows)))
        self.assertFalse(qa.valid(clean(resolved=["Y2: fixed"]), qa.previous(rows)))
        self.assertTrue(qa.valid(clean(resolved=["Y1: label corrected"]), qa.previous(rows)))
        self.assertFalse(qa.valid(clean(verdict="changes", red=["new issue"]), qa.previous(rows)))

    def test_old_blue_needs_no_wording_match_and_is_carried_forward(self):
        prior = qa.previous([clean(blue=["rename helper", "tidy log text"])])
        row = clean(blue=["Rename the helper"], resolved=["B2: log text tidied"])
        self.assertTrue(qa.valid(row, prior))
        self.assertEqual(qa.carry_blue(row, prior)["blue"], ["Rename the helper", "rename helper"])

    def test_one_summary_no_phantom_zero(self):
        body = qa.render([], "a"*40, "pending", "Not verified yet")
        self.assertNotIn("🔴", body)
        self.assertIn("Not verified yet", body)
        api = Mock(return_value=[{"id": 3, "body": body}])
        qa.sync(api, "org/repo", 4, body)
        self.assertEqual(api.call_count, 1)
        rows = [clean(verdict="changes", yellow=["wrong | input"]), clean(resolved=["Y1: rejected"])]
        updated = qa.render(rows, "a"*40, "green", "Local verification passed")
        self.assertIn("| 0 | 1 | 0 |", updated)
        self.assertIn("| 0 | 0 | 0 |", updated)
        self.assertIn("Y1: rejected", updated)
        qa.sync(api, "org/repo", 4, updated)
        api.assert_called_with("org/repo", "issues/comments/3", "PATCH", {"body": updated})

    def test_no_direct_builder_publication(self):
        for cmd in ("gh pr create --draft", "gh -R org/repo pr create", "gh pr ready 3",
                    "gh api repos/a/b/pulls -f title=x", "git -C demo push origin gw/x",
                    "gh api graphql -f query='mutation { createPullRequest(...) }'"):
            self.assertTrue(runner.guard_bash(cmd, [], gated=True), cmd)


class Recovery(unittest.TestCase):
    def test_a_stopped_gate_claim_is_requeued_and_never_deleted(self):
        folder = Path(tempfile.mkdtemp())
        (folder / "gw-a.reviewing").write_text("old claim")
        (folder / "gw-b.reviewing").write_text("older claim")
        (folder / "gw-b.json").write_text("newer request")
        pub.recover(folder)
        self.assertEqual((folder / "gw-a.json").read_text(), "old claim")
        self.assertEqual((folder / "gw-b.json").read_text(), "newer request")
        self.assertEqual((folder / "gw-b.orphaned").read_text(), "older claim")
        self.assertFalse(list(folder.glob("*.reviewing")))
        pub.recover(folder / "missing")


class Turns(unittest.TestCase):
    def test_a_review_out_of_turns_retries_once_with_more_turns(self):
        tmp = Path(tempfile.mkdtemp())
        cfg = dict(repo=str(tmp), state_dir=str(tmp / "state"),
                   delivery=dict(feature="feature", repository="org/repo"))
        seen = []

        async def paid(scoped, cap, job):
            return await job()

        async def reviewer(scoped, branch, head, cap):
            seen.append(scoped.get("_review_turns"))
            if len(seen) == 1:
                return dict(ok=False, subtype="error_max_turns", summary="out of turns", cost_usd=2.5)
            return dict(ok=True, subtype="success", cost_usd=3, report=clean(head=head, branch=branch))

        row = asyncio.run(pub.check(cfg, dict(feature="feature"), tmp, "gw/test", "a"*40, "b"*40, "proof",
                                    [], "Local", reviewer, paid, lambda books: 50))
        self.assertEqual(seen, [None, 80])
        self.assertEqual(row["verdict"], "clean")


class Pipeline(unittest.TestCase):
    def test_local_failure_repair_and_single_draft(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo = root / "repo"
            repo.mkdir()

            def git(*args):
                return gate.git(repo, *args)

            git("init", "-q", "-b", "feature")
            git("config", "user.name", "Test")
            git("config", "user.email", "test@example.org")
            (repo / ".engine").mkdir()
            (repo / ".engine/config.yaml").write_text("branch:\n  base: main\n  feature: feature\n")
            git("add", ".")
            git("commit", "-qm", "base")
            remote = root / "origin.git"
            git("clone", "--bare", str(repo), str(remote))
            git("remote", "add", "origin", str(remote))
            git("checkout", "-qb", "gw/test")
            body = root / "body"
            body.write_text("Fix retries")
            cfg = dict(repo=str(repo), state_dir=str(root / "state"), protected_branches=["main"], base_branch="main",
                       delivery=dict(gate="sprint", enabled=True, autonomous=True, allow=["merge", "draft"],
                                     feature="feature", repository="org/repo"))
            calls = []

            def api(remote, path, method="GET", data=None):
                calls.append((path, method, data))
                if path == "pulls":
                    return dict(number=1, state="open", draft=True, head=dict(ref="gw/test", sha=git("rev-parse", "HEAD")),
                                base=dict(ref="feature"))
                if path.startswith("compare/"):
                    return dict(status="ahead")
                return []

            async def paid(cfg, cap, job):
                return await job()

            async def reviewer(cfg, branch, head, cap):
                self.assertTrue(cfg["_strict"])
                self.assertEqual(gate.git(cfg["repo"], "rev-parse", "HEAD"), head)
                self.assertIn("proof passed", cfg["_pr_ci"])
                return dict(ok=True, report=clean(head=head, **finding))

            def check(remote_name, branch, sha):
                self.assertEqual(gate.git(remote, "rev-parse", branch), sha)

            cmd = [sys.executable, "-B", str(ROOT / "runner/gwstack_request.py"), "--title", "Retry",
                   "--body-file", str(body), "--", sys.executable, "-c"]
            with patch.object(gate.shadow, "origin", return_value="org/repo"), patch.object(
                    gate.delivery, "check_ref", side_effect=check):
                for i, finding in enumerate([dict(verdict="changes", yellow=["add retry"]),
                                             dict(resolved=["Y1: added retry"])]):
                    (repo / "app").write_text(str(i))
                    git("add", "app")
                    git("commit", "-qm", str(i))
                    bad = subprocess.run(cmd + ["raise SystemExit(1)"], cwd=repo, capture_output=True)
                    self.assertNotEqual(bad.returncode, 0)
                    self.assertFalse(list(qa.inbox(repo).glob("*.json")))
                    subprocess.run(cmd + ["print('proof passed')"], cwd=repo, check=True)
                    asyncio.run(pub.requests(cfg, [], 1, reviewer, paid, lambda c: 5, api, lambda c: False))
                    result = json.loads(next(qa.inbox(repo).glob("*.result")).read_text())
                    self.assertEqual(result.get("verdict"), "clean" if i else "changes", result)
                    if not i:
                        self.assertFalse(calls)
                        self.assertEqual(gate.git(remote, "branch", "--list", "gw/test"), "")
                self.assertEqual(len([c for c in calls if c[0] == "pulls"]), 1)
                created = next(c for c in calls if c[0] == "pulls")
                self.assertTrue(created[2]["draft"])
                self.assertIn(("compare/" + gate.git(repo, "rev-parse", "feature") + "...feature", "GET", None), calls)
                self.assertIn("Y1: added retry", calls[-1][2]["body"])


class Parallel(unittest.TestCase):
    def test_queued_commits_are_reviewed_side_by_side_in_their_own_slots(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            subprocess.run(["git", "init", "-q", str(repo)], check=True)
            folder = qa.inbox(repo)
            folder.mkdir(parents=True)
            for name in ("a", "b", "c"):
                (folder / f"{name}.json").write_text(json.dumps(dict(branch="gw/" + name)))
            cfg = dict(repo=str(repo), delivery=dict(allow=["draft"]))
            running, seen, slots_used = [0], [], set()

            async def process(cfg, file, listed, reviewer, paid, budget_left, api, paused, slot=0):
                running[0] += 1
                seen.append(running[0])
                slots_used.add(slot)
                await asyncio.sleep(0.01)
                running[0] -= 1
                return dict(verdict="clean")

            async def go():
                slots = asyncio.Queue()
                for i in range(2):
                    slots.put_nowait(i)
                return await pub.requests(cfg, [], 3, None, None, None, None, lambda c: False, slots)

            with patch.object(pub, "process", process):
                left = asyncio.run(go())
            self.assertEqual(left, 0)
            self.assertEqual(max(seen), 2)  # two at once, never more than the slots
            self.assertEqual(slots_used, {0, 1})
            self.assertEqual(sorted(p.name for p in folder.iterdir()), ["a.result", "b.result", "c.result"])

    def test_a_commit_queued_mid_review_starts_as_soon_as_a_slot_frees(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            subprocess.run(["git", "init", "-q", str(repo)], check=True)
            folder = qa.inbox(repo)
            folder.mkdir(parents=True)
            (folder / "a.json").write_text(json.dumps(dict(branch="gw/a")))
            cfg = dict(repo=str(repo), delivery=dict(allow=["draft"]))
            release, started = {}, []

            async def process(cfg, file, listed, reviewer, paid, budget_left, api, paused, slot=0):
                started.append((file.stem, slot))
                release[file.stem] = asyncio.Event()
                await release[file.stem].wait()
                return dict(verdict="clean")

            def one_slot():
                slots = asyncio.Queue()
                slots.put_nowait(0)
                return slots

            async def go():
                calm = lambda c: False
                await pub.requests(cfg, [], 5, None, None, None, None, calm, one_slot(), wait=False)
                await asyncio.sleep(0)
                self.assertEqual(started, [("a", 0)])
                self.assertTrue(pub.busy())
                (folder / "b.json").write_text(json.dumps(dict(branch="gw/b")))
                # The only slot is taken: b waits, a's claim is kept, nothing blocks the pass.
                await pub.requests(cfg, [], 5, None, None, None, None, calm, one_slot(), wait=False)
                await asyncio.sleep(0)
                self.assertEqual(started, [("a", 0)])
                self.assertTrue((folder / "a.reviewing").exists() and (folder / "b.json").exists())
                release["a"].set()
                await asyncio.sleep(0.01)
                await pub.requests(cfg, [], 5, None, None, None, None, calm, one_slot(), wait=False)
                await asyncio.sleep(0)
                self.assertEqual(started, [("a", 0), ("b", 0)])
                release["b"].set()
                await asyncio.sleep(0.01)
                self.assertFalse(pub.busy())

            with patch.object(pub, "process", process), patch.dict(pub.RUNNING, clear=True):
                asyncio.run(go())
            self.assertEqual(sorted(p.name for p in folder.iterdir()), ["a.result", "b.result"])

    def test_a_gate_side_failure_puts_the_request_back_a_few_times(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            subprocess.run(["git", "init", "-q", str(repo)], check=True)
            folder = qa.inbox(repo)
            folder.mkdir(parents=True)
            (folder / "a.json").write_text(json.dumps(dict(branch="gw/a")))
            cfg = dict(repo=str(repo), delivery=dict(allow=["draft"]))

            async def process(*args, **kwargs):
                raise subprocess.CalledProcessError(128, ["git", "clone"], stderr="SSL connection timeout")

            with patch.object(pub, "process", process), patch.dict(pub.RETRIES, clear=True):
                for _ in range(pub.INFRA_RETRIES):
                    asyncio.run(pub.requests(cfg, [], 5, None, None, None, None, lambda c: False))
                    self.assertEqual(sorted(p.name for p in folder.iterdir()), ["a.json"])
                asyncio.run(pub.requests(cfg, [], 5, None, None, None, None, lambda c: False))
            self.assertEqual(sorted(p.name for p in folder.iterdir()), ["a.result"])
            self.assertEqual(json.loads((folder / "a.result").read_text())["verdict"], "blocked")

    def test_extra_gate_clones_copy_the_local_repository(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo = root / "lead"
            subprocess.run(["git", "init", "-q", str(repo)], check=True)
            subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q",
                            "--allow-empty", "-m", "x"], check=True)
            url = "https://github.com/acme/app.git"
            subprocess.run(["git", "-C", str(repo), "remote", "add", "origin", url], check=True)
            cfg = dict(repo=str(repo))
            rule = dict(checkout=str(root / "gate" / "checkout"))
            with patch.object(gate.shadow, "origin", lambda path: "acme/app"):
                path = gate.checkout(cfg, rule, "acme/app", slot=2)
            self.assertEqual(path.name, "checkout-2")
            self.assertEqual(gate.git(path, "remote", "get-url", "origin"), url)
            self.assertEqual(gate.git(path, "rev-parse", "HEAD"), gate.git(repo, "rev-parse", "HEAD"))

    def test_a_branch_behind_the_feature_is_reviewed_and_only_a_conflict_sends_it_back(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            origin = root / "origin"
            run = lambda path, *a: gate.git(path, "-c", "user.name=t", "-c", "user.email=t@t", *a)
            subprocess.run(["git", "init", "-q", "-b", "feature", str(origin)], check=True)
            (origin / "a.txt").write_text("one\n")
            run(origin, "add", ".")
            run(origin, "commit", "-qm", "base")
            lead = root / "lead"
            subprocess.run(["git", "clone", "-q", str(origin), str(lead)], check=True)
            run(lead, "checkout", "-qb", "gw/x")
            (lead / "b.txt").write_text("mine\n")
            run(lead, "add", ".")
            run(lead, "commit", "-qm", "work")
            head = run(lead, "rev-parse", "HEAD")
            (origin / "c.txt").write_text("sibling\n")   # a sibling PR merged meanwhile, no overlap
            run(origin, "add", ".")
            run(origin, "commit", "-qm", "sibling")
            cfg = dict(repo=str(lead))
            rule = dict(feature="feature", checkout=str(root / "gate" / "checkout"))
            request = dict(branch="gw/x", head=head)
            with patch.object(gate.shadow, "origin", lambda path: "org/repo"):
                path, base = pub.prepare_local(cfg, rule, "org/repo", request, "gw/x")
                self.assertEqual(base, run(lead, "merge-base", "HEAD", "origin/feature"))
                self.assertEqual(run(path, "rev-parse", "HEAD"), head)
                (origin / "b.txt").write_text("theirs\n")   # now a sibling touches the same file
                run(origin, "add", ".")
                run(origin, "commit", "-qm", "clash")
                with self.assertRaisesRegex(gate.ship.Stop, "Conflicts with the feature branch"):
                    pub.prepare_local(cfg, rule, "org/repo", request, "gw/x")

    def test_a_review_with_bad_bookkeeping_is_retried_once_with_the_exact_ids(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = dict(provider="claude", repo=tmp, state_dir=tmp)
            rows = [clean(verdict="changes", yellow=["add retry"])]
            answers = [clean(head="a" * 40, verdict="changes", yellow=["add a retry loop"]),   # reworded: invalid
                       clean(head="a" * 40, resolved=["Y1: retry added"])]
            prompts = []

            async def reviewer(scoped, branch, head, cap):
                prompts.append(scoped["_pr_ci"])
                return dict(ok=True, report=answers[len(prompts) - 1])

            async def paid(scoped, cap, job):
                return await job()

            row = asyncio.run(pub.check(cfg, dict(feature="feature"), Path(tmp), "gw/test", "a" * 40, "b" * 40,
                                        "proof", rows, "Local", reviewer, paid, lambda books: 100))
            self.assertEqual(row["verdict"], "clean")
            self.assertEqual(len(prompts), 2)
            self.assertIn("Use only these IDs: Y1", prompts[1])

    def test_overlapping_sessions_each_release_only_their_own_reservation(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = dict(provider="claude", state_dir=tmp)

            async def job(cost, wait):
                await asyncio.sleep(wait)
                return dict(ok=True, cost_usd=cost, spell="review")

            async def go():
                await asyncio.gather(runner.paid(cfg, 15, lambda: job(2.0, 0.02)),
                                     runner.paid(cfg, 15, lambda: job(3.0, 0.01)))

            with patch.object(runner, "log_step"):
                asyncio.run(go())
            self.assertAlmostEqual(runner.spent_today(cfg), 5.0)


class Rounds(unittest.TestCase):
    def test_local_rounds_since_the_last_clean_pr_review_are_counted(self):
        row = lambda stage, verdict: dict(stage=stage, verdict=verdict, head="h")
        rows = [row("Local", "changes"), row("PR", "clean"), row("Local", "changes"), row("Local", "blocked"),
                row("PR", "changes"), row("Local", "changes"), row("Local", "clean")]
        self.assertEqual(pub.local_rounds(rows), 3)
        self.assertEqual(pub.local_rounds([]), 0)
        rescued = rows + [dict(row("Local", "changes"), rescue=True)]
        self.assertEqual((pub.local_rounds(rescued), pub.local_rounds(rescued, True)), (3, 1))

    def test_only_the_gate_accepts_yellow_as_follow_ups_and_never_red(self):
        base = dict(stage="Local", branch="b", head="h", verdict="changes", risk="low", summary="s",
                    red=[], yellow=["add retry"], blue=[], resolved=[])
        self.assertFalse(qa.approved([base], "b", "h", "Local"))
        self.assertTrue(qa.approved([dict(base, followups_ok=True)], "b", "h", "Local"))
        self.assertFalse(qa.approved([dict(base, followups_ok=True, red=["loses data"])], "b", "h", "Local"))
        self.assertFalse(qa.approved([dict(base, followups_ok=True)], "b", "other", "Local"))


class ProofScripts(unittest.TestCase):
    def test_a_proof_script_outside_the_commit_travels_with_the_request(self):
        sys.path.insert(0, str(ROOT / "runner"))
        import gwstack_request as request
        with tempfile.TemporaryDirectory() as repo, tempfile.TemporaryDirectory() as outside:
            subprocess.run(["git", "init", "-q", repo], check=True)
            Path(repo, "in.sh").write_text("echo inside\n")
            Path(outside, "proof.sh").write_text("dotnet test --filter SplitGroup\n")
            here = os.getcwd()
            os.chdir(repo)
            self.addCleanup(os.chdir, here)
            text = request.scripts(["bash", str(Path(outside, "proof.sh")), "in.sh", "--filter", "x"])
        self.assertIn("dotnet test --filter SplitGroup", text)
        self.assertNotIn("echo inside", text)   # the reviewer already reads files in the commit


class Convergence(unittest.TestCase):
    def test_a_commit_already_reviewed_clean_is_not_reviewed_again(self):
        clean = dict(head="a" * 40, stage="Local", verdict="clean")
        later = [clean, dict(head="a" * 40, stage="Local", verdict="blocked")]
        self.assertIs(pub.reviewed_clean(later, "a" * 40), clean)
        self.assertIsNone(pub.reviewed_clean(later, "b" * 40))
        self.assertIsNone(pub.reviewed_clean([clean, dict(head="a" * 40, stage="Local", verdict="changes")], "a" * 40))
        self.assertIsNone(pub.reviewed_clean([dict(clean, stage="PR")], "a" * 40))

    def test_a_re_review_raises_new_yellow_only_on_changed_code(self):
        with tempfile.TemporaryDirectory() as repo:
            def git(*args):
                return subprocess.run(["git", "-C", repo, *args], check=True, capture_output=True,
                                      text=True).stdout.strip()
            git("init", "-q")
            git("config", "user.email", "t@t")
            git("config", "user.name", "t")
            Path(repo, "a.cs").write_text("1")
            git("add", ".")
            git("commit", "-qm", "1")
            first = git("rev-parse", "HEAD")
            Path(repo, "b.cs").write_text("2")
            git("add", ".")
            git("commit", "-qm", "2")
            second = git("rev-parse", "HEAD")
            rows = [dict(head=first, verdict="changes")]
            text = pub.since_last_round(Path(repo), rows, second)
            self.assertIn("only these files changed: b.cs", text)
            self.assertIn(first[:12], text)
            self.assertEqual(pub.since_last_round(Path(repo), [], second), "")
