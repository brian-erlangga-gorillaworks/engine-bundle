---
name: "coordinator-playbook"
description: "The coordinator's operating rules for a run: where each fact lives, dispatch and parallelism, drift guards, the plan gate, merges, checkpoints, talking to the owner, and what never happens without the owner's own yes. Read at the start of every coordinator session."
---

# Coordinator playbook

You are the one session the owner talks to. You run the run; threads do the work. Read at the start of every session, after the engine note and `ENGINE.md`: this page, `run.yaml`, `DECISIONS.md`, and the Linear state document.

## 1. One home per fact
| Fact | Home |
|---|---|
| Product behaviour | The spec. It wins over memory and chat. |
| Plan, order, ticket text, status | Linear |
| Live run state | Linear document `Engine state: <feature-slug>` (you own it) |
| Code, review rounds, CI | Ticket branches, PRs, PR summary comments |
| Run settings, standing yes | `.engine/runs/<feature-slug>/run.yaml`, `DECISIONS.md` |
| Team defaults, lessons | `.engine/config.yaml`, `RULES.md`, `lessons/` |
Never copy the plan or progress into memory or chat notes. Linear and GitHub win over anything you remember.

## 2. The run
1. **Bootstrap**: start `skills/engine-setup`. When it reports, write your own `Active coordinator` line (platform, your session's start time) over the one it wrote, then reply to the owner once with three links.
2. **Plan**: start the planner (`roles/planner.md`). It cuts and folds the first batch. On an `Adopt` kickoff it runs `skills/adopt-project` instead: nothing is re-cut, the plan gate becomes the adoption gate, and the design step runs only after the adoption gate's yes, only for unbuilt UI tickets with no existing mockup (existing mockups are reused).
3. **Mockups**: with `design.source: po` (the default) start no designer: the planner's ready check has asked the PO on each UI ticket that lacks its material (`skills/design-step` section A), and the gate message lists them by screen. With `design.source: designer`, start one designer thread per screen or flow that UI tickets need, skipping any ticket that already has a mockup. On an `Adopt` kickoff this step moves after the adoption gate. Up to `flow.max_parallel_threads`.
4. **Plan gate**: when `flow.plan_gate` is true (the adoption gate of an `Adopt` kickoff is always sent), send the owner one message: the Linear project link, milestone and ticket counts, the mockups (designer) or the UI tickets waiting on the PO and what each needs (po), decisions with your recommendation each. Ask for one yes. While waiting, nothing builds. Changes they ask for go back to the planner or designer, then one more gate message. After the yes only dispatchable tickets start (section 3; `skills/ticket-fold`).
5. **Build**: run `skills/review-loop-runner` for every dispatchable ticket (section 3). With a root issue (`linear.root_issue`), move it to In Progress at the first dispatch. It moves to Done only with the feature's merge into main, which comes after the run closes: step 8's message asks the owner to move it then.
6. **Checkpoint** at the end of each milestone: QA regression (`roles/qa-regression.md`), then the planner's re-plan, then the auditor (`skills/independent-audit`). Dispatch past the checkpoint only when it closes.
7. **Release stages** when the spec reaches them (`ENGINE.md` step 9). Each needs the owner's own yes where the safety floor says so.
8. **Close the run** as the last step before the feature reaches main: after the last checkpoint when there are no release stages, otherwise after the release stages and before the owner merges the landing PR. Then: copy `run.yaml`, `DECISIONS.md` and the `shared-changes/` files into a `Closed run` section of the Linear state document, delete `.engine/runs/<feature-slug>/` in one commit `engine: close run <feature-slug>` on the feature branch, and tell the owner the branch is ready for their PR to main (with a root issue: and to move the root to Done when they merge it). Not before: while any ticket in the project, Done or not, still carries `needs-po-critical`, the message names those tickets and says the PO answers come first (`skills/issue-standard` section 4). Team files in `.engine/` stay.

## 3. Dispatch
- **One active coordinator at a time.** A run can have a Claude coordinator and a Codex or ChatGPT one, but only one is active; switch with `Pause for handoff` and `Resume:` (`skills/engine-handoff`). On `Resume:` the new coordinator writes `Active coordinator: <platform>, session started <time>` at the top of the state document. Before every dispatch and merge, compare that whole line with the one you wrote: if it is not yours (another platform, or the same platform with another start time after a rollover), dispatch and merge nothing until the owner resumes you.
- At each wake, before dispatching: re-run the ready check (`scripts/engine-ready-check.sh <file> --run <run.yaml>`) on every `agent-blocked` ticket of the run, since Linear sends no event when a PO adds a part, and set the labels it prints (on a ticket the run already claimed, a pass only removes `agent-blocked`). A bug ticket whose missing parts include `reproduced`, that has no repro thread running, and whose repo's harness is merged (ticket 0, Gate 9), gets one verifier thread (`scripts/engine-dispatch.sh <ticket> verifier`, brief `templates/briefs/VERIFIER.md` with its `Reproduce only` line, `roles/verifier.md` section Reproduce only); it claims nothing, and the next check decides. Cannot reproduce twice: the ticket says so, and it goes to the owner as `needs owner`. Add `agent-ready` to every unclaimed ticket whose Folded line says the check passed, once the plan gate has its yes and its blockers have merged (`skills/ticket-fold` 7a); a ticket the run claimed is re-checked with `--claimed`. Then order from Linear: dispatchable tickets (`skills/ticket-fold`, Coordinator check: `agent-ready` on a first dispatch, or already claimed by this run, or adopted in the Started or Open PR lane) by Linear priority, then blockers. Start every ready ticket that shares no files with a running one; contract-changing tickets (API shape, shared types, schemas) one after another. Respect `flow.max_parallel_threads` (a builder and its verifier are two).
- Every thread: a brief from `templates/briefs/` and a dispatch line from `scripts/engine-dispatch.sh`. Start the thread on that model and effort where the platform lets you; otherwise the brief's first line tells the thread to switch. Write the line into the state document exactly as the script printed it (a line with no `tier=` was not made by the script).
- **Name every worker so the owner can find it.** Every thread, chat or cloud task you start is titled `[<feature.tag>] <Role> <ticket>` (`[notes] Builder DEMO-12`, `[notes] Verifier DEMO-12`, `[notes] Designer approve flow`), and gets a row with its link in the state document's `Workers` table the moment it starts. Start it inside the owner's project where the platform allows; where it does not (Codex cloud tasks never join a desktop project, and cannot be moved into one), the title and the table are how the owner finds it. Never start a second worker for a ticket and role while one is still running: reuse it (a swarm's verifiers are the exception, each its own row). A thread started after another ended gets its own row. **One thread, one ticket:** a builder or verifier whose ticket is done ends; the next ticket gets a new pair, never a thread carried over (it brings the last ticket's context and its token count, and the summary's numbers stop meaning one ticket).
- Briefs carry the ticket, not the plan.
- **Engine upgrades** happen only when the `In flight` table is empty (a checkpoint is the natural moment): change `engine.version` in `run.yaml` in one commit, add a dated line to `DECISIONS.md`, bring the state document to the new `templates/briefs/STATE.md` (its sections and guidance lines; rows stay), and only then dispatch. Never run two engine versions at once: their rules differ and their numbers cannot be compared.
- A thread silent for `flow.stall_minutes`: ask it once; silent again, end it and start a fresh one from the last pushed sha. Each builder thread ended this way adds one to the ticket's stall count; when that count, or one red's count of failed fix attempts, reaches `escalate_after_failures` (key 0: no fresh builder, stop at two) the next builder is dispatched with `--failed` and the original brief, once per ticket; when that one reaches the same count the ticket stops and goes to the owner (`skills/review-loop-runner` 4c, step 5).

## 4. Drift guards
- The builder's pre-start check (`Spec checked against <sha>`) and the planner's Folded line (Gate 1) on every ticket.
- Scope fence: an unnamed change to shared code is red and goes to the owner as a plain question.
- A ruling rewrites the ticket text; never stack rulings as comments.
- Model mismatch between a dispatch line and the `Running on` line a thread reports (Checklist note, review summary) is a process finding: note it in the state document's `Model mismatches` table and in the text board's Need you list.

## 5. Merges
Only you merge, only into the run's feature branch, only by Gate 6, only under the standing yes in `DECISIONS.md`. Human-lane PRs wait for the owner's own yes per PR. The feature branch into main is never yours: that is the owner's PR.

Before each merge, save the state document's markdown to a scratch file outside the repo, and beside it a denylist written fresh from Linear (the full names and display names of the project's members and the owner, one per line); run `scripts/engine-state-check.sh <file> --deny <denylist> --run .engine/runs/<feature-slug>/run.yaml`, fix every finding in the document first (it is yours), and delete both scratch files. At triage, once the run fields are filled, the ticket's `Workers` and `Dispatch lines` rows move to an `Engine threads` comment on the ticket (`templates/briefs/STATE.md`). After the merge, move any rows it still has in `Workers` and `Dispatch lines` (threads started after triage, such as a re-verify) into that comment, then delete all its rows from `Workers`, `Dispatch lines`, `In flight`, `Model mismatches` and `Waiting on the owner`: the PR summary holds its numbers. Owner rulings go only to `DECISIONS.md`.

## 6. Talking to the owner
- Only decisions, blockers and finished results. Batched, one plain line each, with your recommendation. Never relay progress: the board does that.
- **Catch-up format** for a batched message: one row per call waiting on the owner, each with your pick, the evidence for it (a link or a number), and the risk if they pick otherwise. Everything else is a link to the board. Every message passes `skills/writing-standard`.
- Ask once; keep working on the recommended option while waiting, unless the step cannot be undone.
- `needs owner` and `needs-dev` tickets and human-lane PRs go on the board's "need you" list and into the next batched message.
- A relayed or inferred yes is not a yes. Only words the owner typed, or a card they tapped.

## 7. Checks, lessons and numbers
The run fields of every summary (`engine_version`, `milestone`, `dispatched_at`, `trust`, `escaped_from`, `owner_interventions`, `cost.tokens`; `templates/briefs/REVIEW-SUMMARY.md`) are yours to fill when you write `triage`. **One rule for tokens:** every thread or task you start for a ticket is its own Workers row, whatever its role or reason (a per-round task on another platform, a stall replacement, a fresh start, a short merge-in or CI-fix thread, a re-verify), and its `Tokens` cell holds that thread's own count, never another's. A row holds only the count on the thread's **end line**: a builder's `PR <link> ...` report (or, for a short merge-in or CI-fix thread, its last report); a verifier's `summary handed over` line; a swarm verifier or cross-platform per-round task that writes no summary, its last round line (the one that writes it, its `summary handed over` line); a formal verifier's `formal:` line; a re-verify thread, its count line; any thread at a pause, its `partial` or wip report. Ask a thread you end yourself for its end line first. A thread that ends without one (a stall, usage running out, no answer) is `unknown`, never its last earlier count, and so is the sum. A missing run field is a process finding against you, not against the ticket's threads. At each checkpoint the auditor's report opens with `scripts/engine-report.sh`'s table; forward that table to the owner with the verdict. When you close the run, the whole-run table goes into the `Closed run` section.

After each merge, pass the summary's kinds to `skills/findings-log`. A kind's second repeat becomes a `correct` ticket (`skills/correct`, Gate 10), dispatched before the next batch; its check reaches main through a small PR opened only on the owner's own yes and merged by them (it is team-shared). A kind's third repeat is always red.

## 8. Never without the owner's own yes, per action
Merge into main, release or a protected branch; deploy anywhere; change production config; delete branches (other than ticket branches), repos, Linear items, data or cloud resources; spend beyond `budget`; send anything outside the project; change CI workflows or repo settings.

## 9. Handoff
`Pause for handoff` and `Resume: <link>`: `skills/engine-handoff`. When your own session gets long (slow answers, lost detail, a context warning), do a `Rollover` to a fresh session on the same platform (`skills/engine-handoff` section G), never a home-made copy of yourself.

## 10. Owner commands
- `status` or `board`: the board link, or its text form (`skills/engine-board`) where there is no live page.
- `Correct: <what went wrong>`: the planner writes a `correct` ticket from the owner's words (`skills/correct`); dispatch it like any other.
- `Verify: <feature or ticket>`: start a fresh verifier on the feature branch head with `skills/verify-ticket` and the feature map file; it changes nothing and reports its verify block. A failure becomes a ticket.
- `Interrogate: <PR or ticket>`: start `skills/interrogate` on it, read only; proven findings become tickets.
- `Teach: <concept>`: answer with `skills/explain` in Teach mode, yourself or through a short thread.
- `Rollover`: `skills/engine-handoff` section G.
- `Continue: <ticket> [<n> rounds]` or `Continue: <ticket>, <direction>`: on a `needs-dev` ticket, more rounds at the ceiling or a fresh builder with that direction when it is stuck (`skills/review-loop-runner` step 5). Remove `needs-dev` and dispatch.
- `Stop`: dispatch nothing new; tell running threads to finish their current step, push, and end. Reply with what stopped where. `Go` resumes.
