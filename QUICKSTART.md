# Quick start

## Start from an idea

Attach Engine Bundle and your product folder to the same Codex or Claude project. Paste one line and replace the example idea.

```text
Build with the engine: a notes app that saves edits after reload. Follow KICKOFF.md in the attached Engine Bundle and work in the attached product folder.
```

It works for a fresh product or a feature in an existing application. The coordinator turns the idea into a private brief, checks for an existing run, and carries forward reasonable defaults. It groups any missing access, project, or permission into one ask. [The intake and its approval boundary](KICKOFF.md#start-from-an-idea)

Prefer the terminal? From this Engine Bundle checkout, open interactive Codex with the same intake prompt and both folders in context.

```sh
python scripts/engine_start.py --repo "<product folder>" --idea "a notes app that saves edits after reload"
```

Use the locally installed Codex CLI and sign in normally. The launcher uses your existing connector setup. A full run requires access to the product repo on GitHub and its Linear project or root issue. Opening a local brief or Studio does not require either connector.

## Start a full run

The coordinator uses the matching route from [KICKOFF.md](KICKOFF.md). If you already have a spec, project and branch, you can send the full kickoff directly.

1. **Confirm the run inputs.** Retain the pin of an existing run. For a new run, choose an approved Engine release tag, such as `v1.15.0`, and verify `git ls-tree <tag> QUICKSTART.md templates/ci/engine-checks.yml` lists both files. The product needs a GitHub feature branch and a Linear project or root issue.
2. **Give your standing permission.** The full kickoff's last line defines what agents can push, open and merge on the named feature branch. You can grant less.
3. **Setup runs on its own** (`skills/engine-setup`). It checks the connectors, reads your workflows (never edits them), writes `.engine/config.yaml` (team settings) and `.engine/runs/<feature>/run.yaml` (this run) to the feature branch, and creates a Linear document `Engine state: <feature>`.
4. **Review any CI setup tickets.** Keep your repo's existing checks. If setup proposes installing the Engine checks or self-hosted runner hygiene, approve those separately and configure credentials through GitHub. [CI templates](templates/ci/)
5. **Tune settings** in `.engine/config.yaml`, or under `overrides:` in `run.yaml` for this run only: `flow.max_parallel_tickets` (10 slots; a slot is one ticket moving), `cut.pr_lines_max` (600 counted changed lines before a PR must split; tests, fixtures, generated files and translations don't count), `review.human_review.always` (false; true if you merge every PR yourself). Full table: [docs/GUIDE.md](docs/GUIDE.md), "Settings you will want to know".
6. **Answer the plan gate**: one message with the tickets and up to three questions. One yes, and building starts.
7. **Out of usage?** Follow [HANDOFF.md](HANDOFF.md): `Pause for handoff`, then send its `Resume:` line in the new place.

## What you'll see

- First, the private brief and whether the coordinator found a new, existing, or adoptable run.
- After setup, links to the Linear project, the feature branch, and the board. On Desktop the coordinator can open the product's [local Studio](docs/FEATURE-STUDIO.md#use-the-engine-from-a-product-repo). When only a text board is available, send `status`.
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
