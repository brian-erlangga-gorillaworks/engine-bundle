#!/usr/bin/env sh
# Print one typed merge verdict for a PR. See scripts/engine_merge_check.py for usage.
exec python3 "$(dirname "$0")/engine_merge_check.py" "$@"
