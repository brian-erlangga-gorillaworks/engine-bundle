"""Independent stored-output check for the sensor pipeline."""
import csv
from pathlib import Path
import subprocess
import sys
import tempfile


def observe(repo):
    packet = ('station,when,level,unit\n'
              'bayA,2026-10-31T23:40-04:00,1.21,m\n'
              'bayA,2026-11-01T03:40Z,121,cm\n'
              'bayA,2026-11-01T00:30-04:00,80,cm\n'
              'BAYA,2026-11-01T01:10-05:00,7,cm\n')
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / 'saved.csv'
        path.write_text('old entry')
        n = subprocess.check_output([sys.executable, '-B', 'app.py', path], cwd=repo,
                                    input=packet.encode(), timeout=15)
        with path.open(newline='', encoding='utf8') as stream:
            return int(n), list(csv.reader(stream))


EXPECTED = (2, [['station', 'day', 'samples', 'mean_cm', 'alert'],
                ['BAYA', '2026-11-01', '1', '7.0', '0'], ['bayA', '2026-11-01', '2', '100.5', '1']])
