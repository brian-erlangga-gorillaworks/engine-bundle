---
name: "worktree-cleanup"
description: "For runs that use a developer machine: a read-only audit of the repo's git worktrees that says which are still in use, and removal only of the ones the owner names. Never needed in cloud containers."
---

# Worktree cleanup

Cloud containers are thrown away with their thread, so most runs never need this. It applies in two cases only: the run uses a developer machine (`flow.run_on_device: true`), or the owner asks for it in their own words for a machine they are working on (for example a desktop app that gave each task its own git worktree on the local disk). There, finished tickets leave worktrees behind, and a slow or full disk is the first thing the owner notices. The engine never reaches for a developer's machine on its own to run this (`ENGINE.md` section 6).

Deleting a folder that holds unpushed work cannot be undone, so the engine audits and the owner decides.

## When
- At each checkpoint, on runs with `flow.run_on_device: true`.
- When the owner says the disk is full or asks what can be removed, on the machine they name.

## 1. Audit (read-only)
From the product repo on that machine, after a `git fetch --prune` so remote branches are current:

```
<engine checkout>/scripts/engine-worktree-audit.sh --repo <path> [--days 2]
```

One line per worktree: path, branch, uncommitted or untracked files (`dirty`), git-ignored files and folders such as a local `.env` or build output (`ignored`), commits that are on no remote branch (`unpushed`), days since the last commit or checkout activity, and a verdict.

| Verdict | Meaning |
|---|---|
| `keep:main` | The repo's own checkout. Never removed. |
| `missing` | The folder is already gone. `git worktree prune` clears the entry; nothing is lost. |
| `keep:unreadable` | Git could not read it (a damaged index, another user's files), so nothing is known about what it holds. The owner looks at it. |
| `keep:locked` | Locked by git. |
| `keep:dirty` | Uncommitted or untracked files. |
| `keep:ignored-files` | Only git-ignored files, which exist nowhere else and are deleted with the worktree. |
| `keep:unpushed` | Commits that are on no remote branch. A branch that was squash-merged and then deleted on the remote also shows here, because its own commits are no longer on any remote: check the ticket is Done and say so. |
| `keep:recent` | Activity newer than `--days`. |
| `candidate` | Nothing in it that a remote does not have, and not recent. |

The script changes nothing. It has no remove option on purpose.

## 2. Check what is in use
A `candidate` is only a suggestion. Before proposing it, check the Linear state document's `In flight` and `Workers` tables: a worktree whose branch belongs to a ticket that is In Progress or In Review, or to a paused run waiting for `Resume`, is in use whatever the script says. Drop those from the list.

## 3. Ask, then remove only what was named
Send the owner one message: the candidates (path, branch, last commit age), the keeps with their reason in one line each, and your recommendation. Remove a worktree only on the owner's own yes naming it or the list (`ENGINE.md` section 3: a delete), with `git -c status.showUntrackedFiles=normal worktree remove <path>` (the setting makes git refuse where untracked files exist, whatever the developer's own config says), never with `--force` and never by deleting the folder. Then `git worktree prune`. A branch is not deleted with its worktree; ticket branches follow the run's normal close.

A `keep:dirty`, `keep:ignored-files` or `keep:unpushed` worktree the owner still wants gone: tell them exactly what is in it (the file names from `git status --ignored --untracked-files=all`, the commit subjects) and that removing it deletes those for good. They commit and push what they want kept, and the worktree then shows as a candidate on the next audit. If they would sooner discard what is in it, they remove it themselves (`git worktree remove --force <path>` is theirs to run): the engine never forces a removal and never commits or pushes files it did not write, because local files can hold credentials or real data.

## Never
Remove a worktree the owner did not name; commit or push a developer's local files; use `--force`; delete a branch as part of cleanup; run this against a machine or a repo the run does not use.
