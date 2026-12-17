"""Process an order file and emit a shipping manifest and JSON acknowledgement."""
from contextlib import closing
import json
from pathlib import Path
import sys

from ledger import allocate, open_ledger
from manifest import save
from orders import parse
from shipping import quote


def run(root, request):
    orders = list(parse(request['orders']))
    events = []
    with closing(open_ledger(root / 'ledger.db', request['stock'])) as db:
        for item in orders:
            events.append([item.ref, allocate(db, item, quote(item, request['rates']))])
        save(db, root / 'manifest.csv')
    return events


if __name__ == '__main__':
    print(json.dumps(run(Path(sys.argv[1]), json.load(sys.stdin))))
