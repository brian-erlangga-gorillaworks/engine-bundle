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

    def test_accepted_free_slots_reason(self):
        issues = [issue("DEMO-2", labels=["agent-ready"])]
        code, out, _ = self.run_ledger(issues, state([], free="4, every ready ticket shares files with DEMO-1"))
        self.assertEqual(code, 0, out)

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
        code, out, _ = self.run_ledger([issue("DEMO-1")], st, prs, cfg_text="flow:\n  max_parallel_tickets: 2\n")
        self.assertNotIn("over-slots", out)
        self.assertIn("moving 2/2", out)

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
                         "| e | Builder | DEMO-3 | claude | l | ended | 900 |"]) + "\n"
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


if __name__ == "__main__":
    unittest.main()
