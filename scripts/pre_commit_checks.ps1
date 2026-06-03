param(
    [switch]$SkipOneFile
)

$ErrorActionPreference = "Stop"

$root = Resolve-Path (Join-Path $PSScriptRoot "..")
Set-Location $root

$env:QT_QPA_PLATFORM = "offscreen"
$env:PYTHONPATH = "src"

Write-Host "[pre-commit] ruff"
uv --native-tls run --all-extras ruff check src tests

Write-Host "[pre-commit] pytest"
uv --native-tls run --all-extras python -m pytest

Write-Host "[pre-commit] wheel"
uv --native-tls build --wheel

if (-not $SkipOneFile) {
    Write-Host "[pre-commit] one-file exe"
    & (Join-Path $PSScriptRoot "build_onefile.ps1")
}

Write-Host "[pre-commit] ok"
