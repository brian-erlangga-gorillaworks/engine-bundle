"""Isolate source and destination files per check."""
from pathlib import Path
import csv
import sys
import tempfile

import app

cases = [
    ('1,A,08:00,09:00,0,20', [['1', 'A', '2000']]),
    ('1,A,23:00,01:00,0,20', [['1', 'A', '4000']]),
    ('1,A,08:00,09:00,10,18', [['1', 'A', '1500']]),
    ('1,A,09:00,09:15,0,12.34', [['1', 'A', '309']]),
]
row, expected = cases[int(sys.argv[1])]
with tempfile.TemporaryDirectory() as tmp:
    src, dst = Path(tmp) / 'in.csv', Path(tmp) / 'out.csv'
    src.write_text('id,name,in,out,break,rate\n' + row + '\n', encoding='utf8')
    app.export(src, dst)
    with dst.open(newline='', encoding='utf8') as f:
        observed = list(csv.reader(f))
sys.exit(0 if observed == [['id', 'name', 'cents'], *expected] else 42)
