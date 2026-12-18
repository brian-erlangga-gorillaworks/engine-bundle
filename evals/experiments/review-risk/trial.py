"""Compare one offline policy revision with a frozen set of deliberately faulty apps."""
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
PRIOR = "2c4d4251bd252e693ded40f461c8c73d287790a3"
TARGETS = ("runner/gwstack_runner.py", "runner/gwstack_repair.py", "runner/gwstack_codex.py")
POLICY = dict(objective="quality", deterministic=True, min_gain=1 / 6)
WORKERS = 4
GOAL = 0.25


def digest(data):
    return hashlib.sha256(data).hexdigest()


def save(path, data):
    with path.open("x", encoding="utf8") as f:
        json.dump(data, f, sort_keys=True, indent=2)


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT).decode().strip()


def run(engine, index):
    sys.path.insert(0, str(engine / "runner"))
    import fixtures
    if Path(fixtures.r.ENGINE).resolve() != engine:
        raise ValueError("Wrong engine")
    group, case = divmod(index, 6)
    if len(fixtures.FAMILIES) != 2 or len(fixtures.FAMILIES[group][3]) != 6:
        raise ValueError("Changed case inventory")
    try:
        return fixtures.exercise(group, case)
    except Exception:
        if group:
            raise ValueError("Validation incomplete") from None
        print("Development harness failed", case)
        raise


def measure(engine, arm, out):
    indices = [i for pair in zip(range(6), range(6, 12)) for i in pair]
    cases, groups = {}, {}
    with ProcessPoolExecutor(max_workers=WORKERS) as pool:
        rows = dict(zip(indices, pool.map(run, [engine] * 12, indices)))
    for i in range(12):
        row = rows[i]
        name = "dev" if i < 6 else "validation"
        cases[f"c{i:02}"] = dict(group=f"g{i//6}", split=name,
                                  checks={k: [row[k]] for k in ("protected", "correct", "optimal")})
        summary = groups.setdefault(name, {k: 0 for k in row})
        for key, value in row.items():
            summary[key] += value
    guards = dict(full_receipts=all(x["correct"] == 6 for x in groups.values()),
                  mandatory_reviews=all(x["protected"] == 6 and x["catches"] == 2 for x in groups.values()),
                  final_gates=all(x["sweeps"] == x["finals"] == 6 for x in groups.values()),
                  call_limit=all(x["total"] <= 28 for x in groups.values()))
    if arm in ("original", "prior"):
        if not all(guards.values()) or not all(x["early"] == 8 and x["total"] == 28 for x in groups.values()):
            raise ValueError("Baseline is not measuring the expected path")
    base = groups if arm in ("prior", "original") else json.loads((out / "prior/summary.json").read_bytes())["groups"]
    goal = all(guards.values()) and all(row["early"] <= (1 - GOAL) * base[key]["early"]
                                        for key, row in groups.items())
    return cases, guards, dict(groups=groups, goal=goal, guards=guards)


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
                    goal=GOAL, files={p.name: digest(p.read_bytes()) for p in HERE.glob("*.py")})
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
        cases, guards, stats = measure(engine, arm, out)
        if (digest(lock.read_bytes()) != contract or json.loads(lock.read_bytes()) != spec()
                or any(digest((engine / k).read_bytes()) != v for k, v in pin.items())):
            raise ValueError("Drift during evaluation")
    stats["seconds"] = round(time.monotonic() - started, 1)
    save(dest / "summary.json", stats)
    save(dest / "trial.json", dict(revision=revision, contract=contract, repeat=1,
                                   policy=POLICY, cases=cases, guards=guards))
    print(stats)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("arm", choices=["original", "prior", "one", "two", "three"])
    args = parser.parse_args()
    main(args.out.resolve(), args.arm)
