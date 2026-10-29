[CmdletBinding()]
param(
    [switch]$PreflightOnly,
    [ValidateRange(1, 100)][int]$MaxNewPairs = 100,
    [ValidateRange(1, 4)][int]$Workers = 4
)
$ErrorActionPreference = 'Stop'
$labelingProjectRoot = Split-Path -Parent $PSScriptRoot
Push-Location -LiteralPath $labelingProjectRoot
try {
    & uv run --locked emlab labeling-preflight --launch-config configs/annotation/labeling_launch_100.json
    if ($LASTEXITCODE -ne 0) { throw 'Offline labeling preflight failed.' }
    if ($PreflightOnly) { exit 0 }
    if (-not (Test-Path -LiteralPath '.env' -PathType Leaf)) {
        throw 'Add API_KEY_LLM and API_KEY_AGENT to .env before the live launch.'
    }
    & uv run --env-file .env --locked emlab run-labeling --launch-config configs/annotation/labeling_launch_100.json --live --max-new-pairs $MaxNewPairs --workers $Workers
    exit $LASTEXITCODE
}
finally { Pop-Location }
