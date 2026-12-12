"""Tests for scripts/engine_ready_check.py. Run: python3 -m unittest discover -s scripts/tests"""
from __future__ import annotations

import io
import json
import re
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import engine_ready_check as rc  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

TOP = """## Goal
A team lead can export the week's approved timesheets as a CSV file for the accounting import.

## Acceptance criteria
- [ ] Export downloads one CSV row per approved timesheet in the selected week.
- [ ] A user without the approve permission does not see the Export button.

## Done check
`npm test -- export` passes and the harness drive downloads the file.

## Out of scope
- none
"""

LOOP = """
## Questions
none

## Loop
Type: {kind}
Repo: demo/notes, base feature/export
Scope fence: `src/export/`
Verify: V1
Design: none, one module
Hard stops: none
"""

UI = """
## Prototype vs actual
Prototype: https://example.test/proto/export.html, version 3
Source: PO
| Screen and state | Prototype | Actual |
|---|---|---|
| Export, default, 1440 | ![export default](https://example.test/u/1.png) | (builder adds) |
Spec JSON: https://example.test/u/export.json
E2E workflow:
1. Open the week view.
2. Press Export and get the file.
Acceptance states: default, empty, error
"""

BUG = """
## Reproduction
Steps:
1. Open the week view with an overtime timesheet.
2. Press Export.
Expected: the overtime row is in the file.
Actual: the overtime row is missing.
Reproduced: twice at 3f9c2ab by the verifier thread, verify block https://example.test/v/1
Failing test: export.overtime.test.ts
Evals: n/a: not AI output
"""


def issue(kind: str = "feature", body: str = "", labels: list | None = None, **extra) -> dict:
    data = {
        "identifier": "DEMO-7",
        "description": TOP + body + LOOP.format(kind=kind),
        "labels": [{"name": n} for n in (labels if labels is not None else ([kind] if kind in ("ui", "bug") else []))],
        "priority": {"value": 2, "name": "High"},
        "projectMilestone": {"name": "M1: export"},
    }
    data.update(extra)
    return data


def run(data, *extra: str, suffix: str = ".json") -> tuple[int, str]:
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "issue" + suffix)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(json.dumps(data) if suffix == ".json" else data)
        empty = os.path.join(tmp, "empty.yaml")
        with open(empty, "w", encoding="utf-8") as fh:
            fh.write("# team config with nothing set: engine defaults\n")
        args = [path, "--config", empty, *extra]
        cfg_items = [a for a in extra if a.startswith("cfg=")]
        if cfg_items:
            cfg = os.path.join(tmp, "config.yaml")
            with open(cfg, "w", encoding="utf-8") as fh:
                fh.write(cfg_items[0][4:])
            args = [path, "--config", cfg, *[a for a in extra if not a.startswith("cfg=")]]
        out = io.StringIO()
        with redirect_stdout(out):
            code = rc.main(args)
    return code, out.getvalue()


def parts(out: str) -> set[str]:
    return {line.split()[1] for line in out.splitlines() if line.startswith("missing ")}


class ReadyCheckTest(unittest.TestCase):
    def test_complete_feature_is_ready(self) -> None:
        code, out = run(issue())
        self.assertEqual(code, 0, out)
        self.assertEqual(out.strip(), "engine-ready-check: DEMO-7 agent-ready")

    def test_complete_ui_and_bug_are_ready(self) -> None:
        self.assertEqual(run(issue("ui", UI))[0], 0)
        self.assertEqual(run(issue("bug", BUG))[0], 0)

    def test_template_itself_is_blocked_on_every_part(self) -> None:
        with open(os.path.join(ROOT, "templates", "linear", "ISSUE.md"), encoding="utf-8") as fh:
            text = fh.read()
        blocks = text.split("```markdown")[1:]
        body = "".join(b.split("```")[0] for b in blocks)
        code, out = run(body, "--labels", "ui,bug", suffix=".md")
        self.assertEqual(code, 1)
        found = parts(out)
        for part in ("goal", "acceptance", "done-check", "loop-type", "loop-repo", "priority", "milestone",
                     "prototype", "screenshot", "spec-json", "e2e-workflow", "repro-steps", "expected",
                     "actual", "reproduced", "failing-test", "evals"):
            self.assertIn(part, found, out)

    def test_missing_goal_and_criteria_go_to_the_po(self) -> None:
        data = issue()
        data["description"] = data["description"].replace(
            "## Goal\nA team lead can export the week's approved timesheets as a CSV file for the accounting import.\n", "## Goal\n<goal>\n")
        data["description"] = data["description"].replace("- [ ] Export", "Export").replace("- [ ] A user", "A user")
        code, out = run(data)
        self.assertEqual(code, 1)
        self.assertIn("missing goal (po):", out)
        self.assertIn("missing acceptance (po):", out)
        self.assertTrue(out.strip().endswith("agent-blocked, 2 missing"), out)

    def test_hard_stop_blocks_for_a_person(self) -> None:
        data = issue()
        data["description"] = data["description"].replace("Hard stops: none", "Hard stops: 1 needs a service account")
        code, out = run(data)
        self.assertEqual(code, 1)
        self.assertIn("missing hard-stop (owner):", out)

    def test_ui_without_po_material(self) -> None:
        code, out = run(issue("ui"))
        self.assertEqual(code, 1)
        self.assertTrue({"prototype", "screenshot", "spec-json", "e2e-workflow"} <= parts(out), out)
        self.assertNotIn("missing goal", out)

    def test_ui_prototype_needs_a_version_and_screenshot_a_link(self) -> None:
        body = UI.replace(", version 3", "").replace("![export default](https://example.test/u/1.png)", "see Figma")
        code, out = run(issue("ui", body))
        self.assertEqual(parts(out), {"prototype", "screenshot"}, out)

    def test_spec_json_may_be_a_fenced_block(self) -> None:
        body = UI.replace("Spec JSON: https://example.test/u/export.json",
                          'Spec JSON: below\n```json\n{"fields": ["week"]}\n```')
        self.assertEqual(run(issue("ui", body))[0], 0)

    def test_bug_needs_a_verified_reproduction(self) -> None:
        body = BUG.replace("twice at 3f9c2ab", "once").replace("Evals: n/a: not AI output", "Evals:")
        code, out = run(issue("bug", body))
        self.assertEqual(parts(out), {"reproduced", "evals"}, out)
        self.assertIn("missing reproduced (engine):", out)

    def test_label_and_type_must_agree(self) -> None:
        code, out = run(issue("feature", labels=["ui"]))
        self.assertIn("type-label", parts(out))
        code, out = run(issue("bug", BUG, labels=[]))
        self.assertIn("type-label", parts(out))

    def test_ui_label_alone_still_requires_po_material(self) -> None:
        code, out = run(issue("chore", labels=["ui"]))
        self.assertIn("prototype", parts(out))

    def test_unknown_type(self) -> None:
        code, out = run(issue("spike"))
        self.assertIn("loop-type", parts(out))

    def test_priority_and_milestone(self) -> None:
        code, out = run(issue(priority=0, projectMilestone=None))
        self.assertEqual(parts(out), {"priority", "milestone"}, out)
        code, out = run(issue(priority="No priority"))
        self.assertEqual(parts(out), {"priority"})
        code, out = run(issue(priority="Urgent"))
        self.assertEqual(code, 0)

    def test_intake_issue_needs_no_milestone(self) -> None:
        data = issue(projectMilestone=None)
        data["description"] += "\nIntake: draft PR into develop\n"
        self.assertEqual(run(data)[0], 0)

    def test_feature_root_issue(self) -> None:
        root = """## Goal
Team leads can export approved timesheets for the accounting import.

## Acceptance criteria
- [ ] A team lead exports a week and the accounting import accepts the file.

## Spec
https://example.test/docs/export-spec

## Loop
Type: root
Repo: demo/notes, base main
Hard stops: none
"""
        code, out = run({"identifier": "DEMO-1", "description": root, "labels": [], "priority": 2})
        self.assertEqual(code, 0, out)
        code, out = run({"identifier": "DEMO-1", "description": root.replace("https://example.test/docs/export-spec", "<spec>"),
                         "labels": [], "priority": 0})
        self.assertEqual(parts(out), {"spec", "priority"}, out)

    def test_checkpoint_is_exempt(self) -> None:
        code, out = run({"identifier": "DEMO-9", "description": "", "labels": ["checkpoint"]})
        self.assertEqual(code, 0)
        self.assertEqual(out.strip(), "engine-ready-check: DEMO-9 exempt: checkpoint")

    def test_missing_loop_section(self) -> None:
        data = issue()
        data["description"] = data["description"].split("## Loop")[0]
        code, out = run(data)
        self.assertIn("loop", parts(out))

    def test_headings_inside_code_fences_are_not_sections(self) -> None:
        data = issue()
        data["description"] = data["description"].replace("## Done check", "```\n## Done check\n```\n## Done check")
        self.assertEqual(run(data)[0], 0)

    def test_json_output_and_label_names_from_config(self) -> None:
        cfg = "issues:\n  labels:\n    ready: ready-for-agent\n    blocked: blocked-for-agent\n"
        code, out = run(issue("ui"), "--json", "cfg=" + cfg)
        data = json.loads(out)
        self.assertEqual(data["verdict"], "agent-blocked")
        self.assertEqual(data["labels"], {"add": ["blocked-for-agent"], "remove": ["ready-for-agent"]})
        self.assertTrue(all(m["who"] == "po" for m in data["missing"]))

    def test_comment_tags_the_po_and_groups_by_who(self) -> None:
        cfg = "issues:\n  po: [Dana]\n"
        data = issue("bug", BUG.replace("twice at 3f9c2ab", "once"))
        data["description"] = data["description"].replace("## Goal\nA team", "## Goal\n<who>\n\nA team")
        code, out = run(data, "--comment", "cfg=" + cfg)
        self.assertEqual(code, 1)
        self.assertIn("**Needs from the PO** (@Dana)", out)
        self.assertIn("**The engine is adding**", out)
        self.assertIn("- reproduced:", out)

    def test_comment_needs_someone_to_tag(self) -> None:
        self.assertEqual(run(issue("ui"), "--comment")[0], 2)
        code, out = run(issue("ui"), "--comment", "--lead", "lead-handle")
        self.assertEqual(code, 1)
        self.assertIn("**Needs from the PO** (@lead-handle)", out)
        data = issue("bug", BUG.replace("twice at 3f9c2ab", "once"))
        code, out = run(data, "--comment")           # only engine parts: nobody to tag is fine
        self.assertEqual(code, 1, out)

    def test_markdown_input_with_flags(self) -> None:
        text = TOP + LOOP.format(kind="feature")
        code, out = run(text, "--priority", "3", "--milestone", "M1", suffix=".md")
        self.assertEqual(code, 0, out)
        self.assertIn("engine-ready-check: issue agent-ready", out)

    def test_design_source_off_and_designer(self) -> None:
        code, out = run(issue("ui"), "cfg=design:\n  source: \"off\"\n")
        self.assertEqual(code, 0, out)
        code, out = run(issue("ui"), "--json", "cfg=design:\n  source: designer\n")
        data = json.loads(out)
        self.assertEqual({m["part"] for m in data["missing"]}, {"prototype", "screenshot", "spec-json", "e2e-workflow"})
        self.assertTrue(all(m["who"] == "engine" and "designer draws" in m["fix"] for m in data["missing"]))
        code, out = run(issue("ui"), "--comment", "cfg=design:\n  source: designer\n")
        self.assertNotIn("Needs from the PO", out)

    def test_old_mockups_false_means_no_ui_material(self) -> None:
        self.assertEqual(run(issue("ui"), "cfg=design:\n  mockups: false\n")[0], 0)

    def test_missing_ui_section_lists_each_part_once(self) -> None:
        code, out = run(issue("ui"))
        rows = [l.split()[1] for l in out.splitlines() if l.startswith("missing ")]
        self.assertEqual(sorted(rows), ["e2e-workflow", "prototype", "screenshot", "spec-json"], out)

    def test_angle_brackets_that_are_content_not_placeholders(self) -> None:
        data = issue()
        data["description"] = data["description"].replace(
            "- [ ] A user without", "- [ ] `GET /api/export/<id>` returns 403 and GET /api/export/<id>/rows too.\n"
            "- [ ] It handles < 50 rows and > 0 rows.\n- [ ] A user without").replace(
            "for the accounting import.", "for the accounting import as a List<Timesheet>, or `Map<string, int>`.")
        code, out = run(data)
        self.assertEqual(code, 0, out)

    def test_placeholder_left_in_a_section_says_so(self) -> None:
        data = issue()
        data["description"] = data["description"].replace("`npm test -- export` passes", "<the command>")
        code, out = run(data)
        self.assertIn("missing done-check (engine): ## Done check is empty or still holds a template placeholder", out)

    def test_bold_keys_and_hard_breaks(self) -> None:
        data = issue("ui", UI)
        d = data["description"]
        d = d.replace("Type: ui", "**Type:** ui\\").replace("Hard stops: none", "**Hard stops:** none")
        d = d.replace("Prototype: https", "**Prototype:** https").replace("Spec JSON:", "__Spec JSON__:")
        data["description"] = d.replace("\n", "\r\n")
        code, out = run(data)
        self.assertEqual(code, 0, out)

    def test_hard_stop_wordings_that_mean_none(self) -> None:
        for wording in ("no", "None.", "all six no", "all no", "none (all six checked)", "**none**"):
            data = issue()
            data["description"] = data["description"].replace("Hard stops: none", f"Hard stops: {wording}")
            self.assertEqual(run(data)[0], 0, wording)

    def test_intake_shapes(self) -> None:
        for line in ("Intake: draft PR into develop", "**Intake:** draft PR into develop",
                     "Folded 2026-12-11: milestone none: intake, ready check agent-ready, no stacked lines"):
            data = issue("bug", BUG, projectMilestone=None)
            data["description"] += "\n" + line + "\n"
            self.assertEqual(run(data)[0], 0, line)

    def test_ui_and_bug_label_renames(self) -> None:
        cfg = "cfg=issues:\n  labels:\n    ui: screen\n    bug: defect\n"
        self.assertEqual(run(issue("ui", UI, labels=["screen"]), cfg)[0], 0)
        self.assertEqual(run(issue("bug", BUG, labels=["defect"]), cfg)[0], 0)
        code, out = run(issue("bug", BUG, labels=["bug"]), cfg)
        self.assertIn("type-label", parts(out))

    def test_odd_json_shapes_are_bad_input_not_blocked(self) -> None:
        self.assertEqual(run(issue(labels=None) | {"labels": 5})[0], 2)
        self.assertEqual(run(issue() | {"labels": {"nodes": [{"name": "x"}]}, "priority": "2"})[0], 0)

    def test_hard_stop_named_after_a_no_still_blocks(self) -> None:
        for wording in ("no, except 2 (changes the CI workflow)", "all no except 4", "none of 1-5; 6 yes",
                        "all no but 6", "yes: 1"):
            data = issue()
            data["description"] = data["description"].replace("Hard stops: none", f"Hard stops: {wording}")
            code, out = run(data)
            self.assertIn("hard-stop", parts(out), wording)

    def test_hard_stops_as_a_list(self) -> None:
        six = "Hard stops:\n" + "".join(f"{n}. no\n" for n in range(1, 7))
        data = issue()
        data["description"] = data["description"].replace("Hard stops: none\n", six)
        self.assertEqual(run(data)[0], 0)
        data["description"] = data["description"].replace("4. no", "4. yes, needs the billing repo")
        self.assertIn("hard-stop", parts(run(data)[1]))

    def test_blank_line_between_a_key_and_its_list(self) -> None:
        body = BUG.replace("Steps:\n1.", "Steps:\n\n1.").replace("Press Export.\n", "Press Export.\n\n")
        self.assertEqual(run(issue("bug", body))[0], 0)
        body = UI.replace("E2E workflow:\n1.", "E2E workflow:\n\n1.").replace("week view.\n2.", "week view.\n\n2.")
        self.assertEqual(run(issue("ui", body))[0], 0)
        whole = issue("bug", BUG)
        whole["description"] = whole["description"].replace("\n", "\n\n")
        self.assertEqual(run(whole)[0], 0)

    def test_bare_off_is_off_and_unknown_source_is_bad_input(self) -> None:
        self.assertEqual(run(issue("ui"), "cfg=design:\n  source: off\n")[0], 0)
        self.assertEqual(run(issue("ui"), "cfg=design:\n  source: figma\n")[0], 2)

    def test_reproduced_needs_twice_at_a_commit(self) -> None:
        for line in ("Reproduced: twice, verify block https://example.test/actions/runs/12345678901",
                     "Reproduced: not yet, tried twice at 3f9c2ab"):
            body = BUG.replace("Reproduced: twice at 3f9c2ab by the verifier thread, verify block https://example.test/v/1", line)
            self.assertIn("reproduced", parts(run(issue("bug", body))[1]), line)

    def test_version_must_not_come_from_the_link(self) -> None:
        body = UI.replace("Prototype: https://example.test/proto/export.html, version 3",
                          "Prototype: https://example.test/v1/proto/export.html")
        self.assertEqual(parts(run(issue("ui", body))[1]), {"prototype"})
        body = UI.replace(", version 3", ", v4")
        self.assertEqual(run(issue("ui", body))[0], 0)

    def test_components_keys_and_addresses_are_content(self) -> None:
        for text in ("the <ExportButton> component", "the <ExportButton /> component", "press <Enter> to submit",
                     "mail <team-address@>"):
            data = issue()
            data["description"] = data["description"].replace("- [ ] A user without", f"- [ ] Uses {text}.\n- [ ] A user without")
            self.assertEqual(run(data)[0], 0, text)
        for text in ("<link>", "<owner/repo>", "<the command>", "<V0 reason | V1>"):
            data = issue()
            data["description"] = data["description"].replace("- [ ] A user without", f"- [ ] {text}\n- [ ] A user without")
            self.assertIn("acceptance", parts(run(data)[1]), text)

    def test_quoting_a_stop_in_a_list_names_it(self) -> None:
        for item in ("- 6. Needs an exclusive turn another open issue holds and no blocker can express: the slot DEMO-4 holds",
                     "- 5: open product decision, no answer can be recommended yet"):
            data = issue()
            data["description"] = data["description"].replace("Hard stops: none\n", f"Hard stops:\n{item}\n")
            self.assertIn("hard-stop", parts(run(data)[1]), item)
        data = issue()
        data["description"] = data["description"].replace(
            "Hard stops: none\n", "Hard stops:\n" + "".join(f"- {n}. stop {n}: no\n" for n in range(1, 7)))
        self.assertEqual(run(data)[0], 0)

    def test_bulleted_loop_fields(self) -> None:
        data = issue()
        loop = data["description"].split("## Loop\n")[1]
        bulleted = "".join(f"- {line}\n" for line in loop.splitlines() if line.strip())
        data["description"] = data["description"].split("## Loop\n")[0] + "## Loop\n" + bulleted
        self.assertEqual(run(data)[0], 0, run(data)[1])

    def test_evidence_written_in_common_ways(self) -> None:
        body = UI.replace(", version 3", ", version: 3")
        self.assertEqual(run(issue("ui", body))[0], 0)
        body = BUG.replace("twice at 3f9c2ab", "twice at `3f9c2ab`")
        self.assertEqual(run(issue("bug", body))[0], 0)

    def test_tbd_and_escaped_placeholders_are_unfilled(self) -> None:
        for goal in ("TBD", "todo", "...", "\\<who\\> can export"):
            data = issue()
            data["description"] = data["description"].replace(
                "A team lead can export the week's approved timesheets as a CSV file for the accounting import.", goal)
            self.assertIn("goal", parts(run(data)[1]), goal)

    def test_config_beside_the_run_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = os.path.join(tmp, ".engine", "runs", "feat")
            os.makedirs(run_dir)
            run_file = os.path.join(run_dir, "run.yaml")
            with open(run_file, "w", encoding="utf-8") as fh:
                fh.write("engine:\n  version: v1.8.0\n")
            path = os.path.join(tmp, "issue.json")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(json.dumps(issue("ui")))
            out = io.StringIO()
            with redirect_stdout(out):
                self.assertEqual(rc.main([path, "--run", run_file]), 2)     # no team config beside it
            with open(os.path.join(tmp, ".engine", "config.yaml"), "w", encoding="utf-8") as fh:
                fh.write('design:\n  source: "off"\n')
            with redirect_stdout(out):
                self.assertEqual(rc.main([path, "--run", run_file]), 0)

    def test_root_is_never_labelled_agent_ready(self) -> None:
        root = TOP.split("## Done check")[0] + "## Spec\nhttps://example.test/spec\n\n## Loop\nType: root\nRepo: demo/notes, base main\nHard stops: none\n"
        code, out = run({"identifier": "DEMO-1", "description": root, "labels": [], "priority": 2}, "--json")
        data = json.loads(out)
        self.assertEqual(code, 0)
        self.assertEqual(data["verdict"], "root-ready")
        self.assertEqual(data["labels"], {"add": [], "remove": ["agent-ready", "agent-blocked"]})
        code, out = run({"identifier": "DEMO-1", "description": root, "labels": [], "priority": 2})
        self.assertEqual(out.strip(), "engine-ready-check: DEMO-1 root-ready")

    def test_a_root_fence_is_never_checked(self) -> None:
        root = TOP.split("## Done check")[0] + ("## Spec\nhttps://example.test/spec\n\n## Loop\nType: root\n"
                                                "Repo: demo/notes, base main\nScope fence: the whole payroll feature\nHard stops: none\n")
        code, out = run({"identifier": "DEMO-1", "description": root, "labels": [], "priority": 2}, "--json")
        self.assertEqual((code, json.loads(out)["verdict"]), (0, "root-ready"), out)

    def test_the_owner_ready_line_carries_the_yes_after_the_claim(self) -> None:
        claimed = issue("ui", labels=["ui"])
        code, out = run(claimed, "--json", "--claimed")
        self.assertEqual((code, json.loads(out)["verdict"]), (1, "agent-blocked"))    # no line: blocked
        claimed["description"] += "\nOwner ready 2026-12-01: builds as it stands; still missing screenshot\n"
        code, out = run(claimed, "--json", "--claimed")
        data = json.loads(out)
        self.assertEqual((code, data["verdict"]), (0, "owner-ready"), out)
        self.assertNotIn("agent-blocked", data["labels"]["add"])
        self.assertEqual(run(claimed, "--json")[0], 1)          # unclaimed, the labels decide
        # Only a line that starts with it counts: prose that mentions it never overrides a block.
        prose = issue("ui", labels=["ui"])
        prose["description"] += "\nThe PO said this is not Owner ready until the screenshot lands: see thread.\n"
        self.assertEqual(json.loads(run(prose, "--json", "--claimed")[1])["verdict"], "agent-blocked")
        for line in ("> **Owner ready 2026-12-01:** builds as it stands", "- Owner ready 2026-12-01: builds as it stands"):
            marked = issue("ui", labels=["ui"])
            marked["description"] += "\n" + line + "\n"
            self.assertEqual(json.loads(run(marked, "--json", "--claimed")[1])["verdict"], "owner-ready", line)
        stop = issue(labels=[])
        stop["description"] = stop["description"].replace("Hard stops: none", "Hard stops: a person's account") + \
            "\nOwner ready 2026-12-01: builds as it stands\n"
        self.assertEqual(run(stop, "--json", "--claimed")[0], 1)   # never over a hard stop

    def test_the_override_never_covers_the_goal_or_criteria(self) -> None:
        bare = issue(labels=["agent-ready", "agent-blocked"])
        bare["description"] = "## Done check\n" + bare["description"].split("## Done check", 1)[1]
        code, out = run(bare, "--json")
        self.assertEqual((code, json.loads(out)["verdict"]), (1, "agent-blocked"), out)
        err = io.StringIO()
        with redirect_stderr(err):
            run(bare)
        self.assertIn("cannot override goal, acceptance", err.getvalue())
        self.assertIn("the PO writes them", err.getvalue())
        self.assertNotIn("planner fixes", err.getvalue())

    def test_a_fence_that_excludes_in_words_blocks(self) -> None:
        data = issue()
        data["description"] = data["description"].replace("Scope fence: `src/export/`",
                                                          "Scope fence: `src/export/` only, never `src/shared/`")
        code, out = run(data, "--json")
        self.assertEqual(code, 1, out)
        self.assertIn("loop-scope-fence", [m["part"] for m in json.loads(out)["missing"]])

    def test_tier_problems_shapes(self) -> None:
        from engine_config import tier_problems
        roles = {"builder": {"tier": "coding"}}
        ok = {"models": {"platforms": "claude", "tiers": {"claude": {"coding": "claude-opus-5-5"}}, "roles": roles}}
        self.assertEqual(tier_problems(ok), [])                  # a single platform written as a string
        bad = {"models": {"platforms": ["claude"], "tiers": {"claude": {"coding": 1.0}}, "roles": roles}}
        self.assertTrue(tier_problems(bad))                      # a number is not a model id
        blank = {"models": {"platforms": ["claude"], "tiers": {"claude": {"coding": "  "}}, "roles": roles}}
        self.assertTrue(tier_problems(blank))
        empty = {"models": {"platforms": [], "tiers": {"claude": {}}, "roles": roles}}
        self.assertTrue(tier_problems(empty))                    # no platforms named means claude, not none

    def test_a_root_is_never_owner_ready(self) -> None:
        # Both labels on a root missing only the PO's spec: the override is for tickets, never a root.
        root = TOP.split("## Done check")[0] + "## Loop\nType: root\nRepo: demo/notes, base main\nHard stops: none\n"
        data = {"identifier": "DEMO-1", "description": root, "labels": ["agent-ready", "agent-blocked"], "priority": 2}
        code, out = run(data, "--json")
        self.assertEqual(code, 1, out)
        self.assertNotEqual(json.loads(out)["verdict"], "owner-ready")

    def test_misshaped_config_is_bad_input(self) -> None:
        for cfg in ("issues:\n  labels: [agent-ready]\n", "design: po\n", "issues: x\n", "issues:\n  po: 5\n"):
            self.assertEqual(run(issue("ui"), "cfg=" + cfg)[0], 2, cfg)
        code, out = run(issue("ui"), "--comment", "cfg=issues:\n  po: dana\n")
        self.assertIn("(@dana)", out)

    def test_missing_config_is_bad_input(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "issue.json")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(json.dumps(issue()))
            self.assertEqual(rc.main([path, "--config", os.path.join(tmp, "no-such.yaml")]), 2)
            here = os.getcwd()
            try:
                os.chdir(tmp)
                self.assertEqual(rc.main([path]), 2)
            finally:
                os.chdir(here)

    def test_free_text_after_none_may_name_a_stop(self) -> None:
        for wording in ("none; needs the API_KEY secret", "none - needs a secret", "None. Needs an API key from the owner.",
                        "None, though it edits the CI workflow"):
            data = issue()
            data["description"] = data["description"].replace("Hard stops: none", f"Hard stops: {wording}")
            self.assertIn("hard-stop", parts(run(data)[1]), wording)

    def test_reproduced_with_a_linked_or_bold_commit(self) -> None:
        for shape in ("twice at [3f9c2ab](https://example.test/commit/3f9c2ab)", "**twice** at 3f9c2ab"):
            body = BUG.replace("twice at 3f9c2ab", shape)
            self.assertEqual(run(issue("bug", body))[0], 0, shape)

    def test_html_elements_and_tags_are_content(self) -> None:
        for text in ("The <select> lists every project", "Escape closes the <dialog>",
                     '<linear-image src="https://example.test/u/1.png"></linear-image>'):
            data = issue()
            data["description"] = data["description"].replace("- [ ] A user without", f"- [ ] {text}\n- [ ] A user without")
            self.assertEqual(run(data)[0], 0, text)

    def test_stop_named_inside_a_parenthetical(self) -> None:
        for wording in ("none (except 2)", "no (2 applies: edits the CI workflow)", "none (but needs a secret)",
                        "no (yes for 1: needs the API key)", "all no (except 4)"):
            data = issue()
            data["description"] = data["description"].replace("Hard stops: none", f"Hard stops: {wording}")
            self.assertIn("hard-stop", parts(run(data)[1]), wording)
        data = issue()
        data["description"] = data["description"].replace("Hard stops: none", "Hard stops: `none`")
        self.assertEqual(run(data)[0], 0)

    def test_lowercase_placeholders_that_start_with_a_tag_name(self) -> None:
        for goal in ("<a link to the spec>", "<user name>", "<code path>", "<summary of change>", "<...>"):
            data = issue()
            data["description"] = data["description"].replace(
                "A team lead can export the week's approved timesheets as a CSV file for the accounting import.", goal)
            self.assertIn("goal", parts(run(data)[1]), goal)
        for text in ("press <kbd>Ctrl</kbd> and S", "The <title> shows the week", '<user id="u1" /> approves'):
            data = issue()
            data["description"] = data["description"].replace("- [ ] A user without", f"- [ ] {text}\n- [ ] A user without")
            self.assertEqual(run(data)[0], 0, text)

    def test_owner_ready_after_review_overrides_a_block(self) -> None:
        blocked = issue("ui", labels=["ui", "agent-blocked", "agent-ready"])
        code, out = run(blocked, "--json")
        data = json.loads(out)
        self.assertEqual(code, 0)
        self.assertEqual(data["verdict"], "owner-ready")
        self.assertTrue(data["missing"])                       # still listed, never hidden
        self.assertEqual(data["labels"], {"add": [], "remove": []})   # both stay until the claim
        # A later wake, or the first-dispatch check, sees the same labels and gives the same answer.
        self.assertEqual(json.loads(run(blocked, "--json")[1])["verdict"], "owner-ready")
        code, out = run(blocked)
        self.assertIn("owner-ready", out.splitlines()[-1])
        code, out = run(blocked, "--json", "--claimed")
        self.assertEqual(json.loads(out)["labels"], {"add": [], "remove": ["agent-blocked", "agent-ready"]})
        code, out = run(blocked, "--comment", "--lead", "lead")
        self.assertIn("on the owner's word", out)
        code, out = run(blocked, "--comment")          # nobody to tag: the override needs no one
        self.assertEqual(code, 0)
        # Blocked alone stays blocked; agent-ready alone on an incomplete issue is the engine's stale label.
        self.assertEqual(run(issue("ui", labels=["ui", "agent-blocked"]))[0], 1)
        self.assertEqual(run(issue("ui", labels=["ui", "agent-ready"]))[0], 1)

    def test_owner_override_never_covers_a_hard_stop_or_an_engine_part(self):
        stop = issue(labels=["agent-blocked", "agent-ready"])
        stop["description"] = stop["description"].replace("Hard stops: none", "Hard stops: yes, 3 payments")
        nofence = issue(labels=["agent-blocked", "agent-ready"])
        nofence["description"] = re.sub(r"Scope fence:.*", "Scope fence: the whole front end", nofence["description"])
        for data in (stop, nofence):
            err = io.StringIO()
            with redirect_stderr(err):
                code, out = run(data)
            self.assertEqual(code, 1, out)
            self.assertIn("agent-blocked", out.splitlines()[-1])
            self.assertIn("cannot override", err.getvalue())
            self.assertEqual(json.loads(run(data, "--json")[1])["labels"], {"add": ["agent-blocked"], "remove": ["agent-ready"]})

    def test_a_checkpoint_with_both_labels_is_still_exempt(self):
        code, out = run(issue(labels=["checkpoint", "agent-blocked", "agent-ready"]), "--comment", "--lead", "lead")
        self.assertEqual(code, 0)
        self.assertNotIn("owner's word", out)

    def test_model_tiers_must_resolve(self) -> None:
        # v1.0 configs carry "" placeholders: empty means unset, so the defaults apply.
        old = 'models:\n  tiers:\n    claude:\n      strongest: ""\n      coding: ""\n      small: ""\n      design: ""\n'
        self.assertEqual(run(issue(), "cfg=" + old)[0], 0)
        for cfg in ('models:\n  platforms: [claude, gemini]\n',
                    'models:\n  roles:\n    builder: { tier: turbo, effort: high }\n',
                    'models:\n  roles:\n    builder: { tier: coding, small_tier: turbo, effort: high }\n',
                    'models:\n  roles:\n    builder: { tier: coding, high_risk_tier: turbo, effort: high }\n',
                    'models:\n  roles:\n    builder: { tier: coding, escalate_tier: turbo, effort: high }\n'):
            err = io.StringIO()
            with redirect_stderr(err):
                self.assertEqual(run(issue(), "cfg=" + cfg)[0], 2, cfg)
            self.assertIn("has no model id", err.getvalue())

    def test_default_tiers_are_real_and_never_fable(self) -> None:
        from engine_config import load_merged, tier_problems
        cfg = load_merged(None, None)
        self.assertEqual(tier_problems(cfg), [])
        claude = cfg["models"]["tiers"]["claude"]
        self.assertTrue(all(v.startswith("claude-") for v in claude.values()))
        self.assertFalse([k for k, v in claude.items() if "fable" in v])
        self.assertTrue(claude["strongest"].startswith("claude-opus") and claude["coding"].startswith("claude-opus"))

    def test_claimed_ticket_never_gets_agent_ready(self) -> None:
        code, out = run(issue(), "--json", "--claimed")
        self.assertEqual(json.loads(out)["labels"], {"add": [], "remove": ["agent-blocked"]})
        code, out = run(issue("ui"), "--comment", "--claimed", "--lead", "lead")
        self.assertIn("removes agent-blocked, and the run picks the ticket up again", out)

    def test_root_comment_never_offers_it_to_a_worker(self) -> None:
        root = TOP.split("## Done check")[0] + "## Spec\nhttps://example.test/spec\n\n## Loop\nType: root\nRepo: demo/notes, base main\nHard stops: none\n"
        code, out = run({"identifier": "DEMO-1", "description": root, "labels": [], "priority": 2}, "--comment")
        self.assertIn("Root issue complete", out)
        self.assertNotIn("Ready for an agent", out)

    def test_bad_input(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "x.json")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write("[1, 2]")
            empty = os.path.join(tmp, "empty.yaml")
            with open(empty, "w", encoding="utf-8") as fh:
                fh.write("# defaults\n")
            err = io.StringIO()
            with redirect_stderr(err):
                self.assertEqual(rc.main([path, "--config", empty]), 2)
                self.assertEqual(rc.main([os.path.join(tmp, "missing.json"), "--config", empty]), 2)
            self.assertIn("expected one issue object", err.getvalue())
            self.assertIn("No such file", err.getvalue())
            self.assertEqual(rc.main([]), 2)


if __name__ == "__main__":
    unittest.main()
