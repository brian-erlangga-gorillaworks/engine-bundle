"""Small, deterministic decisions between /ship work sessions. No SDK, waits or network."""
from __future__ import annotations

import fnmatch
import os
from pathlib import Path
from typing import Any

import gwstack
import gwstack_queue


class Stop(Exception):
    """Work must stop before the next dispatch."""


class OwnershipWait(Stop):
    """No independent work remains until a live experiment updates its reservation."""


class DirtyCheckout(Stop):
    """The expected revision is present, but the product tree has edits."""


def blocker_message(report: dict) -> str:
    """Show the owner's question and builder explanation ahead of host diagnostics."""
    parts = [str(report.get(k) or "").strip()[:500] for k in ("needs_owner", "summary", "checkout_warning")]
    return " ".join(dict.fromkeys(filter(None, parts))) or "Needs owner."


def feature(cfg: dict, expected: str = "") -> tuple[str, str]:
    repo = cfg["repo"]
    branch = gwstack.git(repo, "branch", "--show-current").strip()
    head = gwstack.git(repo, "rev-parse", "HEAD").strip()
    project = gwstack.load_config(repo).get("branch") or {}
    if project.get("base") and project["base"] != cfg["base_branch"]:
        raise Stop("Runner base_branch differs from the project base. Align them before review.")
    protected = [*cfg["protected_branches"], cfg["base_branch"], project.get("base") or "main"]
    if not branch or any(fnmatch.fnmatchcase(branch, p) for p in protected):
        raise Stop("Check out the feature branch before shipping.")
    # Only the PR verifier supplies a transient tuple after checking the live PR.
    topic = cfg.get("_pr_pin")
    if isinstance(topic, tuple) and topic == (project.get("feature"), branch, head) and expected in ("", branch):
        return branch, head
    if any(name and name != branch for name in (expected, project.get("feature"))):
        raise Stop("Checkout differs from the feature branch. Check the run before resuming.")
    return branch, head


LIVE = (".engine/report.json", ".engine/status.json", ".engine/queue.json", ".engine/sweep/",
        ".engine/evals/runs/", ".engine/review/outcomes.jsonl")
PRODUCT = (".", *(f":(exclude){path}" for path in LIVE))


def pin(cfg: dict, branch: str, head: str) -> None:
    if feature(cfg, branch)[1] != head:
        raise Stop("HEAD moved. Run /ship again on the new revision.")
    # The dashboard and headless reports are live files. Product changes must be committed.
    dirty = gwstack.git(cfg["repo"], "status", "--porcelain", "--untracked-files=normal", "--", *PRODUCT)
    if dirty.strip():
        raise DirtyCheckout("Uncommitted changes outside the live run files. Commit or resolve them before QA.")


def work_left(cfg: dict) -> str:
    """Check the local plan or the latest normalized Linear snapshot. No remote polling."""
    repo = cfg["repo"]
    linear = (gwstack.load_config(repo).get("linear") or {}).get("project")
    remote = cfg.get("provider") != "codex" and bool(linear and os.environ.get(cfg["linear"]["api_key_env"]))
    result = gwstack_queue.decide(repo, ".engine/queue.json" if remote else None, local_plan=not remote,
                                  ticket_checks=cfg.get("codex", {}).get("ticket_checks"),
                                  rolling=cfg.get("codex", {}).get("rolling_queue") is True)
    if (result.get("experiment_running") and not result.get("unmapped") and not result["dispatch"] and not result["active"]
            and not result["parked"]):
        raise OwnershipWait(result["reason"])
    if result["action"] == "done" and not result["parked"]:
        return ""
    if result["action"] == "dispatch":
        return "Next batch: " + ", ".join(x["department"] + "/" + x["id"] for x in result["dispatch"])[:400]
    raise Stop(result.get("reason") or "Resolve parked or active tickets before QA.")


def blank(value):
    """Zero and False are valid expected outcomes."""
    if isinstance(value, (dict, list)):
        return not value or any(blank(v) for v in (value.values() if isinstance(value, dict) else value))
    return value is None or isinstance(value, str) and not value.strip()


def contract_size(repo: str) -> int:
    """Count verifiable cases. Explicit but blank expectations cannot demonstrate success."""
    eng = Path(repo) / ".engine"
    if os.path.lexists(eng / "portable.json"):
        raise Stop("Ticket-only checkout. Full acceptance must run on the original project.")
    if gwstack.check_golden(repo):
        raise Stop("The done contract is missing or invalid. Check .engine/golden/golden.yaml.")
    contract = gwstack.read_yaml(eng / "golden" / "golden.yaml")
    for entry in contract.get("files") or []:
        if blank(entry.get("expect")):
            raise Stop("Confirm the blank golden expectations before accepting a sweep.")
    return len(contract.get("files") or []) + len(contract.get("checks") or [])


def sweep_problem(repo: str, report: dict) -> str:
    """Tie the reported counts to the actual project contract. Missing evidence cannot pass."""
    total = contract_size(repo)
    golden = report.get("golden")
    bugs = report.get("open_bugs")
    if not isinstance(golden, dict) or type(bugs) is not int or bugs < 0:
        raise Stop("Sweep needs explicit golden counts and an open bug count.")
    if (type(golden.get("total")) is not int or golden["total"] != total
            or type(golden.get("pass")) is not int or not 0 <= golden["pass"] <= total):
        raise Stop("Sweep counts do not match the done contract.")
    pipeline = report.get("pipeline_eval")
    if (Path(repo) / ".engine" / "evals" / "pipeline.yaml").exists() or "pipeline_eval" in report:
        if not isinstance(pipeline, dict) or type(pipeline.get("passed")) is not bool:
            raise Stop("Missing pipeline eval result.")
        if not pipeline["passed"]:
            return "Fix the failed pipeline eval."
    if type(report.get("e2e_passed")) is not bool or type(report.get("sweep_clean")) is not bool:
        raise Stop("Missing e2e or full sweep result.")
    if bugs or golden["pass"] != total or not report["e2e_passed"] or not report["sweep_clean"]:
        return "Fix all sweep and polish findings, failed golden checks and e2e failures."
    return ""


def result(step: dict, phase: str, branch: str, head: str) -> dict[str, Any]:
    """Only the current phase may attest its result at the pinned commit."""
    report = step.get("report")
    if isinstance(report, dict) and (report.get("needs_owner") or report.get("outcome") in ("blocked", "needs_owner")):
        if phase == "ship" and report.get("checkout_issue") == "uncommitted":
            raise DirtyCheckout(blocker_message(report))
        raise Stop(str(report.get("needs_owner") or report.get("summary") or "Needs owner.")[:500])
    if phase == "ship" and step.get("subtype") == "error_max_turns":
        return {"outcome": "progress"}
    if not step.get("ok") or step.get("subtype") != "success" or not isinstance(report, dict):
        detail = str(step.get("summary", ""))[:500] if phase == "review" else ""
        raise Stop(f"{phase} failed ({step.get('subtype', 'missing result')}). {detail}".strip())
    if phase != "review" and report.get("outcome") == "progress":
        return report
    if (step.get("spell") != phase or report.get("head") != head or report.get("branch") != branch
            or (phase != "review" and (report.get("spell") != phase or report.get("outcome") != "done"))):
        raise Stop(f"Missing or stale {phase} report. Expected {branch} at {head}.")
    return report
