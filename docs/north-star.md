# North Star in the public bundle

Start a local dashboard from the repository root with Python 3.11 or newer.

~~~sh
python -B runner/runner_desk.py --port 8797 --db north-star-local.db
~~~

Open http://127.0.0.1:8797/ on the same computer. Use a separate database outside the checkout for ongoing work. Never point a public checkout at a running private Desk database. The server reads the local operator's configuration. Live integrations require their own setup.

## What travels with the source

The board, worker adapters, ticket planner, isolated review loop, delivery checks and regression tests are included. The bundled machine names, project identifiers, inventory, route examples and team defaults are synthetic. The feature-specific pilots demonstrate integrations. Their settings do not authorize a run or grant access to a project.

Keep the real fleet, workspace bindings, project inventory, account controls, credentials, approvals, host-only fixtures and run history outside version control. An operator must verify the selected adapter, revision, current assignment, subscription controls and source package before enabling live actions. Preserve the host-only verification and independent review steps. A successful local test does not establish delivery readiness.

For new features, use the [ticket workflow](../skills/ticket/SKILL.md) after design approval. [Reconcile](../skills/reconcile/SKILL.md) after material scope changes.
