# Headless gwstack

[Owner cheat sheet](../docs/gwstack-cheatsheet.md)

## Synthetic Linear trigger

Run `python3 -B runner/rehearse_triggers.py` on Python 3.10+ from the bundle root.
Allow about a minute, or add `--interval 2` for a short run. There is no live mode.

1. A loopback HTTP server receives a signed synthetic Issue update adding the
   fixture's `agent-ready` label ID. After checking the signature, timestamp,
   organization, team and project, it checks current fixture eligibility and
   commits a job to SQLite before returning HTTP 200.
2. A worker claims that job and runs the engine's offline delivery decision
   tests in a child process. No event can supply a command. The worker records
   success or failure locally. Duplicate deliveries and repeated notifications
   for the same ready period share one job.
3. The next scheduled scan picks up a second ready ticket whose event was
   deliberately withheld. Assigned, done and blocked examples stay out of the
   queue. The JSON report includes both sources and timestamps in milliseconds.
   The receiver closes and the temporary database goes away on exit.

Run `python3 -B -m unittest scripts.tests.test_trigger_pilot` for additional
checks including cancellation, competing claims and timeout handling.

This exercise substitutes a fixture for the Linear API. For a live pilot,
register a team-scoped [Issue webhook](https://linear.app/developers/webhooks)
at an approved public HTTPS service. Keep runners private and let them pull work.
Resolve label IDs for the selected team and recheck the actual issue before
dispatch. Use durable shared claims and recovery for interrupted jobs. Keep the
scheduled reconciliation pass to catch missed events. The example's local
database, hardcoded fixture IDs and temporary signing key are for testing only.

## One-issue pickup probe

`runner/pickup_probe.py` accepts a fresh Linear connector snapshot on stdin.
Run it through the authenticated SSH connection on a single private runner.
Pin `--issue`, `--uuid`, `--team` and `--project` to the selected sandbox issue's
identifier, issue UUID, team UUID and project UUID ahead of time. Reuse the
same private directory with `--state` for every poll. Only send the following
connector fields, including explicit nulls for empty associations.

```text
id uuid teamId projectId status statusType labels assigneeId delegateId archivedAt
```

The probe expects an unassigned, undelegated Todo with just the human-applied
`agent-ready` label. It runs the fixed offline decision tests once per issue
UUID. Repeat calls return the original job and `executed: false`. A failed or
interrupted probe holds for inspection. The caller reads the JSON receipt,
rechecks the issue, checks for an existing receipt comment and relays the
result through Linear. No tracker credentials are required on the runner.
This is a one-time check. There is no persistent watcher or delivery step.

## Offline rehearsal on Linux

Run `python3 -B runner/rehearse.py` from the bundle root with Python 3.10+, Git,
Node and [Playwright with Chromium](../docs/factory.md#repeatable-trial).
Use a writable temporary directory. No product checkout, account or tracker
configuration is needed. The command accepts no arguments.

The test suites exercise synthetic tracker snapshots, both provider adapters,
review, recovery and the watcher. Two scripted trials use one and two builders.
Each must detect all three failures (exit 42), apply known fixes, pass unchanged
checks (exit 0), and reproduce the reviewed commit in a disposable Git repository.
The JSON summary goes to stdout and test results go to stderr.

The rehearsal uses scripted model responses. A pass leaves model access, live
review quality, multi-machine ticket ownership and delivery permissions untested.
Keep the watcher off until those are verified separately. For the first model
trial use one disposable feature, one builder and no publishing permissions.

## Codex on Windows

Full ship requires [executable acceptance checks](../docs/verification.md). Python runs them independently after a clean sweep and before the fresh reviewer. Diagnostic sweeps do not run this extra gate. On Windows use a Python interpreter the Codex sandbox can launch, such as the bundled workspace Python in Codex Desktop. The SDK provider runs checks on the host and needs explicit opt-in in its external runner configuration.

See [timeout recovery and regression settings](../docs/factory.md#using-recovery-in-a-real-project) for the optional retry, inactivity limit and first-case prevention.

Use a dedicated local sprint checkout and one state directory per feature. Python runs the queue, retry limits and completion checks. Each Codex process does substantive work. A builder implements and tests, a sweep checks the feature, and an independent read-only reviewer inspects the final Git diff and acceptance contract. The runner sends findings back for a bounded repair. You can set `codex.reviewer_model` for a different model. The reviewer always gets a new session.

The local runner passes explicit CLI model and effort settings for every session. Build and sweep use Sol 6.2 High. Independent review uses Astra 6.3 High. These defaults come from the bundle template, including on older projects. Override with `codex.model` and `codex.effort` for build and sweep, or `codex.reviewer_model` and `codex.reviewer_effort` for review. The log records requested settings. Availability depends on your account. Discovery and interactive prototype approval stay in chat.

### First run

For a read-only delivery preview, run `python -B runner/gwstack_runner.py shadow --config <config> --github` from the bundle. [Shadow mode](../docs/shadow.md) explains optional tracker data, offline rehearsals and holds. This command runs independently of the ship loop and uses no model sessions.

1. Install Git, Python 3.10+, a current native Codex CLI and the product's toolchain. In PowerShell run `codex login status` and use `codex login` if needed. The [Codex CLI](https://learn.chatgpt.com/docs/non-interactive-mode) reuses your saved login. No Claude packages, API keys or plugin installation are needed for a signed-in ChatGPT user.
2. Use a trusted, clean checkout on the configured **feature** branch. Fetch the latest refs. Keep the base available as `origin/<base>` or a local branch. Finish any other writers first. Keep `.engine/config.yaml`, departments, run state, approved plan and golden expectations current. Git needs a local commit identity. Start the product's local test dependencies separately.
3. From the bundle root run `Copy-Item .\runner\codex.example.yaml "$HOME\notes-search.yaml"` once. Edit the copy for your checkout, state directory and base. Use forward slashes in YAML. If PATH only offers a script shim, point `codex.cli` at the actual native executable.
4. Run the commands below individually. The check validates the CLI login, [Windows sandbox](https://learn.chatgpt.com/docs/windows/windows-sandbox), current branch, known upstream and checkout. It cannot discover unpushed edits in another checkout or prove that the app works.

```powershell
$cfg = "$HOME\notes-search.yaml"
$runner = ".\runner\gwstack_runner.py"
python $runner check --config $cfg
python $runner spell "sweep --report-only" --config $cfg
python $runner spell ship --config $cfg
```

`spell ship` and `loop` run the same headless loop. A report-only sweep is useful when adopting an existing feature. Check the findings in `.engine/sweep/` and `last-sweep.json` under the configured state directory. A completed diagnostic can contain failures. Only the full loop may report readiness. The CLI stays attached to the terminal and exits with a nonzero code on a stop. Sleep or closing the terminal can interrupt a run.

### Controls and boundaries

Read [Parallel builds and evaluation](../docs/factory.md) for builder limits and proof jobs. [Autonomous selection](../docs/autodelivery.md) is a separate one-shot command, disabled for writes by default.

- Use `python $runner status --config $cfg` from another terminal with the same variables. Replace `status` with `pause` to stop between phases. Use `resume` to clear the runner marker and start the loop again. A separate project pause in `.engine/status.json` still applies.
- Each invocation of `codex exec` reserves one session, including timeouts. Daily limits reset at midnight UTC per state directory. A build, sweep and review can use three sessions. A repair may require three more. Limits bound launches and wall time per call. Token usage and plan consumption vary. Inspect `runs.jsonl` for input, cached input, output and timing. Cached input is part of the input count. Do not use the Claude dollar budget in this config.
- This mode reads the **local plan**. It disables Linear dispatch, posting, remote notifications and implicit CLI user config. The runner uses `workspace-write` for build and test tools and `read-only` for review. The check expects shell access without approvals. Use a trusted repo, no production credentials and local test infrastructure that works within the sandbox. Standalone model sessions can have different tools from the desktop chat.
- The builder returns its edited file list. Python checks the branch, exact paths and risk rules, then makes a **local** commit. Strict PR work, risky paths, acceptance changes and uncertain eval changes stop for review. Inspect any uncommitted files after a stop. The ship loop never pushes or merges. The independent reviewer checks the resulting branch against its base. Keep the diff reviewable.
- [PR verification and controlled delivery](../docs/delivery.md) run separately. Only an explicitly enabled, allowlisted `deliver --apply` or separately delegated `autodeliver --apply` can publish through this Codex runner. Leave these disabled during discovery.
- For interactive discovery, mock review and ticket decisions, use the matching playbook in chat. The Codex runner supports `ship`, `ship once` (build only), and a report-only `sweep`. Use `ship` for the complete verification loop. A raw slash command in PowerShell has no meaning.

## Claude Agent SDK on a Mac mini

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

1. A builder uses the [queue playbook](../skills/gwstack-run/SKILL.md) to pick independent work. The builder tests the change and updates Git and the local plan or Linear snapshot. A progress report or turn limit can resume in another session, bounded by `loop.max_cycles`. See [feature context](../docs/context.md) for Codex selection, traceability, usage and repair limits.
2. Python checks the queue and local feature checkout. A separate sweep runs the app, golden checks, end-to-end suites, polish checks and applicable pipeline eval. Python validates the reported counts against the done contract. Failed checks route to a builder within `limits.hunt_passes`.
3. A new read-only Claude SDK session reviews the merge-base diff against the done contract. It uses the project's Claude QA tier, with no builder conversation, shell, project hooks or write tools. Keep the base ref available locally. A concrete finding requires another commit, sweep and fresh review, within `limits.review_rounds`. The runner checks the branch and full SHA again before inviting you to test.

Keep `.engine/queue.json`, `.engine/report.json`, `.engine/sweep/` and eval runs local. State in `ship.json` records the last phase. A new run reconciles Git and current tickets and requires fresh evidence. It never reuses a prior clean review.

The design follows [OpenAI’s Symphony orchestration pattern](https://openai.com/index/open-source-codex-orchestration-symphony/) for scripted scheduling and [Anthropic’s guidance on combining roles with shared context](https://claude.com/resources/articles/building-agents-when-to-fold-subagents-into-your-main-agent-loop). [Independent evaluation](https://www.anthropic.com/research/harness-design-long-running-apps) keeps the final review separate. To measure the change, run the same ten representative tickets on both versions with model, budget and concurrency held constant. Compare spend, time, review findings and defects after acceptance. A lower token count alone cannot establish equivalent quality.

## What keeps it safe
- `permission_mode="dontAsk"` with an allow list: anything else is denied, never prompted.
- A `PreToolUse` hook (`guard_bash`) denies pushes to `base_branch` and `protected_branches`, force pushes, branch deletes, raw merges (`gh pr merge`, the merge API) and deploy or infrastructure commands. A hook's deny holds in every permission mode.
- Leave PR merges to the [external Codex delivery gate](../docs/delivery.md). With no Codex delivery configuration, hold for the owner. A Claude QA report alone cannot authorize a merge.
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

### First local run from Desk

Start Desk on the computer that will run the app. In Work, select a project and choose **Run locally** (for the prepared Notes demo, **Run from GitHub**). Add the GitHub repository URL to the Linear project's resources once for team discovery, or enter an owner/repository in Desk. Each developer needs GitHub CLI access and a running Linux Docker engine. A runner, model, README and previous checkout are all optional.

Desk reads the default branch and shows a specific commit for review before starting. It supports single-service Node 22 apps with npm at the repository root. It looks for dev, start, then server.js. The app must serve HTTP on 0.0.0.0 at PORT 3000. Source is limited to 48 MiB and about 6,000 files. Dependencies install with lifecycle scripts disabled. The container runs repository code with network access. Use trusted projects only. Desk passes no host credentials or bind mounts. Apps needing secrets, databases, other runtimes, build steps or private dependencies may require manual setup. Reopen the same action to open or stop the preview. Stop before restarting Desk, since preview handles live in memory. Orphaned containers can be identified in Docker by the label `runner-desk=local-preview`.

Shared design links and images come from Linear project resources and mock or design documents. Optional team repository suggestions, guides and pinned team demos are data in `board/runners/teams.json`. Team demos are separate from project approvals. Each viewer uses their own access.

Sign-in checks are timestamped in the local Desk database. To enable optional sharing of profile labels and last successful check times, set `RUNNER_DESK_SHARED_DIR` to an existing absolute path to the same access-controlled team folder on each developer's computer before starting Desk. After a fresh successful check, choose **Share profile label and check**. This publishes only the host, provider, profile identifier, label and timestamp. Use non-sensitive labels. Teammates still check their own sign-in on the runner. The folder does not synchronize assignments, reservations or credentials. Remove the matching profile JSON from the shared folder to withdraw a listing.
