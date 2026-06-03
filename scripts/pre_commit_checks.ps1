param(
    [switch]$SkipOneFile,
    [switch]$StrictOneFileSmoke
)

$ErrorActionPreference = "Stop"

$root = Resolve-Path (Join-Path $PSScriptRoot "..")
Set-Location $root

function Invoke-CheckedNative {
    param(
        [string]$Name,
        [scriptblock]$Command
    )

    & $Command
    if ($LASTEXITCODE -ne 0) {
        throw "$Name failed with exit code $LASTEXITCODE"
    }
}

$env:QT_QPA_PLATFORM = "offscreen"
$env:PYTHONPATH = "src"

Write-Host "[pre-commit] ruff"
Invoke-CheckedNative "ruff" {
    uv --native-tls run --all-extras python -m ruff check src tests
}

Write-Host "[pre-commit] pytest"
Invoke-CheckedNative "pytest" {
    uv --native-tls run --all-extras python -m pytest
}

Write-Host "[pre-commit] wheel"
Invoke-CheckedNative "wheel build" {
    uv --native-tls build --wheel
}

if (-not $SkipOneFile) {
    Write-Host "[pre-commit] one-file exe"
    $oneFileArgs = @()
    if ($StrictOneFileSmoke) {
        $oneFileArgs += "-StrictSmoke"
    }
    & (Join-Path $PSScriptRoot "build_onefile.ps1") @oneFileArgs
}

Write-Host "[pre-commit] ok"
