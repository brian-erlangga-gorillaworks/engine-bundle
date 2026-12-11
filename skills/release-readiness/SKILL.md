---
name: "release-readiness"
description: "Get from a finished feature branch to a ready-to-ship release: landing PRs into the main branch, migrations, config and secrets checklist, rollback plan, monitoring and alerts, docs, release notes. Use after QA sign-off and before the production cutover."
---

# Release readiness

The owner keeps the yes on merges into release or main branches, on deploys and on anything that spends money. This skill prepares everything so those yeses are quick and safe. It performs none of them.

## Checklist (each item has an owner and evidence)
1. **Branch state.** The feature branch is up to date with the main branch (merge commit, conflicts resolved, CI green). Plan the landing PRs: one per deployable unit, in dependency order, each small enough to review. Do not open or merge them yet.
2. **Flags.** If this ships into an existing product, the feature is behind a flag, off by default (a new standalone product or game may use a staged audience instead). With the flag off nothing else changes: prove it (parity tests or a before and after trace on non-feature paths). List the flag names and who turns them on.
3. **Migrations and data.** Every schema or data change is a script that runs in the pipeline, tested against a restore or clone, with a tested undo or a forward fix. Order against the code deploy is written down.
4. **Config and secrets.** One table: key, where it lives, who sets it, per environment, confirmed by its owner. Names only; never values. Anything the pipeline does not do is a manual step: write it for an operator who has never seen the feature, with exact values confirmed by their owner.
5. **Rollback.** The brief names one emergency action (flag off, previous build, previous place version) that the owner pre-approves in advance, so a stop condition can be acted on without waiting for a yes. For each deployable unit: how to turn off (flag), how to roll back (previous build), what happens to data written meanwhile. Test it on staging.
6. **Monitoring and alerts.** What to watch (errors, latency, queue depth, failed jobs, cost), thresholds, who is alerted, a dashboard link. A "silent failure" check: something that notices work that did not happen.
7. **Docs.** User-facing help, support notes (what the user sees when it fails and what to do), runbook for operators, release notes in plain words, translated where the product is.
8. **Gates passed.** `qa-findings-loop` sign-off, `security-privacy-review` clean, `performance-check` clean, eval at zero ready-but-wrong where it applies, no red open anywhere, every amber fixed or accepted by the owner (including every `dropped:` line on the closed `Follow-ups: <milestone>` lists, each with its owner yes), and no ticket in the feature's Linear project, Done or not, still labelled `needs-po-critical` (the PO has agreed, or the follow-up that carries the label has merged; `skills/issue-standard` section 4). Open `needs-po` tickets are listed in the release brief for the PO; they do not hold the release.
8b. **Engine files out before main.** The landing PR into main must not carry `.engine/runs/<feature-slug>/`. The coordinator closes the run (`skills/coordinator-playbook` step 8) right before the owner merges it, after every sign-off is recorded in `DECISIONS.md`. Team files stay.
9. **Plan the cutover** with `production-cutover`: window, people, order, the pilot group.

9b. **Does a merge deploy?** Check whether merging to the main or release branch auto-deploys. If it does, the merge is a deploy and needs the deploy yes. Spend includes paid APIs, ads, cloud resources and in-game currency promotions.

## Output
A one-page release brief: what ships, in which order, what the owner must approve (each merge, each deploy), the manual steps, the rollback, the watch list, open risks. The owner reads this and says yes, or not yet.

## Never
Merge into the main or release branch, deploy, change production config or spend money without the owner's own yes, per action. A yes for staging is not a yes for production.
