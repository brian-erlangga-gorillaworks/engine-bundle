"""Claude Code print mode under a dedicated native subscription login."""
from __future__ import annotations

import json
import math
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
from types import SimpleNamespace

import gwstack_ship as ship
import gwstack_subscription as subscription


def environment(cfg):
    excluded = {"GH_TOKEN", "GITHUB_TOKEN", "LINEAR_API_KEY", cfg.get("linear", {}).get("api_key_env", "").upper()}
    return {k: v for k, v in os.environ.items() if k.upper() not in excluded and not k.upper().startswith(
        ("CLAUDE", "ANTHROPIC", "OPENAI_", "AZURE_OPENAI_", "CODEX_", "AWS_", "GOOGLE_APPLICATION_"))}


def status(cfg, model, effort):
    exe = shutil.which(cfg.get("claude", {}).get("cli") or ("claude.exe" if os.name == "nt" else "claude"))
    if not exe or Path(exe).suffix.casefold() in (".cmd", ".bat", ".ps1"):
        raise ship.Stop("Claude Code native executable unavailable.")
    subscription.authorize(cfg, "claude", dict(model=model, effort=effort))
    env = environment(cfg)
    try:
        raw = subprocess.run([exe, "auth", "status"], cwd=cfg["repo"], capture_output=True, env=env,
                             timeout=20, stdin=subprocess.DEVNULL)
        data = json.loads(raw.stdout)
        if (raw.returncode != 0 or data.get("loggedIn") is not True or data.get("authMethod") != "claude.ai"
                or data.get("apiProvider") != "firstParty" or data.get("apiKeySource")
                or data.get("subscriptionType") not in ("pro", "max", "ultra", "team", "enterprise")):
            raise ValueError
    except (OSError, subprocess.SubprocessError, ValueError, TypeError, AttributeError):
        raise ship.Stop("Native Claude plan sign-in required. Ambiguous or alternative logins refused.") from None
    return exe, env


def invoke(cfg, prompt, *, model, effort, system_prompt, tools, max_turns, max_budget_usd, phase,
           add_dirs=(), disallowed_tools=(), schema=None):
    if (type(max_turns) is not int or max_turns < 1 or not math.isfinite(max_budget_usd)
            or max_budget_usd <= 0):
        raise ship.Stop("No Claude turn or estimate budget remains.")
    timeout = cfg.get("claude", {}).get("timeout_seconds", 1800)
    if type(timeout) is not int or timeout < 1:
        raise ship.Stop("Invalid Claude timeout.")
    exe, env = status(cfg, model, effort)
    settings = {"forceLoginMethod": "claudeai"}
    if "Bash" in tools:
        command = shlex.join([Path(sys.executable).as_posix(), "-B",
                              Path(__file__).with_name("gwstack_guard.py").resolve().as_posix()])
        settings["hooks"] = {"PreToolUse": [{"matcher": "Bash", "hooks": [{"type": "command", "command": command}]}]}
        env["GWSTACK_PROTECTED"] = json.dumps([cfg["base_branch"], *cfg["protected_branches"]])
    args = [exe, "-p", "--output-format", "json", "--no-session-persistence",
            "--strict-mcp-config", "--setting-sources", "", "--settings", json.dumps(settings),
            "--permission-mode", "dontAsk", "--disable-slash-commands",
            "--tools", ",".join(tools), "--allowedTools", ",".join(tools),
            "--model", model, "--effort", effort, "--max-turns", str(max_turns),
            "--max-budget-usd", str(max_budget_usd), "--append-system-prompt", system_prompt]
    if schema:
        args += ["--json-schema", json.dumps(schema)]
    for path in add_dirs:
        args += ["--add-dir", str(path)]
    if disallowed_tools:
        # A rule with a space, such as Bash(git commit:*), must be its own argument. A comma-joined
        # value is split on whitespace and can deny the whole tool. Rules without spaces keep one value.
        if any(any(c.isspace() for c in rule) for rule in disallowed_tools):
            args += ["--disallowedTools", *disallowed_tools]
        else:
            args += ["--disallowedTools", ",".join(disallowed_tools)]
    env.update(GWSTACK_HEADLESS="1", GWSTACK_LINEAR="off", GWSTACK_PHASE=phase)
    try:
        done = subprocess.run(args, cwd=cfg["repo"], env=env, input=prompt.encode(), capture_output=True, timeout=timeout)
        data = json.loads(done.stdout)
        if (done.returncode or data.get("type") != "result" or data.get("is_error") is not False
                or data.get("subtype") != "success" or data.get("stop_reason") in ("max_tokens", "rate_limit")
                or set(data.get("modelUsage") or {}) != {model}):
            raise ValueError
        return SimpleNamespace(**data)
    except (OSError, subprocess.SubprocessError, ValueError, TypeError, AttributeError):
        raise ship.Stop("Claude stopped or returned unconfirmed model usage. Check limits and worker state.") from None
