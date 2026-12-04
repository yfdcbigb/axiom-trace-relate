# Rebuild everything from the pinned set.mm commit (Windows PowerShell).
# Usage: powershell -ExecutionPolicy Bypass -File scripts/build_all.ps1 [-Python <path>]
param([string]$Python = "python")
$ErrorActionPreference = "Stop"
Set-Location (Split-Path -Parent $PSScriptRoot)

foreach ($step in @("fetch", "parse", "closure", "load", "verify")) {
    Write-Host "== axiomtrace $step"
    & $Python -m axiomtrace $step
    if ($LASTEXITCODE -ne 0) { throw "step '$step' failed (exit $LASTEXITCODE)" }
}
Write-Host "== done; see validation/report.md and data/meta.json"
