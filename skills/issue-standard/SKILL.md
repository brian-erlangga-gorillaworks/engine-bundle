---
name: "issue-standard"
description: "The Linear issue standard the engine cuts to and checks against: a feature root issue and a template per ticket type (feature, UI, bug, chore), the Loop section, the ready check that sets agent-ready or agent-blocked, the label set, the rule that questions never stall work, the proof comment, and the project and milestone format."
---

# Issue standard

An agent can only finish what it can check. Every issue the engine cuts, adopts or picks up follows this page, so any worker (a developer's session or an autonomous agent account) can take it with nothing else to read. The planner cuts to it (`skills/idea-to-linear`), the fold runs its ready check (`skills/ticket-fold`), the builder posts its proof comment (`skills/builder-ticket`), and checkpoints close its questions (`skills/checkpoint-replan`).

Status says where an issue is. Labels say what it needs. Label names come from `issues.labels` in `.engine/config.yaml`; the names below are the defaults.

## 1. Every issue

The template is `templates/linear/ISSUE.md`. The top half is for people; the `## Loop` section at the end is the agent's run sheet.

- **Goal:** one or two plain sentences: what the user can do when this is done, and who that user is. A goal the agent can work through to completion, not an activity ("make it faster" is not a goal; "the timesheet list opens in under 1 second with 500 rows" is).
- **Acceptance criteria:** one observable behaviour per line, as a user action, an API call or a data fact. Numbers wherever there is a limit. The error and permission cases are listed, or the criterion says why one cannot happen. "Works correctly" is not a criterion.
- **Done check:** a command, test or drive that passes or fails.
- **Out of scope:** what the agent must not decide or touch, or `none`.
- **Questions:** `none` at cut. The builder fills it (section 5).
- **Loop:** the fields in section 2.
- **Linear fields:** project, milestone (none only for an `Intake:` issue or a `Follow-ups: <milestone>` list, which is never built), priority (sets the queue order: Urgent, High, Medium, Low; never "No priority"), and the type label (`ui`, `bug`, or neither for a feature or chore). Add `high-risk` when the issue touches `review.high_risk_areas`.
- Implementation detail goes in a collapsible `Agent notes` section after the Loop section, never in the top half.

### UI change (label `ui`)
The product owner (PO) supplies these, and the engine checks they are there (`skills/design-step`). They go in the `## Prototype vs actual` section:

- **Screenshot** for the agent to match: one table row per screen, state and width, with the image in the Prototype column (a Linear upload).
- **Prototype** link with its **version**. A later change is a new version and is a new or re-folded issue, never an edit under a running build.
- **Spec JSON** for the screen: the fields, their order, labels in every `product.languages` language, validation and states, attached or in a fenced `json` block.
- **E2E workflow:** the user's path through the screen, step by step, which the builder turns into the end-to-end test. Name the test file when it exists.
- **Source:** `PO <name>`, `designer`, or `existing screen`.

### Bug (label `bug`)
Required before `agent-ready`, in the `## Reproduction` section:

- **Steps** (numbered), **Expected**, **Actual**.
- **Reproduced:** twice through the real app at a named commit, by Claude (a verifier thread, `skills/verify-ticket` step 3) with the verify block linked. A person's report alone is not enough; the engine reproduces before it calls the issue ready.
- **Failing test:** the test that fails now and passes after the fix (its name or file; the builder writes it first).
- **Evals:** the eval case when the bug is in AI output, or `n/a: <why>`.

### Chore and checkpoint
A chore (tooling, dependency, docs) needs the every-issue parts only. A `checkpoint` issue holds no code and is exempt from the ready check.

## 2. The Loop section

```
## Loop
Type: feature | ui | bug | chore
Repo: <owner/repo>, base <branch>
Scope fence: <files or folders it may touch, each in backticks>
Outside fence allowed: <files outside the fence it may also touch, each with why> | none   (optional)
Verify: V0 <reason> | V1 | V2 | V3
Design: none | architect | arena | interrogate, <why>
Hard stops: none
```

The planner's other ticket fields (`Architect:`, `Shared contract:`, `Bug:`, proof boxes, `Tests:`, the Folded line) stay where `skills/idea-to-linear` puts them. The Loop lines above are the ones the ready check reads. The scope fence names files or folders, never the whole repo (`*`, `.`): a clean-up, lint or format ticket names what it cleans, and the ready check blocks a fence that names nothing. Only paths in backticks count, so a note such as "not web/" never widens it; write a path the ticket must not touch as `` `!web/src/shared/` ``, which holds even inside a fenced folder; "not" or "never" in words makes the fence bad input. Write a brownfield item whole in backticks (`` `fix: src/pay/rate.py, the rounding` ``): the first word after `hook:`, `change:` or `fix:` is the path. `scripts/engine-fence-check.sh` holds every diff to the fence and the `Outside fence allowed` line, whose reasons outside backticks never count as paths (Gate 4).

**Hard stops** are the cases an autonomous agent never takes, whatever else the issue says. Each answer is `no` or the issue says which one is `yes`:
1. Needs a secret, a person's account or real data.
2. Changes repository or service settings, CI workflows, or the agent platform's own permission and settings files. The engine's `.engine/` files (config, contract, feature map, lessons) are ordinary ticket work, not a hard stop.
3. Done depends on a person's judgment that no screenshot, spec or test captures.
4. Needs a change in a second repository (split it: one issue per repo).
5. Is an open product decision rather than a task: no answer can be recommended.
6. Needs an exclusive turn another open issue holds and no blocker can express (a database migration slot two branches would both take). An ordinary dependency is a blocked-by link: dispatch waits for it, and it is not a hard stop.

`Hard stops: none` when all six are no (or one line per stop, each saying no). A value that names a stop anywhere, such as `no, except 2`, counts as a hard stop. Any yes keeps the issue off `agent-ready`: it is `agent-blocked` with the reason, for a developer's session or a person.

## 3. The ready check

`scripts/engine-ready-check.sh <issue file> --run <run.yaml>` (it reads the team config beside the run; outside a run, run it from the product repo root or pass `--config`) reads one issue (Linear's issue fields saved as JSON, or the description with `--labels`) and prints `agent-ready` or `agent-blocked` with each missing part, who supplies it (`po`, `engine` or `owner`) and the fix. It is read-only: the caller sets the labels.

Run it:
- by the planner, on every issue it cuts or adopts, and again whenever a missing part is added;
- by the coordinator, before a ticket's first dispatch (Gate 1: no `agent-ready`, no first dispatch; later threads for a ticket the run already claimed are exempt), and on every `agent-blocked` ticket at each wake;
- by any worker before it claims an issue.

On a `blocked` result:
1. Fill what the engine supplies itself: Loop fields (planner), the bug reproduction (a verifier thread the coordinator starts, `skills/coordinator-playbook` section 3b), the failing test's name. Then check again.
2. What is still missing goes to a person, in Linear, never in a chat: label `agent-blocked`, remove `agent-ready`, and post the comment `--comment` prints (it names each missing part and tags the PO display names (@handles) in `issues.po`, or the project lead passed as `--lead`, with a notifying mention; with neither it refuses rather than tag no one). Never invent the missing part. With nobody to tag (no `issues.po` and no project lead), the check refuses the comment: put the PO's parts in the next owner message instead.
3. Linear sends no event when a PO edits an issue, so the coordinator re-runs the check on every `agent-blocked` ticket of the run at each wake, before it dispatches (`skills/coordinator-playbook` section 3). When the parts are there, the check swaps `agent-blocked` for `agent-ready` (once the ticket's blockers have merged, section 4). On a ticket a run already claimed, run it with `--claimed`: it never prints `agent-ready`.

**The owner's override.** The owner may review an `agent-blocked` ticket and add `agent-ready` to it by hand: the two labels together are their yes to build it as it stands without the PO's missing parts (the engine never puts them together). It never overrides a hard stop, the goal or acceptance criteria, or a part the engine supplies (Loop fields, a fence that names files): the check stays `agent-blocked`, takes the owner's label off with a line saying why, and the planner fixes the ticket. The check answers `owner-ready` (exit 0, the missing parts still listed) every time it runs while both labels are on, so leave both: the coordinator writes `Owner ready <date>: builds as it stands; still missing <parts>` on its own line in the ticket description (not a comment) and dispatches it when a slot frees, and the dispatch claim removes both labels in one update; after it, that line carries the yes (a `--claimed` re-check reads it). This is the only time a person sets `agent-ready`.

`agent-blocked` is the ready check's label only. A builder's stop is not: a spec mismatch goes to the planner, who fixes the text before the next check; a review loop that stops with a red open is `needs-dev` (section 4).

## 4. Labels

| Label | Means | Set by | Cleared when |
|---|---|---|---|
| `agent-blocked` | A required part is missing or a hard stop applies; a comment says which | The ready check | The part is added and the check passes. On a ticket a run already claimed, the pass only removes `agent-blocked` (no `agent-ready`), and the run re-dispatches it |
| `agent-ready` | Complete and unclaimed, its blockers merged: any worker may claim it once the project description's `Plan gate:` line says yes (`skills/idea-to-linear` section 3). Never on a root issue (the check says `root-ready`: a root is cut into a project, never claimed) | The planner, on a passing check as it folds the ticket (`skills/ticket-fold` 7a), when its blockers have merged; otherwise the coordinator, when the last blocker merges or a wake's re-check turns `agent-blocked` into a pass. Never waits for a person: the owner adds it only to a blocked ticket they reviewed (section 3, the owner's override). Never on a ticket a run has already claimed | A worker claims it (assignee set to the worker's Linear account, In Progress, label removed, in one update) |
| `needs-po` | A business question; the agent built its best answer and wrote the assumption | The builder | The PO agrees (removes it), or a checkpoint opens a follow-up |
| `needs-po-critical` | The same, on `review.high_risk_areas` (money, permissions, personal data) or anything hard to undo | The builder; the planner on a critical question's follow-up | The PO agrees (the planner removes it); on a follow-up, when it merges (the coordinator removes it, section 8). Until then the feature cannot merge into main or a release branch (`skills/release-readiness`) |
| `po-followup` | The PO disagreed; a linked follow-up issue holds the change | The checkpoint | Never; it marks the issue as handled |
| `follow-up` | The milestone's `Follow-ups: <milestone>` list of review findings outside their ticket's files; never built | The coordinator | The checkpoint empties the list and closes it (`skills/checkpoint-replan` step 5b) |
| `needs-dev` | The review loop stopped with a red open (stuck, or at the round ceiling); the comment lists the reds and the ways on | The coordinator | A developer answers `Continue` or takes it over (`skills/review-loop-runner` step 5) |

`agent-ready` and `agent-blocked` never sit on one issue together, except when the owner overrides a block (section 3); both stay until the dispatch claim removes them. `agent-blocked` means the issue is not ready to start; `needs-dev` means work is under way and a developer's word moves it on. Neither stops other tickets.

## 5. Questions never stall the work

Questions are asked in Linear, on the issue. What happens next depends on who can answer.

- **Business question** (only a PO can answer: a rule of the business, wording, what users expect). Build the best answer properly, as if it were final. Write it in the issue's `## Questions` section: `Q<n> (needs-po): <the question>. Built: <the answer>, because <why>. To change: <what a different answer would touch>.` Add `needs-po`, or `needs-po-critical` when it touches `review.high_risk_areas` or data that is hard to undo. Post one comment tagging the PO with a notifying mention. Carry on: the ticket reviews and merges into the feature branch as usual.
- **Engineering question** (the engine can decide). Take the recommended solution. Write `Q<n> (engineering): <the question>. Chose: <option> over <the alternatives>, because <why>.` in `## Questions`; the proof comment repeats it. It stays on the ticket: the run's `DECISIONS.md` holds only the owner's words, and a builder never edits it. No label, no wait. The verifier checks the reasoning: a choice that breaks an acceptance criterion is red, a weak reason is amber.
- **Not a question:** the ticket says something about the code that is false. That is a spec mismatch and still stops the builder (`skills/builder-ticket` step 1.4). A missing part found after claim (no screenshot after all) is the same: stop, and the ready check's comment goes back to the issue; a part the `Owner ready` line already names is not a stop, and the builder works from what the ticket has.

## 6. The proof comment

When the PR opens, the builder posts `templates/linear/PROOF-COMMENT.md` on the issue: one row per acceptance criterion with the test that proves it, the live drive step and the result; the PR, its head and CI; the Prototype vs actual link on UI issues; the decisions made (engineering) and the assumptions waiting on the PO (business); and what was not done. A person taking over reads this instead of the thread. Every line links to evidence. A row with no test and no drive is not proof: it is a missing criterion, and the PR is not ready.

## 7. Feature root, projects and milestones

The unit of work a machine takes is a feature. A feature starts as one **root issue** on the team's main board, and is cut into its own project.

- **Root issue** (`Type: root`, template `templates/linear/ISSUE.md`): Goal, Acceptance criteria (the feature's outcomes, as a user would check them), `## Spec` (the spec text or its link), Out of scope, Questions, and a Loop section with only `Type: root`, `Repo` and `Hard stops`. Priority set; no milestone. The PO writes it; the ready check answers `root-ready` with no done check, fence, verify or design level and never `agent-ready`, because a root is cut, never built or claimed. Mockups and flows for the whole feature can be linked from it; each UI ticket still carries its own.
- **When a run takes it:** the root's `## Spec` is the kickoff's spec. The run's Linear project is linked on the root (`Project: <link>` under Goal), and every ticket the planner cuts sets the root as its parent issue, so the root shows the whole feature's progress on the main board. The root moves to In Progress when the first ticket is dispatched. It moves to Done when the feature merges into main: the run is closed by then, so the close-run message asks the owner to move it with their merge (`skills/coordinator-playbook` step 8). Business questions about the whole feature go on the root, tagged like any other (section 5).
- **Project:** the spec's name; the description holds the owner's text, then the engine section (`skills/idea-to-linear` section 3), then a link back to the root issue. One project per feature.
- **Milestone:** `M<n>: <what a user can see or test when it closes>`. The description is one line of goal and the checkpoint issue that closes it. Three to six per project, each a vertical slice.
- **Issue title:** a verb and the user-facing change (`Export approved timesheets to CSV`), no ids or code names.

## 8. Before the checkpoint closes

At each checkpoint (`skills/checkpoint-replan`) the planner reads every `needs-po` and `needs-po-critical` issue in the milestone:
- The PO agreed: remove `needs-po` or `needs-po-critical` (if the PO has not already).
- The PO commented a different answer: open a follow-up issue to this standard (it goes through the ready check like any other), link it, swap the label for `po-followup`. The follow-up of a `needs-po-critical` question carries `needs-po-critical` itself until it merges, so the hold on main moves to it; the coordinator removes the label when it merges the follow-up (`skills/review-loop-runner` section 5, Merge).
- No answer yet: list it in the checkpoint message. `needs-po` does not hold the checkpoint; `needs-po-critical` holds the feature's merge into main, not the next milestone.
