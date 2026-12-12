#!/usr/bin/env sh
# Pass or fail the engine-summary CI job from merge-check's verdict. See scripts/engine_ci_gate.py.
exec python3 "$(dirname "$0")/engine_ci_gate.py" "$@"
