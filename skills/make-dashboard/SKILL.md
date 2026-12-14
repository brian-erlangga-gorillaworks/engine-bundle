---
name: "make-dashboard"
description: "When the owner says make dashboard, or asks for the studio, the HQ or a live view of the teams and agents, launch Feature Studio HQ for the repo the engine is attached to: the pixel-art department rooms, roster, agent activity, verification loops and live feed."
---

# Make dashboard

One command opens Feature Studio HQ on the owner's machine for the repo you are working in. The page is the engine's own `board/studio.html` with `studio.css`, `studio.js` and `studio-loops.js`, served unchanged by `scripts/engine_studio_live.py`. Never restyle it, copy it into the product repo, or generate a new page: the owner wants the same look and behaviour on every repo. The full guide is [docs/FEATURE-STUDIO.md](../../docs/FEATURE-STUDIO.md).

## 1. Launch

From the product repo root, with `<engine>` the path to this engine checkout (or the installed gwstack plugin's folder):

```sh
<engine>/scripts/engine-dashboard.sh
```

It finds the repo's run, chooses the worker source, starts the read-only loopback server on port 8766 and opens the page. It picks, in order:

| What it finds | What the floor shows |
|---|---|
| A Codex session (`CODEX_THREAD_ID` is set) | This chat and its child agents, live (`--codex-root`), plus the run's tickets when there is a run |
| A v2 `.engine/config.yaml` (`version: 2`), or one v1 `.engine/runs/<slug>/run.yaml` | That run: tickets, worker check-ins, proofs, verification loops (`--run`) |
| No run, but a Codex home (`~/.codex`) | This PC's recent Codex activity (`--codex-pc`) |
| Nothing | Exit 2 with the offline demo link and the `--init` hint |

- Several runs: add `--run <slug>`.
- A repo with no run: add `--init <feature-slug>` (and `--name "<title>"`). With the v2 engine it runs `scripts/gwstack.py --repo . init`; on a v1 engine it writes a minimal `.engine/runs/<slug>/run.yaml` (slug, remote, current branch). Neither overwrites an existing run. Ask the owner for the slug only when the feature has no obvious name; otherwise use the Linear project's slug.
- Anything else the serve command takes goes after `--`, for example `-- --issues issues.json --state state.md --proofs proofs.json`.
- Running headless (cloud session, remote shell): add `--no-open` and tell the owner the printed `http://127.0.0.1:<port>` address is on that machine only.
- `--print` shows the exact serve command without starting it.

Tell the owner the address in one line. The server runs until Ctrl+C. It writes nothing to Linear or GitHub, and a browser refresh never creates activity.

## 2. Departments come from the repo

The rooms are the repo's own departments, saved by setup in `.engine/departments.yaml`, so a game gets Gameplay, Art and QA rooms and a web app gets Frontend, Backend and QA:

```yaml
departments:
  - name: Gameplay      # room title and check-in --department value
    room: code          # pixel-art room: design, code, art, qa, ops or data
    color: "#83d7c5"    # optional
    labels: [department:gameplay, mechanics]   # Linear labels that route a ticket here
```

Unassigned is always added last. Other keys (`owns`, `model`, `commands`) belong to the engine and the page ignores them. With no file the floor shows Frontend, Backend, Design, QA and Coordination. A malformed file stops the page with its error rather than hiding a department.

## 3. Fill the floor

Each desk lights only from real evidence: a native Codex turn, or a check-in someone actually reported.

- **Codex workers** appear on their own. Name each worker with a seat from `templates/engine/studio-seats.example.json` (`frontend_builder`, `qa_verifier`, ...) so it sits in the right department; copy that file to `.engine/studio-seats.json` in the product repo to change seats.
- **The coordinator's status file**: the v2 coordinator keeps `.engine/status.json` with `scripts/gwstack.py status` (agents with id, role, department, ticket, state, updated_at; tickets with id, title, department, state, round, pr; `run.state`); every agent in it is a desk and every ticket is in the review gallery, refreshed every two seconds. An agent still `working` after the stall window shows offline; `run.state: paused` pauses the view.
- **Anything else** (a Claude, ChatGPT or other worker the status file does not list) has no native feed. The coordinator checks it in when it starts, waits, hands off or ends:

```sh
python <engine>/scripts/engine_studio_live.py check-in --run <slug> --worker frontend-builder \
  --role builder --department Frontend --status active --issue DEMO-42
```

`--department` takes a name from the repo's departments. Give a builder and its independent verifier the same `--issue` so the Verification loops panel joins them.

## Source desk and Build & QA

- **Source desk**: files changed in the last 48 hours on each worktree's branch, plus uncommitted changes in every worktree, newest first, with +/- line counts and age. Tabs split them by department (the `owns` folders in `.engine/departments.yaml`). Selecting a file shows its diff. Untracked files, anything under `.engine/` and files that look like secrets (`.env`, `*.key`, `*secret*`) are never listed.
- **Build & QA cards**: the last commit on the branch, the newest verify-harness session under `artifacts/verify/` (running or stopped, log count), and `run.state`. Beside them, the newest QA screenshot from `artifacts/verify/` in any worktree.
- **Reports & logs**: agents in `status.json` that finished (`Passed` for QA, `Done` otherwise) or failed, and the coordinator's follow-ups (`Notes`), with their age.

All of this is live on the loopback server only; the published Claude page shows the floor without it.

## 4. View it inside Claude (no localhost)

Where the owner wants the floor in the Claude app instead of a browser tab on their PC, publish it as an artifact page: the engine's `board/studio.html`, `studio.css`, `studio.js`, `studio-loops.js` and `board/artifact/linear-feed.js` (fill its `PROJECT`, `TITLE` and `DEPARTMENTS` from the run), with `<script src="linear-feed.js"></script>` before `studio-loops.js` and the page's CSP meta tag removed. Declare the `mcp` capability for the `Linear` connector with the tool `list_issues`. The page reads the project live with the viewer's own Linear access every minute. Linear has no agent identity, so there a desk is a ticket being worked: In Progress is a builder, In Review a verifier, Done in the last 24 hours, open and labelled `needs owner` or `agent-blocked` blocked on the owner.

## 5. Limits

- The page is a view. It cannot start a worker, approve a PR or close a ticket; Linear and the coordinator stay the record (`skills/engine-board` is the live Linear board).
- Local only: check-ins and the Codex adapter read this computer. Workers on other machines show up through `--state` or a relayed check-in.
