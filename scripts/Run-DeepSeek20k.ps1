[CmdletBinding()]
param(
    [switch]$Prepare,
    [switch]$Live,
    [switch]$Stop,
    [switch]$ClearStop,
    [switch]$Export
)

& (Join-Path $PSScriptRoot 'Run-DeepSeek10k.ps1') -Wave 20k @PSBoundParameters
exit $LASTEXITCODE
