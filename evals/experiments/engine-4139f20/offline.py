"""Freeze once at 4139f20. Run one local arm per invocation, without a model CLI."""
import argparse
import hashlib
import json
from pathlib import Path
import platform
import subprocess
import sys
import tempfile
import time

import gates
import cases
from gates import HERE, ROOT, require, save

BASE = "4139f20b0bb97dd870a5fff55722573e8df23df1"
TARGET = "runner/gwstack_codex.py"
POLICY = {"deterministic": True, "objective": "quality", "min_gain": 0.25}


def output(*argv):
    return subprocess.check_output(argv, cwd=ROOT, text=True, encoding="utf8").strip()


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def fingerprint(snapshot):
    paths = output("git", "ls-tree", "-r", "--name-only", BASE).splitlines()
    fixed = {name: sha((ROOT / name).read_bytes()) for name in paths if name != TARGET}
    return dict(base=BASE, files=fixed, policy=POLICY,
                grader={p.name: sha(p.read_bytes()) for p in HERE.glob("*.py")},
                snapshot={name: sha((snapshot / name).read_bytes()) for name in ("server.mjs", "notes.html")},
                python=sys.version, system=platform.platform(), git=output("git", "--version"),
                node=output("node", "-v"), playwright=output("node", "-p", "require('playwright/package.json').version"),
                chromium=output("node", "-p", "require('playwright').chromium.executablePath()"),
                workers=1, models="scripted only", trials=1)


def arm(snapshot, out, label):
    require(not out.is_relative_to(ROOT), "Keep evidence outside Git")
    out.mkdir(parents=True, exist_ok=True)
    lock = out / "freeze.json"
    spec = fingerprint(snapshot)
    if label == "base":
        require(output("git", "rev-parse", "HEAD") == BASE and
                not output("git", "diff", "--name-only", BASE), "Dirty baseline")
        save(lock, spec)
    require(json.loads(lock.read_text(encoding="utf8")) == spec, "Inputs, toolchain or grader changed")
    revision = sha((ROOT / TARGET).read_bytes())
    dest = out / label
    dest.mkdir()
    started = time.monotonic()
    save(dest / "start.json", {"revision": revision, "contract": sha(lock.read_bytes())})
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        rows, metrics = cases.score(Path(tmp))
    save(dest / "metrics.json", metrics)
    print(metrics, flush=True)
    checks = gates.run(snapshot, dest)
    original = json.loads((out / "base/metrics.json").read_text(encoding="utf8"))
    checks["no_growth"] = all(n <= original["chars"][k] for k, n in metrics["chars"].items())
    require(spec == fingerprint(snapshot) and sha((ROOT / TARGET).read_bytes()) == revision,
            "Inputs changed during trial")
    save(dest / "trial.json", dict(contract=sha(lock.read_bytes()), revision=revision, repeat=1,
                                   policy=POLICY, cases=rows, guards=checks))
    print("Completed in", round(time.monotonic() - started, 1), "seconds")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("label", choices=["base", "builder", "sweep"])
    args = parser.parse_args()
    gates.isolate()
    arm(args.snapshot.resolve(), args.out.resolve(), args.label)
