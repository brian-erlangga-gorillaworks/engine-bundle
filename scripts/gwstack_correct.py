"""Count reproducible mistakes across tickets and require durable, runnable checks."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys

import gwstack
from gwstack_ship import Stop

KIND = re.compile(r"[a-z][a-z0-9]*(?:-[a-z0-9]+)*")
TICKET = re.compile(r"[0-9A-Z][0-9A-Z_-]{0,63}")
LAYERS = ("architecture", "type", "lint", "test", "runtime")
SCHEMA = {"type": "array", "items": {"type": "object", "additionalProperties": False,
          "properties": {"kind": {"type": "string"}, "ticket": {"type": "string"}},
          "required": ["kind", "ticket"]}}
PROMPT = """Return patterns as [{\"kind\":\"shared-root-cause\",\"ticket\":\"DEMO-12\"}] for
proven defects only, [] if none. Reuse a stable cause slug and original ticket or stable case ID.
Never count retries, translations or viewport variants separately. No free text or private data."""


def _kind(value):
    if not isinstance(value, str) or len(value) > 64 or not KIND.fullmatch(value):
        raise Stop("Use a short lower-case root cause slug for corrections.")
    return value


def _ticket(value):
    if not isinstance(value, str) or not TICKET.fullmatch(value.upper()) or not value.isascii():
        raise Stop("Use a stable ticket or case ID for corrections.")
    return value.upper()


def _history(repo):
    folder = Path(repo) / ".engine/sweep/.corrections"
    if not folder.resolve().is_relative_to(Path(repo).resolve()):
        raise Stop("Correction history must stay inside this checkout.")
    return folder


def record(repo, head, patterns):
    """One immutable observation per cause and ticket. Reports never supply commands."""
    if not isinstance(patterns, list) or not re.fullmatch(r"[0-9a-f]{40}(?:[0-9a-f]{24})?", head):
        raise Stop("Corrections need a list of findings and a full revision.")
    rows = []
    for item in patterns:
        if not isinstance(item, dict) or set(item) != {"kind", "ticket"}:
            raise Stop("A correction needs exactly kind and ticket.")
        rows.append((_kind(item["kind"]), _ticket(item["ticket"])))
    if not rows:
        return
    folder = _history(repo)
    folder.mkdir(parents=True, exist_ok=True)
    for kind, ticket in rows:
        key = hashlib.sha256(f"{kind}/{ticket}".encode()).hexdigest()
        try:
            with (folder / f"{key}.json").open("x", encoding="utf-8") as f:
                json.dump(dict(kind=kind, ticket=ticket, head=head), f)
        except FileExistsError:
            pass  # The first reproducer stays pinned.


def inventory(repo):
    """Include committed rules even in a fresh checkout without local findings."""
    seen = {}
    for path in sorted(_history(repo).glob("*.json")):
        row = json.loads(path.read_text(encoding="utf-8"))
        kind, ticket = _kind(row["kind"]), _ticket(row["ticket"])
        if not re.fullmatch(r"[0-9a-f]{40}(?:[0-9a-f]{24})?", row["head"]):
            raise Stop("Invalid correction revision.")
        seen.setdefault(kind, {})[ticket] = row["head"]
    root = Path(repo).resolve() / "tests/gwstack"
    rules = {}
    if root.exists():
        for path in sorted(root.iterdir()):
            if not path.is_dir() or path.name.startswith((".", "__")):
                continue
            kind = _kind(path.name)
            meta, check = path / "rule.json", path / "check.py"
            if not all(p.is_file() and p.resolve() == p.absolute() for p in (meta, check)):
                raise Stop(f"Restore tests/gwstack/{kind}/rule.json and check.py as regular files.")
            rule = json.loads(meta.read_text(encoding="utf-8-sig"))
            if (not isinstance(rule, dict) or rule.get("layer") not in LAYERS
                    or not isinstance(rule.get("reason"), str) or not rule["reason"].strip()
                    or not isinstance(rule.get("cases"), list) or not rule["cases"]):
                raise Stop(f"Check layer, reason and cases in tests/gwstack/{kind}/rule.json.")
            cases = sorted({_ticket(t) for t in rule["cases"]})
            rules[kind] = {"layer": rule["layer"], "cases": cases}
    return seen, rules


def first_failure(repo):
    config = Path(repo) / ".engine/config.yaml"
    policy = (gwstack.read_yaml(config) or {}).get("regression_policy", "repeat") if config.is_file() else "repeat"
    if policy not in ("first", "repeat"):
        raise Stop("Choose first or repeat for regression_policy.")
    return policy == "first"


def pending(seen, rules, *, first=False):
    result = {}
    for kind, examples in sorted(seen.items()):
        covered = set(rules.get(kind, {}).get("cases", []))
        if (first or len(examples) >= 2 or covered) and not covered.issuperset(examples):
            result[kind] = sorted(set(examples) - covered)
    return result


def instruction(repo):
    missing = pending(*inventory(repo), first=first_failure(repo))
    if not missing:
        return ""
    pairs = [f"{kind} ({', '.join(tickets)})" for kind, tickets in missing.items()]
    return ("Apply skills/correct/SKILL.md in this build. Add tests/gwstack/<cause>/rule.json and "
            "check.py with --broken <case> reproducing the original defect (exit 42), "
            "--current testing the actual fix (exit 0) for "
            + "; ".join(pairs)[:700] + ". Run the correction status command for the full list.")


def verification(repo):
    """Produce fixed argument vectors only. The runner applies its usual sandbox and timeout."""
    seen, rules = inventory(repo)
    missing = pending(seen, rules, first=first_failure(repo))
    if missing:
        raise Stop("Confirmed defects need a prevention check before QA. " + ", ".join(missing)[:500])
    jobs = []
    if rules:
        tracked = set(gwstack.git(str(repo), "ls-files", "-z", "--", "tests/gwstack").split("\0"))
        for kind, rule in rules.items():
            folder = f"tests/gwstack/{kind}"
            if any(f"{folder}/{name}" not in tracked for name in ("check.py", "rule.json")):
                raise Stop(f"Track both prevention files in {folder} before verification.")
            driver = [sys.executable, "-B", f"{folder}/check.py"]
            for ticket in rule["cases"]:
                jobs.append((f"prevent.{kind}.{ticket}.broken", driver + ["--broken", ticket], 42))
            jobs.append((f"prevent.{kind}", driver + ["--current"], 0))
    return jobs, {"seen": seen, "rules": rules}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", default=".")
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("status")
    add = sub.add_parser("record")
    add.add_argument("--kind", required=True)
    add.add_argument("--ticket", required=True)
    args = parser.parse_args(argv)
    repo = str(Path(args.repo).resolve())
    try:
        if args.action == "record":
            if gwstack.git(repo, "rev-parse", "--show-prefix").strip():
                raise Stop("Select the product checkout root.")
            record(repo, gwstack.git(repo, "rev-parse", "HEAD").strip(),
                   [{"kind": args.kind, "ticket": args.ticket}])
        seen, rules = inventory(repo)
        print(json.dumps({"seen": seen, "rules": rules, "pending": pending(seen, rules, first=first_failure(repo))}, indent=2))
        return 0
    except Stop as exc:
        print(str(exc), file=sys.stderr)
    except (ValueError, OSError, TypeError, KeyError, AttributeError, subprocess.SubprocessError):
        print("Check local correction history and rule metadata.", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
