# Feature Studio HQ

> **gwstack v2:** say `make dashboard` (`skills/make-dashboard`). The run comes from `.engine/config.yaml`, the rooms from `.engine/departments.yaml` and the live agents from `.engine/status.json`, which the coordinator keeps current with `scripts/gwstack.py status`. The sections below also describe the v1 inputs (run.yaml, the state document, check-ins), which still work.

Open [the studio floor](../board/studio.html) for the illustrated demo. Click a department or desk to see the work behind it. The demo runs from disk. For a real feature, attach a checkout as described below.

A studio run can cover an entire new product or one outcome inside an existing application. A command-line tool, game, library and service can all use the same planner, builder and verifier workflow. Pick departments that describe who does the work and an acceptance test that fits the deliverable. The `feature.slug` field is the stable run identifier for both new and existing software.

## Use the engine from a product repo

The quick way: say `make dashboard` to any engine thread, or run `<engine>/scripts/engine-dashboard.sh` from the product repo. It picks the run and the worker source below for you, and `--init <slug>` attaches a repo that has no run yet. See [skills/make-dashboard](../skills/make-dashboard/SKILL.md).

Keep one engine checkout alongside your product. The product owns its feature branch, run manifest, issue project and worker scope. All features use the same dashboard files from the engine checkout.

From a product checkout with one declared run, the usual launch is:

```powershell
python X:/tools/engine-bundle/scripts/engine_studio_live.py serve
```

The command discovers the product's single run manifest. For a repo with several runs, pass `--run <feature-slug>`. Add `--codex-root <feature-coordinator-thread-id>` to show native workers for that feature. An optional `--feature-name` gives it a display title. Each agent's department is an assignment and its role identifies the work it performs.

For an owner-requested setup, share the loopback address printed by the product's Studio process. A team developing the engine itself can launch a second instance on another port for its own worker tree. That instance belongs to the engine-maintenance project. A product team typically runs just its product dashboard. A paused feature can use `--paused` alongside its saved issue and proof inputs to preserve the feature view while its production work is stopped.

## Open a clone on another computer

Clone the engine branch that contains this guide, then open `board/studio.html` in a browser. The artwork, monitor animations, department rooms, and browser code are included. The interactive demo works offline. A new account sees its own recorded agents when live mode starts.

From the engine checkout, open a local floor for the past hour of Codex activity:

```sh
python scripts/engine_studio_live.py serve --repo . --codex-pc --codex-assignments templates/engine/studio-seats.example.json --port 8766
```

Open the loopback address printed in the terminal. Use Python 3.10 or higher and Git. Live mode reads the current user's compatible Codex Desktop metadata. With a custom Codex data directory, add `--codex-home <directory>`. Stop the server with Ctrl+C.

## Focus on one coordinator or project

Start the dashboard from a Codex session, using the engine checkout as your working directory. The environment variable identifies the current coordinator thread. Its child agents populate the floor automatically.

```powershell
python scripts/engine_studio_live.py serve --repo . --codex-root $env:CODEX_THREAD_ID --port 8766
```

For independent chats attached to the same Desktop project, replace `--codex-root` and its value with `--codex-project <project UUID>`. That scope includes active and finished turns of non-archived project threads and their eligible descendants. A root scope is useful when unrelated features share a project.

The loopback page polls a read-only local Codex adapter every two seconds for recorded turn starts, completions and interruptions. Each desk has a stable worker identity and the observed model. A closed ticket or a recent Git commit cannot light a desk. If the local records are unavailable or an open turn goes stale, the UI should say so. The adapter reads selected fields from the local thread index and turn metadata tables. An old in-progress turn becomes stale after its freshness window. The local metadata schema is version-specific and needs a compatibility check after Codex upgrades. Chat text, tool arguments and reasoning are outside the adapter's data contract.

The [portable department seats](../templates/engine/studio-seats.example.json) map stable agent names such as `frontend_builder` to desks. When starting a worker, use a seat name that fits its assigned work. The seat controls display only. Keep the normal builder and independent verifier briefs. You can copy this file into an attached product repo for consistent assignments on other machines.

An optional assignments file gives a known local thread a department, alias, role and short task. Use `--codex-assignments assignments.json`. A missing assignment leaves the agent visible in Unassigned. Mapping a desk is independent of reporting activity. You can keep a private mapping outside Git.

```json
{
  "version": 1,
  "assignments": {
    "<local thread UUID>": {
      "alias": "UI builder",
      "role": "Builder",
      "department": "Frontend",
      "task": "Implement the review screen"
    }
  }
}
```

## Decision

Pilot four departments on one feature. Frontend owns browser interactions, Backend owns services and storage, Design owns interaction specifications and review artifacts, and QA owns workflow coverage and verification receipts. Coordination has its own desk for cross-department work. Untagged tickets remain visible under Unassigned.

Use a department to answer **where the work belongs**. Use the existing engine role to answer **what this worker may do**. A Frontend builder and an independent verifier can work on the same issue at the same time. The coordinator still allocates slots and owns dispatch. A worker can move desks when their assignment changes.

## Audit

| Source | What it already does | What the studio adds |
| --- | --- | --- |
| [Engine board](../skills/engine-board/SKILL.md) | Reads project issues and state from Linear in a connected host. Counts closed issues, displays checkpoints and asks for owner decisions. | A department floor, workers at desks, their reports, and inspection of evidence alongside the work. |
| [Run config](../templates/engine/config.yaml) | Binds one feature to a Linear project and a feature branch (`.engine/config.yaml`; v1 used `.engine/runs/<slug>/run.yaml`). | Attach the studio to an existing checkout by repo and run slug. No dashboard deployment in each product. |
| [Status file](../templates/engine/status.json) | Records assigned roles, active and ended workers, dispatch times, open findings and waiting work. At triage, worker rows move to the issue history. | A saved observation can populate the floor. A local check-in adds presence since that observation. A fresh browser poll alone supplies no evidence that a worker is still active. |
| [Coordinator](../skills/gwstack-run/SKILL.md) | Enforces one active coordinator, capacity, file fences and independent review. | Department views give the coordinator visibility into handoffs. The display has no power to start a worker, approve a PR or close a ticket. |
| Supplied studio preview | Local worker check-ins, illustrated rooms, Git activity and a review gallery. Its per-worker record is replaced on each check-in. | Keeps its floor metaphor and sprite artwork. Adds a run-scoped activity history, a view of the existing issue inventory, and an explicit distinction between imported data and local updates. |

The feature that prompted this pilot had a green browser suite while its real-file saved-row check remained outstanding. A closed-ticket percentage answered a planning question. A demo owner needed the separate answer to “Has this workflow ever produced the expected stored result?” Show the proof kind, environment or scope in its title, revision and verdict. A missing receipt stays visible as missing. Worker count, ticket count and passed-test count have different denominators.

## Linear setup for the pilot

1. Keep the existing home team, feature project, root issue where applicable, and vertical milestones. A milestone should deliver a user workflow across departments.
2. Existing department labels can group older issues. Leave ambiguous or unlabelled issues in Unassigned. No retagging is required.
3. Keep a single issue through design, implementation and independent verification. Show contributors as workers attached to it. Split a child issue when it has its own deliverable, dependency or acceptance criterion. A department handoff by itself needs one assignment change.
4. Keep readiness, owner decisions, proof owed and release gates in their existing records. Record a business decision once in the project's decision record and link it from affected issues.
5. Consider a separate Linear team when a department actually needs distinct membership, access, workflow administration or a persistent backlog spanning projects. Team creation is a separate organizational decision. See the Teams and Custom Views pages in Linear's documentation.

## Pick parallel work

Use the normal [plan](../skills/gwstack-plan/SKILL.md) and [coordinator](../skills/gwstack-run/SKILL.md). For example, a milestone could end when a reviewer can submit a corrected record and verify the stored result. With the interface settled, a frontend interaction and backend state transition can proceed in parallel when their file fences are disjoint and each has an independent test. Keep the integrated journey at the milestone checkpoint. If they share a contract that must change first, land that change and release the dependent tickets afterward.


## Attach an existing feature

Run these commands from the engine checkout. Use Python 3.10+ and Git. The example uses PowerShell and a repo with an existing `.engine/runs/<slug>/run.yaml`.

```powershell
$repo = 'X:/path/to/product'
$run = 'your-feature-slug'
python scripts/engine_studio_live.py serve --repo $repo --run $run --port 8766
```

Open the printed loopback address. The server reads the selected run from that worktree. A checkout with a different branch can describe a different revision of the same run. For private work, keep exports and receipts outside source control.

To populate the ticket and worker inventory, add `--issues path/to/issues.json --state path/to/state.md` to the serve command. Supply the project's complete, paginated issue list and corresponding Engine state document through the existing authorized connector. Prefer selected issue fields and sanitized worker titles. Preserve the collection time when sharing a snapshot. Updating the files updates the next poll. This connector export is a point-in-time source. The existing hosted board remains the live Linear view.

For a portable snapshot, run the exporter and load the resulting JSON from the studio page.

```powershell
python scripts/engine_studio_snapshot.py --repo $repo --run $run --issues issues.json --state state.md --output studio.json
```

## Watch verification loops

The Verification loops panel joins an issue's saved review stage with current native verifier activity when available. It can identify an active independent verifier by its assigned role and open local turn. Give the seat its actual issue ID or pull request number so the viewer can connect the worker to the right loop. Selecting the worker opens its desk. Selecting the issue opens the work item.

Dispatch the independent verifier through the usual review loop with the ticket or PR link, exact revision, and checklist. To show the assignment in Studio, use the portable seat file or the local v1 file supplied with `--codex-assignments`. A named seat matches the actual agent name. A native thread UUID assignment overrides that worker's seat fields. Put issue-specific values in the thread assignment when reusing a seat.

Give the builder and verifier the same `issue` value, such as `DEMO-42` or a repository-local GitHub reference like `#44`. Set the independent verifier's display role to `Verifier`. Keep the exact PR link and head in the normal brief and proof. The verifier's current-head review and evidence determine disposition. The coordinator applies gate and slot checks. A missing check-in leaves the dispatch record and slot ownership as recorded in Linear.

A recorded round, revision or finding count carries its own provenance. Missing counts stay unknown. A saved “verifying” row alone cannot light a desk. An active verifier with no linked ticket appears separately. At the end of the native turn the active indicator clears. The independent review verdict still belongs in the issue or PR.

## Review evidence

For the optional owner brief, pass `--brief-context path/to/context.json` on the live command or the portable exporter. Supply `version` as the number 1, `objective`, `successCriteria`, `nextEngineering`, and `asOf` as the timestamp when those statements were checked. Add `ownerDecision` only when the owner has a current action. These are short plain strings. Include issue identifiers for traceability and keep private context outside source control. Studio displays this supplied context alongside the run's own evidence.

To display evidence beside a live floor, pass `--proofs path/to/proofs.json`. Each row records a title, kind, revision and status. Add the issue identifier when the receipt concerns a ticket. An optional GitHub or Linear evidence link opens the source. In the example, a UI receipt and a pending saved-result check can share the same revision. Only the first has passed.

```json
[
  {"title":"Review page on phone","kind":"ui-workflow","issue":"DEMO-42","revision":"a12b345","status":"proven"},
  {"title":"Saved rows read back from the isolated service","kind":"persisted-result","issue":"DEMO-42","revision":"a12b345","status":"pending"}
]
```

Each supplied verdict is an attestation. The viewer validates its structure and exposes the source link so a reviewer can examine it.

## Worker movement

For agents without native telemetry, the coordinator can record an observed start in a second terminal. The worker or coordinator can report changes to the same handle. Give distinct attempts distinct IDs.

```powershell
python scripts/engine_studio_live.py check-in --repo $repo --run $run --worker frontend-builder --role builder --department Frontend --status active --issue DEMO-42
python scripts/engine_studio_live.py check-in --repo $repo --run $run --worker frontend-builder --role builder --department Frontend --status done --issue DEMO-42
python scripts/engine_studio_live.py check-in --repo $repo --run $run --worker qa-verifier --role verifier --department QA --status active --issue DEMO-42
```

Check in when work starts, waits, resumes, changes hands or ends. Record active check-ins only following an actual report. Teams using manual check-ins can also work without a native session feed. The same machine's linked worktrees share one per-run SQLite file in the Git common directory. Remote chats appear through the imported state or a coordinator relaying observed updates. The PC adapter and manual check-in store are local to this computer. Stopping the loopback server ends viewing and retains local history.

## Pilot exit criteria

- Select a worker and trace its current issue, role, department and report time. Compare the roster to independently enumerated workers, including unreported or stale sessions.
- Observe one cross-department handoff on the same issue identifier, a waiting assignment, a completed worker, and an expired check-in. Verify that a browser refresh creates no activity.
- Compare the board's issue inventory with the source project. Check desktop and phone access to unassigned tickets, inactive workers, and evidence.
- Ask a demo owner to find an outstanding persisted-result proof and its next owner. Track how long the lookup takes, how many sessions are missing, and how many tickets have conflicting department labels. Compare against the existing board on the same feature before expanding.
- Compare native presence with the worker roster from another device or agent provider. If cross-machine gaps affect delivery, add an authenticated provider feed with stable worker IDs and timestamps before splitting Linear teams.
