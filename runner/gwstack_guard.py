"""Fail closed on malformed Claude Code Bash hook input. No raw command logging."""
import json
import os
import sys

from gwstack_runner import guard_bash


def main():
    try:
        event = json.load(sys.stdin)
        protected = json.loads(os.environ["GWSTACK_PROTECTED"])
        cmd = event["tool_input"]["command"]
        if (event["tool_name"] == "Bash" and isinstance(cmd, str) and cmd.strip()
                and isinstance(protected, list) and protected and not guard_bash(cmd, protected)):
            return 0
    except (KeyError, TypeError, ValueError):
        pass
    print("Command refused by the runner.", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
