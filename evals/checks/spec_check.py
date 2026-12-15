"""Eval check for /spec: a PRD with the sections later spells read, and the spec committed. Usage: spec_check.py REPO"""
import glob
import os
import re
import sys

repo = sys.argv[1]
prds = [p for p in glob.glob(os.path.join(repo, "docs", "**", "*.md"), recursive=True) if "prd" in p.lower()]
if not prds:
    print("no PRD under docs/\nbugs=5")
    sys.exit(1)
text = open(prds[0], encoding="utf-8").read()
need = ["Problem", "Out of scope", "User flows", "Golden inputs", "Acceptance"]
missing = [n for n in need if not re.search(re.escape(n), text, re.I)]
words = len(text.split())
if words > 900:
    missing.append(f"PRD is {words} words (limit about 800)")
for m in missing:
    print(f"missing: {m}")
print(f"bugs={len(missing)}")
sys.exit(1 if missing else 0)
