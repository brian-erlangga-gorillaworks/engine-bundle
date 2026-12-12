# Runner hygiene (self-hosted runners)

Read this when a product repo runs CI on self-hosted runners. Setup proposes it as one setup ticket; the workflow change is in the human lane, so it is made only on the owner's yes.

## Why

A self-hosted runner keeps its work folder between jobs. A job that runs Docker (a browser test job, a database container) can leave files there owned by root. The next job on that runner then fails at `actions/checkout` with `fatal: not a git repository`, `--local can only be used inside a git repository` or `The process '/usr/bin/git' failed with exit code 128`, though the code is fine. On a live run this stopped every merge for about three hours. `scripts/engine-ci-triage.sh` tells these failures apart and the coordinator re-runs them once; these two steps stop them happening.

## The steps

Put this step first in every job on a self-hosted runner, before `actions/checkout`. It gives the work folder back to the runner user. When nothing is owned by root it changes nothing.

```yaml
      - name: Give the work folder back to the runner user
        run: docker run --rm -v "$GITHUB_WORKSPACE:/w" alpine chown -R "$(id -u):$(id -g)" /w
```

Put this step last in every job that runs containers. `if: always()` makes it run when an earlier step failed too.

```yaml
      - name: Clean up containers and the work folder
        if: always()
        run: |
          docker compose down -v --remove-orphans 2>/dev/null || true
          docker run --rm -v "$GITHUB_WORKSPACE:/w" alpine sh -c 'rm -rf /w/* /w/.[!.]* 2>/dev/null || true'
```

Drop the `docker compose` line when the job does not use Compose. A runner without Docker needs neither step.

## Still failing

When the triage names the same runner twice (`suspect_runners`), the runner itself needs a look: its disk, its service, its folder rights. That is the owner's, never the engine's.
