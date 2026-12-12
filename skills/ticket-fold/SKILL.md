---
name: "ticket-fold"
description: "The dispatch gate: fold a ticket before dispatch by merging stacked rulings into its text, measuring size from source, re-reading its premise against later merges, and writing the Folded line."
---

# Ticket fold (Quality gate 1)

The planner folds; the coordinator checks the line before dispatch. A fold takes minutes and prevents the builder finding the mismatch after a day's work.

## Fold a ticket
1. **Reference.** Fetch the target branch and note its head sha. Note the commit the ticket was raised at.
2. **One text, no stack.** Read the ticket and its comments. Every ruling, add-on and "also" is merged into the ticket text itself. Check none is dropped. Leave one comment: "Re-planned <date>: why". Contradictory lines go to the owner as one plain question with your recommendation.
3. **Premise check.** Run `git log <raised-at>..HEAD -- <files the ticket names>` and read each merge. If a merge already built, fixed or reversed the ticket's Why, stop: re-plan or cancel it.
4. **Size, measured.**
   - New code: estimate from the files named, checked against a prototype diff or the closest existing file.
   - A port: count the real lines from the source (`git show <pin>:<path> | wc -l` per file) and split on that number, never on a guess. A byte-faithful file whose tests import across it may stay whole by the owner's exception.
   - About 400 non-test lines is the target; over 600 is split. List generated files, fixtures, translations and pure moves separately.
   - Split here, never mid-build. A split replaces its ticket: each part gets `Origin: split <ticket>` and a Folded line, the parent's milestone and Linear parent link (the ledger counts such parts as planned, not growth), and the parent closes as Canceled with `Split into: <ids>`, so the plan's count does not double. The parent's blockers go on every part; a ticket the parent blocked is blocked by the part that lands last. Split mid-build (a builder's size stop, a `needs-dev` re-plan): also close the parent's draft PR unmerged, drop its `In flight` row, end its threads, and name the parent's last `wip:` sha in each part that reuses it. A builder's "needs a second PR" is a fold miss: say so in `DECISIONS.md` and re-check the size rule that let it through.
   - One ticket is one PR. Work that needs two PRs (two repos, a migration before its use, a part that must land first) is two tickets with a blocker between them.
4a. **Milestone.** The ticket sits in a Linear milestone, and that milestone has a checkpoint ticket. None: place it (the milestone its blockers and scope fit) before writing the line. An `Intake:` ticket stays out of every milestone (its line says `milestone none: intake`, and its description carries the `Intake:` line `skills/bug-intake` writes).
4b. **Proof runs on.** Name what the done check and live proof run on: the harness, an existing environment, or a setup ticket in the plan (blocking this one). Nothing named and nothing to run on: the ticket is not folded; the planner adds the setup ticket (`skills/idea-to-linear` section 2c), or past `cut.setup_overrun` the owner decides.
5. **Fence and blockers.** The ticket names the exact files it may touch; shared files are named or absent. Blockers are checked as merged, not only marked Done.
6. **Parallel or serial.** State whether it shares files with a running ticket, and whether it changes a shared contract (then it runs alone).
7. **Verify fields.** The `Verify:` level is still right for what the ticket now does (V0 has a reason; V3 has its question). `Shared contract`, `Bug` and `Architect` (yes when it crosses a module boundary, adds a type other modules use, changes a shared contract, or its files cannot be named with confidence: `skills/architect`) are set. The feature map files it touches are named.
7a. **Ready check.** Save the ticket from Linear to a scratch file and run `scripts/engine-ready-check.sh <file> --run <run.yaml>` (`skills/issue-standard` section 3). Fill what the planner supplies (Loop fields, the failing test's name; on a bug the engine found itself, from intake, QA, a fuzz or property run, also the Goal, Acceptance criteria and Done check written from its Expected and Actual, so it never waits on a PO) and run it again; a missing bug reproduction is the coordinator's to start (`skills/coordinator-playbook` section 3b). A blocked result gets `agent-blocked`, loses any `agent-ready`, and gets the comment `--comment` prints (with no PO in `issues.po` and no project lead to pass as `--lead`, the PO's parts go into the plan gate as an owner question instead). A passing result is written in the Folded line, and you add `agent-ready` now when every blocker has merged (the label invites any worker, so a ticket with an unmerged blocker gets it from the coordinator when that blocker merges). The label never waits for the plan gate or for a person: the plan gate holds the first dispatch, not the label (Coordinator check). Never leave a passing ticket unlabelled for the owner to label. On a ticket a run already claimed (a re-fold after `needs-dev`, a split), run the check with `--claimed`: a pass only removes `agent-blocked`. A blocked ticket is still folded; it is not dispatched.
8. **Dispatch fields.** Builder and verifier effort (from `scripts/engine-dispatch.sh`: verifier effort rises on high-risk tickets and over 400 lines, and `models.effort_level: lean` never undoes that) and any owner-hands steps.
9. **Write the line, on the ticket:**
   `Folded <date>: milestone <name>, proof on <harness | environment | ticket id>, ready check <agent-ready | agent-blocked: parts>, no stacked or contradictory lines, size <N> lines measured from <the source PR | the files named>, premise re-read against <raised-at>..<head> (<n> merges, none changes the Why).`

## Greenfield
- Premise check is "n/a because no merges exist". Size is an estimate labelled as one; a no-code ticket writes "no code".
- Ticket 0 builds the harness and, with no app yet, a walking skeleton for it to drive (`skills/verify-harness` step 0); its size counts both.
- Fold only the first batch at plan time; other tickets carry `Not folded yet: fold at <checkpoint id>`.

## Coordinator check before dispatch
- The line exists and no merge since its date touched the ticket's files (`git log <folded-at>..HEAD -- <files>` is empty). Otherwise re-fold.
- The ticket's Linear milestone is set and is the one the line names (an `Intake:` ticket: none, and the line says so). Otherwise no dispatch until the planner fixes it.
- Size N is measured. Over 600: not dispatchable without the owner's exception.
- The line names `proof on <...>`. A Folded line without it (written before v1.9) is stale: re-fold. An `Adopted` line is exempt (`skills/adopt-project`).
- **First dispatch:** the plan gate has its yes (or `flow.plan_gate` is false), every blocker has merged, the ticket carries `agent-ready` (or the owner's override, `skills/issue-standard` section 3, answered `owner-ready`), and the ready check still passes on its text now (a ruling or a new prototype version since the fold can change it). `agent-blocked`: no dispatch; the comment on the ticket says who it waits for. Dispatching claims it, in one Linear update: assignee set to the run's Linear account (the connector's user), In Progress, `agent-ready` removed (and `agent-blocked`, on an owner override) (a worker outside the run then skips it).
- **Exempt from the label:** a ticket this run has already claimed (In Progress with a row in the state document), when the coordinator starts another thread for it: a fresh builder, a `Continue`, a CI-fix or merge-in builder, a resume, a restart after a wait. And an adopted ticket in the Started or Open PR lane (its `Adopted` line counts as folded and ready; `skills/adopt-project`). The exemption covers the label at re-dispatch only; a claimed ticket never gets `agent-ready` again, and while it carries `agent-blocked` it is not re-dispatched. A verifier thread started only to reproduce a bug before its ticket is ready (`skills/coordinator-playbook` section 3b) is not a dispatch of the ticket and claims nothing. A builder that stops because a required part is missing or unusable (`skills/builder-ticket` step 1.4) sends the ticket back: the planner fixes what the engine supplies, and the check's PO comment goes on the ticket for the rest.
- No stacked rulings under the ticket.
- No line, no dispatch: tell the planner in one line and start another ready ticket.

## At a checkpoint
Fold every ticket in the next batch in the same pass. A fold is stale as soon as a merge touches its files.