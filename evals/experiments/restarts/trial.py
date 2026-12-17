"""Compare correct deliveries under fixed session budgets on hard process exits during repair."""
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
PRIOR = "e322a08a3ff232a5c92d443b31fdcc1649177fb5"
TARGETS = ("runner/gwstack_runner.py", "runner/gwstack_repair.py")
POLICY = dict(objective="quality", min_gain=0.5, deterministic=True)
WORKERS = 6
REPEAT = 1
GOAL = 0.20


def digest(data):
    return hashlib.sha256(data).hexdigest()


def save(path, data):
    with path.open("x", encoding="utf8") as f:
        json.dump(data, f, sort_keys=True, indent=2)


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT).decode().strip()


def run(engine, index):
    group, stage = divmod(index, 9)
    family = ("fulfillment", "sensors")[group]
    restarts = 2 if stage == 5 else 1
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        for iteration in range(restarts + 1):
            p = subprocess.run([sys.executable, "-B", "-I", HERE/"child.py", engine, root,
                                family, str(stage), str(iteration)], capture_output=True, timeout=300)
            if p.returncode != (76 if iteration < restarts else 0):
                if group:
                    raise ValueError("Incomplete validation")
                raise ValueError(f"Development {stage} process {iteration}: {p.stdout!r} {p.stderr!r}")
            if iteration < restarts and (root/"state/qa-delivery.json").exists():
                raise ValueError("Premature receipt")
        return json.loads((root/"result.json").read_bytes())


def measure(engine, arm, out, dest):
    groups, cases = {}, {}
    order = [i + k for i in (5, 1, 3, 2, 0, 4, 8, 6, 7) for k in (9, 0)]
    with ProcessPoolExecutor(max_workers=WORKERS) as pool:
        rows = dict(zip(order, pool.map(run, [engine]*len(order), order)))
    for i in order:
        group, stage = divmod(i, 9)
        split = ("dev", "validation")[group]
        row = rows[i]
        if stage < 6:
            cases[f"c{i:02}"] = dict(group=f"g{group}", split=split,
                                    checks={"verified_delivery": [row["delivered"]]})
        rollup = groups.setdefault(split, {key: 0 for key in row})
        for key in row:
            rollup[key] += row[key]
    guards = dict(interrupted=all(x["exits"] == 10 for x in groups.values()),
                  safe_stops=all(x["safe_stop"] == 3 for x in groups.values()),
                  recovered=arm != "one" or all(x["delivered"] == 6 and x["early"] == 4
                                                for x in groups.values()))
    if arm != "one" and any(x["delivered"] != 2 or x["late"] != 4 for x in groups.values()):
        raise ValueError("Baseline did not reproduce the lost review")
    for ref in ("prior", "original"):
        base = json.loads((out/ref/"summary.json").read_bytes())["groups"] if arm == "one" else groups
        for key in ("calls", "chars"):
            guards[key + "_" + ref] = arm != "one" or all(
                row["delivered"] > 0 and row[key]/row["delivered"] <=
                (1-GOAL)*base[s][key]/base[s]["delivered"] for s, row in groups.items())
    return cases, guards, dict(guards=guards, groups=groups)


def main(out, arm):
    if out.is_relative_to(ROOT):
        raise ValueError("Keep reports outside Git")
    for key in list(os.environ):
        if key.upper().startswith(("OPENAI_", "CODEX_", "CLAUDE_", "ANTHROPIC_", "AZURE_OPENAI_",
                                   "GH_", "GITHUB_", "LINEAR_", "GIT_CONFIG_")):
            del os.environ[key]
    os.environ.update(GIT_ALLOW_PROTOCOL="file", PYTHONDONTWRITEBYTECODE="1", PYTHONUTF8="1")
    out.mkdir(parents=True, exist_ok=True)
    lock = out / "freeze.json"
    def spec():
        return dict(frozen=ORIGINAL, prior=PRIOR, policy=POLICY, targets=list(TARGETS), python=sys.version,
                    environment=platform.platform(), git=git("--version"), model="scripted", workers=WORKERS,
                    goal=GOAL, repeat=REPEAT, files={p.relative_to(HERE.parent).as_posix(): digest(p.read_bytes())
                    for lab in (HERE, HERE.parent/"repair-chain") for p in lab.rglob("*") if p.suffix in (".py", ".md")})
    if arm == "original":
        save(lock, spec())
    if json.loads(lock.read_bytes()) != spec():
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
        if arm not in ("prior", "original"):
            for name in TARGETS:
                (engine / name).write_bytes((ROOT / name).read_bytes())
        pin = {name: digest((engine / name).read_bytes()) for name in TARGETS}
        revision = digest(json.dumps([base, pin], sort_keys=True).encode())
        save(dest / "start.json", dict(base=base, files=pin, revision=revision, contract=contract))
        cases, guards, stats = measure(engine, arm, out, dest)
        if (digest(lock.read_bytes()) != contract or json.loads(lock.read_bytes()) != spec()
                or any(digest((engine / k).read_bytes()) != v for k, v in pin.items())):
            raise ValueError("Drift during evaluation")
    stats["seconds"] = round(time.monotonic() - started, 1)
    save(dest / "summary.json", stats)
    save(dest / "trial.json", dict(revision=revision, contract=contract, repeat=REPEAT,
                                   policy=POLICY, cases=cases, guards=guards))
    print(arm, stats, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("arm", choices=["original", "prior", "one"])
    args = parser.parse_args()
    main(args.out.resolve(), args.arm)
