[CmdletBinding()]
param(
    [switch]$Live,
    [switch]$Continue
)

$ErrorActionPreference = 'Stop'
if ($Continue -and -not $Live) { throw 'Use -Continue together with -Live.' }
Push-Location -LiteralPath (Split-Path -Parent $PSScriptRoot)
try {
    $waveArgs = @('run', '--locked')
    if ($Live -and (Test-Path -LiteralPath '.env' -PathType Leaf)) {
        $waveArgs += @('--env-file', '.env')
    }
    $waveArgs += @('python', '-X', 'utf8', '-m', 'entity_matching.silver_wave')
    if ($Live) { $waveArgs += '--live' }
    if ($Continue) { $waveArgs += '--continue' }
    & uv @waveArgs
    exit $LASTEXITCODE
}
finally { Pop-Location }
