"""Run the pinned Mir Yoke `mir` CLI with its runtime state kept below ignored `.mir/runtime/`.

Usage: python scripts/mir.py <mir arguments>

The command runs from the repository root, so relative `--db` and `--project-root` arguments
resolve there. The provider revision is fixed; change it only as a deliberate harness upgrade and
record the new revision in docs/harness/harness-bootstrap.md.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

MIR_YOKE_REPOSITORY = "https://github.com/youngjin39/mir-yoke"
MIR_YOKE_REVISION = "4774e56c85ebdb3cdee355eae974d4c92058ade8"  # tag v0.13.64
ROOT = Path(__file__).resolve().parent.parent


def runtime_env(base: dict[str, str] | None = None) -> dict[str, str]:
    env = dict(os.environ if base is None else base)
    runtime = ROOT / ".mir" / "runtime"
    paths = {
        "UV_CACHE_DIR": runtime / "uv" / "cache",
        "UV_TOOL_DIR": runtime / "uv" / "tools",
        "UV_PYTHON_INSTALL_DIR": runtime / "uv" / "python",
        "XDG_CACHE_HOME": runtime / "cache",
        "XDG_CONFIG_HOME": runtime / "config",
        "XDG_DATA_HOME": runtime / "data",
        "TMPDIR": runtime / "tmp",
        "TEMP": runtime / "tmp",
        "TMP": runtime / "tmp",
    }
    for name, path in paths.items():
        path.mkdir(parents=True, exist_ok=True)
        env[name] = str(path)

    # The provider checkout contains paths longer than the Windows MAX_PATH limit. Enable Git long
    # paths for this process only, without touching any Git configuration file.
    count = int(env.get("GIT_CONFIG_COUNT", "0") or "0")
    env[f"GIT_CONFIG_KEY_{count}"] = "core.longpaths"
    env[f"GIT_CONFIG_VALUE_{count}"] = "true"
    env["GIT_CONFIG_COUNT"] = str(count + 1)
    return env


def command(args: list[str]) -> list[str]:
    uvx = shutil.which("uvx") or "uvx"
    source = f"git+{MIR_YOKE_REPOSITORY}@{MIR_YOKE_REVISION}"
    return [uvx, "--native-tls", "--from", source, "mir", *args]


def main(argv: list[str]) -> int:
    try:
        return subprocess.call(command(argv), cwd=ROOT, env=runtime_env())
    except FileNotFoundError:
        print("[mir] uvx was not found; install uv to use the memory index", file=sys.stderr)
        return 127


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
