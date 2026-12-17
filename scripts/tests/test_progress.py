"""No live writes or model sessions. Exercise the exact worker and tracker protocol."""
import asyncio
from copy import deepcopy
import io
import json
from pathlib import Path
import sys
import subprocess
import tempfile
import time
from unittest.mock import patch, Mock
from types import SimpleNamespace
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_worker
import gwstack_worker as w
import gwstack_progress as p
import gwstack_stream as stream


def page(*rows):
    return dict(nodes=list(rows), pageInfo=dict(hasNextPage=False))


class Linear(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.states = {name: dict(name=name, id=name, type=kind) for name, kind in (
            ("Todo", "unstarted"), ("In Progress", "started"), ("In Review", "started"), ("Done", "completed"))}
        self.rows = {key: dict(identifier=key, id=key, archivedAt=None, updatedAt="v1", assignee=None,
                               team=dict(key="DEMO", states=page(*self.states.values())),
                               project=dict(id="demo"), state=self.states["Todo"], labels=page(),
                               parent=None, children=page(), inverseRelations=page())
                     for key in ("DEMO-1", "DEMO-2", "DEMO-3", "DEMO-4")}
        for key in ("DEMO-1", "DEMO-2"):
            self.rows[key]["parent"] = dict(identifier="DEMO-3")
            self.rows["DEMO-3"]["children"]["nodes"].append(dict(identifier=key))
        self.rows["DEMO-1"]["labels"] = page(dict(name="agent-ready", id="ready"), dict(name="other", id="x"))
        self.rows["DEMO-2"]["inverseRelations"] = page(
            dict(type="blocks", issue=dict(identifier="DEMO-1", state=self.states["Todo"])))
        self.changes, self.comments = [], []
        self.plan = p.preview("demo", "DEMO", {"T1": ["DEMO-1", "DEMO-2"]}, query=self.query)
        self.grant = dict(run="e"*32, active=True, approval="approved", expires=int(time.time()) + 600,
                          execution=dict(project="demo", head="b"*40, provider="codex", action="feature-ship", version=1),
                          linear_progress=dict(approved=True, approval="approved tracker scope", plan=self.plan))

    def query(self, doc, data):
        if doc == p.READ:
            row = deepcopy(self.rows[data["id"]])
            if getattr(self, "dynamic", False):
                for rel in row["inverseRelations"]["nodes"]:
                    other = rel["issue"]
                    other["state"] = self.rows[other["identifier"]]["state"]
            return dict(issue=row)
        if doc == p.LABEL:
            return dict(issueLabels=page(dict(id="hold", name="agent-blocked")))
        changes = data["input"]
        if doc == p.COMMENT:
            self.assertEqual(p.uuid.UUID(changes["id"]).version, 4)
            self.comments.append(changes["body"])
            return dict(commentCreate=dict(success=True, comment=dict(id=changes["id"])))
        self.assertEqual(doc, p.UPDATE)
        row = self.rows[data["id"]]
        self.changes.append((row["identifier"], changes))
        row["updatedAt"] = str(len(self.changes))
        if "stateId" in changes:
            row["state"] = self.states[changes["stateId"]]
        if "addedLabelIds" in changes:
            self.assertEqual(changes["addedLabelIds"], ["hold"])
            row["labels"]["nodes"].append(dict(name="agent-blocked", id="hold"))
        if "removedLabelIds" in changes:
            self.assertEqual(changes["removedLabelIds"], ["ready"])
            row["labels"]["nodes"] = [l for l in row["labels"]["nodes"] if l["id"] != "ready"]
        return dict(issueUpdate=dict(success=True, issue=deepcopy(row)))

    def tracker(self):
        return p.Tracker(self.grant, lambda: None, self.root, self.query)

    def event(self, seq=1, stage="build", tasks=None):
        return dict(grant=p.digest(self.grant), seq=seq, stage=stage, head="b"*40,
                    tasks=tasks or ["T1"], reason="")

    def test_isolated_progress_honors_dependencies_and_moves_children(self):
        self.dynamic = True
        mapping = {"T1":["DEMO-1"], "T2":["DEMO-2"]}
        self.grant["linear_progress"]["plan"] = p.preview("demo", "DEMO", mapping, query=self.query)
        tracker = self.tracker()
        with self.assertRaises(ValueError):
            tracker.apply(self.event(1, "unit-build", ["T2"]))
        self.assertFalse(self.changes)
        for n, (task,stage,head) in enumerate([
                ("T1","unit-build","b"), ("T1","unit-review","c"),
                ("T2","unit-build","c"), ("T2","unit-review","d")], 1):
            tracker.apply(dict(self.event(n,stage,[task]),head=head*40))
            if n == 2:
                self.assertEqual(self.rows["DEMO-2"]["state"]["name"], "Todo")
                self.assertEqual(self.rows["DEMO-3"]["state"]["name"], p.ACTIVE)
        self.assertEqual(self.rows["DEMO-3"]["state"]["name"], p.REVIEW)
        self.assertEqual(tracker.finished, {"T1","T2"})

    def test_binding_pauses_dependencies_and_scope(self):
        self.assertFalse(self.changes)
        for change in (dict(archivedAt="now"), dict(updatedAt="v2"), dict(project=dict(id="other")),
                       dict(labels=page(dict(id="human", name="needs-human-review"))),
                       dict(inverseRelations=page(dict(type="blocks", issue=dict(identifier="DEMO-4",
                                                                                state=self.states["Todo"]))))):
            original = deepcopy(self.rows["DEMO-1"])
            self.rows["DEMO-1"].update(change)
            with self.assertRaises(ValueError):
                self.tracker()
            self.rows["DEMO-1"] = original
        self.grant["linear_progress"]["approved"] = False
        with self.assertRaises(ValueError):
            self.tracker()
        self.assertFalse(self.changes)

    def test_published_proof_closes_one_issue_then_parent(self):
        self.rows["DEMO-1"]["labels"] = page()
        for key in ("DEMO-1", "DEMO-2", "DEMO-3"):
            self.rows[key]["state"] = self.states[p.REVIEW]
        rule = dict(enabled=True, autonomous=True, allow=["move"], repository="org/demo", feature="feature/x",
                    linear_team="DEMO", linear_project="project", linear_project_id="demo",
                    linear_completion=dict(issues=["DEMO-1", "DEMO-2"], parents={"DEMO-3":["DEMO-1", "DEMO-2"]}))
        cfg = dict(delivery=rule, repo=str(self.root), state_dir=str(self.root), protected_branches=[], base_branch="main")
        args = SimpleNamespace(apply=False, cmd="autodeliver")
        project = dict(linear=dict(project="project", team="DEMO"))
        snapshot = dict(head="a"*40, feature=rule["feature"], repository=rule["repository"], ci="green", prs=[])
        plan = dict(local=dict(action="up_to_date", head=snapshot["head"]), prs=[])
        qa = dict(risk="low", tickets=["DEMO-1","DEMO-2"])
        def complete():
            return w.r.delivery.autodeliver(cfg, args, self.query, lambda _: False, Mock())
        with (patch.object(w.r.delivery, "context", return_value=(project, "org/demo", "feature/x", "a"*40)),
              patch.object(w.r.shadow, "github", return_value=snapshot),
              patch.object(w.r.shadow, "build", return_value=plan),
              patch.object(w.r.shadow, "_receipt", return_value=qa),
              patch.object(w.r.shadow, "git", return_value="DEMO-1 DEMO-2"),
              patch.object(w.r.delivery, "check_ref")):
            self.assertEqual(complete()["status"], "preview")
            parent = self.rows["DEMO-3"]
            for changes in (dict(assignee={"id": "developer"}), dict(state=self.states["Done"]),
                            dict(children=page(dict(identifier="DEMO-1")))):
                with patch.dict(parent, changes):
                    self.assertEqual(complete()["status"], "idle")
            with patch.dict(self.rows["DEMO-1"], parent=None):
                self.assertEqual(complete()["status"], "idle")
            args.apply = True
            with patch.dict(project, ci={"landed_workflows": [{"workflow": "notes.yml"}]}), \
                    patch.object(w.r.shadow.pr_ci, "landed_ci", side_effect=ValueError("missing push")):
                with self.assertRaisesRegex(ValueError, "missing push"):
                    complete()
            self.assertFalse(self.changes)
            for selection, overrides in [(snapshot, dict(ci="red")), (qa, dict(tickets=[])), (qa, dict(risk="risky")),
                                         (plan["local"], dict(action="hold"))]:
                with patch.dict(selection, overrides):
                    self.assertEqual(complete()["status"], "idle")
            self.assertFalse(self.changes)
            self.assertEqual(complete()["ticket"], "DEMO-1")
            self.assertEqual(complete()["status"], "idle")
            self.rows["DEMO-2"]["inverseRelations"]["nodes"][0]["issue"]["state"] = self.states["Done"]
            self.assertEqual(complete()["ticket"], "DEMO-2")
            self.rows["DEMO-3"]["labels"] = page(dict(name="needs-human-review", id="h"))
            self.assertEqual(complete()["status"], "idle")
            self.rows["DEMO-3"]["labels"] = page()
            self.assertEqual(complete()["ticket"], "DEMO-3")
            self.assertEqual(complete()["status"], "idle")
            self.assertEqual(len(self.changes), 3)

    def test_replay_and_drift(self):
        tracker = self.tracker()
        with self.assertRaises(ValueError):
            tracker.apply(self.event(tasks=["T2"]))
        tracker.apply(self.event())
        self.assertEqual(len(self.changes), 3)
        with self.assertRaises(ValueError):
            tracker.apply(self.event())
        self.rows["DEMO-1"]["updatedAt"] = "external"
        with self.assertRaises(ValueError):
            tracker.apply(dict(self.event(2, "review"), head="c"*40))
        self.assertEqual(len(self.changes), 3)
        with self.assertRaises(FileExistsError):
            p.Tracker(dict(self.grant, linear_progress=dict(self.grant["linear_progress"],
                      plan=p.preview("demo", "DEMO", {"T2":["DEMO-4"]}, query=self.query))),
                      lambda: None, self.root, self.query)

    def test_new_child_holds_the_whole_batch_before_writes(self):
        tracker = self.tracker()
        self.rows["DEMO-3"]["children"]["nodes"].append(dict(identifier="DEMO-4"))
        with self.assertRaisesRegex(ValueError, "Parent scope changed"):
            tracker.apply(self.event())
        self.assertFalse(self.changes)

    def test_reopened_external_blocker_stops_before_next_event(self):
        self.dynamic = True
        self.rows["DEMO-4"]["state"] = self.states["Done"]
        self.rows["DEMO-1"]["inverseRelations"] = page(
            dict(type="blocks", issue=dict(identifier="DEMO-4")))
        tracker = self.tracker()
        tracker.apply(self.event())
        self.rows["DEMO-4"]["state"] = self.states["Todo"]
        with self.assertRaisesRegex(ValueError, "external prerequisites"):
            tracker.apply(dict(self.event(2, "review"), head="c"*40))
        self.assertEqual(len(self.changes), 3)

    def test_stream_ack_and_uncertain_outcome(self):
        event = self.event()
        proc = SimpleNamespace(stdin=io.StringIO(), stdout=io.StringIO(json.dumps(dict(event=event))+"\n"))
        with self.assertRaises(ValueError):
            stream.exchange(proc, {}, self.tracker())
        self.assertIn(w.digest(event), proc.stdin.getvalue())
        self.assertEqual(len(self.changes), 3)

    def test_review_cannot_reuse_pre_repair_revision(self):
        tracker = self.tracker()
        tracker.apply(self.event())
        tracker.apply(dict(self.event(2, "review"), head="c"*40))
        tracker.apply(dict(self.event(3, "build"), head="c"*40))
        with self.assertRaisesRegex(ValueError, "Missing claimed implementation"):
            tracker.apply(dict(self.event(4, "review"), head="c"*40))
        self.assertEqual(self.rows["DEMO-1"]["state"]["name"], p.ACTIVE)

    def test_real_stream_handshake_requires_terminal_receipt(self):
        tracker = self.tracker()
        first = self.event()
        last = dict(self.event(2, "held"), reason="uncommitted")
        code = """
import sys,json
hello=json.loads(input())
for event, expected in hello["fixture"]:
    print(json.dumps({"event":event}),flush=True)
    assert json.loads(input())["ack"] == expected
print(json.dumps({"receipt":{"state":"held"}}),flush=True)
"""
        with subprocess.Popen([sys.executable, "-I", "-B", "-u", "-c", code], text=True,
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE) as proc:
            hello = dict(fixture=[[event, p.digest(event)] for event in (first, last)])
            self.assertEqual(stream.exchange(proc, hello, tracker)["state"], "held")
            self.assertEqual(proc.wait(timeout=10), 0)
        self.assertEqual(len(self.comments), 2)

    def test_ambiguous_write_never_retried(self):
        tracker = self.tracker()
        def timeout(doc, variables):
            response = self.query(doc, variables)
            if doc == p.UPDATE:
                raise TimeoutError("lost reply")
            return response
        tracker.query = timeout
        with self.assertRaises(TimeoutError):
            tracker.apply(self.event())
        with self.assertRaises(ValueError):
            tracker.apply(self.event())
        self.assertEqual(len(self.changes), 1)
        self.assertEqual(json.loads(tracker.path.read_text())["pending"], "DEMO-1")

    def test_hold_id_must_be_v4_and_match_the_receipt(self):
        with self.assertRaises(ValueError):
            p.post_hold(self.query, str(p.uuid.uuid5(p.uuid.NAMESPACE_URL, "old")), "DEMO-1", "hold")
        self.assertFalse(self.comments)
        with self.assertRaises(ValueError):
            p.post_hold(lambda *_: {"commentCreate":{"success": True, "comment":{"id":"wrong"}}},
                        str(p.uuid.uuid4()), "DEMO-1", "hold")
        tracker = self.tracker()
        tracker.apply(self.event())
        tracker.apply(dict(self.event(2, "held"), reason="build"))
        comments = json.loads(tracker.path.read_text())["events"][-1]["comments"]
        self.assertEqual(len(set(comments.values())), 2)
        self.assertTrue(all(p.uuid.UUID(x).version == 4 for x in comments.values()))

    def test_lost_hold_comment_is_distinct_from_a_lost_update(self):
        tracker = self.tracker()
        tracker.apply(self.event())
        def timeout(doc, variables):
            response = self.query(doc, variables)
            if doc == p.COMMENT:
                raise TimeoutError("lost reply")
            return response
        tracker.query = timeout
        event = dict(self.event(2, "held"), reason="build")
        with self.assertRaises(TimeoutError):
            tracker.apply(event)
        record = json.loads(tracker.path.read_text())
        self.assertEqual(record["pending_stage"], "hold-comment")
        self.assertEqual(p.uuid.UUID(record["comment_id"]).version, 4)
        self.assertEqual(record["error_type"], "TimeoutError")
        self.assertEqual(record["events"][-1]["writes"], [])
        with self.assertRaises(ValueError):
            tracker.apply(event)
        self.assertEqual(len(self.comments), 1)

    def run_loop(self, blocked=False, staged=False):
        self.dynamic = True
        fixture = test_worker.Worker()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        fixture.grant["linear_progress"] = self.grant["linear_progress"]
        fixture.approval.write_text(json.dumps(fixture.grant))
        fixture.reject = not (blocked or staged)
        if staged:
            def increment(cfg, phase, prompt):
                f = fixture.f
                if phase != "ship":
                    return fixture.respond(cfg, phase, prompt)
                self.assertIn("| todo |", (f.eng / "plan.md").read_text())
                number = len(f.calls) + 1
                report, metrics = f.codex_response(cfg, phase, prompt)
                if number <= 2:
                    (f.repo / "search.py").rename(f.repo / f"piece{number}.py")
                    report.update(outcome="progress", changed_files=[f"piece{number}.py"])
                else:
                    f.plan("done")
                    report["changed_files"].append(".engine/plan.md")
                with (f.repo / report["changed_files"][0]).open("a") as output:
                    output.write("# synthetic change\n" * 148)
                return report, metrics
            fixture.invoke.side_effect = increment
        if blocked:
            def dirty(cfg, phase, prompt):
                report, metrics = fixture.f.codex_response(cfg, phase, prompt)
                report.update(outcome="blocked", needs_owner="private details")
                return report, metrics
            fixture.invoke.side_effect = dirty

        def send(host, key, grant, current):
            self.writer = p.Tracker(grant, current, self.root, self.query)
            return asyncio.run(w.run(fixture.f.config, key, emit=self.writer.apply))

        def launch(client, key, grant, current, group, journal):
            self.assertEqual(group, "sample")
            self.assertEqual(journal, self.root)
            return send(client.host, key, grant, current)

        stage = SimpleNamespace(HOST=fixture.spec["host"], ROOT="test-stage", arc=Mock())
        client = test_worker.arc.Notes(stage)
        info = dict(state="inspection", execution=fixture.spec, paused=False, login=True, controls=True, sandbox=True)
        registry = SimpleNamespace(read=lambda: fixture.registry)
        with patch.object(client, "inspect", return_value=info), patch.object(stream, "launch", side_effect=launch):
            with self.assertRaisesRegex(ValueError, "resource group"):
                client.dispatch(registry, fixture.transport, fixture.claims, lambda: fixture.grant)
            receipt = client.dispatch(registry, fixture.transport, fixture.claims, lambda: fixture.grant,
                                      resource_group="sample", journal=self.root)
        stage.arc.assert_not_called()
        self.assertEqual(self.rows["DEMO-4"]["state"]["name"], "Todo")
        self.assertNotIn("agent-ready", p.labels(self.rows["DEMO-1"]))
        self.assertIn("other", p.labels(self.rows["DEMO-1"]))
        return receipt

    def test_staged_builder_keeps_one_claim_until_all_increments_land(self):
        receipt = self.run_loop(staged=True)
        self.assertEqual(receipt["state"], "qa-ready")
        self.assertEqual(receipt["sessions"], 5)
        self.assertEqual([e["stage"] for e in self.writer.events],
                         ["build", "build", "build", "review", "check", "check", "qa-ready"])
        self.assertEqual(len({e["head"] for e in self.writer.events}), 4)
        self.assertEqual(self.writer.events[-1]["head"], receipt["head"])
        self.assertEqual([change["stateId"] for k, change in self.changes if k == "DEMO-1"],
                         [p.ACTIVE, p.REVIEW])

    def test_failed_build_stays_open_with_reason(self):
        receipt = self.run_loop(blocked=True)
        self.assertEqual(receipt["state"], "held")
        self.assertEqual(receipt["sessions"], 1)
        self.assertEqual(len(self.comments), 2)
        for text in self.comments:
            self.assertNotIn("private", text)
            self.assertIn("Uncommitted", text)
        for key in ("DEMO-1", "DEMO-2"):
            self.assertIn("agent-blocked", p.labels(self.rows[key]))
            self.assertEqual(self.rows[key]["state"]["name"], p.ACTIVE)
        self.assertEqual(self.rows["DEMO-3"]["state"]["name"], p.ACTIVE)

    def test_repair_and_review_do_not_close_unpublished_work(self):
        receipt = self.run_loop()
        self.assertEqual(receipt["state"], "qa-ready")
        self.assertEqual(receipt["sessions"], 6)
        for key in ("DEMO-1", "DEMO-2", "DEMO-3"):
            self.assertEqual([change["stateId"] for k, change in self.changes if key == k],
                             [p.ACTIVE, p.REVIEW, p.ACTIVE, p.REVIEW])
        self.assertEqual(self.writer.events[-1]["head"], receipt["head"])
        self.assertFalse(self.comments)
