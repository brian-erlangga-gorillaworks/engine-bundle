---
name: "engine-setup"
description: "The bootstrap thread for one run: from the owner's kickoff (spec, Linear project, feature branch), check connectors and workflows, write run.yaml and DECISIONS.md, create the Linear state document and board, save the engine note, and hand three links to the coordinator."
---

# Engine setup (bootstrap)

The coordinator starts this thread once per run, from the owner's kickoff message (`KICKOFF.md`), on the coordinator's own model at medium effort and without a dispatch line: this thread checks the tier-to-model mapping before anyone is dispatched (step 4). It asks the owner nothing it can find out; it asks at most one batched question for what it cannot.

## 1. Read the kickoff
A kickoff that starts with `Adopt` is an adoption: do every step below, but never cut, rewrite or relabel tickets here, and hand back to the coordinator with "adopt" so it starts the planner on `skills/adopt-project` instead of `skills/idea-to-linear`.

Extract: the spec (link or text), the Linear project link, the feature branch link (repo and branch), any extra repos, an optional `Mode: greenfield | brownfield` line, and the standing-permission sentence. When `Linear:` is a root issue (`Type: root`): run the ready check on it from the product repo root (`scripts/engine-ready-check.sh <file> --config .engine/config.yaml`, or `--config <engine checkout>/templates/engine/config.yaml` when main has no `.engine/` yet; the run file does not exist yet): `root-ready` goes on; exit 1 is blocked; exit 2 is a usage error to fix, not a verdict; blocked, stop and tell the coordinator what it lacks. Ready: its `## Spec` is the spec; use the project the root already links, or else create one project for the feature, named after the root, in the root's team, with a link back to the root in its description, and write `Project: <link>` under the root's Goal. That is the only project the engine ever creates. Missing spec, Linear or branch: stop and tell the coordinator the one thing missing. Missing permission sentence: continue, but push nothing. Prepare the commits of steps 4 and 5 in your container and add "push the engine run files to the feature branch" to the one batched question; every later push, PR and merge also waits for the owner's yes (note it in `DECISIONS.md`).

## 2. Connector check
- Linear: read the project. Required on every platform; if it fails, stop with the exact reconnect step.
- GitHub: read the repo, the feature branch head, and whether this session can push to it. A repo the session cannot reach must be attached to the project first; say which.
- Optional: the design tool, the docs tool. Note what is missing; do not block on it.

## 3. Read the repo (read-only)
- `README`, `CLAUDE.md` or `AGENTS.md`, contributing docs, the stack, the test, lint, build and e2e commands, the styles and existing screens (for `design.brand` and the direction file).
- `.github/workflows/*`: for each workflow note its triggers. If a `push` trigger has no branch filter, or its filter matches the ticket branch pattern (`flow.ticket_branch`, default `{feature}--{ticket}`), every review round will start CI. **Never edit a workflow.** Warn the coordinator once: file, trigger, and the owner's one-line fix (for the default pattern `branches-ignore: ['**--*']`, or limiting `push` to main). The run goes on either way. Self-hosted runners: propose `templates/ci/runner-hygiene.md` as a setup ticket, done only on the owner's yes. Propose `templates/ci/engine-checks.yml` the same way (CI paths are human-lane; `engine.version` must be a release that ships it); the owner then makes its job names required status checks on the feature branch, plus CODEOWNERS on `.github/`, since a PR can edit it, and a ruleset requiring the workflow and code-owner review, with an owner bypass for merging past red.
- **Workflow lines that compete with the engine.** In `CLAUDE.md`, `AGENTS.md`, contributing docs, the Linear project description, and the Claude or Codex project instructions where you can read them: every line about how work moves (drafts, when PRs open, review venue, CI, PRs per ticket, who merges). Quote each with its file and line, and the engine rule that replaces it during the run (`ENGINE.md` section 2). A line that opens PRs as drafts is kept: the builder opens a draft while building and marks it ready when its review is clean (`skills/builder-ticket` steps 3 and 5). A line that asks for more care is also kept: as a `run.yaml` override where a config key can say it ("the owner merges every PR" is `review.human_review.always: true`), otherwise in `.engine/RULES.md`.
- **Separate machines.** Check that this platform starts each thread in its own cloud container. If it runs every thread on one device, pick how verifiers stay apart (a separate OS user, a VM or a container, each with its own clone and no push access to ticket branches) and say which in the hand back; if none is possible, that is the batched question (`ENGINE.md` section 3).
- Pick the project profile (`skills/project-profiles`) and say which.
- Pick the codebase mode (`skills/codebase-mode`, Which mode).

## 4. The team overlay
For ordinary PRs, record the complete applicable workflow and job inventory under
`ci.required_workflows`. Include the event witness from the CI template in each
declared workflow through the approved setup. See `skills/review-loop-runner`
section 5 for Ready and exact-head checks.

If main has no `.engine/`, first look for another run that already added one: search open PRs and remote branches for a commit `engine: add team overlay`. If found, copy its `.engine/` files byte for byte (same commit content, so the two features never conflict) and tell the coordinator which branch it came from. Otherwise copy `templates/engine/` into it, except the `run/` folder (`config.yaml`, `RULES.md`, `lessons/README.md`, `roles/README.md`, `feature-map/README.md`, `design/DESIGN.md`, and `CONTRACT.md` only in greenfield or when `codebase.greenfield_paths` is set; the harness in `verify/` is built by ticket 0, `skills/verify-harness`) with `codebase.mode` set as step 3 picked, `ci.commands` (including `static`: the type check and analysers the repo already has), `product.languages`, `design.brand` and `ui.viewports` filled from what you read, and in `design/DESIGN.md` the users, surfaces, look and words you could read from the repo and the spec (the rest left as its hints for the designer to propose). Keep the default `models.tiers` (`skills/cost-usage-guard`) unless the kickoff's settings change them; check each id is offered on the platforms in use (the model picker or the platform's model list) and replace only an id that is not, naming the replacement in the hand back. Set `models.platforms` to every platform the kickoff says the team runs and the coordinator can start threads on (both `claude` and `codex` puts verifiers on the other family; `skills/review-loop-runner` section 2b). If the repo has no CI at all, write that in `DECISIONS.md` so the merge check runs with `--no-ci`. Run `scripts/engine-dispatch.sh` once per role to prove every tier resolves. This goes onto the feature branch as its own small commit (`engine: add team overlay`), and reaches main when the feature does, like any other file. Add specialist roles only when the spec or repo clearly needs them (`roles/specialist.md` template), one line each on why. Each runs on the `specialist` routing entry unless you add `models.roles.<name>` for it; dispatch it as `engine-dispatch.sh <ticket> <name>` when that entry exists, otherwise as `specialist`.

## 5. The run files (feature branch only)
Write `.engine/runs/<feature-slug>/run.yaml` (from `templates/engine/run/run.yaml`): engine version (the tag you are running), spec, the run tag (`feature.tag`: short, unique among the team's open runs, from the feature's name or branch), Linear project (and `linear.root_issue` when the kickoff named a root issue), repos and branches, overrides. Write `DECISIONS.md` (from `templates/engine/run/DECISIONS.md`) with the owner's kickoff permission sentence quoted word for word and dated, the overridden workflow lines from step 3 under `Repo rules the engine overrides`, the `Single device` line when step 3 needed one, and the `shared-changes/` folder with its README (from `templates/engine/run/shared-changes/`). Set `codebase_base` to the feature branch head before your first commit. When the codebase mode picked in step 3 differs from the merged team config, put it under `overrides` (`codebase: { mode: <mode> }`) and say in the hand back whether to make it the team default by PR. Commit them as `engine: start run <feature-slug>` and push to the feature branch (covered by the kickoff's "commit engine run files" words; without them, see step 1). A push to a feature branch may start CI once; that is the only CI run the engine itself causes.

## 6. Linear
- Create the project document `Engine state: <feature-slug>` from `templates/briefs/STATE.md`, with `Active coordinator` set to the platform this run started on and the coordinator session's start time.
- Create labels if missing: `needs owner`, `needs-human-review`, `proof-owed`, `high-risk`, `checkpoint`, and every name in `issues.labels` (by default `agent-ready`, `agent-blocked`, `needs-po`, `needs-po-critical`, `po-followup`, `follow-up`, `needs-dev`, `ui`, `bug`).
- Put the feature branch link and the board link in the project description, under a heading `Engine`.

## 7. Board
Publish `board/index.html` once as a page that reads this Linear project live (`skills/engine-board`). Note its link. Where this platform cannot publish a page (no artifact or page tool, or the publish fails), do not stop and do not retry in a loop: the board is the text form (`skills/engine-board`), sent on `status`, and `run.yaml` `board:` says `text`. Say so in the hand back.

## 8. Engine note (Claude projects)
Save one page to project memory, titled `Engine`: the engine repo and tag, where `run.yaml` lives, the Linear project, the state document, the board, the kickoff permission in the owner's words, and: "Every session: read the `Load:` line of your brief at the tag (the coordinator: the one on `roles/coordinator.md`), and nothing else up front." On platforms without memory, the coordinator reads the same from `run.yaml`.

## 9. Hand back
To the coordinator, in this order:
1. The three links: Linear project, board (or "text form: send `status`" when step 7 could not publish), feature branch.
2. Only if needed, one line each: a connector to connect, a repo to attach, a token a cloud container will need (as a `needs owner` ticket), the workflow warning.
3. The profile, the codebase mode and why (one line), the commands found, the specialists added, how many workflow lines the engine overrides (each is in `DECISIONS.md`), and the `Single device` line if there is one.

The coordinator replies to the owner once with the three links and those lines, then starts the planner.

## Never
Edit workflows, branch protection or repo settings; push anywhere but the feature branch; write secrets anywhere; copy real data from the repo into Linear or memory.
