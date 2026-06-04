param(
    [Parameter(Mandatory = $true)]
    [string] $FilePath,

    [string] $TimestampUrl = $env:WINDOWS_SIGNING_TIMESTAMP_URL
)

$ErrorActionPreference = "Stop"

if ([string]::IsNullOrWhiteSpace($TimestampUrl)) {
    $TimestampUrl = "http://timestamp.digicert.com"
}

$certBase64 = $env:WINDOWS_SIGNING_CERT_PFX_BASE64
$certPassword = $env:WINDOWS_SIGNING_CERT_PASSWORD

if ([string]::IsNullOrWhiteSpace($certBase64)) {
    throw "Missing WINDOWS_SIGNING_CERT_PFX_BASE64 secret."
}

if ([string]::IsNullOrWhiteSpace($certPassword)) {
    throw "Missing WINDOWS_SIGNING_CERT_PASSWORD secret."
}

if (-not (Test-Path -LiteralPath $FilePath)) {
    throw "Signing target not found: $FilePath"
}

$resolvedFilePath = (Resolve-Path -LiteralPath $FilePath).Path
$programFilesX86 = ${env:ProgramFiles(x86)}

if ([string]::IsNullOrWhiteSpace($programFilesX86)) {
    throw "ProgramFiles(x86) is unavailable; cannot locate Windows SDK SignTool."
}

$kitsRoot = Join-Path $programFilesX86 "Windows Kits\10\bin"
$signtool = Get-ChildItem -Path $kitsRoot -Recurse -Filter signtool.exe -ErrorAction SilentlyContinue |
    Where-Object { $_.FullName -match "\\x64\\signtool\.exe$" } |
    Sort-Object FullName -Descending |
    Select-Object -First 1

if ($null -eq $signtool) {
    throw "SignTool.exe not found under $kitsRoot."
}

$tempRoot = $env:RUNNER_TEMP
if ([string]::IsNullOrWhiteSpace($tempRoot)) {
    $tempRoot = [System.IO.Path]::GetTempPath()
}

$certPath = Join-Path $tempRoot ("modbus-live-scan-signing-{0}.pfx" -f ([System.Guid]::NewGuid().ToString("N")))

try {
    [System.IO.File]::WriteAllBytes($certPath, [Convert]::FromBase64String($certBase64))

    & $signtool.FullName sign /fd SHA256 /tr $TimestampUrl /td SHA256 /f $certPath /p $certPassword $resolvedFilePath
    if ($LASTEXITCODE -ne 0) {
        throw "SignTool signing failed with exit code $LASTEXITCODE."
    }

    & $signtool.FullName verify /pa /v $resolvedFilePath
    if ($LASTEXITCODE -ne 0) {
        throw "SignTool verification failed with exit code $LASTEXITCODE."
    }
}
finally {
    if (Test-Path -LiteralPath $certPath) {
        Remove-Item -LiteralPath $certPath -Force -ErrorAction SilentlyContinue
    }
}
