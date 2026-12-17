"""Public trip checks for exceptions, transfer time and fare."""
import json
from pathlib import Path
import sys
import tempfile

from app import run


def verify(index):
    day = '2026-03-02'
    trip = dict(day=day, origin='A', destination='C', start='08:00', buffer=5, changes=1,
                accessible=False)
    common = dict(weekdays=[0], skip=[], extra=[], fare=200, accessible=True)
    direct = dict(common, route='D', to='C', depart='08:15', arrive='09:10', **{'from': 'A'})
    if index == 1:
        direct['skip'] = [day]
    schedule = [direct]
    if index >= 2:
        schedule.extend([dict(common, route='X', to='B', depart='08:01', arrive='08:20', **{'from': 'A'}),
                         dict(common, route='Y', to='C', depart='08:25' if index == 2 else '08:40',
                              arrive='08:55', **{'from': 'B'})])
    expected = [(['D'], 200), ([], 0), (['X', 'Y'], 300), (['X', 'Y'], 300)][index]
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        run(root, dict(trips=[trip], schedule=schedule, rules=dict(window=20, rebate=100, ceiling=500)))
        data = json.loads((root / 'trip-0.json').read_bytes())
        return ([leg['route'] for leg in data['legs']], data['cents']) == expected


if __name__ == '__main__':
    sys.exit(0 if all(verify(int(i)) for i in sys.argv[1:]) else 42)
