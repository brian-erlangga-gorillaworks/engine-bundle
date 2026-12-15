# gwstack on a Mac mini

[Owner cheat sheet](../docs/gwstack-cheatsheet.md)

One machine, one project, building on its own. The runner is a small [Claude Agent SDK](https://code.claude.com/docs/en/agent-sdk/overview) program that loads this repo as a plugin and sends the same spells you type in Claude Code (`/gwstack:ship`, `/gwstack:sweep`, ...). Both modes share the same playbooks.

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

## Start once, then use Linear

From the engine checkout, with the configured keys in the runner environment, run

```sh
cfg="$HOME/gwstack/runner.yaml"
python3 runner/gwstack_runner.py check --config "$cfg"
python3 runner/gwstack_runner.py watch --config "$cfg"
```

Use [launchd](../templates/ci/com.gwstack.runner.plist) to keep the watcher running. Create the trigger and result labels in Linear. Set `linear.project` to the exact project name or UUID when a team has more than one project. Leaving it blank watches the entire team, including existing unstarted bugs and feedback on the first poll.

- Add `gw:ship` to one issue. The watcher comments the result and replaces the trigger with `gw:done` or `gw:failed` when those labels exist. `gw:loop` is an alias. Filing a new unstarted `bug` or `feedback` issue starts another pass. The watcher groups new findings into one run.
- Other labels run one spell each. Choose `gw:spec`, `gw:mock`, `gw:ticket` or `gw:sweep`. A standalone sweep just finds bugs.
- The watcher polls every `poll_minutes` with no model calls while idle. Failed result posts are retried from local state without repeating the work. A timeout after Linear receives a comment can duplicate that comment.

## Local controls

Run `python3 runner/gwstack_runner.py <command> --config "$cfg"` with one of the following commands.

| Command | Behavior |
|---|---|
| `loop` or `spell ship` | Run through independent review now. With no Linear key, use the local plan. |
| `spell 'ship once'` | Build only. This cannot certify manual QA readiness. |
| `spell sweep` | One inspection. Add `--post github:OWNER/REPO#12` or `--post linear:DEMO-123` to post a result. |
| `status` | Last phase, revision, passes, estimated spend, pause and stop reason. No API key needed. |
| `pause` | Stop new dispatches at the next phase boundary. An active SDK session finishes first. |
| `resume` | Clear the runner pause. For a stopped run submit `gw:ship` again or use `loop`. A separate project hold in `.engine/status.json` must also be resolved. |

For GitHub, copy [the workflow](../templates/ci/gwstack-spell.yml) into the product repo and register the mini as a self-hosted runner labeled `gwstack`. Use Run workflow or comment `/gw ship`. All entry points for one machine must share one `state_dir`. The process lock permits one active run at a time.

## How a shipping run works

1. A builder uses the [queue playbook](../skills/gwstack-run/SKILL.md) to pick independent work. The builder tests the change and updates Git and the local plan or Linear snapshot. A progress report or turn limit can resume in another session, bounded by `loop.max_cycles`.
2. Python checks the queue and local feature checkout. A separate sweep runs the app, golden checks, end-to-end suites, polish checks and applicable pipeline eval. Python validates the reported counts against the done contract. Failed checks route to a builder within `limits.hunt_passes`.
3. A new read-only Claude SDK session reviews the merge-base diff against the done contract. It uses the project's Claude QA tier, with no builder conversation, shell, project hooks or write tools. Keep the base ref available locally. A concrete finding requires another commit, sweep and fresh review, within `limits.review_rounds`. The runner checks the branch and full SHA again before inviting you to test.

Keep `.engine/queue.json`, `.engine/report.json`, `.engine/sweep/` and eval runs local. State in `ship.json` records the last phase. A new run reconciles Git and current tickets and requires fresh evidence. It never reuses a prior clean review.

The design follows [OpenAI’s Symphony orchestration pattern](https://openai.com/index/open-source-codex-orchestration-symphony/) for scripted scheduling and [Anthropic’s guidance on combining roles with shared context](https://claude.com/resources/articles/building-agents-when-to-fold-subagents-into-your-main-agent-loop). [Independent evaluation](https://www.anthropic.com/research/harness-design-long-running-apps) keeps the final review separate. To measure the change, run the same ten representative tickets on both versions with model, budget and concurrency held constant. Compare spend, time, review findings and defects after acceptance. A lower token count alone cannot establish equivalent quality.

## What keeps it safe
- `permission_mode="dontAsk"` with an allow list: anything else is denied, never prompted.
- A `PreToolUse` hook (`guard_bash`) denies pushes to `base_branch` and `protected_branches`, force pushes, branch deletes, raw merges (`gh pr merge`, the merge API) and deploy or infrastructure commands. A hook's deny holds in every permission mode.
- Merges go only through the review gate (`scripts/gwstack_review.py merge`): low-risk PRs into the feature branch merge with no human, risky ones wait for your one review, and nothing ever merges into the base branch.
- One `budget.run_usd` allowance covers all sessions in the invocation. Each SDK call gets the smaller of the remaining run and UTC day allowances. The runner reserves that amount before starting, then records the SDK estimate. A crash or unknown cost leaves the reservation in place. Check the ledger before retrying.
- The spells' own safety floor (`ENGINE.md` section 5) and real-data rules apply unchanged.
- Every run is appended to `~/.gwstack-runner/runs.jsonl` with its time, cost, tokens and outcome.

## Several projects
One mini per project, each with its own `runner.yaml`, its own Linear team or project, and its own feature branch. You steer each project's lead from its Linear issues and its pings, the same way you would steer a coordinator session.

## Models
Two places, nothing else:
- **Per project, per role**: `models:` in the product repo's `.engine/config.yaml`, for `lite` and `full` mode: `planner`, `coordinator` (the lead), `owner` (builders), `qa` (review and the done contract) and `sweeper` (walking screens and reading logs in `/sweep`), each with a model id and an effort. Every agent the spells start uses `gwstack.py dispatch <role>`, so this is the one switch. Defaults: lite runs builders and the lead on Sonnet 5.5, QA on Opus 5.5, sweepers on Haiku 5.5; full moves builders and the lead to Opus 5.5 and QA to Fable 5.2. The planner, which runs `/spec`, `/mock` and `/ticket`, is Fable 5.2 in both.
- **Per machine**: `model` and `effort` in `runner.yaml` override the lead only. Leave them empty to use the project's `coordinator`.

Compare runs using `runs.jsonl`. Sum each phase once. `tokens_in` already includes `tokens_cache_read` and `tokens_cache_creation`. Track elapsed time, spend and defects per accepted change together. SDK estimates can differ from the provider invoice.
