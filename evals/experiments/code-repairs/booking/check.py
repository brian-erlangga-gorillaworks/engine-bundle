"""Each check owns an independent database."""
from pathlib import Path
import sys
import tempfile

import app

first = ['book', 'x', 'jo', 'R', 10, 20]
cases = [
    ([first, ['cancel', 'x', 'jo']], ['booked', 'cancelled']),
    ([first, ['book', 'y', 'jo', 'R', 20, 30]], ['booked', 'booked']),
    ([first, ['cancel', 'x', 'sam']], ['booked', 'denied']),
    ([first, first], ['booked', 'replayed']),
]
commands, expected = cases[int(sys.argv[1])]
with tempfile.TemporaryDirectory() as tmp:
    observed = app.process(Path(tmp) / 'rooms.sqlite', commands)
sys.exit(0 if observed == expected else 42)
