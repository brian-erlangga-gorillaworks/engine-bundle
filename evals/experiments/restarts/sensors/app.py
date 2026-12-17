from pathlib import Path
import sys
from aggregate import daily
from ingest import measurements
from report import publish


def run(text, target):
    summary = list(daily(measurements(text)))
    publish(summary, target)
    return len(summary)


if __name__ == '__main__':
    print(run(sys.stdin.read(), Path(sys.argv[1])))
