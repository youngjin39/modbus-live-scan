from __future__ import annotations

import json
import shutil
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

PROJECT_NAME = "modbus-live-scan"
BUILD_INFO_PATH = Path("dist") / PROJECT_NAME / "build-info.json"
BUILD_COMMANDS = [
    ["uv", "--native-tls", "build", "--wheel"],
    [
        "uv",
        "--native-tls",
        "run",
        "--with",
        "pyinstaller",
        "python",
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "packaging/windows/modbus-live-scan.spec",
    ],
]


def main(argv: list[str] | None = None) -> int:
    args = argv if argv is not None else sys.argv[1:]
    project_dir = Path(args[0]).resolve() if args else _repo_root()

    build_info = collect_build_info(project_dir)
    clean_dist(project_dir)
    run_build_commands(project_dir)
    build_info_path = write_build_info(project_dir, build_info)
    stage_dist_artifacts(project_dir)

    print(f"[CommitBuild] staged dist artifacts with {build_info_path}", file=sys.stderr)
    return 0


def collect_build_info(
    project_dir: Path,
    generated_at_utc: str | None = None,
) -> dict[str, object]:
    generated_at = generated_at_utc or datetime.now(UTC).replace(microsecond=0).isoformat()
    if generated_at.endswith("+00:00"):
        generated_at = generated_at.removesuffix("+00:00") + "Z"

    return {
        "project": PROJECT_NAME,
        "version": _read_version(project_dir),
        "generated_by": "scripts/build_commit_artifacts.py",
        "generated_at_utc": generated_at,
        "hook": "pre-commit",
        "branch": _git_optional(["rev-parse", "--abbrev-ref", "HEAD"], project_dir),
        "head_sha": _git_optional(["rev-parse", "HEAD"], project_dir),
        "head_short_sha": _git_optional(["rev-parse", "--short", "HEAD"], project_dir),
        "source_staged_tree_hash": _git_optional(["write-tree"], project_dir),
        "source_staged_files": _split_git_lines(
            _git(["diff", "--cached", "--name-only", "--diff-filter=ACMR"], project_dir)
        ),
        "unstaged_files": _split_git_lines(_git(["diff", "--name-only"], project_dir)),
        "final_commit_sha_available": False,
        "final_commit_sha_note": (
            "The pre-commit hook runs before Git creates the commit object, so the final "
            "commit SHA cannot be embedded in the same commit. Use source_staged_tree_hash "
            "to identify the staged source snapshot that produced this build."
        ),
        "build_commands": [" ".join(command) for command in BUILD_COMMANDS],
    }


def clean_dist(project_dir: Path) -> None:
    dist_dir = (project_dir / "dist").resolve()
    project_root = project_dir.resolve()
    if dist_dir == project_root or project_root not in dist_dir.parents:
        raise RuntimeError(f"refusing to clean unsafe dist path: {dist_dir}")
    if dist_dir.exists():
        shutil.rmtree(dist_dir)


def run_build_commands(project_dir: Path) -> None:
    for command in BUILD_COMMANDS:
        _run(command, project_dir)


def write_build_info(project_dir: Path, build_info: dict[str, object]) -> Path:
    build_info_path = project_dir / BUILD_INFO_PATH
    build_info_path.parent.mkdir(parents=True, exist_ok=True)
    build_info_path.write_text(
        json.dumps(build_info, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return build_info_path


def stage_dist_artifacts(project_dir: Path) -> None:
    _run(["git", "add", "-f", "dist"], project_dir)


def _repo_root() -> Path:
    return Path(_git(["rev-parse", "--show-toplevel"], Path.cwd())).resolve()


def _read_version(project_dir: Path) -> str:
    version_path = project_dir / "VERSION"
    if version_path.exists():
        return version_path.read_text(encoding="utf-8").strip()
    return "unknown"


def _split_git_lines(value: str) -> list[str]:
    return [line for line in value.splitlines() if line]


def _git_optional(args: list[str], cwd: Path) -> str | None:
    try:
        return _git(args, cwd)
    except subprocess.CalledProcessError:
        return None


def _git(args: list[str], cwd: Path) -> str:
    result = subprocess.run(
        ["git", *args],
        cwd=cwd,
        check=True,
        capture_output=True,
        text=True,
    )
    return result.stdout.strip()


def _run(command: list[str], cwd: Path) -> None:
    print(f"[CommitBuild] {' '.join(command)}", file=sys.stderr)
    subprocess.run(command, cwd=cwd, check=True)


if __name__ == "__main__":
    raise SystemExit(main())
