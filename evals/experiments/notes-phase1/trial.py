"""Compare the same frozen checks with one and three independent browser contexts."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess

HERE = Path(__file__).resolve().parent
PROBE = HERE / "probe.cjs"
BATCH = HERE.parents[1] / "checks/browser-batch.mjs"
POLICY = {"objective": "seconds", "min_gain": 0.15}
ORDER = [1, 3, 3, 1, 1, 3]


def freeze(root):
    files = [PROBE, BATCH, Path(__file__), root / "server.mjs", root / "notes.html"]
    return {**{f.name: hashlib.sha256(f.read_bytes()).hexdigest() for f in files},
            "node": subprocess.check_output(["node", "-v"], text=True).strip(),
            "playwright": subprocess.check_output(
                ["node", "-p", "require('playwright/package.json').version"], cwd=HERE, text=True).strip(),
            "policy": POLICY, "order": ORDER}


def save(path, data):
    with path.open("x", encoding="utf-8") as out:
        json.dump(data, out, indent=2)


def run(root, dest):
    dest.mkdir(parents=True, exist_ok=False)
    contract = freeze(root)
    save(dest / "freeze.json", contract)
    digest = hashlib.sha256(json.dumps(contract, sort_keys=True).encode()).hexdigest()
    times = {1: [], 3: []}
    scores = {1: {}, 3: {}}
    expected = None
    for i, workers in enumerate(ORDER, 1):
        out = subprocess.run(["node", str(PROBE), str(root), str(workers)], capture_output=True,
                             text=True, timeout=240)
        if out.returncode:
            raise SystemExit(f"Trial {i} incomplete or failed controls. No promotion.")
        result = json.loads(out.stdout)
        elapsed = result.pop("seconds")
        if expected is None:
            expected = result
        if expected != result or freeze(root) != contract or len(result["cases"]) != 36:
            raise SystemExit("Fixture, environment or checks changed.")
        times[workers].append(elapsed)
        for row in result["cases"]:
            if row["passed"] is not True:
                raise SystemExit("Failed observation")
            scores[workers].setdefault(row["id"], []).append(row["passed"])
        save(dest / f"attempt-{i}.json", dict(workers=workers, seconds=elapsed, browser=result["browser"]))
        print(f"Trial {i} ({workers} workers) all 36 observations passed in {elapsed:.2f}s", flush=True)
    for workers in times:
        # A failed or absent check aborts collection before this point.
        cases = {r["id"]: dict(group=r["group"], split=r["split"], checks={"expected": scores[workers][r["id"]]})
                 for r in expected["cases"]}
        if len(cases) != 36 or sum(c["split"] == "dev" for c in cases.values()) != 28:
            raise SystemExit("Incorrect case inventory")
        save(dest / f"workers-{workers}.json", dict(contract=digest, policy=POLICY, repeat=3,
             revision=f"{contract[BATCH.name]}-workers-{workers}", seconds=times[workers],
             guards={"ran": True, "all_negative_controls": True}, cases=cases))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    run(args.snapshot.resolve(), args.destination.resolve())
