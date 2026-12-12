# Screenshots for Linear tickets on Windows: the same commands and arguments as engine-ticket-shots.sh.
# Usage and rules: scripts/engine_ticket_shots.py, skills/ticket-screens.
& (Join-Path $PSScriptRoot 'engine-python.ps1') 'engine_ticket_shots.py' @args
exit $LASTEXITCODE
