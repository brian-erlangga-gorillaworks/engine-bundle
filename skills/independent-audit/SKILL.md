---
name: "independent-audit"
description: "Independent checkpoint audit: a fresh read-only auditor grades progress, dev process and anti-drift before reading the planner's summary; a checkpoint closes only at the pass grade (default B+)."
user-invocable: false
---

> Optional extra in gwstack v2 (`skills/gwstack-extras`). Written for v1: where it names v1 files or roles, read them as that page says.

# Independent checkpoint audit

A checkpoint is not done because the planner says so. A fresh auditor checks, and the owner reads the auditor's verdict beside the planner's summary.

## Who and when
- **Who:** a fresh session, read-only, that has not planned, built or reviewed any ticket in the milestone. The coordinator starts it after the planner's re-plan is posted, and chooses model and effort (dispatched with `scripts/engine-dispatch.sh`: strongest tier, high effort by default).
- **Tools it needs:** read access to the tracker, the repo and CI. It writes nothing but its report. No merges, no ticket edits, no comments on PRs.
- **Order matters:** it writes its grades first, then reads the planner's summary and compares.

## What it does
1. **Progress grade.** For each exit test of the milestone and each spec line it covers: met, partly met or not met, with evidence (commit, CI run, test, ticket). One overall grade with a one-line reason.
2. **Process grade.** Sample at least 5 merged tickets or a third of them, whichever is larger (every merged ticket when fewer than 5 exist), always including the newest and any that failed a round. For each, check the gates:
   - folded line present and dated after the last merge touching its files (gate 1);
   - pre-review gate met: base merged, checks green, Checklist note with evidence (gate 2);
   - red kinds handled as red (gate 3);
   - shared-code lines present for every shared file in the diff (gate 4);
   - proof comment present at Done (gate 5);
   - every round line ends "Round N, mutants M" and the PR summary carries every round (gate 7);
   - verification: a verifier's verify block at the merged head, at the ticket's level, with its evidence attached to the verify comment on the ticket (gate 9); bug tickets show the failing repro; feature map updated where a feature changed;
   - findings logged; every kind at 2 or more has a check row in `.engine/RULES.md` or a written reason (gate 10); each row's check still runs;
   - dispatch lines match the summary's `models` line (model routing); one CI run per PR once ready (no ready PR before review was clean; an early draft's runs are the repo's choice, `skills/builder-ticket` step 3).
3. **Anti-drift grade.** Over the same sample and the whole next batch: ticket text against the code; flag-off or shared-path parity still proven (existing products only); no shared-code change a ticket does not name; no rulings stacked under a ticket; nothing marked Done that is not merged; scope fence held in the diff; the planner's summary against what it finds.
4. **Sample the auto lane** (`verify.sampling`): pick merged auto-lane PRs (at least two; one per day of the milestone under `daily`) and ask the coordinator to start one fresh verifier per sample, in its own container, that drives it at the feature branch head with the harness and changes nothing (the same as the owner's `Verify:` command). You stay read-only; you grade its verify blocks. A defect the verifiers should have caught caps process at B and is reported as a lane miss.
5. **Mine the threads.** Read the transcripts of the milestone's builder and verifier threads (their links are in each ticket's `Engine threads` comment, and in the state document's `Workers` table for tickets not yet triaged) (or their Checklist notes and findings where transcripts are not kept) for repeated corrections: the same instruction given twice, the same mistake found and fixed twice, a step skipped and redone. List each pattern with two examples. Patterns go to the coordinator as candidate classes for `skills/correct`; the owner sees them grouped, not one by one.
6. **Trust:** recommend `trust.level` to the owner (`roles/auditor.md`): `proven` only after two passing checkpoints with no lane miss and no red reaching the feature branch; back to `new` after a lane miss.
7. **Numbers.** Run `scripts/engine-report.sh <owner/repo> <feature branch> --milestone "<milestone>" --trust <engine login>` (the account the engine's threads post as, from your brief, so summaries on adopted PRs opened by a person are read), and once more without `--milestone` for the whole run. Put both tables at the top of the report, with the last checkpoint's figures beside them. Then:
   - every escaped defect counted for the milestone, with its QA ticket's severity from Linear: a red one inside an acceptance criterion or edge its verifier drove is a lane miss (caps process at B, as in step 4); an amber one there is a verifier miss that does not cap the grade, listed for `skills/correct`; any one outside them is a gap in the ticket, for the planner;
   - any rise since the last checkpoint in rounds per ticket, reds per ticket, fresh-builder rate or escaped defects, with the finding kinds behind it, as a candidate class for `skills/correct`. Compare like with like: where the report splits the figures by engine version or trust level, a move that only follows an upgrade or a trust change is not a rise;
   - every open QA ticket with an `Escaped from:` line, whenever it was raised, whose fix has not merged: the report cannot see them, so count them from Linear and add them to the figures, under the milestone where QA raised them;
   - the tickets the milestone report lists as having no milestone: place each from Linear and add it to the figures by hand, or say why not;
   - the report's "Not counted" and "Missing keys" sections, only for PRs merged during this milestone (the report lists the merge time of each): a merged ticket PR with no summary is a gate 6 violation (the merge check could not have passed) on that ticket; a missing run field on a summary written at v1.6.0 or later is a process finding against the coordinator (`skills/coordinator-playbook` section 7). A value written `unknown` is neither.
8. **Report:** the numbers, three grades, the sample list, each violation with its evidence, and the gaps as proposed tickets for the planner to fold.

## Default grading scale (the owner may change it)
Count sampled tickets with at least one violation of the area graded.
| Grade | Rule |
|---|---|
| A / A- | none / one minor |
| B+ | at most 10 percent of the sample, none repeated, none red |
| B | at most 25 percent |
| B- | at most 40 percent |
| C or below | more than 40 percent |
Caps: an unnamed shared-code change, a Done ticket that is not merged, or (only where the project changes an existing product) unproven parity on the paths the feature does not own caps anti-drift at B-. A project with no existing product (whatever its `codebase.mode`) has no parity to prove; grade its shared-code and scope-fence checks instead. A gate violation repeated on 3 tickets caps process at B-.

## Closing the checkpoint
Both the process and the anti-drift grades are `review.audit_pass_grade` (default B+) or better: the checkpoint closes; the coordinator posts the verdict on the checkpoint ticket and sends it to the owner with the planner's summary. Below B+: the gaps become tickets, the planner folds them, they are queued before dispatch goes past the checkpoint, and the checkpoint stays open. The audit is repeated on the same sample plus the new tickets once they merge.