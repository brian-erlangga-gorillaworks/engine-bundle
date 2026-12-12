---
name: "verify-ticket"
description: "Prove one ticket works by driving the real app, at the verification level the plan set (V1 live, V2 plus UI properties, V3 plus a formal check), with evidence a person can replay. Used by builders before review and by verifiers every round."
---

# Verify a ticket

Reading a diff tells you what the code says. Driving the app tells you what it does. This skill is how both builder and verifier get the second kind of proof. The rule it serves is the **proof rule** (Gate 9): no behaviour claim stands without evidence from the running app at the head being reviewed.

## Levels
The planner sets one per ticket (`Verify: V1 | V2 | V3` in the ticket text). Each level includes the ones below it.

| Level | When | Proof |
|---|---|---|
| V0 | No behaviour change: docs, config comments, build scripts, pure refactors already covered by tests | Tests and static checks only. The ticket says why it is V0. The summary still sets `verified_at` to the sha the verifier cleared, with `evidence: "n/a (V0: <reason>)"`. |
| V1 | Default for any behaviour ticket | Drive the feature live through `.engine/verify/`, every acceptance criterion, with evidence |
| V2 | UI tickets where "never" or "always" matters (no dead ends, no lost input, focus never lost) | V1 plus a Bombadil property run on the touched screens, with the ticket's properties added to `.engine/verify/properties.ts` (`skills/qa-findings-loop` section Properties). When `verify.property_ui` is false, V2 tickets are proved at V1 and say so |
| V3 | State that can go wrong in an order nobody tested: concurrency, retries, approvals, money movements, sync | V2 where UI, plus a formal check (`skills/formal-check`) whose model matches the code |

## The steps (builder before each round, verifier every round)
1. **Read the map.** Open the feature map file(s) for what the ticket touches. If none exists, the builder writes it in this ticket.
2. **Bring it up at the head.** `verify-app.mjs up --run <ticket>-<round>`, then `doctor`. The revision must equal the head sha. Anything else stops the round.
3. **Reproduce first (bug tickets).** Drive the bug through the real UI on the base commit and see it fail, twice, with a read-only cross-check (`api get` or a snapshot) that shows the wrong state. A bug you cannot reproduce twice is not fixed yet; it goes back to the planner as "cannot reproduce" with what you tried.
4. **Look for an existing fix.** Before writing a patch, search open PRs, ticket branches and the feature branch for a change that already touches this cause. If one exists, verify that fix instead of writing a competing one, and say so on the ticket.
5. **Drive each acceptance criterion.** As a user would: by role and name, label, visible text. One command per action, so the evidence lists the steps. Check what the user would see and, read only, what got stored.
6. **Drive the edges, named or not:** empty, error, permission denied, every language in `product.languages`, keyboard only, and each `ui.viewports` width. On every screen the ticket touches, drive in every language each state the change can reach beside the screen's existing ones: every message or question it shows, then clearing or answering it. A high-risk ticket that adds an input boundary (an import, an upload, a request body, a parser) also gets the malformed-input list from `skills/qa-findings-loop` section Fuzz pass, against that one boundary (skipped, like the checkpoint pass, when `verify.fuzz` is `"off"`).
7. **Capture evidence.** For each criterion: the command lines and their JSON output, one screenshot or snapshot, and for anything that went wrong a trace. Capture into the run's artifacts folder (gitignored), then **keep it on the ticket**: post the verify block as a Linear comment on the ticket with the screenshots and traces attached (one comment per round, edited in place). The comment's link is the `evidence` value in the summary. The container ends with the thread; the ticket does not. Never commit evidence to the repo.
8. **Level extras.** V2: the property run on the touched screens. V3: the formal check passes and its model was updated in the same commit as the code.
9. **Tear down.** `down`. Nothing from the run may be left running.

## The evidence block (Checklist note and verifier findings)
```
Verify <ticket> at <sha>, level V<n>
Doctor: revision <sha>, identity <marker>
- AC1 <criterion>: <commands, in order> -> <what was seen> (shot: <path>)
- AC2 ...
- Edge <state>: ...
- Repro (bug only): failed on <base sha> twice; passes at <sha>
- Existing fix: none found | verified <branch or PR> instead
- V2 properties: <n> runs, 0 violations | n/a
- V3 formal: <spec file> <checker> <result> | n/a
```

## What counts as proof
- Counts: output of the CLI against the head, a screenshot or snapshot from that run, a trace, a test that drives the real UI.
- Does not count: "the code looks right", a unit test alone for a UI behaviour, a screenshot from another sha, the builder's word, a mock of the thing being verified.

## Verifier's extra duties
- Drive it yourself in your own container. Never reuse the builder's artifacts as your proof.
- A criterion with no live proof is red (Gate 3: touched feature without live proof).
- A bug fix whose repro was never shown failing is red.
- Your verdict covers one head sha. Any new push means new proof (Gate 6).
