[CmdletBinding()]
param(
    [ValidateSet('SonnetSonnet', 'SonnetOpus', 'HaikuSonnet')][string]$Pipeline = 'SonnetSonnet',
    [ValidateRange(1, 2)][int]$Round = 1,
    [switch]$Smoke,
    [switch]$Live,
    [string]$Index,
    [ValidateRange(1, 4)][int]$Workers = 4,
    [ValidateRange(1, 40)][int]$MaxNewPairs = 40
)
$ErrorActionPreference = 'Stop'
$optimizedProjectRoot = Split-Path -Parent $PSScriptRoot
$optimizedPipelineName = switch ($Pipeline) { 'SonnetSonnet' { 'sonnet-sonnet' } 'SonnetOpus' { 'sonnet-opus' } 'HaikuSonnet' { 'haiku-sonnet' } }
if ([string]::IsNullOrWhiteSpace($Index)) {
    $Index = if ($Pipeline -eq 'SonnetSonnet') { 'configs/annotation/sonnet_default_launches.v1.json' } else { 'configs/annotation/optimized40_minimal_launches.v3.json' }
}
$optimizedSuffix = if ($Smoke) { 'smoke' } else { "r$Round" }
$optimizedJob = "$optimizedPipelineName-$optimizedSuffix"
Push-Location -LiteralPath $optimizedProjectRoot
try {
    if (-not $Live) {
        & uv run --locked emlab optimized-preflight --index $Index --run-id $optimizedJob
        exit $LASTEXITCODE
    }
    $optimizedPairLimit = if ($Smoke) { [Math]::Min(2, $MaxNewPairs) } else { $MaxNewPairs }
    if (Test-Path -LiteralPath '.env' -PathType Leaf) {
        & uv run --env-file .env --locked emlab run-optimized40 --index $Index --run-id $optimizedJob --live --workers $Workers --max-new-pairs $optimizedPairLimit
    }
    else {
        & uv run --locked emlab run-optimized40 --index $Index --run-id $optimizedJob --live --workers $Workers --max-new-pairs $optimizedPairLimit
    }
    exit $LASTEXITCODE
}
finally { Pop-Location }
