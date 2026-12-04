# Rebuild everything from the pinned set.mm commit (Windows PowerShell).
#   fetch -> parse -> closure -> embed -> load (store + full-text/vector indexes) -> verify
# `embed` reuses .cache/embeddings-<model>-<sha8>.npy and only embeds changed texts;
# the first run downloads the model (~65 MB) into .cache/fastembed/.
# Usage: powershell -ExecutionPolicy Bypass -File scripts/build_all.ps1 [-Python <path>]
param([string]$Python = "python")
$ErrorActionPreference = "Stop"
Set-Location (Split-Path -Parent $PSScriptRoot)
$start = Get-Date
foreach ($step in @("fetch", "parse", "closure", "embed", "load", "verify")) {
    Write-Host "== axiomtrace $step"
    $t0 = Get-Date
    & $Python -m axiomtrace $step
    if ($LASTEXITCODE -ne 0) { throw "step '$step' failed (exit $LASTEXITCODE)" }
    Write-Host ("== {0} done in {1:N0} s" -f $step, ((Get-Date) - $t0).TotalSeconds)
}
Write-Host ("== done in {0:N0} s; see validation/report.md and data/meta.json" -f ((Get-Date) - $start).TotalSeconds)
