#!/usr/bin/env sh
# List the files a ticket's diff changes outside its scope fence. See scripts/engine_fence_check.py for usage.
exec python3 "$(dirname "$0")/engine_fence_check.py" "$@"
