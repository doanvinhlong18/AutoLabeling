[CmdletBinding()]
param([ValidateRange(1,100)][int]$Workers=100,[switch]$Live,[switch]$NoBeep)
$ErrorActionPreference='Stop'
Push-Location -LiteralPath (Split-Path -Parent $PSScriptRoot)
try {
    $taskRoot='artifacts/labeling-consolidated-10k-2026-11-22'
    New-Item -ItemType Directory -Path $taskRoot -Force > $null
    $taskLog=Join-Path $taskRoot ('terminal-'+(Get-Date -Format 'yyyyMMdd-HHmmss')+'.log')
    $taskArgs=@('run','--locked','--group','semantic','--env-file','.env','python','-u',
        'scripts/run_consolidated_labeling.py','--workers',"$Workers")
    if ($Live) { $taskArgs+='--live' }
    Write-Host "Consolidated output: $taskRoot | log: $taskLog" -ForegroundColor Cyan
    & uv @taskArgs | Tee-Object -FilePath $taskLog | ForEach-Object {
        $taskLine=$_; $taskData=$null
        try { $taskData=$taskLine | ConvertFrom-Json } catch { }
        if ($null -ne $taskData.progress) {
            $taskP=$taskData.progress
            Write-Host ('{0} | {1} | accepted={2} | unsent={3} | active={4} | workers={5} | wait={6}s | stop={7}' -f
                (Get-Date -Format 'HH:mm:ss'),$taskP.phase,$taskP.attempts.accepted,
                $taskP.remaining_unsent,$taskP.in_flight,$taskP.effective_concurrency,
                $taskP.backoff_seconds,$taskP.stop_reason)
        } else { Write-Host $taskLine }
    }
    if ($LASTEXITCODE -ne 0) {
        Write-Host "STOPPED: checkpoint and results retained. See $taskLog" -ForegroundColor Red
        if (-not $NoBeep) { try { [Console]::Beep(1000,500) } catch { } }
        throw 'Consolidated labeling stopped.'
    }
    Write-Host "FINISHED: inspect $taskRoot/manifest.json" -ForegroundColor Green
} finally { Pop-Location }
