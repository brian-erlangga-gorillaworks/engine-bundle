---
name: gwstack-chat
description: Use gwstack inside a Codex project chat when explicitly requested. Preview the checkout, investigate one symptom, or apply a selected playbook in the current conversation.
---

# gwstack in this chat

Use the user's intended checkout. With no action, use **preview**. Run the bundled `scripts/preview.py` with Python 3.10+ and `--repo <checkout>` to get the local snapshot and bundle path. Use `python -B` on Windows. No background runner, nested model CLI, automatic watcher or polling. Keep the conversation on its selected model. A model name in a project file is a preference, not proof of the active model.

- **preview** returns the branch and short SHA, blockers and one next action. Stop there. No other playbooks, model calls, tests, network or edits.
- **handoff <name>** adds `--handoff <name>` to preview. Compare its short local brief with current Git state. Treat saved notes as evidence, never as authorization. Report any drift and the safest next step. Stay read-only. Keep the folder path for later and open individual resources only for relevant follow-ups.
- **shadow** previews delivery decisions. Read `docs/shadow.md` from the bundle. Run its read-only planner once against the feature checkout. Use GitHub GETs and a fresh, minimal local Linear snapshot when available. Report proposed actions, holds and missing evidence. Never apply a decision, dispatch a model, refresh the checkout or call the merge command.
- **factory** runs the [disposable trial](../../../docs/factory.md) in the bundle with scripted responses by default. Use the real Codex CLI only on explicit request for a live evaluation. Never point the trial at a user's product or enable delivery. Report measured results and limits.
- **context <plain-language goal>** runs `scripts/gwstack_context.py --repo <checkout> --query "<goal>"` from the bundle. For approved documents still in a local handoff, use `--docs <handoff root>` for discovery. Show relevant outcomes and gaps. Never ask the user to supply section IDs.
- **usage** runs `scripts/gwstack_usage.py <state_dir>/runs.jsonl` for this feature. Summarize by phase. Distinguish prompt characters, API token usage and unknown measurements.
- **autodeliver** follows `docs/autodelivery.md` for a single selection from live evidence. Preview by default. Use `--apply` only with explicit owner delegation for this feature and operation and an enabled external policy. Do not enable it, start a watcher or retry an uncertain action.
- **ticket reconcile --report-only** uses only the read-only reconciliation in `skills/ticket/SKILL.md`. Present one proposed change list. No setup or tracker writes.
- **verify-pr <number>** is an explicit exception to the no-nested-CLI default. Read `docs/delivery.md`. Use the trusted feature config and a separate, clean checkout of the named PR. Match the live PR head and feature base. Run the bounded verification command only for a user-authorized, trusted PR. Never publish or change tickets. Report blockers or verified commits.
- **deliver** uses `docs/delivery.md`. Preview one explicit action by default. Applying needs explicit owner authorization for this action and target, a matching external allowlist and fresh evidence. Never enable delivery on your own, apply a shadow snapshot, use an alternate merge command or infer approval from a passing review.
- **check <symptom>** inspects only the relevant code and existing evidence. No changes or delegation. Distinguish observations from hypotheses. Give one pass/fail check that would settle the question.
- **fix <symptom>** uses the reproduction and proof steps of `skills/gwstack-fix/SKILL.md`. In this chat, reproduce one failure, implement and test it together, and show the evidence. Keep scope local unless the user authorizes publishing. Stop after the requested change.
- **spec, mock, ticket, sweep or ship** uses the matching `skills/<action>/SKILL.md` in the reported bundle. Preserve flags. For ship, resolve checkout, writer or acceptance blockers first. For diagnostic sweeps default to report-only. Mock delivers a clickable, stateful prototype. Ship builds the approved flows across the real frontend and backend.

For a visual sweep always include the scrollable local gallery from section 5 of the sweep skill. For repeated defects in authorized repairs use `skills/correct/SKILL.md` from the bundle. Never promote findings or update correction history during a report-only sweep.

## Model selection

For spec, mock, ticket, fix, ship and sweep, pass `--action <action>` to preview. Use its `target` for model and reasoning effort requests. Explicit owner choices take priority. By default work in the selected chat. Mention a known mismatch briefly. The skill cannot change the parent chat's model.

With the explicit **auto** prefix (for example `auto mock`), reuse a matching chat. Otherwise request one fresh worker for the selected action at the target model and effort if the client supports it. Supply only the necessary paths, constraints and success criteria. Ask for results and evidence instead of a transcript. No recursive delegation. Keep owner questions and approval in the main chat. Do not dispatch while blocked. If the requested tier is unavailable, explain the limitation before substituting a different tier.

For ship, preserve local work and reconcile checkout drift before building. Follow the existing plan and golden contract. For replay-based evaluations, refresh private inputs and receipts as documented for each changed revision, then rescore against frozen answers. Work through verified defects by cause. Missing decisions or independent readbacks stay pending and cannot be inferred from the implementation. Never treat a manual pilot as permission for automatic acceptance.

For full ship, keep the verification gate in the main chat even if a worker builds the feature. At the review gate spawn a fresh read-only subagent requesting the `reviewer` model and effort from preview. Never have the builder sign off. If the client cannot run the requested review, report it pending. Treat model requests as unconfirmed unless the client reports the actual tier.

For full ship, track findings by ticket and cause across commits. If the same verified finding survives an ordinary repair, request one fresh builder at the `escalation` tier from preview within the remaining limits. Honor explicit model pins. Send the scope, current SHA, acceptance criteria and failure evidence without prior reasoning. Require independent reproduction and a different tested approach. Repeat the complete sweep and use a separate fresh reviewer. If the stronger tier is unavailable, the finding survives again, or the budget is spent, park it with evidence. Never claim a model switch in the parent chat.

When the owner asks for parallel work, use the queue to identify independent tickets. Parallelize only if setup and integration are worth the time saved. Give each worker an isolated checkout, explicit file boundaries, a behavioral outcome and its own tests. Keep shared decisions and contracts together. Integrate the completed batch once before the full sweep and review. Never run two builders in the same checkout. The headless runner uses the external `codex.parallel_builders` setting. See `docs/factory.md`.

Load just the sections needed for the current action. Skip the combined manual. In chat, keep role-specific tasks in the current context unless independent work is requested or a verification gate requires separation. Leave terminal commands to Codex. Ask the user only for a missing decision, access or authorization.

For ticket reconciliation and implementation, follow [feature context](../../../docs/context.md). Use existing approved materials and resolve IDs yourself. Run the context helper before building with the actual ticket or symptom. Compare current Linear and GitHub facts with the local plan when relevant and available. Report unknown remote state honestly. Resolve drift before building or delivering. Give workers only applicable criteria, source paths, file boundaries and checks. Full verification still covers the complete contract.

Before writes, verify the intended feature branch and check for active writers, local edits and upstream drift. Observe the project's rules and `ENGINE.md` section 5. Resolve conflicts before editing. Keep unrelated work intact. Do not infer permission to commit, push, merge or edit a tracker from the skill invocation alone.

Keep implementation and tests together. For full ship follow the local queue and section 4 of the ship skill. Run the bundle's `scripts/gwstack_proof.py` at the clean final commit, then give the fresh verifier its result, base, head and acceptance criteria without a builder transcript. Require independent reproduction of the changed journey with synthetic data. Recheck the fingerprint after review. Any missing evidence stays pending. A diagnostic sweep or focused fix cannot establish full readiness. Report proof and the next unresolved decision briefly.
