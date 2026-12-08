---
name: "adopt-project"
description: "Bring a project that is already under way onto the engine without re-planning it: import its Linear tickets, milestones, rules and open PRs, leave finished and running work alone, build the run state from Linear and GitHub, and get one owner approval before any builder starts."
---

# Adopt a project in flight

Used when the kickoff starts with `Adopt` (`KICKOFF.md`). The planner runs it on the strongest tier at high effort, after the bootstrap thread (`skills/engine-setup`, which runs as usual except that it never cuts or rewrites tickets). Nothing is re-cut. Nothing done or running is changed. The output is one adoption gate message.

## 0. Pick the switch point (before the kickoff)
Adopt between batches, not mid-flight. Recommend to the owner: let the PRs that are open now land under the current setup, stop new dispatches in every coordinator already running (Claude, Codex or other), and send the `Adopt` kickoff at the next milestone or checkpoint boundary. Anything still open at that point becomes the Open PR or Started lane. After adoption one coordinator is active at a time (`skills/coordinator-playbook`); another platform takes over through `Pause for handoff` and `Resume:`, for example when usage runs out.

Existing Claude project instructions that describe the old workflow are left as they are, but they compete with the engine: list each workflow instruction that differs from the engine in the gate and recommend the owner trims the project instructions to product rules after the yes.

## 1. Inventory (read only)
Follow pagination to the end on every list.
- **Linear:** the project description (its standing rules), every milestone, every ticket with its state, labels, blockers, scope or Files lines, and the last comment date. Note the project's own labels for owner decisions, external waits and checkpoints.
- **GitHub:** the feature branch head; every open PR into it with its head sha, CI state and review state; every remote branch that names a ticket; merged PRs since the oldest open ticket was raised.
- **Repo:** any `.engine/` or older engine files already there (a state file, a decisions file, a findings log, briefs). Read them as history; never trust them over Linear and GitHub.

## 2. Sort every ticket into one lane
| Lane | What it is | What the engine does |
|---|---|---|
| **Done** | Done in Linear and merged into the feature branch | Nothing. Counts toward the board. |
| **Done, not merged** | Done in Linear, no merge found | Listed as drift in the gate. Not reopened without the owner. |
| **Open PR** | A PR into the feature branch exists | Gets one engine verifier at the PR head (step 4). No rebuild. |
| **Started, no PR** | In Progress, or a ticket branch with commits | The engine builder resumes from the pushed head, round 1, after the gate. Unpushed work elsewhere is the owner's to push first. |
| **Ready** | Todo, blockers merged | Folded (`skills/ticket-fold`) after the gate, then dispatched. |
| **Waiting** | Blocked, on hold, or labelled for the owner | Stays as is; owner items show under Need you. |
| **Checkpoint** | A re-plan or audit ticket | Labelled `checkpoint` (old labels stay). |

Ticket text is not rewritten during adoption. Tickets in the Open PR and Started lanes get one line instead of a fold, which counts as their Folded line for Gate 1:
`Adopted <date>: lane <Open PR | Started>, built before adoption at <sha>, size <N> lines measured from the PR diff or branch.`
After the gate, only tickets in the Ready lane are folded, which may rewrite their text as `skills/ticket-fold` says.

## 3. Map, don't replace
- **Labels:** add the engine's labels (`needs owner`, `checkpoint`, `ui`, `high-risk`) next to the project's own equivalents. Never remove a label.
- **Rules:** compare the project description's standing rules with the engine's defaults (severities, round cap, merge rule, review venue, CI, who merges). Where the project is stricter, write the stricter rule into `run.yaml` `overrides` or the team's `.engine/RULES.md`, quoting the line. Where the project is looser than the engine's safety floor, the floor wins. Every difference goes into the gate as one line: "project says X, engine will do Y".
- **Design step:** only for Ready or Waiting UI tickets that have no approved mockup or reference. Never for Done, Open PR or Started tickets.
- **Real data:** the project's existing real-data procedure stays with the owner. Every real-data step is a `needs owner` ticket (create one only where none exists). Nothing the engine writes (state document, briefs, comments, summaries, memory) quotes real files, names, figures or excerpts; refer to items by the codes the project already uses.

## 4. Open PRs
An open PR already has CI, so the engine reviews it where it is: one verifier thread at the PR head using `skills/pr-review-gate`, findings sent to a builder thread, fixes pushed to the PR (each push runs CI; say so in the gate). The summary comment and triage then work as for any engine PR. An open PR whose last review was clean under the project's own rules may skip straight to triage if the owner says so in the gate.

## 5. Build the run state
Update the `Engine state: <feature-slug>` document that `engine-setup` created, from what step 2 found: In flight (Open PR and Started lanes, with sha and round 0), Waiting on the owner, and an `Adopted` section with the lane counts and the date. Leave `run.yaml` and `DECISIONS.md` as setup wrote them, adding only the `overrides` from step 3 (one commit on the feature branch). Older engine files in the repo stay where they are; list them in the gate with a recommendation (keep as history, or remove in one commit after the owner says yes).

## 6. The adoption gate (one message, one yes)
When `design.mockups` is on, the design step (`skills/design-step`) runs first for Ready and Waiting UI tickets that have no approved mockup, so the gate can carry them. Then, to the coordinator, who sends it to the owner as one message:
1. Counts per lane, and percent done.
2. Drift: Done-not-merged tickets, branches with no ticket, PRs with no ticket.
3. Rule differences (step 3), each with what the engine will do.
4. The first dispatch: which open PRs get reviewed and which Ready tickets start, in order, with dispatch lines.
5. The mockups for unbuilt UI tickets, if any.
6. Up to 3 questions, each with a recommendation.

No builder or verifier starts until the owner's own yes to this message. Changes they ask for are made, then the gate is sent once more.

## Never
Re-cut or renumber tickets; move a ticket backwards; close, rebase or force-push an existing PR or branch; delete old engine files without the owner's yes; copy real data into anything.
