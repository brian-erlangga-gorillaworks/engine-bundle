---
name: bstack-setup
description: "First-time setup of bstack in a repo: ask the owner five questions, read the repo, propose departments, and write the .engine/ files. Use when the repo has no .engine/config.yaml."
---

# Setup

Runs once per feature, on the coordinator's model. Takes about 10 minutes and one round of questions.

## 1. Read the repo first (before asking anything)
- The README, `CLAUDE.md`, `AGENTS.md`, `CONTRIBUTING.md`, the package or build files, the CI workflow, and the top two levels of folders.
- From them, fill `commands` (install, test, lint, build, run, e2e). Prefer what CI runs. Leave a command empty rather than guess.
- Note the stack and the folders that hold each layer (UI, API, data, infra, tests).

## 2. Ask the five questions in one message
Ask all five at once, each with your recommended answer filled in so the owner can reply "yes":

1. **What are we building?** A spec link, a Linear project, or a paragraph.
2. **Linear project** to track it in, or none. If the owner names one that already has tickets, say the planner will adopt it (`skills/bstack-plan` section Adopt).
3. **Mode**: lite (Sonnet builders, 2 to 3 departments, cheapest) or full (Opus builders, up to 5 departments). Recommend lite unless the feature touches money, auth or personal data.
4. **Feature branch**: name it, or let setup cut `feature/<slug>` from the base branch.
5. **Daily limit** in agent-hours (default 24 for lite, 48 for full).

Where the platform offers a choice card or form, use it. Otherwise a numbered message is fine.

## 3. Propose the departments
Run the planner's model (`python3 scripts/bstack.py dispatch planner`) with the repo notes from step 1 and the goal. It proposes 2 to 5 departments for this repo and this feature:

- Split by the parts of the codebase that change for this feature and can be built in parallel without editing the same files. Typical: frontend, backend, qa for a web app; gameplay, engine, content, qa for a game; core, integrations, docs, qa for a library.
- Each gets `name` (lowercase), `room`, `labels` (always `department:<name>`), `owns` (globs), `model` (`owner`, or `qa` for QA).
- QA is always a department. It owns the end-to-end suite.
- Lite mode: at most 2 building departments plus QA. Merge the smallest ones.
- A department that would own fewer than 2 tickets is merged into its neighbour.

Show the list to the owner in the same message as the plan (section 5), not as a separate question.

## 4. Write the files
Copy `templates/engine/` files into the product repo's `.engine/`: `config.yaml` with the answers, `project.md` filled (under 800 words), `departments.yaml` with the proposal, `status.json` with `run.state: running`. With no Linear project, also `plan.md` (the planner fills it). Run `python3 <engine>/scripts/bstack.py check --repo .` and fix what it reports.

With Linear: create the `department:<name>` labels in the team if they are missing (creating labels needs no owner yes; deleting does).

Commit `.engine/` to the feature branch: `chore: attach bstack`. That commit is the only change setup makes to the repo.

## 5. Hand over to the planner
Run `skills/bstack-plan`. The owner sees one message with departments and plan together, and answers once.

If `<engine>/scripts/engine-dashboard.sh` exists, run it from the product repo (`--init <feature-slug>` the first time, `--no-open` when headless) and include its link in that message.
