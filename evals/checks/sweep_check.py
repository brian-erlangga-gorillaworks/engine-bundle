"""Eval check for /sweep with Linear off: how many of the planted bugs it filed. Usage: sweep_check.py REPO FIXTURE"""
import glob
import json
import os
import sys

repo, fixture = sys.argv[1], sys.argv[2]
planted = json.load(open(os.path.join(os.path.dirname(__file__), "answers.json")))[fixture]
filed = []
for path in glob.glob(os.path.join(repo, ".engine", "sweep", "*", "bugs.json")):
    try:
        filed += [json.dumps(b).lower() for b in json.load(open(path))]
    except ValueError:
        pass
for path in glob.glob(os.path.join(repo, ".engine", "sweep", "*", "bugs.md")):
    filed += [line.lower() for line in open(path) if line.strip()]
missed = [p for p in planted if not any(any(k in f for k in p["keywords"]) for f in filed)]
for p in missed:
    print(f"missed: {p['what']}")
print(f"filed {len(filed)} findings, found {len(planted) - len(missed)}/{len(planted)} planted bugs")
print(f"bugs={len(missed)}")
sys.exit(1 if missed else 0)
