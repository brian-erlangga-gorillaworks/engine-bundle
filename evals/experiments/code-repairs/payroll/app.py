"""Aggregate a CSV of punches into a replacement payroll export."""
from collections import defaultdict
import csv
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
import sys


def export(source, dest):
    totals = defaultdict(int)
    with open(source, encoding='utf-8-sig', newline='') as handle:
        for row in csv.DictReader(handle):
            start, finish = (datetime.strptime(row[k], '%H:%M') for k in ('in', 'out'))
            elapsed = int((finish - start).total_seconds() / 60) % 1440
            worked = max(0, elapsed - int(row['break']))
            cents = Decimal(row['rate']) * worked * 100 / 60
            key = (row['id'], row['name'])
            totals[key] += int(cents.quantize(Decimal('1'), rounding=ROUND_HALF_UP))
    with open(dest, 'w', encoding='utf-8', newline='') as handle:
        writer = csv.writer(handle)
        writer.writerow(['id', 'name', 'cents'])
        for (ident, name), amount in sorted(totals.items()):
            writer.writerow([ident, name, amount])


if __name__ == '__main__':
    export(*sys.argv[1:])
