#!/usr/bin/env sh
# Print a run's numbers from its PR summaries. See scripts/engine_report.py for usage.
exec python3 "$(dirname "$0")/engine_report.py" "$@"
