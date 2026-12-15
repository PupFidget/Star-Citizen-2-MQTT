$ErrorActionPreference = "Stop"
$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$BridgeDir = Split-Path -Parent $ScriptDir
$Generator = Join-Path $ScriptDir "generate_proto.py"

$ActiveVenvPython = if (-not [string]::IsNullOrWhiteSpace($env:VIRTUAL_ENV)) {
    Join-Path $env:VIRTUAL_ENV "Scripts\python.exe"
} else {
    ""
}
$LocalVenvPython = Join-Path $BridgeDir ".venv\Scripts\python.exe"

if (-not [string]::IsNullOrWhiteSpace($ActiveVenvPython) -and (Test-Path -LiteralPath $ActiveVenvPython -PathType Leaf)) {
    & $ActiveVenvPython $Generator @args
} elseif (Test-Path -LiteralPath $LocalVenvPython -PathType Leaf) {
    & $LocalVenvPython $Generator @args
} elseif (Get-Command python -ErrorAction SilentlyContinue) {
    & python $Generator @args
} elseif (Get-Command py -ErrorAction SilentlyContinue) {
    & py -3.12 $Generator @args
} else {
    throw "Python 3.12+ interpreter not found. Activate .venv or install Python 3.12+."
}
exit $LASTEXITCODE
