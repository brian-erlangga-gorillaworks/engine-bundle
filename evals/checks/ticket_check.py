"""Eval check for /ticket with Linear off: a valid .engine/plan.md that starts with a walking skeleton. Usage: ticket_check.py REPO ENGINE"""
import os
import subprocess
import sys

repo, engine = sys.argv[1], sys.argv[2]
bugs = []
plan = os.path.join(repo, ".engine", "plan.md")
if not os.path.exists(plan):
    print("no .engine/plan.md\nbugs=3")
    sys.exit(1)
text = open(plan, encoding="utf-8").read().lower()
if "milestone 0" not in text and "walking skeleton" not in text:
    bugs.append("no milestone 0 / walking skeleton")
if "tag" not in text:
    bugs.append("plan does not mention the feature (tags)")
check = subprocess.run([sys.executable, os.path.join(engine, "scripts", "gwstack.py"), "check", "--repo", repo],
                       capture_output=True, text=True)
if check.returncode != 0:
    bugs.append("gwstack check fails: " + check.stdout.strip().splitlines()[-1])
for b in bugs:
    print(b)
print(f"bugs={len(bugs)}")
sys.exit(1 if bugs else 0)
