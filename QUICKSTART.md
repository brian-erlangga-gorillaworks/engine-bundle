# Quick start

One page for a team lead putting the engine on a real repo and Linear project. The full story is in [README.md](README.md).

## What it does

You send one message with a spec, a Linear project and a feature branch. The engine plans the work as Linear tickets, waits for your one yes, then builds each ticket with a builder and a separate verifier (a second agent that checks the work and runs the app). PRs that pass merge into your feature branch. Merging into main stays yours.

## What you need

- A **Claude project** with this engine repo and your product repo attached, and the **Linear** and **GitHub** connectors on.
- A **Linear project** (empty or not) and a **feature branch** cut from main.
- An **engine tag** to pin, such as the newest release in [CHANGELOG.md](CHANGELOG.md). Every agent checks out that tag, so the engine cannot change under a run.
- For the CI checks (step 4): a **self-hosted runner** with git, python3, gh and Docker, and a tag that has `templates/ci/engine-checks.yml`.

## Steps

1. **Read [KICKOFF.md](KICKOFF.md)**: the one message that starts a run. Project already under way? Use its `Adopt` form.
2. **Send that message** in the Claude project. Its last line is your standing yes, for this feature branch only.
3. **Setup runs on its own** (`skills/engine-setup`). It checks the connectors, reads your workflows (never edits them), writes `.engine/config.yaml` (team settings) and `.engine/runs/<feature>/run.yaml` (this run) to the feature branch, and creates a Linear document `Engine state: <feature>`.
4. **Say yes to the CI setup tickets** on self-hosted runners: `templates/ci/engine-checks.yml` and `templates/ci/runner-hygiene.md` (steps that stop one job breaking the runner for the next). Then make `engine-pr-size`, `engine-file-size` and `engine-summary` required checks on the feature branch, and add CODEOWNERS for `.github/`.
5. **Tune settings** in `.engine/config.yaml`, or under `overrides:` in `run.yaml` for this run only: `flow.max_parallel_tickets` (10, tickets moving at once), `cut.pr_lines_max` (600, changed lines before a PR must split), `review.human_review.always` (true if you merge every PR yourself). The full table is in the README, "Settings you will want to know".
6. **Answer the plan gate**: one message with the tickets and up to three questions. One yes, and building starts.
7. **Out of usage?** Follow [HANDOFF.md](HANDOFF.md): `Pause for handoff`, then send its `Resume:` line in the new place.

## What you'll see in the first hour

- One reply with three links: the Linear project, the live board, the feature branch. Plus one line for anything you must do first.
- Two commits on the feature branch: `engine: add team overlay` and `engine: start run <feature>`.
- Tickets in Linear labelled `agent-ready` or `agent-blocked`. A blocked one has a comment asking your product owner for exactly what is missing.
- The plan gate. Nothing builds before your yes.

The coordinator (the agent running the run) sends no progress messages. Send `status` for the board.

## When it's stuck

- **Open the state document** in Linear. Its `Waiting on the owner` table holds owner rows: decisions only you can make, each with a recommendation.
- **Read its `Ledger:` line.** The ledger (`scripts/engine-ledger.sh`) checks that every slot is in use; each finding ends in `Fix:`. `idle-slots`: a slot is free with work waiting. `stale-claim`: a ticket is held by an agent that died. `silent-claim`: one has gone quiet. The coordinator fixes most itself; the rest become owner rows.
- **CI red on many PRs at once?** Often a broken runner. The coordinator re-runs such a failure once, then adds an owner row naming the runner. Clean it, or add the hygiene steps.
- **A ticket labelled `needs-dev`** failed with two builders. Send `Continue: <ticket>, <one line of direction>`.
- **To pause everything**, send `Stop`; `Go` starts again.
