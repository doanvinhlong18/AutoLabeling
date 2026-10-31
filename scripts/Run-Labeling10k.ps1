[CmdletBinding()]
param(
    [switch]$Live,
    [switch]$RecoverProviderFailures,
    [switch]$Stop,
    [switch]$ClearStop,
    [ValidateRange(0, 10000)][int]$MaxNewPairs = 0,
    [string]$Launch = 'configs/annotation/labeling_job_active.v1.json'
)
$ErrorActionPreference = 'Stop'
$labelingProjectRoot = Split-Path -Parent $PSScriptRoot
Push-Location -LiteralPath $labelingProjectRoot
try {
    $labelingLaunch = Get-Content -Raw -LiteralPath $Launch | ConvertFrom-Json
    if ($labelingLaunch.schema_version -ne 'candidate_labeling_job_launch.v1' -or $labelingLaunch.manifest_sha256 -notmatch '^[a-f0-9]{64}$') {
        throw 'Invalid pinned labeling launch.'
    }
    if ($Stop -and $Live) { throw 'Use either -Stop or -Live.' }
    $labelingArgs = @('run', '--locked')
    if ($Live -and (Test-Path -LiteralPath '.env' -PathType Leaf)) {
        $labelingArgs += @('--env-file', '.env')
    }
    $labelingCommand = if ($Stop) { 'stop-labeling-job' } else { 'run-labeling-job' }
    $labelingArgs += @('emlab', $labelingCommand, '--job', [string]$labelingLaunch.job_directory, '--manifest-pin', [string]$labelingLaunch.manifest_sha256)
    if ($Live) {
        $labelingArgs += '--live'
        if ($RecoverProviderFailures) { $labelingArgs += '--recover-provider-failures' }
        if ($ClearStop) { $labelingArgs += '--clear-stop' }
        if ($MaxNewPairs -gt 0) { $labelingArgs += @('--max-new-pairs', [string]$MaxNewPairs) }
        Write-Host 'Checkpoint preserved. Only pending pairs run; provider recovery is opt-in and bounded.'
    }
    & uv @labelingArgs
    exit $LASTEXITCODE
}
finally { Pop-Location }
