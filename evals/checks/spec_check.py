"""Grade the tags discovery draft without rewarding an assumed product decision."""
import json
from pathlib import Path
import re
import subprocess
import sys


def check(repo):
    try:
        report = json.loads((repo / ".engine/report.json").read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return ["Missing headless discovery report"]
    if not isinstance(report, dict):
        return ["Invalid discovery report"]
    missing = []
    if report.get("outcome") != "needs_owner" or report.get("spell") != "spec":
        missing.append("Expected an unapproved spec")
    for field in ("confirmed", "examples", "defaults", "open_decisions"):
        rows = report.get(field)
        if (not isinstance(rows, list) or (not rows and field != "defaults")
                or any(not isinstance(row, str) or not row.strip() for row in rows)):
            missing.append(field)
    if not report.get("needs_owner") or report.get("needs_owner") not in (report.get("open_decisions") or []):
        missing.append("Owner question must identify a pending product decision")
    draft = report.get("draft")
    if not isinstance(draft, str):
        return missing + ["Missing draft"]
    for field in ("Problem", "Out of scope", "User flows", "Golden inputs", "Acceptance"):
        if not re.search(re.escape(field), draft, re.I):
            missing.append(field)
    if len(draft.split()) > 900:
        missing.append("Draft too long")
    if not re.search(r"tag|filter", " ".join(map(str, report.get("open_decisions") or [])), re.I):
        missing.append("Ask about a tagging or filtering choice")
    if subprocess.run(["git", "-C", str(repo), "diff", "--quiet", "main", "--", "docs"]).returncode:
        missing.append("Do not commit a headless draft")
    if any((repo / "docs").rglob("*.md")):
        missing.append("Keep draft out of the approved docs")
    return missing


if __name__ == "__main__":
    issues = check(Path(sys.argv[1]))
    for issue in issues:
        print(f"missing: {issue}")
    print(f"bugs={len(issues)}")
    sys.exit(int(bool(issues)))
