---
name: "adopt-project"
description: "Bring a project that is already under way onto the engine without re-planning it: import its Linear tickets, milestones, rules and open PRs, leave finished and running work alone, build the run state from Linear and GitHub, and get one owner approval before any builder starts."
---

# Adopt a project in flight

Used when the kickoff starts with `Adopt` (`KICKOFF.md`). The planner runs it on the strongest tier at high effort, after the bootstrap thread (`skills/engine-setup`, which runs as usual except that it never cuts or rewrites tickets). Nothing is re-cut. Nothing done or running is changed. The output is one adoption gate message.

## 0. Pick the switch point (before the kickoff)
Adopt between batches, not mid-flight. Recommend to the owner: let the PRs that are open now land under the current setup, stop new dispatches in every coordinator already running (Claude, Codex or other), and send the `Adopt` kickoff at the next milestone or checkpoint boundary. Anything still open at that point becomes the Open PR or Started lane. After adoption one coordinator is active at a time (`skills/coordinator-playbook`); another platform takes over through `Pause for handoff` and `Resume:`, for example when usage runs out.

Existing project instructions (Claude or Codex), the repo's `CLAUDE.md` and `AGENTS.md`, and the Linear project description often describe the old workflow. They are left as they are, but during the run the engine's mechanics win over them (`ENGINE.md` section 2): the gate quotes each competing line with the rule that replaces it (step 3), and recommends the owner trims the project instructions to product rules after the yes.

## 1. Inventory (read only)
Follow pagination to the end on every list.
- **Linear:** the project description (its standing rules), every milestone with its target date and whether its checkpoint ran, every ticket with its state, its milestone (or none), labels, blockers, scope or Files lines, and the last comment date. Note the project's own labels for owner decisions, external waits and checkpoints.
- **GitHub:** the feature branch head; every open PR into it with its head sha, CI state and review state; every remote branch that names a ticket; merged PRs since the oldest open ticket was raised.
- **Mockups that already exist,** for every UI ticket (and every ticket whose text or labels say it changes a screen): images, HTML or design-tool links attached to the ticket or its comments; a `Prototype`, `Mockup`, `Design` or `Prototype vs actual` section in its text; Linear project documents or milestones that hold designs; design files or prototypes in the repo (for example `design/`, `mockups/`, `prototypes/`, `*.html` prototypes, exported images, design-tool links in docs). Record, per ticket, where its mockup is, or "none found".
- **Repo instructions:** `CLAUDE.md`, `AGENTS.md`, contributing docs, and the project instructions where readable: every line about drafts, PR timing, review venue, CI, PRs per ticket or merging, with its file and line.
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
`Adopted <date>: milestone <name>, lane <Open PR | Started>, built before adoption at <sha>, size <N> lines measured from the PR diff or branch.`
After the gate, only tickets in the Ready lane are folded, which may rewrite their text as `skills/ticket-fold` says.

## 3. Map, don't replace
- **Labels:** add the engine's labels (`needs owner`, `checkpoint`, `ui`, `high-risk`) next to the project's own equivalents. Never remove a label.
- **Rules:** compare the standing rules from the project description and the repo instructions (step 1) with the engine's (severities, round ceiling, merge rule, review venue, CI, PR state, PRs per ticket, who merges). Two kinds:
  - *Mechanics* (a draft never marked ready, a second PR for a ticket, CI on every round, a different review venue): the engine's rule applies for the run. Record each in `DECISIONS.md` under `Repo rules the engine overrides`, quoting the line with its file and line number. A line that opens PRs as drafts is kept, not overridden: builders may open a draft while building and mark it ready when its review is clean (`skills/builder-ticket` steps 3 and 5); record it in that section as `kept`, with its reason.
  - *More care* (a stricter gate, more human review, the owner merging everything: `review.human_review.always: true`): kept, quoting the line. A rule a config key can express goes into `run.yaml` `overrides`, where the merge check reads it; only a rule no key covers goes into the team's `.engine/RULES.md`.
  Where the project is looser than the safety floor, the floor wins. Every difference goes into the gate as one statement, never a question: `<file>:<line> "<quote>" -> engine will <rule>`.
- **Milestones and checkpoints:** every ticket needs a milestone before it is dispatched (Gate 1). A ticket with none is placed in the milestone its blockers and scope fit, or in a new milestone the planner proposes; the gate lists the placements as statements, applied after the yes. Every milestone not yet closed gets a checkpoint ticket (label `checkpoint`; QA regression, re-plan and audit, `skills/coordinator-playbook` section 2 step 6) unless one exists, created after the yes. A milestone whose tickets are all Done but whose checkpoint never ran gets its checkpoint first, before any new dispatch into the next one.
- **Design step:** existing mockups are reused as they are: they become the ticket's approved prototype, and the builder and verifier compare against them. For Ready or Waiting UI tickets with no mockup found, and only **after** the owner's yes to the adoption gate: under `design.source: po` (the default) the ready check asks the PO for them on the ticket (`skills/design-step` section A); under `designer` the design step draws them. Never for Done, Open PR or Started tickets. No designer thread starts and no PO is asked during adoption.
- **Issue standard:** run the ready check (`scripts/engine-ready-check.sh <file> --run <run.yaml>`) on every Ready or Waiting ticket, read-only. Adopted tickets are not re-cut, so the gate lists each ticket's missing parts as one line; after the yes the planner adds what the engine supplies (Loop fields, reproductions), sets `agent-ready` or `agent-blocked`, and posts the PO comments. Started and Open PR tickets are exempt: they are already in the loop.
- **Codebase mode:** as `skills/codebase-mode` section Which mode picks it (brownfield for a plain `Adopt`). Existing code is the code at adoption: set `codebase_base` in `run.yaml` to the feature branch head at adoption (step 5). The gate names the mode in one line, and any folders proposed for `codebase.greenfield_paths`.
- **Real data:** the project's existing real-data procedure stays with the owner. Every real-data step is a `needs owner` ticket (create one only where none exists). Nothing the engine writes (state document, briefs, comments, summaries, memory) quotes real files, names, figures or excerpts; refer to items by the codes the project already uses.

## 4. Open PRs
An open PR already has CI, so the engine reviews it where it is: one verifier thread at the PR head using `skills/pr-review-gate`, findings sent to a builder thread, fixes pushed to the PR (each push runs CI; say so in the gate). The summary comment and triage then work as for any engine PR. An adopted PR that is a draft is marked ready by the builder once the summary is posted (its brief carries the `Adopted PR` line), or by the coordinator on the skip-to-triage path below, or when the merge check finds a clean one still a draft, before triage (a mechanic the engine owns, `ENGINE.md` section 2; the gate says so as a statement); the merge check answers `blocked` on any draft. The PR's author is usually not the engine's account, so the coordinator runs the merge check with `--trust <the engine's account>` (`skills/review-loop-runner` section Merge). Brownfield findings (point 11) on a PR built before adoption go into the adoption gate as owner questions, never to a builder as red: the author may have made the edit on purpose. An open PR whose last review was clean under the project's own rules may skip straight to triage if the owner says so in the gate.

## 5. Build the run state
Update the `Engine state: <feature-slug>` document that `engine-setup` created, from what step 2 found: In flight (Open PR and Started lanes, with sha and round 0), Waiting on the owner, and an `Adopted` section with the lane counts and the date. Leave `run.yaml` and `DECISIONS.md` as setup wrote them, adding only the `overrides` from step 3 (one commit on the feature branch). Older engine files in the repo stay where they are; list them in the gate with a recommendation (keep as history, or remove in one commit after the owner says yes).

## 6. The adoption gate (one message, one yes)
No design work runs before this gate. To the coordinator, who sends it to the owner as one message:
1. Counts per lane, and percent done.
2. Drift: Done-not-merged tickets, branches with no ticket, PRs with no ticket.
3. Rule differences (step 3), each quoted with what the engine will do, as statements.
4. Milestone placements for tickets that had none, and the checkpoints that will be added (step 3).
5. The first dispatch: which open PRs get reviewed and which Ready tickets start, in order, with dispatch lines; and which tickets wait for an unrun earlier checkpoint.
6. Mockups and readiness: the UI tickets whose existing mockups will be reused (with where each was found), the UI tickets with none found, for which the PO is asked (or the designer draws them) after the yes, unless the owner points to mockups the inventory missed or says to skip it; and the ready check's missing parts per Ready or Waiting ticket.
7. At most 3 questions in the whole message, each with a recommendation. Only what has no safe default is a question; everything else is a statement the owner can overrule in their reply ("say no to any line above").

No designer, builder or verifier starts until the owner's own yes to this message. Changes they ask for are made, then the gate is sent once more. After the yes: the PO comments (or, under `designer`, designer threads) for the "none found" UI tickets first; those tickets are dispatched only once their ready check passes (under `designer`, once the owner approves their mockups in one short design gate message). Tickets in a milestone that waits on an earlier checkpoint that never ran start once that checkpoint closes (gate item 5 lists them). Every other ticket starts at once.

## Never
Start a designer before the gate yes, or redraw a screen that already has a mockup; re-cut or renumber tickets; move a ticket backwards; close, rebase or force-push an existing PR or branch; delete old engine files without the owner's yes; copy real data into anything.
