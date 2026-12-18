# Hill-climb A/B on minisforum4

This compares today's /ship engine against PR 58 on three fresh tasks. Each task has a private grader.

- **Arm old** is a read-only copy of `~/pdf-run/engine`, run with `provider: claude` on the Agent SDK.
- **Arm new** is PR 58 (`c87519d`), run with `codex.backend: claude`.

Both arms use the same models: Sonnet 5.5 high builds and sweeps, and Opus 5.5 high reviews.

## Limits agreed with the live run

- Everything lives in `~/hillclimb-ab`.
- Never write to `~/pdf-run`. Copying from it is fine.
- Don't touch `~/.config/gwstack`, the dashboard, GitHub or Linear. Delivery is off in both arms.
- Arms run one at a time, so at most one Claude session runs at once, under `nice -n 10`.
- The batch stops at the first sign of a usage limit.
- No ports are opened.
- Expect about 36 Claude sessions in total. They share the live run's subscription limit.

## Setup (once)

```bash
mkdir -p ~/hillclimb-ab && cd ~/hillclimb-ab
unzip -q /path/to/hillclimb-ab-kit.zip -d kit
cp -a ~/pdf-run/engine ~/hillclimb-ab/engine-live          # read-only copy of today's /ship engine
python3 -m venv venv
SDK=$(~/pdf-run/venv/bin/pip freeze | grep -i '^claude-agent-sdk==')   # match the run's SDK and bundled CLI
venv/bin/pip install -q -r engine-live/runner/requirements.txt "$SDK"
mkdir -p bin home
ln -sf "$(find venv -path '*claude_agent_sdk/_bundled/claude' -type f | head -1)" bin/claude
HOME=~/hillclimb-ab/home bin/claude --version
```

## Sign in (Brian, by device code)

This login is separate from the run's `CLAUDE_CONFIG_DIR`, because it lives under the isolated HOME.

```bash
HOME=~/hillclimb-ab/home ~/hillclimb-ab/bin/claude auth login
HOME=~/hillclimb-ab/home ~/hillclimb-ab/bin/claude auth status    # expect loggedIn true, claude.ai, no apiKeySource
```

Once Brian confirms that the login uses only included usage, with extra usage and credits off, write arm new's record:

```bash
HOME=~/hillclimb-ab/home ~/hillclimb-ab/venv/bin/python ~/hillclimb-ab/kit/attest.py
```

## Run

```bash
cd ~/hillclimb-ab && nohup bash kit/run_ab.sh > ab.log 2>&1 &
tail -f ab.log
```

To run one pair only, for example: `bash kit/run_ab.sh shift-pay:old shift-pay:new`.

## Send back

- `~/hillclimb-ab/ab.log`
- `~/hillclimb-ab/tally.txt`
- For each run folder in `~/hillclimb-ab/runs/*/`: `reports/score.log`, `reports/loop.log` and `state/runs.jsonl`

Don't send the graders, `fresh_judges.py` and `judge.py`, to any builder. They stay in the kit folder.
