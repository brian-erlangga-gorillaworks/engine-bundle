"""One fresh Codex repair after the same verified failure on two distinct revisions."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import gwstack_ship as ship


def keys(phase, report, checkpoint, head):
    """Compare individual confirmed causes, falling back to an aggregate verdict."""
    def normalized(value):
        return " ".join(str(value).replace(head, "").casefold().split())

    if report.get("patterns"):
        items = {(p["kind"], p["ticket"].upper()) for p in report["patterns"]}
    elif checkpoint:
        items = {(f["severity"], normalized(f["title"])) for f in checkpoint["findings"].values()}
    else:
        golden = report.get("golden") or {}
        items = [(normalized(report.get("summary", "")), report.get("open_bugs"),
                  golden.get("pass"), golden.get("total"), report.get("e2e_passed"),
                  report.get("sweep_clean"), (report.get("pipeline_eval") or {}).get("passed"))]
    return {hashlib.sha256(json.dumps([phase, item]).encode()).hexdigest() for item in items}


class Repairs:
    """External journal, scoped to this checkout and the runner's last verified or built head."""

    def __init__(self, cfg, branch, head, save):
        self.path = Path(cfg["state_dir"]) / "repair-attempts.json"
        self.save = save
        self.data = dict(repo=str(Path(cfg["repo"]).resolve()), branch=branch, head=head)
        if self.path.is_file():
            stored = json.loads(self.path.read_text(encoding="utf-8"))
            if all(stored[k] == v for k, v in self.data.items()):
                self.data = stored
        self.data.setdefault("seen", {})
        self.data.setdefault("used", [])
        self.data.setdefault("due", [])
        if self.data.get("parked"):
            raise ship.Stop("Repair parked at this commit. Inspect the findings and commit a different fix before resuming.")

    @property
    def due(self):
        return bool(self.data["due"])

    def failure(self, phase, report, checkpoint, head):
        found = keys(phase, report, checkpoint, head)
        seen = self.data["seen"]
        repeated = {key for key in found if key in seen and seen[key] != head}
        self.data.update(head=head, due=sorted(repeated), phase=phase,
                         summary=str(report.get("summary", ""))[:1000],
                         run=checkpoint["run"] if checkpoint else "")
        for key in found:
            seen.setdefault(key, head)
        if repeated.intersection(self.data["used"]):
            self.data["parked"] = True
        self.save(self.path, self.data)
        if self.data.get("parked"):
            raise ship.Stop(f"The same {phase} finding survived the stronger repair. Parked for human review.")

    def consume(self):
        # A crash or unavailable model must not grant a second expensive attempt.
        self.data["used"].extend(self.data["due"])
        self.data.update(parked=True, due=[])
        self.save(self.path, self.data)

    def advanced(self, head):
        if self.data["seen"]:
            self.data.update(head=head, parked=False, due=[], summary="", run="")
            self.save(self.path, self.data)

    def clear(self):
        self.path.unlink(missing_ok=True)
