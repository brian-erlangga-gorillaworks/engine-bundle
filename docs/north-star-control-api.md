# North Star project control API

Data for the Build & tests lifecycle page of any configured project: preflight readiness with fix
actions, the Start confirm dialog, holds, the decisions inbox, live run numbers and concurrency.
The page owns all UI; this API only returns JSON and runs fixed actions.

Server: `runner/desk_control.py` (dashboard side) and `runner/desk_control_remote.py` (fixed worker
script sent over Arc; the dashboard sends it data, never code). Wired in `runner/runner_desk.py`.

## Project settings

Saved in `projects.json` beside `pilot.db`. Until a project is saved there, `runner/desk_projects.seed.json`
supplies it (the PDF Timesheet Import project, as it runs today on minisforum4 from `~/pdf-run`).

| field | rule |
|---|---|
| `name` | 1 to 80 characters |
| `host` | one of `desk_fleet.HOSTS` |
| `home` | `~/folder` on that machine, no `..` |
| `spell` | `ship`, `sweep` or `ticket` |
| `brief` | 1 to 2000 characters, no control characters |
| `launcher` | script in `home`, default `run.sh` |

The worker reads `runner.yaml` in `home` for `state_dir`, `repo` and `provider`, and starts
`setsid nohup <home>/<launcher> <name> spell <spell> <brief>`.

## Read: `GET /api/control/<project-uuid>`

Headers as for every read: `X-Desk: read`. The project must be one the dashboard has listed (otherwise 404).
Answers from cache and refreshes in the background: status every 20 s, readiness every 5 min,
Linear decisions every 2 min. `checking: true` means a refresh is still running; poll again.

```jsonc
{
  "api": 1,
  "project": "<uuid>",
  "configured": true,                 // false: only holds/preflight/needsInput below, plus hosts and suggested
  "checking": false,
  "config": {"name","host","home","spell","brief","launcher"},

  // Preflight list. One row per check; Start needs every required row ok.
  "preflight": [
    {"id": "gh", "label": "GitHub CLI signed in", "ok": false, "required": true,
     "detail": "Sign in with a one-time code.",
     "fix": {"op": "login", "tool": "gh", "label": "Sign in"}},          // null when ok
    {"id": "clean", "label": "Repository has no local changes", "ok": true, "required": false, "detail": "…", "fix": null}
    // ids: assignment, unreachable, checking (no answer yet), python, git, home, launcher, runner, repo,
    //      clean (soft), gh, claude, codex, linear, disk
  ],
  "canStart": false,
  "startBlocked": "GitHub CLI signed in: Sign in with a one-time code.",   // "" when canStart

  // Start confirm dialog fields.
  "confirm": {
    "title": "Start PDF Timesheet Import",     // "Resume …" when paused
    "host": "minisforum4", "home": "~/pdf-run", "spell": "ship", "launcher": "run.sh", "brief": "…",
    "agents": 4,                                // current agents-at-once limit
    "resumes": false,
    "command": "run.sh <name> spell ship <brief>",
    "pendingDecisions": 0,                      // answered, written to plan.md at this Start
    "openDecisions": 1,                         // still unanswered
    "notes": ["1 open decision(s) stay parked until answered."]
  },

  // Needs-your-input cards: decisions first, then holds that are not preflight rows.
  "needsInput": [
    {"id": "decision:SBX-7", "kind": "decision", "ticket": "SBX-7", "title": "Which rounding rule…",
     "source": "linear",                        // linear | plan (parked row in plan.md) | report (needs_owner)
     "url": "https://linear.app/…", "pending": false,
     "detail": "Your answer goes to Linear as a comment and into plan.md under Owner decisions.",
     "action": {"op": "decide", "ticket": "SBX-7", "label": "Record decision", "answer": true}},  // null when pending
    {"id": "hold:review-hold", "kind": "hold", "title": "A pull request is waiting for owner review: PR #12",
     "detail": "", "soft": false,
     "action": {"op": "unhold", "hold": "review-hold", "label": "Mark reviewed", "answer": false}}
    // hold ids: paused (op start), review-hold / sweep-hold / run-stopped (op unhold),
    //           last-stop (op start), rate-limits (op concurrency, with a suggested "value"; soft)
  ],

  // Live run.
  "run": {
    "state": "running",                        // running | paused | idle | checking | unknown (unreachable)
    "reason": "Working: build.",
    "agents": [{"id","role","department","ticket","model","state","note","started_at","updated_at"}],
    "tickets": {"done": 4, "todo": 1, "parked": 1},
    "done": 4, "total": 6,
    "eta": 70,                                  // seconds, from progress since Start; null until known
    "rateLimits": {"count": 1, "last": "23:50:31 API error 429 …"},
    "concurrency": 2, "override": true,         // override: set from North Star, else project config
    "liveConcurrency": true,                    // false: this machine's engine ignores the override
    "log": "ship-20261217-235018.log", "tail": "…last 1500 characters…",
    "ship": {"state","reason","branch","head","builds","sweeps","reviews","sessions","cost_usd","updated_at"},
    "head": "aaaaaaa", "started": 1797569190, "checked": 1797569250
  },

  // Raw data the fields above are built from, kept for detail views.
  "readiness": {"items": […], "checked": 1797569190, "error": null},
  "holds": [{"id","reason","fix","soft","detail"}],
  "decisions": [{"id","title","url","source","state","labels","pending","plan"}],
  "logins": {"gh": {"state","url","code","needsCode","tail","at"}},
  "assigned": ["minisforum4"],                  // machines with this project in Machines
  "hosts": ["minisforum4", …]
}
```

## Act: `POST /api/control`

Headers as for every write: `X-Desk: draft`, `Content-Type: application/json`, and `Origin`. Only the
local Windows owner may act (`{"error":"owner"}` otherwise). Every packet is `{"op", "project", …}` with
exactly the keys listed. Most ops answer with the fresh read view plus `result`.

| op | extra keys | does |
|---|---|---|
| `configure` | `config` (fields above) | validates and saves project settings; answers the view plus `saved` |
| `refresh` / `ready` | none | re-reads status / readiness now |
| `start` | none | refuses with `not-ready` while a required preflight row fails; writes answered decisions to plan.md, clears `paused`, launches |
| `pause` | none | writes `state/paused`; the runner stops after its current step |
| `concurrency` | `value` 1 to 12 | writes `state/max_agents`; applies at the next dispatch where `liveConcurrency` |
| `unhold` | `hold`: `review-hold`, `sweep-hold`, `paused`, `run-stopped` | releases that hold (the hold file is kept as `.released-<time>.json`) |
| `decide` | `ticket`, `answer` (1 to 1500 characters) | Linear issue: comment plus owner labels removed. Plan row: answer under `## Owner decisions` and `parked` → `todo`; while running it waits for the next Start |
| `login` | `tool`: `gh`, `claude`, `codex` | starts sign-in on the machine; answers `{"login": {"state","url","code","needsCode","tail"}}` |
| `login-poll` | `tool` | reads sign-in progress (`state`: `running`, `done`, `failed`) |
| `login-send` | `tool`, `code` | sends the code Claude shows after the browser sign-in (`needsCode: true`) |

Errors come back as `{"error": "<reason>"}` with HTTP 200: `invalid`, `unconfigured`, `not-ready`, `ticket`,
`code`, `remote` (the worker answered with an error), `owner`, `unreachable`, and `uncertain` for a start
whose answer was lost (it may have launched; refresh before trying again).

Sign-in: GitHub and Codex use a device code (show `url` and `code`). Claude Code has no device-code flow,
so `url` is the sign-in link and the page asks for the code Claude shows afterwards (`login-send`).

## Trying it without a real machine

`python -B scripts/desk_sandbox.py --port 8798` serves the real dashboard and this API with a simulated
worker (two projects, sign-in, holds, decisions, a run that progresses and hits rate limits). Never use
8794 or 8797. `scripts/tests/test_desk_control.py` runs the worker script on a temp folder.
