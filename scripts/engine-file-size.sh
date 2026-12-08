#!/usr/bin/env sh
# List files a branch made too large. See scripts/engine_file_size.py for usage.
exec python3 "$(dirname "$0")/engine_file_size.py" "$@"
