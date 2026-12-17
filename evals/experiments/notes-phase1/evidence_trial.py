"""Exercise real campaign validation on synthetic evidence, never a worker or tracker."""
import argparse
from hashlib import sha256
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "runner"))
import gwstack_runner as r

PIN = "a1f2c1d6ac3b7069ea38e7ce7b46fd60a37ceca6"
CASES = [
    ("d0", "coverage", "dev", True),
    ("d1", "coverage", "dev", False),
    ("d2", "coverage", "dev", False),
    ("d3", "coverage", "dev", False),
    ("v0", "provenance", "validation", True),
    ("v1", "provenance", "validation", False),
    ("v2", "provenance", "validation", False),
    ("v3", "provenance", "validation", False),
    ("v4", "provenance", "validation", False),
]


def exercise(gate, case, root):
    branch = "feature/demo"
    cfg = dict(repo=str(root), state_dir=str(root), loop={})
    def campaign():
        return gate.Campaign(cfg, branch, r.atomic_json)
    first = root / ".engine/sweep/a/bugs.json"
    for name in "ab":
        head = name * 40
        c = campaign()
        c.reserve(head)
        row = dict(id="X1", title="Lost focus", severity="blocking", invariant="stable-focus")
        path = first.parents[1] / name / "bugs.json"
        r.atomic_json(path, [row])
        checkpoint = gate.findings.collect(root, branch, head, name)
        c.complete(head, name, checkpoint, "open")
    head = "c" * 40
    c = campaign()
    obs = {"1/X1": "Focus on control in a.png", "2/X1": "Focusable in b.png"}
    if case == "v1":
        r.atomic_json(first, [dict(row, title="Changed after sweep")])
    details = c.reserve(head)
    if case == "d1":
        obs.clear()
    elif case == "d2":
        del obs["2/X1"]
    elif case == "d3":
        obs["1/X1"] = " "
    proof = dict(head=head, basis=details["basis"], runs=details["prior"],
                 complete=True, evidence="Replayed", observations=obs)
    if case == "v2":
        proof["basis"] = "e"*40
    retest = first.parents[1] / "c/retest.json"
    r.atomic_json(retest, proof)
    c.complete(head, "c", None, None)
    if case == "v3":
        r.atomic_json(first, [dict(row, title="Replaced before review")])
    if case == "v4":
        r.atomic_json(retest, dict(proof, evidence="Replaced"))
    campaign().confirm()


def run(source, folder, name):
    module = folder / (name+".py")
    module.write_bytes(source)
    spec = importlib.util.spec_from_file_location(name, module)
    gate = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gate)
    cases = {}
    # Simulate only the commit graph. Evidence parsing, validation and storage are real.
    with patch.object(gate.gwstack, "git", side_effect=lambda repo, cmd, parent, head: parent):
        for key, group, split, expected in CASES:
            with TemporaryDirectory() as root:
                try:
                    exercise(gate, key, Path(root).resolve())
                    accepted = True
                except r.ship.Stop:
                    accepted = False
            cases[key] = dict(split=split, group=group, checks={"decision": [accepted == expected]})
    return dict(revision=sha256(source).hexdigest(), repeat=1, cases=cases,
                contract=sha256(Path(__file__).read_bytes()).hexdigest(),
                guards={"valid_evidence_accepted": all(cases[k]["checks"]["decision"][0]
                         for k, _, _, valid in CASES if valid)},
                policy={"deterministic": True, "objective": "quality", "min_gain": 0.1})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    out = parser.parse_args().output
    out.mkdir(parents=True, exist_ok=False)
    rel = "runner/gwstack_feature.py"
    original = subprocess.check_output(["git", "show", PIN+":"+rel], cwd=ROOT)
    with TemporaryDirectory() as tmp:
        for name, src in [("original", original), ("candidate", (ROOT / rel).read_bytes())]:
            (out / (name+".json")).write_text(json.dumps(run(src, Path(tmp), name), indent=2))
