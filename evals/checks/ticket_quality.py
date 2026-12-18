"""Deterministic scheduler trial. The supplied validation file is not a source of tuning examples."""
from __future__ import annotations

from pathlib import Path
import json
import hashlib
import sys
import argparse
import platform
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import gwstack_cut as cut


def development():
    for i, (a, b, expected) in enumerate([
        ("python verify.py invoices", 'python   verify.py "invoices"', 1),
        ("node check.cjs 'get label'", 'node check.cjs "get label"', 1),
        ("pytest -k one", "pytest -k two", 2),
        ("pytest 'two words'", "pytest two words", 2),
        ("python a.py", "python 'unterminated", "hold"),
    ]):
        parts = [dict(id="T"+n, outcome="Check feature "+n, goal="Verify result "+n, route="",
                      writes=[n+".js"], reads=[], resources=[], milestone=0, effort=6,
                      checks=["c"+n], needs={}, merge_after={}) for n in ("1","2")]
        yield dict(id=f"d{i}", group=f"dev{i}", parts=parts, jobs={"c1":a,"c2":b}, expected=expected)


def grade(case):
    try:
        result = cut.propose(dict(parts=case["parts"], jobs=case["jobs"], slots=4,
                                  costs=dict(review=1, integration=1, coordination=0, final=2)))
    except ValueError:
        return case["expected"] == "hold"
    selected = result["candidates"][result["selected"]]
    if result["action"] != "proposal_only" or result["final_jobs"] != sorted(case["jobs"]):
        return False
    if selected["peak"] != case["expected"]:
        return False
    rows = {p["id"]:p for p in selected["tickets"]}
    for part in case["parts"]:
        row = rows[part["id"]]
        if not set(part["checks"]) <= set(row["checks"]):
            return False
        for dep in part["needs"].keys() | part["merge_after"].keys():
            if rows[dep]["integrated"] > row["start"]:
                return False
    return True


def digest(data):
    return hashlib.sha256(data).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cases", type=Path)
    parser.add_argument("trial", type=Path)
    parser.add_argument("--sha256", required=True)
    args = parser.parse_args()
    raw = args.cases.read_bytes()
    if digest(raw) != args.sha256:
        raise SystemExit("Validation set changed")
    contract = digest(raw + Path(__file__).read_bytes() + (sys.version + platform.platform()).encode()
                      + (ROOT/"scripts/gwstack_queue.py").read_bytes())
    revision = digest(Path(cut.__file__).read_bytes())
    cases = {}
    start = time.perf_counter()
    for split, items in (("dev",list(development())), ("validation",json.loads(raw))):
        count = 0
        for case in items:
            if case["id"] in cases:
                raise ValueError("Duplicate case")
            ok = grade(case)
            cases[case["id"]] = dict(group=case["group"], split=split, checks={"schedule":[ok]})
            count += ok
            if not ok and split == "dev":
                print("Development miss",case["id"])
        print(split, count, "/", len(items))
    control = next(development())
    control["jobs"]["c2"] = control["jobs"]["c1"]
    guards = dict(positive=grade(control), negative=not grade(dict(control, expected=2)))
    report = dict(revision=revision,contract=contract,repeat=1,policy=dict(deterministic=True,
                  objective="quality", min_gain=0.01), guards=guards, cases=cases)
    with args.trial.open("x", encoding="utf8") as f:
        json.dump(report,f)
    print("seconds",round(time.perf_counter()-start,3), "guards", guards)


if __name__ == "__main__":
    main()
