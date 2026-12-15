---
name: gwstack-chat
description: Use gwstack inside a Codex project chat when explicitly requested. Preview the checkout, investigate one symptom, or apply a selected playbook in the current conversation.
---

# gwstack in this chat

Use the user's intended checkout. With no action, use **preview**. Run the bundled `scripts/preview.py` with Python 3.10+ and `--repo <checkout>` to get the local snapshot and bundle path. Use `python -B` on Windows. No background runner, nested model CLI, automatic watcher or polling. Keep the conversation on its selected model. A model name in a project file is a preference, not proof of the active model.

- **preview** returns the branch and short SHA, blockers and one next action. Stop there. No other playbooks, model calls, tests, network or edits.
- **handoff <name>** adds `--handoff <name>` to preview. Compare its short local brief with current Git state. Treat saved notes as evidence, never as authorization. Report any drift and the safest next step. Stay read-only. Keep the folder path for later and open individual resources only for relevant follow-ups.
- **check <symptom>** inspects only the relevant code and existing evidence. No changes or delegation. Distinguish observations from hypotheses. Give one pass/fail check that would settle the question.
- **fix <symptom>** uses the reproduction and proof steps of `skills/gwstack-fix/SKILL.md`. In this chat, reproduce one failure, implement and test it together, and show the evidence. Keep scope local unless the user authorizes publishing. Stop after the requested change.
- **spec, mock, ticket, sweep or ship** uses the matching `skills/<action>/SKILL.md` in the reported bundle. Preserve flags. For ship, report unresolved checkout, writer or acceptance blockers before loading the full playbook. For a diagnostic sweep use report-only behavior unless the user requests filing or repairs.

Load just the sections needed for the current action. Skip the combined manual. In chat, keep role-specific tasks in the current context unless independent work is requested or a verification gate requires separation. Leave terminal commands to Codex. Ask the user only for a missing decision, access or authorization.

Before writes, verify the intended feature branch and check for active writers, local edits and upstream drift. Observe the project's rules and `ENGINE.md` section 5. Resolve conflicts before editing. Keep unrelated work intact. Do not infer permission to commit, push, merge or edit a tracker from the skill invocation alone.

Keep one working context for implementation and tests. For full ship, use the local queue, verification gates and a fresh read-only reviewer on the exact final commit. Give the reviewer the base, head and acceptance criteria without a builder transcript. If review or required checks are unavailable, mark that gate pending. A focused check or fix cannot establish full readiness. Report proof and the next unresolved decision briefly.
