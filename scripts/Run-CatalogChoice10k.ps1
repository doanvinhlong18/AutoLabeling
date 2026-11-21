[CmdletBinding()]
param(
    [switch]$Prepare,
    [switch]$Live,
    [switch]$Overnight,
    [switch]$Balanced,
    [string]$OutputDirectory = '',
    [string]$SourceDirectory = 'artifacts/catalog-choice-10k-2026-11-20'
)

$ErrorActionPreference = 'Stop'
if (-not ($Prepare -or $Live)) {
    throw 'Choose -Prepare, -Live, or both.'
}
Push-Location -LiteralPath (Split-Path -Parent $PSScriptRoot)
try {
    $keepAwake = $false
    if (-not $OutputDirectory) {
        $OutputDirectory = if ($Balanced) { 'artifacts/catalog-choice-10k-balanced-2026-11-20' } else { 'artifacts/catalog-choice-10k-2026-11-20' }
    }
    $policyPath = 'configs/annotation/catalog_choice_vthh_pilot.v1.json'
    $readyPath = Join-Path $OutputDirectory 'ready.json'
    $batchPath = Join-Path $OutputDirectory 'batch.json'
    $teacherDirectory = Join-Path $OutputDirectory 'teacher-run'
    if ($Live -and -not (Test-Path -LiteralPath '.env' -PathType Leaf)) {
        throw 'Live mode requires the configured .env file.'
    }
    if ($Overnight) {
        if (-not ('CatalogChoiceKeepAwake' -as [type])) {
            Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
public static class CatalogChoiceKeepAwake {
    [DllImport("kernel32.dll")]
    public static extern uint SetThreadExecutionState(uint flags);
}
'@
        }
        if ([CatalogChoiceKeepAwake]::SetThreadExecutionState([uint32]2147483649) -eq 0) {
            throw 'Could not prevent idle sleep for this overnight session.'
        }
        $keepAwake = $true
        Write-Host 'Overnight mode: idle sleep prevented while this script runs.'
    }
    if ($Prepare -and -not (Test-Path -LiteralPath $readyPath -PathType Leaf)) {
        Write-Host 'Preparing queries locally. Progress is recorded in the output directory; no labeling API calls yet.'
        if ($Balanced) {
            & uv run --locked --group semantic emlab catalog-choice prepare-continuation `
                $SourceDirectory data/representatives/runs/pilot-v2-500k-50k-fixed $OutputDirectory `
                --snapshot-dir data/baseline/real_catalog_v0_published `
                --index-dir data/indexes/catalog_hybrid_v1 --policy $policyPath --target-total 10000
        }
        else {
            & uv run --locked --group semantic emlab catalog-choice prepare-pilot `
                data/representatives/runs/pilot-v2-500k-50k-fixed $OutputDirectory `
                --snapshot-dir data/baseline/real_catalog_v0_published `
                --index-dir data/indexes/catalog_hybrid_v1 --policy $policyPath --limit 10000
        }
        if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    }
    if (-not (Test-Path -LiteralPath $readyPath -PathType Leaf) -or
        -not (Test-Path -LiteralPath $batchPath -PathType Leaf)) {
        throw 'Prepared batch is incomplete. Run -Prepare with a fresh output directory.'
    }
    $ready = Get-Content -LiteralPath $readyPath -Raw -Encoding UTF8 | ConvertFrom-Json
    if ($Balanced) {
        $continuation = Get-Content -LiteralPath (Join-Path $OutputDirectory 'continuation.json') -Raw -Encoding UTF8 | ConvertFrom-Json
        if ($continuation.source.target_total_calls -ne 10000 -or
            $continuation.source.new_call_budget -ne $ready.tasks -or
            $continuation.source.source_attempts + $ready.tasks -ne 10000) {
            throw 'Continuation must preserve the total budget of 10000 attempts.'
        }
        Write-Host "Pilot credited: $($continuation.source.source_attempts); new queries: $($ready.tasks); combined budget: 10000."
    }
    elseif ($ready.tasks -ne 10000) {
        throw 'This launcher requires exactly 10000 prepared queries.'
    }
    if ($Live) {
        $teacherArgs = @(
            'run', '--locked', '--group', 'semantic', '--env-file', '.env',
            'emlab', 'catalog-choice', 'run-teacher', $batchPath, $teacherDirectory,
            '--policy', $policyPath, '--provider', 'deepseek', '--concurrency', '20',
            '--max-calls', '10000', '--call-budget', '10000',
            '--max-output-tokens', '16384', '--live'
        )
        if ($Balanced) {
            $teacherArgs = @(
                'run', '--locked', '--group', 'semantic', '--env-file', '.env',
                'emlab', 'catalog-choice', 'run-continuation', $OutputDirectory,
                '--policy', $policyPath, '--live'
            )
        }
        if ($Overnight) {
            if (-not $Balanced) { $teacherArgs += '--overnight' }
            Write-Host 'Bounded transient recovery enabled; attempted queries are not replayed.'
        }
        Write-Host 'Starting or resuming DeepSeek: 20 workers; durable call budget enforced.'
        Write-Host "Progress file: $teacherDirectory/progress.json"
        & uv @teacherArgs
        exit $LASTEXITCODE
    }
    Write-Output "Prepared $($ready.tasks) new queries. No API calls were sent."
}
finally {
    if ($keepAwake) {
        [void][CatalogChoiceKeepAwake]::SetThreadExecutionState([uint32]2147483648)
    }
    Pop-Location
}
