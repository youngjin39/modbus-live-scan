---
title: Development Start Plan
keywords: [development, start, plan, next-session, p1-s2, tdd]
related: [docs/development/design-phase-tdd-completion.md, docs/development/slice-backlog.md, tasks/handoffs/development-start-handoff-2026-06-03.md]
created: 2026-06-03
last_used: 2026-06-03
---

# Development Start Plan

This plan is the entry document for the next implementation session.

## Current State

The repository is prepared for development.

Completed:

- product-specific harness setup.
- Python/PySide6 project metadata.
- `src/modbus_live_scan` package skeleton.
- RX-only safety contract.
- Modbus RTU constants.
- `P1.S1 CRC-16/A001` implementation and tests.
- full product design and UI/UX contract.
- phase/slice/TDD planning.

Not started:

- RTU frame assembly.
- ADU/PDU parsing.
- function-code decoders.
- transaction matcher.
- map engine.
- SQLite migrations/repositories.
- export implementation.
- replay UI.
- live serial worker.
- packaging.

## First Development Objective

Start with `P1.S2 RTU Timing And Frame Assembly`.

Goal:

- convert timestamped UART byte chunks into Modbus RTU frame candidates.
- derive character-time, t1.5, and t3.5 thresholds from `SerialProfile`.
- keep frame-boundary assembly separate from CRC validation and PDU decoding.

Expected files:

- `tasks/tdd.json`
- `tests/protocol/test_rtu_frame.py`
- `src/modbus_live_scan/protocol/rtu_frame.py`

## Required Reading Order

1. `AGENTS.md`
2. `tasks/plan.md`
3. `tasks/handoffs/development-start-handoff-2026-06-03.md`
4. `docs/development/slice-backlog.md`
5. `docs/development/tdd-strategy.md`
6. `docs/development/phase-slice-plan.md`
7. `docs/protocol/modbus-rtu-observer.md`
8. `docs/architecture/module-blueprints.md`
9. `DESIGN.md` only when entering UI slices.

## P1.S2 TDD Plan

Open a new `changes[]` entry in `tasks/tdd.json` before editing
implementation files.

Suggested entry ID:

```text
p1-s2-rtu-frame-assembly-2026-06-03
```

Initial target list:

```text
src/modbus_live_scan/protocol/rtu_frame.py
tests/protocol/test_rtu_frame.py
```

First failing tests:

- `character_time_seconds(DEFAULT_SERIAL_PROFILE)` returns 11 bit times for
  `9600 8E1`.
- t1.5 threshold is 1.5 character times.
- t3.5 threshold is 3.5 character times.
- contiguous timestamped bytes remain in one pending frame.
- a t3.5 or larger gap emits the previous frame and starts a new one.
- explicit flush emits the final pending frame.
- empty input and flush without pending bytes emit no frame.

Timing notes:

- `9600 8E1` has 1 start bit, 8 data bits, 1 parity bit, and 1 stop bit.
- one character is 11 bits.
- character time is `11 / 9600` seconds.
- t1.5 is `1.5 * character_time`.
- t3.5 is `3.5 * character_time`.

## Implementation Boundaries

The P1.S2 implementation must:

- import only standard library and local protocol/domain models.
- not import PySide6.
- not import pyserial.
- not import sqlite3.
- not validate CRC.
- not decode function codes.
- not update maps.
- not mutate storage.

## Verification Commands

Slice command:

```powershell
$env:PYTHONPATH='src'
uv --native-tls run --no-project --with pytest python -m pytest tests/protocol/test_rtu_frame.py
```

Protocol command:

```powershell
$env:PYTHONPATH='src'
uv --native-tls run --no-project --with pytest python -m pytest tests/protocol
```

Global commands:

```powershell
$env:PYTHONPATH='src'
uv --native-tls run --no-project --with pytest --with pytest-asyncio --with jsonschema --with httpx --with sqlite-vec --with markdown-it-py python -m pytest
uv --native-tls run --no-project --with ruff ruff check src/modbus_live_scan tests/protocol tests/test_project_metadata.py
uv --native-tls run --no-project --with jsonschema python scripts/verify_repo_agent_management.py
```

## Completion Criteria For P1.S2

- TDD ledger entry is marked `pass`.
- `tests/protocol/test_rtu_frame.py` passes.
- all existing protocol tests pass.
- global pytest passes.
- ruff passes.
- repo-agent-management verifier passes.
- `docs/development/slice-backlog.md` marks P1.S2 done.
- next ready slice becomes `P1.S3 ADU/PDU Shape Decode`.

## Do Not Start Yet

Do not start these until dependencies are complete:

- UI implementation before replay/storage foundations.
- live serial capture before replay pipeline.
- SQLite schema before map/event domain contracts are stable enough.
- active polling or Modbus write support.
- vendor-specific decoder assumptions.
