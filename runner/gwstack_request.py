"""Builder-side handoff. Run the ticket proof on a clean commit. No remote writes."""
import argparse
import json
import os
from pathlib import Path
import shlex
import subprocess
import tempfile

import gwstack_verification as verification


def git(*args):
    return subprocess.check_output(["git", *args], text=True).strip()


def snapshot():
    if git("status", "--porcelain", "--untracked-files=normal"):
        raise SystemExit("Commit your changes and remove untracked build output before proof.")
    return git("symbolic-ref", "--short", "HEAD"), git("rev-parse", "HEAD")


def scripts(command) -> str:
    """The reviewer reads only the commit. A proof script kept outside it (/tmp/m005/proof.sh, a test
    filter file) travels with the request, or the review cannot see what the proof ran."""
    root = Path(git("rev-parse", "--show-toplevel")).resolve()
    out = []
    for arg in command:
        path = Path(arg).expanduser()
        try:
            path = path.resolve()
            if root in path.parents or not path.is_file() or path.stat().st_size > 8000:
                continue
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError, ValueError):
            continue
        out.append(f"\n--- {arg} (outside the commit, as run) ---\n{text.strip()}")
    return "".join(out)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--title", required=True)
    parser.add_argument("--body-file", type=Path, required=True)
    parser.add_argument("--rescue", action="store_true",
                        help="This is the rescue builder's submission after the normal review rounds ran out.")
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    command = args.command[1:] if args.command[:1] == ["--"] else args.command
    body = args.body_file.read_text(encoding="utf-8").strip()
    if not command or not body or not args.title.strip():
        parser.error("Supply a title, concise change description and the proof command after --")
    branch, head = snapshot()
    result = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                            errors="replace")
    print(result.stdout)
    result.check_returncode()
    if not result.stdout.strip() or snapshot() != (branch, head):
        raise SystemExit("No proof output or the branch changed during proof.")
    folder = verification.inbox(".")
    folder.mkdir(exist_ok=True)
    data = dict(branch=branch, head=head, title=args.title, body=body,
                proof=shlex.join(command) + "\nExit 0\n" + result.stdout.strip()[-3000:] + scripts(command))
    if args.rescue:
        data["rescue"] = True
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=folder, delete=False) as f:
        json.dump(data, f)
    name = verification.key(branch)
    os.replace(f.name, folder / (name + ".json"))
    print(f"Queued {branch} at {head}. Read {folder / (name + '.result')} for the verdict.")


if __name__ == "__main__":
    main()
