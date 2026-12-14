#!/usr/bin/env python3
"""Launch Feature Studio HQ for whatever repo you are in: the `make dashboard` command.

  engine-dashboard.sh [--repo PATH] [--run SLUG] [--name TITLE] [--port N]
                      [--init SLUG] [--scope auto|run|codex-root|codex-project|codex-pc]
                      [--no-open] [--print] [-- extra serve flags]

It picks the same flags a person would pass to `engine_studio_live.py serve`, then runs it, so the
page is the exact Studio board (board/studio.html, studio.css, studio.js), never a copy:

  1. Run: a v2 repo's `.engine/config.yaml` (version: 2), else its one `.engine/runs/<slug>/run.yaml`
     (v1), or `--run` when it has several.
  2. Native workers: inside a Codex session (CODEX_THREAD_ID set) the floor shows that thread and
     its child agents (`--codex-root`). Outside one, with no run, it shows this PC's recent Codex
     activity (`--codex-pc`) when a Codex home exists.
  3. `--init <slug>`: with a v2 engine (scripts/gwstack.py present) it runs `gwstack.py --repo <repo> init`
     when the repo has no run. Otherwise (v1) it writes a minimal run manifest for this repo when that slug has none (feature
     slug, the repo's remote and current branch) and selects it, so workers can check in and the
     floor fills up. With no run, no Codex and no `--init`, it prints the offline demo and exits 2.

Department seats: `.engine/studio-seats.json` in the repo when present, otherwise the engine's
`templates/engine/studio-seats.example.json`. `--print` shows the command without running it.
The server binds to 127.0.0.1 only and stops with Ctrl+C.
"""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import re
import shlex
import signal
import subprocess
import sys
import threading
import webbrowser

if __name__ == "__main__":
    sys.dont_write_bytecode = True

ENGINE = Path(__file__).resolve().parents[1]
STUDIO = ENGINE / "scripts" / "engine_studio_live.py"
BOARD = ENGINE / "board" / "studio.html"
SEATS_TEMPLATE = ENGINE / "templates" / "engine" / "studio-seats.example.json"
SLUG = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,62}[a-z0-9])?")
CODEX_ID = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")


def git(repo: Path, *args: str) -> str:
    try:
        out = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=True)
    except (OSError, subprocess.CalledProcessError):
        return ""
    return out.stdout.strip()


def repo_root(path: Path) -> Path:
    top = git(path, "rev-parse", "--show-toplevel")
    if not top:
        raise SystemExit(f"make dashboard: {path} is not inside a Git repository.")
    return Path(top).resolve()


def runs(repo: Path) -> list[str]:
    """v2: the one run in .engine/config.yaml. v1: each .engine/runs/<slug>/run.yaml."""
    sys.path.insert(0, str(ENGINE / "scripts"))
    from engine_studio_snapshot import v2_run
    v2 = v2_run(repo)
    found = [v2[0]] if v2 else []
    folder = repo / ".engine" / "runs"
    if folder.is_dir():
        found += sorted(p.name for p in folder.iterdir() if SLUG.fullmatch(p.name) and (p / "run.yaml").is_file())
    return found


def codex_home(explicit: str | None) -> Path | None:
    for value in (explicit, os.environ.get("CODEX_HOME")):
        if value:
            return Path(value).expanduser()
    default = Path.home() / ".codex"
    return default if default.is_dir() else None


def init_run(repo: Path, slug: str, name: str | None) -> Path:
    """Write the smallest run.yaml the Studio accepts. Never overwrites."""
    if not SLUG.fullmatch(slug):
        raise SystemExit("make dashboard: --init needs a lowercase slug such as pdf-timesheet-import.")
    path = repo / ".engine" / "runs" / slug / "run.yaml"
    if path.exists():
        return path
    remote = git(repo, "remote", "get-url", "origin") or str(repo)
    remote = re.sub(r"//[^/@]+@", "//", remote)  # never copy credentials out of a remote URL
    branch = git(repo, "branch", "--show-current") or "main"
    title = f"\n  name: {quote(name)}" if name else ""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "# Written by `make dashboard` (scripts/engine_dashboard.py --init). engine-setup fills the rest.\n"
        f"feature:\n  slug: {slug}{title}\n\n"
        f"repos:\n  - url: {quote(remote)}\n    feature_branch: {quote(branch)}\n    primary: true\n\n"
        "overrides: {}\n",
        encoding="utf-8",
    )
    return path


def quote(value: str) -> str:
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def plan(args) -> list[str]:
    repo = repo_root(Path(args.repo))
    found = runs(repo)
    run = args.run
    if args.init:
        gwstack = ENGINE / "scripts" / "gwstack.py"
        if gwstack.is_file() and not found:
            # v2 engine: its own setup writes .engine/config.yaml, departments.yaml and status.json.
            if subprocess.call([sys.executable, str(gwstack), "--repo", str(repo), "init"]) != 0:
                raise SystemExit("make dashboard: gwstack init failed; see its output above.")
            found = runs(repo)
            run = run or (found[0] if len(found) == 1 else None)
        elif not gwstack.is_file():
            init_run(repo, args.init, args.name)
            found = runs(repo)
            run = run or args.init
    if run is None and len(found) == 1:
        run = found[0]
    if run is None and len(found) > 1 and args.scope in {"auto", "run"}:
        raise SystemExit("make dashboard: this repo has several runs; pass --run with one of: " + ", ".join(found))

    thread = os.environ.get("CODEX_THREAD_ID", "")
    home = codex_home(args.codex_home)
    scope = args.scope
    if scope == "auto":
        if thread and CODEX_ID.fullmatch(thread):
            scope = "codex-root"
        elif run:
            scope = "run"
        elif home:
            scope = "codex-pc"
        else:
            scope = "none"
    if scope == "run" and not run:
        raise SystemExit("make dashboard: no Engine run in this repo; add --init <slug> to create one.")
    if scope == "none":
        print("make dashboard: this repo has no Engine run and no Codex session was found.\n"
              f"  Offline demo: file://{BOARD.as_posix()}?demo=1\n"
              "  Attach this repo: rerun with --init <feature-slug> (writes .engine/runs/<slug>/run.yaml).",
              file=sys.stderr)
        raise SystemExit(2)

    command = [sys.executable, str(STUDIO), "serve", "--repo", str(repo), "--port", str(args.port)]
    if run:
        command += ["--run", run]
    if args.name:
        command += ["--feature-name", args.name]
    if scope.startswith("codex-"):
        if scope == "codex-root":
            if not CODEX_ID.fullmatch(args.codex_id or thread):
                raise SystemExit("make dashboard: --scope codex-root needs CODEX_THREAD_ID or --codex-id.")
            command += ["--codex-root", args.codex_id or thread]
        elif scope == "codex-project":
            if not args.codex_id or not CODEX_ID.fullmatch(args.codex_id):
                raise SystemExit("make dashboard: --scope codex-project needs --codex-id <project UUID>.")
            command += ["--codex-project", args.codex_id]
        else:
            command += ["--codex-pc"]
        seats = repo / ".engine" / "studio-seats.json"
        command += ["--codex-assignments", str(seats if seats.is_file() else SEATS_TEMPLATE)]
        if args.codex_home:
            command += ["--codex-home", args.codex_home]
    return command + args.extra


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--repo", default=".", help="Product repo (default: current directory)")
    parser.add_argument("--run", help="Run slug, when the repo has more than one")
    parser.add_argument("--name", help="Dashboard title (default: the run's feature name)")
    parser.add_argument("--port", type=int, default=8766)
    parser.add_argument("--init", metavar="SLUG", help="Create a minimal run manifest when the repo has none")
    parser.add_argument("--scope", default="auto",
                        choices=("auto", "run", "codex-root", "codex-project", "codex-pc"))
    parser.add_argument("--codex-id", help="Root thread or project UUID for a codex-root or codex-project scope")
    parser.add_argument("--codex-home", help="Codex data directory, when it is not ~/.codex")
    parser.add_argument("--no-open", action="store_true", help="Do not open a browser tab")
    parser.add_argument("--print", action="store_true", help="Print the serve command and exit")
    argv = list(sys.argv[1:] if argv is None else argv)
    extra = argv[argv.index("--") + 1:] if "--" in argv else []
    args = parser.parse_args(argv[:argv.index("--")] if "--" in argv else argv)
    args.extra = extra
    if not 0 <= args.port <= 65535:
        parser.error("--port must be between 0 and 65535 (0 picks a free port)")

    command = plan(args)
    if args.print:
        print(shlex.join(command))
        return 0
    if not args.no_open:
        url = f"http://127.0.0.1:{args.port}/"
        threading.Timer(1.5, lambda: webbrowser.open(url)).start()
    server = subprocess.Popen(command)
    def stop(*_):
        server.terminate()
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, stop)
    try:
        return server.wait()
    except KeyboardInterrupt:
        server.terminate()
        server.wait()
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
