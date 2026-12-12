# Quick start

For a team lead putting the engine on a real repo and Linear project. Full story: [README.md](README.md).

This page describes the first release containing it and `templates/ci/`. For a tag, `git ls-tree <tag> QUICKSTART.md templates/ci/engine-checks.yml` must print both. None yet? Ask the engine's owner; don't use an earlier tag.

## What it does

You send one message with a spec, a Linear project and a feature branch. The engine plans the work as Linear tickets, waits for your one yes, then builds each ticket with a builder and a separate verifier (a second agent that checks the work and runs the app). PRs that pass merge into your feature branch. Merging into main stays yours.

## What you need

- A **Claude project** with this engine repo and your product repo attached, and the **Linear** and **GitHub** connectors on.
- A **Linear project** and a **feature branch** cut from main.
- The **engine tag** above ([CHANGELOG.md](CHANGELOG.md)). Every agent checks it out, so the engine can't change mid-run.
- For the CI checks (step 4): a **self-hosted runner** with git, python3, gh and Docker.

## Steps

1. **Read [KICKOFF.md](KICKOFF.md)**: the one message that starts a run. Project already under way? Use its `Adopt` form.
2. **Send that message** in the Claude project. Its last line is your standing yes, for this feature branch only.
3. **Setup runs on its own** (`skills/engine-setup`). It checks the connectors, reads your workflows (never edits them), writes `.engine/config.yaml` (team settings) and `.engine/runs/<feature>/run.yaml` (this run) to the feature branch, and creates a Linear document `Engine state: <feature>`.
4. **Say yes to the CI setup tickets.** For self-hosted runners, setup proposes them as setup tickets: `templates/ci/engine-checks.yml` and `templates/ci/runner-hygiene.md` (keeps one job from breaking the next). Fill in the workflow's feature branch; add the secret `ENGINE_REPO_TOKEN` for a private engine repo. Then make `engine-pr-size`, `engine-file-size` and `engine-summary` required checks on the feature branch, add CODEOWNERS for `.github/`, and add a ruleset that requires the workflow and code-owner review, with an owner bypass for merging past red under a size exception.
5. **Tune settings** in `.engine/config.yaml`, or under `overrides:` in `run.yaml` for this run only: `flow.max_parallel_tickets` (10 slots; a slot is one ticket moving), `cut.pr_lines_max` (600 counted changed lines before a PR must split; tests, fixtures, generated files and translations don't count), `review.human_review.always` (false; true if you merge every PR yourself). Full table: [docs/GUIDE.md](docs/GUIDE.md), "Settings you will want to know".
6. **Answer the plan gate**: one message with the tickets and up to three questions. One yes, and building starts.
7. **Out of usage?** Follow [HANDOFF.md](HANDOFF.md): `Pause for handoff`, then send its `Resume:` line in the new place.

## What you'll see in the first hour

- One reply with three links: the Linear project, the live board, the feature branch. Plus anything you must do first.
- Commits on the feature branch: `engine: add team overlay` (first run only) and `engine: start run <feature>`.
- Tickets in Linear labelled `agent-ready` or `agent-blocked`. A blocked one has a comment asking your product owner for what is missing.
- The plan gate. Nothing builds before your yes.

The coordinator (the agent running the run) sends no progress messages. Send `status` for the board.

## When it's stuck

- **Open the state document** in Linear. Its `Waiting on the owner` table holds owner rows: decisions only you can make, each with a recommendation.
- **Read its `Ledger:` line.** The ledger (`scripts/engine-ledger.sh`) checks that every slot is in use; each finding ends in `Fix:`. `idle-slots`: a slot is free with work waiting. `stale-claim`: a ticket is held by an agent that died. `silent-claim`: one has gone quiet. The coordinator fixes most itself; the rest become owner rows.
- **CI red on many PRs at once?** Often a broken runner. The coordinator re-runs such a failure once, then adds an owner row naming the runner. Clean it, or add the hygiene steps.
- **A ticket labelled `needs-dev`** stopped: the builders could not close a red or kept stalling, or it reached `review.round_cap` (9) rounds. Send `Continue: <ticket> [<n> rounds]` for more rounds, or `Continue: <ticket>, <direction>` (one line) for a fresh builder.
- **To pause everything**, send `Stop`; `Go` starts again.
