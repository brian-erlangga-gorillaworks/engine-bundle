---
name: "worktree-cleanup"
description: "For runs that use a developer machine: a read-only audit of the repo's git worktrees that says which are still in use, and removal only of the ones the owner names. Never needed in cloud containers."
---

# Worktree cleanup

Cloud containers are thrown away with their thread, so most runs never need this. It applies when work happens on a developer's machine: `flow.run_on_device: true`, or a desktop app that gives each task its own git worktree on the local disk. There, finished tickets leave worktrees behind, and a slow or full disk is the first thing the owner notices.

Deleting a folder that holds unpushed work cannot be undone, so the engine audits and the owner decides.

## When
- At each checkpoint, on runs that use a developer machine.
- When the owner says the disk is full or asks what can be removed.

## 1. Audit (read-only)
From the product repo on that machine:

```
<engine checkout>/scripts/engine-worktree-audit.sh --repo <path> [--days 2]
```

One line per worktree: path, branch, uncommitted or untracked files (`dirty`), commits the remote does not have (`ahead`, or `no-upstream`), days since the last commit, and a verdict.

| Verdict | Meaning |
|---|---|
| `keep:main` | The repo's own checkout. Never removed. |
| `keep:dirty` | Uncommitted or untracked files. |
| `keep:unpushed` | Commits the remote does not have, or a branch that was never pushed. |
| `keep:locked` | Locked by git. |
| `keep:recent` | Last commit newer than `--days`. |
| `candidate` | Clean, fully pushed and not recent. |

The script changes nothing. It has no remove option on purpose.

## 2. Check what is in use
A `candidate` is only a suggestion. Before proposing it, check the Linear state document's `In flight` and `Workers` tables: a worktree whose branch belongs to a ticket that is In Progress or In Review, or to a paused run waiting for `Resume`, is in use whatever the script says. Drop those from the list.

## 3. Ask, then remove only what was named
Send the owner one message: the candidates (path, branch, last commit age), the keeps with their reason in one line each, and your recommendation. Remove a worktree only on the owner's own yes naming it or the list (`ENGINE.md` section 3: a delete), with `git worktree remove <path>`, never with `--force` and never by deleting the folder. Then `git worktree prune`. A branch is not deleted with its worktree; ticket branches follow the run's normal close.

A `keep:dirty` or `keep:unpushed` worktree the owner still wants gone: push or stash its work to a branch first, show them the sha, and ask again.

## Never
Remove a worktree the owner did not name; use `--force`; delete a branch as part of cleanup; run this against a machine or a repo the run does not use.
