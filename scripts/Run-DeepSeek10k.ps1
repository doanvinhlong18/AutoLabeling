[CmdletBinding()]
param(
    [switch]$Prepare,
    [switch]$Live,
    [switch]$Continue,
    [switch]$Stop,
    [switch]$ClearStop,
    [switch]$Export,
    [ValidateSet('10k', '20k')]
    [string]$Wave = '10k'
)

$ErrorActionPreference = 'Stop'
Push-Location -LiteralPath (Split-Path -Parent $PSScriptRoot)
try {
    $waveArgs = @('run', '--locked')
    if ($Live -and (Test-Path -LiteralPath '.env' -PathType Leaf)) {
        $waveArgs += @('--env-file', '.env')
    }
    $waveArgs += @('python', '-X', 'utf8', '-m', 'entity_matching.deepseek_wave', '--wave', $Wave)
    if ($Prepare) { $waveArgs += '--prepare' }
    if ($Live) { $waveArgs += '--live' }
    if ($Continue) { $waveArgs += '--continue' }
    if ($Stop) { $waveArgs += '--stop' }
    if ($ClearStop) { $waveArgs += '--clear-stop' }
    if ($Export) { $waveArgs += '--export' }
    & uv @waveArgs
    exit $LASTEXITCODE
}
finally { Pop-Location }
