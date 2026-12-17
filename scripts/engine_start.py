"""Open an interactive Codex kickoff with the product and Engine Bundle attached."""
from __future__ import annotations

import argparse
from pathlib import Path
import os
import shutil
import subprocess
import sys


ENGINE = Path(__file__).resolve().parents[1]


def codex_command() -> list[str]:
    if os.name != "nt":
        executable = shutil.which("codex")
        if executable:
            return [executable]
    else:
        executable = shutil.which("codex.exe")
        if executable:
            return [executable]
        # The npm Windows shim is batch syntax. Launch its JavaScript entry
        # directly so the user's idea never passes through cmd.exe.
        shim = shutil.which("codex.cmd")
        node = shutil.which("node.exe")
        if shim and node:
            entry = Path(shim).parent / "node_modules" / "@openai" / "codex" / "bin" / "codex.js"
            if entry.is_file():
                return [node, str(entry)]
    raise ValueError("Install the Codex CLI, or use the attached-folder prompt in KICKOFF.md.")


def kickoff_prompt(idea: str, product: Path) -> str:
    return (
        f"Build with the engine: {idea}\n\n"
        f"Product folder: {product}\n"
        f"Engine Bundle guide: {ENGINE / 'KICKOFF.md'}\n"
        "Follow the idea kickoff in that guide. Use the Engine Bundle as instructions "
        "and put product work in the product folder. Check for an existing run before "
        "creating one. Preserve its current pause, coordinator and recorded decisions."
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, required=True, help="Existing product folder, including an empty one")
    parser.add_argument("--idea", required=True, help="What should someone be able to do?")
    parser.add_argument("--preview", action="store_true", help="Print the kickoff without starting a session")
    args = parser.parse_args(argv)
    idea = args.idea.strip()
    product = args.repo.expanduser().resolve()
    if not product.is_dir():
        parser.error("--repo must be an existing product directory")
    if not idea:
        parser.error("--idea cannot be blank")
    prompt = kickoff_prompt(idea, product)
    if args.preview:
        print(prompt)
        return 0
    try:
        command = [*codex_command(), "--cd", str(product), "--add-dir", str(ENGINE), "--", prompt]
        return subprocess.run(command, cwd=product).returncode
    except (ValueError, OSError) as error:
        print(f"engine-start: {error}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
