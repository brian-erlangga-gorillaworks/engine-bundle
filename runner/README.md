# Headless gwstack

For concurrent tuning and implementation see [experiment ownership](../docs/experiment-ownership.md).

[Owner cheat sheet](../docs/gwstack-cheatsheet.md) · [Approved Desk feature runs](../docs/desk-feature.md) · [Linear progress](../docs/desk-feature.md#optional-linear-progress)

## Ticket checks with private acceptance inputs

Keep private inputs untracked on the trusted feature checkout. Before dispatch, install the
test runtime where a clean clone can use it. For example, verify that Node can resolve
Playwright from the worker environment and that the matching browser is installed.
Use the external profile's `codex.portable_ticket_checks` only after testing every listed
command on a clean clone. Map each active ticket to a subset using `codex.ticket_checks`
or approved trace links. Choose independent product checks from `checks.N` with no
dependency on private data, prototype pages or the full scoring pipeline. Check the
actual scripts and their dependencies. The allowlist is an operator assertion, not a sandbox.

The runner validates the complete contract on the host, compares inputs and driver files
in the clone, and runs the assigned checks and their negative controls there. Ticket
receipts cover only that ticket. Integrated QA still runs all configured commands and
private cases on the trusted checkout. Missing private files or executable checks block
preflight. Never copy client data into a ticket clone or publish it.

## Parallel repairs after integration

Keep ticket feedback with the original ticket builder. Independent tickets already have
their own build and review loops. To allow parallel feature repairs on a local Codex
run, enable focused repairs, repair review and mapped ticket checks. In the external
profile list the isolated resources owned by each eligible completed ticket.

```yaml
codex:
  parallel_builders: 2
  focused_repairs: true
  review_repairs: true
  ticket_checks:
    T1: [checks.1, test]
    T2: [checks.2, test]
  repair_owners:
    T1: [disposable-service]
    T2: [isolated-browser-stub]
  repair_checks:
    T1: [checks.1]
    T2: [checks.2]
```

Each resource list describes the state a repair or its tests can touch. Include shared
databases, ports, generated outputs and fixtures. Only declare independence after testing
isolation. The optional repair_checks lists must be subsets of the existing ticket checks.
Shared checks still run at integration. The planner can only select these owners and their
plan paths, plus the corresponding pending regression folders. It never accepts paths or
commands from reports. No new ticket is created.

For a complete sweep, associate a finding with an owner only when the fix is local. For
an integrated low-risk review, put `[owner=T1 case=CASE-7]` at the start of the evidence
and bind the same case to the cause in patterns. One diagnostic per required finding.
Missing bindings, repeated causes across owners, overlapping paths, prerequisites, shared
resources, private inputs, escalation, or insufficient room for all builders plus three
verification sessions keep the original single repair. A resumed hold also stays serial.

On a split, each builder runs in a clean clone. The runner checks each assigned subset,
then validates the combined patch, risk and limits before a single local integration.
A failed lane holds the batch. The full verification suite, independent combined review,
campaign confirmation and final review are still mandatory. The batch never pushes or
closes issues. Inspect planning_events, active_agents and repair_owner in the ledger
to distinguish planned concurrency from actual overlapping sessions. Compare elapsed
time, uncached input, failed attempts and escapes on the same initial defects before
expanding this profile. Keep parallel repairs off by omitting repair_owners.

## Subscription controls

Use a separate OS account for each native CLI login. The runner rejects alternative authentication and checks the exact model and effort before every launch. Login status cannot prove what happens at a usage limit. The operator must confirm a hard stop at the included allowance in [ChatGPT](https://help.openai.com/en/articles/11369540-using-codex-with-your-chatgpt-plan) or [Claude](https://support.claude.com/en/articles/12429409-manage-usage-credits-for-paid-claude-plans). Rule out existing credits, pooled workspace credits and automatic overages. Disabling auto-recharge alone is insufficient. If the provider cannot enforce this limit or the operator cannot confirm it, leave the worker disabled.

The runner reads an operator attestation outside the checkout at `~/.gwstack-runner/subscriptions/codex.json` or `claude.json`. Protect it from product code and unauthorized writers. Use the exact host name, the absolute CLI profile path (Codex home or the default `~/.claude`) and the UTC time you checked the account. Include only the model and effort pairs available under that plan. The example is disabled.

```json
{
  "provider": "codex",
  "host": "replace-with-worker-hostname",
  "profile": "/absolute/path/to/.codex",
  "verified_at": "",
  "dedicated_login": false,
  "included_only": false,
  "paid_overage_disabled": false,
  "credit_spending_disabled": false,
  "stop_at_limit": false,
  "isolated_worker": false,
  "models": {"gpt-6.2-sol": ["high"], "gpt-6.3-astra": ["high"]}
}
```

Set facts to true only after confirmation. Claude additionally requires an isolated worker. Use an ISO 8601 timestamp with time zone. The record expires after 24 hours. Revoke it before any account, login, policy or profile change. Never infer a positive record from a login, ticket or test pass. A profile change in place or a billing change can go undetected. The host cannot enforce provider-side limits during an active session. Use offline product checks on trusted isolated checkouts. Separate applications and services can have their own billing.

## Discovery

Use `$gwstack-chat spec <idea>` for the interactive product interview. Bring an example of a real job and any existing constraints. The interview follows the gaps in the brief. You approve the resulting behavior, defaults and checks before the spec becomes the baseline.

A headless session can prepare a draft. With a configured local Codex checkout, run `python -B runner/gwstack_runner.py spell spec "Describe the goal" --config runner.yaml`. This uses a read-only Codex session. Review `last-spec.json` under the runner state directory. The Claude Code provider writes `.engine/report.json`. Both return `needs_owner` with a question or request to approve the draft. Exit 1 indicates the approval gate is still open. Inspect the report to distinguish this from a blocked or failed session. Do not retry the same brief or proceed to implementation automatically.

## Codex on Windows

Choose a provider explicitly in the external runner file. Use `provider: codex` with [codex.example.yaml](codex.example.yaml) for ChatGPT sign-in. An omitted provider stops the runner. The separate `provider: claude` route uses Claude Code plan login. Both require [subscription controls](#subscription-controls).

The runner checks the native CLI's ChatGPT login under the actual worker account before each model session, removes API-key environment overrides and pins ChatGPT login with the OpenAI provider. A key login, missing sign-in or unrecognized status stops work. Never copy a developer login to another host. Run `check` there under the intended account. A remote test pass establishes only the tested revision. See [Codex authentication](https://developers.openai.com/codex/auth/) and [plan usage and credits](https://help.openai.com/en/articles/11369540-using-codex-with-your-chatgpt-plan).

In `runs.jsonl`, `sessions` counts reserved attempts including failures. `launched` records observed CLI launches and `auth_mode` records the login route. Absent fields are unknown. Token counts measure usage, with cached input included in input. They cannot show whether the account used included quota or additional credits. Local session counts and timeouts cannot establish a billing limit. The runner cannot constrain separate services invoked by product tests. Use offline checks on trusted checkouts.

With one builder and `focused_repairs: true`, check and startup simulate the local queue before reserving a session. Each sequential batch needs a build cycle. When using numeric limits, add two sessions for sweep and independent review, plus headroom for repairs. Resolve dependency cycles before launch. Group closely related implementation and regression work under one approved outcome at planning time. Keep genuine prerequisites and human decisions explicit. Preinstall the pinned toolchain before a sandboxed run.

### Continuous local repairs

Set `codex.focused_repairs: true` and `loop.max_cycles: continuous` in the external runner config. This replaces the build, hunt and review round counters for this Codex run. Session ceilings are independent. Each phase still requires current approval, scope and subscription eligibility. Pause, expiry, product conflicts, missing proof, a stalled builder or the same defect surviving a stronger attempt still hold the run. A single approval never renews itself.

For a finite cycle limit, optional `loop.progress_repairs: true` earns one additional repair at a time. A new revision must pass the prior prevention controls and have fewer findings with no increase in blockers. Finite project round limits still apply.

In focused mode any failed current check goes straight to repair. The runner stores its label, revision and exit codes in state/verification-hold.json. A failed historical control requires inspection before continuing. The host replays the whole contract on the repaired commit before exploratory testing and fresh review. Only independent checks should use [isolated workers](../docs/factory.md).

#### Reviewing a repair across several commits

With focused repairs and intermediate review enabled, a failed check on a repair updates the next builder's target. The runner keeps the revision that started the unreviewed repair as the base for the intermediate review. Once verification passes, that reviewer sees the combined changes, including edits from earlier attempts that remain in the checkout. If the reviewer requests another correction, the next repair starts a new review range. Final review still covers the whole feature.

After the host records a committed repair in the external `repair-attempts.json` journal, the pending review base survives a process exit. A new invocation on the same checkout, branch and commit checks the saved ancestry and requires clean files. An outstanding failed check still calls for a builder. Otherwise, when the queue is complete, the runner repeats host verification before requesting a fresh repair verdict. It needs room for intermediate review, sweep and final review. A clean verdict or a saved request for changes closes this review range.

The journal does not restart the process itself, refund interrupted sessions or authorize new work. It cannot recover edits that were never committed or a commit lost between Git completion and the journal write. A different revision cannot inherit the saved range. A parked escalation or an incomplete mapped campaign still requires reconciliation. See the [multi-file repair](../evals/experiments/repair-chain/README.md) and [process restart](../evals/experiments/restarts/README.md) experiments.

#### Optional intermediate review deferral for display text

The [offline experiment](../evals/experiments/review-risk/README.md) is disabled by default. For a standalone local run with focused repairs and intermediate reviews enabled, the external runner config can bind an exact repository path to its display check, for example `defer_copy_review: {ui/heading.txt: checks.3}` under `codex`. Use only display text where spacing and Unicode composition have no semantic effect. Exclude identifiers, machine inputs and column-sensitive text.

Only a fresh failure of the bound check (expected 0, actual 42) followed by a passing full verification on the same branch and inputs can qualify. The first repair must be one direct commit changing only that regular file, up to 4 KiB. The runner accepts collapsing repeated internal spaces between ASCII words or composing combining accents on ASCII letters into NFC. It rejects mixed transformations, edits to wording, changes to tests, risky paths and ambiguous evidence.

The runner records `deferred-copy-review` in the planning events and proceeds to the integrated sweep. Independent final review can still block delivery. Session preflight still budgets for the intermediate review. Retries, recovery, strict runs and connected delivery retain their usual review path.

See [approved pickup](../docs/approved-run.md#runner-desk) for a single assigned issue. Reserve the full loop for a separately authorized feature checkout.

Full ship requires [executable acceptance checks](../docs/verification.md). Python runs them independently after a clean sweep and before the fresh reviewer. Diagnostic sweeps do not run this extra gate. On Windows use a Python interpreter the Codex sandbox can launch, such as the bundled workspace Python in Codex Desktop. The Claude Code provider runs checks on the host and needs explicit opt-in in its external runner configuration.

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
- The default Codex settings are `run_sessions: continuous` and `daily_sessions: continuous`. Set both explicitly in existing configurations to remove old numeric caps. The runner counts every reserved attempt, including timeouts, in a UTC ledger and reports the actual count in receipts. Plan limits and subscription controls still apply. Inspect `runs.jsonl` for timing and token counts. Cached input is included in total input.
- To bound an individual experiment, set either or both limits to positive integers. When both are numeric, the run cap must fit within the daily cap. Adaptive `initial_sessions` requires a finite run cap. After verified progress, the runner can release enough reserved sessions for a repair, sweep and final review. It counts a fourth session when a separate repair review is required. The full cycle must fit within both caps. See the [disposable app trials](../evals/experiments/repair-reserve/README.md).
- An approved worker can continue across midnight. Desk approval is scoped to one run and expires within 24 hours. A running Desk process and a reachable worker are required. Expired or revoked approval, stale subscription evidence, provider limits, repeated faults and project limits still stop work. The engine never auto-renews approval or switches to an API key. A held repair can enter preflight with missing prevention checks when the saved findings match the current revision. All required checks must pass before QA.
- This mode reads the **local plan**. It disables Linear dispatch, posting, remote notifications and implicit CLI user config. The runner uses `workspace-write` for build and test tools and `read-only` for review. The check expects shell access without approvals. Use a trusted repo, no production credentials and local test infrastructure that works within the sandbox. Standalone model sessions can have different tools from the desktop chat.
- The builder returns its edited file list. Python checks the branch, exact paths and risk rules, then makes a **local** commit. Strict PR work, risky paths, acceptance changes and uncertain eval changes stop for review. Inspect any uncommitted files after a stop. The ship loop never pushes or merges. The independent reviewer checks the resulting branch against its base. Keep the diff reviewable.
- [PR verification and controlled delivery](../docs/delivery.md) run separately. Only an explicitly enabled, allowlisted `deliver --apply` or separately delegated `autodeliver --apply` can publish through this Codex runner. Leave these disabled during discovery.
- For interactive discovery, mock review and ticket decisions, use the matching playbook in chat. The Codex runner supports `ship`, `ship once` (build only), and a report-only `sweep`. Use `ship` for the complete verification loop. A raw slash command in PowerShell has no meaning.

### Linux browser tests on loopback

On Linux workers with a compatible Codex CLI, set `codex.loopback_read_roots` in the external runner YAML to a list of absolute runtime directories. For example, list the dedicated Playwright dependency and browser directories. An empty list enables the profile with only the engine and standard runtime paths. Omit the key to keep the default sandbox. Never list a home directory, profile or state directory.

The build, sweep and verification commands use a private loopback interface and a managed proxy with no external domains allowed. The reviewer has a separate read-only profile. The preflight checks that Git metadata is protected, TCP loopback works and the proxy denies a reserved test domain. Also run a browser smoke test before dispatch. Tested with Codex CLI 0.178.0 on Ubuntu 24.04 using the distribution's [Bubblewrap AppArmor profile](https://learn.chatgpt.com/docs/sandboxing#prerequisites). Keep the host namespace restriction enabled.

## Claude Code on a dedicated worker

Use a native installation of [Claude Code](https://code.claude.com/docs/en/cli-reference) and a dedicated, isolated account. Sign in interactively on that worker with the subscription account. Run `claude auth status` locally. The runner requires JSON with `loggedIn` true, `authMethod` equal to `claude.ai`, `apiProvider` equal to `firstParty`, an identified plan and no key source. Install a CLI supporting print mode, structured output, effort, turn limits and estimated usage caps. Unknown status, missing capabilities and Console, token, API or third-party routes hold the run. Never transfer login material between workers.

Copy [runner.example.yaml](runner.example.yaml) outside the repo. Set the checkout, model and effort, separate reviewer model and limits. Review the [subscription controls](#subscription-controls) before running `python3 runner/gwstack_runner.py check --config ~/gwstack/runner.yaml`. Use trusted isolated workers only. Claude's shell and the host's verification commands require OS isolation. Keep `trusted_verification` false until the owner has inspected the checks. Claude receives the selected playbook, the task and local checkout. Its tool list excludes nested agents. The host handles tracker and GitHub requests separately.

## Start once, then use Linear

From the engine checkout, with separate host credentials for authorized Linear and Git operations, run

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
| `pause` | Stop new dispatches at the next phase boundary. An active CLI session finishes first. |
| `resume` | Clear the runner pause. For a stopped run submit `gw:ship` again or use `loop`. A separate project hold in `.engine/status.json` must also be resolved. |

For GitHub, copy [the workflow](../templates/ci/gwstack-spell.yml) into the product repo and register the mini as a self-hosted runner labeled `gwstack`. Use Run workflow or comment `/gw ship`. All entry points for one machine must share one `state_dir`. The process lock permits one active run at a time.

## How a shipping run works

1. A builder uses the [queue playbook](../skills/gwstack-run/SKILL.md) to pick independent work. The builder tests the change and updates Git and the local plan or Linear snapshot. A progress report or turn limit can resume in another session, bounded by `loop.max_cycles`. See [feature context](../docs/context.md) for Codex selection, traceability, usage and repair limits.
2. Python checks the queue and local feature checkout. A separate sweep runs the app, golden checks, end-to-end suites, polish checks and applicable pipeline eval. Python validates the reported counts against the done contract. Failed checks route to a builder within `limits.hunt_passes`.
3. A new read-only Claude CLI session reviews the merge-base diff against the done contract. It uses the project's Claude QA tier, with no builder conversation, shell, project hooks or write tools. Keep the base ref available locally. A concrete finding requires another commit, sweep and fresh review, within `limits.review_rounds`. The runner checks the branch and full SHA again before inviting you to test.

Keep `.engine/queue.json`, `.engine/report.json`, `.engine/sweep/` and eval runs local. State in `ship.json` records the last phase. A new run reconciles Git and current tickets and requires fresh evidence. It never reuses a prior clean review.

The design follows [OpenAI’s Symphony orchestration pattern](https://openai.com/index/open-source-codex-orchestration-symphony/) for scripted scheduling and [Anthropic’s guidance on combining roles with shared context](https://claude.com/resources/articles/building-agents-when-to-fold-subagents-into-your-main-agent-loop). [Independent evaluation](https://www.anthropic.com/research/harness-design-long-running-apps) keeps the final review separate. To measure the change, run the same ten representative tickets on both versions with model, budget and concurrency held constant. Compare spend, time, review findings and defects after acceptance. A lower token count alone cannot establish equivalent quality.

## What keeps it safe
- `permission_mode="dontAsk"` with an allow list: anything else is denied, never prompted.
- A `PreToolUse` hook (`guard_bash`) denies pushes to `base_branch` and `protected_branches`, force pushes, branch deletes, raw merges (`gh pr merge`, the merge API) and deploy or infrastructure commands. A hook's deny holds in every permission mode.
- Leave PR merges to the [external Codex delivery gate](../docs/delivery.md). With no Codex delivery configuration, hold for the owner. A Claude QA report alone cannot authorize a merge.
- One `budget.run_usd` allowance covers all sessions in the invocation. Each CLI call gets the smaller of the remaining run and UTC day allowances. The runner reserves that amount before starting, then records the CLI estimate. A crash or unknown cost leaves the reservation in place. Check the ledger before retrying.
- The spells' own safety floor (`ENGINE.md` section 5) and real-data rules apply unchanged.
- Every run is appended to `~/.gwstack-runner/runs.jsonl` with its time, cost, tokens and outcome.

## Several projects
One mini per project, each with its own `runner.yaml`, its own Linear team or project, and its own feature branch. You steer each project's lead from its Linear issues and its pings, the same way you would steer a coordinator session.

## Models

For Claude configure the lead with top-level `model` and `effort`, and the independent reviewer with `claude.reviewer_model` and `claude.reviewer_effort`. Project tiers supply missing choices. For Codex use the `codex` settings described above. A worker must allow the exact model and effort for every phase it runs. The Desk catalog currently supports low through high for Sol 6.2, Astra 6.3, Terra 6.1 and Sonnet 5.5, low through xhigh for Opus 5.5, and low or medium for Haiku 5.5. Older aliases, unsupported tiers and unconfirmed assignments hold. A Desk selection is a draft until a trusted operator binds the same settings on the worker.

Compare runs using `runs.jsonl`. Sum each phase once. `tokens_in` already includes `tokens_cache_read` and `tokens_cache_creation`. Track elapsed time, spend and defects per accepted change together. Claude dollar amounts are estimates used for local limits, not proof of charges.
