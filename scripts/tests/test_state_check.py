"""Tests for scripts/engine_state_check.py. Run: python3 -m unittest discover -s scripts/tests"""
from __future__ import annotations

import io
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import engine_state_check as sc  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
with open(os.path.join(ROOT, "templates", "briefs", "STATE.md"), encoding="utf-8") as _fh:
    TEMPLATE = _fh.read()

ROW = "| [notes] Builder DEMO-3 | builder | DEMO-3 | claude | https://example.test/t/1 | running | unknown |"


def run(text: str, *extra: str) -> tuple[int, list[str]]:
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "state.md")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)
        args = [path, "--config", os.path.join(tmp, "none.yaml")]
        for item in extra:
            if item.startswith("deny="):
                deny = os.path.join(tmp, "deny.txt")
                with open(deny, "w", encoding="utf-8") as fh:
                    fh.write(item[5:].replace(",", "\n"))
                args += ["--deny", deny]
            else:
                args.append(item)
        out = io.StringIO()
        with redirect_stdout(out):
            code = sc.main(args)
    return code, out.getvalue().splitlines()


def with_row(text: str, row: str = ROW) -> str:
    anchor = "|---|---|---|---|---|---|---|\n"
    return text.replace(anchor, anchor + row + "\n", 1)


class StateCheckTest(unittest.TestCase):
    def test_template_is_clean_and_summary_always_printed(self) -> None:
        code, lines = run(with_row(TEMPLATE))
        self.assertEqual(code, 0, lines)
        self.assertTrue(lines[-1].startswith("engine-state-check: 0 findings"))

    def test_too_big(self) -> None:
        code, lines = run(with_row(TEMPLATE), "--max-chars", "500")
        self.assertEqual(code, 1)
        self.assertTrue(any(l.startswith("too-big") for l in lines))

    def test_limit_from_config(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = os.path.join(tmp, "config.yaml")
            with open(cfg, "w") as fh:
                fh.write("flow:\n  state_max_chars: 400\n")
            state = os.path.join(tmp, "s.md")
            with open(state, "w") as fh:
                fh.write(TEMPLATE)
            with redirect_stdout(io.StringIO()) as out:
                self.assertEqual(sc.main([state, "--config", cfg]), 1)
            self.assertIn("of 400 characters", out.getvalue())

    def test_missing_section_and_header(self) -> None:
        text = TEMPLATE.replace("## Model mismatches", "## Model stuff").replace("**Phase:**", "Phase:")
        code, lines = run(text)
        self.assertEqual(code, 1)
        self.assertTrue(any("missing: section `## Model mismatches`" in l for l in lines))
        self.assertTrue(any("missing: header line **Phase:**" in l for l in lines))
        self.assertTrue(any(l.startswith("narrative") and "Model stuff" in l for l in lines))

    def test_narrative_prose_and_extra_section(self) -> None:
        text = TEMPLATE.replace("## Waiting on the owner\n",
                                "## Waiting on the owner\nThe owner said on Tuesday that we should keep going with the import.\n")
        text += "\n## Notes from the coordinator\nLong story here.\n"
        code, lines = run(text)
        self.assertEqual(code, 1)
        self.assertEqual(sum(l.startswith("narrative") for l in lines), 3, lines)

    def test_preview_header_is_optional(self) -> None:
        preview = "**Preview:** announced <date> on <harness ticket> (only once it is announced, `skills/live-preview`)\n"
        self.assertIn(preview, TEMPLATE)
        self.assertEqual(run(with_row(TEMPLATE.replace(preview, "")))[0], 0)
        self.assertEqual(run(with_row(TEMPLATE.replace(preview, "**Preview:** announced 2026-12-10 on DEMO-1\n")))[0], 0)
        code, lines = run(with_row(TEMPLATE.replace(preview, "Preview was announced on Tuesday.\n")))
        self.assertEqual(code, 1, lines)

    def test_free_sections(self) -> None:
        paused = TEMPLATE + "\n- DEMO-3: branch notes--demo-3, sha abc1234, round 2, next: builder\n" * 3
        self.assertEqual(run(paused)[0], 0)
        adopted = TEMPLATE.replace("## Paused for handoff", "## Adopted\nAdopted 2026-03-01.\nDone 4, Open PR 2.\n\n## Paused for handoff")
        self.assertEqual(run(adopted)[0], 0)
        too_long = TEMPLATE.replace("## Paused for handoff", "## Adopted\n" + "a line\n" * 7 + "\n## Paused for handoff")
        self.assertEqual(run(too_long)[0], 1)

    def test_free_slots_line_under_in_flight(self) -> None:
        placeholder = "Free slots: <n, every ready ticket shares files with <ticket ids> | n, nothing dispatchable: <each ready ticket and why> | n, draining for <ticket>, which changes a contract | n, <ticket> changes a contract and runs alone | none (every slot full)>\n"
        self.assertIn(placeholder, TEMPLATE)
        one = TEMPLATE.replace(placeholder, "Free slots: 2, every ready ticket shares files with DEMO-4, DEMO-5\n")
        self.assertEqual(run(one)[0], 0)
        draining = TEMPLATE.replace(placeholder, "Free slots: 3, draining for DEMO-6, which changes a contract\n")
        self.assertEqual(run(draining)[0], 0)
        two = one.replace("Free slots: 2,", "Free slots: 1, waiting\nFree slots: 2,")
        code, lines = run(two)
        self.assertEqual(code, 1)
        self.assertTrue(any("Free slots" in l for l in lines), lines)
        elsewhere = TEMPLATE.replace("## Waiting on the owner\n", "## Waiting on the owner\nFree slots: 2, none ready\n")
        self.assertEqual(run(elsewhere)[0], 1)

    def test_long_cell(self) -> None:
        code, lines = run(with_row(TEMPLATE, "| x | builder | DEMO-3 | claude | " + "y" * 210 + " | running | 1 |"))
        self.assertEqual(code, 1)
        self.assertTrue(any(l.startswith("long-cell") for l in lines))

    def test_private_details(self) -> None:
        for row in ("| a | b | DEMO-3 | someone" + "@example.com | l | s | 1 |",   # split so the repo scrub does not flag the test
                    "| a | b | DEMO-3 | C:\\Work\\repo | l | s | 1 |",
                    "| a | b | DEMO-3 | /" + "home/someone/repo | l | s | 1 |",
                    "| a | b | DEMO-3 | $1200 | l | s | 1 |",
                    "| a | b | DEMO-3 | 123-456-789 | l | s | 1 |"):
            code, lines = run(with_row(TEMPLATE, row))
            self.assertEqual(code, 1, row)
            self.assertTrue(any(l.startswith("private") for l in lines), row)
        code, lines = run(with_row(TEMPLATE, "| a | b | DEMO-3 | Acmecorp build | l | s | 1 |"), "deny=acmecorp")
        self.assertEqual(code, 1)
        self.assertTrue(any("denylist" in l and "acmecorp" not in l.lower() for l in lines))
        self.assertEqual(run(with_row(TEMPLATE, "| a | b | DEMO-3 | https://example.test/x | l | s | 1 |"))[0], 0)

    def test_skipped_steps_and_evals_rows_pass(self) -> None:
        text = TEMPLATE.replace("| Step | Platform | Why | Covered by |\n|---|---|---|---|\n",
                                "| Step | Platform | Why | Covered by |\n|---|---|---|---|\n| board publish | codex | no page tool | text form on status |\n")
        text = text.replace("| Set | Candidate | Right / held / wrong | Changed items | Ticket |\n|---|---|---|---|---|\n",
                            "| Set | Candidate | Right / held / wrong | Changed items | Ticket |\n|---|---|---|---|---|\n| intake | abc1234 | 40 / 3 / 1 | 2 | DEMO-9 |\n")
        self.assertIn("board publish", text)
        self.assertIn("DEMO-9", text)
        self.assertEqual(run(text)[0], 0)

    def test_person_mentions(self) -> None:
        for row in ("| a | b | DEMO-3 | ask @Sam about it | l | s | 1 |",
                    "| a | b | DEMO-3 | https://linear" + ".app/ws/profiles/sam | l | s | 1 |"):
            code, lines = run(with_row(TEMPLATE, row))
            self.assertEqual(code, 1, row)
            self.assertTrue(any("person mention" in l for l in lines), row)

    def test_guidance_does_not_count_toward_size(self) -> None:
        code, lines = run(TEMPLATE, "--max-chars", str(len(TEMPLATE) - 500))
        self.assertEqual(code, 0, lines)

    def test_older_template_guidance_is_flagged_with_its_fix(self) -> None:
        old = TEMPLATE.replace("## Waiting on the owner\n", "## Waiting on the owner\nKeep answered rows. A row counts toward its ticket's owner interventions.\n")
        code, lines = run(old)
        self.assertEqual(code, 1)
        self.assertTrue(any("older template" in l for l in lines))

    def test_worst_case_dispatch_line_fits(self) -> None:
        line = ("DEMO-3 verifier platform=codex tier=coding model=gpt-6.2-sol effort=high because verifier base coding/medium; "
                "high-risk -> strongest; 550 lines -> high; lean keeps raised verifier effort; cross-family -> codex")
        self.assertGreater(len(line), 200)
        text = TEMPLATE.replace("|---|---|---|---|\n\n## Model mismatches",
                                f"|---|---|---|---|\n| DEMO-3 | verifier | {line} | 2026-03-02T10:00:00Z |\n\n## Model mismatches", 1)
        self.assertIn(line, text)
        self.assertEqual(run(text)[0], 0)

    def test_prose_appended_to_guidance_is_caught(self) -> None:
        anchor = "never the ruling itself."
        self.assertIn(anchor, TEMPLATE)
        code, lines = run(TEMPLATE.replace(anchor, anchor + " Then the owner explained at length why." * 3, 1))
        self.assertEqual(code, 1)
        self.assertTrue(any(l.startswith("narrative") for l in lines))

    def test_more_private_shapes(self) -> None:
        for cell in ("555-123-4567", "(555) 123-4567", "ask @sam", "<user id=\"u1\" />", "~/code/repo",
                     "/root/work/repo", "/mnt/c/" + "Users/x", "1200 dollars", "1.200,50 €"):
            code, lines = run(with_row(TEMPLATE, f"| a | b | DEMO-3 | {cell} | l | s | 1 |"))
            self.assertEqual(code, 1, cell)
        for cell in ("@types/node", "2026-03-02T10:00:00Z", "1,234,567", "abc1234def"):
            self.assertEqual(run(with_row(TEMPLATE, f"| a | b | DEMO-3 | {cell} | l | s | 1 |"))[0], 0, cell)

    def test_linear_escaped_document_passes(self) -> None:
        escaped = with_row(TEMPLATE, "| \\[notes\\] Builder DEMO\\-3 | builder | DEMO-3 | claude | https://example.test/t/1 | running | 1234567 |")
        escaped = escaped.replace("`flow.state_max_chars`", "`flow.state\\_max\\_chars`")
        self.assertEqual(run(escaped)[0], 0)

    def test_paused_lines_need_a_ticket_id(self) -> None:
        self.assertEqual(run(TEMPLATE + "\nWe stopped because usage ran out on Tuesday.\n")[0], 1)

    def test_other_headings_are_narrative(self) -> None:
        for heading in ("### DEMO-12: the owner asked to hold it", "# History"):
            text = TEMPLATE.replace("## Waiting on the owner", heading + "\n\n## Waiting on the owner")
            self.assertEqual(run(text)[0], 1, heading)

    def test_escaped_private_terms_are_caught(self) -> None:
        code, lines = run(with_row(TEMPLATE, "| a | b | DEMO-3 | asked j\\_smith | l | s | 1 |"), "deny=j_smith")
        self.assertEqual(code, 1)
        self.assertTrue(any("denylist" in l for l in lines))

    def test_closed_run_is_skipped(self) -> None:
        self.assertEqual(run(TEMPLATE + "\n## Closed run\nrun.yaml copied here, long prose allowed.\n")[0], 0)

    def test_bad_input(self) -> None:
        with redirect_stdout(io.StringIO()):
            self.assertEqual(sc.main(["/no/such/file.md"]), 2)


if __name__ == "__main__":
    unittest.main()
