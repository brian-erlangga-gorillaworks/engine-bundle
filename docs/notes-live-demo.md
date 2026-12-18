# Demo the Notes handoff

## Live Notes build

[Open Notes verification in North Star](http://127.0.0.1:8797/#notes-build). This route is limited to the existing Linux Notes pilot. Start North Star with `python -B runner/runner_desk.py --notes-worker --port 8797` in this checkout. The server listens on loopback. Keep it open during the run. On Windows, `./runner/desk_service.ps1 Install` registers the dashboard for the current user's sign-in. Use `Status` to inspect the task or `Remove` to unregister it. The task starts only the local web server. Sleep, sign-out, loss of VPN access or a disconnected host can interrupt monitoring.

1. In Machines choose minisforum2, Notes search, Codex Primary, GPT-6.2 Sol and High. **Save assignment** stores the route and leaves it paused. **Save & start build…** opens the next review. Saving alone never spends a session.
2. If the previous run left edits, use **Review changes**. Recheck the disposable copy when needed. Seven passing checks and a separate successful UI check on the edits allow a human to review the exact patch and approve a local checkpoint. North Star applies the pinned engine’s test-file exclusions and 600-line auto-commit limit. Strict paths still require separate review. Closing the dialog keeps the checkout unchanged.
3. On a clean checkout, choose **Start /ship** or **Resume /ship**. Review the scope and session allowance. Expand **Models and run details** to check the revision and roles. **Approve & start** or **Approve & resume** authorizes one run. Confirmation expires after five minutes. The worker rechecks login, included-only controls, sandbox, project and scope. Nothing is pushed to GitHub or written to Linear.
4. In Agent activity, Run shows the latest worker snapshot. Select a finding or session for details. Replay compresses the recorded activity. Swarm demo animates three hypothetical builder and reviewer pairs locally. The current Notes engine handles one builder, automated checks, a sweep and independent review in sequence, with repairs returning to verification. Pause requests a hold at a boundary. Stop also revokes approval. Neither kills an active model request. Resume is a new approval against the saved revision. The worker can repeat earlier checks.
5. If contact is lost, keep the reservation and use **Reconcile run**. An unresolved start requires operator inspection. A clean matching final receipt with independent review is required for QA. The pilot uses continuous daily and per-run session allowances. The count tracks usage. Earlier receipts can still show a session hold. Each approved run has a 24-hour approval window with no automatic renewal. Provider quotas, repeated-failure safeguards and individual timeouts still apply.

## Read the evidence

Open **Verification → App changes**. Each card shows a filtered-search screenshot from a sweep on the indicated Git revision. The data in those screens can vary by sweep. Select the card to inspect the full capture, the findings for that revision and the committed changes to the Notes server, tests and mutation checks. Select a filename to see the patch. North Star labels patches cut off at 10 KB.

The comparison uses the original starter for the spec, golden cases, baseline check and search driver. A match covers those four committed files only. The runner can still be working on uncommitted changes. A screenshot can show a visible result without establishing what happened on a retry or in another tab.

The dashboard warns about repeated app content or finding titles, increases in blockers, unchanged or increasing finding counts, and consecutive sweeps of one revision. A phase without a change for ten minutes and a live snapshot older than 75 seconds also prompt inspection. These are prompts to investigate. None automatically approves, stops or merges work.

Select a verification stage to see what was checked. **Trust ladder** shows whether the acceptance files are intact, runner checks passed, the sweep was clean and independent review passed. **Prevent repeats** shows committed rules and any uncovered cases on this revision. Adding a rule does not establish that its test passed. Neither display changes repository policy.

## Steer an approved feature

**Steer build** opens a prompt for the Notes builder. A worker without guidance support allows a local draft, a copy for development chat and a separate pause request. A local draft never travels with an approval. When both ends support guidance, reopen the draft and select **Save for next approval**. Check the exact text in the approval dialog. Edits invalidate pending confirmations. Guidance is for one approved run, including its repairs. The sweeper and independent reviewer do not get the builder's note. Changing a requirement still needs a revised plan.

## Verification environment

North Star checks the fixed Notes runtime during staging and exercises the real UI verifier before offering a build and again before activation. It runs a private loopback page at 390 and 1440 pixels inside the verification sandbox. The health check is read-only. **Check & repair** retries the environment check without launching a model. A successful tool check does not count as a product review.

If a package is missing, the worker can install the exact pinned versions of axe-core, Playwright and Playwright Core from npm with integrity checks and package scripts disabled. It installs into a temporary folder and moves only missing modules into the isolated pilot runtime. Each invocation permits one repair batch and one retry. A conflicting version, missing browser, altered contract or unresolved install leaves the build on hold. North Star never changes app dependencies, app code, approvals or session limits for a repair.

**Insights → Notes build outcomes** counts completed attempts by receipt. A missing dependency remains an environment failure even after the runtime is repaired. Repeated refreshes and disposable checks do not create additional attempts. A new clean benchmark needs a separate clean checkout and its own approval. A checkpoint continuation is a recovery run.

## Prepared demonstration

Keep rehearsal results separate from fresh builds. Open **Rehearsal** in Verification for the prepared app on minisforum4.

1. Start in your development chat with the Notes starter checkout. Say “/spec Let me find a note by typing part of its title. Ask me the highest-impact questions together. Save the decisions and acceptance checks locally.” For the existing example, confirm case-insensitive title matches, a retained filter after edits and safe retries. Approve the saved PRD.
2. Say “/mock Show the search, no matches, delete confirmation and failed save on a phone and desktop.” Try a mixed-case search, cancel a delete and retry a save. Approve a version by name. For a short presentation, show the already approved v1 using Prototype in North Star.
3. Say “/ticket Show the smallest independently testable changes, blockers and tests. Show the publication destination and files before you push. Do not publish, update Linear or start a model yet.” For this rehearsal use the existing six-ticket plan. The first implementation issue is MAR-1094.
4. In [North Star](http://127.0.0.1:8794/), choose Mars and Notes search. Open Machines, select minisforum2, set Team or project to Notes search, select a provider, account, model and effort, then Save assignment. You can use No model for this rehearsal. If assigned already, skip this setup.
5. Select Rehearse handoff, review the contents, then confirm the transfer. You can also use Work → Rehearse handoff. Explain that this is a direct Arc rehearsal. The code, PRD, approved mock, plan and checks come from a fixed local folder. Your chat is never copied. The runner tests an unmodified starter and a separate existing solution in temporary folders and discards both. Two original API failures should fall to zero. The receipt shows elapsed time and primary sign-in status.
6. For the full browser checks, open Verification → Test prepared app. This separate, pinned job runs on minisforum4. It tests the prepared app at 390 and 1440 pixels. In Work, choose **Run locally** to open the prepared Notes demo in a new tab. If the browser blocks the tab, select **Open Notes** in the dialog. Type mIlK and try adding a note that does not match. Clear search to see it. This local in-memory build is independent of any runner output.
7. Open Verification → Practice review. Explain the human hold, record the retry decision and clear the simulated block. This exercise changes no real ticket.

## Continuous repairs on minisforum2

The approval window lasts up to 24 hours. Its five-minute confirmation screen is only for starting the run. Once approved, the worker can repeat build, check, sweep and independent review without a prompt at the third cycle or any later round. It stops on successful verification for human QA. Closing the confirmation screen leaves the worker paused.

If the previous run stopped at the old limit, open **What needs repair → Review repair**. Use **Steer build** to add an optional instruction, then **Save & review**. Check the saved findings and click **Approve & resume** once. The old approval remains inactive. The builder receives the guidance alongside required fixes. A fresh reviewer evaluates the original requirements independently.

For an unexpected stop, check the revision and failure first. Conflicting requirements need an owner decision. If a defect survives the stronger repair and is parked, investigate the implementation and the reproducer before a new attempt. A missing verification tool, an expired approval or an interrupted connection can also block progress. Restore the prerequisite and confirm the worker state before resuming. The worker never renews approvals or bypasses subscription limits.

## Account setup

Choose a provider and a named profile in the machine editor. Add creates a nickname on this North Star. Only a profile label and last successful check can be published to a configured shared folder.  Sign in first checks the official CLI on the runner. Confirm opening a native terminal, or installing the official CLI there if absent. Finish the provider login yourself. Check sign-in again, then save the assignment. The account nickname does not verify a person's identity. Verify the subscription and disable paid overages with the provider. Only the approved Notes build can start model sessions from North Star. The machine is occupied during terminal login. A separate Linux account is needed to isolate people sharing a machine.

## Shared team version

Use the new /ticket first-publication option in the coordinator checkout. The owner reviews the proposed repository, new branch and exact files. The engine can publish the approved context as a single commit. A draft PR is optional for collaboration. The worker receives a trusted receipt, checks out that exact commit and verifies the manifest. A different head or changed approval stops the handoff. The Git helper has been tested with a local bare repository. Connecting GitHub receipts to a shared North Star remains separate from the staged Notes pilot.

The original pilot has no configured GitHub remote. This demo does not publish to GitHub. Its direct handoff is pinned to the reviewed Notes files. Editing them requires a fresh review and pin. Do not add general working folders, credentials or chat histories to a transfer.
