"""Test that all .claude/hooks/*.sh files are executable and have valid bash syntax."""
import os
import shutil
import stat
import subprocess
from pathlib import Path


def _find_bash() -> str | None:
    candidate = shutil.which("bash")
    if candidate:
        return candidate
    for path in (
        r"C:\Program Files\Git\bin\bash.exe",
        r"C:\Program Files\Git\usr\bin\bash.exe",
        r"C:\Program Files (x86)\Git\bin\bash.exe",
    ):
        if Path(path).exists():
            return path
    return None


def _has_executable_bit(hook: Path) -> bool:
    if hook.stat().st_mode & stat.S_IXUSR:
        return True
    if os.name != "nt":
        return False
    result = subprocess.run(
        ["git", "ls-files", "--stage", str(hook).replace("\\", "/")],
        capture_output=True,
        text=True,
    )
    return result.returncode == 0 and result.stdout.startswith("100755 ")


def test_all_hooks_executable():
    hooks_dir = Path(".claude/hooks")
    if not hooks_dir.exists():
        return
    hooks = list(hooks_dir.glob("*.sh"))
    if not hooks:
        return
    bash = _find_bash()
    assert bash, "bash not found; install Git Bash or add bash to PATH"
    for hook in hooks:
        assert _has_executable_bit(hook), f"{hook} not executable (missing +x)"
        result = subprocess.run(
            [bash, "-n", str(hook)],
            capture_output=True,
        )
        assert result.returncode == 0, (
            f"{hook} bash syntax error: {result.stderr.decode()}"
        )


if __name__ == "__main__":
    test_all_hooks_executable()
    print("test_hook_executability: PASS")
