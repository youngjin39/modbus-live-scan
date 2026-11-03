"""Repository verification entrypoint: generated parity, lint, and the offscreen test suite.

Usage: python scripts/verify.py

Steps run in order and stop at the first failure. Packaging builds run in the pre-commit hook.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
UV_RUN = ["uv", "--native-tls", "run", "--all-extras"]

STEPS = [
    ("generated parity", [sys.executable, "scripts/generate_agent_derivatives.py", "--check"]),
    ("lint", [*UV_RUN, "ruff", "check", "src/modbus_live_scan", "tests", "scripts"]),
    ("test", [*UV_RUN, "python", "-m", "pytest", "-q"]),
]


def main() -> int:
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen", PYTHONPATH="src")
    for label, command in STEPS:
        print(f"[verify] {label}: {' '.join(command)}", flush=True)
        status = subprocess.call(command, cwd=ROOT, env=env)
        if status != 0:
            print(f"[verify] FAILED at {label} (exit {status})", flush=True)
            return status
    print("[verify] PASS", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
