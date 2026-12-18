"""Run offline runner checks and scripted browser trials. No live mode or project input."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[1]
SUITES = ("shadow", "runner", "codex", "ship", "fresh_reviewer", "watch", "recovery")


def summarize(trial, width):
    checks = {"service", "visual", "journey"}
    expected = ["ship"] * width + ["sweep", "review"]
    if not (trial["mode"] == "scripted" and trial["sessions"] == 0
            and trial["passed"] and trial["test_unchanged"] and trial["builders"] == width
            and trial["phases"] == expected and trial["baseline"] == dict.fromkeys(checks, 42)
            and trial["measured"] == dict.fromkeys(checks, 0)
            and trial["head"] and trial["delivery"]["verified_local_ref"] == trial["head"]):
        raise ValueError("Incomplete or inconsistent scripted trial evidence")
    return {key: trial[key] for key in ("builders", "phases", "baseline", "measured",
                                       "sessions", "test_unchanged", "head", "total_seconds")}


def main():
    if len(sys.argv) != 1:
        sys.exit("Offline rehearsal accepts no arguments.")
    with tempfile.TemporaryDirectory(prefix="gwstack-rehearsal-") as tmp:
        env = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
                   GIT_TERMINAL_PROMPT="0", TMPDIR=tmp, TEMP=tmp, TMP=tmp)
        for key in list(env):
            if key.startswith(("GIT_AUTHOR_", "GIT_COMMITTER_", "CODEX_")) or key in {
                "GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_CONFIG_COUNT",
                "ANTHROPIC_API_KEY", "OPENAI_API_KEY", "LINEAR_API_KEY", "GH_TOKEN", "GITHUB_TOKEN"
            }:
                env.pop(key)

        def run(*args):
            return subprocess.run([sys.executable, "-B", *args], cwd=ROOT, env=env,
                                  stdout=subprocess.PIPE, text=True, timeout=300)

        tests = run("-m", "unittest", *("scripts.tests.test_" + name for name in SUITES))
        if tests.returncode:
            sys.exit(tests.stdout or "Offline tests failed")
        trials = []
        for width in (1, 2):
            result = run("scripts/gwstack_factory.py", "--builders", str(width))
            if result.returncode:
                sys.exit(result.stdout or "Scripted trial failed")
            trials.append(summarize(json.loads(result.stdout), width))
        print(json.dumps(dict(mode="offline", suites=SUITES, trials=trials,
                              delivery="verified in disposable local Git repos", live_agents_tested=False), indent=2))


if __name__ == "__main__":
    main()
