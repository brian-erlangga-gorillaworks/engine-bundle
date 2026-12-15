# gwstack runner: the spells, headless, on a Mac mini

One machine, one project, building on its own. The runner is a small [Claude Agent SDK](https://code.claude.com/docs/en/agent-sdk/overview) program that loads this repo as a plugin and sends the same spells you type in Claude Code (`/gwstack:ship`, `/gwstack:sweep`, ...). There is one bundle: nothing is forked for headless use.

```
Linear label gw:ship ─┐                       ┌─> comment on the issue / PR
GitHub "/gw ship"   ──┼─> gwstack_runner.py ──┤   (outcome, golden, pipeline eval, bugs, cost)
cron / launchd      ──┘   (Agent SDK, one     └─> "Ready for your QA pass" when /ship is done
                           project per mini)
```

## Set up a mini (about 15 minutes)
1. A macOS user just for the runner. Install Python 3.10+, Node 18+, `gh`, and the product repo's own toolchain.
2. `git clone` this repo and the product repo. Check out the product repo's feature branch. Give the user git credentials that can push to it (a deploy key or a fine-grained token). Branch protection on `main` is your second lock; the runner's own guard is the first.
3. `pip install -r runner/requirements.txt` (the `claude-agent-sdk` package).
4. Put the keys in `~/gwstack/keys.env` (`chmod 600`): `export ANTHROPIC_API_KEY=...` and, for Linear, `export LINEAR_API_KEY=...`. The Agent SDK uses API keys, not a claude.ai login.
5. Copy `runner/runner.example.yaml` to `~/gwstack/runner.yaml` and fill in the repo, Linear team, budgets and where to ping you.
6. `python3 runner/gwstack_runner.py check --config ~/gwstack/runner.yaml`.

## Run it
| You want | Run |
|---|---|
| One spell now | `gwstack_runner.py spell ship --config ~/gwstack/runner.yaml` (any of `spec`, `mock`, `ticket`, `ship`, `sweep`, `'sweep --fix'`) |
| Post the result somewhere | add `--post linear:DEMO-123` or `--post github:OWNER/REPO#12` |
| Build until ready for your manual QA | `gwstack_runner.py loop --config ...`: runs `/ship` (which builds, sweeps, fixes and polishes) and resumes it in a fresh session if one ends early, up to `loop.max_cycles`, then pings you |
| The machine picks up work by itself | `gwstack_runner.py watch --config ...`, kept alive by launchd (`templates/ci/com.gwstack.runner.plist`) |
| Trigger from GitHub | copy `templates/ci/gwstack-spell.yml` into the product repo, register the mini as a self-hosted runner with the label `gwstack`, then use Run workflow or comment `/gw ship` |

**Watch mode.** Add a label to a Linear issue in the configured team and the mini picks it up within `poll_minutes`: `gw:spec`, `gw:mock`, `gw:ticket`, `gw:ship`, `gw:sweep`, or `gw:loop`. When it finishes it comments the result on the issue and swaps the label for `gw:done` or `gw:failed` (create those two labels once). A new unstarted issue labelled `bug` or `feedback` (your manual QA findings) restarts the loop, so what you find goes straight back in.

## What keeps it safe
- `permission_mode="dontAsk"` with an allow list: anything else is denied, never prompted.
- A `PreToolUse` hook (`guard_bash`) denies pushes to `base_branch` and `protected_branches`, force pushes, branch deletes, raw merges (`gh pr merge`, the merge API) and deploy or infrastructure commands. A hook's deny holds in every permission mode.
- Merges go only through the review gate (`scripts/gwstack_review.py merge`): low-risk PRs into the feature branch merge with no human, risky ones wait for your one review, and nothing ever merges into the base branch.
- Spend: `budget.run_usd` per spell (the SDK's `max_budget_usd`) and `budget.daily_usd` per UTC day; at the cap it stops and pings you.
- The spells' own safety floor (`ENGINE.md` section 5) and real-data rules apply unchanged.
- Every run is appended to `~/.gwstack-runner/runs.jsonl` with its time, cost, tokens and outcome.

## Several projects
One mini per project, each with its own `runner.yaml`, its own Linear team or project, and its own feature branch. You steer each project's lead from its Linear issues and its pings, the same way you would steer a coordinator session.

## Models
Two places, nothing else:
- **Per project, per role**: `models:` in the product repo's `.engine/config.yaml`, for `lite` and `full` mode: `planner`, `coordinator` (the lead), `owner` (builders), `qa` (review and the done contract) and `sweeper` (walking screens and reading logs in `/sweep`), each with a model id and an effort. Every agent the spells start uses `gwstack.py dispatch <role>`, so this is the one switch. Defaults: lite runs builders and the lead on Sonnet 5.5, QA on Opus 5.5, sweepers on Haiku 5.5; full moves builders and the lead to Opus 5.5 and QA to Fable 5.2. The planner, which runs `/spec`, `/mock` and `/ticket`, is Fable 5.2 in both.
- **Per machine**: `model` and `effort` in `runner.yaml` override the lead only. Leave them empty to use the project's `coordinator`.

Spend: `budget.run_usd` per session, and `budget.daily_usd` per day, after which the loop stops and pings you. Interactively, `limits.daily_agent_hours` in `.engine/config.yaml` does the same.
