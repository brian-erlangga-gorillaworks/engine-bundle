"""Tests for scripts/engine_ledger.py. Run: python3 -m unittest discover -s scripts/tests"""
from __future__ import annotations

import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import engine_ledger as lg  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CONFIG = os.path.join(ROOT, "templates", "engine", "config.yaml")


def issue(ident, status="Todo", labels=(), milestone="M1", origin=None, assignee=None, desc=""):
    d = desc + (f"\nOrigin: {origin}\n" if origin else "")
    return {"identifier": ident, "status": status, "labels": list(labels), "projectMilestone": {"name": milestone},
            "assignee": assignee, "description": d}


def state(rows, free=None, phase=None):
    lines = ["# Engine state: demo", ""] + ([f"**Phase:** {phase}", ""] if phase else []) + ["## In flight",
             "| Ticket | Builder | Verifier | Branch | Last sha | Round | Open red / amber | Next step, owner |",
             "|---|---|---|---|---|---|---|---|",
             "| <id> | | | | | | | <placeholder> |"]
    for ticket, nxt in rows:
        lines.append(f"| {ticket} | b | v | br | abc | 1 | 0/0 | {nxt} |")
    if free:
        lines += ["", f"Free slots: {free}"]
    lines += ["", "## Dispatch lines", "| DEMO-99 | x | | | | | | waiting: nobody |"]
    return "\n".join(lines) + "\n"


class Ledger(unittest.TestCase):
    def run_ledger(self, issues, st=None, prs=None, extra=(), cfg_text=None):
        with tempfile.TemporaryDirectory() as d:
            ip = os.path.join(d, "issues.json")
            with open(ip, "w") as fh:
                json.dump(issues, fh)
            args = ["--issues", ip, "--now", "2026-12-12T12:00:00Z"]
            if cfg_text is None:
                cfg_text = "flow:\n  max_parallel_tickets: 4\n"     # the tests below were written for 4 slots
            if cfg_text == "":
                args += ["--config", CONFIG]
            else:
                cp = os.path.join(d, "config.yaml")
                with open(cp, "w") as fh:
                    fh.write(cfg_text)
                args += ["--config", cp]
            if st is not None:
                sp = os.path.join(d, "state.md")
                with open(sp, "w") as fh:
                    fh.write(st)
                args += ["--state", sp]
            if prs is not None:
                pp = os.path.join(d, "prs.json")
                with open(pp, "w") as fh:
                    json.dump(prs, fh)
                args += ["--prs", pp]
            out, err = io.StringIO(), io.StringIO()
            with redirect_stdout(out), redirect_stderr(err):
                code = lg.main(args + list(extra))
            return code, out.getvalue(), err.getvalue()

    def test_clean(self):
        issues = [issue("DEMO-1", "In Progress", assignee="a"), issue("DEMO-2", "Done")]
        code, out, _ = self.run_ledger(issues, state([("DEMO-1", "verifier round 2")]), [])
        self.assertEqual(code, 0, out)
        self.assertIn("engine-ledger: 1/2 done (50%), moving 1/4, working 1, ready 0, waiting 0", out)

    def test_idle_slots(self):
        issues = [issue("DEMO-1", "In Progress", assignee="a"), issue("DEMO-2", labels=["agent-ready"]),
                  issue("DEMO-3", labels=["Agent-Ready"])]
        code, out, _ = self.run_ledger(issues, state([("DEMO-1", "build")]))
        self.assertEqual(code, 1)
        self.assertIn("idle-slots: 3 of 4 slots free while 2 dispatchable tickets wait: DEMO-2, DEMO-3 (no Free slots line)", out)

    def test_waiting_rows_free_their_slot(self):
        issues = [issue("DEMO-1", "In Progress", assignee="a"), issue("DEMO-2", labels=["agent-ready"])]
        st = state([("DEMO-1", "waiting: owner, since 10:00, link")] * 1)
        code, out, _ = self.run_ledger(issues, st)
        self.assertEqual(code, 1)
        self.assertIn("moving 0/4", out)
        self.assertIn("waiting 1", out)

    def test_pickup_explains_the_canonical_queue_without_changing_ledger_results(self):
        issues = [
            issue("DEMO-3", labels=["agent-ready"]) | {"priority": 3, "blockedBy": ["DEMO-99"]},
            issue("DEMO-2", labels=["agent-ready"]) | {"priority": 2},
            issue("DEMO-1", labels=["agent-ready"]) | {"priority": 1, "blockedBy": ["DEMO-7"]},
            issue("DEMO-4"),
            issue("DEMO-7", "In Progress", assignee="a"),
            issue("DEMO-9", "In Progress", assignee="b"),
        ]
        st = state([("DEMO-7", "waiting: owner"), ("DEMO-9", "waiting: slot")],
                   free="4, nothing dispatchable: DEMO-2 shares files with DEMO-7", phase="build")
        base_code, base, _ = self.run_ledger(issues, st, [], extra=["--json"])
        code, out, _ = self.run_ledger(issues, st, [], extra=["--json", "--explain-pickup"])
        report = json.loads(out)
        pickup = report.pop("pickup")
        self.assertEqual(code, base_code)
        self.assertEqual(report, json.loads(base))
        self.assertEqual((pickup["status"], pickup["phase"], pickup["freeSlots"]), ("needs-preflight", "build", 4))
        ranked = pickup["ranked"]
        self.assertEqual([row["id"] for row in ranked], ["DEMO-9", "DEMO-1", "DEMO-2", "DEMO-3"])
        self.assertEqual([row["rank"] for row in ranked], [1, 2, 3, 4])
        self.assertEqual(ranked[0]["basis"], "claimed")
        self.assertEqual(ranked[1]["openBlockers"], ["DEMO-7"])
        self.assertEqual(ranked[2]["recordedReason"], "shares files with DEMO-7")
        self.assertEqual(ranked[3]["unverifiedBlockers"], ["DEMO-99"])
        self.assertEqual(pickup["foldCandidates"], ["DEMO-4"])
        self.assertEqual(pickup["waiting"][0], {"id": "DEMO-7", "recordedReason": "waiting: owner"})
        self.assertTrue(any("independent verifier" in line for line in pickup["preflight"]))

    def test_pickup_exposes_capacity_phase_and_missing_evidence(self):
        issues = [issue("DEMO-1", labels=["agent-ready"]), issue("DEMO-2", labels=["agent-ready"], milestone="M2"),
                  issue("DEMO-3", "In Progress", assignee="a")]
        args = ["--json", "--explain-pickup"]
        for st, prs, expected in [
            (None, None, "state-unavailable"),
            (state([], phase="build"), None, "pull-requests-unavailable"),
            (state([], phase="plan gate"), [], "phase-held"),
            (state([], phase="build") + "## Paused for handoff\n- DEMO-3: moved offline\n", [], "paused"),
            (state([("DEMO-3", "builder")], phase="build"), [], "slots-full"),
        ]:
            with self.subTest(expected=expected):
                cfg = "flow: {max_parallel_tickets: 1}" if expected == "slots-full" else None
                _, out, _ = self.run_ledger(issues, st, prs, extra=args, cfg_text=cfg)
                self.assertEqual(json.loads(out)["pickup"]["status"], expected)
        _, out, _ = self.run_ledger(issues, state([], phase="checkpoint M1"), [], extra=args)
        self.assertEqual([row["id"] for row in json.loads(out)["pickup"]["ranked"]], ["DEMO-1"])
        _, plain, _ = self.run_ledger(issues, state([], phase="build"), [], extra=["--explain-pickup"])
        self.assertIn("1. DEMO-1", plain)
        self.assertTrue(plain.splitlines()[-1].startswith("engine-ledger: "))

    def test_pickup_scope_rejects_mismatched_saved_state_or_branch(self):
        github = "https://github.com"
        with tempfile.TemporaryDirectory() as folder:
            run = os.path.join(folder, "run.yaml")
            with open(run, "w", encoding="utf-8") as stream:
                stream.write(f"feature: {{slug: demo}}\nrepos:\n  - url: {github}/Example/Sample.git\n"
                             "    feature_branch: feature/demo\n    primary: true\n")
            extra = ["--json", "--explain-pickup", "--run", run]
            issues = [issue("DEMO-1", labels=["agent-ready"])]
            saved = state([], phase="build")
            _, out, _ = self.run_ledger(issues, saved, [], extra=extra)
            pickup = json.loads(out)["pickup"]
            self.assertEqual(pickup["scope"], {"feature": "demo", "repo": "Example/Sample", "branch": "feature/demo"})
            self.assertEqual(pickup["capturedAt"], "2026-12-12T12:00:00Z")
            for bad_state, args, status in [
                (saved.replace("Engine state: demo", "Engine state: other"), extra, "scope-mismatch"),
                (saved, extra + ["--branch", "feature/other"], "scope-mismatch"),
                (saved.replace("Engine state: demo", "Unscoped"), extra, "scope-unverified"),
            ]:
                with self.subTest(status=status):
                    _, out, _ = self.run_ledger(issues, bad_state, [], extra=args)
                    pickup = json.loads(out)["pickup"]
                    self.assertEqual(pickup["status"], status)
                    self.assertIsNone(pickup["scope"])
                    self.assertIsNone(pickup["freeSlots"])

    def test_accepted_free_slots_reason(self):
        issues = [issue("DEMO-2", labels=["agent-ready"])]
        code, out, _ = self.run_ledger(issues, state([], free="4, every ready ticket shares files with DEMO-1"))
        self.assertEqual(code, 0, out)

    def test_idle_slots_fix_gives_every_free_slots_form(self):
        code, out, _ = self.run_ledger([issue("DEMO-2", labels=["agent-ready"])], state([]))
        self.assertEqual(code, 1, out)
        for form in lg.FREE_FORMS:
            self.assertIn(form, out)
        fill = {"<n>": "4", "<ticket ids>": "DEMO-1", "<ticket>": "DEMO-2", "<why>": "blocked", ", ...": ""}
        for form in lg.FREE_FORMS[:4]:                                    # each form, filled in, explains the slots
            line = form.split("`")[1].split("Free slots: ", 1)[1]
            for k, v in fill.items():
                line = line.replace(k, v)
            code, out, _ = self.run_ledger([issue("DEMO-2", labels=["agent-ready"])], state([], free=line))
            self.assertEqual(code, 0, (line, out))

    def test_nothing_dispatchable_with_ready_ticket_is_a_finding(self):
        issues = [issue("DEMO-2", labels=["agent-ready"])]
        code, out, _ = self.run_ledger(issues, state([], free="4, nothing dispatchable"))
        self.assertEqual(code, 1)
        self.assertIn("the Free slots line says: 4, nothing dispatchable", out)

    def test_claimed_or_done_ready_tickets_do_not_count(self):
        issues = [issue("DEMO-2", "In Progress", labels=["agent-ready"], assignee="a"),
                  issue("DEMO-3", "Done", labels=["agent-ready"]),
                  issue("DEMO-4", labels=["agent-ready"])]
        code, out, _ = self.run_ledger(issues, state([("DEMO-4", "waiting: PO, since x, link")]))
        self.assertEqual(code, 0, out)

    def test_no_idle_finding_outside_build(self):
        issues = [issue("DEMO-2", labels=["agent-ready"])]
        for phase in ("plan gate", "adoption gate", "release"):
            code, out, _ = self.run_ledger(issues, state([], phase=phase))
            self.assertEqual(code, 0, out)
            self.assertIn(f"idle slots: not checked, phase is {phase.lower()}", out)
        self.assertEqual(self.run_ledger(issues, state([], phase="build"))[0], 1)

    def test_paginated_prs_and_help(self):
        with tempfile.TemporaryDirectory() as d:
            ip, pp = os.path.join(d, "i.json"), os.path.join(d, "p.json")
            with open(ip, "w") as fh:
                json.dump([issue("DEMO-1")], fh)
            old = {"number": 7, "draft": True, "created_at": "2026-12-01T00:00:00Z", "base": {"ref": "feat"}}
            with open(pp, "w") as fh:
                fh.write(json.dumps([]) + "\n" + json.dumps([old]))
            out = io.StringIO()
            with redirect_stdout(out):
                code = lg.main(["--issues", ip, "--prs", pp, "--branch", "feat", "--config", CONFIG, "--now", "2026-12-12T00:00:00Z"])
            self.assertEqual(code, 1)
            self.assertIn("stale-draft: PR #7", out.getvalue())
        with redirect_stdout(io.StringIO()):
            self.assertEqual(lg.main(["--help"]), 0)

    def test_checkpoint_checks_only_its_milestone(self):
        issues = [issue("DEMO-2", labels=["agent-ready"], milestone="M2")]
        self.assertEqual(self.run_ledger(issues, state([], phase="checkpoint M1"))[0], 0)
        issues.append(issue("DEMO-3", labels=["agent-ready"], milestone="M1", origin="qa M1"))
        code, out, _ = self.run_ledger(issues, state([], phase="checkpoint M1"), extra=["--accept-growth", "M1=1"])
        self.assertEqual(code, 1, out)
        self.assertIn("wait: DEMO-3 (", out)

    def test_rollover_and_pause_skip_slots(self):
        issues = [issue("DEMO-2", labels=["agent-ready"])]
        roll = "**Active coordinator:** claude, rolling over since 10:00\n" + state([])
        code, out, _ = self.run_ledger(issues, roll)
        self.assertEqual(code, 0, out)
        self.assertIn("rolling over", out)
        pause = state([]) + "\n## Paused for handoff\n- DEMO-1: branch x, sha y\n"
        code, out, _ = self.run_ledger(issues, pause)
        self.assertEqual(code, 0, out)
        self.assertIn("paused for handoff", out)
        empty = state([]) + "\n## Paused for handoff\nEmpty unless paused.\n"
        self.assertEqual(self.run_ledger(issues, empty)[0], 1)

    def test_adopted_draft_in_flight_is_not_stale(self):
        prs = [{"number": 7, "draft": True, "created_at": "2026-12-01T00:00:00Z", "base": {"ref": "feat"},
                "head": {"ref": "feat--DEMO-1"}}]
        st = state([]).replace("| <id> |", "| DEMO-1 | b | v | feat--DEMO-1 | a | 1 | 0/0 | review |\n| <id> |", 1)
        code, out, _ = self.run_ledger([issue("DEMO-1", "In Progress", assignee="a")], st, prs, extra=["--branch", "feat"])
        self.assertEqual(code, 0, out)

    def test_no_descriptions_skips_growth(self):
        raw = [{"identifier": f"DEMO-{n}", "status": "Todo", "labels": [], "projectMilestone": "M1"} for n in (1, 2)]
        code, out, _ = self.run_ledger(raw)
        self.assertEqual(code, 0, out)
        self.assertIn("growth: not checked, no --plan-gate and no issue has a description", out)

    def test_open_pr_and_threadless_rows_hold_no_slot(self):
        issues = [issue("DEMO-9", labels=["agent-ready"])]
        st = state([("DEMO-1", "verifier round 2"), ("DEMO-2", "round 1"), ("DEMO-3", "round 3"),
                    ("DEMO-4", "CI then merge, coordinator"), ("DEMO-5", "CI-fix builder")])
        st = st.replace("| DEMO-4 | b | v | br |", "| DEMO-4 | b | v | br4 |").replace("| DEMO-5 | b | v | br |", "| DEMO-5 | b | v | br5 |")
        st += "\n## In flight\n| Ticket | Builder | Verifier | Branch | Last sha | Round | Open red / amber | Next step, owner |\n|---|---|---|---|---|---|---|---|\n| DEMO-6 | | | br6 | a | 0 | | adopted, review next |\n"
        prs = [{"number": n, "draft": False, "created_at": "2026-12-12T00:00:00Z", "head": {"ref": f"br{n}"},
                "base": {"ref": "feat"}} for n in (4, 5)]
        code, out, _ = self.run_ledger(issues, st, prs, extra=["--branch", "feat"])
        self.assertEqual(code, 0, out)
        self.assertIn("moving 4/4", out)       # 1, 2, 3 and the CI-fix on 5; not 4 (PR open) or 6 (no thread)
        self.assertNotIn("over-slots", out)
        code, out, _ = self.run_ledger(issues, st.replace("CI-fix builder", "merge when CI is green"), prs, extra=["--branch", "feat"])
        self.assertIn("idle-slots: 1 of 4 slots free", out)
        _, out, _ = self.run_ledger(issues, st)
        self.assertIn("rows with an open PR counted as moving, no --prs", out)

    def test_nothing_dispatchable_naming_every_ticket(self):
        issues = [issue("DEMO-2", labels=["agent-ready"])]
        code, out, _ = self.run_ledger(issues, state([], free="4, nothing dispatchable: DEMO-2 needs re-fold"))
        self.assertEqual(code, 0, out)

    def test_one_page_of_many_is_refused(self):
        code, _, err = self.run_ledger({"issues": [issue("DEMO-1")], "pageInfo": {"hasNextPage": True}})
        self.assertEqual(code, 2)
        self.assertIn("only one page", err)

    def test_adoption_skips_drafts(self):
        prs = [{"number": 7, "draft": True, "created_at": "2026-12-01T00:00:00Z", "base": {"ref": "feat"}, "head": {"ref": "x"}}]
        code, out, _ = self.run_ledger([issue("DEMO-1")], state([], phase="adoption gate"), prs, extra=["--branch", "feat"])
        self.assertEqual(code, 0, out)
        self.assertIn("drafts: not checked during adoption", out)

    def test_template_free_slots_line_is_no_reason(self):
        tpl = open(os.path.join(ROOT, "templates", "briefs", "STATE.md")).read()
        line = next(x for x in tpl.splitlines() if x.startswith("Free slots:"))
        code, out, _ = self.run_ledger([issue("DEMO-2", labels=["agent-ready"])], state([]) + "\n" + line + "\n")
        self.assertEqual(code, 1, out)
        self.assertIn("idle-slots", out)

    def test_waiting_for_slot_goes_first(self):
        issues = [issue("DEMO-1", labels=["agent-ready"]), issue("DEMO-2", "In Progress", assignee="a")]
        st = state([("DEMO-2", "waiting: slot, since 10:00, none")])
        code, out, _ = self.run_ledger(issues, st)
        self.assertEqual(code, 1, out)
        self.assertIn("wait: DEMO-2, DEMO-1 (", out)
        code, out, _ = self.run_ledger([issue("DEMO-2", "In Progress", assignee="a")], st)
        self.assertEqual(code, 1, out)
        self.assertIn("wait: DEMO-2 (", out)

    def test_threadless_adopted_row_is_dispatchable_after_adoption(self):
        st = state([]).replace("| <id> |", "| DEMO-6 | | | br6 | a | 0 | | review next |\n| <id> |", 1)
        code, out, _ = self.run_ledger([issue("DEMO-6", "In Progress", assignee="a")], st)
        self.assertEqual(code, 1, out)
        self.assertIn("wait: DEMO-6 (", out)
        self.assertEqual(self.run_ledger([issue("DEMO-6", "In Progress", assignee="a")],
                                         st.replace("# Engine state: demo", "# Engine state: demo\n**Phase:** adoption gate"))[0], 0)

    def test_linked_branch_matches_open_pr(self):
        st = state([]).replace("| <id> |", "| DEMO-2 | b | v | [feat--DEMO-2](https://example.test/o/r/tree/feat--DEMO-2) | a | 1 | | merge |\n| <id> |", 1)
        prs = [{"number": 9, "draft": False, "created_at": "2026-12-12T00:00:00Z", "head": {"ref": "feat--DEMO-2"}, "base": {"ref": "feat"}}]
        _, out, _ = self.run_ledger([issue("DEMO-2", "In Review", assignee="a")], st, prs, extra=["--branch", "feat"])
        self.assertIn("moving 0/4", out)

    def test_nested_page_info_is_refused(self):
        code, _, err = self.run_ledger({"issues": {"nodes": [issue("DEMO-1")], "pageInfo": {"hasNextPage": True}}})
        self.assertEqual(code, 2)
        self.assertIn("only one page", err)

    def test_canceled_tickets_are_in_no_count(self):
        issues = [issue(f"DEMO-{n}") for n in range(1, 5)]
        issues += [issue("DEMO-10", "Canceled", origin="review DEMO-1 F2"), issue("DEMO-11", "Duplicate", origin="qa M1"),
                   issue("DEMO-12", "Canceled")]
        code, out, _ = self.run_ledger(issues)
        self.assertEqual(code, 0, out)
        self.assertIn("engine-ledger: 0/4 done", out)

    def test_plan_gate_counts_growth_without_descriptions(self):
        raw = [{"identifier": f"DEMO-{n}", "status": "Todo", "labels": [], "projectMilestone": "M1",
                "createdAt": "2026-12-01T00:00:00Z"} for n in range(1, 5)]
        raw += [{"identifier": "DEMO-9", "status": "Todo", "labels": [], "projectMilestone": "M1", "createdAt": "2026-12-05T00:00:00Z"},
                {"identifier": "DEMO-10", "status": "Todo", "labels": [], "projectMilestone": "M1", "createdAt": "2026-12-06T00:00:00Z"}]
        code, out, _ = self.run_ledger(raw, extra=["--plan-gate", "2026-12-03T00:00:00Z"])
        self.assertEqual(code, 1, out)
        self.assertIn("growth-over: milestone M1 planned 4, added 2", out)

    def test_split_parts_replace_their_canceled_parent(self):
        raw = [{"identifier": f"DEMO-{n}", "status": "Todo", "labels": [], "projectMilestone": "M1",
                "createdAt": "2026-12-01T00:00:00Z"} for n in range(1, 9)]
        raw[0]["status"] = "Canceled"                                     # DEMO-1 split into DEMO-20 and DEMO-21
        raw += [{"identifier": f"DEMO-{n}", "status": "Todo", "labels": [], "projectMilestone": "M1",
                 "createdAt": "2026-12-05T00:00:00Z", "parentId": "DEMO-1"} for n in (20, 21)]
        code, out, _ = self.run_ledger(raw, extra=["--plan-gate", "2026-12-03T00:00:00Z"])
        self.assertNotIn("growth-over", out)
        raw[-1]["parentId"] = "DEMO-2"                                    # a child of an open ticket is still growth
        raw.append({"identifier": "DEMO-22", "status": "Todo", "labels": [], "projectMilestone": "M1",
                    "createdAt": "2026-12-05T00:00:00Z", "parentId": "DEMO-3"})
        code, out, _ = self.run_ledger(raw, extra=["--plan-gate", "2026-12-03T00:00:00Z"])
        self.assertIn("planned 8, added 2 (+25%)", out)
        issues = [issue(f"DEMO-{n}") for n in range(1, 6)] + [issue("DEMO-9", origin="split DEMO-1")]
        issues[0]["status"] = "Canceled"                                  # by Origin line, no parent link
        _, out, _ = self.run_ledger(issues)
        self.assertIn("planned 5, added 0", out)
        raw = [dict(r) for r in raw[:8]]                                  # parent as an object, or as a uuid
        raw[0]["id"] = "9f1c-uuid"
        raw += [{"identifier": "DEMO-20", "status": "Todo", "labels": [], "projectMilestone": "M1", "createdAt": "2026-12-05T00:00:00Z",
                 "parent": {"id": "9f1c-uuid", "identifier": "DEMO-1", "title": "Build the settings screen"}},
                {"identifier": "DEMO-21", "status": "Todo", "labels": [], "projectMilestone": "M1", "createdAt": "2026-12-05T00:00:00Z",
                 "parentId": "9f1c-uuid"}]
        _, out, _ = self.run_ledger(raw, extra=["--plan-gate", "2026-12-03T00:00:00Z"])
        self.assertIn("planned 9, added 0", out)

    def test_done_rows_and_merge_into_hold_no_slot(self):
        issues = [issue("DEMO-1", "In Review", assignee="a"), issue("DEMO-2", "Done"), issue("DEMO-3", "In Progress", assignee="a"),
                  issue("DEMO-4", labels=["agent-ready"])]
        st = state([("DEMO-1", "squash-merge into the feature branch once CI is green"), ("DEMO-2", "build"), ("DEMO-3", "build")])
        st = st.replace("| DEMO-1 | b | v | br |", "| DEMO-1 | b | v | br1 |")
        prs = [{"number": 1, "draft": False, "created_at": "2026-12-12T00:00:00Z", "head": {"ref": "br1"}, "base": {"ref": "feat"}}]
        _, out, _ = self.run_ledger(issues, st, prs, extra=["--branch", "feat"], cfg_text="flow:\n  max_parallel_tickets: 3\n")
        self.assertIn("moving 1/3", out)
        self.assertIn("idle-slots: 2 of 3", out)

    def test_priority_orders_the_queue(self):
        issues = [issue("DEMO-1", labels=["agent-ready"]), issue("DEMO-2", labels=["agent-ready"])]
        issues[0]["priority"] = 4
        issues[1]["priority"] = {"value": 1}
        _, out, _ = self.run_ledger(issues, state([]))
        self.assertIn("wait: DEMO-2, DEMO-1 (", out)

    def test_slurped_prs(self):
        with tempfile.TemporaryDirectory() as d:
            ip, pp = os.path.join(d, "i.json"), os.path.join(d, "p.json")
            with open(ip, "w") as fh:
                json.dump([issue("DEMO-1")], fh)
            with open(pp, "w") as fh:
                json.dump([[{"number": 7, "draft": True, "created_at": "2026-12-01T00:00:00Z", "base": {"ref": "feat"}}], []], fh)
            out = io.StringIO()
            with redirect_stdout(out):
                code = lg.main(["--issues", ip, "--prs", pp, "--branch", "feat", "--config", CONFIG, "--now", "2026-12-12T00:00:00Z"])
            self.assertEqual(code, 1)
            self.assertIn("stale-draft: PR #7", out.getvalue())

    def test_stale_free_slots_count_is_no_reason(self):
        issues = [issue("DEMO-1", labels=["agent-ready"])]
        code, out, _ = self.run_ledger(issues, state([], free="3, every ready ticket shares files with DEMO-9"))
        self.assertEqual(code, 1, out)
        self.assertIn("idle-slots: 4 of 4", out)

    def test_plan_gate_needs_a_time(self):
        code, _, err = self.run_ledger([issue("DEMO-1")], extra=["--plan-gate", "2026-12-01"])
        self.assertEqual(code, 2)
        self.assertIn("give the time too", err)

    def test_slots_only(self):
        issues = [issue("DEMO-1", labels=["agent-ready"])] + [issue(f"DEMO-{n}", origin="qa M1") for n in (2, 3)]
        code, out, _ = self.run_ledger(issues, state([]), extra=["--slots-only"])
        self.assertEqual(code, 1, out)
        self.assertIn("idle-slots", out)
        self.assertNotIn("growth-over", out)
        self.assertIn("growth and drafts: not checked, --slots-only", out)

    def test_issues_without_milestone_are_in_no_count(self):
        raw = [{"identifier": "DEMO-1", "status": "Todo", "labels": ["agent-ready"], "projectMilestone": None},
               {"identifier": "DEMO-2", "status": "Done", "labels": [], "projectMilestone": {"name": "M1"}}]
        code, out, _ = self.run_ledger(raw, state([]))
        self.assertEqual(code, 0, out)
        self.assertIn("engine-ledger: 1/1 done", out)

    def test_over_slots_needs_prs(self):
        rows = [(f"DEMO-{n}", "build") for n in range(1, 6)]
        code, out, _ = self.run_ledger([issue("DEMO-1")], state(rows))
        self.assertEqual(code, 0, out)
        self.assertIn("over-slots: not checked", out)

    def test_whole_ids_in_nothing_dispatchable(self):
        issues = [issue("DEMO-1", labels=["agent-ready"]), issue("DEMO-12", labels=["agent-ready"])]
        code, out, _ = self.run_ledger(issues, state([], free="4, nothing dispatchable: DEMO-12 blocked by DEMO-5"))
        self.assertEqual(code, 1, out)

    def test_heartbeat_checkpoint_keeps_claimed_waiting_rows(self):
        st = state([("DEMO-2", "waiting: slot, since 10:00, none")], phase="checkpoint M1")
        code, out, _ = self.run_ledger([], st, extra=["--slots-only"])
        self.assertEqual(code, 1, out)
        self.assertIn("wait: DEMO-2 (", out)

    def test_row_with_open_pr_is_never_dispatchable_again(self):
        st = state([]).replace("| <id> |", "| DEMO-1 | | | `eng-1` | a | 2 | | coordinator: merge PR #5 |\n| <id> |", 1)
        prs = [{"number": 5, "draft": False, "created_at": "2026-12-12T00:00:00Z", "head": {"ref": "eng-1"}, "base": {"ref": "feat"}}]
        code, out, _ = self.run_ledger([], st, prs, extra=["--slots-only"])
        self.assertEqual(code, 0, out)

    def test_open_draft_ends_the_slot_too(self):
        st = state([("DEMO-1", "verifier round 2"), ("DEMO-2", "build"), ("DEMO-3", "build")])
        st = st.replace("| DEMO-1 | b | v | br |", "| DEMO-1 | b | v | intake-1 |")
        prs = [{"number": 8, "draft": True, "created_at": "2026-12-12T00:00:00Z", "head": {"ref": "intake-1"}, "base": {"ref": "hotfix"}}]
        code, out, _ = self.run_ledger([issue("DEMO-1")], st, prs, extra=["--branch", "feat"],
                                       cfg_text="flow:\n  max_parallel_tickets: 2\n")
        self.assertNotIn("over-slots", out)
        self.assertIn("moving 2/2", out)

    def test_engine_draft_in_its_rounds_keeps_the_slot(self):
        # A builder may open a draft while its rounds run (skills/builder-ticket step 3): the ticket
        # still moves, so it is not a free slot; once the PR is ready the slot frees.
        st = state([("DEMO-1", "verifier round 2"), ("DEMO-2", "build")])
        st = st.replace("| DEMO-1 | b | v | br |", "| DEMO-1 | b | v | feat--DEMO-1 |")
        issues = [issue("DEMO-1"), issue("DEMO-2"), issue("DEMO-3", labels=["agent-ready"])]
        cfg = "flow:\n  max_parallel_tickets: 2\n"
        pr = {"number": 9, "draft": True, "created_at": "2026-12-12T00:00:00Z", "head": {"ref": "feat--DEMO-1"}, "base": {"ref": "feat"}}
        code, out, _ = self.run_ledger(issues, st, [pr], extra=["--branch", "feat"], cfg_text=cfg)
        self.assertIn("moving 2/2", out)
        self.assertNotIn("idle-slots", out)
        code, out, _ = self.run_ledger(issues, st, [dict(pr, draft=False)], extra=["--branch", "feat"], cfg_text=cfg)
        self.assertIn("moving 1/2", out)

    def test_waiting_slot_row_with_an_engine_draft_is_queued(self):
        # A claimed ticket waiting for a slot whose draft is still in its rounds gets a new pair
        # (it reuses the draft); with a ready PR open it does not.
        st = state([("DEMO-1", "waiting: slot, since 2026-12-12T10:00:00Z")])
        st = st.replace("| DEMO-1 | b | v | br |", "| DEMO-1 | b | v | feat--DEMO-1 |")
        pr = {"number": 9, "draft": True, "created_at": "2026-12-12T00:00:00Z", "head": {"ref": "feat--DEMO-1"}, "base": {"ref": "feat"}}
        code, out, _ = self.run_ledger([issue("DEMO-1")], st, [pr], extra=["--branch", "feat"])
        self.assertIn("idle-slots", out)
        self.assertIn("DEMO-1", out)
        code, out, _ = self.run_ledger([issue("DEMO-1")], st, [dict(pr, draft=False)], extra=["--branch", "feat"])
        self.assertNotIn("idle-slots", out)

    def test_heartbeat_keeps_a_draft_slot_with_the_branch_from_run(self):
        # The heartbeat passes --run and no --branch: the feature branch comes from run.yaml.
        st = state([("DEMO-1", "verifier round 2"), ("DEMO-2", "build")])
        st = st.replace("| DEMO-1 | b | v | br |", "| DEMO-1 | b | v | feat--DEMO-1 |")
        issues = [issue("DEMO-3", labels=["agent-ready"])]
        pr = {"number": 9, "draft": True, "created_at": "2026-12-12T00:00:00Z", "head": {"ref": "feat--DEMO-1"}, "base": {"ref": "feat"}}
        with tempfile.TemporaryDirectory() as d:
            run = os.path.join(d, "run.yaml")
            with open(run, "w") as fh:
                fh.write("repos:\n  - url: x\n    feature_branch: feat\n    primary: true\n")
            cfg = "flow:\n  max_parallel_tickets: 2\n"
            _, out, _ = self.run_ledger(issues, st, [pr], extra=["--slots-only", "--run", run], cfg_text=cfg)
            self.assertIn("moving 2/2", out)
            _, out, _ = self.run_ledger(issues, st, [dict(pr, draft=False)], extra=["--slots-only", "--run", run], cfg_text=cfg)
            self.assertIn("moving 1/2", out)

    def test_over_slots(self):
        rows = [(f"DEMO-{n}", "build") for n in range(1, 6)]
        code, out, _ = self.run_ledger([issue("DEMO-1")], state(rows), prs=[])
        self.assertIn("over-slots: 5 tickets moving", out)
        self.assertEqual(code, 1)

    def test_growth(self):
        issues = [issue(f"DEMO-{n}") for n in range(1, 5)]
        issues += [issue("DEMO-10", origin="review DEMO-1 F2"), issue("DEMO-11", origin="setup for DEMO-2")]
        issues += [issue("DEMO-12", labels=["follow-up"], origin="x")]                   # the list ticket is exempt
        issues += [issue("DEMO-13", desc="Intake: from chat", origin="y")]               # intake is exempt
        code, out, _ = self.run_ledger(issues)
        self.assertEqual(code, 1)
        self.assertIn("growth-over: milestone M1 planned 4, added 2 (+50%, ask at 25%), by origin:", out)
        self.assertIn("review 1", out)
        self.assertIn("slots: not checked, no --state", out)
        self.assertEqual(self.run_ledger(issues, extra=["--accept-growth", "M1=2"])[0], 0)
        code, out, _ = self.run_ledger(issues, extra=["--accept-growth", "M1=1"])
        self.assertEqual(code, 1)
        self.assertIn("past the 1 the owner accepted", out)
        self.assertEqual(self.run_ledger(issues, extra=["--accept-growth", "M1"])[0], 2)

    def test_milestone_of_only_added_tickets(self):
        issues = [issue("DEMO-1")] + [issue(f"DEMO-{n}", milestone="M2", origin="split DEMO-1") for n in (2, 3)]
        code, out, _ = self.run_ledger(issues)
        self.assertEqual(code, 1)
        self.assertIn("growth-over: milestone M2 holds only tickets added after the plan gate (2)", out)
        self.assertEqual(self.run_ledger(issues, extra=["--accept-growth", "M2=2"])[0], 0)

    def test_growth_at_the_line_passes(self):
        issues = [issue(f"DEMO-{n}") for n in range(1, 5)] + [issue("DEMO-10", origin="qa M1")]
        self.assertEqual(self.run_ledger(issues)[0], 0)

    def test_growth_ask_from_config(self):
        issues = [issue(f"DEMO-{n}") for n in range(1, 5)] + [issue("DEMO-10", origin="qa M1")]
        code, out, _ = self.run_ledger(issues, cfg_text="cut:\n  growth_ask: 0.1\n")
        self.assertEqual(code, 1, out)

    def test_stale_draft(self):
        def pr(n, draft, created, base="feat", head=None):
            return {"number": n, "draft": draft, "created_at": created, "head": {"ref": head or f"feat--DEMO-{n}"},
                    "base": {"ref": base}}
        prs = [pr(7, True, "2026-12-10T12:00:00Z"),
               pr(8, True, "2026-12-12T06:00:00Z"),                        # young
               pr(9, False, "2026-12-01T00:00:00Z"),                       # ready
               pr(10, True, "2026-12-01T00:00:00Z", base="main", head="someone/wip"),   # not into the run's branch
               pr(11, True, "2026-12-01T00:00:00Z", base="intake"),        # an intake draft
               pr(12, True, None), pr(13, True, "not a date")]             # unreadable: skipped, not a crash
        code, out, _ = self.run_ledger([issue("DEMO-1")], prs=prs, extra=["--branch", "feat"])
        self.assertEqual(code, 1, out)
        self.assertIn("stale-draft: PR #7 (feat--DEMO-7) into feat has been a draft for 48 h, over 24", out)
        self.assertIn("the owner decides", out)
        for n in ("#8", "#9", "#10", "#11", "#12", "#13"):
            self.assertNotIn(n, out)

    def test_draft_waiting_in_the_run_is_not_stale(self):
        prs = [{"number": 7, "draft": True, "created_at": "2026-12-01T00:00:00Z", "base": {"ref": "feat"},
                "head": {"ref": "feat--DEMO-7"}}]
        st = full_state([("DEMO-7", "feat--DEMO-7", "waiting: PR #6, since 2026-12-12T10:00Z")])
        code, out, _ = self.run_ledger([issue("DEMO-7")], st=st, prs=prs, extra=["--branch", "feat"])
        self.assertNotIn("stale-draft", out)

    def test_drafts_need_a_branch(self):
        prs = [{"number": 7, "draft": True, "created_at": "2026-12-01T00:00:00Z", "base": {"ref": "feat"}}]
        code, out, _ = self.run_ledger([issue("DEMO-1")], prs=prs)
        self.assertEqual(code, 0, out)
        self.assertIn("drafts: not checked, no feature branch", out)

    def test_branch_from_run(self):
        with tempfile.TemporaryDirectory() as d:
            run = os.path.join(d, "run.yaml")
            with open(run, "w") as fh:
                fh.write("repos:\n  - url: x\n    feature_branch: feat\n    primary: true\n")
            self.assertEqual(lg.run_branch(run), "feat")
            prs = [{"number": 7, "draft": True, "created_at": "2026-12-01T00:00:00Z", "base": {"ref": "feat"}}]
            code, out, _ = self.run_ledger([issue("DEMO-1")], prs=prs, extra=["--run", run])
        self.assertEqual(code, 1, out)
        self.assertIn("stale-draft: PR #7", out)

    def test_stale_draft_hours_zero_is_off(self):
        prs = [{"number": 7, "draft": True, "created_at": "2026-12-01T00:00:00Z", "base": {"ref": "feat"}}]
        code, out, _ = self.run_ledger([issue("DEMO-1")], prs=prs, extra=["--branch", "feat"],
                                       cfg_text="flow:\n  stale_draft_hours: 0\n")
        self.assertEqual(code, 0, out)
        self.assertIn("flow.stale_draft_hours is 0", out)

    def test_linked_and_code_ids_in_the_table(self):
        issues = [issue("DEMO-1", "In Progress", labels=["agent-ready"]), issue("DEMO-2", "In Progress", labels=["agent-ready"])]
        st = state([("[DEMO-1](https://example.test/issue/DEMO-1)", "build"), ("`DEMO-2`", "build")])
        code, out, _ = self.run_ledger(issues, st)
        self.assertEqual(code, 0, out)
        self.assertIn("moving 2/4", out)

    def test_started_ready_ticket_is_not_queued(self):
        issues = [issue("DEMO-1", "In Progress", labels=["agent-ready"]),
                  {"identifier": "DEMO-2", "state": {"name": "Doing", "type": "started"}, "labels": ["agent-ready"]}]
        code, out, _ = self.run_ledger(issues, state([]))
        self.assertEqual(code, 0, out)

    def test_custom_open_status_name_is_queued(self):
        code, out, _ = self.run_ledger([issue("DEMO-2", "Ready for dev", labels=["agent-ready"])], state([]))
        self.assertEqual(code, 1, out)
        self.assertIn("idle-slots", out)

    def test_linear_shapes(self):
        raw = {"nodes": [{"id": "DEMO-1", "state": {"name": "Started", "type": "started"},
                          "labels": {"nodes": [{"name": "agent-ready"}]}, "milestone": "M1", "assigneeId": "u1"},
                         {"identifier": "DEMO-2", "statusType": "canceled", "status": "Won't do", "labels": []}]}
        n = [lg.normalise(x) for x in raw["nodes"]]
        self.assertEqual(n[0]["labels"], ["agent-ready"])
        self.assertTrue(n[0]["assigned"])
        self.assertTrue(n[1]["done"])

    def test_bad_input(self):
        self.assertEqual(self.run_ledger({"issues": "nope"})[0], 2)
        self.assertEqual(self.run_ledger([{"title": "no id"}])[0], 2)
        with tempfile.TemporaryDirectory() as d:
            err = io.StringIO()
            with redirect_stderr(err):
                self.assertEqual(lg.main(["--issues", os.path.join(d, "missing.json"), "--config", CONFIG]), 2)
            with redirect_stderr(err):
                self.assertEqual(lg.main(["--config", CONFIG]), 2)

    def test_json(self):
        code, out, _ = self.run_ledger([issue("DEMO-1")], extra=["--json"])
        data = json.loads(out)
        self.assertEqual(data["total"], 1)
        self.assertEqual(code, 0)


    def test_default_is_ten_slots(self):
        _, out, _ = self.run_ledger([issue("DEMO-1", "Done")], state([]), [], cfg_text="")
        self.assertIn("moving 0/10", out)
        self.assertEqual(lg.ledger([], {}, state([]), [], {}, lg.parse_time("2026-12-12T00:00:00Z"))["slots"], 10)

    def test_working_counts_the_role_the_next_step_names(self):
        st = state([("DEMO-1", "verifier round 2"), ("DEMO-2", "builder fixes verifier F-1"), ("DEMO-3", "build"),
                    ("DEMO-4", "builder and verifier pair on F-2")])
        st += "\n".join(["## Workers", "| Title | Role | Ticket | Platform | Link | State | Tokens |", "|---|---|---|---|---|---|---|",
                         "| a | Builder | DEMO-1 | claude | l | running | unknown |",
                         "| b | Verifier | DEMO-1 | claude | l | running | unknown |",
                         "| c | Builder | DEMO-2 | claude | l | running | unknown |",
                         "| d | Verifier | DEMO-2 | claude | l | parked | unknown |",
                         "| e | Builder | DEMO-3 | claude | l | running | unknown |",
                         "| f | Builder | DEMO-4 | claude | l | running | unknown |"]) + "\n"
        issues = [issue(i, "In Progress", assignee="a") for i in ("DEMO-1", "DEMO-2", "DEMO-3", "DEMO-4")]
        _, out, _ = self.run_ledger(issues, st, [])
        self.assertIn("moving 4/4, working 5,", out)        # one each, the builder only on F-1, both on F-2
        _, out, _ = self.run_ledger(issues, st, [], extra=["--json"])
        self.assertEqual(json.loads(out)["working_by_role"], {"builder": 3, "verifier": 2})

    def test_thin_queue(self):
        issues = [issue("DEMO-1", "In Progress", assignee="a"), issue("DEMO-2", labels=["agent-ready"]),
                  issue("DEMO-3"), issue("DEMO-4")]
        st = state([("DEMO-1", "build")], free="3, nothing dispatchable: DEMO-2 shares files with DEMO-1")
        code, out, _ = self.run_ledger(issues, st, [])
        self.assertEqual(code, 1)
        self.assertIn("thin-queue: 0 dispatchable tickets for 3 free slots, want 4 (the free slots, at least flow.ready_queue_min 4); "
                      "2 open tickets lack agent-ready: DEMO-3, DEMO-4. Fix: have the planner fold", out)
        _, out, _ = self.run_ledger(issues[:2], st, [])                     # nothing left to fold: no finding
        self.assertNotIn("thin-queue", out)
        cfg = "flow:\n  max_parallel_tickets: 2\n"
        _, out, _ = self.run_ledger(issues, state([("DEMO-1", "build")]), [], cfg_text=cfg)
        self.assertIn("thin-queue: 1 dispatchable tickets for 1 free slots, want 2", out)
        _, out, _ = self.run_ledger(issues, state([("DEMO-1", "build")]), [], cfg_text=cfg + "  ready_queue_min: 0\n")
        self.assertNotIn("thin-queue", out)                                # 1 dispatchable for 1 free slot

    def test_thin_queue_skips_tickets_held_back_on_purpose_and_a_full_queue(self):
        moving = [issue(f"DEMO-{n}", "In Progress", assignee="a") for n in (1, 2, 3, 4)]
        held = [issue("DEMO-5", labels=["agent-blocked"]), issue("DEMO-6"), issue("DEMO-7")]
        held[1]["blockedBy"] = ["DEMO-1"]
        held[2]["labels"] = ["follow-up"]
        st = state([(f"DEMO-{n}", "build") for n in (1, 2, 3, 4)], free="none")
        code, out, _ = self.run_ledger(moving + held, st, [])
        self.assertNotIn("thin-queue", out)                                # each open ticket is held back on purpose
        self.assertEqual(code, 0, out)
        ready = [issue(f"DEMO-{n}", labels=["agent-ready"]) for n in (10, 11, 12, 13)]
        cfg = "flow:\n  max_parallel_tickets: 4\n  ready_queue_min: 3\n"
        _, out, _ = self.run_ledger(moving[:2] + ready + [issue("DEMO-8")], state([("DEMO-1", "build"), ("DEMO-2", "build")]),
                                    [], cfg_text=cfg)
        self.assertNotIn("thin-queue", out)                                # 4 ready: fills 2 free slots, over the minimum 3

    def test_thin_queue_with_every_slot_full_and_one_ticket_to_fold(self):
        # Documented: fewer dispatchable tickets than flow.ready_queue_min (unset: the slots) is thin,
        # full slots or not, so the planner folds ahead of the next free slot.
        moving = [issue(f"DEMO-{n}", "In Progress", assignee="a") for n in (1, 2, 3, 4)]
        st = state([(f"DEMO-{n}", "build") for n in (1, 2, 3, 4)], free="none")
        code, out, _ = self.run_ledger(moving + [issue("DEMO-6")], st, [])
        self.assertIn("thin-queue: 0 dispatchable tickets for 0 free slots, want 4", out)
        self.assertIn("lack agent-ready: DEMO-6.", out)
        self.assertEqual(code, 1, out)

    def test_free_slots_reason_keeps_its_prose_whole(self):
        issues = [issue("DEMO-3", labels=["agent-ready"]), issue("DEMO-4", labels=["agent-ready"])]
        st = state([], free="2, nothing dispatchable: DEMO-3 waits on the PO, who has the spec: due Friday; "
                             "DEMO-4 shares files with DEMO-9, DEMO-10.")
        _, out, _ = self.run_ledger(issues, st, [])
        self.assertIn("DEMO-3 (waits on the PO, who has the spec: due Friday), DEMO-4 (shares files with DEMO-9, DEMO-10)", out)

    def test_blocker_object_is_read_by_identifier_not_title(self):
        issues = [issue("DEMO-2", labels=["agent-ready"]), issue("DEMO-7", "In Progress")]
        issues[0]["blockedBy"] = [{"id": "u7", "identifier": "DEMO-7", "title": "Add export"}]
        _, out, _ = self.run_ledger(issues, state([]), [])
        self.assertIn("DEMO-2 (blocker DEMO-7 open)", out)

    def test_free_slots_reason_keeps_the_ids_it_names(self):
        issues = [issue("DEMO-2", labels=["agent-ready"]), issue("DEMO-3", labels=["agent-ready"])]
        st = state([], free="3, nothing dispatchable: DEMO-2 shares files with DEMO-3, DEMO-9; DEMO-3 shares files with DEMO-2")
        _, out, _ = self.run_ledger(issues, st, [])
        self.assertIn("DEMO-2 (shares files with DEMO-3, DEMO-9), DEMO-3 (shares files with DEMO-2)", out)

    def test_team_config_at_the_old_default_gets_a_note(self):
        code, out, _ = self.run_ledger([issue("DEMO-1", "Done")])
        self.assertIn("note: the team config sets flow.max_parallel_tickets to 4, the old default (now 10)", out)
        self.assertIn("put it to the owner once, in the next batched message", out)
        with open(os.path.join(ROOT, "skills", "coordinator-playbook", "SKILL.md")) as fh:
            self.assertIn("`override-below-team` and `note:` lines each get one `Waiting on the owner` row", fh.read())
        self.assertEqual(code, 0, out)
        _, out, _ = self.run_ledger([issue("DEMO-1", "Done")], cfg_text="flow:\n  max_parallel_tickets: 6\n")
        self.assertNotIn("note:", out)

    def test_idle_slots_names_why_each_ticket_waits(self):
        issues = [issue("DEMO-2", labels=["agent-ready"]), issue("DEMO-3", labels=["agent-ready"]),
                  issue("DEMO-4", labels=["agent-ready"]), issue("DEMO-7", "In Progress")]
        issues[0]["blockedBy"] = [{"identifier": "DEMO-7"}]
        st = state([], free="2, nothing dispatchable: DEMO-3 shares files with DEMO-9")
        _, out, _ = self.run_ledger(issues, st, [])
        self.assertIn("wait: DEMO-2 (blocker DEMO-7 open), DEMO-3 (shares files with DEMO-9), DEMO-4 (the Free", out)

    def test_lite_profile_in_run_needs_the_owners_reason(self):
        with tempfile.TemporaryDirectory() as d:
            team, run = os.path.join(d, "config.yaml"), os.path.join(d, "run.yaml")
            with open(team, "w") as fh:
                fh.write("flow:\n  max_parallel_tickets: 10\n")
            with open(run, "w") as fh:
                fh.write("overrides:\n  profile: lite\n")
            _, out, _ = self.run_ledger([issue("DEMO-1", "Done")], extra=["--run", run, "--config", team])
            self.assertIn("override-below-team: run.yaml sets flow.max_parallel_tickets to 4, below the team config's 10 "
                          "(profile lite in run.yaml", out)
            with open(os.path.join(d, "DECISIONS.md"), "w") as fh:
                fh.write("- 2026-12-12, owner: profile lite to save usage\n")
            _, out, _ = self.run_ledger([issue("DEMO-1", "Done")], extra=["--run", run, "--config", team])
            self.assertNotIn("override-below-team", out)
            with open(run, "a") as fh:      # a cap below the lite preset is still the run's own
                fh.write("  flow:\n    max_parallel_tickets: 1\n")
            _, out, _ = self.run_ledger([issue("DEMO-1", "Done")], extra=["--run", run, "--config", team])
            self.assertIn("override-below-team: run.yaml sets flow.max_parallel_tickets to 1, below the team config's 10.", out)
            with open(run, "w") as fh:
                fh.write("overrides:\n  profile: lite\n")
            with open(os.path.join(d, "DECISIONS.md"), "w") as fh:   # naming another profile is no reason
                fh.write("- 2026-12-01, owner: profile full stays, no lite\n")
            _, out, _ = self.run_ledger([issue("DEMO-1", "Done")], extra=["--run", run, "--config", team])
            self.assertIn("override-below-team", out)

    def test_lite_team_profile_is_not_the_old_default(self):
        with tempfile.TemporaryDirectory() as d:
            team = os.path.join(d, "config.yaml")
            with open(team, "w") as fh:
                fh.write("profile: lite\n")
            _, out, _ = self.run_ledger([issue("DEMO-1", "Done")], extra=["--config", team])
            self.assertNotIn("old default", out)

    def test_run_override_below_team(self):
        with tempfile.TemporaryDirectory() as d:
            team, run = os.path.join(d, "config.yaml"), os.path.join(d, "run.yaml")
            with open(team, "w") as fh:
                fh.write("flow:\n  max_parallel_tickets: 6\n")
            with open(run, "w") as fh:
                fh.write("overrides:\n  flow:\n    max_parallel_tickets: 4\n")
            _, out, _ = self.run_ledger([issue("DEMO-1", "Done")], extra=["--run", run, "--config", team])
            self.assertIn("override-below-team: run.yaml sets flow.max_parallel_tickets to 4, below the team config's 6", out)
            with open(os.path.join(d, "DECISIONS.md"), "w") as fh:          # a quoted prose cap is not the owner's reason
                fh.write("- 2026-12-01: project description \"max 2 at once\" -> flow.max_parallel_tickets, put to the PO\n")
            _, out, _ = self.run_ledger([issue("DEMO-1", "Done")], extra=["--run", run, "--config", team])
            self.assertIn("override-below-team", out)
            with open(os.path.join(d, "DECISIONS.md"), "a") as fh:
                fh.write("- 2026-12-01, owner: flow.max_parallel_tickets 4 while the runner pool is small\n")
            code, out, _ = self.run_ledger([issue("DEMO-1", "Done")], extra=["--run", run, "--config", team])
            self.assertEqual(code, 0, out)

    def test_only_the_owners_own_entry_silences_override_below_team(self):
        with tempfile.TemporaryDirectory() as d:
            team, run = os.path.join(d, "config.yaml"), os.path.join(d, "run.yaml")
            with open(team, "w") as fh:
                fh.write("flow:\n  max_parallel_tickets: 6\n")
            with open(run, "w") as fh:
                fh.write("overrides:\n  flow:\n    max_parallel_tickets: 4\n")
            for line, silenced in [
                    ("- 2026-12-01: flow.max_parallel_tickets 4, put to owner: pending\n", False),
                    ("- 2026-12-01: flow.max_parallel_tickets 4, owner: asked, no answer\n", False),
                    ("- 2026-12-01: flow.max_parallel_tickets 4, by Sam, because the pool is small\n", False),
                    ("- 2026-12-01: flow.max_parallel_tickets 4, by owner, because the pool is small\n", True),
                    ("- 2026-12-01T09:30Z, owner: \"keep flow.max_parallel_tickets at 4\"\n", True)]:
                with open(os.path.join(d, "DECISIONS.md"), "w") as fh:
                    fh.write(line)
                code, out, _ = self.run_ledger([issue("DEMO-1", "Done")], extra=["--run", run, "--config", team])
                self.assertEqual(code == 0, silenced, (line, out))
                if not silenced:
                    self.assertIn("a line naming flow.max_parallel_tickets that starts `- <date>, owner:` or says `by owner`", out)


def full_state(flight, workers=(), dispatched=()):
    """A state document with In flight rows (ticket, branch, next step), Workers rows (ticket, state,
    tokens) and Dispatch lines rows (ticket, at)."""
    lines = ["# Engine state: demo", "", "## Workers",
             "| Title | Role | Ticket | Platform | Link | State | Tokens |", "|---|---|---|---|---|---|---|"]
    lines += [f"| [demo] {(r[0] if r else 'builder').title()} {t} | {r[0] if r else 'builder'} | {t} | claude | link | {st} | {tok} |"
              for t, st, tok, *r in workers]                     # an optional fourth item is the role
    lines += ["", "## In flight", "| Ticket | Builder | Verifier | Branch | Last sha | Round | Open red / amber | Next step, owner |",
              "|---|---|---|---|---|---|---|---|"]
    lines += [f"| {t} | b | v | {br} | abc | 1 | 0/0 | {nxt} |" for t, br, nxt in flight]
    lines += ["", "## Dispatch lines", "| Ticket | Role | Line | At |", "|---|---|---|---|"]
    lines += [f"| {t} | builder | tier=coding | {at} |" for t, at in dispatched]
    return "\n".join(lines) + "\n"


class StaleClaim(unittest.TestCase):
    run_ledger = Ledger.run_ledger

    # --now is 2026-12-12T12:00:00Z; flow.stall_minutes is 45 in the template config.
    def issues(self, *ids, ready=()):
        return ([issue(i, "In Progress", assignee="a") for i in ids]
                + [issue(i, labels=["agent-ready"]) for i in ready])

    def test_dead_thread_is_a_stale_claim(self):
        # Its builder died (no end line, marked ended) and its PR was closed: not in the open PRs.
        st = full_state([("DEMO-1", "br1", "verifier round 2")],
                        [("DEMO-1", "ended, usage ran out 2026-12-12T09:00Z", "unknown"), ("DEMO-1", "ended", "120k")],
                        [("DEMO-1", "2026-12-12T08:00:00Z")])
        code, out, _ = self.run_ledger(self.issues("DEMO-1"), st, [], extra=["--slots-only"])
        self.assertEqual(code, 1, out)
        self.assertIn("stale-claim: DEMO-1 is marked moving but holds no slot: no live thread in Workers (every row ended)", out)
        self.assertIn("moving 0/4", out)

    def test_stale_claim_is_not_working_and_its_slot_counts_free_for_thin_queue(self):
        # Two slots: DEMO-2 is live, DEMO-1's threads all ended. DEMO-1 is no working thread, and its
        # slot is free: one free slot, filled only by DEMO-1's own restart, under the minimum 2.
        st = full_state([("DEMO-1", "br1", "build"), ("DEMO-2", "br2", "build")],
                        [("DEMO-1", "ended", "900"), ("DEMO-2", "running, last report 2026-12-12T11:50Z", "unknown")])
        code, out, _ = self.run_ledger(self.issues("DEMO-1", "DEMO-2") + [issue("DEMO-3")], st, [],
                                       cfg_text="flow:\n  max_parallel_tickets: 2\n")
        self.assertEqual(code, 1, out)
        self.assertIn("stale-claim: DEMO-1", out)
        self.assertIn("moving 1/2, working 1,", out)
        self.assertIn("thin-queue: 1 dispatchable tickets for 1 free slots, want 2", out)
        self.assertIn("lack agent-ready: DEMO-3.", out)

    def test_no_workers_row_is_a_stale_claim(self):
        st = full_state([("DEMO-1", "br1", "build")], [], [("DEMO-1", "2026-12-12T11:55:00Z")])
        code, out, _ = self.run_ledger(self.issues("DEMO-1"), st, [], extra=["--slots-only"])
        self.assertIn("stale-claim: DEMO-1 is marked moving but holds no slot: no live thread in Workers (no row)", out)

    def test_silent_past_stall_minutes_is_only_reported(self):
        # A builder sends the coordinator nothing between dispatch and its PR line: silence is not death.
        # It keeps its slot (no idle-slots, still moving) and goes to the stall check, which asks first.
        st = full_state([("DEMO-2", "br2", "build")], [("DEMO-2", "running, last report 2026-12-12T10:30Z", "unknown")],
                        [("DEMO-2", "2026-12-12T10:30:00Z")])
        code, out, _ = self.run_ledger(self.issues("DEMO-2", ready=["DEMO-9"]), st, [],
                                       extra=["--slots-only"], cfg_text="flow:\n  max_parallel_tickets: 1\n")
        self.assertEqual(code, 1, out)
        self.assertIn("silent-claim: DEMO-2 has had no sign of life for 90 min, over flow.stall_minutes 45", out)
        self.assertIn("moving 1/1, working 1,", out)
        self.assertIn("ask it once, and end it only if it stays silent", out)
        self.assertNotIn("stale-claim", out)
        self.assertNotIn("idle-slots", out)
        self.assertIn("moving 1/1", out)

    def test_stale_claim_counts_a_dead_builder_as_a_stall(self):
        st = full_state([("DEMO-1", "br1", "build")], [("DEMO-1", "ended", "unknown")], [("DEMO-1", "2026-12-12T11:55:00Z")])
        code, out, _ = self.run_ledger(self.issues("DEMO-1"), st, [], extra=["--slots-only"])
        self.assertIn("Tokens `unknown` adds one to its stall count (skills/review-loop-runner 4c)", out)
        self.assertNotIn("second stale claim", out)
        self.assertNotIn("end any thread", out)

    def test_time_with_no_timezone_is_ignored_and_named(self):
        # 11:50 with no zone must not count as a sign of life: the only zoned time is 09:00, so it is silent.
        st = full_state([("DEMO-2", "br2", "build")], [("DEMO-2", "running, last report 2026-12-12T11:50", "unknown")],
                        [("DEMO-2", "2026-12-12T09:00:00Z")])
        code, out, _ = self.run_ledger(self.issues("DEMO-2"), st, [], extra=["--slots-only"])
        self.assertIn("silent-claim: DEMO-2 has had no sign of life for 180 min", out)
        self.assertIn("stale claims: times with no timezone ignored for DEMO-2", out)
        st = full_state([("DEMO-2", "br2", "build")], [("DEMO-2", "running, last report 2026-12-12 11:50", "unknown")])
        code, out, _ = self.run_ledger(self.issues("DEMO-2"), st, [], extra=["--slots-only"])
        self.assertIn("stale claims: silence not checked for DEMO-2", out)

    def test_playbook_ledger_command_passes_branch_heads(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with open(os.path.join(root, "skills", "coordinator-playbook", "SKILL.md"), encoding="utf-8") as fh:
            play = fh.read()
        self.assertRegex(play, r"--slots-only[^`]*--branches <file>")
        self.assertIn("silent-claim", play)
        with open(os.path.join(root, "skills", "review-loop-runner", "SKILL.md"), encoding="utf-8") as fh:
            self.assertIn("`stale-claim`", fh.read())

    def test_live_tickets_are_not_flagged(self):
        old = "2026-12-12T09:00:00Z"
        st = full_state([("DEMO-3", "br3", "build"), ("DEMO-4", "br4", "ci-fix builder"), ("DEMO-5", "br5", "build")],
                        [("DEMO-3", "running, last report 2026-12-12T11:30Z", "unknown"),
                         ("DEMO-4", f"running, last report {old}", "unknown"), ("DEMO-5", f"running {old}", "unknown")],
                        [("DEMO-3", old), ("DEMO-4", old), ("DEMO-5", old)])
        prs = [{"number": 4, "draft": False, "created_at": old, "updated_at": "2026-12-12T11:50:00Z",
                "head": {"ref": "br4"}, "base": {"ref": "feat"}}]
        with tempfile.TemporaryDirectory() as d:
            hp = os.path.join(d, "heads.json")
            with open(hp, "w") as fh:     # a push on br5, in the shape `gh api .../branches/<name>` writes
                fh.write(json.dumps({"name": "br5", "commit": {"commit": {"committer": {"date": "2026-12-12T11:40:00Z"}}}}))
            code, out, _ = self.run_ledger(self.issues("DEMO-3", "DEMO-4", "DEMO-5"), st, prs,
                                           extra=["--slots-only", "--branches", hp])
        self.assertNotIn("stale-claim", out)
        self.assertIn("moving 3/4", out)
        code, out, _ = self.run_ledger(self.issues("DEMO-3", "DEMO-4", "DEMO-5"), st, prs, extra=["--slots-only"])
        self.assertIn("silent-claim: DEMO-5", out)         # without the push it has been silent since 09:00
        self.assertNotIn("claim: DEMO-3", out)
        self.assertNotIn("claim: DEMO-4", out)

    def test_waiting_ticket_is_not_flagged(self):
        st = full_state([("DEMO-6", "br6", "waiting: owner, since 2026-12-11T09:00Z, link")],
                        [("DEMO-6", "ended", "90k")], [("DEMO-6", "2026-12-11T08:00:00Z")])
        code, out, _ = self.run_ledger(self.issues("DEMO-6"), st, [], extra=["--slots-only"])
        self.assertEqual(code, 0, out)
        self.assertNotIn("stale-claim", out)

    def test_stale_claim_frees_a_slot_for_idle_slots(self):
        recent = "running, last report 2026-12-12T11:45Z"
        flight = [(f"DEMO-{n}", f"br{n}", "build") for n in (1, 2, 3, 4)]
        workers = [("DEMO-1", "ended", "unknown")] + [(f"DEMO-{n}", recent, "unknown") for n in (2, 3, 4)]
        st = full_state(flight, workers, [(f"DEMO-{n}", "2026-12-12T11:00:00Z") for n in (1, 2, 3, 4)])
        code, out, _ = self.run_ledger(self.issues("DEMO-1", "DEMO-2", "DEMO-3", "DEMO-4", ready=["DEMO-9"]), st, [],
                                       extra=["--slots-only"])
        self.assertEqual(code, 1, out)
        self.assertIn("stale-claim: DEMO-1", out)
        self.assertIn("idle-slots: 1 of 4 slots free while 2 dispatchable tickets wait: DEMO-1, DEMO-9", out)
        self.assertIn("moving 3/4", out)

    def test_unpushed_branch_404_is_skipped_and_named(self):
        # `gh api .../branches/<b>` writes this body to stdout for a branch not pushed yet; with it in the
        # file the ledger must still run, not exit 2. A head time with no timezone is skipped too.
        not_found = ('{"message":"Branch not found","documentation_url":'
                     '"https://docs.github.com/' 'rest/branches/branches#get-a-branch","status":"404"}')
        pushed = json.dumps({"name": "br5", "commit": {"commit": {"committer": {"date": "2026-12-12T11:40:00Z"}}}})
        naive = json.dumps({"name": "br6", "commit": {"commit": {"committer": {"date": "2026-12-12T11:40:00"}}}})
        st = full_state([("DEMO-5", "br5", "build"), ("DEMO-6", "br6", "build")],
                        [("DEMO-5", "running", "unknown"), ("DEMO-6", "running", "unknown")],
                        [("DEMO-5", "2026-12-12T09:00:00Z"), ("DEMO-6", "2026-12-12T09:00:00Z")])
        with tempfile.TemporaryDirectory() as d:
            hp = os.path.join(d, "heads.json")
            with open(hp, "w") as fh:
                fh.write(pushed + "\n" + not_found + "\n" + naive + "\n")
            code, out, err = self.run_ledger(self.issues("DEMO-5", "DEMO-6"), st, [],
                                             extra=["--slots-only", "--branches", hp])
        self.assertEqual(code, 1, out + err)
        self.assertIn("branch heads: skipped an entry (Branch not found), br6 (no timezone in 2026-12-12T11:40:00)", out)
        self.assertNotIn("claim: DEMO-5", out)                # its push counts
        self.assertIn("silent-claim: DEMO-6 has had no sign of life for 180 min", out)   # the zone-less push does not

    def test_dead_continue_pair_on_an_engine_draft_restarts_as_a_pair(self):
        # An engine draft still in its rounds is not a finished PR: a dead Continue pair restarts as a pair.
        pr = {"number": 4, "draft": True, "created_at": "2026-12-12T08:00:00Z", "head": {"ref": "br4"}, "base": {"ref": "feat"}}
        st = full_state([("DEMO-4", "br4", "Continue: 4 more rounds, builder round 10")], [("DEMO-4", "ended", "unknown")],
                        [("DEMO-4", "2026-12-12T09:00:00Z")])
        _, out, _ = self.run_ledger(self.issues("DEMO-4"), st, [pr], extra=["--slots-only", "--branch", "feat"])
        self.assertIn("restarts later as a new pair", out)
        _, out, _ = self.run_ledger(self.issues("DEMO-4"), st, [dict(pr, draft=False)], extra=["--slots-only", "--branch", "feat"])
        self.assertIn("on its open PR, not a new pair", out)

    def test_stale_rework_builder_restarts_on_its_open_pr(self):
        # A CI-fix builder on an open PR died: it restarts on that PR, never as a new pair.
        prs = [{"number": 4, "draft": False, "created_at": "2026-12-12T08:00:00Z", "head": {"ref": "br4"}, "base": {"ref": "feat"}}]
        st = full_state([("DEMO-4", "br4", "ci-fix builder")], [("DEMO-4", "ended", "unknown")], [("DEMO-4", "2026-12-12T09:00:00Z")])
        code, out, _ = self.run_ledger(self.issues("DEMO-4"), st, prs, extra=["--slots-only"])
        self.assertIn("mark its row `waiting: slot, ci-fix builder, stale claim since <time>`", out)
        self.assertIn("restarts later as a new ci-fix builder on its open PR, not a new pair", out)
        self.assertIn("wait: DEMO-4 (", out)
        # Next run: the row says waiting and the PR is still open. It must still be queued, never lost.
        st = full_state([("DEMO-4", "br4", "waiting: slot, ci-fix builder, stale claim since 2026-12-12T12:00Z")],
                        [("DEMO-4", "ended", "unknown")], [("DEMO-4", "2026-12-12T09:00:00Z")])
        code, out, _ = self.run_ledger(self.issues("DEMO-4"), st, prs, extra=["--slots-only"])
        self.assertEqual(code, 1, out)
        self.assertIn("idle-slots: 4 of 4 slots free while 1 dispatchable tickets wait: DEMO-4", out)

    def test_parked_verifier_keeps_no_dead_builder_slot(self):
        # The builder died; its verifier is parked between rounds and still answers. The ticket is stale.
        st = full_state([("DEMO-1", "br1", "build")],
                        [("DEMO-1", "ended", "unknown"), ("DEMO-1", "running, last report 2026-12-12T11:55Z", "unknown", "verifier")],
                        [("DEMO-1", "2026-12-12T09:00:00Z")])
        code, out, _ = self.run_ledger(self.issues("DEMO-1"), st, [], extra=["--slots-only"])
        self.assertEqual(code, 1, out)
        self.assertIn("stale-claim: DEMO-1 is marked moving but holds no slot: no live thread in Workers "
                      "(every builder row ended; a parked verifier holds no slot)", out)
        self.assertIn("end its parked verifier, and fill the slot now", out)
        self.assertIn("stopped on usage or credits: tell the owner in your next batched message", out)
        self.assertNotIn("silent-claim", out)
        self.assertIn("moving 0/4", out)
        # A reproduce-only verifier (no builder row) is judged by itself: live and recent, no finding.
        st = full_state([("DEMO-1", "br1", "reproduce")],
                        [("DEMO-1", "running, last report 2026-12-12T11:55Z", "unknown", "verifier")])
        code, out, _ = self.run_ledger(self.issues("DEMO-1"), st, [], extra=["--slots-only"])
        self.assertEqual(code, 0, out)

    def test_silence_is_judged_per_builder_not_by_the_parked_verifier(self):
        # The live builder last reported at 09:00. The parked verifier's 11:55 report and an ended
        # builder row's 11:50 time are no sign of its life.
        st = full_state([("DEMO-2", "br2", "build")],
                        [("DEMO-2", "ended 2026-12-12T11:50Z", "80k"),
                         ("DEMO-2", "running, last report 2026-12-12T09:00Z", "unknown"),
                         ("DEMO-2", "running, last report 2026-12-12T11:55Z", "unknown", "verifier")])
        code, out, _ = self.run_ledger(self.issues("DEMO-2"), st, [], extra=["--slots-only"])
        self.assertEqual(code, 1, out)
        self.assertIn("silent-claim: DEMO-2 has had no sign of life for 180 min", out)
        self.assertIn("run the stall check on its builder [demo] Builder DEMO-2, silent since 2026-12-12T09:00Z: "
                      "ask it once (a parked verifier is not asked), and end it only if it stays silent", out)
        self.assertNotIn("stale-claim", out)
        self.assertIn("moving 1/4", out)

    def test_verifier_re_verifying_on_open_pr_is_live_work(self):
        # A merge-in builder pushed and ended; its verifier now re-verifies on the open PR. Not stale.
        prs = [{"number": 4, "draft": False, "created_at": "2026-12-12T08:00:00Z", "head": {"ref": "br4"}, "base": {"ref": "feat"}}]
        st = full_state([("DEMO-4", "br4", "merge-in, re-verify at def")],
                        [("DEMO-4", "ended 2026-12-12T11:40Z", "30k"),
                         ("DEMO-4", "running, last report 2026-12-12T11:50Z", "unknown", "verifier")])
        code, out, _ = self.run_ledger(self.issues("DEMO-4"), st, prs, extra=["--slots-only"])
        self.assertNotIn("stale-claim", out)
        self.assertNotIn("parked", out)
        self.assertIn("moving 1/4", out)
        # Its silence is judged: quiet since 10:00, it goes to the stall check, never the reaper.
        st = full_state([("DEMO-4", "br4", "merge-in, re-verify at def")],
                        [("DEMO-4", "ended 2026-12-12T09:40Z", "30k"),
                         ("DEMO-4", "running, last report 2026-12-12T10:00Z", "unknown", "verifier")])
        code, out, _ = self.run_ledger(self.issues("DEMO-4"), st, prs, extra=["--slots-only"])
        self.assertIn("silent-claim: DEMO-4 has had no sign of life for 120 min", out)
        self.assertIn("run the stall check on its verifier [demo] Verifier DEMO-4, silent since 2026-12-12T10:00Z: "
                      "ask it once, and end it only if it stays silent", out)
        self.assertNotIn("stale-claim", out)

    def test_dead_re_verifier_after_a_clean_merge_in_restarts_as_a_re_verify(self):
        # The merge-in builder pushed and ended with its count; the verifier then died. Only the re-verify is left.
        prs = [{"number": 4, "draft": False, "created_at": "2026-12-12T08:00:00Z", "head": {"ref": "br4"}, "base": {"ref": "feat"}}]
        # State cells as the template writes them: plain `ended`, no time. Dispatch lines pair with builder rows in order.
        st = full_state([("DEMO-4", "br4", "merge-in, re-verify at def")],
                        [("DEMO-4", "ended", "200k"), ("DEMO-4", "ended", "30k"),
                         ("DEMO-4", "ended", "unknown", "verifier")],
                        [("DEMO-4", "2026-12-12T07:00:00Z"), ("DEMO-4", "2026-12-12T11:20:00Z")])
        code, out, _ = self.run_ledger(self.issues("DEMO-4"), st, prs, extra=["--slots-only"])
        self.assertEqual(code, 1, out)
        self.assertIn("mark its row `waiting: slot, re-verify after merge-in, stale claim since <time>`", out)
        self.assertIn("restarts later as a re-verify on its open PR, not a new pair", out)
        self.assertNotIn("merge-in builder", out)
        self.assertIn("wait: DEMO-4 (", out)
        # A merge-in builder that died with no count still restarts as a builder.
        st = full_state([("DEMO-4", "br4", "merge-in, re-verify at def")],
                        [("DEMO-4", "ended 2026-12-12T11:40Z", "unknown"),
                         ("DEMO-4", "ended 2026-12-12T11:50Z", "unknown", "verifier")])
        code, out, _ = self.run_ledger(self.issues("DEMO-4"), st, prs, extra=["--slots-only"])
        self.assertIn("restarts later as a new merge-in builder on its open PR, not a new pair", out)
        # Next run: the re-verify row waits and the PR is still open. It stays queued.
        st = full_state([("DEMO-4", "br4", "waiting: slot, re-verify after merge-in, stale claim since 2026-12-12T12:00Z")],
                        [("DEMO-4", "ended", "30k"), ("DEMO-4", "ended", "unknown", "verifier")])
        code, out, _ = self.run_ledger(self.issues("DEMO-4"), st, prs, extra=["--slots-only"])
        self.assertIn("1 dispatchable tickets wait: DEMO-4", out)

    def test_first_builder_of_the_pr_is_not_the_rework_builder(self):
        # Rows stay until triage: the PR's first builder ended with a count, then its verifier. The merge-in
        # was written but its builder never ran, so a new merge-in builder starts, not a re-verify.
        prs = [{"number": 4, "draft": False, "created_at": "2026-12-12T08:00:00Z", "head": {"ref": "br4"}, "base": {"ref": "feat"}}]
        rows = [("DEMO-4", "ended 2026-12-12T09:00Z", "200k"), ("DEMO-4", "ended 2026-12-12T09:10Z", "90k", "verifier")]
        for dispatched in ([], [("DEMO-4", "2026-12-12T07:00:00Z")]):
            st = full_state([("DEMO-4", "br4", "merge-in, re-verify at def")], rows, dispatched)
            code, out, _ = self.run_ledger(self.issues("DEMO-4"), st, prs, extra=["--slots-only"])
            self.assertIn("mark its row `waiting: slot, merge-in builder, stale claim since <time>`", out)
            self.assertIn("restarts later as a new merge-in builder on its open PR", out)
            self.assertNotIn("re-verify after", out)

    def test_untimed_builder_dispatch_line_never_re_verifies(self):
        # A later rework builder's line has `At unknown`: the finished earlier rework builder is not proof the
        # latest one pushed, so a new builder starts (the safe default).
        prs = [{"number": 4, "draft": False, "created_at": "2026-12-12T08:00:00Z", "head": {"ref": "br4"}, "base": {"ref": "feat"}}]
        rows = [("DEMO-4", "ended 2026-12-12T07:30Z", "200k"), ("DEMO-4", "ended 2026-12-12T09:30Z", "40k"),
                ("DEMO-4", "ended 2026-12-12T11:00Z", "unknown"), ("DEMO-4", "ended 2026-12-12T11:50Z", "unknown", "verifier")]
        st = full_state([("DEMO-4", "br4", "merge-in, re-verify at def")], rows,
                        [("DEMO-4", "2026-12-12T07:00:00Z"), ("DEMO-4", "2026-12-12T09:00:00Z"), ("DEMO-4", "unknown")])
        code, out, _ = self.run_ledger(self.issues("DEMO-4"), st, prs, extra=["--slots-only"])
        self.assertIn("restarts later as a new merge-in builder on its open PR", out)
        self.assertNotIn("re-verify after", out)

    def test_unpaired_builder_rows_never_re_verify(self):
        # Pairing lines to rows is only sure when there is one line per builder row, oldest first, and every
        # builder row ended with a count. Rows newest first, a builder row with no line of its own, a line with no
        # row, or an untimed line: a new builder.
        prs = [{"number": 4, "draft": False, "created_at": "2026-12-12T08:00:00Z", "head": {"ref": "br4"}, "base": {"ref": "feat"}}]
        verifier = ("DEMO-4", "ended", "unknown", "verifier")
        lines = [("DEMO-4", "2026-12-12T07:00:00Z"), ("DEMO-4", "2026-12-12T11:20:00Z")]
        for rows, dispatched in (
                ([("DEMO-4", "ended", "unknown"), ("DEMO-4", "ended", "200k"), verifier], lines),      # rows newest first
                ([("DEMO-4", "ended", "200k"), ("DEMO-4", "ended", "30k"), verifier], lines[::-1]),    # lines newest first
                ([("DEMO-4", "ended", "200k"), ("DEMO-4", "ended", "30k"), ("DEMO-4", "ended", "40k"), verifier],
                 lines),                                                                               # a row with no line
                ([("DEMO-4", "ended", "200k"), verifier], lines),                                      # a line with no row
                ([("DEMO-4", "ended", "200k"), ("DEMO-4", "ended", "30k"), verifier],
                 [("DEMO-4", "unknown"), lines[1]])):                                                  # an untimed line
            st = full_state([("DEMO-4", "br4", "merge-in, re-verify at def")], rows, dispatched)
            code, out, _ = self.run_ledger(self.issues("DEMO-4"), st, prs, extra=["--slots-only"])
            self.assertIn("restarts later as a new merge-in builder on its open PR", out)
            self.assertNotIn("re-verify after", out)

    def test_untimed_live_row_beside_a_timed_one_is_named(self):
        st = full_state([("DEMO-2", "br2", "build")],
                        [("DEMO-2", "running, last report 2026-12-12T11:50Z", "unknown"), ("DEMO-2", "running", "unknown")])
        code, out, _ = self.run_ledger(self.issues("DEMO-2"), st, [], extra=["--slots-only"])
        self.assertNotIn("claim: DEMO-2", out)
        self.assertIn("stale claims: silence not checked for DEMO-2 (builder [demo] Builder DEMO-2), no time", out)

    def test_waiting_slot_row_with_open_pr_and_no_rework_is_not_queued(self):
        # A hand-off wait (`waiting: slot, since <time>, none`) on a ticket whose PR waits on CI: one ticket, one PR.
        prs = [{"number": 4, "draft": False, "created_at": "2026-12-12T08:00:00Z", "head": {"ref": "br4"}, "base": {"ref": "feat"}}]
        st = full_state([("DEMO-4", "br4", "waiting: slot, since 2026-12-12T10:00Z, none")], [("DEMO-4", "ended", "90k")])
        code, out, _ = self.run_ledger(self.issues("DEMO-4"), st, prs, extra=["--slots-only"])
        self.assertEqual(code, 0, out)
        self.assertNotIn("DEMO-4", out.replace("stale claims", ""))

    def test_no_workers_table_or_no_time_is_named(self):
        code, out, _ = self.run_ledger(self.issues("DEMO-1"), state([("DEMO-1", "build")]), [])
        self.assertIn("stale claims: not checked, no Workers table", out)
        st = full_state([("DEMO-1", "br1", "build")], [("DEMO-1", "running", "unknown")])
        code, out, _ = self.run_ledger(self.issues("DEMO-1"), st, [])
        self.assertEqual(code, 0, out)
        self.assertIn("stale claims: silence not checked for DEMO-1", out)
        code, out, _ = self.run_ledger(self.issues("DEMO-1"), st, [], cfg_text="flow:\n  stall_minutes: 0\n")
        self.assertNotIn("stale-claim", out)


if __name__ == "__main__":
    unittest.main()
