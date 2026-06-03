---
title: Implementation Structure
keywords: [implementation, package, pyside6, pyserial, threading, architecture]
related: [docs/architecture/live-scan-architecture.md, docs/product/mvp-roadmap.md]
created: 2026-06-03
last_used: 2026-06-03
---

# Implementation Structure

## Package Layout

```text
src/modbus_live_scan/
  app/              # startup, dependency wiring, project lifecycle
  protocol/         # RTU frames, CRC, function decode, transaction matching
  capture/          # pyserial RX worker and replay sources
  storage/          # SQLite schema, migrations, repositories
  export/           # CSV map export and JSONL log export
  domain/           # dataclasses/enums for frames, transactions, maps, formats
  ui/               # PySide6 widgets, models, dialogs, resources
  safety/           # RX-only invariants and wiring-guide helpers
```

Tests mirror the package structure:

```text
tests/
  protocol/
  storage/
  export/
  ui/
  integration/
```

## Dependency Direction

```mermaid
flowchart TB
  UI["ui"] --> APP["app"]
  APP --> CAP["capture"]
  APP --> STORAGE["storage"]
  CAP --> PROTOCOL["protocol"]
  STORAGE --> DOMAIN["domain"]
  EXPORT["export"] --> STORAGE
  PROTOCOL --> DOMAIN
  UI --> DOMAIN
```

Rules:

- `protocol` does not import PySide6, pyserial, or SQLite.
- `storage` does not parse Modbus bytes.
- `ui` does not decode Modbus frames directly.
- `capture` reads bytes only and does not update maps directly.
- `export` reads project data and writes files; it does not mutate capture state.

## PySide6 Threading Model

Use a dedicated serial worker in a `QThread`.

| Thread | Responsibility |
|---|---|
| UI thread | Widgets, table models, user actions, status updates. |
| Capture worker | `pyserial` read loop, timestamp byte chunks, emit chunks. |
| Processing path | Frame assembly, decode, transaction matching, map update. |
| DB write path | Batched SQLite writes from processed events. |

MVP approach:

- Keep UI thread free of blocking serial reads.
- Use Qt signals to deliver byte chunks or processed events.
- Keep protocol functions pure and unit-testable.
- Use a queue or batched repository calls so SQLite writes do not freeze the UI.

## Serial Dependencies

Use `pyserial` for COM-port access.

Default serial profile:

- baud rate: 9600
- bytesize: 8
- parity: even
- stop bits: 1
- timeout: short polling timeout suitable for responsive stop

The product core must expose no normal TX action. Test this with an RX-only
boundary test around the capture adapter.

## Implementation Order

1. Protocol package and tests.
2. Domain models.
3. SQLite schema and repositories.
4. CSV/JSONL exporters.
5. Replay capture source.
6. PySide6 UI using replay source.
7. pyserial live capture.
8. Packaging.

This order keeps hardware and UI complexity away from the protocol correctness
work until the core is testable.
