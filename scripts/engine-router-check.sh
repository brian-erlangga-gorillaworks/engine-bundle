#!/usr/bin/env sh
# Check ROUTER.md leaves resolve and no role lost a section. See scripts/engine_router_check.py for usage.
exec python3 "$(dirname "$0")/engine_router_check.py" "$@"
