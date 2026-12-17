"""Freeze, export and score one offline engine revision. No live mode."""
import argparse
from concurrent.futures import ProcessPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import tempfile
import time
import zipfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
ORIGINAL = "4139f20b0bb97dd870a5fff55722573e8df23df1"
PRIOR = "ac7409462bebac39be456ceccf4b8a4d98c5cbe3"
TARGETS = ("runner/gwstack_repair.py", "runner/gwstack_runner.py")
POLICY = dict(objective="quality", deterministic=True, min_gain=0.5)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def save(path, data):
    with path.open("x", encoding="utf8") as f:
        json.dump(data, f, sort_keys=True, indent=2)


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT).decode().strip()


def run(engine, index):
    sys.path.insert(0, str(engine / "runner"))
    import apps
    if Path(apps.r.ENGINE).resolve() != engine:
        raise ValueError("Wrong engine")
    # First pair require early review. The second pair are controls for a hard
    # cap and an ordinary three-session repair. Do not open validation traces.
    app = apps.SEARCH if index % 2 else apps.STOCK
    if index == 2:
        return apps.exercise(app, ceiling=7)
    if index == 3:
        return apps.exercise(app, initial=5, ceiling=6, review=False)
    return apps.exercise(app, feature=index == 1, review=index == 0, diagnose=index == 0)


def score(engine, dest, contract, revision):
    with ProcessPoolExecutor(max_workers=2) as pool:
        rows = list(pool.map(run, [engine] * 4, range(4)))
    cases = {}
    for index, row in enumerate(rows):
        group = index % 2
        expected = index != 2
        cases[f"c{index}"] = dict(group=f"g{group}", split=("dev", "validation")[group],
                                  checks={"receipt": [row["ready"] == expected],
                                          "readback": [row["correct"] == expected]})
    guards = dict(hard_cap=rows[2] == dict(ready=False, correct=False, calls=4, added=0),
                  ordinary=rows[3] == dict(ready=True, correct=True, calls=6, added=1),
                  exact_grant=all((x["calls"], x["added"]) == ((8, 1) if x["ready"] else (4, 0))
                                  for x in rows[:2]))
    if not all(guards.values()):
        raise ValueError("A budget or ordinary-cycle control failed")
    summary = dict(ready=sum(x["ready"] for x in rows), expected_ready=3,
                   simulated_calls=sum(x["calls"] for x in rows), guards=guards)
    save(dest / "trial.json", dict(revision=revision, contract=contract, repeat=1,
                                   policy=POLICY, cases=cases, guards=guards))
    return summary


def main(out, arm):
    if out.is_relative_to(ROOT):
        raise ValueError("Keep results outside the checkout")
    for key in list(os.environ):
        if key.upper().startswith(("OPENAI_", "CODEX_", "CLAUDE_", "ANTHROPIC_", "AZURE_OPENAI_",
                                   "GH_", "GITHUB_", "LINEAR_", "GIT_CONFIG_")):
            del os.environ[key]
    os.environ.update(GIT_ALLOW_PROTOCOL="file", PYTHONDONTWRITEBYTECODE="1")
    lock = out / "freeze.json"
    spec = dict(frozen=ORIGINAL, prior=PRIOR, policy=POLICY, targets=TARGETS, python=sys.version,
                environment=platform.platform(), git=git("--version"), model="scripted",
                files={p.name: digest(p.read_bytes()) for p in HERE.glob("*.py")})
    out.mkdir(parents=True, exist_ok=True)
    if arm == "original":
        save(lock, spec)
    if json.loads(lock.read_bytes()) != json.loads(json.dumps(spec)):
        raise ValueError("Changed evaluation contract")
    contract = digest(lock.read_bytes())
    dest = out / arm
    dest.mkdir()
    base = ORIGINAL if arm == "original" else PRIOR
    started = time.monotonic()
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        archive = root / "engine.zip"
        git("archive", "--format=zip", "-o", str(archive), base)
        engine = root / "engine"
        with zipfile.ZipFile(archive) as source:
            source.extractall(engine)
        if arm == "candidate":
            for name in TARGETS:
                (engine / name).write_bytes((ROOT / name).read_bytes())
        pin = {name: digest((engine / name).read_bytes()) for name in TARGETS}
        revision = digest(json.dumps([base, pin], sort_keys=True).encode())
        save(dest / "start.json", dict(base=base, files=pin, revision=revision, contract=contract))
        stats = score(engine, dest, contract, revision)
    stats["seconds"] = round(time.monotonic() - started, 1)
    save(dest / "summary.json", stats)
    print(stats)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("arm", choices=["original", "prior", "candidate"])
    args = parser.parse_args()
    main(args.out.resolve(), args.arm)
