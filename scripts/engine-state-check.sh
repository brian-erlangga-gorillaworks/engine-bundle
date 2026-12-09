#!/usr/bin/env sh
# Check the run's state document (size, shape, nothing private). See scripts/engine_state_check.py for usage.
exec python3 "$(dirname "$0")/engine_state_check.py" "$@"
