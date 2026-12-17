"""Compare correct deliveries under fixed session budgets on multi-file repair chains."""
import argparse
from concurrent.futures import ProcessPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import platform
import subprocess
import statistics
import sys
import tempfile
import time
import zipfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
ORIGINAL = "4139f20b0bb97dd870a5fff55722573e8df23df1"
PRIOR = "ce68ac654770a7625486111a5dfd6d1f94ab8bed"
TARGETS = ("runner/gwstack_runner.py",)
POLICY = dict(objective="quality", min_gain=0.40)
WORKERS = 6
REPEAT = 3
GOAL = 0.15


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
        raise ValueError("Wrong runner")
    group, case = divmod(index, 6)
    try:
        return apps.exercise(("fulfillment", "transit")[group], case, diagnose=False)
    except Exception:
        if group:
            raise ValueError("Incomplete validation") from None
        print("Development harness error", case, flush=True)
        raise


def measure(engine, arm, out, dest):
    cases, runs = {}, []
    # Schedule expensive cases first, interleaving families. Same order for all arms.
    indices = [i + g for i in (2, 0, 1, 3, 4, 5) for g in (6, 0)]
    for repeat in range(REPEAT):
        started = time.monotonic()
        with ProcessPoolExecutor(max_workers=WORKERS) as pool:
            rows = dict(zip(indices, pool.map(run, [engine] * len(indices), indices)))
        elapsed = time.monotonic() - started
        groups = {}
        for i in indices:
            group, case = divmod(i, 6)
            split = ("dev", "validation")[group]
            row = rows[i]
            rollup = groups.setdefault(split, {key: 0 for key in row})
            for key in row:
                rollup[key] += row[key]
            if case != 5:
                entry = cases.setdefault(f"c{i:02}", dict(group=f"g{group}", split=split,
                                                         checks={"correct_receipt": []}))
                entry["checks"]["correct_receipt"].append(row["delivered"])
        if any(g["parked"] != 1 or g["early"] + g["late"] != 3 or g["delivered"] + g["holds"] != 5 for g in groups.values()):
            raise ValueError("Missing outcomes")
        if arm != "one" and any(g["delivered"] != 3 or g["calls"] != 32 or g["late"] != 3 for g in groups.values()):
            raise ValueError("Unexpected baseline")
        result = dict(groups=groups, seconds=round(elapsed, 3),
                      per_hour=round(sum(g["delivered"] for g in groups.values()) * 3600 / elapsed, 2))
        runs.append(result)
        save(dest / f"run-{repeat+1}.json", result)
        print(arm, repeat+1, result, flush=True)

    guards = dict(all_controls=True, stable=all(len(set(c["checks"]["correct_receipt"])) == 1
                                              for c in cases.values()))
    guards["early_detection"] = arm != "one" or all(
        g["early"] == 3 and g["delivered"] == 5 for x in runs for g in x["groups"].values())
    for ref in ("prior", "original"):
        base = json.loads((out / ref / "summary.json").read_bytes())["runs"] if arm == "one" else runs
        for key in ("calls", "chars"):
            def costs(sample, split):
                return [x["groups"][split][key] / x["groups"][split]["delivered"] for x in sample]
            factor = 1 - GOAL if arm == "one" else 1
            guards[key + "_" + ref] = all(
                max(costs(runs, s)) <= factor * (min(costs(base, s)) if arm == "one" else max(costs(base, s)))
                for s in ("validation", "dev"))
        guards["rate_" + ref] = arm != "one" or (
            statistics.median(x["per_hour"] for x in runs) >= 1.10 * statistics.median(x["per_hour"] for x in base))
    return cases, guards, dict(guards=guards, runs=runs)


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
                    goal=GOAL, repeat=REPEAT, files={p.relative_to(HERE).as_posix(): digest(p.read_bytes())
                    for p in HERE.rglob("*") if p.suffix in (".py", ".md")})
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
    save(dest / "trial.json", dict(revision=revision, contract=contract, repeat=REPEAT, seconds=[x["seconds"] for x in stats["runs"]],
                                   policy=POLICY, cases=cases, guards=guards))
    print(arm, guards, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("arm", choices=["original", "prior", "one"])
    args = parser.parse_args()
    main(args.out.resolve(), args.arm)
