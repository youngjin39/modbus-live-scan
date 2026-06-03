param(
    [string]$Version = "dev",
    [string]$DistPath = "dist"
)

$ErrorActionPreference = "Stop"

$root = Resolve-Path (Join-Path $PSScriptRoot "..")
Set-Location $root

if ([System.IO.Path]::IsPathRooted($DistPath)) {
    $dist = $DistPath
} else {
    $dist = Join-Path $root $DistPath
}

if (-not (Test-Path -LiteralPath $dist)) {
    throw "Distribution directory does not exist: $dist"
}

$sourceExe = Join-Path $dist "modbus-live-scan-onefile.exe"
if (-not (Test-Path -LiteralPath $sourceExe)) {
    throw "Expected one-file executable does not exist: $sourceExe"
}

$safeVersion = $Version.Trim()
if ([string]::IsNullOrWhiteSpace($safeVersion)) {
    $safeVersion = "dev"
}

$releaseExe = Join-Path $dist "modbus-live-scan-$safeVersion-windows-x64.exe"
Copy-Item -LiteralPath $sourceExe -Destination $releaseExe -Force

$pyproject = Get-Content -LiteralPath (Join-Path $root "pyproject.toml") -Raw
$projectVersionMatch = [regex]::Match($pyproject, '(?m)^version\s*=\s*"([^"]+)"')
if (-not $projectVersionMatch.Success) {
    throw "Could not read project version from pyproject.toml"
}
$projectVersion = $projectVersionMatch.Groups[1].Value

$artifactFiles = @($releaseExe)
$artifactFiles += Get-ChildItem -LiteralPath $dist -Filter "modbus_live_scan-$projectVersion-*.whl" -File | ForEach-Object {
    $_.FullName
}

if ($artifactFiles.Count -lt 2) {
    throw "Expected a modbus_live_scan-$projectVersion wheel alongside the Windows executable in $dist"
}

$checksumPath = Join-Path $dist "SHA256SUMS.txt"
$checksumLines = foreach ($file in $artifactFiles | Sort-Object) {
    $stream = [System.IO.File]::OpenRead($file)
    $sha256 = $null
    try {
        $sha256 = [System.Security.Cryptography.SHA256]::Create()
        $hashBytes = $sha256.ComputeHash($stream)
        $hash = -join ($hashBytes | ForEach-Object { $_.ToString("x2") })
    } finally {
        if ($null -ne $sha256) {
            $sha256.Dispose()
        }
        $stream.Dispose()
    }
    "$hash  $(Split-Path -Leaf $file)"
}

$utf8NoBom = New-Object System.Text.UTF8Encoding($false)
[System.IO.File]::WriteAllLines($checksumPath, [string[]]$checksumLines, $utf8NoBom)
Write-Host "[release] wrote $releaseExe"
Write-Host "[release] wrote $checksumPath"
