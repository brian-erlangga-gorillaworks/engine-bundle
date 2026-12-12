#!/usr/bin/env sh
# Words each thread reads before work, from its brief's Load line. See scripts/engine_brief_weight.py for usage.
exec python3 "$(dirname "$0")/engine_brief_weight.py" "$@"
