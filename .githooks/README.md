# Git Hooks

This directory contains the tracked Modbus Live Scan pre-commit hook.

Install it once per clone:

```powershell
git config core.hooksPath .githooks
```

The pre-commit hook runs:

- `ruff check src tests`
- `python -m pytest`
- `uv build --wheel`
- one-file PyInstaller build and packaging smoke

For a faster local commit while iterating, run the same checks manually with:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\pre_commit_checks.ps1 -SkipOneFile
```
