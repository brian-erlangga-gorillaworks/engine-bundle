# Preparing ticket checks

## Automatic planning in /ticket

The planner owns this procedure. The owner reviews the plan and its proposed acceptance evidence together. Repeat it on adoption, recuts, new milestones and changed scope. Keep the observable behavior, acceptance criteria, source links and dependencies in Linear. Store the local ticket key in `accepts_ticket` on the repository's golden check. The plan joins that key to the real Linear ID. Check numbers and approved worker lists belong to the engine. Never run commands from an issue.

1. Assemble the local plan, spec links and golden contract in the working proposal. Run `python -B runner/gwstack_ticket_handoff.py --repo <checkout>` from the bundle. This reads local files only. On a new project examine the suggested context and correct it using the spec. Resolve missing criteria and duplicate keys, retaining the existing map and checks. Never refresh stale hashes without comparing the changes.
2. Reuse linked product checks. Reserve private checks with `execution: host` on the local declaration. Resolve the actual Playwright matrix from the project and supply `--browser-projects` when generating browser checks. Use `--patch` to obtain the draft, including a proposed first map if needed. Inspect the diff and its SHA-256, incorporate it into the local draft, then repeat until stable. With another framework, author the scoped command using that project's test tooling. Do not invent a passing test. Keep shared acceptance in the full suite.
3. After the normal decision and authorized changes, validate the reviewed context again. For isolated builds add `--rolling` after assigning real tracker IDs. Exit 2 means a draft, stale evidence or missing input still needs planner attention. Resolve it during ticketing. A serial project may keep a shared suite. A rolling worker must have an independently runnable check. No planning result executes a test, installs policy or authorizes a worker.
4. For the connected handoff run the full queue preview below using the trusted operator profile. Verify the exact revision, external scope, host reservations and permissions. Reuse installed bindings. Submit new bindings with the same plan for review. Record an unavailable profile or queue as pending. Never describe a local preview as live qualification.

The builder implements and runs the relevant checks. A fresh reviewer examines behavior, tests and regression evidence. Repair findings and repeat review. After integration run the complete suite, sweep, private acceptance and final independent review on the combined revision. Focused success does not replace any release gate.

## Connected queue preview

North Star can call `python -B runner/gwstack_runner.py planning-preview --config operator.yaml` as a read-only comparison. Resolve the trusted profile from the assignment. Use the approved worker map under `codex.ticket_checks` and preserve the reviewed host map separately under `delivery.host_only_checks`. The host map uses local ticket keys and exact check lists. Keep an empty map when the approved plan has no private targets. An absent map leaves target confirmation pending. Changes to those maps still require the existing review. Never copy host inputs to a worker. See the [planning loop](planning-loop.md) for action handling.

Run the engine against a clean operator checkout with a complete delivery ticket list. The coverage command reads the plan and the reviewed requirement map. It never claims work, approves a map, launches a worker or publishes a change.

```text
python -B runner/gwstack_runner.py coverage-plan --config operator.yaml --browser-projects en-CA_390 fr-CA_390 --full-queue
```

Use `--candidate PATH` to examine a separate clean verification commit descended from the feature. Only verification changes and explicitly reconciled launcher paths are accepted. With `--full-queue`, the engine checks the proposed bindings against Linear through read-only queries. The projected queue never returns a dispatch window. The normal `delivery-preflight --full-queue` continues to use the committed feature and installed policy.

## Planning and review

- Existing scoped bindings retain their check numbers. The engine proposes appended declarations from a verification candidate only if linked to the assigned requirements.
- By default the planner proposes linked product checks and excludes mock commands. Use `--reuse T1 T2` to select specific existing declarations instead. Host declarations and protected flows stay off workers. Use `--host-only Q1` for legacy private QA.
- For an obsolete, missing operator driver in a ticket's writable paths, `--reserve-driver .engine/verify/old.ps1=.engine/verify/current.py` proposes removing the old path only if the replacement is already tracked and pinned by a golden command. It cannot remove a product file or the last writable path.
- When checks are missing, the engine recognizes scoped NUnit test files with a single owning project, and Playwright e2e specs under their nearest config. Pin the browser matrix explicitly. Unsupported or ambiguous scopes require reconciliation. A missing implementation remains a failing check, separate from an unmapped ticket.
- Use `--patch` to emit the unapproved diff against the inspected candidate. Check its SHA-256 against the JSON proposal. Review the original requirements, host-only checks, command paths and all new expectations before integrating. A successful planning exit means every issue has a proposal. It conveys no test result or delivery permission.

## Execution

The accepted manifest binds each command to a ticket, path and project. The builder and reviewer receive the same test requirements. The engine-owned driver requires separate NUnit methods beginning with the ticket key followed by `_Journey_` and `_Rejects_`, or separate Playwright titles tagged `@T1-journey` and `@T1-control`. The rejection test passes only when the product correctly refuses the invalid operation. Review the assertions and their observed regression independently.

Run with the approved SDK, dependency feed and UI build. Empty, skipped, failed, retried or mismatched results fail the driver. Tests added by the builder remain subject to independent review, integrated acceptance and publication gates. A portable check never proves a private journey.
