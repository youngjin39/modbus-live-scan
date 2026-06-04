from pathlib import Path

SIGNING_SCRIPT_PATH = Path("scripts/sign_windows_bundle.ps1")


def test_signing_script_should_require_certificate_secrets_and_target_file():
    source = _script_source()

    assert (
        "param(" in source,
        "[Parameter(Mandatory = $true)]" in source,
        "$FilePath" in source,
        "$env:WINDOWS_SIGNING_CERT_PFX_BASE64" in source,
        "$env:WINDOWS_SIGNING_CERT_PASSWORD" in source,
        "Missing WINDOWS_SIGNING_CERT_PFX_BASE64 secret." in source,
        "Missing WINDOWS_SIGNING_CERT_PASSWORD secret." in source,
        "Test-Path -LiteralPath $FilePath" in source,
    ) == (True, True, True, True, True, True, True, True)


def test_signing_script_should_timestamp_sign_and_verify_with_sha256():
    source = _script_source()

    assert (
        "signtool.exe" in source,
        " sign " in source,
        "/fd SHA256" in source,
        "/tr $TimestampUrl" in source,
        "/td SHA256" in source,
        "/f $certPath" in source,
        "/p $certPassword" in source,
        " verify " in source,
        "/pa" in source,
        "/v" in source,
        "SignTool verification failed" in source,
    ) == (True, True, True, True, True, True, True, True, True, True, True)


def test_signing_script_should_clean_temporary_certificate_without_echoing_secrets():
    source = _script_source()

    assert (
        "[Convert]::FromBase64String($certBase64)" in source,
        "$env:RUNNER_TEMP" in source,
        "Remove-Item -LiteralPath $certPath" in source,
        "Write-Host $certBase64" not in source,
        "Write-Host $certPassword" not in source,
        "Write-Output $certBase64" not in source,
        "Write-Output $certPassword" not in source,
    ) == (True, True, True, True, True, True, True)


def test_signing_script_should_default_to_stable_timestamp_url():
    source = _script_source()

    assert (
        "$env:WINDOWS_SIGNING_TIMESTAMP_URL" in source,
        "http://timestamp.digicert.com" in source,
    ) == (True, True)


def _script_source() -> str:
    return SIGNING_SCRIPT_PATH.read_text(encoding="utf-8").replace("\\", "/")
