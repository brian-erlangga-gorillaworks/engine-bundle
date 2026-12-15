# gwstack cheat sheet

**Taking over a feature?** Let existing writers finish and choose the exact commit. If coverage or ticket state is unclear, start with `/sweep --report-only`. Once the plan and expected outcomes are reliable, run `/ship`. For a watched project, add `gw:ship` to one Linear issue instead. Use one entry point per run.

## A new feature

| You say | What happens |
|---|---|
| `/spec Add search to notes, ignoring case` | Answer the open questions together. Check the spec and what must pass, including empty searches and no matches. |
| `/mock` | Try the screens and approve a version. Skip this for work without a UI. |
| `/ticket` | Confirm the project, feature branch and plan. Existing work carries forward. |
| `/ship` | Builders implement and test independent changes. QA sweeps the feature. Findings go back for fixes and polish. A fresh reviewer checks the final commit. |
| **You test** | When you get “Ready for your QA pass”, test that commit. In a watched project, file a new Linear issue labeled `bug` or `feedback` to restart the loop. |

In Claude Code use the plugin names, such as `/gwstack:spec` and `/gwstack:ship`. To try a local checkout, run [`claude --plugin-dir /path/to/engine-bundle`](https://code.claude.com/docs/en/cli-reference) from your product repo.

In Codex, open the product repo and say “Use gwstack from <bundle path>. Read ENGINE.md and skills/ship/SKILL.md there. Run /ship on my current feature branch.” The bundle's `codex/AGENTS.md` is also available when you need the combined instructions.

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
