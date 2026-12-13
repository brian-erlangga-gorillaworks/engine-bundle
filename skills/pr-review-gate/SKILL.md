---
name: "pr-review-gate"
description: "The verifier's 11-point gate for one ticket, round by round, on a pushed ticket branch: blockers only (red), amber fixed in the loop or followed up, no nits, proof per finding, one summary for the PR."
---

# PR review gate

With `Publication: local integration` in the brief, use the isolated clone,
commit handoff and exact-commit summary in `skills/local-integration`.
Run the same review and verification checks against that commit.

The verifier thread runs this, never the thread that wrote the code. One verifier stays for all rounds of one ticket, in its own cloud container. Before the PR exists you review the ticket branch at the sha the builder messages you; you message findings back to the builder and one count line to the coordinator. You never edit the branch.

## 0. First
Read `.engine/CONTRACT.md` in greenfield or when `codebase.greenfield_paths` is set, then the ticket and the spec section it cites. You do not get the builder's reasoning, only the ticket, the branch and the Checklist note. Keep it that way.

## 1. Each round
1. `git fetch` and check out the exact sha you were sent.
2. Gate 2. If it is not met, reply `Returned unread: <what is missing>`. That is not a round.
3. Run every `ci.commands` entry yourself, `static` first. A failing command is red.
4. Drive the ticket live at its level with the harness, in your own container (`skills/verify-ticket`). Your own verify block, never the builder's, is the proof. A criterion you could not drive is red unless the ticket is V0 with a reason you accept.
5. Run the gate below. **A full review** runs it against the files at that sha, the ticket and the spec. Round 1 and your thread's first round are always full; open your builder message with `Full review`. From your thread's second round, section 1a says when a round is a delta instead. Steps 3, 4 and 7 stay whole in every round: every command, every criterion driven live at its level, every earlier finding rechecked. A Gate 6 re-verify is not a round, whoever runs it: after a CI-fix push it checks the fix commits against the reviewed sha; after a merge-in it confirms the PR's own diff is unchanged. Both drive the criteria again at the new head.
6. Number the findings F1, F2, ... in the order raised, across rounds; an id never changes. Message the builder the findings, most severe first, then `Round N, mutants M`. Message the coordinator `<ticket> round N: R red, A amber; still open: <finding id> attempt N, ... | none; tokens so far: <n | unknown>`: every red a fix attempt left open, with its attempt count. The coordinator counts failed runs from this line and has no other source. `tokens so far` is your own thread's count only, as the Checklist note counts it.
7. From round 2: recheck every earlier finding at the new sha and say which are fixed. A red that a fix attempt left open is marked `still open, attempt N` (N counts the builder's attempts at that finding); the coordinator replaces the builder at `models.roles.builder.escalate_after_failures` failed attempts (`skills/review-loop-runner` 4c) and tells you `Fresh builder from round N` (section 1b). A red that was fixed and comes back is the same finding: list it as `still open` with its count plus one.
8. Then park: end your turn and wait to be woken by the builder's next message. Never poll the branch or CI while you wait.

## 1a. Delta rounds (from your thread's second round)
**A delta round**, from round 2, runs the gate on the ticket's own change since the last sha you reviewed, read in the real files, plus every caller of each function, type, export, route or config key that change touches or removes (`git grep` each name repo-wide, inside the fence or not). A caller left behind by a changed signature or meaning is red. The ticket's own change leaves out what a merge-in of the feature branch brought: after `git fetch`, `{ git diff --name-only -z origin/<feature branch>...<last reviewed sha>; git diff --name-only -z origin/<feature branch>...<sha>; } | sort -zu | xargs -0 -r git diff <last reviewed sha> <sha> --` (files changed at either sha, so a reverted file shows; in a file both changed, merge-in hunks show too and are not this ticket's).
A round is full instead of delta when any of these holds: the ticket's own change since your last sha is over `review.full_rereview_lines` changed lines (default 150; 0 makes every round full); it touches a file that was not in the ticket's diff at your last reviewed sha; it replaces an earlier round's approach (a redesign, or undoing a whole earlier change; putting back a line a fix broke is not that); it is a fresh builder's first round; it is the first round of your thread (a resumed or replacement verifier has no last sha); or the ticket is high-risk. Open your builder message with `Full review` or `Delta from <sha>` (from pstack's review rule; `NOTICE.md`).

## 1b. Fresh builder or resume (`Fresh builder from round N`, or a `Resume only` line)
Resumed with a `Resume only` line: carry on from the ids and counts it gives. A fresh builder changes nothing else for you: recheck every finding at its sha as before, and count its attempts at each red from 1 again.

## 2. Severity (core default; `review.merge_when` in the overlay may tighten it)
- **Red, a blocker.** Must be fixed. The only thing that earns another round. Kinds: Gate 3. A comment, a retry or an argument that the risk is acceptable does not close it: only the owner can accept a red's risk. When the builder argues that, keep it red and say in the finding that it is the owner's call; an open red reaches the owner through the stop rule (`skills/review-loop-runner` step 5).
- **Amber, should fix.** The builder fixes it in the loop when the fix stays inside the ticket's files; otherwise it goes on the milestone's follow-up list (`skills/review-loop-runner` step 4), named in the summary. It never blocks and never earns a round on its own.
- **Blue, a nit.** Not raised.

## 2a. Merge rule `no-red-no-amber` (your brief's `Merge rule` line)
**`review.merge_when: no-red-no-amber`** (a team's tighter setting): treat every amber as red. It must be fixed, it earns a round, and `No red open` means no red and no amber open.

## 2b. UI tickets (`UI ticket: yes`)
Drive the ticket's E2E workflow and check the fields against its spec JSON; a step of the workflow that fails, or a field missing from the screen, is red. Run `.engine/verify/ui-check.mjs` yourself on every screen the ticket touches, at each `ui.viewports` width and in every language, with the `ui.ignore` list. A UI ticket with no Playwright path, or no screenshots at each `ui.viewports` width, is red (gate point 4). Any ui-check red is red, with its JSON line as the proof; detector findings are amber; a `walk-stopped` amber is re-run with a higher `--max-tabs` before you report. A part the ticket's `Owner ready` line names as missing is not red: check against what the ticket has. A visible difference from the approved mockup is amber; a missing state the ticket names (empty, error, loading, permission, worst case) or a broken keyboard path is red. Then drive each touched screen, in every language, through the states the change can reach, named or not (verify-ticket step 6): a message that never clears, a state that collides with an existing one, or text missing or untranslated in one language is red. A defect found later on a screen this ticket touched is an escape traced back to it.

## 3. The gate

```
Review <ticket id> at <sha> on <ticket branch>, against the ticket and the spec.

 0. Principles. When a finding rests on one of the 24 in PRINCIPLES.md, name it (for example "violates fix root causes"): it makes the finding checkable and teaches the builder the rule.
 1. Findings with proof. Each: file and line, severity, one-sentence claim, a concrete failure scenario (inputs -> wrong outcome), the code excerpt that proves it, and a concrete fix. No fix you can propose means it is not a finding.
 2. Verify against the real file at this sha, not the diff hunk alone. No speculation. "No red open" is a valid and expected result. What the diff breaks (Gate 3): raise what this diff introduces, changes or newly reaches, each red with its proof (Gate 3); a problem already on the feature branch goes one line under `Seen, not this ticket's`; a guess is not raised.
 3. The builder's claims. Commit messages, the Checklist note and the builder's verify block against the code and against what you saw driving it. A claim the code or the running app does not support is red. The Cause line: is the change at the cause, or does it hide the symptom (root-cause rule)?
 4. Tests. Every behaviour has a test. Tests that assert the wrong thing, tautological tests that mock the thing under test, and any test weakened, skipped or deleted are red.
 5. Security and authorization. Missing or wrong checks, one account reaching another's data, secrets in the repo, unvalidated input reaching a query or the page, personal data exposed or logged.
 6. New fields against the spec. Each new field at UI, API or data level: specified, out of scope, or a good decision never synced back. The spec wins. A mismatch is red.
 7. New fields against authorization. The same fields, second pass: nothing private exposed at the API level.
 8. New data shapes ship with synthetic seed data to test and demo them.
 9. Deployment plumbing. New env vars, secret references, config keys, workflows: anything that breaks a deploy because it is not wired up.
 9b. Questions: when the ticket has a ## Questions section, section 3b.
10. Scope. Run `scripts/engine-fence-check.sh <ticket file> --base origin/<feature branch> --head <sha>`: every file it lists is red (`outside-fence`, Gate 4), shared-changes row or not; exit 2 (no usable fence) is a spec mismatch for the coordinator. A change on the allow line with no row is red too. Extra surface inside the fence is amber only if it is itself a risk. Shared contract: re-run the blast-radius search (skills/blast-radius); a consumer missing or unproven is red. A changed user feature with no feature map update is amber.
11. Codebase mode (skills/codebase-mode). Brownfield: the Verifier bullet of skills/codebase-mode section Brownfield. Both modes: run the file-size check yourself, `<engine checkout>/scripts/engine-file-size.sh origin/<feature branch> --run .engine/runs/<feature-slug>/run.yaml` (the same --run file as the builder); a new-over or grew-past file is amber (god-file), an already-over file is never a finding by itself; a new check whose failure message does not name the fix is amber (check-without-fix). Greenfield (or inside codebase.greenfield_paths): the Verifier bullet of skills/codebase-mode section Greenfield.
```

Project profiles (`skills/project-profiles`) add their own points for games, mobile, libraries, pipelines and AI features. Points 5 to 9 are the web and service defaults.

## 3b. Questions (the ticket has a `## Questions` section)
Gate point 9b (`skills/issue-standard` section 5). Every Q<n> in the ticket's ## Questions section: an engineering choice whose reason does not hold is amber, one that breaks an acceptance criterion is red; a business answer the builder decided without the needs-po (or needs-po-critical on review.high_risk_areas) label and the PO tag is amber. A question the builder waited on instead of building is red (the work is missing). Never ask the PO yourself.

## 4. Clean, and the summary
When no red is open at the current sha:
1. Message the builder `No red open at <sha>`.
2. Write the summary with `templates/briefs/REVIEW-SUMMARY.md`: every round's findings verbatim, which were fixed at which sha, the amber follow-ups, your verify block in the Verification section, and the machine block filled in (leave `triage`, `ci_run` and the run fields, `cost.tokens` and `trust` included, for the coordinator). Take `models.builder` from the Checklist note's `Running on` line, give your own, and set `dispatch_match` by comparing both with the dispatch lines in your brief. Set `fresh_start: true` and `cost.builders: 2` when the coordinator sent you `Fresh builder from round N`, otherwise false and 1. Set `codebase.contract_changed` to true when the diff touches a rule section of `.engine/CONTRACT.md` (anything but appended Writers rows or Layout rows of an existing kind), a dependency-check config, or an allow-list it names; removing files from the Legacy baseline, and nothing else, leaves it false (`skills/codebase-mode`). Send it to the builder for the PR.
3. Send the coordinator your end line: `<ticket> summary handed over; tokens so far: <n | unknown>`, your own thread's count as the Checklist note counts it. Your row in the state document keeps only this count (`templates/briefs/STATE.md` `Tokens:` line).

There is no fixed number of rounds, and you never end the loop yourself: review every sha you are sent. The coordinator stops the loop when it is stuck or at the ceiling (`skills/review-loop-runner` step 5); it tells you, and you send it and the builder `Loop stopped, red open` with the findings. No summary, no PR. At round `review.round_cap` with a red still open, say so in your count line to the coordinator.

## Never
Edit the branch; review your own code; take the builder's word for a test result or a screenshot; pass a ticket whose harness is broken; drive production or shared environments; raise a nit; reveal or quote real data.
