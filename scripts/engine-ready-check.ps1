# The issue standard's ready check on Windows: the same arguments as engine-ready-check.sh.
# Usage: scripts/engine_ready_check.py. Rules: skills/issue-standard.
& (Join-Path $PSScriptRoot 'engine-python.ps1') 'engine_ready_check.py' @args
exit $LASTEXITCODE
