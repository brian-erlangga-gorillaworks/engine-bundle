# Decisions for run <feature-slug>

One dated line per decision. Quote the owner's own words. The coordinator writes this file; it never invents an entry.

## Standing permission (from the kickoff)
- <date>, owner: "<the permission sentence from the kickoff, word for word>"
  Covers: the engine's own setup and close-run commits on <feature branch>, pushing ticket branches, opening PRs, the coordinator merging PRs that pass triage into <feature branch> only.
  Does not cover: main, release or protected branches, deploys, production config, deletes, spend, anything outside the project.

## Repo rules the engine overrides
Workflow lines from the repo, the Linear project description or project instructions that the engine replaces during this run (`ENGINE.md` section 2).
- <date>: <file or place>:<line> "<the line, quoted>" -> <the engine rule that applies instead>.
- A line that opens PRs as drafts is kept, not replaced: <date>: <file>:<line> "<the line>" -> kept (<its reason, e.g. the repo's reviewer runs only on ready PRs>); drafts go ready when their review is clean.

## Single device
- <only when every thread runs on one device: verifier runs as <separate OS user | VM | container>, own clone, no push access; recorded <date>>

## Plan gate
- <date and time of the yes (the adoption gate's on an Adopt run; with `flow.plan_gate: false`, when the first ticket got `agent-ready`), ISO-8601 UTC (`scripts/engine-ledger.sh --plan-gate` reads it)>, owner: "<their approval>" for tickets <ids> and mockups <versions>.

## Rulings
- <date>: <decision>, by <owner | named person>, because <reason>.

## Exceptions
- <date>: <what>, approved by the owner: "<their words>".
