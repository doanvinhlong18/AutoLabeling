[CmdletBinding()]
param(
    [string]$PoolDirectory = 'artifacts/catalog-roundtrip-pool-100k-2026-11-21',
    [string]$OutputDirectory = 'artifacts/catalog-roundtrip-labeling-10k-2026-11-21',
    [string]$StartBefore = '',
    [switch]$WaitForPool,
    [switch]$Live
)
$ErrorActionPreference = 'Stop'
Push-Location -LiteralPath (Split-Path -Parent $PSScriptRoot)
$taskKeepAwake = $false
try {
    if (-not ('RoundtripLabelingKeepAwake' -as [type])) {
        Add-Type -TypeDefinition @'
using System.Runtime.InteropServices;
public static class RoundtripLabelingKeepAwake {
    [DllImport("kernel32.dll")]
    public static extern uint SetThreadExecutionState(uint flags);
}
'@
    }
    if ([RoundtripLabelingKeepAwake]::SetThreadExecutionState([uint32]2147483649) -eq 0) {
        throw 'Could not prevent idle sleep for the labeling chain.'
    }
    $taskKeepAwake = $true
    if ($Live -and -not (Test-Path -LiteralPath '.env' -PathType Leaf)) {
        throw 'Live mode requires the configured .env file.'
    }
    $manifestPath = Join-Path $PoolDirectory 'manifest.json'
    $taskStartDeadline = if ($StartBefore) {
        [DateTimeOffset]::Parse($StartBefore, [System.Globalization.CultureInfo]::InvariantCulture)
    } else { $null }
    $taskWaitCounter = 0
    while (-not (Test-Path -LiteralPath $manifestPath -PathType Leaf)) {
        if (-not $WaitForPool) { throw 'The complete pool manifest is required.' }
        if ($taskStartDeadline -and [DateTimeOffset]::UtcNow -gt $taskStartDeadline) {
            throw 'Automatic labeling start window expired; no labeling calls sent.'
        }
        $taskPoolProcesses = @(Get-CimInstance Win32_Process | Where-Object {
            $_.Name -eq 'python.exe' -and $_.CommandLine -match '(?:^|\s)prepare-roundtrip-pool(?:\s|$)'
        })
        if ($taskPoolProcesses.Count -eq 0) {
            # Recheck after the process lookup to avoid a completion/exit race.
            if (Test-Path -LiteralPath $manifestPath -PathType Leaf) { break }
            throw 'Pool preparation exited without a complete release; no labeling calls sent.'
        }
        if ($taskWaitCounter % 10 -eq 0) {
            Write-Output 'Waiting for the complete pool release; no labeling calls sent.'
        }
        $taskWaitCounter++
        Start-Sleep -Seconds 30
    }
    if ($taskStartDeadline -and [DateTimeOffset]::UtcNow -gt $taskStartDeadline) {
        throw 'Automatic labeling start window expired; no labeling calls sent.'
    }
    $policyPath = 'configs/annotation/catalog_choice_vthh_pilot.v1.json'
    $selectionConfig = 'configs/annotation/catalog_roundtrip_labeling.v1.json'
    & uv run --locked --group semantic emlab catalog-choice prepare-pool-labeling `
        $PoolDirectory $OutputDirectory --snapshot-dir data/baseline/real_catalog_v0_published `
        --policy $policyPath --config $selectionConfig
    if ($LASTEXITCODE -ne 0) { throw 'Pool selection failed validation; no labeling calls sent.' }
    if ($Live) {
        Write-Output 'Starting or resuming the selected 10000 groups: DeepSeek, 20 workers, capped durable calls.'
        & uv run --locked --group semantic --env-file .env emlab catalog-choice run-pool-labeling `
            $OutputDirectory --policy $policyPath --config $selectionConfig --live
        if ($LASTEXITCODE -ne 0) { throw 'Labeling stopped; inspect the durable checkpoint before recovery.' }
    }
} finally {
    if ($taskKeepAwake) {
        [void][RoundtripLabelingKeepAwake]::SetThreadExecutionState([uint32]2147483648)
    }
    Pop-Location
}
