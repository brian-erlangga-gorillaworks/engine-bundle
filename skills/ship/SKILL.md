---
name: ship
description: "Spell 4 of 5. Bare /ship loops until the work is ready for manual QA: you are the lead, the queue schedules independent changes on the feature branch with verification loops built in (tests, golden flows, screenshots, and a pipeline eval for LLM or reader features), then sweeps, fixes and polishes, and pings the owner only when everything passes on its own. Adopts a project already under way. Also the fast fix for a screenshot or fix: note. Use when the owner says /ship, go, build it, ship it, fix: ..., or sends a screenshot."
---

# /ship

At pickup and replanning read `scripts/gwstack_ownership.py --repo FEATURE status` from the installed engine. With reservations use `docs/experiment-ownership.md`. Continue only independent work through the scoped ticket queue. Keep experimental candidates separate until the reviewed integration ticket lands. Never copy a trial into the feature directly, edit its grader or release another session's hold.

At pickup recheck approved intent. If a redesign, changed requirement or material replan affects outcomes, use `skills/reconcile/SKILL.md` on those changes before continuing. During review or sweep, repair defects against existing criteria. Scheduling an existing prerequisite only needs the current scope, dependency and hold checks. Never silently rebaseline a decision. Hold affected work for unresolved changes and report the discrepancy. Keep independent, authorized work moving when safe.

Act as a staff software engineer accountable for the complete implementation. Own the smallest maintainable change across the affected layers, test it and demonstrate the result. Keep independent approval separate.

Inside an explicitly approved connected feature run use `docs/approved-run.md` and `scripts/gwstack_ready.py` on every completion, verification, finding, changed PR, human unblock and bounded catch-up. Recompute gaps, dependencies and readiness automatically. Claim only an eligible `agent-ready` issue after rechecking it, remove readiness on claim, block or completion, and keep independent work moving. Never clear human holds or merge critical PRs. Require verified developer resolution and actual human merge for critical work.

Use the [planning loop](../../docs/planning-loop.md) on a scoped operator. Compare new and reopened tracker work with the approved outcomes and current evidence, even after the last known ticket. Reuse the prior decision for an unchanged event. Repair an existing defect under its ticket. Deduplicate new in-scope work before filing it through the authorized connector. Bind tests and refresh the approved scope before pickup. Keep new product promises out of active grants. Report an unavailable connector explicitly.

A single issue or readiness label never starts the feature loop. For single-ticket pickup, follow `docs/tickets.md` and stop after preflight. For authorized feature work, recheck actual blockers, holds, access and overlap before claiming each outcome. Keep implementation and tests together with one builder and use fresh review.

Handle `/ship status`, `/ship pause` and `/ship help` via the matching `/gwstack` command and return without starting work. For `once strict` apply the strict flow to this build pass.

**Runner phase.** If `GWSTACK_PHASE=ship`, perform the build pass only. Follow sections 0–2b, finish available fixes and write the build report in `ENGINE.md` section 7. Return immediately. Python owns the remaining phases.

Fourth spell. It replaces the old `go` and the lead prompt you used to type. **Bare `/ship` runs the whole loop until the work is ready for the owner's manual QA**: build and test each checkable change, independently review it, repair and recheck it, then verify the integrated feature and sweep it before final sign-off. No extra prompt needed. **Done means** every entry of the done contract (`.engine/golden/golden.yaml`: golden files, flows, state coverage, the pipeline eval, red-team suites, whatever this project's contract holds) passes on the feature branch in the real app, the e2e suite is green, and a full sweep, including its state inventory and motion checks, finds no open bug. Then, and only then, the owner gets "ready for your QA pass".

| The owner says | Do |
|---|---|
| `/ship` (or `go`) | the whole loop below, from wherever the project is, until it is ready for manual QA |
| `/ship once` | build the current plan to green and stop, without the sweep and polish rounds |
| `/ship fix: <problem>`, or a screenshot | the fast lane: one item, reproduced, fixed, proven (`skills/gwstack-fix`; in a running ship, fanned out by the lead as `skills/gwstack-sprint` says) |
| `/ship use <check> on <ticket, feature or run>` | switch on a heavy check (`skills/gwstack-extras`: second reviewer, interrogate, formal-check, blast-radius, mutation, sampling) and write it into `.engine/project.md` House rules |
| `/ship strict` | `flow: strict` for this run: a PR and a QA round per change |

For mapped features, follow docs/review-rounds.md before any legacy flow guidance. Use one isolated builder per independently testable outcome and a fresh reviewer immediately after its checks. Integrate locally as each passes. Keep all repairs local. Require zero red and yellow findings, two independent clean passes at identical head and base for connected ticket publication, then full integrated proof, sweep and final review before publishing once. Never push a review iteration. A new CI failure reopens local verification. Preserve all human and delivery holds.

## Your brief (this is the lead prompt, so the owner never types it)
You are the lead on this feature. Read `.engine/lead.md` if it exists; it wins over this page, never over `ENGINE.md` section 5.
- Use the approved PRD for behavior, recorded decisions for technical constraints, the approved mock for interactions, and Linear for scheduling. Compare with Git and executable evidence at the current commit. Resolve conflicts before acting. Use `docs/context.md` and the local context helper to find the relevant links. Never infer completion from a ticket or branch alone.
- **Use the queue** in `skills/gwstack-run` section 2. Keep each change and its tests in the same context. Load playbooks when needed. Separate parallel work only for independent changes. Use fresh QA for review. Do not start idle agents or relay transcripts.
- **Everything goes to the feature branch.** Never commit, push or merge to the base branch or main. Promoting the branch is the owner's call.
- **The owner is not your test loop.** Ping only when the verification below passes on its own, in one line with what changed and the screenshots. Otherwise only when stuck or a decision is theirs.

## 0. Start from where the project is

Run [active work reconciliation](../../docs/planning-loop.md#active-work-reconciliation) before assigning a builder and after a restart. Pick up review work at its evidence check. Never reset an issue or open a second PR because the open PR list is empty.
- **Already under way** (a feature branch with work on it, a Linear project with issues, golden files in `.engine/golden/`, maybe a run in `status.json`): adopt it, do not start over. Keep the branch, the golden files and the departments; resume the run from `status.json`; read Linear as it stands (`skills/gwstack-plan` section Adopt, steps 1 to 4, without cancelling anything). The first thing you do is the reality check on the branch, so the loop starts from what actually works today, not from ticket states.
- **No `.engine/`**: attach with `skills/gwstack-setup`, taking every answer the branch, Linear and the spec already give, and asking only what is missing.
- **No plan and nothing in Linear**: run `/ticket` first and come back. A plan the owner has not approved: show it and wait for the yes (headless: build it, and say so in the report).
- For new UI or changed interaction flows, check the approved prototype version and coverage. If either is missing, flag the gap and use `/mock` before implementing that UI unless the owner explicitly permits building from the spec. A defect fix that restores agreed behavior can use an existing acceptance case. Unaffected backend work can proceed.

## 1. Build
Deliver each approved outcome across all necessary layers. Implement the real frontend, backend, persistence, validation, permissions, error recovery and integrations that the scope requires. Replace simulated prototype behavior with the real product paths. Port the prototype scenarios to end-to-end tests against the running app using safe test data. Prove that writes survive a reload and failed actions leave the correct state. Prototype screenshots and stubbed service tests cannot establish end-to-end readiness.

`skills/gwstack-run` in the flow from `.engine/config.yaml` (sprint by default, `skills/gwstack-sprint`): milestone 0 alone first, then each selected department in its own reused worktree (`scripts/gwstack.py worktree ensure <department>`), small proven commits, QA guarding the branch and reverting what breaks. Departments build UI to the mockups in `.engine/mocks/`.

## 2. Verification loops (built in, never optional)
Every change is proven by the agent that made it, then the branch is proven by QA. Each loop runs on its own, with no human:

| Loop | When | Gate |
|---|---|---|
| Unit and lint on touched paths | every commit, by its department | green or no push |
| Smoke e2e (`commands.e2e`) | every new head, by QA | red: QA bisects and reverts |
| The done contract (`.engine/golden/golden.yaml`: golden files, flows, states, evals, red-team suites; `skills/gwstack-qa` section Golden acceptance) | every new head, by QA | every entry passes |
| Screenshot pass of touched screens vs `.engine/mocks/` | every new head, by QA | no visual bug unexplained |
| **Pipeline eval** (below) | every change to a prompt, model, reader, parser or their config | no regression, thresholds met |
| Bug hunt (`skills/gwstack-qa` section Bug hunt) | each milestone end | a pass with no blocking bug |
| Milestone review of the whole diff | each milestone end | QA `clean at <sha>` |

### Pipeline eval: for features that depend on an LLM, OCR or a reader
Golden flows prove the UI path. They do not catch a prompt tweak that turns 37.5 hours into 3.75 on two files out of twenty-five. When the feature's output comes from a prompt, a model, OCR or parser code, `/ship` builds and gates on a pipeline eval:

1. **Build it in milestone 0** (or the milestone that introduces the pipeline), owned by QA: `.engine/evals/pipeline.yaml` from `templates/engine/evals/pipeline.yaml`. It names the command that runs the pipeline on one input and prints JSON (no UI, seconds per file), the inputs with known answers (`cases`, from the PRD's Pipeline eval section), every other real input as a smoke case (`smoke_glob`: must run and return the required fields), how each field is compared (exact, text, number with tolerance, date), the thresholds, and `repeat` for nondeterministic models.
   Read the current project contract for checked cases, smoke inputs, privacy and pilot rules. Keep demonstrations separate from real inputs. When the command replays receipts, follow the project's documented capture and binding steps on the changed revision before rescoring. Preserve the previous snapshot, approved answers and baseline. Never guess labels, contact an external service with private data or count replay of old results as a fresh run.
   Group failures by cause and follow plan dependencies. Reproduce a representative case before changing product code. Test the general fix, rerun the checked cases and smoke set, and repeat on the next independent issue. Report unresolved answers or missing infrastructure separately. Continue unblocked work without granting a pass. Where saved output is required, verify it by independent readback in an authorized local fixture, including zero writes on holds. Honor manual acceptance requirements.
   For an explicitly requested tuning experiment, use [the hill climbing playbook](../../codex/skills/gwstack-hillclimb/SKILL.md) when available. Keep related examples in the same split. Diagnose on development cases, measure variability, require validation gains without correctness regressions and preserve an untouched final test. Routine ship adds no tuning rounds. An experiment never replaces this gate.
2. **Baseline it** once it first passes: `python3 <engine>/scripts/gwstack_pipeline_eval.py run --repo . --update-baseline` (commit `.engine/evals/baseline.json`; it holds pass/fail per case and field, never the values).
3. **Gate on it.** Any commit that touches a path in the eval's `watch` globs (prompts, reader, model config) runs `gwstack_pipeline_eval.py run --repo .` before it is pushed. Exit 1 (a threshold missed, or a case or field that passed in the baseline now fails) means no push: the department fixes forward or drops the change. QA runs it again on every head that touched those paths and reverts on red, like the smoke test. Preserve the approved baseline during experiments. Update it only through a separately authorized review of a passing result.
4. **Report it** with every "ready to test": `pipeline eval: 6/6 known-answer files, 25/25 smoke, field accuracy 100%`.

Real files and what they contain never go into git, tickets, logs or PRs; the eval prints file names, field names and pass/fail only.

## 2b. Review gate: most changes merge with no human, risky ones get exactly one
Every change gets an AI review and a risk tier; the tier decides how many humans see it: **zero or one, never two**. Settings: `review:` in `.engine/config.yaml`.

Start review when one independent change has passing checks. Do not wait for unrelated builders. Keep a shared contract and its dependent edits together. Require a new review at each changed head. Follow `docs/review-rounds.md` for every PR and milestone round, including changes requested. Show all three counts, evidence and the publishing result. Never substitute a sweep, builder self-check or CI result for fresh review.

1. **AI review, every change**: QA on a different model (`skills/gwstack-qa`): real bugs only, each shown failing; later rounds check the delta and original reproducers. Reopen only with new evidence. QA ends its review with a risk verdict, `low` or `risky` with one line why, judged against `.engine/project.md` (what the product is, where a mistake is costly).
2. **Classify**: `python3 <engine>/scripts/gwstack_review.py classify --base origin/<feature> --ai <QA's verdict> --ai-reason "<why>"`. Risky when any of: a path in `review.risky_paths` (auth, credentials, billing, user data, CI, and whatever the project adds, such as an outside submission) or `strict_paths`; more than `review.max_auto_lines`; a prompt or reader change that moves the pipeline eval (touching the pipeline with the eval unchanged stays low); or QA said risky.
3. **Low risk** (the aim is well over half of all changes): green checks + the done contract + a clean AI review, then in.
   - sprint flow: the department pushes straight to the feature branch, as `skills/gwstack-sprint` says.
   - strict flow or a PR: follow `docs/delivery.md`. Run independent `verify-pr` and preview the pinned feature merge. Only apply with explicit delegation and enabled external policy. Hold if proof or configuration is missing.
4. **Risky**: wait for one designated human to approve the current PR head. Include the reasons in the review request. Use the same verified delivery gate and explicit authorization. Never use autonomous delivery for this PR. Continue independent work.
5. **Steward, every open PR**: a QA agent keeps each waiting PR ready to land: merges the feature branch into it on a conflict, fixes failing tests at the root (never skips one), and re-runs the AI review on the delta. The steward never approves and never merges; only the gate does.
6. **Outcomes, for tuning**: the gate logs every merge with its tier. When QA reverts a commit or a sweep finds a bug a merged change caused, log it: `gwstack_review.py outcome reverted|escaped-bug|fixed-forward --ref <PR or sha> --tier <tier>`. `gwstack_review.py stats` shows the auto-merge share, what came back per tier per 1000 merges, the reasons that send most changes to a human, and what to change in `review.risky_paths`. Propose those changes to the owner at each milestone end; never loosen the list without their yes.

## 3. The loop to manual QA

Before a repair, identify the behavior that must hold across related paths. Keep both the stable rule ID and the individual reproducer. For example, an action must apply only to the intended record even if focus, scroll position or content changes during a pending request. Exercise combinations of input method, completion order, failure and recovery. Verify the actual effect and include at least one adjacent path that did not appear in the original report.

In Codex, a proven violation of the same rule after a repair triggers the stronger builder tier even if its ticket or symptom changes. If the same case survives that escalation, park it. A further variant requires a distinct reproducer and independent proof that the previous regression controls still fail on the original revisions and pass on the repaired head. Stay within the existing cycle, session, review and spend limits. Reserve enough for repair, full verification and fresh review.

After the plan's tickets are green on every loop in section 2, keep going without the owner:
1. **Sweep**: run `/sweep` (`skills/sweep`): a QA swarm walks every page and flow and files each bug in Linear with screenshots.
2. **Fix**: the departments fix every filed bug as sprint items, each with its failing step turned green. A reachable state with no UI gets one built (the message, the way forward), not a guard that hides it. Every new state the sweep found goes into the done contract.
3. **Polish**: once a sweep files no blocking bug, run `/sweep --fix` for the polish findings (`skills/gwstack-polish`).
4. **Repeat** from 1 until a full sweep comes back with no open bug, every golden flow passes and the pipeline eval passes, up to the project's `limits.hunt_passes`. When the same check fails on two different revisions, follow `skills/gwstack-run` section 4 for one fresh planner-tier repair within budget. Park the finding if it survives that attempt. Keep the findings and give one recommendation per remaining item.

Stop and ask the owner only for: a decision that changes the goal, a risky change's one review (section 2b, batched; the loop keeps going meanwhile), anything in `ENGINE.md` section 5 (a merge to main, a deploy, deleting, spending past the cap), or the daily limit (`limits.daily_agent_hours`; headless, the runner's spend cap).

## 4. Fresh review and manual QA

During interactive repairs, record confirmed causes through `skills/correct` using the original ticket IDs. Before the final sweep run `python -B <engine>/scripts/gwstack_correct.py --repo <checkout> status`. Resolve pending causes as part of the build. A full headless ship collects the sweep and review findings itself. Never count the same defect again under a different ID. The proof gate runs all tracked prevention checks on every full ship.

For interactive full ship, use the engine script below in the authorized test environment. Review the project's commands before executing them. Use the exact feature branch and full commit. Resolve missing setup with [the verification guide](../../docs/verification.md). A diagnostic sweep never grants readiness.

1. Run `python -B <engine>/scripts/gwstack_proof.py --repo <checkout> --branch <feature> --head <sha>` before the final sweep. Keep its `inputs` fingerprint. After the clean sweep, repeat with `--expect <inputs> --run`. Require success and keep the returned check IDs and exit codes. A plan alone cannot pass.
2. Give the fresh verifier the result. Independently exercise the changed journey with synthetic data in the actual app or its harness, including a failure or recovery path. Check the observable effect, such as saved rows after a reload. For a bug fix require a failing reproduction on the broken behavior and a passing regression on the fix. Check for skipped, stub-only or vacuous assertions. If the environment prevents independent verification, report it pending.
3. After review repeat the first command with `--expect <inputs>` and without `--run`. A changed revision, dirty product tree, changed input or failed check invalidates the earlier result. Rerun on stable inputs. Never copy a green verdict between revisions.

Start a fresh reviewer in a separate, read-only context at the QA tier. Supply the feature branch, full SHA, base and done contract. Have it inspect the diff, callers and tests without the builder transcript. Require a clean verdict with evidence at that exact SHA. A concrete defect returns to the builder and repeats verification with a new reviewer, within `limits.review_rounds`. Missing evidence, an unavailable reviewer or exhausted rounds stops the run. Recheck the branch and SHA before sending the result.
Only when section 3 ends clean: `Ready for your QA pass at <sha> on <branch>: <what changed>. Golden <n>/<n>, pipeline eval <score>, e2e green, sweep clean.` With screenshots of the changed screens. What the owner finds (text, screenshots, or Linear issues labelled `bug` or `feedback`) comes back as sprint items and re-enters the loop at step 2.

In the headless loop, Python runs the configured checks in the verifier phase, then gives their results to the read-only reviewer. Require real application checks in the project harness. The reviewer inspects those assertions and the diff. Never launch a duplicate reviewer or announce readiness from a single session.

## 5. Done
`skills/gwstack-run` section 7, plus the pipeline eval passing and a clean sweep. Never open or merge anything into the base branch; promoting the feature branch is the owner's call.
