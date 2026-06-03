# Development Start Handoff - 2026-06-03

## Status

Design, phase planning, UI/UX contract, and TDD planning are complete enough to
start implementation in a new session.

Full app development has not started. Only `P1.S1 CRC-16/A001` is implemented
and verified.

## Next Slice

Start with:

```text
P1.S2 RTU Timing And Frame Assembly
```

Primary documents:

- `docs/development/development-start-plan.md`
- `docs/development/design-phase-tdd-completion.md`
- `docs/development/slice-backlog.md`
- `docs/development/tdd-strategy.md`
- `docs/development/phase-slice-plan.md`
- `docs/protocol/modbus-rtu-observer.md`
- `docs/architecture/module-blueprints.md`

## Immediate Actions

1. Read `AGENTS.md`.
2. Read `docs/development/development-start-plan.md`.
3. Open a new red TDD entry in `tasks/tdd.json` for P1.S2.
4. Add `tests/protocol/test_rtu_frame.py`.
5. Confirm the test fails for missing RTU frame assembly.
6. Implement `src/modbus_live_scan/protocol/rtu_frame.py`.
7. Run slice and global verification.
8. Mark the ledger entry `pass` only after commands pass.

## Expected P1.S2 Files

- `tasks/tdd.json`
- `tests/protocol/test_rtu_frame.py`
- `src/modbus_live_scan/protocol/rtu_frame.py`

## P1.S2 Boundary

The RTU frame assembler only handles timing and frame candidate boundaries.

It must not:

- validate CRC.
- decode ADU/PDU.
- infer direction.
- pair transactions.
- update maps.
- write storage.
- import PySide6, pyserial, or SQLite.

## Current Passing Verification

At the end of planning, these pass:

```text
pytest: 26 passed
ruff: all checks passed
repo-agent-management verifier: passed
```

## Product Invariants

- MVP operation is RX-only.
- No normal serial TX path.
- Invalid CRC frames never mutate maps.
- Raw value, display rule, and annotation stay separate.
- UI uses `DESIGN.md` when P4 starts.

## Deferred Work

Do not start yet:

- UI code.
- storage migrations.
- live serial worker.
- CSV/JSONL exporters.
- packaging.
- active polling/write support.
