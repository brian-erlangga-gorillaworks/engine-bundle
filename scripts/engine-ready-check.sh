#!/usr/bin/env sh
# Check one Linear issue against the issue standard (agent-ready or agent-blocked). See scripts/engine_ready_check.py for usage.
exec python3 "$(dirname "$0")/engine_ready_check.py" "$@"
