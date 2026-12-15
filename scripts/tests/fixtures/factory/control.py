"""Verify the original application fails each regression. No full checkout or network."""
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile


def run(commit, *mode):
    if not re.fullmatch("[0-9a-f]{40}", commit):
        raise ValueError("Use the original commit ID")
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        for path in ("index.html", "service.py"):
            original = subprocess.check_output(["git", "show", f"{commit}:{path}"], timeout=20)
            (root / path).write_bytes(original)
        shutil.copyfile("regressions.py", root / "regressions.py")
        check = subprocess.run([sys.executable, "-B", "regressions.py", *mode], cwd=root,
                               capture_output=True, timeout=90)
        expected = {(): {"unavailable", "timeout", "lostResponse", "refreshError", "initialCount",
                         "unreadable", "infinity", "extraField", "quotedId", "keyboard", "replacement",
                         "longId", "lateRead"},
                    ("--follow-up",): {"replacementFailure", "distinctIds", "retryFocus"},
                    ("--polish",): {"recheck", "countRecovered", "spacing"},
                    ("--recovery",): {"recoveredWarning"}}[mode]
        if check.returncode != 42:
            print(check.stderr.decode(errors="replace")[-900:], file=sys.stderr)
            print(check.stdout.decode(errors="replace")[-900:], file=sys.stderr)
            return 1
        rows = json.loads(check.stdout)
        if rows.keys() != expected or not all(value is False for value in rows.values()):
            return 1
        print(json.dumps(rows))
        return 42


if __name__ == "__main__":
    sys.exit(run(*sys.argv[1:]))
