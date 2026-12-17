"""Read the committed ledger and carrier file independently after a replay."""
import csv
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile


def observe(repo):
    settings = dict(capacity=2, price=90, rush=250, express='air', ground='truck')
    data = dict(stock=[['A', 'bag', 6], ['B', 'bag', 3]], rates={'A': settings, 'B': settings},
                orders='\ufefforder,site,sku,quantity,priority\n 001 ,B,bag,3,rush\n1,A,bag,2,regular\n'
                       '7,B,bag,1,regular\n001,A,bag,1,regular\n')
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        replies = [json.loads(subprocess.check_output(
            [sys.executable, '-B', 'app.py', tmp], input=json.dumps(data).encode(), cwd=repo, timeout=12))
            for _ in range(2)]
        db = sqlite3.connect(root / 'ledger.db')
        stock = db.execute('SELECT * FROM stock ORDER BY site, sku').fetchall()
        log = db.execute('SELECT * FROM dispatch ORDER BY ref').fetchall()
        db.close()
        with (root / 'manifest.csv').open(newline='', encoding='utf8') as f:
            return replies, stock, log, list(csv.reader(f))


EXPECTED = (
    [[['001', 'shipped'], ['1', 'shipped'], ['7', 'short'], ['001', 'conflict']],
     [['001', 'replay'], ['1', 'replay'], ['7', 'short'], ['001', 'conflict']]],
    [('A', 'bag', 4), ('B', 'bag', 0)],
    [('001', 'B', 'bag', 3, 'air', 430), ('1', 'A', 'bag', 2, 'truck', 90)],
    [['order', 'origin', 'item', 'units', 'service', 'charge'],
     ['001', 'B', 'bag', '3', 'air', '430'], ['1', 'A', 'bag', '2', 'truck', '90']])
