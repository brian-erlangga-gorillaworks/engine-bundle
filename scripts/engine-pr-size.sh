#!/usr/bin/env sh
# Measure a PR's real size before review. See scripts/engine_pr_size.py for usage.
exec python3 "$(dirname "$0")/engine_pr_size.py" "$@"
