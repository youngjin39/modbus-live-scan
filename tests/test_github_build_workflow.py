from pathlib import Path

BUILD_WORKFLOW_PATH = Path(".github/workflows/build.yml")


def test_build_workflow_should_run_on_push_pr_and_manual_dispatch():
    source = _workflow_source()

    assert (
        "name: build" in source,
        "on:" in source,
        "push:" in source,
        "pull_request:" in source,
        "workflow_dispatch:" in source,
        "branches:" in source,
        "main" in source,
        "codex/**" in source,
    ) == (True, True, True, True, True, True, True, True)


def test_build_workflow_should_execute_tests_lint_wheel_and_windows_bundle():
    source = _workflow_source()

    assert (
        "runs-on: windows-2025" in source,
        "python-version: '3.12'" in source,
        "uv --native-tls run --all-extras python -m pytest" in source,
        "tests/protocol tests/domain tests/storage tests/export tests/ui" in source,
        "tests/integration tests/capture tests/test_project_metadata.py" in source,
        "tests/test_windows_packaging.py" in source,
        "uv --native-tls run --all-extras ruff check src/modbus_live_scan tests" in source,
        "uv --native-tls build --wheel" in source,
        "uv --native-tls run --with pyinstaller python -m PyInstaller --noconfirm --clean"
        in source,
        "packaging/windows/modbus-live-scan.spec" in source,
    ) == (True, True, True, True, True, True, True, True, True, True)


def test_build_workflow_should_disable_windows_symlink_checkout_materialization():
    source = _workflow_source()

    assert (
        "git config --global core.symlinks false" in source,
        "git config --global core.longpaths true" in source,
        "uses: actions/checkout@v6" in source,
        "persist-credentials: false" in source,
    ) == (True, True, True, True)


def test_build_workflow_should_use_node24_capable_official_actions():
    source = _workflow_source()

    assert (
        "uses: actions/checkout@v6" in source,
        "uses: actions/setup-python@v6" in source,
        "uses: actions/upload-artifact@v7" in source,
        "actions/checkout@v4" not in source,
        "actions/setup-python@v5" not in source,
    ) == (True, True, True, True, True)


def test_build_workflow_should_publish_build_artifacts_with_failure_on_missing_files():
    source = _workflow_source()

    assert (
        "actions/upload-artifact" in source,
        "name: modbus-live-scan-wheel" in source,
        "dist/*.whl" in source,
        "name: modbus-live-scan-windows-bundle" in source,
        "dist/modbus-live-scan/**" in source,
        "if-no-files-found: error" in source,
        "timeout-minutes:" in source,
    ) == (True, True, True, True, True, True, True)


def test_build_workflow_should_sign_windows_executable_before_artifact_upload():
    source = _workflow_source()
    build_step = source.find("- name: Build Windows bundle")
    sign_step = source.find("- name: Sign Windows executable")
    upload_step = source.find("- name: Upload wheel")

    assert (
        build_step >= 0,
        sign_step >= 0,
        upload_step >= 0,
        build_step < sign_step < upload_step,
        "shell: pwsh" in source,
        "./scripts/sign_windows_bundle.ps1" in source,
        "-FilePath dist/modbus-live-scan/modbus-live-scan.exe" in source,
    ) == (True, True, True, True, True, True, True)


def test_build_workflow_should_use_signing_secrets_without_privileged_permissions():
    source = _workflow_source()
    lowered = source.lower()

    assert (
        "WINDOWS_SIGNING_CERT_PFX_BASE64: ${{ secrets.WINDOWS_SIGNING_CERT_PFX_BASE64 }}"
        in source,
        "WINDOWS_SIGNING_CERT_PASSWORD: ${{ secrets.WINDOWS_SIGNING_CERT_PASSWORD }}"
        in source,
        "WINDOWS_SIGNING_TIMESTAMP_URL: ${{ vars.WINDOWS_SIGNING_TIMESTAMP_URL }}" in source,
        "contents: write" not in lowered,
        "pull-requests: write" not in lowered,
        "id-token: write" not in lowered,
    ) == (True, True, True, True, True, True)


def test_build_workflow_should_not_use_release_or_token_write_permissions():
    source = _workflow_source().lower()

    assert (
        "contents: write" not in source,
        "pull-requests: write" not in source,
        "id-token: write" not in source,
        "gh release" not in source,
    ) == (True, True, True, True)


def _workflow_source() -> str:
    return BUILD_WORKFLOW_PATH.read_text(encoding="utf-8").replace("\\", "/")
