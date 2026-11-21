[CmdletBinding()]
param(
    [string]$BaseDirectory = 'artifacts/catalog-roundtrip-labeling-10k-2026-11-21',
    [string]$OutputDirectory = 'artifacts/catalog-hard5-remaining-2026-11-21',
    [switch]$Live,
    [switch]$Resume,
    [int]$MaxCalls = 0
)
$ErrorActionPreference = 'Stop'
Push-Location -LiteralPath (Split-Path -Parent $PSScriptRoot)
$taskKeepAwake = $false
try {
    if (-not ('HardSelectionKeepAwake' -as [type])) {
        Add-Type -TypeDefinition @'
using System.Runtime.InteropServices;
public static class HardSelectionKeepAwake {
    [DllImport("kernel32.dll")]
    public static extern uint SetThreadExecutionState(uint flags);
}
'@
    }
    if ([HardSelectionKeepAwake]::SetThreadExecutionState([uint32]2147483649) -eq 0) {
        throw 'Could not prevent idle sleep for hard selection.'
    }
    $taskKeepAwake = $true
    & uv run --locked --group semantic emlab catalog-choice prepare-hard-campaign $BaseDirectory $OutputDirectory
    if ($LASTEXITCODE -ne 0) { throw 'Hard preparation failed verification; no new labeling calls sent.' }
    if ($Live) {
        $taskTeacherArgs = @('run','--locked','--group','semantic','--env-file','.env',
            'emlab','catalog-choice','run-hard-campaign',$OutputDirectory,'--live')
        if ($Resume) { $taskTeacherArgs += '--resume' }
        if ($MaxCalls -gt 0) { $taskTeacherArgs += @('--max-calls',"$MaxCalls") }
        Write-Output 'Starting teacher-selected five from ten; remaining durable budget and 20 workers.'
        & uv @taskTeacherArgs
        if ($LASTEXITCODE -ne 0) { throw 'Hard labeling stopped; checkpoint and partial exports preserved.' }
    }
} finally {
    if ($taskKeepAwake) {
        [void][HardSelectionKeepAwake]::SetThreadExecutionState([uint32]2147483648)
    }
    Pop-Location
}
