# gwstack cheat sheet

For [approved connected runs](approved-run.md), approve the feature scope and tracker maintenance once. The planner handles `agent-ready`. If a human hold appears, resolve it, remove the hold and restore readiness. A payment PR requires human merge.

**Taking over a feature?** Let existing writers finish and choose the exact commit. If coverage or ticket state is unclear, start with `/sweep --report-only`. Once the plan and expected outcomes are reliable, run `/ship`. For a watched project, add `gw:ship` to one Linear issue instead. Use one entry point per run.

## A new feature

| You say | What happens |
|---|---|
| `/spec Add search to notes, ignoring case` | Walk through a real example. Clarify what matches, who can see it and what happens on no results. Approve the draft and its checks. |
| `/mock` | Try the screens and approve a version. Skip this for work without a UI. |
| `/ticket` | Confirm the project, feature branch and plan. Existing work carries forward. |
| `/ship` | Builders implement and test independent changes. QA sweeps the feature. Findings go back for fixes and polish. A fresh reviewer checks the final commit. |
| **You test** | When you get “Ready for your QA pass”, test that commit. File findings. Only start another feature run explicitly. Use `/ticket pickup <issue>` for a single read-only check. |

In Claude Code use the plugin names, such as `/gwstack:spec` and `/gwstack:ship`. To try a local checkout, run [`claude --plugin-dir /path/to/engine-bundle`](https://code.claude.com/docs/en/cli-reference) from your product repo.

## In a Codex project chat

Use the existing checkout for your feature. Select the model and effort below the composer. The chat uses your selected model. The project's role table does not switch it. For a trial, pick a moderate effort and use a single chat. Type `$`, choose **gwstack Chat**, then type the action. The examples show `$gwstack-chat` for the selected skill. Some installations show the qualified name `gwstack:gwstack-chat` in the picker.

| Type in chat | What to expect |
|---|---|
| `$gwstack-chat preview` | Local branch, commit, known upstream lag, queue and acceptance blockers. No network, edits or additional sessions. |
| `$gwstack-chat context prevent duplicate imports` | Find [requirements, relevant files and tests](context.md) using plain language. Suggested links need review. |
| `$gwstack-chat usage` | Summarize available headless session costs in tokens by phase, elapsed session time and repeated prompt text. |
| `$gwstack-chat handoff notes` | Resume context from a named local brief in read-only mode. |
| `$gwstack-chat auto mock` | Design and test a clickable prototype. Use the current chat if it matches Astra High or request one worker at that tier. |
| `$gwstack-chat auto ship` | Request Sol High for implementation and a fresh Astra High review at the final commit. |
| `$gwstack-chat check why the Save label sits high on mobile` | Focused read-only investigation and one proposed regression check. |
| `$gwstack-chat fix the Save label and test it at 390px` | Reproduce, implement and test that issue in this chat. |
| `$gwstack-chat sweep --report-only` | Full diagnostic when the local app and fixtures are ready. |
| `$gwstack-chat ship` | Use the full playbook in chat. Completion requires all checks and fresh review. |
| `$gwstack-chat shadow` | [Preview delivery](shadow.md) against GitHub and a Linear snapshot. No publishing, merges, requests or ticket edits. |
| `$gwstack-chat ticket reconcile --report-only` | Map approved journeys to existing tickets and propose cleanup. No edits. |
| `$gwstack-chat verify-pr 12` | [Verify a trusted PR](delivery.md) in a separate checkout with a full sweep, executable checks and a fresh reviewer. |
| `$gwstack-chat deliver preview merge PR 12` | Check a single proposed operation against live state. |
| `$gwstack-chat factory` | Run the [disposable factory trial](factory.md) with scripted responses, Git, a test service and Chromium. |
| `$gwstack-chat autodeliver` | [Preview one eligible low-risk change](autodelivery.md) and list the holds. |

Chat actions work without an unattended runner. Plain actions use your selected model. The optional `auto` prefix requests a worker only when needed and supported. Every full ship requires independent review. Model requests never move the desktop selector. Preview reads only locally known references and the local plan. It does not fetch, query Linear, launch models or verify the app. A preview with no blockers is not a release verdict. Keep existing project rules in mind, especially if another checkout still uses a coordinator-only workflow.

### Reuse evidence across chats

Ask the current chat to save a named handoff in `~/.gwstack-runner/handoffs/notes/` with `checkout.json` containing the absolute `repo` path and expected `branch`, plus `BRIEF.md` of at most 2,048 characters. Keep screenshots, test helpers and issue lists beside it. In the next chat select **gwstack Chat** and type `handoff notes`. Only the matching checkout receives the brief. Ask for one specific check next.

### One-time setup for machines missing the skill

If **gwstack Chat** appears in the skill picker, skip this entire section. All ordinary actions above run in the chat.

Link the explicit [chat skill](../codex/skills/gwstack-chat/SKILL.md) from a stable bundle checkout into a [Codex skill location](https://learn.chatgpt.com/docs/build-skills). This user link works across local projects. For one repo only, use that repo's `.agents/skills` folder instead. Run from the bundle root and keep it in place.

Windows PowerShell

```powershell
$skills = Join-Path $HOME ".agents/skills"
New-Item -ItemType Directory -Force -Path $skills | Out-Null
New-Item -ItemType Junction -Path "$skills/gwstack-chat" -Target (Resolve-Path "codex/skills/gwstack-chat").Path
```

macOS or Linux

```sh
mkdir -p "$HOME/.agents/skills"
ln -s "$PWD/codex/skills/gwstack-chat" "$HOME/.agents/skills/gwstack-chat"
```

Use a new chat. If the skill does not appear, restart Codex or point the chat directly at the skill file. The skill uses Git and Python 3.10+ from this machine. Keep the linked folder attached to the full bundle. No need to copy the combined manual into a product repo.

## When you want to step in

| You want | Command in chat |
|---|---|
| Find bugs and file them without fixing | `/sweep` |
| Just see the findings | `/sweep --report-only` |
| Fix visual issues and check again | `/sweep --fix` or say `polish` |
| Fix one specific issue | `/ship fix: empty search hides all notes` or send a screenshot |
| Check progress or pause | `/gwstack status` or `/gwstack pause` |
| List commands | `/gwstack help` |
| Evaluate the bundle itself | `/evals` in the engine repo |

## Headless Codex on Windows

Use `provider: codex` for ChatGPT sign-in. Both providers require [verified subscription controls](../runner/README.md#subscription-controls). Run `check` under the same user on each builder. Missing or API-key login stops execution. [Usage and credits](../runner/README.md#codex-on-windows) depend on your account. A machine registered to run tests can remain verification-only.

Use [these setup steps](../runner/README.md#codex-on-windows) once. From the bundle folder in PowerShell, with the saved config outside the product checkout, run one command at a time.

```powershell
$runner = ".\runner\gwstack_runner.py"
$cfg = "$HOME\notes-search.yaml"
python $runner check --config $cfg
python $runner spell "sweep --report-only" --config $cfg
python $runner spell ship --config $cfg
```

Use `status`, `pause` or `resume` in place of `check`. Pause takes effect between sessions. Resume clears the runner pause. Start `spell ship` again if it has exited. The terminal can be minimized. Keep the PC awake. This local mode uses your Codex sign-in and commits locally on the feature branch.

## Headless on a Mac mini

[Set it up once](../runner/README.md) with a dedicated product checkout on your feature branch, one project per runner, a daily limit and a run limit. Start the watcher from this bundle checkout.

```sh
python3 runner/gwstack_runner.py watch --config ~/gwstack/runner.yaml
```

Now work from Linear. Add `gw:ship`, read the result on the issue, then do manual QA. A blocked run says why. Resolve it and reapply `gw:ship`. For an unattended run without Linear use `loop` instead of `watch`. On the mini, replace `watch` with `status`, `pause` or `resume` for local controls. These commands cost no model tokens.

The runner checks the queue, pauses and budgets in Python. A clean sweep needs every item in the done contract, green end-to-end checks, a passing pipeline eval when configured and zero open bugs. A changed commit invalidates review. Low-risk PRs may merge into the **feature branch** through the review gate. Risky PRs need your approval. You control promotion to main and deployment.
