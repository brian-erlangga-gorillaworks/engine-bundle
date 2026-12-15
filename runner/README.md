# Headless gwstack

[Owner cheat sheet](../docs/gwstack-cheatsheet.md)

## Discovery

Use `$gwstack-chat spec <idea>` for the interactive product interview. Bring an example of a real job and any existing constraints. The interview follows the gaps in the brief. You approve the resulting behavior, defaults and checks before the spec becomes the baseline.

A headless session can prepare a draft. With a configured local Codex checkout, run `python -B runner/gwstack_runner.py spell spec "Describe the goal" --config runner.yaml`. This uses a read-only Codex session. Review `last-spec.json` under the runner state directory. The SDK provider writes `.engine/report.json`. Both return `needs_owner` with a question or request to approve the draft. Exit 1 indicates the approval gate is still open. Inspect the report to distinguish this from a blocked or failed session. Do not retry the same brief or proceed to implementation automatically.

## Codex on Windows

Choose a provider explicitly in the external runner file. Use `provider: codex` with [codex.example.yaml](codex.example.yaml) for ChatGPT sign-in. An omitted provider stops the runner. The separate `provider: claude` example uses API billing.

The runner checks the native CLI's ChatGPT login under the actual worker account before each model session, removes API-key environment overrides and pins ChatGPT login with the OpenAI provider. A key login, missing sign-in or unrecognized status stops work. Never copy a developer login to another host. Run `check` there under the intended account. A remote test pass establishes only the tested revision. See [Codex authentication](https://developers.openai.com/codex/auth/) and [plan usage and credits](https://help.openai.com/en/articles/11369540-using-codex-with-your-chatgpt-plan).

In `runs.jsonl`, `sessions` counts reserved attempts including failures. `launched` records observed CLI launches and `auth_mode` records the login route. Absent fields are unknown. Token counts measure usage, with cached input included in input. They cannot show whether the account used included quota or additional credits. Session and time limits bound attempts, not the number of billed credits. The runner cannot constrain separate services invoked by product tests. Use offline checks on trusted checkouts.

With one builder and `focused_repairs: true`, check and startup simulate the local queue before reserving a session. Each sequential batch needs a build cycle. Add two sessions for sweep and independent review, plus headroom for repairs. Resolve dependency cycles before launch. Group closely related implementation and regression work under one approved outcome at planning time. Keep genuine prerequisites and human decisions explicit. Preinstall the pinned toolchain before a sandboxed run.

See [approved pickup](../docs/approved-run.md#runner-desk) for a single assigned issue. Reserve the full loop for a separately authorized feature checkout.

Full ship requires [executable acceptance checks](../docs/verification.md). Python runs them independently after a clean sweep and before the fresh reviewer. Diagnostic sweeps do not run this extra gate. On Windows use a Python interpreter the Codex sandbox can launch, such as the bundled workspace Python in Codex Desktop. The SDK provider runs checks on the host and needs explicit opt-in in its external runner configuration.

See [timeout recovery and regression settings](../docs/factory.md#using-recovery-in-a-real-project) for the optional retry, inactivity limit and first-case prevention.

Use a dedicated local sprint checkout and one state directory per feature. Python runs the queue, retry limits and completion checks. Each Codex process does substantive work. A builder implements and tests, a sweep checks the feature, and an independent read-only reviewer inspects the final Git diff and acceptance contract. The runner sends findings back for a bounded repair. You can set `codex.reviewer_model` for a different model. The reviewer always gets a new session.

The local runner passes explicit CLI model and effort settings for every session. Build and sweep use Sol 6.2 High. Independent review uses Astra 6.3 High. These defaults come from the bundle template, including on older projects. Override with `codex.model` and `codex.effort` for build and sweep, or `codex.reviewer_model` and `codex.reviewer_effort` for review. The log records requested settings. Availability depends on your account. Discovery and interactive prototype approval stay in chat.

### First run

For a read-only delivery preview, run `python -B runner/gwstack_runner.py shadow --config <config> --github` from the bundle. [Shadow mode](../docs/shadow.md) explains optional tracker data, offline rehearsals and holds. This command runs independently of the ship loop and uses no model sessions.

1. Install Git, Python 3.10+, a current native Codex CLI and the product's toolchain. In PowerShell run `codex login status` and use `codex login` if needed. The [Codex CLI](https://learn.chatgpt.com/docs/non-interactive-mode) reuses your saved login. No Claude packages, API keys or plugin installation are needed for a signed-in ChatGPT user.
2. Use a trusted, clean checkout on the configured **feature** branch. Fetch the latest refs. Keep the base available as `origin/<base>` or a local branch. Finish any other writers first. Keep `.engine/config.yaml`, run state, approved plan and golden expectations current. Git needs a local commit identity. Start the product's local test dependencies separately.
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

Use [launchd](../templates/ci/com.gwstack.runner.plist) to keep the watcher running. Create the trigger and result labels in Linear. Set `linear.project` to the exact project name or UUID when a team has more than one project. Leaving it blank watches the entire team.

- Add `gw:ship` to one issue. The watcher comments the result and replaces the trigger with `gw:done` or `gw:failed` when those labels exist. `gw:loop` is an alias. Feedback labels alone are inert by default, even with a legacy retrigger list. Set `linear.allow_feedback_ship: true` only in a dedicated feature queue where all new and existing unstarted feedback should trigger a full run. Single-issue readiness and holds take precedence.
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
