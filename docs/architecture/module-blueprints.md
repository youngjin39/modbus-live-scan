---
title: Module Blueprints
keywords: [bluebricks, modules, architecture, implementation]
related: [docs/product/program-design.md, docs/architecture/implementation-structure.md]
created: 2026-06-03
last_used: 2026-06-03
---

# Module Blueprints

These blueprints define the internal module contracts for `src/modbus_live_scan`.

## Bluebrick: Protocol

Purpose:

- Convert timestamped bytes into Modbus RTU frames.
- Validate CRC.
- Decode official Modbus function-code request/response shapes.

Public interface:

- `protocol.constants`
- `protocol.crc`
- `protocol.rtu_frame`
- `protocol.function_decode`
- `protocol.transaction_matcher`

Internal rules:

- No PySide6 imports.
- No pyserial imports.
- No SQLite imports.
- Zero-based PDU addresses internally.
- CRC-valid frames are required before map mutation.

Hazards:

- RTU frame boundaries are timing-based, not delimiter-based.
- Direction is inferred from frame shape and pending transactions.
- Broadcast address 0 must not update every slave map by default.

Validation:

- CRC known vectors.
- t1.5/t3.5 timing tests.
- malformed length and CRC error tests.
- function-code decode tests.
- transaction matching tests.

## Bluebrick: Capture

Purpose:

- Provide input sources for live serial capture and replay.

Public interface:

- `capture.serial_worker`
- `capture.replay_source`
- `capture.events`

Internal rules:

- Normal operation reads only.
- Capture emits timestamped byte chunks or raw frame candidates.
- Capture does not mutate maps directly.

Hazards:

- Blocking serial reads must not freeze the UI.
- Stop requests must end the worker promptly.
- pyserial write APIs must not be exposed through normal product controls.

Validation:

- replay source deterministic output.
- serial worker start/stop contract.
- no-TX safety boundary.

## Bluebrick: Domain

Purpose:

- Own shared data types used across protocol, storage, export, and UI.

Public interface:

- enums for table type, frame status, decode status, confidence, display mode.
- dataclasses for frame events, transactions, map cells, format rules.

Internal rules:

- Domain models should be plain Python.
- Domain models should not know about PySide6 widgets or SQLite cursors.

Hazards:

- Avoid mixing display labels with raw protocol values.
- Keep address styles explicit.

Validation:

- enum value tests.
- serialization-ready dataclass tests.

## Bluebrick: Storage

Purpose:

- Persist project state in one SQLite database per project/workspace.

Public interface:

- migration runner.
- repositories for sessions, frames, transactions, maps, annotations, settings.

Internal rules:

- Schema migrations are explicit SQL files.
- Map values and addresses are typed columns.
- Flexible decoded payloads can use JSON text.
- Writes should be batched where useful.

Hazards:

- Long captures can create many frame rows.
- SQLite writes on the UI thread can freeze the app.
- Schema drift can break export and replay.

Validation:

- migration creates all required tables and indexes.
- repository round-trip tests.
- session close flush tests.

## Bluebrick: Export

Purpose:

- Export maps and logs from the project database.

Public interface:

- `export.csv_maps`
- `export.jsonl_logs`

Internal rules:

- CSV is for map-shaped outputs.
- JSONL is for event-shaped outputs.
- Export reads from storage and does not mutate capture/session state.

Hazards:

- CSV needs stable columns even when annotations are missing.
- JSONL must preserve stable IDs and event order.

Validation:

- CSV header and row tests.
- JSONL line schema tests.
- export from fixture database.

## Bluebrick: UI

Purpose:

- Provide the PySide6 live workspace for connection, diagnostics, maps,
  formatting, annotations, and export.

Public interface:

- main window.
- project/session dialogs.
- table models.
- detail panels.
- export dialogs.

Internal rules:

- UI does not decode raw Modbus bytes.
- UI consumes domain/display models and repository snapshots.
- UI thread must not run blocking serial reads.

Hazards:

- Large map/log tables can become slow without model/view discipline.
- Address style ambiguity can confuse users.
- Confidence must not be hidden.

Validation:

- model tests for row formatting.
- smoke test for widget creation when UI slice starts.

## Bluebrick: Safety

Purpose:

- Centralize product safety rules, especially RX-only operation.

Public interface:

- operation mode constants.
- RX-only warning text.
- no-TX invariant helpers.

Internal rules:

- MVP normal operation has no TX-enabled mode.
- Any future active polling/write feature needs a separate ADR.

Hazards:

- Software RX-only does not guarantee safe wiring.
- Finished USB-to-RS485 adapters may still be physically capable of TX.

Validation:

- no normal TX path test.
- UI warning text availability test.

## Bluebrick: App

Purpose:

- Wire modules together and own application startup/shutdown.

Public interface:

- `modbus-live-scan` script.
- application service container.
- project open/create flow.

Internal rules:

- App shell composes dependencies but does not implement protocol logic.
- Shutdown waits for worker stop and DB flush.

Hazards:

- Hidden cross-thread ownership can cause shutdown failures.
- Project DB must be opened before capture starts.

Validation:

- entrypoint smoke test.
- project lifecycle tests.
