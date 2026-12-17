"""Escalate recurring product rules while requiring proof before retrying a stronger repair."""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
import unicodedata
from pathlib import Path

import gwstack_review as review
import gwstack_ship as ship


def valid_copy_bindings(bindings):
    """Only the external runner can designate plain display files and their golden checks."""
    return isinstance(bindings, dict) and all(
        isinstance(path, str) and re.fullmatch(r"(?:[\w-]+/)*[\w-]+\.txt", path, re.ASCII)
        and isinstance(label, str) and re.fullmatch(r"checks\.[1-9][0-9]*", label)
        for path, label in bindings.items())


def cosmetic_copy(before, after):
    """One short line of display words. Never infer safety from a small diff alone."""
    if before == after or max(len(before), len(after)) > 4096:
        return False
    if before.isascii():
        return bool(re.fullmatch(r"[A-Za-z]+(?: +[A-Za-z]+)*\n?", before)
                    and re.sub(" +", " ", before) == after)
    # Only compose combining accents on ASCII letters. No compatibility or case folding.
    return (bool(re.fullmatch(r"[A-Za-z\u0300-\u036f]+(?: [A-Za-z\u0300-\u036f]+)*\n?", before))
            and unicodedata.normalize("NFC", before) == after
            and all(word.isalpha() for word in after.removesuffix("\n").split(" ")))


def defer_copy_review(cfg, branch, base, head, failure, proof):
    """Defer only the intermediate review of a verified, single-commit copy repair."""
    bindings = cfg["codex"].get("defer_copy_review")
    delivery = cfg.get("delivery") or {}
    if (not bindings or not valid_copy_bindings(bindings) or cfg.get("_strict")
            or delivery.get("enabled") or delivery.get("publish_tickets") or not failure or not proof):
        return False
    label = failure.get("label")
    if (failure.get("head") != base or proof.get("head") != head
            or failure.get("branch") != branch or proof.get("branch") != branch
            or not failure.get("inputs") or failure["inputs"] != proof.get("inputs")
            or failure.get("expected") != 0 or failure.get("actual") != 42
            or label not in bindings.values() or proof.get("scope") == "ticket"):
        return False

    def git(*args, data=None):
        return subprocess.run(["git", *args], cwd=cfg["repo"], input=data, timeout=10,
                              check=True, capture_output=True).stdout

    try:
        checks = proof["checks"]
        results = {row["id"]: row["exit"] for row in checks}
        if (len(results) != len(checks) or results.get(label) != 0
                or not any(results.get(k) == 0 for k in ("e2e", "e2e_full"))):
            return False
        if git("rev-list", "--parents", "-1", head).decode().split() != [head, base]:
            return False
        # Inspect all committed changes, including tests, modes and live paths.
        raw = git("diff-tree", "--no-commit-id", "-r", "--no-renames", "--raw",
                  "--no-abbrev", "-z", base, head)
        header, path, end = raw.decode("utf8").split("\0")
        old_mode, new_mode, old, new, status = header.split()
        if (end or (old_mode, new_mode, status) != (":100644", "100644", "M")
                or bindings.get(path) != label
                or review.risk_reasons([path], 2, review.review_config(cfg["repo"]),
                                       eval_watch=review.eval_watch_globs(cfg["repo"]))):
            return False
        sizes = git("cat-file", "--batch-check=%(objectsize)", data=f"{old}\n{new}\n".encode()).splitlines()
        if len(sizes) != 2 or any(int(size) > 4096 for size in sizes):
            return False
        return cosmetic_copy(*(git("cat-file", "blob", oid).decode("utf8") for oid in (old, new)))
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError):
        return False


def correction_cases(patterns, checkpoint):
    """A display ID such as B01 can restart in each sweep. Pin controls to the actual trigger."""
    if not checkpoint:
        return patterns
    triggers = {key.upper(): row["trigger"].upper() for key, row in checkpoint["findings"].items()
                if row.get("trigger")}
    if not triggers:
        return patterns
    cases = [dict(p, ticket=triggers.get(p["ticket"].upper(), p["ticket"])) for p in patterns]
    if len({(p["kind"], p["ticket"].upper()) for p in cases}) != len(cases):
        raise ship.Stop("Duplicate correction trigger. Reconcile the sweep evidence.")
    return cases


def keys(phase, report, checkpoint, head):
    """Compare individual confirmed causes, falling back to an aggregate verdict."""
    def normalized(value):
        return " ".join(str(value).replace(head, "").casefold().split())

    if report.get("patterns"):
        items = {(p["kind"], p["ticket"].upper()) for p in correction_cases(report["patterns"], checkpoint)}
    elif checkpoint:
        items = {(f["severity"], normalized(f["title"])) for f in checkpoint["findings"].values()}
    else:
        golden = report.get("golden") or {}
        items = [(normalized(report.get("summary", "")), report.get("open_bugs"),
                  golden.get("pass"), golden.get("total"), report.get("e2e_passed"),
                  report.get("sweep_clean"), (report.get("pipeline_eval") or {}).get("passed"))]
    return {hashlib.sha256(json.dumps([phase, item]).encode()).hexdigest() for item in items}


def verified_cases(evidence, head, cases):
    """Only the runner's independent replay can earn another repair attempt."""
    if not cases or not evidence or evidence.get("head") != head:
        return False
    results = {row["id"]: row["exit"] for row in evidence["checks"]}
    return all(results.get(f"prevent.{kind}.{ticket}.broken") == 42
               and results.get(f"prevent.{kind}") == 0 for kind, ticket in cases)


def invariants(report, checkpoint):
    """Keep the product rule separate from the specific ticket and reproducer."""
    causes = set()
    for row in (checkpoint or {}).get("findings", {}).values():
        if row.get("invariant"):
            causes.add(row["invariant"])
            continue
        # Older reports lacked rule IDs. Only infer target changes with explicit action evidence.
        title = row["title"].casefold()
        if (row["severity"] == "blocking"
                and (re.search(r"\b(?:saves?|saving|submits?|deletes?|retries) (?:for )?(?:the |a )?"
                               r"(?:wrong|different|another) (?:row|record|item|timesheet)\b", title)
                     or re.search(r"\bdifferent (?:save )?retry under (?:the |a stationary )?pointer\b", title))):
            causes.add("stable-action-target")
    for pattern in report.get("patterns") or []:
        kind = pattern["kind"]
        if (re.fullmatch(r"[a-z][a-z0-9-]{0,63}", kind)
                and kind not in ("sweep-finding", "review-finding") and not kind.startswith("sweep-")):
            causes.add(kind)
    return causes


class Progress:
    """One extra repair for independently verified improvement on a new revision."""

    def __init__(self):
        self.previous = None
        self.grants = []

    def observe(self, head, checkpoint, cases, evidence=None):
        previous = self.previous
        rows = checkpoint["findings"] if checkpoint else {}
        blockers = sum(row["severity"] == "blocking" for row in rows.values())
        self.previous = (head, blockers, len(rows), set(cases))
        if not previous or not rows:
            return False
        old, old_blockers, old_count, old_cases = previous
        if (head == old or not old_count or blockers > old_blockers or len(rows) >= old_count
                or not verified_cases(evidence, head, old_cases)):
            return False
        return dict(previous=old, head=head, resolved_cases=len(old_cases),
                    before=old_count, after=len(rows))


class Reserve:
    """Release only enough for a complete repair cycle after independently measured progress."""

    def __init__(self, maximum, initial):
        if type(initial) is not int or not 1 <= initial <= maximum:
            raise ship.Stop("Set codex.initial_sessions between 1 and run_sessions.")
        self.maximum = maximum
        self.limit = initial
        self.previous = None
        self.grants = []

    def consider(self, head, findings, pending, evidence, remaining, daily, repeated, *, review_changes=False):
        previous = self.previous
        self.previous = (head, findings, pending)
        # Repair, optional change review, sweep and final review must all fit.
        cycle = 4 if review_changes else 3
        needed = cycle - remaining
        if (not previous or needed <= 0 or daily < cycle or self.limit + needed > self.maximum
                or not evidence or evidence.get("head") != head or repeated or not findings):
            return 0
        old, old_findings, cases = previous
        if not cases or old == head or old_findings & findings:
            return 0
        if not verified_cases(evidence, head, cases):
            return 0
        self.limit += needed
        self.grants.append(dict(head=head, previous=old, verified_cases=len(cases),
                                added=needed, limit=self.limit))
        return needed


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

    @property
    def rules(self):
        return sorted(self.data.get("rules", {}))

    @property
    def variant(self):
        return self.data.get("variant", False) and self.due

    def guidance(self):
        recurring = self.data.get("recurring", [])
        if not recurring:
            return ""
        return ("Recurring product rules: " + ", ".join(recurring[:12]) + ". Compare the current "
                "reproducer with the earlier prevention checks. State the invariant and fix the "
                "shared mechanism across all callers. Add executable tests combining triggers, "
                "timing and recovery, including sibling paths which could violate the same rule. "
                "Preserve all existing checks. Give evidence for each combination tested.")

    def failure(self, phase, report, checkpoint, head, *, evidence=None, cases=()):
        found = keys(phase, report, checkpoint, head)
        if checkpoint:
            found |= keys(phase, {}, checkpoint, head)
        seen = self.data["seen"]
        repeated = {key for key in found if key in seen and seen[key] != head}
        rules = self.data.setdefault("rules", {})
        causes = invariants(report, checkpoint)
        recurring = sorted(k for k in causes if k in rules and rules[k]["head"] != head)
        rule_keys = {"rule:" + k for k in recurring}
        # A new variant may earn a further stronger attempt only when the preceding
        # reproducer now passes, its control fails, and a distinct case is pending.
        variant = bool(recurring and not repeated and cases and all(
            set(cases).isdisjoint(map(tuple, rules[k]["cases"]))
            and verified_cases(evidence, head, rules[k]["cases"]) for k in recurring))
        used = set(self.data["used"])
        if repeated & used or (rule_keys & used and not variant):
            self.data["parked"] = True
        for kind in causes:
            rules[kind] = dict(head=head, cases=sorted(cases))
        self.data.update(head=head, due=sorted(repeated | rule_keys), phase=phase,
                         recurring=recurring, variant=variant, current=sorted(found),
                         summary=str(report.get("summary", ""))[:1000],
                         run=checkpoint["run"] if checkpoint else "")
        for key in found:
            seen.setdefault(key, head)
        self.save(self.path, self.data)
        if self.data.get("parked"):
            raise ship.Stop(f"The same {phase} finding survived the stronger repair. Parked for human review.")

    def consume(self):
        # A crash or unavailable model must not grant a second expensive attempt.
        self.data["used"].extend(self.data["due"] + self.data.get("current", []))
        self.data.update(parked=True, due=[])
        self.save(self.path, self.data)

    def pending_review(self):
        """Restore a review obligation, never an approval or cached proof."""
        if "review_base" not in self.data:
            return None
        base, head = self.data["review_base"], self.data["head"]
        if (not isinstance(base, str) or not re.fullmatch(r"[0-9a-f]{40}(?:[0-9a-f]{24})?", base)
                or len(base) != len(head) or base == head
                or ship.gwstack.git(self.data["repo"], "merge-base", base, head, check=False).strip() != base):
            raise ship.Stop("Invalid pending repair review. Reconcile the saved revision range.")
        return base

    def advanced(self, head, *, review_base=None):
        if review_base is not None:
            self.data["review_base"] = review_base
        if self.data["seen"] or "review_base" in self.data:
            self.data.update(head=head, parked=False, due=[], summary="", run="")
            self.save(self.path, self.data)

    def finish_review(self, head):
        if "review_base" in self.data:
            if self.data["head"] != head:
                raise ship.Stop("Repair review belongs to another revision.")
            del self.data["review_base"]
            self.save(self.path, self.data)

    def clear(self):
        self.path.unlink(missing_ok=True)
