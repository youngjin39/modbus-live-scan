import importlib.util
import json
import subprocess
from pathlib import Path

SCRIPT_PATH = Path("scripts/build_commit_artifacts.py")
HOOK_TEMPLATE_PATH = Path("scripts/git-hooks/pre-commit")


def test_commit_build_script_declares_wheel_and_pyinstaller_build_commands():
    module = _load_script_module()

    commands = [" ".join(command) for command in module.BUILD_COMMANDS]
    pyinstaller_command = (
        "uv --native-tls run --with pyinstaller python -m PyInstaller "
        "--noconfirm --clean packaging/windows/modbus-live-scan.spec"
    )

    assert (
        "uv --native-tls build --wheel" in commands,
        pyinstaller_command in commands,
    ) == (True, True)


def test_commit_build_metadata_contains_precommit_git_context(tmp_path, monkeypatch):
    module = _load_script_module()
    (tmp_path / "VERSION").write_text("1.2.3\n", encoding="utf-8")

    def fake_git(args, cwd):
        assert cwd == tmp_path
        responses = {
            ("rev-parse", "--abbrev-ref", "HEAD"): "codex/build-hook",
            ("rev-parse", "HEAD"): "0123456789abcdef",
            ("rev-parse", "--short", "HEAD"): "0123456",
            ("write-tree",): "tree-without-build-artifacts",
            ("diff", "--cached", "--name-only", "--diff-filter=ACMR"): "src/app.py\n",
            ("diff", "--name-only"): "README.md\n",
        }
        return responses[tuple(args)]

    monkeypatch.setattr(module, "_git", fake_git)

    metadata = module.collect_build_info(
        tmp_path,
        generated_at_utc="2026-06-05T00:00:00Z",
    )

    assert (
        metadata["project"],
        metadata["version"],
        metadata["generated_by"],
        metadata["generated_at_utc"],
        metadata["branch"],
        metadata["head_sha"],
        metadata["head_short_sha"],
        metadata["source_staged_tree_hash"],
        metadata["source_staged_files"],
        metadata["unstaged_files"],
        metadata["final_commit_sha_available"],
    ) == (
        "modbus-live-scan",
        "1.2.3",
        "scripts/build_commit_artifacts.py",
        "2026-06-05T00:00:00Z",
        "codex/build-hook",
        "0123456789abcdef",
        "0123456",
        "tree-without-build-artifacts",
        ["src/app.py"],
        ["README.md"],
        False,
    )


def test_commit_build_metadata_handles_initial_commit_without_head(tmp_path, monkeypatch):
    module = _load_script_module()

    def fake_git(args, cwd):
        if args == ["rev-parse", "HEAD"]:
            raise subprocess.CalledProcessError(128, ["git", *args])
        if args == ["rev-parse", "--short", "HEAD"]:
            raise subprocess.CalledProcessError(128, ["git", *args])
        responses = {
            ("rev-parse", "--abbrev-ref", "HEAD"): "HEAD",
            ("write-tree",): "initial-tree",
            ("diff", "--cached", "--name-only", "--diff-filter=ACMR"): "",
            ("diff", "--name-only"): "",
        }
        return responses[tuple(args)]

    monkeypatch.setattr(module, "_git", fake_git)

    metadata = module.collect_build_info(tmp_path, generated_at_utc="2026-06-05T00:00:00Z")

    assert (
        metadata["head_sha"],
        metadata["head_short_sha"],
        metadata["source_staged_tree_hash"],
    ) == (None, None, "initial-tree")


def test_commit_build_info_is_written_inside_dist_bundle(tmp_path):
    module = _load_script_module()

    build_info_path = module.write_build_info(tmp_path, {"project": "modbus-live-scan"})

    assert (
        build_info_path,
        json.loads(build_info_path.read_text(encoding="utf-8"))["project"],
    ) == (tmp_path / "dist" / "modbus-live-scan" / "build-info.json", "modbus-live-scan")


def test_commit_build_hook_force_stages_ignored_dist_artifacts(tmp_path, monkeypatch):
    module = _load_script_module()
    commands = []

    def fake_run(command, cwd):
        commands.append((command, cwd))

    monkeypatch.setattr(module, "_run", fake_run)

    module.stage_dist_artifacts(tmp_path)

    assert commands == [(["git", "add", "-f", "dist"], tmp_path)]


def test_versioned_precommit_hook_invokes_commit_build_script():
    source = HOOK_TEMPLATE_PATH.read_text(encoding="utf-8").replace("\\", "/")

    assert (
        source.startswith("#!/bin/sh"),
        "git rev-parse --show-toplevel" in source,
        "scripts/build_commit_artifacts.py" in source,
        "python" in source,
    ) == (True, True, True, True)


def test_versioned_precommit_hook_syncs_memory_index_before_build_without_blocking():
    source = HOOK_TEMPLATE_PATH.read_text(encoding="utf-8").replace("\\", "/")
    sync_at = source.find("scripts/memory_sync.py")
    build_at = source.find("scripts/build_commit_artifacts.py")

    assert (
        0 <= sync_at < build_at,
        ".mir/memory.db" in source,
        "||" in source[sync_at:build_at],
    ) == (True, True, True)


def _load_script_module():
    spec = importlib.util.spec_from_file_location("build_commit_artifacts", SCRIPT_PATH)
    module = importlib.util.module_from_spec(spec)
    assert spec is not None
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module
