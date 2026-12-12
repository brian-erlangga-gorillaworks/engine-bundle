#!/usr/bin/env sh
# Sort a PR's failed checks into infra and code. See scripts/engine_ci_triage.py for usage.
exec python3 "$(dirname "$0")/engine_ci_triage.py" "$@"
