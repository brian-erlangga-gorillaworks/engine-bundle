"""Stream Codex events into bounded activity and token counters. No event log on disk."""
from __future__ import annotations

from contextlib import contextmanager
import json
import os
import subprocess
import threading
import time


def _tokens(usage):
    if not isinstance(usage, dict):
        return {}
    keys = {"tokens_in": ("input_tokens", "inputTokens"),
            "tokens_out": ("output_tokens", "outputTokens"),
            "tokens_cache_read": ("cached_input_tokens", "cachedInputTokens", "cache_read_input_tokens"),
            "tokens_cache_creation": ("cache_write_input_tokens", "cache_creation_input_tokens")}
    return {dest: usage[src] for dest, names in keys.items() for src in names
            if type(usage.get(src)) is int and usage[src] >= 0}


class Monitor:
    def __init__(self):
        self.last = time.monotonic()
        self.turns = 0
        self.activity = dict(items_started=0, items_completed=0, commands_completed=0, commands_succeeded=0)
        self.completed, self.pending, self.cumulative = {}, {}, {}

    def consume(self, stream):
        for raw in stream:
            try:
                event = json.loads(raw)
            except (ValueError, RecursionError):
                continue
            if not isinstance(event, dict):
                continue
            if isinstance(event.get("msg"), dict):
                event = event["msg"]
            kind, item = event.get("type"), event.get("item")
            if kind in ("item.started", "item.completed") and isinstance(item, dict) and item.get("type") in (
                    "command_execution", "agent_message", "reasoning", "file_change", "mcp_tool_call",
                    "web_search", "todo_list", "collab_tool_call"):
                self.last = time.monotonic()
                self.activity["items_started" if kind == "item.started" else "items_completed"] += 1
                if kind == "item.completed" and item["type"] == "command_execution":
                    self.activity["commands_completed"] += 1
                    if type(item.get("exit_code")) is int and item["exit_code"] == 0:
                        self.activity["commands_succeeded"] += 1
            # Turn snapshots replace prior snapshots. A completion folds that turn in once.
            if kind in ("turn.updated", "turn.failed", "turn.completed"):
                self.pending.update(_tokens(event.get("usage")))
            if kind == "turn.completed":
                self.last = time.monotonic()
                self.turns += 1
                for k, n in self.pending.items():
                    self.completed[k] = self.completed.get(k, 0) + n
                self.pending.clear()
            # Session-wide reports can cover an unfinished turn. Never add them to turn totals.
            info = event.get("info")
            if kind == "token_count" and isinstance(info, dict):
                self.cumulative.update(_tokens(info.get("total_token_usage")))
            params = event.get("params")
            if event.get("method") == "thread/tokenUsage/updated" and isinstance(params, dict):
                usage = params.get("tokenUsage")
                if isinstance(usage, dict):
                    self.cumulative.update(_tokens(usage.get("total")))

    def metrics(self):
        totals = dict(self.completed)
        for k, n in self.pending.items():
            totals[k] = totals.get(k, 0) + n
        for k, n in self.cumulative.items():
            totals[k] = max(totals.get(k, 0), n)
        return dict(turns=self.turns, activity=self.activity.copy(), **totals)

    @contextmanager
    def capture(self):
        read, write = os.pipe()

        def collect():
            with os.fdopen(read, "rb") as stream:
                self.consume(stream)

        reader = threading.Thread(target=collect, daemon=True)
        reader.start()
        try:
            with os.fdopen(write, "wb", buffering=0) as output:
                yield output
        finally:
            reader.join(timeout=2)

    def wait(self, proc, prompt, hard, idle):
        # On Windows communicate() can block writing a large prompt before checking its timeout.
        finished = threading.Event()
        errors = []

        def send():
            try:
                proc.communicate(prompt, timeout=hard)
            except BaseException as exc:
                errors.append(exc)
            finally:
                finished.set()

        self.last = time.monotonic()
        deadline = self.last + hard
        threading.Thread(target=send, daemon=True).start()
        while not finished.is_set():
            limit = min(deadline, self.last + idle) if idle else deadline
            if not finished.wait(max(0, limit - time.monotonic())):
                now = time.monotonic()
                if now >= deadline or (idle and now - self.last >= idle):
                    exc = subprocess.TimeoutExpired("codex", hard if now >= deadline else idle)
                    exc.idle = now < deadline
                    raise exc
        if errors:
            raise errors[0]
