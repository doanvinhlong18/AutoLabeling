[CmdletBinding()]
param(
    [switch]$PreflightOnly,
    [ValidateRange(1, 50)][int]$MaxNewPairs = 50
)
$ErrorActionPreference = 'Stop'
$labelingProjectRoot = Split-Path -Parent $PSScriptRoot
Push-Location -LiteralPath $labelingProjectRoot
try {
    & uv run --locked emlab labeling-preflight
    if ($LASTEXITCODE -ne 0) { throw 'Offline labeling preflight failed.' }
    if ($PreflightOnly) { exit 0 }
    if (-not (Test-Path -LiteralPath '.env' -PathType Leaf)) {
        throw 'Add API_KEY_LLM and API_KEY_AGENT to .env before the live launch.'
    }
    & uv run --env-file .env --locked emlab run-labeling --live --max-new-pairs $MaxNewPairs
    exit $LASTEXITCODE
}
finally {
    Pop-Location
}
