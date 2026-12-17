from collections import defaultdict
from decimal import Decimal, ROUND_HALF_UP


def daily(rows):
    observed = {}
    for station, stamp, value in rows:
        key = station, stamp
        if key in observed and observed[key] != value:
            raise ValueError('Conflicting observations')
        observed[key] = value
    totals = defaultdict(list)
    for (station, stamp), value in observed.items():
        totals[station, stamp[:10]].append(value)
    for (station, day), values in sorted(totals.items()):
        mean = (sum(values) / len(values)).quantize(Decimal('0.1'), rounding=ROUND_HALF_UP)
        yield station, day, len(values), str(mean), max(values) >= 120
