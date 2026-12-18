"""Check the persisted day rollover, accessible routing and capped transfer fare."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile


def observe(repo):
    day = '2026-12-31'
    def service(route, a, b, start, end, accessible=True):
        return {'route': route, 'from': a, 'to': b, 'depart': start, 'arrive': end,
                'fare': 375, 'accessible': accessible, 'weekdays': [], 'extra': [day], 'skip': []}
    cancelled = service('Q', 'P', 'T', '23:45', '23:51')
    cancelled['skip'] = [day]
    lines = [service('N', 'P', 'R', '23:47', '00:03'), service('L', 'R', 'T', '24:10', '24:48'),
             service('K', 'P', 'T', '23:49', '00:18', False), cancelled]
    trip = dict(origin='P', destination='T', day=day, start='23:44', buffer=7, changes=1)
    request = dict(schedule=lines, rules=dict(window=7, rebate=125, ceiling=600),
                   trips=[dict(trip, accessible=True), dict(trip, accessible=False)])
    with tempfile.TemporaryDirectory() as tmp:
        results = json.loads(subprocess.check_output([sys.executable, '-B', 'app.py', tmp],
                             cwd=repo, input=json.dumps(request).encode(), timeout=12))
        return results, [json.loads(f.read_bytes()) for f in sorted(Path(tmp).glob('trip-*.json'))]


EXPECTED = ([[2, 600], [1, 375]], [
    dict(day='2026-12-31', cents=600, legs=[
        dict(route='N', origin='P', destination='R', depart='2026-12-31T23:47', arrive='2027-01-01T00:03'),
        dict(route='L', origin='R', destination='T', depart='2027-01-01T00:10', arrive='2027-01-01T00:48')]),
    dict(day='2026-12-31', cents=375, legs=[
        dict(route='K', origin='P', destination='T', depart='2026-12-31T23:49', arrive='2027-01-01T00:18')])])
