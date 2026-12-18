"""Local operator controls for native subscription CLIs. No credentials, network or billing writes."""
import datetime as dt
import json
import os
from pathlib import Path
import socket

import gwstack_ship as ship

LEVELS = {
    "codex": {"gpt-6.2-sol": 3, "gpt-6.3-astra": 3, "gpt-6.1-terra": 3},
    "claude": {"claude-sonnet-5-5": 3, "claude-opus-5-5": 4, "claude-haiku-5-5": 2},
}
EFFORT = ("low", "medium", "high", "xhigh")


def location(provider):
    return Path.home() / ".gwstack-runner" / "subscriptions" / (provider + ".json")


def profile(provider):
    if provider == "codex":
        return Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex").resolve()
    return (Path.home() / ".claude").resolve()


def authorize(cfg, provider, target):
    """Re-read before every CLI launch. A login does not prove a hard stop at plan limits."""
    if provider != cfg.get("provider") or provider not in LEVELS:
        raise ship.Stop("No matching subscription provider.")
    model, effort = target.get("model"), target.get("effort")
    if (not isinstance(model, str) or model not in LEVELS[provider]
            or effort not in EFFORT[:LEVELS[provider][model]]):
        raise ship.Stop("Unsupported worker model or effort. Reconcile the machine assignment.")
    conflicts = (("CODEX_API_KEY", "OPENAI_API_KEY", "OPENAI_BASE_URL", "OPENAI_API_BASE",
                  "CODEX_AUTH_JSON", "CODEX_ACCESS_TOKEN", "OPENAI_ACCESS_TOKEN")
                 if provider == "codex" else ())
    for name, value in os.environ.items():
        key = name.upper()
        if value and (key in conflicts or (provider == "codex" and key.startswith("AZURE_OPENAI_"))
                      or (provider == "claude" and key.startswith(("ANTHROPIC_", "CLAUDE_CODE_", "CLAUDE_CONFIG_DIR")))):
            raise ship.Stop("Conflicting model authentication or provider settings. Use a clean worker login.")
    try:
        path = location(provider)
        if path.is_symlink() or path.resolve().is_relative_to(Path(cfg["repo"]).resolve()):
            raise ValueError
        policy = json.loads(path.read_text(encoding="utf-8-sig"))
        when = dt.datetime.fromisoformat(policy["verified_at"].replace("Z", "+00:00"))
        age = (dt.datetime.now(dt.timezone.utc) - when).total_seconds()
        allowed = policy["models"][model]
        if not (0 <= age < 86400 and policy["provider"] == provider
                and policy["host"].casefold() == socket.gethostname().casefold()
                and Path(policy["profile"]).is_absolute() and Path(policy["profile"]).resolve() == profile(provider)
                and policy["dedicated_login"] is True and policy["included_only"] is True
                and policy["paid_overage_disabled"] is True and policy["credit_spending_disabled"] is True
                and policy["stop_at_limit"] is True and isinstance(allowed, list) and effort in allowed
                and (provider != "claude" or policy["isolated_worker"] is True)):
            raise ValueError
    except (ValueError, KeyError, TypeError, AttributeError, OSError, OverflowError, RuntimeError):
        raise ship.Stop("Subscription usage controls are missing, stale or incompatible. "
                        "Confirm included-only usage and hard limits on this worker. See runner/README.md.") from None
