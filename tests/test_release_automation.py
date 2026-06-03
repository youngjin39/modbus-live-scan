import hashlib
import shutil
import subprocess
import sys
from pathlib import Path

import pytest


def test_ci_workflow_runs_quality_gate_and_uploads_windows_artifacts():
    source = Path(".github/workflows/ci.yml").read_text(encoding="utf-8")

    assert (
        "pull_request:" in source,
        "branches:" in source and "- main" in source,
        "python -m ruff check src tests" in source,
        "python -m pytest" in source,
        "uv --native-tls build --wheel" in source,
        "scripts\\build_onefile.ps1" in source or "scripts/build_onefile.ps1" in source,
        "-StrictSmoke" in source,
        "scripts\\create_release_artifacts.ps1" in source
        or "scripts/create_release_artifacts.ps1" in source,
        "dist/SHA256SUMS.txt" in source,
    ) == (True, True, True, True, True, True, True, True, True)


def test_release_workflow_publishes_tagged_prerelease_with_checksums():
    source = Path(".github/workflows/release.yml").read_text(encoding="utf-8")

    assert (
        '"v*.*.*"' in source,
        "contents: write" in source,
        "-StrictOneFileSmoke" in source,
        "scripts\\pre_commit_checks.ps1" in source or "scripts/pre_commit_checks.ps1" in source,
        "scripts\\create_release_artifacts.ps1" in source
        or "scripts/create_release_artifacts.ps1" in source,
        "softprops/action-gh-release@v2" in source,
        "target_commitish: ${{ github.sha }}" in source,
        "prerelease: true" in source,
        "body_path: ${{ env.RELEASE_NOTES }}" in source,
        "dist/SHA256SUMS.txt" in source,
    ) == (True, True, True, True, True, True, True, True, True, True)


def test_release_artifact_script_creates_versioned_exe_and_checksums(tmp_path):
    if sys.platform != "win32":
        pytest.skip("PowerShell release artifact script is verified on Windows.")

    powershell = shutil.which("powershell") or shutil.which("pwsh")
    if powershell is None:
        pytest.skip("PowerShell is not available.")

    dist = tmp_path / "dist"
    dist.mkdir()
    source_exe = dist / "modbus-live-scan-onefile.exe"
    wheel = dist / "modbus_live_scan-0.1.1-py3-none-any.whl"
    stale_wheel = dist / "modbus_live_scan-0.1.0-py3-none-any.whl"
    source_exe.write_bytes(b"fake exe bytes")
    wheel.write_bytes(b"fake wheel bytes")
    stale_wheel.write_bytes(b"stale wheel bytes")

    subprocess.run(
        [
            powershell,
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(Path("scripts/create_release_artifacts.ps1")),
            "-Version",
            "v0.1.1",
            "-DistPath",
            str(dist),
        ],
        check=True,
        capture_output=True,
        text=True,
    )

    release_exe = dist / "modbus-live-scan-v0.1.1-windows-x64.exe"
    checksum_lines = (dist / "SHA256SUMS.txt").read_text(encoding="utf-8").splitlines()

    assert release_exe.read_bytes() == b"fake exe bytes"
    assert (
        f"{hashlib.sha256(b'fake exe bytes').hexdigest()}  {release_exe.name}" in checksum_lines
    )
    assert f"{hashlib.sha256(b'fake wheel bytes').hexdigest()}  {wheel.name}" in checksum_lines
    assert stale_wheel.name not in "\n".join(checksum_lines)


def test_release_scripts_check_native_command_exit_codes():
    pre_commit = Path("scripts/pre_commit_checks.ps1").read_text(encoding="utf-8")
    build_onefile = Path("scripts/build_onefile.ps1").read_text(encoding="utf-8")

    assert (
        "Invoke-CheckedNative" in pre_commit,
        "StrictOneFileSmoke" in pre_commit,
        "python -m ruff check src tests" in pre_commit,
        "uv --native-tls build --wheel" in pre_commit,
        "python -m PyInstaller" in build_onefile,
        "StrictSmoke" in build_onefile,
        "packaging-smoke fallback" in build_onefile,
        "PyInstaller build failed" in build_onefile,
    ) == (True, True, True, True, True, True, True, True)


def test_release_docs_state_hardware_validation_boundary():
    process = Path("docs/release/release-process.md").read_text(encoding="utf-8")
    notes = Path("docs/release/v0.1.1.md").read_text(encoding="utf-8")

    assert (
        "hardware validation" in process.lower(),
        "SHA256SUMS.txt" in process,
        "git tag v0.1.1" in process,
        "software-verified prerelease" in notes,
        "modbus-live-scan-v0.1.1-windows-x64.exe" in notes,
    ) == (True, True, True, True, True)
