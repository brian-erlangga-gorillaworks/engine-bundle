# ROUTER.md

Your brief's `Load:` line is your core. Your section below lists your leaves: a leaf loads only when its trigger is true, once, before the step that needs it.

## builder

| When | Load |
|---|---|
| Two sources disagree: rules (a repo file, `.engine/RULES.md`, the overlay, the engine) or facts (Linear, the repo, the spec, chat, memory, the state document) | `ENGINE.md#2` |
| `Architect: yes`, or the ticket adds a module, a type other code will import, or a boundary | `PRINCIPLES.md#architecture`, `skills/architect` |
| You are about to change a file outside the scope fence | `gates/QUALITY-GATES.md#4` |
| `Shared contract: yes` | `skills/blast-radius` |
| `Codebase mode: greenfield`, or you touch a path in `Greenfield paths` | `skills/codebase-mode#greenfield` |
| The `Codebase mode` line is missing, or the code does not match it | `skills/codebase-mode#which mode` |
| You add a folder, or change a file in a folder that has a `NOTES.md` | `skills/codebase-mode#folder notes` |
| The verifier sends `No red open at <sha>` | `skills/builder-ticket#5` |

## verifier

| When | Load |
|---|---|
| Two sources disagree: rules (a repo file, `.engine/RULES.md`, the overlay, the engine) or facts (Linear, the repo, the spec, chat, memory, the state document) | `ENGINE.md#2` |
| `Architect: yes` | `roles/verifier.md#round 0`, `PRINCIPLES.md#architecture`, `skills/architect` |
| A `Reproduce only` line | `roles/verifier.md#reproduce only` |
| You run as one seat of a swarm | `roles/verifier.md#swarm` |
| A re-verify after a merge-in or a CI-fix push | `gates/QUALITY-GATES.md#6` |
| The diff changes a file outside the scope fence | `gates/QUALITY-GATES.md#4` |
| `Shared contract: yes` | `skills/blast-radius` |
| `UI ticket: yes` | `skills/pr-review-gate#2b` |
| `Codebase mode: greenfield`, or the diff touches a path in `Greenfield paths` | `skills/codebase-mode#greenfield` |
| The `Codebase mode` line is missing, or the code does not match it | `skills/codebase-mode#which mode` |
| `codebase.folder_notes` is on, and the diff adds or changes a `NOTES.md` | `skills/codebase-mode#folder notes` |
| No red is open at this head, so you write the summary; or the coordinator stops the loop, or this round is the ticket's round ceiling | `skills/pr-review-gate#4` |

## coordinator

| When | Load |
|---|---|
| The owner sends a command (`status`, `board`, `Correct:`, `Verify:`, `Interrogate:`, `Teach:`, `Rollover`, `Continue:`, `Stop`, `Go`) | `skills/coordinator-playbook#10` |
| `Pause for handoff`, `Resume: <link>`, a `Rollover`, or this session passes `flow.rollover_after_merges` merges | `skills/engine-handoff` |
| `models.platforms` lists both platforms, or a thread runs on Codex or ChatGPT | `ENGINE.md#7`, `skills/review-loop-runner#2b` |
| A round line's `still open` shows an attempt count at `models.roles.builder.escalate_after_failures` (2 when that is 0); a builder thread ends for a stall or is found dead (`stale-claim`); a round reaches the ticket's ceiling (`review.round_cap`, plus any `Continue` rounds); or a `Continue:` arrives | `skills/review-loop-runner#2` |
| At triage, the summary's `Follow-ups` names an amber outside the ticket's files, or its `Seen, not this ticket's` line is not `none` | `skills/review-loop-runner#2` |
| A builder sends a PR link, or says its ticket needs a second PR | `skills/review-loop-runner#3` |
| The merge check says `behind` or `conflicts`, or you merge a fix all open work needs (CI, the test runner, a shared contract) | `skills/review-loop-runner#3b` |
| The owner asks for a newer engine version, or `run.yaml` pins a tag older than the one the owner named | `skills/coordinator-playbook#11` |
| The owner asks what verification costs, or what turning a verify stage down would save | `skills/cost-usage-guard#1b` |
| Anyone asks about, or for, a thread's model or effort; a `Running on` line or `dispatch_match` differs from the dispatch line; or a `models.*` key is about to change | `skills/cost-usage-guard#1` |
| A report, finding, ticket or ruling names a principle you did not load (11 to 21), or you write a ticket or ruling on where code goes or how something is proven, or report a measurement | `PRINCIPLES.md#architecture,verification` |
| You are about to start a thread for a role other than builder or verifier, or to give a thread a skill its brief does not name | `ENGINE.md#5` |
| The owner asks for status or the board, or a checkpoint starts | `skills/engine-board#drift check` |
| The owner asks for the board or status on a platform with no live page | `skills/engine-board` |
| You have just merged a PR | `skills/findings-log` |
| The owner asks why | `skills/explain` |
| `intake.enabled` is true and this wake runs bug intake | `skills/bug-intake` |
| `flow.run_on_device` is true | `skills/worktree-cleanup` |

## Leaf format (read this only to add or change a leaf)

The idea of a short core with leaves loaded on demand comes from pstack (Lauren Tan, Michael Denyer, MIT licence; see `NOTICE.md`). The wording and the leaves are the engine's own.

Each leaf is one row: `| <trigger> | <load spec> |`.

- **Trigger.** A trigger is something the thread can see for itself: a brief line (`UI ticket: yes`), a config key, a message it receives (`No red open at <sha>`), or a step it is about to take ("you change a file outside the scope fence"). A trigger is never a judgment about whether the leaf might help.
- **Load spec.** One or more code spans, written the same way as on a `Load:` line (`file#section,section`). A new leaf may be a new file. Put it under `skills/<name>/`, or add it as a section of an existing file.
- **Checks.** `scripts/engine-router-check.sh` checks that every path and section in this file exists, that every role's core plus its leaves still reaches every section the role loaded in v1.10.0 (and every section v1.11.0 moved text into). CI runs it on every push to main and every PR from a branch of this repo; PRs from forks are skipped on purpose. The word budget per core is held by `scripts/tests/test_brief_weight.py`, which CI also runs; `scripts/engine-brief-weight.sh` prints each role's count.

A role with no section here has no leaves: its brief's `Load:` line is everything it reads.
