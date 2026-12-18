# Feature context in Codex

The owner can ask for `$gwstack-chat context prevent duplicate imports` or `$gwstack-chat ticket reconcile --report-only`. Codex runs the commands below. No memorized IDs or new spec or mock cycle is required.

## Run a reconciliation

Use `$gwstack-chat reconcile` for a redesign or scope change. The chat compares the selected version, approved baseline, live issues, Git and product evidence. It reports proposed changes, including a ticket cut when needed. Final mock approval and material replanning also invoke this comparison in the playbooks. A dependency wait or an ordinary review fix reuses the existing agreement.

For automated diagnostics use `python -B runner/gwstack_runner.py reconcile --config <external.yaml>`. It does not require a model session or clear pauses. The local report is only a structural check. It leaves semantic review and live tracker verification pending. Use `--mock <repo-relative-path>` to compare a specified alternative. Unbound newer sibling versions are candidates, never implicit approvals. External prototypes must be reviewed separately.

For a scoped tracker comparison, pipe a read-only JSON snapshot to `python -B scripts/gwstack_reconcile.py --repo <checkout> --tracker`. Use the exact configured project reference in `project` and each issue, with `issues` containing `id`, `project` and `state`. Confirm the live project identity and completeness in the connector. A state mismatch requires investigation. Multiple workflow conventions exist. Exit 0 indicates no reported structural holds, 1 indicates differences or pending evidence, 2 indicates unavailable inputs. No exit code authorizes writes or dispatch.

New context drafts bind the local-to-Linear IDs through `tracker_hash`. Existing approved maps remain readable. To migrate, compare live links and include this field from the next reviewed draft. Do not blindly replace curated links with draft suggestions. Ordinary status changes do not invalidate the identity binding.

## Recover an existing feature

1. Locate the approved PRD and decisions, approved mock journeys, checkout and branch. Use the existing handoff if the documents have yet to land in Git. Keep draft material separate. Never copy client inputs, answer keys, transcripts or private logs into the map.
2. For discovery, use `python -B scripts/gwstack_context.py --repo <checkout> --query "<outcome>"`. Add `--docs <handoff-root>` to search an external folder containing `docs/prd` and `docs/adr`. This is a read-only suggestion. Match by meaning, verify actual paths and test coverage, and distinguish work-order IDs from acceptance IDs. The tool indexes Markdown lists and ID rows, the local plan, HTML mock entry points and golden checks. It does not understand every prose format.
3. At reconciliation, compare the approved behavior with current Linear descriptions, status, dependencies, PR heads and local code. Retrieve relevant details only. Treat a draft statement, a conflicting business rule or a missing expected result as a decision to resolve. Show a short proposed mapping and the gaps. Report-only ends here without edits.
4. When authorized to apply the approved plan, keep approved sources versioned in the feature checkout. Reuse existing documents and plan IDs. Add exact code and test paths to the plan's Touches column. Each golden check needs an executable run command. Use accepts_ticket to identify an existing local plan row. Keep the Linear issue reference in its existing plan or tracking map.
5. Run `python -B scripts/gwstack_context.py --repo <checkout> --draft`. It prints a proposal without writing it. With multiple features, scope the proposal to the approved sources using `catalog(repo, paths)` and `propose(data)` in the helper. Pass a dictionary with prd, adr and mock lists of repository-relative paths. Check ADRs, mock version and journey references against the actual outcome. Correct suggested links, resolve gaps and preserve only applicable decisions. Each outcome needs ticket and check references. ADRs and mockups may be empty when inapplicable. Never treat a suggestion as approval.
6. Only after approval, save the reviewed JSON with `approved` true at `.engine/context.json`. Use `python -B scripts/gwstack_context.py --repo <checkout> --check` to validate. Include the map in the approved local change. Never regenerate the baseline to silence a mismatch.

If a document is revised, use `--catalog` to look up current criterion text and golden check titles locally, including when the old map is stale. Show the owner only the decisions or unresolved conflicts. Preserve the original IDs in each ticket whenever the criterion is unchanged.

## How it stays current

- The map stores source fingerprints and references. The PRD owns behavior. ADRs own design decisions. The approved mock owns interactions. Linear owns work status. Git and current checks establish the implementation. No full document copies belong in tickets.
- Explicit AC, REQ and FR identifiers survive wording edits. For numbered legacy lists, the script derives an ID from the document path and normalized criterion text. Reordering alone preserves those IDs. Rewording or moving a legacy criterion requires reconciliation. Review the new links when source hashes change.
- Use `--ticket <id>` for one assignment or `--query "<goal>"` for discovery. The extra prompt excerpt is capped at 3,200 characters. Workers open the referenced code and documents as needed. The cap applies only to this excerpt. Sweeps and independent reviews must still verify the complete contract.
- With a map, changed approved sources, ticket scope, missing checks, conflicting ticket links and duplicate acceptance IDs block verification. Plan status and PR changes alone leave the map valid. Headless Codex uses the local plan. It cannot determine whether a remote business rule changed without reconciliation. The delivery checks still require current Git evidence. Existing projects without a map keep their previous workflow and receive no map-based guarantees.
- For `$gwstack-chat usage`, inspect the feature's external runner log with `python -B scripts/gwstack_usage.py <runs.jsonl>`. The runner hashes sections and measures characters. Repeated prompt text is a tuning signal. It does not reveal hidden tool reads or establish billed savings. No desktop-chat token data is inferred.

## Repair limits

Read project and external runner settings separately. New project templates allow six sweeps and four reviews. The number of builder sessions, total sessions per run and daily allowance are independent ceilings. A serial run using all six builds, six sweeps and four reviews needs 16 sessions. This is an upper bound for that example. Parallel workers each consume a session.

Reserve a builder, a new sweep and a fresh review before retrying a failed candidate. In the Codex loop the first finding gets an ordinary repair. If the same check fails again on a different revision, one fresh builder gets the planner tier (Astra High by default). It must reproduce the defect and test the prior assumption. A third occurrence parks the work. New findings use the ordinary builder. Never relax delivery or verification rules.

The engine compares stable ticket and cause pairs when available, then individual sweep titles, then a normalized summary and check counts. A rewritten summary alone may not identify the same defect. The external `repair-attempts.json` remembers the decision for the checkout, branch and current commit. A budget stop leaves a pending escalation for a later run. An interrupted stronger attempt needs inspection. A new commit or changing checkout makes old pending work inapplicable.

Set `codex.escalate: false` to stop at the repeat instead. A custom builder pin requires an explicit `codex.escalation_model`. The optional `codex.escalation_effort` sets its effort. Usage reports count stronger sessions under ship. These settings apply to the local Codex runner. The Claude Code runner retains its existing repeat stop.
