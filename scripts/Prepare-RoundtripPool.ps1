[CmdletBinding()]
param(
    [ValidateSet('all', 'forward', 'reverse')][string]$Stage = 'all',
    [string]$Output = 'artifacts/catalog-roundtrip-pool-100k-2026-11-21',
    [string]$RuntimeConfig = 'configs/experiments/catalog_roundtrip_runtime.v3.json',
    [switch]$AllowSleep
)
$ErrorActionPreference = 'Stop'
Push-Location (Split-Path -Parent $PSScriptRoot)
$taskKeepAwake = $false
try {
    if (-not $AllowSleep) {
        if (-not ('RoundtripPoolKeepAwake' -as [type])) {
            Add-Type -TypeDefinition @'
using System.Runtime.InteropServices;
public static class RoundtripPoolKeepAwake {
    [DllImport("kernel32.dll")]
    public static extern uint SetThreadExecutionState(uint flags);
}
'@
        }
        if ([RoundtripPoolKeepAwake]::SetThreadExecutionState([uint32]2147483649) -eq 0) {
            throw 'Could not prevent idle sleep for pool preparation.'
        }
        $taskKeepAwake = $true
        Write-Host 'Pool preparation: preventing idle sleep while this script runs.'
    }
    & uv run --locked --group semantic emlab catalog-choice prepare-roundtrip-pool `
        data/representatives/runs/pilot-v2-500k-50k-fixed $Output `
        --snapshot-dir data/baseline/real_catalog_v0_published `
        --index-dir data/indexes/catalog_hybrid_v1 `
        --config configs/experiments/catalog_roundtrip_pool.v1.json `
        --runtime-config $RuntimeConfig --stage $Stage
    if ($LASTEXITCODE -ne 0) { throw "Pool preparation stopped (exit $LASTEXITCODE); checkpoint retained." }
} finally {
    if ($taskKeepAwake) {
        [void][RoundtripPoolKeepAwake]::SetThreadExecutionState([uint32]2147483648)
    }
    Pop-Location
}
