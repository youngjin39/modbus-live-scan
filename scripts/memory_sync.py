"""Synchronize the ignored `.mir/memory.db` index with tracked Markdown sources.

Usage: python scripts/memory_sync.py [--init]

`--init` creates the database first when it is absent. Without it, an absent database exits 2 so a
caller can decide whether that is an error.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import mir  # noqa: E402

DB = ".mir/memory.db"


def main(argv: list[str]) -> int:
    if not (mir.ROOT / DB).exists():
        if "--init" not in argv:
            print(
                "[memory] .mir/memory.db is absent; run python scripts/memory_sync.py --init",
                file=sys.stderr,
            )
            return 2
        status = mir.main(["migrate", "up", "--db", DB])
        if status != 0:
            return status
    return mir.main(["context", "sync", "--db", DB, "--project-root", "."])


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
