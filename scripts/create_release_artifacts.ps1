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

$artifactFiles = @($releaseExe)
$artifactFiles += Get-ChildItem -LiteralPath $dist -Filter "*.whl" -File | ForEach-Object {
    $_.FullName
}

if ($artifactFiles.Count -lt 2) {
    throw "Expected at least one wheel alongside the Windows executable in $dist"
}

$checksumPath = Join-Path $dist "SHA256SUMS.txt"
$checksumLines = foreach ($file in $artifactFiles | Sort-Object) {
    $hash = Get-FileHash -Algorithm SHA256 -LiteralPath $file
    "$($hash.Hash.ToLowerInvariant())  $(Split-Path -Leaf $file)"
}

$utf8NoBom = New-Object System.Text.UTF8Encoding($false)
[System.IO.File]::WriteAllLines($checksumPath, [string[]]$checksumLines, $utf8NoBom)
Write-Host "[release] wrote $releaseExe"
Write-Host "[release] wrote $checksumPath"
