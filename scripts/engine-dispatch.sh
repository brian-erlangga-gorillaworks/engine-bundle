#!/usr/bin/env sh
# Print the dispatch line for one thread. See scripts/engine_dispatch.py for usage.
exec python3 "$(dirname "$0")/engine_dispatch.py" "$@"
