# Changelog

Pin a tag in the kickoff (`/gwstack at <tag>`). Every tag regenerates `codex/AGENTS.md` (`scripts/build-codex.sh`).

## [v2.0.0] - unreleased

- **Run modes** (`skills/gwstack` section Run modes, `gwstack.py help`, README cheat sheet): one word each, with its behaviour and definition of done built in. `go` (sprint swarm to done), `polish` (full UI/UX audit, fix everything, audit again; `skills/gwstack-polish`), `audit` (find everything, fix nothing; `skills/gwstack-audit`), a screenshot or `fix:` (fast lane), `next` (the next milestone or version; `skills/gwstack-next`), `status`, `pause`, `dashboard`, `help`. Swarm size is `swarm.max_agents` (6).

- **Sprint flow, the new default** (`skills/gwstack-sprint`). The first real run was slow for feedback: every change went ticket, small PR, CI, review round, merge. Now the owner tests and sends feedback, the lead fans it out to the departments within a minute, departments commit small proven changes (`limits.commit_lines`, `gwstack.py commit-size`) straight to the feature branch, and QA keeps the branch green with the smoke test, the golden files and a screenshot pass, reverting what breaks. Linear is synced in batches (`limits.linear_sync_hours`). QA reviews each milestone's whole diff once. Everything stays on the feature branch. `flow: strict` keeps the PR-per-change flow, which sprint runs also use for `strict_paths`.
- **The lead's brief** (`.engine/lead.md`): ten lines setup fills in from the answers and the owner can rewrite any time. Linear is the lead's context, not its script; Done means the golden checks pass in the real app; ping the owner when there is something to test. It wins over the skills, never over the safety floor. Golden checks can be playtest scenarios for games.
- **Linear is a context tree** (`skills/gwstack-plan` section 3, `ENGINE.md` section 6): project, milestone, feature issue, one sub-issue per department part, with feedback and bugs as sub-issues of their feature. Each agent loads only its slice: its issue, the parent, its siblings' states and its blockers with what they landed.
- **One worktree per department** (`gwstack.py worktree ensure|path|list|prune`). The first run made about 145 worktrees, one per agent task. Agents now reuse their department's worktree, and `worktree prune --apply` (after the owner's yes) removes spare ones that are clean and pushed, never a branch.

- **The plan waits for the reality check**: ticket sorting may run alongside QA's walk, but the plan is built and shown only after every golden file is walked and every bug folded in (`skills/gwstack-plan` section 0).
- **Source desk and Build & QA** (`skills/make-dashboard`). The dashboard shows what changed (files changed in 48 hours and uncommitted work across worktrees, by department, with +/- counts and a diff view), build and session cards, the newest QA screenshot, and Reports & logs from finished agents and follow-ups. Read from Git, `artifacts/verify/` and `status.json`.
- **Renamed to gwstack** (for Gorilla Works): `/gwstack`, `skills/gwstack-*`, `scripts/gwstack.py`, plugin `gwstack`. `/bstack` and `scripts/bstack.py` stay as aliases so runs started under the old name keep working.
- **Every agent lights its desk** (`ENGINE.md` section 1). On the first real run the dashboard stayed empty while QA walked 25 files: only the coordinator wrote `status.json`, and only after the plan gate. Now setup, the planner, owners, QA (including reality checks and bug hunts) and the fast lane record themselves with `gwstack.py status agent`, and the dashboard merges `status.json` from every worktree, newest entry winning. Its Freshness line no longer says "offline snapshot" when it is live.

- **`make dashboard`** (`skills/make-dashboard`, `scripts/engine-dashboard.sh`). Feature Studio HQ, the pixel-art department floor with roster, agent activity, verification loops and live feed, opens with one command from any attached repo. Its rooms come from `.engine/departments.yaml`, its live agents from `.engine/status.json`, and its run from `.engine/config.yaml`; `--init` runs `gwstack.py init` on a repo with no run. A published artifact view reads the Linear project live (`board/artifact/linear-feed.js`).
gwstack v2 is a rebuild. v1 turned a small feature into about 360 Linear tickets with a fresh builder and verifier per ticket, up to 9 review rounds and gates that kept growing. v2 keeps the safety floor, Linear and the proof-on-the-running-app practices, and replaces the ticket factory with departments.

- **Setup in one message**: five questions (goal, Linear project, lite or full, feature branch, daily agent-hours), answered once and saved in `.engine/` (`skills/gwstack-setup`).
- **Departments per repo**: the planner proposes 2 to 5 for each repo (for example frontend, backend, QA). Each is one long-lived agent with its own queue; up to 3 agents in a department on disjoint files. Departments are written to `.engine/departments.yaml` and are Linear labels (`department:<name>`).
- **Plan with a walking skeleton and a cap**: milestone 0 is the thinnest end-to-end path with its test; tickets for real work only; milestones cut by feature, never by team (`skills/gwstack-plan`). Adopting an existing Linear project sorts its tickets into real, process and parked.
- **A review loop that ends**: QA on a different model reviews each PR once, blocks only on a failure it can show, and round 2 checks only the fix. No round 3. Findings that do not block go into one Follow-ups list, never new tickets (`skills/gwstack-qa`).
- **The coordinator merges and runs the end-to-end smoke path after every merge**, the full suite at each milestone, and stops on no merge for 2 hours or the daily agent-hours limit (`skills/gwstack-run`).
- **Live status for the dashboard**: `.engine/status.json`, kept valid by `scripts/gwstack.py status`.
- **Kept**: the verify harness (rewritten shorter), `verify-app.mjs`, `ui-check.mjs`, the engine board. Optional extras, off by default: second QA reviewer (on by default for high-risk tickets), blast radius (on for shared contracts), interrogate, formal checks, mutation tests, sampling, independent audit, comment pass, design critique (`skills/gwstack-extras`).
- **Removed**: the router, the briefs, gates, roles pages, principles, ticket fold, ready check, issue standard, the state document, ledger, merge check, CI triage and 15 scripts, the evals and the guide. Every agent now reads `ENGINE.md` (one page) and one skill.
- **Golden acceptance**: the owner's own sample files, their seeds and expected results in `.engine/golden/`; milestone 0 and Done require every one to pass in the real UI. Real files stay gitignored.
- **Fast lane** (`skills/gwstack-fix`): one small fix reproduced as a failing Playwright step, fixed, proven with screenshots and merged in minutes, beside the run.
- **Bug hunt with a visual pass**: QA screenshots every screen and state at each viewport, reads them for layout glitches, and turns each into a failing assertion; up to 3 passes per milestone.
- **v1 cleanup and adopt**: `scripts/gwstack.py scan-v1` lists v1 files; setup removes them after the owner's yes; adopt starts from driving what already works.
- **Small PRs, no ticket cap**: tickets are real work only (no process tickets) with no cap on how many; owners ship each ticket as small PRs (`limits.pr_lines` 300, `limits.pr_max_lines` 600) without new tickets; QA returns an oversized PR for a split before any round; `scripts/gwstack.py pr-size` counts changed non-test lines.
- **Steer by screenshot**: a screenshot alone is a fast-lane fix request; the agent names the problem in one line, starts at once, and replies with before and after screenshots (`skills/gwstack-fix`).
- **Reality check first**: before any plan, every golden file is driven through the real UI with screenshots and every bug logged; the run's checklist shows it as its own step (`skills/gwstack` and `skills/gwstack-plan` section 0).
- Plugin manifest for Claude Code (`.claude-plugin/`).

## v1

The v1 history (v1.0.0 to v1.14.0 and the unreleased changes after it) is in this file at commit 2be976d.
