#!/usr/bin/env sh
# The run's ledger: slots, plan growth, stale drafts. See scripts/engine_ledger.py for usage.
exec python3 "$(dirname "$0")/engine_ledger.py" "$@"
