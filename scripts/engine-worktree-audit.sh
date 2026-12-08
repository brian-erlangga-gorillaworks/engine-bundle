#!/usr/bin/env sh
# Read-only audit of git worktrees. See scripts/engine_worktree_audit.py for usage.
exec python3 "$(dirname "$0")/engine_worktree_audit.py" "$@"
