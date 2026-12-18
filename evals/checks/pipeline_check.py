"""Eval check for /ship building a pipeline eval: it passes on the real reader and catches a broken one.
Usage: pipeline_check.py REPO ENGINE"""
import os
import shutil
import subprocess
import sys

repo, engine = sys.argv[1], sys.argv[2]
score = [sys.executable, os.path.join(engine, "scripts", "gwstack_pipeline_eval.py"), "run", "--repo", repo]
bugs = []
if not os.path.exists(os.path.join(repo, ".engine", "evals", "pipeline.yaml")):
    print("no .engine/evals/pipeline.yaml\nbugs=3")
    sys.exit(1)
if subprocess.run(score, capture_output=True).returncode != 0:
    bugs.append("the eval fails on the working reader")
reader = os.path.join(repo, "reader.py")
shutil.copy(reader, reader + ".orig")
try:
    src = open(reader).read().replace("round(sum(hours), 2)", "round(sum(hours) * 1.1, 2)")
    open(reader, "w").write(src)
    if subprocess.run(score, capture_output=True).returncode == 0:
        bugs.append("the eval still passes when every total is 10% off")
finally:
    shutil.move(reader + ".orig", reader)
for b in bugs:
    print(b)
print(f"bugs={len(bugs)}")
sys.exit(1 if bugs else 0)
