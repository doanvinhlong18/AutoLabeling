[CmdletBinding()]
param([switch]$NoBeep, [ValidateRange(1,100)][int]$Workers = 20, [switch]$RecoverQualityStop, [switch]$FirstPass, [switch]$SecondPass, [switch]$ThinkingEnabled)
$ErrorActionPreference = 'Stop'
Push-Location -LiteralPath (Split-Path -Parent $PSScriptRoot)
try {
    $taskRoot = 'artifacts/catalog-hard5-remaining-2026-11-21'
    if ($SecondPass -and ($FirstPass -or $RecoverQualityStop)) { throw 'Choose only SecondPass for retry.' }
    if ($ThinkingEnabled -and -not $SecondPass) { throw 'ThinkingEnabled requires SecondPass.' }
    if ($SecondPass -and -not $ThinkingEnabled -and (Test-Path -LiteralPath (Join-Path $taskRoot 'pass-2/thinking-enabled/retry-plan.json'))) {
        Write-Host 'Using the existing THINKING ENABLED continuation and its checkpoint.' -ForegroundColor Yellow
        $ThinkingEnabled = $true
    }
    if ($SecondPass) {
        $taskRoot = Join-Path $taskRoot 'pass-2'
        if ($ThinkingEnabled) { $taskRoot = Join-Path $taskRoot 'thinking-enabled' }
        New-Item -ItemType Directory -Path $taskRoot -Force > $null
    }
    $taskLog = Join-Path $taskRoot ('terminal-' + (Get-Date -Format 'yyyyMMdd-HHmmss') + '.log')
    Write-Host "Resume: $Workers workers, checkpoint for selected pass; skip tasks already attempted in this pass." -ForegroundColor Cyan
    Write-Host "Live log: $taskLog"
    if (Test-Path -LiteralPath (Join-Path $taskRoot 'teacher-run/progress.json')) {
        $taskBefore = Get-Content -LiteralPath (Join-Path $taskRoot 'teacher-run/progress.json') -Raw | ConvertFrom-Json
        if ($taskBefore.remaining_unsent -eq 0 -and $taskBefore.phase -like 'completed*') {
            Write-Host 'THIS PASS ALREADY FINISHED: no unsent queries remain.' -ForegroundColor Yellow
            $taskQueue = if ($SecondPass) { 'remaining-errors.json' } else { 'second-pass-errors.json' }
            Write-Host "Saved errors: $taskRoot/$taskQueue"
            return
        }
    }
    if ($FirstPass) { Write-Host 'FIRST PASS: retain label and transient network errors for pass 2; continue unsent queries.' -ForegroundColor Yellow }
    if ($SecondPass) { Write-Host 'SECOND PASS: retry eligible failures once, separate budget; source uncertain requests excluded.' -ForegroundColor Yellow }
    $taskArguments = @('run','--locked','--group','semantic','--env-file','.env',
        'python','-u','scripts/run_hard_supervised.py','--resume','--workers',"$Workers")
    if ($RecoverQualityStop) { $taskArguments += '--recover-quality-stop' }
    if ($FirstPass) { $taskArguments += '--first-pass' }
    if ($SecondPass) {
        $taskArguments = @('run','--locked','--group','semantic','--env-file','.env',
            'python','-u','scripts/run_hard_second_pass.py','--resume','--workers',"$Workers")
        if ($ThinkingEnabled) { $taskArguments += '--thinking-enabled' }
    }
    & uv @taskArguments |
        Tee-Object -FilePath $taskLog |
        ForEach-Object {
            $taskLine = $_
            $taskData = $null
            try { $taskData = $taskLine | ConvertFrom-Json } catch { }
            if ($null -ne $taskData.progress) {
                $taskP = $taskData.progress
                $taskErrors = 0
                if ($taskP.attempts) {
                    $taskP.attempts.PSObject.Properties | Where-Object { $_.Name -notin @('accepted','in_flight') } | ForEach-Object { $taskErrors += [int]$_.Value }
                }
                Write-Host ('{0} | {1} | accepted={2} | unsent={3} | active={4} | errors={5} | wait={6}s | effective_workers={7} | stop={8}' -f
                    (Get-Date -Format 'HH:mm:ss'), $taskP.phase, $taskP.attempts.accepted,
                    $taskP.remaining_unsent, $taskP.in_flight, $taskErrors, $taskP.backoff_seconds, $taskP.effective_concurrency, $taskP.stop_reason)
            } elseif ($null -ne $taskData.export) {
                Write-Host ('Saved {0} groups / {1} pairs.' -f $taskData.export.training_groups,
                    $taskData.export.training_pairs) -ForegroundColor Cyan
            } else { Write-Host $taskLine }
        }
    $taskCode = $LASTEXITCODE
    if ($taskCode -eq 2) {
        Write-Host 'PAUSED: checkpoint saved.' -ForegroundColor Yellow
    } elseif ($taskCode -ne 0) {
        $taskReason = 'Check terminal log for supervisor or validation error.'
        try {
            $taskStatus = Get-Content -LiteralPath (Join-Path $taskRoot 'teacher-run/progress.json') -Raw | ConvertFrom-Json
            if ($taskStatus.stop_reason) { $taskReason = $taskStatus.stop_reason }
        } catch { }
        Write-Host "STOPPED WITH ERROR: $taskReason. Checkpoint retained. Log: $taskLog" -ForegroundColor Red
        if (-not $NoBeep) {
            try { 1..3 | ForEach-Object { [Console]::Beep(1000, 350) } } catch { }
        }
        throw 'Labeling stopped; see the error and log above.'
    } else {
        Write-Host 'FINISHED: results saved. Inspect export summary for unresolved and failed queries.' -ForegroundColor Green
    }
} finally {
    Pop-Location
}
