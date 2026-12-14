#!/usr/bin/env sh
# Launch Feature Studio HQ for the current repo (the `make dashboard` command). See scripts/engine_dashboard.py for usage.
exec python3 "$(dirname "$0")/engine_dashboard.py" "$@"
