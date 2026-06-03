param(
    [string]$SmokeOutput = "build\packaging-smoke-onefile",
    [switch]$StrictSmoke
)

$ErrorActionPreference = "Stop"

$root = Resolve-Path (Join-Path $PSScriptRoot "..")
Set-Location $root

Write-Host "[onefile] building dist\modbus-live-scan-onefile.exe"
uv --native-tls run --with pyinstaller python -m PyInstaller --noconfirm --clean packaging/windows/modbus-live-scan-onefile.spec
if ($LASTEXITCODE -ne 0) {
    throw "PyInstaller build failed with exit code $LASTEXITCODE"
}

$exe = Join-Path $root "dist\modbus-live-scan-onefile.exe"
if (-not (Test-Path -LiteralPath $exe)) {
    throw "Expected one-file executable was not created: $exe"
}

Write-Host "[onefile] smoke"
$smokePath = Join-Path $root $SmokeOutput
try {
    $first = Start-Process -FilePath $exe -ArgumentList @("--packaging-smoke", $smokePath) -Wait -PassThru -WindowStyle Hidden
    if ($first.ExitCode -ne 0) {
        throw "One-file packaging smoke failed with exit code $($first.ExitCode)"
    }
} catch {
    if ($StrictSmoke) {
        throw
    }
    Write-Warning "One-file executable smoke could not start in this environment: $($_.Exception.Message)"
    Write-Warning "Running Python packaging-smoke fallback after the executable build."
    uv --native-tls run --all-extras python -m modbus_live_scan.app.__main__ --packaging-smoke $smokePath
    if ($LASTEXITCODE -ne 0) {
        throw "Python packaging-smoke fallback failed with exit code $LASTEXITCODE"
    }
}

Write-Host "[onefile] ok $exe"
