"""Read a plain-text timesheet and print what it says as JSON: worker, period_start, period_end, total_hours."""
import json
import re
import sys

text = open(sys.argv[1], encoding="utf-8").read()
worker = re.search(r"Employee:\s*(.+)", text)
period = re.search(r"Period:\s*(\S+)\s*(?:to|-)\s*(\S+)", text)
hours = [float(h) for h in re.findall(r"^\w{3}\s+\S+\s+([\d.]+)h", text, re.M)]
print(json.dumps({
    "worker": worker.group(1).strip() if worker else None,
    "period_start": period.group(1) if period else None,
    "period_end": period.group(2) if period else None,
    "daily_hours": hours,
    "total_hours": round(sum(hours), 2),
}))
