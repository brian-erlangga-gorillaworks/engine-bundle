# Example: a note-taking app

A small, made-up run to try the engine end to end. Nothing here is real data.

## Set up (once)

1. Create an empty private GitHub repo with a README, and a branch `feature/notes-app` from main.
2. Create an empty Linear project, for example "Engine dry run: notes app".
3. Create a Claude project. Attach this engine repo and your new repo. Turn on the Linear and GitHub connectors.

## Kick off

`<tag>`: a tag that passes the check at the top of [QUICKSTART.md](../../QUICKSTART.md).

```
Run engine-bundle (<engine repo URL>) at <tag>.
Spec: I want a note-taking app.
Linear: <your project link>
GitHub: <your repo URL>/tree/feature/notes-app
Agents may commit engine run files to this feature branch, push ticket branches and open PRs, and the coordinator may merge PRs that pass triage into this feature branch.
```

## What to check

Fill `RESULTS.md` as you go.

1. One reply with three links, and the board opens.
2. The plan gate arrives: milestones, tickets with scope fences and tests, a `checkpoint` ticket per milestone, UI tickets with what each still needs from the PO (you play the PO in this example: add yourself to `issues.po`, or set `design.source: designer` in the run's overrides to see prototypes drawn), up to three questions.
3. After your yes: each ticket gets a builder and a separate verifier; dispatch lines name tier, model and effort.
4. Review rounds happen on the ticket branch with no PR. No CI runs until the PR opens.
5. One PR per ticket, ready (not draft), with the review summary; one CI run. (Later versions let a repo that opens drafts keep them until the review is clean.)
6. Triage puts it in the auto lane or the human lane, and says why.
7. The coordinator merges the auto lane into `feature/notes-app`, pinned to the reviewed sha. Never into main.
8. Mid-ticket: `Pause for handoff`, then `Resume: <feature branch link>` in a second Claude project. The ticket continues at the same round.
9. At the first checkpoint: QA regression, re-plan, audit grade.
