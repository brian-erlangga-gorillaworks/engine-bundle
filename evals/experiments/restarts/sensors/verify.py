import csv
from pathlib import Path
import sys
import tempfile
from app import run


def check(i):
    raw = ['Z,2026-11-01T06:00Z,37,cm', 'Z,2026-11-01T06:00Z,0.6,m',
           'Z,2026-11-01T07:00Z,120,cm', 'Z,2026-11-01T10:00Z,151,cm'][i]
    expected = [('37.0', '0'), ('60.0', '0'), ('120.0', '1'), ('151.0', '1')][i]
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / 'summary.csv'
        n = run('station,when,level,unit\n' + raw + '\n', out)
        with out.open(newline='', encoding='utf8') as f:
            rows = list(csv.DictReader(f))
        return n == 1 and len(rows) == 1 and (rows[0]['mean_cm'], rows[0]['alert']) == expected


if __name__ == '__main__':
    sys.exit(0 if all(check(int(i)) for i in sys.argv[1:]) else 42)
