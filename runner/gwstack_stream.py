"""Synchronous, acknowledged events over the existing operator's SSH connection."""
import asyncio
import contextlib
import json
import os
from pathlib import Path
import re
import shutil
import socket
import subprocess
import sys
import threading


def serve():
    # Installed by the operator next to the pinned worker, outside the product.
    here = Path(__file__).resolve().parent
    pilot = here.parent.parent
    stage = pilot.parent
    tools = stage.parent / "notes-tools"
    hello = json.loads(sys.stdin.readline(1024))
    slot = hello["slot"]
    if (socket.gethostname() != hello["host"] or not re.fullmatch("primary|[a-f0-9]{32}", slot)
            or stage.parent != Path.home() / ".local/share/runner-desk" or stage.name != hello["folder"]):
        raise ValueError("Wrong worker.")
    profile = tools / ("codex-home" if slot == "primary" else "codex-" + slot)
    home = str(Path.home())
    os.environ.clear()
    os.environ.update(HOME=home, PATH="/usr/local/bin:/usr/bin:/bin", LANG="C.UTF-8",
                      CODEX_HOME=str(profile), NODE_PATH=str(stage / "runtime/node_modules"),
                      PLAYWRIGHT_BROWSERS_PATH=str(stage / "browsers"))
    sys.path.insert(0, str(here))
    import gwstack_worker as worker
    config = pilot / "runner.yaml"
    cfg = worker.r.load_config(config)
    if (Path(cfg["engine"]) != here.parent or Path(cfg["repo"]) != pilot / "notes"
            or Path(cfg["state_dir"]) != pilot / "state" or cfg["desk"]["slot"] != slot
            or Path(cfg["codex"]["cli"]) != tools / "node_modules/.bin/codex"):
        raise ValueError("Wrong worker configuration.")
    channel = sys.stdout

    def emit(event):
        print(json.dumps(dict(event=event)), file=channel, flush=True)
        return json.loads(sys.stdin.readline(128))["ack"]

    with contextlib.redirect_stdout(sys.stderr):
        receipt = asyncio.run(worker.run(config, hello["grant"], emit=emit))
    print(json.dumps(dict(receipt=receipt)), file=channel, flush=True)


def exchange(proc, hello, tracker):
    def send(message):
        proc.stdin.write(json.dumps(message, allow_nan=False) + "\n")
        proc.stdin.flush()

    send(hello)
    while True:
        packet = json.loads(proc.stdout.readline(8192))
        if set(packet) == {"receipt"}:
            receipt = packet["receipt"]
            if not tracker.closed or not tracker.events:
                raise ValueError("Missing terminal event.")
            last = tracker.events[-1]
            if receipt["state"] != last["stage"] or (
                    receipt["state"] == "qa-ready" and receipt["head"] != last["head"]):
                raise ValueError("Mismatched terminal event.")
            return receipt
        if set(packet) != {"event"}:
            raise ValueError("Invalid worker message.")
        send({"ack": tracker.apply(packet["event"])})


def launch(client, key, grant, current, group, journal):
    """Fixed Notes stage and operator-selected resource group. No grant-supplied commands."""
    import gwstack_progress as progress
    import gwstack_worker as worker
    if (not isinstance(group, str) or not re.fullmatch(r"[0-9a-zA-Z][0-9a-zA-Z_-]{0,89}", group)
            or not Path(journal).is_absolute() or key != progress.digest(grant)):
        raise ValueError("Invalid dispatcher settings.")
    az = shutil.which("az")
    if not az:
        raise ValueError("Arc unavailable.")
    tracker = progress.Tracker(grant, current, journal)
    path = ".local/share/runner-desk/" + client.folder + "/pilot/engine/runner/gwstack_stream.py"
    argv = [az, "ssh", "arc", "-g", group, "-n", client.host, "--", "-T", "-o", "BatchMode=yes",
            "python3", "-I", "-B", "-u", path]
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith(
        ("LINEAR_", "OPENAI_", "ANTHROPIC_", "AZURE_OPENAI_", "CLAUDE_", "CODEX_", "GH_", "GITHUB_"))}
    current()
    with subprocess.Popen(argv, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL, env=env, text=True, encoding="utf-8") as proc:
        timer = threading.Timer(worker.RECEIPT_TIMEOUT, proc.kill)
        timer.start()
        try:
            receipt = exchange(proc, dict(host=client.host, slot=client.slot, folder=client.folder,
                                          grant=key), tracker)
            if proc.wait(timeout=60):
                raise ValueError("Unconfirmed Arc exit.")
            return receipt
        finally:
            timer.cancel()
            if proc.poll() is None:
                proc.kill()


if __name__ == "__main__":
    serve()
