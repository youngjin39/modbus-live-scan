# Modbus Live Scan Release

## Highlights

- Passive RX-only Modbus RTU observer for Windows.
- SQLite project storage.
- CSV register-map export.
- JSONL evidence-log export.
- One-file Windows executable with packaging smoke verification.

## Verification

- Lint: `ruff check src tests`
- Tests: `python -m pytest`
- Wheel build: `uv build --wheel`
- Windows one-file build: `scripts/build_onefile.ps1`
- Checksum: `SHA256SUMS.txt`

## Field Note

This release is marked as prerelease until hardware validation evidence is
recorded for a real RX-only RS-485 adapter setup.
