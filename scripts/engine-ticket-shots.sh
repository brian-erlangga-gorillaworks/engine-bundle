#!/usr/bin/env sh
# Screenshots for Linear tickets: capture, upload, write the ticket section. See scripts/engine_ticket_shots.py for usage.
exec python3 "$(dirname "$0")/engine_ticket_shots.py" "$@"
