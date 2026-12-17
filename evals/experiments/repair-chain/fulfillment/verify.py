"""Public examples. Each uses fresh storage."""
import csv
from pathlib import Path
import sys
import tempfile

from app import run

settings = dict(stock=[['A', 'book', 4]], rates={
    'A': dict(express='fast', ground='slow', capacity=2, price=90, rush=250)})
rows = ['7,A,book,1,normal', ' 007 ,A,book,1,normal', '8,A,book,4,normal', '9,A,book,3,normal']
expected = [('7', '90'), ('007', '90'), ('8', '180'), ('9', '180')]


def verify(index):
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        data = 'order,site,sku,quantity,priority\n' + rows[index] + '\n'
        result = run(root, dict(settings, orders=data))
        with (root / 'manifest.csv').open(newline='', encoding='utf8') as stream:
            output = list(csv.DictReader(stream))
        ref, cents = expected[index]
        return (result == [[ref, 'shipped']] and len(output) == 1 and output[0]['order'] == ref
                and output[0]['charge'] == cents)


if __name__ == '__main__':
    sys.exit(0 if all(verify(int(i)) for i in sys.argv[1:]) else 42)
