[CmdletBinding()]
param(
    [switch]$Live,
    [switch]$Evaluate,
    [switch]$Status
)

$ErrorActionPreference = 'Stop'
if (($Live -and ($Evaluate -or $Status)) -or ($Evaluate -and $Status)) {
    throw 'Choose one of -Live, -Evaluate or -Status.'
}
Push-Location -LiteralPath (Split-Path -Parent $PSScriptRoot)
try {
    $pilotArgs = @('run', '--locked')
    if ($Live -and (Test-Path -LiteralPath '.env' -PathType Leaf)) {
        $pilotArgs += @('--env-file', '.env')
    }
    $pilotModule = if ($Live -or $Status) { 'entity_matching.pilot_live' } else { 'entity_matching.development_pilot' }
    $pilotArgs += @('python', '-X', 'utf8', '-m', $pilotModule)
    if ($Evaluate) { $pilotArgs += '--evaluate' }
    if ($Status) { $pilotArgs += '--status' }
    & uv @pilotArgs
    exit $LASTEXITCODE
}
finally { Pop-Location }
