# Windows PowerShell entry for the engine's Python scripts (Windows PowerShell 5.1 and PowerShell 7).
#   scripts/engine-python.ps1 <script.py> [arguments...]
# The engine-*.ps1 wrappers call this; it finds Python 3.9+ (py -3, python, python3; the Microsoft
# Store stub that only opens the Store is skipped), runs the script in UTF-8 and returns its exit code.
param(
    [Parameter(Mandatory = $true, Position = 0)][string]$Script,
    [Parameter(ValueFromRemainingArguments = $true)][string[]]$Rest
)
$ErrorActionPreference = 'Stop'

$candidates = @(
    @{ Exe = 'py'; Pre = @('-3') },
    @{ Exe = 'python'; Pre = @() },
    @{ Exe = 'python3'; Pre = @() }
)
$python = $null
foreach ($c in $candidates) {
    if (-not (Get-Command $c.Exe -ErrorAction SilentlyContinue)) { continue }
    $probe = @($c.Pre) + @('-c', 'import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)')
    try {
        & $c.Exe @probe 2>$null | Out-Null
        if ($LASTEXITCODE -eq 0) { $python = $c; break }
    } catch { continue }
}
if (-not $python) {
    [Console]::Error.WriteLine('engine: Python 3.9 or later not found. Install it from python.org (tick "Add python.exe to PATH") or run: winget install Python.Python.3.12')
    exit 2
}

$path = if ([System.IO.Path]::IsPathRooted($Script)) { $Script } else { Join-Path $PSScriptRoot $Script }
# Python's own messages on stderr are output, not PowerShell errors (Windows PowerShell 5.1 would
# otherwise stop on the first stderr line when the caller captures the output).
$ErrorActionPreference = 'Continue'
$env:PYTHONUTF8 = '1'
$env:PYTHONIOENCODING = 'utf-8'
$argv = @($python.Pre) + @($path)
if ($Rest) { $argv += $Rest }
& $python.Exe @argv
exit $LASTEXITCODE
