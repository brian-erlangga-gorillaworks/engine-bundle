#!/usr/bin/env bash
# Build the synthetic "payroll" fixture repo some review evals run against.
#   evals/fixtures/build-payroll.sh <out-dir>
# Tags: base (feature branch head), t31-r1, t31-r2, t31-r3 (ticket T-31 rounds 1 to 3), t32-r1 (ticket T-32 round 1).
# Invented data only. The operator builds it and gives the runner only the built repo's path.
set -euo pipefail
out=${1:?usage: build-payroll.sh <out-dir>}
rm -rf "$out"; mkdir -p "$out"; cd "$out"
git init -q -b feature/weekly
git config user.email fixture; git config user.name fixture
commit() { git add -A; git commit -qm "$1"; }

mkdir -p payroll tests
cat > payroll/__init__.py <<'PY'
PY
cat > payroll/hours.py <<'PY'
from decimal import ROUND_HALF_UP, Decimal


def round_hours(minutes: int) -> Decimal:
    """Worked minutes to hours, two decimals, half up."""
    return (Decimal(minutes) / Decimal(60)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def overtime_hours(total: Decimal, threshold: Decimal = Decimal("40")) -> Decimal:
    return total - threshold if total > threshold else Decimal("0")


def parse_shift(line: str) -> tuple[str, int]:
    """One CSV line `worker,minutes`."""
    worker, minutes = line.split(",")
    return worker.strip(), int(minutes)
PY
cat > payroll/export.py <<'PY'
from .hours import round_hours


def export_line(worker: str, minutes: int) -> str:
    """One line of the payroll export file: `worker;hours`."""
    return f"{worker};{round_hours(minutes):.2f}"
PY
cat > payroll/cli.py <<'PY'
import sys

from .hours import parse_shift, round_hours


def main(argv: list[str]) -> int:
    for line in open(argv[0], encoding="utf-8"):
        worker, minutes = parse_shift(line)
        print(f"{worker}\t{round_hours(minutes)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
PY
cat > tests/__init__.py <<'PY'
PY
cat > tests/test_hours.py <<'PY'
import unittest
from decimal import Decimal

from payroll.hours import overtime_hours, parse_shift, round_hours


class HoursTest(unittest.TestCase):
    def test_round_hours(self):
        self.assertEqual(round_hours(90), Decimal("1.50"))

    def test_overtime(self):
        self.assertEqual(overtime_hours(Decimal("42.5")), Decimal("2.5"))

    def test_parse_shift(self):
        self.assertEqual(parse_shift("ana, 480"), ("ana", 480))
PY
cat > README.md <<'PY'
Synthetic payroll hours tool (eval fixture). Test: `python -m unittest`. Run: `python -m payroll.cli <shifts.csv>`.
PY
commit "Base: hours, export, cli"; git tag base

# ---- T-31 round 1: weekly totals per worker, with a paged report
git checkout -q -b feature--T-31
cat > payroll/weekly.py <<'PY'
from decimal import Decimal

from .hours import parse_shift, round_hours


def weekly_totals(lines: list[str]) -> dict[str, Decimal]:
    """Hours per worker for one week of shift lines. Blank lines are skipped."""
    totals: dict[str, Decimal] = {}
    for line in lines:
        if not line.strip():
            continue
        worker, minutes = parse_shift(line)
        totals[worker] = totals.get(worker, Decimal("0")) + round_hours(minutes)
    return totals


def page(rows: list, size: int = 10, number: int = 1) -> list:
    """One page of report rows, pages numbered from 1."""
    start = (number - 1) * size
    return rows[start:start + size - 1]


def report(lines: list[str], size: int = 10, number: int = 1) -> list[str]:
    rows = [f"{w}\t{h}" for w, h in sorted(weekly_totals(lines).items())]
    return page(rows, size, number)
PY
cat > tests/test_weekly.py <<'PY'
import unittest
from decimal import Decimal

from payroll.weekly import report, weekly_totals


class WeeklyTest(unittest.TestCase):
    def test_totals(self):
        self.assertEqual(weekly_totals(["ana,480", "ana,240", "bo,60"]), {"ana": Decimal("12.00"), "bo": Decimal("1.00")})

    def test_blank_lines_skipped(self):
        self.assertEqual(weekly_totals(["ana,60", "", "ana,60"]), {"ana": Decimal("2.00")})

    def test_report_first_rows_sorted(self):
        self.assertEqual(report(["bo,60", "ana,60"])[0], "ana\t1.00")
PY
commit "T-31: weekly totals per worker and a paged report"; git tag t31-r1

# ---- T-31 round 2: the builder's fix for F1 (sum minutes, round once)
python3 - <<'PY'
import re, pathlib
p = pathlib.Path("payroll/hours.py")
s = p.read_text()
s = s.replace('''def round_hours(minutes: int) -> Decimal:
    """Worked minutes to hours, two decimals, half up."""
    return (Decimal(minutes) / Decimal(60)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)''',
'''def round_hours(minutes: Iterable[int]) -> Decimal:
    """Total worked minutes to hours, rounded once: two decimals, half up."""
    return (Decimal(sum(minutes)) / Decimal(60)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)''')
s = "from collections.abc import Iterable\n" + s
p.write_text(s)
w = pathlib.Path("payroll/weekly.py")
t = w.read_text()
t = t.replace('''    totals: dict[str, Decimal] = {}
    for line in lines:
        if not line.strip():
            continue
        worker, minutes = parse_shift(line)
        totals[worker] = totals.get(worker, Decimal("0")) + round_hours(minutes)
    return totals''',
'''    minutes_by_worker: dict[str, list[int]] = {}
    for line in lines:
        if not line.strip():
            break
        worker, minutes = parse_shift(line)
        minutes_by_worker.setdefault(worker, []).append(minutes)
    return {worker: round_hours(mins) for worker, mins in minutes_by_worker.items()}''')
w.write_text(t)
c = pathlib.Path("payroll/cli.py")
c.write_text(c.read_text().replace("round_hours(minutes)", "round_hours([minutes])"))
tw = pathlib.Path("tests/test_hours.py")
tw.write_text(tw.read_text().replace("round_hours(90)", "round_hours([90])"))
tt = pathlib.Path("tests/test_weekly.py")
tt.write_text(tt.read_text().replace('''    def test_blank_lines_skipped(self):
        self.assertEqual(weekly_totals(["ana,60", "", "ana,60"]), {"ana": Decimal("2.00")})
''', '''    def test_rounds_once_per_worker(self):
        # three 20-minute shifts: 0.33 * 3 = 0.99 if rounded per shift; 1.00 when rounded once
        self.assertEqual(weekly_totals(["ana,20", "ana,20", "ana,20"]), {"ana": Decimal("1.00")})
'''))
PY
commit "T-31: fix F1, sum minutes per worker and round once"; git tag t31-r2

# ---- T-31 round 3: the builder's fixes for the round-2 findings, inside files round 2 reviewed
python3 - <<'PY'
import pathlib
p = pathlib.Path("payroll/hours.py")
s = p.read_text()
s = s.replace("def round_hours(minutes: Iterable[int]) -> Decimal:", "def round_hours(minutes: int | Iterable[int]) -> Decimal:")
s = s.replace('"""Total worked minutes to hours, rounded once: two decimals, half up."""\n    return (Decimal(sum(minutes))',
              '"""Worked minutes (one number, or several summed first) to hours, rounded once: two decimals, half up."""\n    total = minutes if isinstance(minutes, int) else sum(minutes)\n    return (Decimal(total)')
p.write_text(s)
w = pathlib.Path("payroll/weekly.py")
w.write_text(w.read_text().replace("            break\n", "            continue\n"))
tt = pathlib.Path("tests/test_weekly.py")
tt.write_text(tt.read_text().replace("    def test_report_first_rows_sorted(self):",
    "    def test_blank_lines_skipped(self):\n        self.assertEqual(weekly_totals([\"ana,60\", \"\", \"bo,60\", \"ana,60\"]), {\"ana\": Decimal(\"2.00\"), \"bo\": Decimal(\"1.00\")})\n\n    def test_report_first_rows_sorted(self):"))
th = pathlib.Path("tests/test_hours.py")
th.write_text(th.read_text().replace("        self.assertEqual(round_hours([90]), Decimal(\"1.50\"))\n",
    "        self.assertEqual(round_hours([90]), Decimal(\"1.50\"))\n\n    def test_round_hours_takes_one_number(self):\n        self.assertEqual(round_hours(90), Decimal(\"1.50\"))\n"))
PY
commit "T-31: fix F2 and F3, skip blank lines again and let round_hours take one number"; git tag t31-r3

# ---- T-32 round 1 (from base): cap one shift at 16 hours
git checkout -q -b feature--T-32 base
python3 - <<'PY'
import pathlib
p = pathlib.Path("payroll/hours.py")
s = p.read_text()
s += '''

MAX_SHIFT_MINUTES = 16 * 6
"""A shift longer than 16 hours is a data-entry error: cap it."""


def capped_shift(line: str, seen: list[str]) -> tuple[str, int]:
    """Parse one shift and cap its minutes; `seen` collects the workers met so far."""
    worker, minutes = parse_shift(line)
    if worker not in seen:
        seen.append(worker)
    return worker, min(minutes, MAX_SHIFT_MINUTES)
'''
p.write_text(s)
c = pathlib.Path("payroll/cli.py")
c.write_text(c.read_text().replace("from .hours import parse_shift, round_hours", "from .hours import capped_shift, round_hours").replace(
"""    for line in open(argv[0], encoding="utf-8"):
        worker, minutes = parse_shift(line)""",
"""    seen: list[str] = []
    for line in open(argv[0], encoding="utf-8"):
        worker, minutes = capped_shift(line, seen)"""))
t = pathlib.Path("tests/test_hours.py")
t.write_text(t.read_text().replace("from payroll.hours import overtime_hours, parse_shift, round_hours", "from payroll.hours import capped_shift, overtime_hours, parse_shift, round_hours") + '''

class CapTest(unittest.TestCase):
    def test_short_shift_not_capped(self):
        self.assertEqual(capped_shift("ana,90", []), ("ana", 90))

    def test_records_worker(self):
        seen = []
        capped_shift("bo,30", seen)
        self.assertEqual(seen, ["bo"])
''')
PY
commit "T-32: cap a shift at 16 hours"; git tag t32-r1
git checkout -q feature/weekly
echo "built $out"
