"""Real local Git and host checks. GitHub, Linear, model and sandbox adapters are test doubles."""
import asyncio
from copy import deepcopy
import json
from pathlib import Path
import subprocess
from types import SimpleNamespace
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parent))
import test_delivery as trials
import gwstack_operator as op
import gwstack_progress as progress

r, git, remote = op.r, trials.git, trials.REMOTE


class Release(unittest.TestCase):
    def setUp(self):
        f = trials.TicketLifecycle()
        f.setUp()
        self.addCleanup(f.doCleanups)
        f.engine_policy()
        self.f = f
        self.repo = repo = f.v.repo
        root = f.v.root.resolve()
        self.bare = root/"bare"
        self.landing = root/"landing"
        self.cfg = cfg = f.cfg
        cfg["codex"].update(run_sessions=60, daily_sessions=60, ticket_checks={"T1":["checks.1"],"T2":["checks.2"]})
        keys = ["DEMO-1","DEMO-2"]
        cfg["delivery"].update(rolling_delivery=True, tickets=keys, linear_completion={"issues":keys},
                               landing_repo=str(self.landing), open_ready_prs=True)
        self.rows = {k:dict(deepcopy(f.issue), id=k, identifier=k) for k in keys}
        self.changes, self.pulls, self.merges, self.calls = [], [], [], []
        self.ci = "green"
        self.landed_state = "green"
        self.verdict = "clean"
        self.landed_calls = 0
        self.plan = repo/".engine/plan.md"
        self.plan.write_text("## Milestone 0\n| Id | Title | Department | Blocked by | State | PR | Linear | Touches |\n"
            "| T1 | Math | api | | todo | | DEMO-1 | app.py |\n"
            "| T2 | Report | web | | todo | | DEMO-2 | display.py |\n")
        (repo/".engine/golden/.gitignore").write_text("files/\n")
        (repo/".engine/golden/golden.yaml").write_text(
            "files:\n  - file: files/sample.txt\n    path: [search]\n    expect: {count: 1}\n"
            "    run: python test.py\nchecks:\n" + "".join(
            f"  - check: result {i}\n    kind: flow\n    path: [search]\n    run: python test.py\n    accepts_ticket: T{i}\n"
            for i in (1,2)))
        (repo/"test.py").write_text("import app, display\nfrom pathlib import Path\n"
            "assert app.result==42 and display.value in (0,3)\n"
            "assert Path('.engine/golden/files/sample.txt').read_text() == 'only-on-host'\n")
        (repo/"display.py").write_text("value = 0\n")
        git(repo,"add",".")
        git(repo,"commit","-qm","scope")
        self.base = git(repo,"rev-parse","HEAD")
        git(root,"clone","-q","--bare",str(repo),str(self.bare))
        git(root,"clone","-q",str(self.bare),str(self.landing))
        for directory in (repo, self.landing):
            samples = directory / ".engine/golden/files"
            samples.mkdir(exist_ok=True)
            (samples/"sample.txt").write_text("only-on-host")
        git(repo,"remote","set-url","origin",str(self.bare))
        self.records = {}
        for i,(name,content) in enumerate([("app.py","result = 42\n"),("display.py","value = 3\n")],1):
            path = root/f"task-{i}"
            git(root,"clone","-q",str(self.bare),str(path))
            (path/name).write_text(content)
            git(path,"commit","-qam",f"DEMO-{i} original")
            tip = git(path,"rev-parse","HEAD")
            ref = "refs/gwstack/reviewed/"+tip
            git(repo,"fetch","-q",str(path),tip+":"+ref)
            (repo/name).write_text(content)
            self.records[f"DEMO-{i}"] = dict(ticket=f"T{i}",head=tip,base=self.base,
               repo=str(repo.resolve()),status="integrated",ref=ref,branch="feature",
               rounds=[dict(head=tip,base=self.base,checks=[f"checks.{i}"],findings=[],
                            risk="low",verdict="clean") for _ in range(2)])
        self.plan.write_text(self.plan.read_text().replace("todo","done"))
        git(repo,"commit","-qam","combined feature")
        self.head = git(repo,"rev-parse","HEAD")
        self.state = Path(cfg["state_dir"])
        for record in self.records.values():
            record["integrated"] = self.head
            r.atomic_json(self.state/"units"/(record["head"]+".json"),record)
        # No operation in this test can reach the network or a live model.
        def origin(path):
            self.assertEqual(Path(git(path,"remote","get-url","origin")).resolve(),self.bare.resolve())
            return remote
        for obj,name,stub in [
            (r.shadow,"origin",origin),(r.shadow,"github",self.snapshot),
            (r.delivery,"api",self.api),(r.codex,"invoke",self.respond),
            (r.codex,"verification_prefix",lambda _: [sys.executable,"-c",
                     "import subprocess,sys;sys.exit(subprocess.call(sys.argv[1:]))"]),
            (r.shadow.pr_ci,"evidence",lambda *_a,**_k: (self.ci,self.evidence())),
            (r.shadow.pr_ci,"landed_ci", self.landed_ci)]:
            self.enterContext(patch.object(obj,name,stub))
        # Resume the fixture at the post-integration review boundary. Worker admission
        # and return are separately tested in test_operator and test_private_progress.
        w = self.window = object.__new__(op.Window)
        w.cfg, w.policy = cfg, cfg["delivery"]
        w.base = w.published = self.base
        w.bindings = r.delivery.publication_scope(cfg, self.base)
        w.prs, w.publications, w.landings, w.series = {}, {}, {}, None
        w.finished_delivery, w.deferred = [], []
        w.completions = {}
        w.lineage, w.query = None, self.query
        w.approval = {"fixture":True}
        w.profile,w.seal = op.digest(cfg),op.digest(w.approval)
        w.current = lambda seal:seal==w.seal
        w.path = self.state/"window.json"
        w.channel = SimpleNamespace(_read=lambda issue:self.rows[issue],tracker=SimpleNamespace(plan={"rollup":{}}))
        w.mark("reviewing")

    def respond(self,cfg,phase,prompt):
        repo = cfg["repo"]
        self.assertFalse((Path(repo)/".engine/golden/files").exists())
        self.assertNotIn("only-on-host",prompt)
        head = git(repo,"rev-parse","HEAD")
        self.calls.append((phase,head,cfg["_pr_base"]))
        rep = dict(branch=git(repo,"branch","--show-current"),head=head,summary="fixture",patterns=[])
        if phase=="review":
            rep.update(verdict=self.verdict,risk="low",findings=[] if self.verdict=="clean" else
                       [dict(priority="yellow",title="Needs change",evidence="fixture")])
        else:
            self.assertEqual(phase,"sweep")
            rep.update(spell="sweep",outcome="done",golden={"pass":3,"total":3},
                       e2e_passed=True,sweep_clean=True,open_bugs=0,pipeline_eval=None)
        return rep,{"turns":1}

    def evidence(self):
        return dict(ready_event=0,workflow_runs={"ci.yml":dict(id=2,jobs={"test":1},
                    attempt=1,merge=self.pulls[-1]["merge_commit_sha"])})

    def landed_ci(self,*_):
        self.landed_calls += 1
        return {"attempt":1}

    def snapshot(self,*_,**kwargs):
        rows = [dict(self.f.v.pr,number=p["number"],branch=p["head"]["ref"],head_sha=p["head"]["sha"],
                     base_sha=p["base"]["sha"],tickets=[p["title"].split()[0]],ci=self.ci,ci_evidence=self.evidence())
                for p in self.pulls if p["state"]=="open"]
        return dict(self.f.v.snap,prs=rows,ci=self.landed_state,
                    head=git(self.bare,"rev-parse","feature"),captured_at=r.gwstack.now())

    def api(self,repo,path,method="GET",data=None):
        self.assertEqual(repo,remote)
        if path.startswith("git/ref/heads/"):
            branch=path[len("git/ref/heads/"):]
            return dict(ref="refs/heads/"+branch,object={"sha":git(self.bare,"rev-parse",branch)})
        if path.startswith("pulls?"):
            return [p for p in self.pulls if p["state"]=="open"]
        if path=="pulls" and method=="POST":
            self.assertFalse(data["draft"])
            self.assertFalse(any(p["state"]=="open" for p in self.pulls))
            info=dict(id=1,full_name=repo)
            number=len(self.pulls)+7
            p=dict(self.f.v.remote,number=number,merge_commit_sha=str(number)*40,merged_at=None,
                title=data["title"],body=data["body"],
                base=dict(ref="feature",sha=git(self.bare,"rev-parse","feature"),repo=info),
                head=dict(ref=data["head"],sha=git(self.bare,"rev-parse",data["head"]),repo=info))
            self.pulls.append(p)
            return p
        p=self.pulls[-1]
        tip=p["head"]["sha"]
        if path==f"pulls/{p['number']}":
            return p
        if path.endswith("/reviews?per_page=100"):
            return []
        if path.endswith("/merge") and method=="PUT":
            self.assertEqual(data,dict(sha=tip,merge_method="squash"))
            self.assertEqual(self.ci,"green")
            base=git(self.bare,"rev-parse","feature")
            self.assertEqual(git(self.bare,"rev-parse",tip+"^"),base)
            head=git(self.bare,"commit-tree",tip+"^{tree}","-p",base,"-m",p["title"])
            git(self.bare,"update-ref","refs/heads/feature",head,base)
            self.merges.append(head)
            p.update(state="closed",merged_at="now")
            return dict(merged=True,sha=head)
        if path.startswith(("git/commits/","commits/")):
            head=path.split("/")[-1]
            tree=dict(sha=git(self.bare,"rev-parse",head+"^{tree}"))
            return dict(sha=head,parents=[dict(sha=git(self.bare,"rev-parse",head+"^"))],
                        commit=dict(tree=tree),tree=tree)
        self.fail((method,path))

    def query(self,doc,data):
        if doc == op.batches.OPEN:
            return dict(issues=dict(nodes=[deepcopy(i) for i in self.rows.values()
                        if i["state"]["type"] != "completed"], pageInfo={"hasNextPage":False}))
        issue=self.rows[data["id"]]
        if doc in (progress.READ,r.delivery.ISSUE_QUERY):
            return dict(issue=deepcopy(issue))
        self.assertEqual(doc,progress.UPDATE)
        self.assertEqual(data["input"],{"stateId":"done"})
        self.assertEqual(len(self.merges),2)
        self.assertGreaterEqual(self.landed_calls,2)
        self.changes.append(data["id"])
        issue.update(state=self.f.done,updatedAt="v2")
        return dict(issueUpdate=dict(success=True,issue=dict(id=issue["id"])))

    def begin(self):
        w=self.window
        proof=r.proof.run(self.cfg,"feature",self.head,r.proof.plan(self.repo)[2])
        qa=r.delivery.host_receipt(self.cfg,dict(verification=proof,branch="feature",head=self.head,
                verdict="clean",risk="low",outcome="done"))
        r.atomic_json(self.state/"qa-delivery.json",qa)
        w.begin_series(self.cfg,"feature",self.head,w.guard,r.atomic_json)
        first=self.pulls[0]
        w.prs={"DEMO-1":first["number"]}
        w.publications={"DEMO-1":dict(pr=first["number"],head=first["head"]["sha"],base=self.base)}
        w.mark("ci")

    def step(self):
        return asyncio.run(self.window.delivery_step(self.f.v.args.config))

    def groups(self):
        previous = None
        for i, (issue, row) in enumerate(self.records.items()):
            member = object.__new__(op.Window)
            path = self.landing.parent / ("review-" + str(i))
            git(self.landing.parent, "clone","-q",str(self.bare),str(path))
            git(path,"fetch","-q",str(self.repo),row["ref"]+":"+row["ref"])
            git(path,"merge","--ff-only",row["head"])
            r.parallel._mark(path/".engine/plan.md",[row["ticket"]])
            git(path,"commit","-qam","integrate")
            revision = git(path,"rev-parse","HEAD")
            unit = dict(row,repo=str(path),integrated=revision)
            r.atomic_json(self.state/"units"/(row["head"]+".json"),unit)
            member.full_profile = op._project(self.cfg)
            member.cfg = deepcopy(self.cfg)
            member.cfg["repo"] = str(path)
            member.policy = member.cfg["delivery"]
            member.policy.update(tickets=[issue],linear_completion=dict(issues=[issue]))
            member.base = self.base
            member.bindings = r.delivery.publication_scope(member.cfg, self.base)
            member.previous = previous
            member.query = self.query
            member.approval = {"fixture":issue}
            member.profile, member.seal = op.digest(member.cfg), op.digest(member.approval)
            member.current = lambda token, expected=member.seal:token == expected
            member.path = self.state/(issue+".json")
            member.successor = member.path.with_suffix(".next")
            member.state = "integrated"
            member.receipt = {"ticket":issue}
            journal = self.state/(issue+"-tracker.json")
            r.atomic_json(journal,member.receipt)
            member.channel = SimpleNamespace(closed=True, failed=False, _read=self.window.channel._read,
                tracker=SimpleNamespace(plan={"rollup":{}},path=journal,versions=[issue]),
                session=SimpleNamespace(validate=lambda _:None),_return_id=op.digest,
                return_id=op.digest(member.receipt),journal_id=op.digest(member.receipt))
            record = dict(head=revision,receipt=member.channel.return_id,journal=member.channel.journal_id,
                          units={unit["ticket"]:op.digest(unit)})
            r.atomic_json(member.path,record)
            member.checkpoint_id = op.digest(record)
            if previous:
                member.lineage = previous.checkpoint_id
                r.atomic_json(previous.successor,dict(predecessor=member.lineage,successor=member.seal))
            previous = member
        return previous

    def test_two_closed_groups_require_full_scope_and_reverify_combined_tree(self):
        latest = self.groups()
        destination = self.landing.parent/"assembled"
        with self.assertRaisesRegex(r.ship.Stop,"closed groups"):
            op.JoinedRelease(self.cfg,latest.previous,destination)
        offers = []
        def provision(previous,remaining):
            offers.append(remaining)
            return self.cfg, {}, {}, {"run":str(len(offers))}, None
        async def exchange(*args,previous,check_offer):
            member = latest if previous else latest.previous
            check_offer(dict(head=self.base,queue=dict(next=dict(plan=dict(tasks={
                v["id"]:[k] for k,v in member.bindings.items()})),holds={},
                deferred={"DEMO-2":["worker_capacity"]} if not previous else {"DEMO-1":["DEMO-1"]})))
            return member
        with patch.object(op,"north_star_run",exchange):
            release = asyncio.run(op.north_star_groups(self.cfg,provision,None,self.query,None,None,
                                                       self.f.v.args.config,destination))
        self.assertEqual(offers,[("DEMO-1","DEMO-2"),("DEMO-2",)])
        self.assertEqual(release.state,"delivered")
        self.assertEqual((len(self.pulls),len(self.merges)),(2,2))
        self.assertEqual(self.changes,["DEMO-1","DEMO-2"])
        self.assertEqual(self.calls[:2],[(phase,release.combined["head"],self.base)
                                          for phase in ("review","sweep")])
        other = op.JoinedRelease(self.cfg,latest,self.landing.parent/"second")
        with self.assertRaisesRegex(ValueError,"newer release"):
            asyncio.run(other.run(self.f.v.args.config))
        self.assertEqual(len(self.merges),2)

    def test_dependent_work_is_not_treated_as_a_capacity_split(self):
        def provision(previous,remaining):
            return self.cfg, {}, {}, {"run":"first"}, None
        async def exchange(*args,previous,check_offer):
            check_offer(dict(head=self.base,queue=dict(next=dict(plan=dict(tasks={"T1":["DEMO-1"]})),
                        holds={},deferred={"DEMO-2":["DEMO-1"]})))
            self.fail("unexpected dispatch")
        with patch.object(op,"north_star_run",exchange), self.assertRaisesRegex(ValueError,"dependency"):
            asyncio.run(op.north_star_groups(self.cfg,provision,None,self.query,None,None,
                                            self.f.v.args.config,self.landing.parent/"joined"))
        self.assertFalse(self.pulls or self.merges or self.changes)

    def test_paused_source_prevents_a_join_even_when_group_checkouts_are_active(self):
        latest = self.groups()
        release = op.JoinedRelease(self.cfg,latest,self.landing.parent/"assembly")
        def paused(cfg):
            return Path(cfg["repo"]).resolve() == self.repo.resolve()
        with patch.object(r,"paused",paused), self.assertRaisesRegex(ValueError,"original project"):
            asyncio.run(release.run(self.f.v.args.config))
        self.assertFalse(latest.successor.exists() or self.pulls or self.changes)

    def test_aggregate_scope_preserves_group_boundaries_and_does_not_expand_config(self):
        keys = ["DEMO-" + str(i) for i in range(1, 55)]
        project = r.gwstack.load_config(self.cfg["repo"])
        rule = dict(self.cfg["delivery"],tickets=keys,linear_completion=dict(issues=keys),
                    closed_groups=[keys[:25],keys[25:50],keys[50:]])
        with self.assertRaises(r.ship.Stop):
            r.delivery.completion_scope(rule,project)
        joined = r.delivery.JoinedPolicy(rule)
        self.assertEqual(r.delivery.completion_scope(joined,project)[2],keys)
        for groups in ([keys[:26],keys[26:50],keys[50:]], [keys[:25],keys[25:50],keys[49:]],
                       [keys[1:25],keys[25:50],keys[50:]]):
            with patch.dict(joined,closed_groups=groups), self.assertRaises(r.ship.Stop):
                r.delivery.completion_scope(joined,project)
        joined["linear_completion"]["parents"] = {"DEMO-100":[keys[0],keys[-1]]}
        with self.assertRaises(r.ship.Stop):
            r.delivery.completion_scope(joined,project)

    def test_loop_waits_without_model_calls_and_closes_only_after_readback(self):
        self.begin()
        self.ci = "pending test"
        waits = []
        async def wait(seconds):
            self.assertFalse(self.calls or self.merges or self.changes)
            waits.append(seconds)
            self.ci = "green"
        state = asyncio.run(self.window.deliver(self.f.v.args.config, wait=wait))
        self.assertEqual(waits,[10])
        self.assertEqual(state,"delivered")
        self.assertEqual(self.changes,["DEMO-1","DEMO-2"])
        self.assertEqual((len(self.pulls),len(self.merges)),(2,2))
        self.assertEqual(json.loads(self.window.path.read_bytes())["state"],"delivered")
        saved = json.loads(self.window.path.read_bytes())
        self.assertEqual(saved["result"]["checkpoint"],
                         op.digest([self.merges[-1], saved["landings"], saved["completions"]]))
        self.assertEqual(set(saved["completions"]), set(self.rows))
        before = (self.window.path.read_bytes(), list(self.calls), list(self.changes))
        def recheck():
            return self.window.confirmed_base(self.f.v.args.config)
        base = recheck()
        self.assertEqual(base["head"], self.merges[-1])
        self.assertEqual(base["tickets"], ["DEMO-1","DEMO-2"])
        self.assertFalse(base["dispatch"])
        stale_plan = (self.landing/".engine/plan.md").read_bytes()
        self.assertEqual(stale_plan.count(b"todo"), 2)
        forecast = self.window.remaining_plan(self.cfg, self.f.v.args.config)
        self.assertFalse(forecast["dispatch"] or forecast["planning"]["reconcile"])
        self.assertEqual(forecast["remaining"], [])
        self.assertEqual(forecast["settled"], ["DEMO-1", "DEMO-2"])
        self.assertEqual(forecast["predecessor"], base["checkpoint"])
        self.assertEqual((self.landing/".engine/plan.md").read_bytes(), stale_plan)
        self.assertNotIn("next", forecast)
        with patch.dict(self.rows["DEMO-1"], id="replacement"), self.assertRaisesRegex(ValueError, "changed completion"):
            recheck()
        with patch.object(r.shadow.pr_ci, "landed_ci", return_value={"attempt":2}), \
                self.assertRaisesRegex(ValueError,"changed completion"):
            recheck()
        with patch.object(self.window, "current", return_value=False), self.assertRaisesRegex(ValueError, "Owner stopped"):
            recheck()
        self.assertEqual(before, (self.window.path.read_bytes(), self.calls, self.changes))
        with self.assertRaisesRegex(ValueError, "Reconcile before"):
            self.step()

    def _blob(self, name):
        # A Windows checkout may have CRLF even though the payload must match Git.
        return subprocess.check_output(["git", "-C", str(self.landing), "cat-file",
                                        "blob", self.base + ":" + name])

    def test_package_inputs_require_tracked_bytes_and_exact_ticket_commands(self):
        tasks = {"T2":["DEMO-2"], "T1":["DEMO-1"]}
        self.cfg["codex"]["portable_ticket_checks"] = ["checks.1", "checks.2"]
        inputs = op.package_inputs(self.cfg, self.base, tasks)
        archive = {name: self._blob(name) for name in inputs["blobs"]}
        op.check_package_sources(inputs, archive, archive.__getitem__)
        with self.assertRaisesRegex(ValueError,"Missing 1"):
            op.check_package_sources(inputs, ["app.py"], archive.__getitem__)
        with self.assertRaisesRegex(ValueError,"changed 2"):
            op.check_package_sources(inputs, archive, lambda _: b"different")
        with self.assertRaisesRegex(ValueError,"ambiguous worker"):
            op.check_package_sources(inputs, [*archive, "APP.py"], archive.__getitem__)
        cases = [dict(accepts_ticket=key, run="python test.py") for key in tasks]
        mapping = {"T1":["checks.2"], "T2":["checks.1"]}
        self.assertEqual(op.match_package_checks(inputs,cases,mapping),
                         {"checks.1":"checks.2","checks.2":"checks.1"})
        for delta in (dict(run="python another.py"), dict(execution="host"),
                      dict(accepts_ticket="T1"), dict(broken_run="python another.py")):
            with patch.dict(cases[0], delta), self.assertRaises(ValueError):
                op.match_package_checks(inputs,cases,mapping)
        with self.assertRaises(ValueError):
            op.match_package_checks(inputs,[*cases,cases[0]],mapping)
        with patch.dict(self.cfg["codex"], portable_ticket_checks=["checks.1"]), self.assertRaises(ValueError):
            op.package_inputs(self.cfg, self.base, tasks)

    def test_qualify_binds_explicit_driver_and_test_first_argument(self):
        mapping = {"T1":["checks.1"]}
        self.cfg["codex"]["portable_ticket_checks"] = ["checks.1"]
        inputs = op.package_inputs(self.cfg, self.base, {"T1":["DEMO-1"]})
        archive = {name:self._blob(name) for name in inputs["blobs"]}
        cases = [dict(accepts_ticket="T1", run="python test.py")]
        engine = {}

        def inspect():
            return op.qualify_package(self.landing, inputs, cases, mapping,
                                      archive, archive.__getitem__, engine)

        with self.assertRaisesRegex(ValueError, "Missing 1"):
            inspect()
        archive["test.py"] = b"exit(0)"
        with self.assertRaisesRegex(ValueError, "changed 1"):
            inspect()
        archive["test.py"] = self._blob("test.py")
        self.assertEqual(list(inspect()["drivers"]), ["test.py"])
        driver = "scripts/gwstack_evidence.py"
        cases[0].update(run="python <engine>/" + driver + " --test=tests/test_new.py",
                        broken_run="python test.py")
        inputs["commands"] = op._command_ids(cases, mapping)
        with self.assertRaisesRegex(ValueError, "engine driver changed"):
            inspect()
        engine[driver] = op.hashlib.sha256((Path(r.gwstack.ROOT)/driver).read_bytes()).hexdigest()
        with self.assertRaisesRegex(ValueError, "undeclared test"):
            inspect()
        # An untracked file on disk never supplies a missing driver.
        (self.landing/"unsupported.py").write_text("exit(0)")
        self.assertRaises(ValueError, list, op._driver_paths("python unsupported.py", {}, []))
        self.assertEqual(list(op._driver_paths(cases[0]["run"], {}, ["tests/test_new.py"])),
                         [("engine",driver)])
        with self.assertRaises(ValueError):
            list(op._driver_paths("python <engine>/scripts/../test.py", {}, []))
        with self.assertRaises(ValueError):
            list(op._driver_paths("npm --prefix service test", {}, []))
        self.assertEqual(list(op._driver_paths("npm --prefix service test",
                         {"service/package.json":[b"100644"]}, [])), [("source","service/package.json")])

    def test_reopened_first_issue_is_never_closed_again(self):
        self.begin()
        for action in ("merge", "publish", "merge", "move"):
            self.assertEqual(self.step()["action"], action)
        self.assertEqual(self.changes, ["DEMO-1"])
        self.rows["DEMO-1"].update(state=self.f.issue["state"], updatedAt="reopened")
        with self.assertRaisesRegex(ValueError, "changed completion"):
            self.step()
        self.assertEqual(self.changes, ["DEMO-1"])
        self.assertNotEqual(self.window.state, "delivered")

    def test_lost_final_qa_cannot_turn_idle_into_success(self):
        self.begin()
        for action in ("merge", "publish", "merge", "move", "move"):
            self.assertEqual(self.step()["action"], action)
        (self.state/"qa-delivery.json").unlink()
        self.assertEqual(asyncio.run(self.window.deliver(self.f.v.args.config)), "delivery-held")
        self.assertEqual(self.changes, ["DEMO-1", "DEMO-2"])
        self.assertNotIn("checkpoint", json.loads(self.window.path.read_bytes())["result"])

    def test_unassigned_repair_never_publishes(self):
        (self.repo/"extra.txt").write_text("unassigned")
        git(self.repo,"add","extra.txt")
        git(self.repo,"commit","-qm","unreviewed repair")
        self.head = git(self.repo,"rev-parse","HEAD")
        with self.assertRaisesRegex(r.ship.Stop,"Unassigned"):
            self.begin()
        self.assertFalse(self.pulls or self.calls)
        self.assertEqual(git(self.bare,"branch","--list","gwstack/*"),"")

    def test_green_combined_tree_cannot_hide_a_red_first_pr(self):
        # The display change by itself leaves the service returning zero.
        self.cfg["delivery"]["tickets"] = ["DEMO-2","DEMO-1"]
        self.window.profile = op.digest(self.cfg)
        with self.assertRaisesRegex(r.ship.Stop,"First ticket"):
            self.begin()
        self.assertFalse(self.pulls or self.merges or self.changes)
        self.assertEqual(git(self.bare,"branch","--list","gwstack/*"),"")

    def test_real_git_rejects_unexpected_topic(self):
        branch = r.delivery.ticket_branch("feature","DEMO-1")
        git(self.bare,"branch",branch,self.base)
        with self.assertRaises(trials.subprocess.CalledProcessError):
            self.begin()
        self.assertFalse(self.pulls)
        self.assertEqual(git(self.bare,"rev-parse",branch),self.base)

    def test_external_commit_blocks_next_publication(self):
        self.begin()
        self.assertEqual(self.step()["action"],"merge")
        previous = self.merges[0]
        moved = git(self.bare,"commit-tree",previous+"^{tree}","-p",previous,"-m","another change")
        git(self.bare,"update-ref","refs/heads/feature",moved,previous)
        with self.assertRaises(r.ship.Stop):
            self.step()
        self.assertEqual(len(self.pulls),1)
        self.assertEqual(git(self.landing,"rev-parse","HEAD"),self.base)
        self.assertFalse(self.changes)

    def test_unconfirmed_squash_is_never_replayed(self):
        self.begin()
        def disconnect(*args, **kwargs):
            result = self.api(*args, **kwargs)
            if self.merges:
                raise TimeoutError("after GitHub accepted the merge")
            return result
        with patch.object(r.delivery,"api",disconnect), self.assertRaises(TimeoutError):
            self.step()
        self.assertEqual(len(self.merges),1)
        self.assertEqual(self.window.state,"checking")
        with self.assertRaisesRegex(ValueError,"Reconcile"):
            self.step()
        self.assertFalse(self.changes)

    def test_failed_ci_and_revocation_have_no_side_effect(self):
        self.begin()
        self.ci = "failed service"
        self.assertEqual(self.step()["status"],"held")
        self.ci = "pending browser"
        async def revoke(_):
            self.window.current = lambda _:False
        with self.assertRaisesRegex(ValueError, "Owner stopped"):
            asyncio.run(self.window.deliver(self.f.v.args.config,wait=revoke))
        self.assertFalse(self.calls or self.merges or self.changes)

    def test_landed_ci_and_failed_recheck_hold_second_ticket(self):
        self.begin()
        self.assertEqual(self.step()["action"],"merge")
        self.landed_state = "pending"
        self.assertEqual(self.step()["status"],"waiting")
        self.landed_state = "failed"
        self.assertEqual(self.step()["status"],"held")
        self.assertEqual(len(self.calls),2)
        self.landed_state = "green"
        self.verdict = "changes"
        with self.assertRaises(r.ship.Stop):
            self.step()
        self.assertEqual(len(self.calls),3)
        self.assertEqual(len(self.pulls),1)
        self.assertFalse(self.changes)

    def test_unrelated_green_cannot_release_a_follow_on_topic(self):
        self.begin()
        self.assertEqual(self.step()["action"], "merge")
        for error, status in [(r.shadow.pr_ci.LandedPending("queued"), "waiting"),
                              (ValueError("missing required push"), "held")]:
            with patch.object(r.shadow.pr_ci, "landed_ci", side_effect=error) as check:
                result = self.step()
                self.assertEqual((result["status"], result["action"]), (status, "none"))
                self.assertEqual(check.call_args.args[:3], (remote, "feature", self.merges[0]))
                self.assertEqual(check.call_args.args[3]["ci"]["required_workflows"][0]["jobs"], ["test"])
        self.assertEqual((len(self.calls), len(self.pulls)), (2, 1))
        self.assertFalse(self.changes)
        self.assertEqual(self.window.state, "landed")

    def test_changed_landed_attempt_during_restage_stops_before_second_push(self):
        self.begin()
        self.assertEqual(self.step()["action"], "merge")
        refs = git(self.bare, "show-ref")
        def observation(*_):
            return {"attempt": 1 if len(self.calls) == 2 else 2}
        with patch.object(r.shadow.pr_ci, "landed_ci", side_effect=observation), \
                self.assertRaisesRegex(ValueError, "Landed CI changed"):
            self.step()
        self.assertEqual(git(self.bare, "show-ref"), refs)
        self.assertEqual((len(self.pulls), len(self.merges)), (1, 1))
        self.assertFalse(self.changes)

    def test_push_wait_recovers_and_second_merge_rechecks_squash(self):
        self.begin()
        self.assertEqual(self.step()["action"], "merge")
        self.landed_state = "missing"
        with patch.object(r.shadow.pr_ci, "landed_ci", side_effect=r.shadow.pr_ci.LandedPending("queued")):
            self.assertEqual(self.step()["status"], "waiting")
        with patch.object(r.shadow.pr_ci, "landed_ci", side_effect=ValueError("skipped")):
            self.assertEqual(self.step()["status"], "held")
        self.assertEqual(len(self.calls), 2)
        self.landed_state = "green"
        self.assertEqual(self.step()["action"], "publish")
        before = len(self.calls)
        with patch.object(r.shadow.pr_ci, "landed_ci", side_effect=ValueError("push failed")):
            self.assertEqual(self.step()["status"], "held")
        self.assertEqual(len(self.calls), before)
        self.assertEqual(len(self.merges), 1)
        self.assertFalse(self.changes)

    def test_two_real_squashes_fresh_base_then_completion(self):
        self.begin()
        self.assertEqual(len(self.pulls),1)
        self.ci="red"
        self.assertEqual(self.step()["status"],"held")
        self.assertFalse(self.calls or self.merges)
        self.ci="green"
        self.assertEqual(self.step()["action"],"merge")
        self.assertEqual(len(self.merges),1)
        self.assertFalse(self.changes)
        self.assertEqual(self.step()["action"],"publish")
        self.assertEqual(len(self.pulls),2)
        head=self.pulls[1]["head"]["sha"]
        self.assertNotEqual(head,self.records["DEMO-2"]["head"])
        self.assertEqual([c for c in self.calls if c[1]==head],
            [(phase,head,self.merges[0]) for phase in ("review","review","sweep")])
        self.assertEqual(self.step()["action"],"merge")
        self.assertEqual(len(self.merges),2)
        self.assertEqual(self.step()["ticket"],"DEMO-1")
        self.assertEqual(self.step()["ticket"],"DEMO-2")
        self.assertEqual(self.changes,["DEMO-1","DEMO-2"])
        self.assertEqual(self.step()["status"],"idle")
        self.assertEqual(self.changes,["DEMO-1","DEMO-2"])
        self.assertEqual(git(self.repo,"rev-parse","HEAD"),self.head)
        self.assertEqual(git(self.landing,"rev-parse","HEAD"),self.merges[1])
