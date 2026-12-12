"""Tests for scripts/engine_report.py. Run: python3 -m unittest discover -s scripts/tests"""
from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.dirname(HERE)
FIXTURES = os.path.join(HERE, "fixtures", "report")
sys.path.insert(0, SCRIPTS)

import engine_config  # noqa: E402
import engine_report  # noqa: E402


def run(argv: list[str], fetch=None) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = engine_report.main(argv, fetch) if fetch else engine_report.main(argv)
    return code, out.getvalue(), err.getvalue()


def fixture_report(milestone: str | None = None) -> dict:
    return engine_report.build_report(engine_report.prs_from_dir(FIXTURES), milestone)


class ParseBlockTest(unittest.TestCase):
    def test_plain_value_with_a_colon_is_kept_whole(self) -> None:
        data, bad = engine_report.parse_block("\nticket: DEMO-1\ntriage: human: high-risk\n")
        self.assertEqual(data["triage"], "human: high-risk")
        self.assertEqual(bad, [])

    def test_inline_maps_lists_and_booleans(self) -> None:
        data, bad = engine_report.parse_block(
            "findings: { red: 2, amber: 0 }\nescaped_from: [DEMO-1, DEMO-2]\nfresh_start: true\nroot_cause: \"n/a\"\n")
        self.assertEqual(data["findings"], {"red": 2, "amber": 0})
        self.assertEqual(data["escaped_from"], ["DEMO-1", "DEMO-2"])
        self.assertIs(data["fresh_start"], True)
        self.assertEqual(data["root_cause"], "n/a")
        self.assertEqual(bad, [])

    def test_one_broken_map_loses_only_that_key(self) -> None:
        data, bad = engine_report.parse_block("ticket: DEMO-9\nfindings: { red: 1, amber\nrounds: 2\n")
        self.assertEqual(bad, ["findings"])
        self.assertEqual(data["rounds"], "2")

    def test_empty_block_is_an_error(self) -> None:
        with self.assertRaises(ValueError):
            engine_report.parse_block("\n(nothing here)\n")

    def test_trailing_comments_are_dropped(self) -> None:
        data, bad = engine_report.parse_block(
            "ticket: DEMO-2  # fix\nrounds: 3  # two reds\nroot_cause: \"see #12\"\nci_run: https://ci.example/run#L4\n")
        self.assertEqual((data["ticket"], data["rounds"], bad), ("DEMO-2", "3", []))
        self.assertEqual(data["root_cause"], "see #12")
        self.assertEqual(data["ci_run"], "https://ci.example/run#L4")

    def test_thousands_separator_in_a_map_is_unreadable_not_wrong(self) -> None:
        data, bad = engine_report.parse_block("ticket: DEMO-1\ncost: { builders: 1, tokens: 1,234,567 }\n")
        self.assertEqual(bad, ["cost"])
        self.assertNotIn("cost", data)

    def test_unknown_with_a_reason_reads_only_quoted(self) -> None:
        data, bad = engine_report.parse_block('ticket: DEMO-1\ncost: { builders: 1, tokens: "unknown: no count shown" }\n')
        self.assertEqual((data["cost"]["tokens"], bad), ("unknown: no count shown", []))
        data, bad = engine_report.parse_block("ticket: DEMO-1\ncost: { builders: 1, tokens: unknown: no count shown }\n")
        self.assertEqual(bad, ["cost"])        # PyYAML rejects it, so the fallback loader must too
        data, bad = engine_report.parse_block("ticket: DEMO-1\ncost: { at: 2026-03-02T10:00:00Z, tokens: 5 }\n")
        self.assertEqual(bad, [])              # a time's colons are not a second key

    def test_later_blocks_win_but_placeholders_never_erase(self) -> None:
        first = engine_report.parse_block(
            "ticket: DEMO-1\nmilestone: M1\ntriage: human: high-risk\ndispatched_at: 2026-03-02T10:00:00Z\n"
            "rounds: 2\ncost: { tokens: 500, builders: 1 }\n")
        copy = engine_report.parse_block(
            "ticket: DEMO-1\nmilestone: <Linear milestone name>\ntriage: <auto | human: trigger>\n"
            "dispatched_at: <ISO-8601 UTC | unknown>\nrounds: 3\ncost: { tokens: <n | unknown>, builders: 2 }\n")
        data, _ = engine_report.merge_blocks([first, copy])
        self.assertEqual(data["milestone"], "M1")
        self.assertEqual(data["triage"], "human: high-risk")
        self.assertEqual(data["dispatched_at"], "2026-03-02T10:00:00Z")
        self.assertEqual(data["rounds"], "3")
        self.assertEqual(data["cost"], {"tokens": 500, "builders": 2})

    def test_later_unreadable_value_drops_the_stale_one(self) -> None:
        first = engine_report.parse_block("ticket: DEMO-1\ncost: { tokens: 1000 }\nfindings: { red: 1 }\n")
        later = engine_report.parse_block("ticket: DEMO-1\ncost: { tokens: 2,500,000 }\nfindings: { red: 2, amber }\n")
        data, bad = engine_report.merge_blocks([first, later])
        self.assertEqual(bad, ["cost", "findings"])
        self.assertNotIn("cost", data)
        self.assertNotIn("findings", data)

    def test_report_uses_merged_blocks(self) -> None:
        pr = {"number": 1, "merged_at": "2026-03-02T12:00:00Z", "texts": [
            "<!-- engine-summary\nticket: DEMO-1\nmilestone: M1\ntriage: human: high-risk\n"
            "dispatched_at: 2026-03-02T10:00:00Z\n-->",
            "### Re-verified\n<!-- engine-summary\nticket: DEMO-1\nmilestone: <Linear milestone name>\n"
            "triage: <auto | human: trigger>\ndispatched_at: <ISO-8601 UTC | unknown>\n-->"]}
        report = engine_report.build_report([pr], "M1")
        self.assertEqual(report["run"]["human_lane_rate"], 1.0)
        self.assertEqual(report["run"]["wall_minutes"]["covered"], 1)


class SubsetLoaderParseTest(ParseBlockTest):
    """The same parse tests with the fallback loader engine_config uses when PyYAML is missing."""

    def setUp(self) -> None:
        self._loader = engine_report.load_yaml
        engine_report.load_yaml = lambda text: engine_config._SubsetLoader(text).load()

    def tearDown(self) -> None:
        engine_report.load_yaml = self._loader

    def test_fixture_totals_match(self) -> None:
        run = fixture_report()["run"]
        self.assertEqual((run["tickets"], run["reds"]["covered"], run["tokens"]["total"]), (8, 7, 691500))


class EscapedFromTest(unittest.TestCase):
    def test_only_a_list_counts(self) -> None:
        cases = {"[DEMO-2]": ["DEMO-2"], "[unknown]": ["unknown"], "[]": [], "unknown": [], "none": [],
                 '"[]"': [], "[<merged ticket id>]": [], "<merged ticket id>": [], "DEMO-2": ["DEMO-2"],
                 "DEMO-2, DEMO-3": ["DEMO-2", "DEMO-3"]}
        for raw, want in cases.items():
            data, _ = engine_report.parse_block(f"ticket: DEMO-9\nescaped_from: {raw}\n")
            self.assertEqual(engine_report._ids(data.get("escaped_from")), want, raw)


class TemplateTest(unittest.TestCase):
    """The literal block from templates/briefs/REVIEW-SUMMARY.md, left unfilled, must count nothing."""

    def template_block(self) -> str:
        with open(os.path.join(os.path.dirname(SCRIPTS), "templates", "briefs", "REVIEW-SUMMARY.md"), encoding="utf-8") as fh:
            return engine_report.blocks([fh.read()])[0]

    def test_unfilled_template_counts_nothing(self) -> None:
        pr = {"number": 1, "merged_at": "2026-03-02T12:00:00Z", "texts": [f"<!-- engine-summary{self.template_block()}-->"]}
        report = engine_report.build_report([pr])
        row, run = report["tickets"][0], report["run"]
        self.assertEqual(run["escaped_defects"], 0)
        self.assertEqual((row["milestone"], row["engine_version"]), ("unknown", "unknown"))
        self.assertEqual((run["fresh_builder_covered"], run["human_lane_covered"]), (0, 0))
        self.assertIn("escaped_from", row["missing_keys"])
        self.assertEqual(row["unreadable_fields"], [])

    def test_template_copy_never_erases_filled_values(self) -> None:
        filled = "<!-- engine-summary\nticket: DEMO-1\nescaped_from: []\nmilestone: M1\nfresh_start: true\n-->"
        pr = {"number": 1, "merged_at": None, "texts": [filled, f"<!-- engine-summary{self.template_block()}-->"]}
        row = engine_report.build_report([pr])["tickets"][0]
        self.assertEqual((row["milestone"], row["fresh_start"], row["missing_keys"].count("escaped_from")), ("M1", True, 0))


class NumbersTest(unittest.TestCase):
    def test_other_shapes_are_listed_not_dropped(self) -> None:
        pr = {"number": 1, "merged_at": "2026-03-02T12:00:00Z", "texts": [
            "<!-- engine-summary\nticket: DEMO-1\nfindings:\n  red: 2\ndispatched_at: 2026-03-02\n-->"]}
        row = engine_report.build_report([pr])["tickets"][0]
        self.assertEqual(sorted(row["unreadable_fields"]), ["dispatched_at", "findings"])

    def test_fresh_start_other_words_are_listed(self) -> None:
        pr = {"number": 1, "merged_at": None, "texts": ["<!-- engine-summary\nticket: DEMO-1\nfresh_start: yes\n-->"]}
        row = engine_report.build_report([pr])["tickets"][0]
        self.assertEqual((row["fresh_start"], row["unreadable_fields"]), (None, ["fresh_start"]))

    def test_one_fix_pr_is_one_escape_and_marks_every_ticket_named(self) -> None:
        prs = [{"number": n, "merged_at": None, "texts": [f"<!-- engine-summary\nticket: DEMO-{n}\n{extra}\n-->"]}
               for n, extra in ((2, ""), (3, ""), (9, "escaped_from: [DEMO-2, DEMO-3, unknown]"))]
        report = engine_report.build_report(prs)
        self.assertEqual((report["run"]["escaped_defects"], report["run"]["escaped_unattributed"]), (1, 1))
        rows = {r["ticket"]: r for r in report["tickets"]}
        self.assertEqual((rows["DEMO-2"]["escapes"], rows["DEMO-3"]["escapes"]), (["DEMO-9"], ["DEMO-9"]))
        self.assertEqual(report["run"]["escaped_traced_here"], 2)

    def test_a_comparison_inside_a_value_is_not_a_placeholder(self) -> None:
        pr = {"number": 1, "merged_at": None, "texts": [
            "<!-- engine-summary\nticket: DEMO-1\ntriage: human: rounds_over (6 > 4)\nmilestone: M1 <beta>\n-->"]}
        row = engine_report.build_report([pr])["tickets"][0]
        self.assertIs(row["human_lane"], True)
        self.assertNotIn("triage", row["missing_keys"])
        self.assertIn("milestone", row["missing_keys"])      # a real <...> template token still is

    def test_later_readable_value_clears_an_earlier_unreadable_one(self) -> None:
        first = engine_report.parse_block("ticket: DEMO-1\nfindings: { red: 2, amber\n")
        later = engine_report.parse_block("ticket: DEMO-1\nfindings: { red: 1 }\n")
        data, bad = engine_report.merge_blocks([first, later])
        self.assertEqual((data["findings"], bad), ({"red": 1}, []))

    def test_nested_placeholder_is_a_missing_key(self) -> None:
        pr = {"number": 1, "merged_at": None, "texts": [
            "<!-- engine-summary\nticket: DEMO-1\nfindings: { amber: 1 }\ncost: { tokens: <n | unknown> }\n-->"]}
        row = engine_report.build_report([pr])["tickets"][0]
        self.assertIn("findings.red", row["missing_keys"])
        self.assertIn("cost.tokens", row["missing_keys"])

    def test_rates_leave_out_unreadable_lanes(self) -> None:
        texts = ["triage: human: high-risk", "triage: auto", "triage: auto", "triage: unknown"]
        prs = [{"number": i, "merged_at": None, "texts": [f"<!-- engine-summary\nticket: DEMO-{i}\n{t}\n-->"]}
               for i, t in enumerate(texts)]
        run = engine_report.build_report(prs)["run"]
        self.assertEqual((run["human_lane_rate"], run["human_lane_covered"]), (0.333, 3))

    def test_present_but_unreadable_numbers_are_listed(self) -> None:
        pr = {"number": 1, "merged_at": None, "texts": [
            "<!-- engine-summary\nticket: DEMO-1\nrounds: 3 (two reds)\nowner_interventions: unknown\n"
            "dispatched_at: yesterday\ncost: { tokens: <n | unknown> }\n-->"]}
        row = engine_report.build_report([pr])["tickets"][0]
        self.assertEqual(row["unreadable_fields"], ["rounds", "dispatched_at"])

    def test_numbers_are_never_invented(self) -> None:
        for value in ("unknown", "n/a", "", None, True, "-5", "nan", "inf", -5, float("inf"), "<n | unknown>"):
            self.assertIsNone(engine_report._num(value), value)
        self.assertEqual(engine_report._num("1,500"), 1500)
        self.assertEqual(engine_report._num(2.5), 2.5)

    def test_wall_time_needs_both_ends_and_a_forward_clock(self) -> None:
        row = engine_report.ticket_row({"number": 1, "merged_at": "2026-03-02T12:00:00Z"},
                                       {"ticket": "DEMO-1", "dispatched_at": "2026-03-02T10:30:00Z"})
        self.assertEqual(row["wall_minutes"], 90)
        backwards = engine_report.ticket_row({"number": 1, "merged_at": "2026-03-02T09:00:00Z"},
                                             {"dispatched_at": "2026-03-02T10:00:00Z"})
        self.assertIsNone(backwards["wall_minutes"])
        naive = engine_report.ticket_row({"number": 1, "merged_at": "2026-03-02T12:00:00Z"},
                                         {"dispatched_at": "2026-03-02T10:00:00"})
        self.assertIsNone(naive["wall_minutes"])
        self.assertIsNone(engine_report.ticket_row({"number": 1, "merged_at": None}, {})["wall_minutes"])


class FixtureRunTest(unittest.TestCase):
    def test_run_totals(self) -> None:
        run = fixture_report()["run"]
        self.assertEqual(run["tickets"], 8)
        self.assertEqual(run["rounds"], {"mean": 2.12, "median": 1.5, "max": 6, "covered": 8})
        self.assertEqual(run["reds"]["covered"], 7)          # DEMO-9's findings map is unreadable
        self.assertEqual(run["reds"]["total"], 6)
        self.assertEqual((run["fresh_builder_rate"], run["fresh_builder_covered"]), (0.143, 7))   # DEMO-9 has no fresh_start
        self.assertEqual(run["human_lane_rate"], 0.25)       # "human: high-risk" and "human: fresh_start"
        self.assertEqual(run["escaped_defects"], 2)
        self.assertEqual(run["escaped_unattributed"], 1)
        self.assertEqual(run["tokens"], {"mean": 138300, "total": 691500, "covered": 5})
        self.assertEqual(run["wall_minutes"], {"median": 120, "covered": 5})
        self.assertEqual(run["owner_interventions"], {"total": 3, "covered": 6})

    def test_escape_is_traced_back_to_its_ticket(self) -> None:
        rows = {r["ticket"]: r for r in fixture_report()["tickets"]}
        self.assertEqual(rows["DEMO-2"]["escapes"], ["DEMO-7"])
        self.assertEqual(rows["DEMO-7"]["escaped_from"], ["DEMO-2"])
        self.assertEqual(rows["DEMO-10"]["escaped_from"], [])     # "none"

    def test_re_verified_summary_replaces_the_first(self) -> None:
        rows = {r["ticket"]: r for r in fixture_report()["tickets"]}
        self.assertEqual(rows["DEMO-4"]["rounds"], 2)

    def test_what_was_not_counted_is_listed(self) -> None:
        report = fixture_report()
        self.assertEqual(report["not_counted"]["no_summary"], [{"pr": 107, "merged_at": "2026-03-05T13:00:00Z"}])
        self.assertEqual([u["pr"] for u in report["not_counted"]["unreadable"]], [109])
        self.assertEqual(report["engine_versions"], ["unknown", "v1.5.0", "v1.6.0"])
        rows = {r["ticket"]: r for r in report["tickets"]}
        self.assertEqual(rows["DEMO-10"]["missing_keys"], ["engine_version", "dispatched_at", "trust", "owner_interventions"])
        self.assertNotIn("findings", rows["DEMO-9"]["missing_keys"])     # unreadable, listed there instead
        self.assertEqual(rows["DEMO-8"]["unknown_fields"], ["dispatched_at", "cost.tokens"])
        self.assertEqual(rows["DEMO-1"]["missing_keys"], [])

    def test_milestone_filter_lists_tickets_with_no_milestone(self) -> None:
        prs = [{"number": n, "merged_at": "2026-03-02T12:00:00Z", "texts": [f"<!-- engine-summary\nticket: DEMO-{n}\n{m}rounds: 6\n-->"]}
               for n, m in ((1, "milestone: M3 Sync\n"), (2, ""), (3, "milestone: unknown\n"), (4, "milestone: M1\n"))]
        report = engine_report.build_report(prs, "M3 Sync")
        self.assertEqual(report["run"]["tickets"], 1)
        self.assertEqual([u["ticket"] for u in report["not_counted"]["no_milestone"]], ["DEMO-2", "DEMO-3"])
        out = engine_report.render(report)
        self.assertIn("## Not in this milestone's figures (no milestone named)", out)
        self.assertIn("- DEMO-2 (PR 2, merged 2026-03-02T12:00:00Z)", out)
        self.assertEqual(engine_report.build_report(prs)["not_counted"]["no_milestone"], [])

    def test_open_to_merge_time_from_github_split_by_lane(self) -> None:
        run = fixture_report()["run"]
        self.assertEqual(run["pr_open_minutes"], {"median": 60, "covered": 3, "auto_median": 30, "human_median": 90})

    def test_figures_by_engine_version_and_trust(self) -> None:
        report = fixture_report()
        self.assertEqual(set(report["by_engine_version"]), {"unknown", "v1.5.0", "v1.6.0"})
        self.assertEqual(report["by_engine_version"]["v1.5.0"]["rounds"]["mean"], 2)
        self.assertEqual(list(report["by_trust"]), ["new", "unknown"])

    def test_by_trust_table_renders_two_levels_apart(self) -> None:
        prs = [{"number": n, "merged_at": None, "texts": [
            f"<!-- engine-summary\nticket: DEMO-{n}\ntrust: {trust}\nrounds: {rounds}\ntriage: {lane}\n-->"]}
            for n, trust, rounds, lane in ((1, "new", 3, "human: trust new"), (2, "new", 1, "auto"), (3, "proven", 1, "auto"))]
        report = engine_report.build_report(prs)
        self.assertEqual(report["by_trust"]["new"]["human_lane_rate"], 0.5)
        self.assertEqual(report["by_trust"]["proven"]["human_lane_rate"], 0.0)
        out = engine_report.render(report)
        self.assertIn("## By trust level", out)
        self.assertIn("| new | 2 | 2 | – | – | 50% | 0 |", out)
        self.assertIn("| proven | 1 | 1 | – | – | 0% | 0 |", out)

    def test_milestone_filter_keeps_escapes_found_later(self) -> None:
        report = fixture_report("M1 Notes list")
        self.assertEqual(report["run"]["tickets"], 3)
        self.assertEqual(report["run"]["escaped_defects"], 0)       # the fix merged in M2
        self.assertEqual(report["run"]["escaped_traced_here"], 1)   # but it slipped past DEMO-2
        self.assertEqual(list(report["milestones"]), ["M1 Notes list"])

    def test_per_milestone_rows(self) -> None:
        m2 = fixture_report()["milestones"]["M2 Search"]
        self.assertEqual((m2["tickets"], m2["escaped_defects"], m2["escaped_traced_here"]), (5, 2, 0))


class CostPerPrTest(unittest.TestCase):
    """Tokens and wall time for every merged PR, summary or not (synthetic PRs)."""

    def pr(self, n: int, opened: str, merged: str, ready: str | None = None, summary: str | None = None) -> dict:
        return {"number": n, "created_at": f"2026-03-02T{opened}:00Z", "merged_at": f"2026-03-02T{merged}:00Z",
                "events": [{"event": "ready_for_review", "created_at": f"2026-03-02T{ready}:00Z"}] if ready else [],
                "texts": [f"<!-- engine-summary\nticket: DEMO-{n}\n{summary}-->" if summary is not None else "no summary"]}

    def test_phases_and_wall_time(self) -> None:
        row = engine_report.cost_row(self.pr(1, "10:00", "13:00", "11:30"),
                                     {"dispatched_at": "2026-03-02T09:00:00Z", "cost": {"tokens": 900}})
        self.assertEqual(row["wall_minutes"], 240)
        self.assertEqual(row["phases"], {"before_pr": 60, "draft": 90, "ready_to_merge": 90})
        self.assertEqual(row["tokens"], 900)
        late = engine_report.cost_row(self.pr(2, "10:00", "11:00"), {"dispatched_at": "2026-03-02T10:30:00Z"})
        self.assertEqual((late["wall_minutes"], late["phases"]), (60, {"ready_to_merge": 60}))   # dispatched after the PR: from open
        naive = engine_report.cost_row(self.pr(3, "10:00", "11:00"), {"dispatched_at": "2026-03-02T08:00:00"})
        self.assertEqual(naive["wall_minutes"], 60)              # no time zone: never a guess, PR open instead
        self.assertEqual(engine_report.cost_row(self.pr(4, "10:00", "11:00"), {"cost": {"tokens": "unknown"}})["tokens"], "unknown")
        for value, tokens in (("unknown: no count shown", "unknown"), ("unknown:", None), ("unknownish", None),
                              ("unknown: <reason>", None)):
            self.assertEqual(engine_report.cost_row(self.pr(4, "10:00", "11:00"), {"cost": {"tokens": value}})["tokens"], tokens, value)
        # a bare `unknown` (an older engine version's) counts as unknown here; only the reason form merges
        for value, any_form, stated in (("unknown", True, False), ("Unknown", True, False), ("unknown: no count", True, True),
                                        ("unknown:", False, False), ("<n filled by the coordinator>", False, False)):
            self.assertEqual((engine_report.tokens_unknown(value), engine_report.tokens_unknown(value, reason=True)),
                             (any_form, stated), value)
        self.assertIsNone(engine_report.cost_row({"number": 5, "merged_at": None}, {})["wall_minutes"])

    def test_draft_intervals_are_summed(self) -> None:
        def draft(*events: tuple[str, str]) -> int:
            return engine_report.draft_minutes(engine_report._time("2026-03-02T10:00:00Z"), engine_report._time("2026-03-02T14:00:00Z"),
                                               [{"event": k, "created_at": f"2026-03-02T{t}:00Z"} for k, t in events])
        self.assertEqual(draft(), 0)
        self.assertEqual(draft(("ready_for_review", "10:30")), 30)                        # opened as draft
        self.assertEqual(draft(("convert_to_draft", "11:00"), ("ready_for_review", "11:20")), 20)   # opened ready
        self.assertEqual(draft(("ready_for_review", "10:30"), ("convert_to_draft", "11:00"),
                               ("ready_for_review", "12:00")), 90)
        self.assertEqual(draft(("convert_to_draft", "11:00"), ("closed", "11:10"), ("reopened", "12:10"),
                               ("ready_for_review", "12:30")), 30)                         # closed time is not draft time
        self.assertEqual(draft(("closed", "10:10"), ("reopened", "10:40"), ("ready_for_review", "11:00")), 30)
        self.assertEqual(draft(("convert_to_draft", "13:30")), 30)                        # still draft at the merge
        row = engine_report.cost_row({"number": 6, "created_at": "2026-03-02T10:00:00Z", "merged_at": "2026-03-02T12:00:00Z",
                                      "events": [{"event": "convert_to_draft", "created_at": "2026-03-02T11:00:00Z"},
                                                 {"event": "ready_for_review", "created_at": "2026-03-02T11:45:00Z"}]}, {})
        self.assertEqual(row["phases"], {"draft": 45, "ready_to_merge": 75})
        closed = engine_report.cost_row({"number": 7, "created_at": "2026-03-02T10:00:00Z", "merged_at": "2026-03-02T14:00:00Z",
                                         "events": [{"event": "closed", "created_at": "2026-03-02T11:00:00Z"},
                                                    {"event": "reopened", "created_at": "2026-03-02T13:00:00Z"}]}, {})
        self.assertEqual((closed["wall_minutes"], closed["phases"]), (240, {"ready_to_merge": 120, "closed": 120}))
        both = engine_report.cost_row({"number": 8, "created_at": "2026-03-02T10:00:00Z", "merged_at": "2026-03-02T14:00:00Z",
                                       "events": [{"event": "convert_to_draft", "created_at": "2026-03-02T10:30:00Z"},
                                                  {"event": "closed", "created_at": "2026-03-02T11:00:00Z"},
                                                  {"event": "reopened", "created_at": "2026-03-02T12:00:00Z"},
                                                  {"event": "ready_for_review", "created_at": "2026-03-02T12:15:00Z"}]}, {})
        self.assertEqual(both["phases"], {"draft": 45, "closed": 60, "ready_to_merge": 135})
        self.assertIn("| 7 | – | – | 240 | – | – | 120 | 120 |", engine_report.render(engine_report.build_report(
            [{"number": 7, "created_at": "2026-03-02T10:00:00Z", "merged_at": "2026-03-02T14:00:00Z", "texts": [],
              "events": [{"event": "closed", "created_at": "2026-03-02T11:00:00Z"},
                         {"event": "reopened", "created_at": "2026-03-02T13:00:00Z"}]}])))

    def test_unknown_with_a_reason_counts_as_unknown(self) -> None:
        report = engine_report.build_report([self.pr(1, "10:00", "11:00", summary='cost: { tokens: "unknown: verifier saw no count" }\n')])
        self.assertEqual((report["cost"]["tokens_unknown"], report["cost"]["tokens_covered"]), (1, 0))
        self.assertEqual((report["tickets"][0]["unknown_fields"], report["tickets"][0]["unreadable_fields"]), (["cost.tokens"], []))

    def test_coverage_median_p90_and_slowest(self) -> None:
        prs = [self.pr(n, "10:00", f"{10 + n:02d}:00", summary=f"cost: {{ tokens: {n * 1000} }}\n") for n in range(1, 10)]
        prs.append(self.pr(10, "10:00", "20:00", "19:00"))                          # no summary: still timed
        prs.append(self.pr(11, "10:00", "10:30", summary="cost: { tokens: unknown }\n"))
        cost = engine_report.build_report(prs)["cost"]
        self.assertEqual((cost["prs"], cost["tokens_covered"], cost["tokens_unknown"], cost["wall_covered"]), (11, 9, 1, 11))
        self.assertEqual(cost["tokens"], {"median": 5000, "p90": 9000})
        self.assertEqual(cost["wall_minutes"], {"median": 300, "p90": 540})
        self.assertEqual([s["pr"] for s in cost["slowest"]], [10, 9, 8, 7, 6])
        self.assertEqual((cost["slowest"][0]["phase"], cost["slowest"][0]["phase_minutes"]), ("draft", 540))
        self.assertTrue(cost["below_90"])
        self.assertEqual(cost["line"], "Cost coverage: tokens on 9 of 11 merged PRs (1 unknown), wall time on 11 of 11, below 90%")
        out = engine_report.render(engine_report.build_report(prs))
        self.assertIn(cost["line"], out.splitlines()[:5])
        self.assertIn("| Tokens | 5000 | 9000 |", out)
        self.assertIn("PR 10 (–) 600 min, most in draft (540)", out)
        self.assertIn("| 11 | DEMO-11 | unknown | 30 | – | – | 30 |", out)

    def test_full_coverage_has_no_note_and_milestone_filters(self) -> None:
        prs = [self.pr(n, "10:00", "11:00", summary=f"milestone: M{n % 2}\ncost: {{ tokens: 10 }}\n") for n in range(1, 11)]
        cost = engine_report.build_report(prs)["cost"]
        self.assertFalse(cost["below_90"])
        self.assertNotIn("below 90%", cost["line"])
        self.assertEqual(engine_report.build_report(prs, "M1")["cost"]["prs"], 5)
        cost = engine_report.build_report(prs + [self.pr(99, "10:00", "11:00")], "M1")["cost"]   # no summary: kept
        self.assertEqual((cost["prs"], cost["no_milestone"], cost["tokens_covered"], cost["below_90"]), (6, 1, 5, True))
        self.assertEqual(cost["line"], "Cost coverage: tokens on 5 of 6 merged PRs (0 unknown), "
                                       "wall time on 6 of 6, 1 of them with no milestone, below 90%")
        self.assertEqual(engine_report.build_report(prs + [self.pr(99, "10:00", "11:00")])["cost"]["no_milestone"], 0)
        self.assertEqual(engine_report.build_report([])["cost"]["line"],
                         "Cost coverage: tokens on 0 of 0 merged PRs (0 unknown), wall time on 0 of 0")


class CliTest(unittest.TestCase):
    def test_table_output(self) -> None:
        code, out, _ = run(["--from-dir", FIXTURES])
        self.assertEqual(code, 0)
        self.assertIn("| Merged tickets with a summary | 8 |", out)
        self.assertIn("| Escaped defects | 2 (1 not traced to a ticket) |", out)
        self.assertIn("| Tokens per ticket | 138300 (5 of 8) |", out)
        self.assertIn("| DEMO-2 | 102 | 3 | 2 | no | human | DEMO-7 |", out)
        self.assertIn("- PR 107 (merged 2026-03-05T13:00:00Z): no engine summary", out)
        self.assertIn("## Missing keys", out)
        self.assertIn("- DEMO-8 (PR 106): dispatched_at, cost.tokens", out)
        # the By-milestone rows, column by column
        self.assertIn("| M1 Notes list | 3 | 3.33 | 1.67 | 33% | 67% | 0 | 1 | 3 |", out)
        self.assertIn("| M2 Search | 5 | 1.4 | 0.25 | 0% | 0% | 2 | 0 | 0 (3 of 5) |", out)
        self.assertIn("| PR open to merge, minutes (median: all, auto lane, human lane) | 60, 30, 90 (3 of 8) |", out)
        self.assertIn("## By engine version", out)
        self.assertIn("- DEMO-9 (PR 108): findings", out)

    def test_json_output_parses(self) -> None:
        code, out, _ = run(["--from-dir", FIXTURES, "--json"])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["run"]["tickets"], 8)

    def test_empty_folder_prints_an_empty_report(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            code, out, _ = run(["--from-dir", tmp])
        self.assertEqual(code, 0)
        self.assertIn("| Merged tickets with a summary | 0 |", out)

    def test_bad_input_exits_2(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(run(["--from-dir", os.path.join(tmp, "missing")])[0], 2)
            with open(os.path.join(tmp, "pr.json"), "w", encoding="utf-8") as fh:
                fh.write("{not json")
            code, _, err = run(["--from-dir", tmp])
            self.assertEqual(code, 2)
            self.assertIn("pr.json", err)
        with self.assertRaises(SystemExit):
            run(["not-a-repo", "feature"])
        with self.assertRaises(SystemExit):
            run(["owner/repo", "feature", "--from-dir", FIXTURES])

    def test_wrapper_script_runs(self) -> None:
        res = subprocess.run([os.path.join(SCRIPTS, "engine-report.sh"), "--from-dir", FIXTURES, "--json"],
                             capture_output=True, text=True, check=False)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(json.loads(res.stdout)["run"]["tickets"], 8)


class GitHubTest(unittest.TestCase):
    """The gh path, with a fake fetch: only merged PRs into the branch, and only trusted comments."""

    def fake(self, calls: list[str]):
        summary = "<!-- engine-summary\nticket: DEMO-1\nrounds: 2\nfindings: { red: 1 }\ntriage: auto\n-->"
        forged = "<!-- engine-summary\nticket: DEMO-1\nrounds: 0\n-->"

        def fetch(path: str):
            calls.append(path)
            if path.startswith("repos/o/r/pulls?"):
                if "page=1" not in path:
                    return []
                return [
                    {"number": 1, "created_at": "2026-03-02T11:15:00Z", "merged_at": "2026-03-02T12:00:00Z",
                     "user": {"login": "bot"}, "body": "x"},
                    {"number": 2, "merged_at": None, "user": {"login": "bot"}, "body": summary},
                ]
            if path.startswith("repos/o/r/issues/1/comments"):
                return [{"user": {"login": "bot"}, "body": summary},
                        {"user": {"login": "stranger"}, "body": forged}]
            if path.startswith("repos/o/r/issues/1/events"):
                return [{"event": "ready_for_review", "created_at": "2026-03-02T11:20:00Z"},
                        {"event": "convert_to_draft", "created_at": "2026-03-02T11:25:00Z"},
                        {"event": "ready_for_review", "created_at": "2026-03-02T11:40:00Z"}]
            raise AssertionError(path)
        return fetch

    def test_reads_merged_prs_and_ignores_outside_comments(self) -> None:
        calls: list[str] = []
        code, out, _ = run(["o/r", "feature/new-thing", "--json"], self.fake(calls))
        self.assertEqual(code, 0)
        report = json.loads(out)
        self.assertEqual(report["run"]["tickets"], 1)
        self.assertEqual(report["tickets"][0]["rounds"], 2)
        self.assertEqual(report["tickets"][0]["pr_open_minutes"], 45)     # from GitHub's own times
        self.assertEqual(report["run"]["pr_open_minutes"]["auto_median"], 45)
        self.assertIn("base=feature%2Fnew-thing", calls[0])
        self.assertFalse(any("issues/2/" in c for c in calls))   # the unmerged PR is skipped
        cost = report["cost"]["per_pr"][0]       # no summary needed: GitHub's times and the last ready event
        self.assertEqual((cost["wall_minutes"], cost["phases"]), (45, {"draft": 20, "ready_to_merge": 25}))

    def test_trusted_login_may_carry_the_summary(self) -> None:
        calls: list[str] = []
        code, out, _ = run(["o/r", "feature", "--json", "--trust", "stranger"], self.fake(calls))
        self.assertEqual(json.loads(out)["tickets"][0]["rounds"], 0)

    def test_pages_past_the_first_hundred(self) -> None:
        summary = "<!-- engine-summary\nticket: DEMO-{n}\nrounds: 1\n-->"
        calls: list[str] = []

        def fetch(path: str):
            calls.append(path)
            if path.startswith("repos/o/r/pulls?"):
                page = int(path.rsplit("page=", 1)[1])
                start = {1: 1, 2: 101}.get(page)
                if start is None:
                    return []
                count = 100 if page == 1 else 5
                return [{"number": n, "merged_at": "2026-03-02T12:00:00Z", "user": {"login": "bot"},
                         "body": summary.format(n=n)} for n in range(start, start + count)]
            return []
        code, out, _ = run(["o/r", "feature", "--json"], fetch)
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["run"]["tickets"], 105)
        self.assertEqual(sum(1 for c in calls if c.startswith("repos/o/r/pulls?")), 2)

    def test_non_json_answer_is_an_api_error(self) -> None:
        fake = subprocess.CompletedProcess([], 0, stdout="<html>proxy page</html>", stderr="")
        original = engine_report.subprocess.run
        engine_report.subprocess.run = lambda *a, **k: fake
        try:
            with self.assertRaises(RuntimeError):
                engine_report.gh_fetch("repos/o/r/pulls")
        finally:
            engine_report.subprocess.run = original

    def test_api_failure_exits_2(self) -> None:
        def broken(path: str):
            raise RuntimeError("gh api: HTTP 404")
        code, _, err = run(["o/r", "feature"], broken)
        self.assertEqual(code, 2)
        self.assertIn("404", err)


if __name__ == "__main__":
    unittest.main()
