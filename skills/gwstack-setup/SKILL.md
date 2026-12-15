---
name: gwstack-setup
description: "First-time setup of gwstack in a repo: ask the owner five questions, read the repo, propose departments, and write the .engine/ files. Use when the repo has no .engine/config.yaml."
user-invocable: false
---

# Setup

Runs once per feature, on the coordinator's model. Takes about 10 minutes and one round of questions.

## 0. A repo that ran gwstack v1
Run `python3 <engine>/scripts/gwstack.py scan-v1 --repo .`. If it lists anything:
- Read the old `.engine/config.yaml` and `runs/<slug>/run.yaml` for answers you can reuse (feature branch, Linear project, commands), and `RULES.md`, `lessons/` and `DECISIONS.md` for house rules that are still true. Those go into the new `project.md`; you will not ask for them again.
- Put the cleanup list in the five-question message: every `remove` path, every `ask` path, and outside the repo the v1 Linear labels, the Linear document `Engine state: <slug>`, the `Engine` project-memory note, and open v1 ticket branches and draft PRs. Keep `.engine/verify/`.
- Delete nothing until the owner says yes to that list. Then remove the repo files in one commit on the feature branch (`chore: remove gwstack v1`). Branches, PRs, Linear items and memory are removed only as the owner's yes names them.
- The planner then adopts the Linear project (`skills/gwstack-plan` section Adopt) instead of planning from zero.

## 1. Read the repo first (before asking anything)
- The README, `CLAUDE.md`, `AGENTS.md`, `CONTRIBUTING.md`, the package or build files, the CI workflow, and the top two levels of folders.
- From them, fill `commands` (install, test, lint, build, run, e2e). Prefer what CI runs. Leave a command empty rather than guess.
- Note the stack and the folders that hold each layer (UI, API, data, infra, tests).

## 2. Ask the five questions in one message
Ask all five at once, each with your recommended answer filled in so the owner can reply "yes":

1. **What are we building, and which sample files must work?** A spec link, a Linear project, or a paragraph, plus the owner's own sample inputs (for example the PDFs they test with) and what each should end as. These become the golden acceptance set (`templates/engine/golden/golden.yaml`). A game, or anything without input files, gets playtest scenarios instead: a few things a player must be able to do, start to finish.
2. **Linear project** to track it in, or none. If the owner names one that already has tickets, say the planner will adopt it (`skills/gwstack-plan` section Adopt).
3. **Mode**: lite (Sonnet builders, 2 to 3 departments, cheapest) or full (Opus builders, up to 5 departments). Recommend lite unless the feature touches money, auth or personal data.
4. **Feature branch**: name it, or let setup cut `feature/<slug>` from the base branch.
5. **Daily limit** in agent-hours (default 24 for lite, 48 for full).

Where the platform offers a choice card or form, use it. Otherwise a numbered message is fine.

## 3. Propose the departments
Run the planner's model (`python3 scripts/gwstack.py dispatch planner`) with the repo notes from step 1 and the goal. It proposes 2 to 5 departments for this repo and this feature:

- Split by the parts of the codebase that change for this feature and can be built in parallel without editing the same files. Typical: frontend, backend, qa for a web app; gameplay, engine, content, qa for a game; core, integrations, docs, qa for a library.
- Each gets `name` (lowercase), `room`, `labels` (always `department:<name>`), `owns` (globs), `model` (`owner`, or `qa` for QA).
- QA is always a department. It owns the end-to-end suite.
- Lite mode: at most 2 building departments plus QA. Merge the smallest ones.
- A department that would own fewer than 2 tickets is merged into its neighbour.

Show the list to the owner in the same message as the plan (section 5), not as a separate question.

## 4. Write the files
Copy `templates/engine/` files into the product repo's `.engine/` (`python3 <engine>/scripts/gwstack.py init`), including `golden/` with the owner's samples in `golden/files/` (gitignored: real files stay on the machine) and one entry per file in `golden.yaml`. Then: `lead.md`, the lead's ten-line brief, with the feature, the Linear project, the branches and what Done means filled in (the owner can rewrite it any time); `config.yaml` with the answers (`flow: sprint`, and `strict_paths` proposed from the repo: auth, money, migrations, shared contracts), `project.md` filled (under 800 words), `departments.yaml` with the proposal, `status.json` with `run.state: running`. With no Linear project, also `plan.md` (the planner fills it). Run `python3 <engine>/scripts/gwstack.py check --repo .` and fix what it reports.

With Linear: create the `department:<name>` labels in the team if they are missing (creating labels needs no owner yes; deleting does).

Commit `.engine/` to the feature branch: `chore: attach gwstack`. That commit is the only change setup makes to the repo.

## 5. Hand over to the planner
Record yourself as `coordinator` (`--note "setup"`) while you work and `done` at the hand-over, so the dashboard is lit from the first minute (`ENGINE.md` section 1).

Run `skills/gwstack-plan`, which starts with the reality check: every golden file driven through the real UI with screenshots, every bug logged. Say so in your reply when setup finishes ("Next: driving all <n> golden files through the real UI and logging every bug, then the plan"). The owner sees one message with departments and plan together, and answers once.

If `<engine>/scripts/engine-dashboard.sh` exists, run it from the product repo (`--init <feature-slug>` the first time, `--no-open` when headless) and include its link in that message.
