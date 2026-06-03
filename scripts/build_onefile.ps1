param(
    [string]$SmokeOutput = "build\packaging-smoke-onefile"
)

$ErrorActionPreference = "Stop"

$root = Resolve-Path (Join-Path $PSScriptRoot "..")
Set-Location $root

Write-Host "[onefile] building dist\modbus-live-scan-onefile.exe"
uv --native-tls run --with pyinstaller pyinstaller --noconfirm --clean packaging/windows/modbus-live-scan-onefile.spec

$exe = Join-Path $root "dist\modbus-live-scan-onefile.exe"
if (-not (Test-Path -LiteralPath $exe)) {
    throw "Expected one-file executable was not created: $exe"
}

Write-Host "[onefile] smoke"
$smokePath = Join-Path $root $SmokeOutput
$first = Start-Process -FilePath $exe -ArgumentList @("--packaging-smoke", $smokePath) -Wait -PassThru -WindowStyle Hidden
if ($first.ExitCode -ne 0) {
    throw "One-file packaging smoke failed with exit code $($first.ExitCode)"
}

Write-Host "[onefile] ok $exe"
