---
name: code-review
description: Review Modbus Live Scan changes for correctness, RX-only safety, storage/export integrity, UI contracts, and release readiness.
---

# Code Review

Use this skill before publishing or releasing Modbus Live Scan changes.

## Review Scope

- `src/modbus_live_scan/`
- `tests/`
- `packaging/`
- `pyproject.toml`
- product and release documentation

## Checklist

1. Confirm normal product behavior remains RX-only.
2. Check protocol decoders preserve invalid frames as evidence and do not mutate maps.
3. Check SQLite writes keep caller-owned transaction boundaries intact.
4. Check CSV/JSONL exports are read-only and deterministic.
5. Check PySide6 UI code stays offscreen-testable and does not require serial hardware.
6. Check packaging smoke mode does not import or call serial TX/write APIs.
7. Run or cite the pre-commit checks before approving.

## Output

Report findings first, ordered by severity:

- `P0`: release blocker
- `P1`: should fix before release
- `P2`: follow-up

If there are no findings, state that clearly and list the checks reviewed.
