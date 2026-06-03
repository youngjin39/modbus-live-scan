"""Test that no Korean Hangul appears while this repo is a public template mirror."""
import json
import re
from pathlib import Path

_RANGE = (
    chr(0xAC00)
    + "-"
    + chr(0xD7AF)
    + chr(0x1100)
    + "-"
    + chr(0x11FF)
    + chr(0x3130)
    + "-"
    + chr(0x318F)
)
HANGUL = re.compile("[" + _RANGE + "]")

CHECK_EXTENSIONS = {".md", ".py", ".sh", ".yaml", ".yml", ".json", ".toml", ".txt"}
SKIP_PARTS = {"archive", ".git"}


def _is_public_template_mirror() -> bool:
    repos_dir = Path("config/repos")
    if not repos_dir.exists():
        return True
    active_slugs = []
    for repo_file in repos_dir.glob("*.json"):
        if repo_file.name.startswith("_"):
            continue
        try:
            entry = json.loads(repo_file.read_text(encoding="utf-8"))
        except Exception:
            continue
        active_slugs.append(entry.get("slug"))
    return not active_slugs or set(active_slugs) <= {"example", "my-repo"}


def test_no_korean_in_template():
    if not _is_public_template_mirror():
        return
    all_files = list(Path(".").rglob("*"))
    violations = []
    for path in all_files:
        if not path.is_file():
            continue
        if path.parts and path.parts[0] in SKIP_PARTS:
            continue
        if path.suffix not in CHECK_EXTENSIONS:
            continue
        try:
            content = path.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue
        matches = HANGUL.findall(content)
        if matches:
            violations.append((str(path), matches[:5]))
    assert not violations, (
        f"Korean Hangul detected in {len(violations)} file(s):\n"
        + "\n".join(f"  {p}: {m}" for p, m in violations[:10])
    )


if __name__ == "__main__":
    test_no_korean_in_template()
    print("test_no_korean_in_user_facing: PASS")
