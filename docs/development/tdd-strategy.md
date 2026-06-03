---
title: TDD Strategy
keywords: [tdd, testing, verification, protocol, storage, ui, serial]
related: [DESIGN.md, docs/development/phase-slice-plan.md, docs/development/design-phase-tdd-completion.md, docs/development/development-start-plan.md, docs/development/implementation-phase-tdd-matrix.md, docs/development/slice-backlog.md, tasks/tdd.json]
created: 2026-06-03
last_used: 2026-06-03
---

# TDD Strategy

This document defines how Modbus Live Scan should use test-driven development
before each implementation slice.

The project is still in implementation preparation, except for the completed
`P1.S1 CRC-16/A001` slice. Future slices should start by opening a TDD ledger
entry and writing the failing tests for that slice before production code is
edited.

The new development session should start from
`tasks/handoffs/development-start-handoff-2026-06-03.md`.

## TDD Levels

| Level | Purpose | Main phases |
|---|---|---|
| Unit | Verify pure protocol, domain, export, and repository behavior. | P1, P2, P3 |
| Integration | Verify module boundaries such as replay-to-map, DB round trips, and fake serial input. | P2, P3, P4, P5 |
| UI smoke | Verify PySide6 widgets and models can start, render state, and close cleanly. | P4, P6 |
| UI/UX contract | Verify `DESIGN.md` layout, status, accessibility, and text-fit rules. | P4, P6 |
| Edge | Verify malformed frames, ambiguous timing, invalid settings, and unknown functions. | P1, P2, P5 |
| Security/safety | Verify RX-only behavior and no normal TX path. | all phases |
| Compatibility | Verify Windows/PySide6/pyserial assumptions and Modbus RTU byte ordering. | P1, P4, P5, P6 |
| Load/soak | Verify long capture and large map behavior. | P6 |

## Global Commands

Use these commands after each slice unless the slice-specific ledger narrows the
target:

```powershell
$env:PYTHONPATH='src'
uv --native-tls run --no-project --with pytest --with pytest-asyncio --with jsonschema --with httpx --with sqlite-vec --with markdown-it-py python -m pytest
uv --native-tls run --no-project --with ruff ruff check src/modbus_live_scan tests/protocol tests/test_project_metadata.py
uv --native-tls run --no-project --with jsonschema python scripts/verify_repo_agent_management.py
```

## Slice TDD Workflow

1. Open or update the slice entry in `tasks/tdd.json`.
2. Add the test file or fixture for the slice.
3. Run the slice command and confirm it fails for the expected reason.
4. Implement the smallest code needed to pass.
5. Run the slice command.
6. Run global verification.
7. Change the ledger status from `red` to `pass`.
8. Update `docs/development/slice-backlog.md`, `tasks/plan.md`,
   `tasks/checklist.md`, and `tasks/change_log.md` if the active slice changes.

## P1 Protocol Core TDD

Goal: protocol correctness without UI, SQLite, or hardware dependencies.

| Slice | First failing tests | Important edge cases |
|---|---|---|
| P1.S2 RTU Timing And Frame Assembly | `tests/protocol/test_rtu_frame.py` | t3.5 closes frame, contiguous bytes stay pending, flush emits final frame, timing threshold for 9600 8E1 |
| P1.S3 ADU/PDU Shape Decode | `tests/protocol/test_adu.py` | short ADU, invalid CRC, reserved addresses, unknown function |
| P1.S4 Public Function Decoders | `tests/protocol/test_function_decode.py` | read bit packing, register count, malformed byte count, exception responses |
| P1.S5 Decode Event Contract | `tests/domain/test_events.py` | serialization, invalid-frame event, diagnostic payload |

Acceptance:

- deterministic byte fixtures decode into structured protocol facts.
- invalid frames never update maps.
- protocol code imports no PySide6, pyserial, or SQLite.

## P2 Observed Map Engine TDD

Goal: update observed maps from confirmed transactions while preserving
confidence and uncertainty.

| Slice | First failing tests | Important edge cases |
|---|---|---|
| P2.S1 Transaction Matcher | `tests/protocol/test_transaction_matcher.py` | wrong slave, wrong function, stale response, exception response, broadcast request |
| P2.S2 Map Domain Model | `tests/domain/test_map_models.py` | table identity, zero-based protocol address, display metadata separation |
| P2.S3 Read Response Map Mutation | `tests/domain/test_map_update.py` | bit-packed coil/discrete values, register ranges, requested-only ranges |
| P2.S4 Write Request Map Mutation | `tests/domain/test_write_map_update.py` | echo mismatch, single write, multiple write, inferred vs confirmed value |
| P2.S5 Display Rule Domain | `tests/domain/test_format_rules.py` | decimal, hex, bit labels, unsupported modes |

Acceptance:

- maps are slave/table/address scoped.
- broadcast traffic is logged without mutating every slave map.
- raw values remain separate from annotations and display settings.

## P3 Storage And Export TDD

Goal: make project evidence durable and exportable.

| Slice | First failing tests | Important edge cases |
|---|---|---|
| P3.S1 SQLite Migration Runner | `tests/storage/test_migration.py` | fresh DB, repeated migration, schema version |
| P3.S2 Session And Frame Repositories | `tests/storage/test_session_repository.py` | invalid frame evidence, ordering, session close |
| P3.S3 Map, Annotation, And Settings Repositories | `tests/storage/test_map_repository.py` | upsert map cell, default 9600 8E1, persisted bit labels |
| P3.S4 CSV Map Export | `tests/export/test_csv_maps.py` | stable header, empty annotations, display/raw columns |
| P3.S5 JSONL Event Exports | `tests/export/test_jsonl_logs.py` | one JSON object per line, stable order, source IDs |

Acceptance:

- one project DB can store a replayed capture.
- exports are reproducible from stored DB state.
- JSONL and CSV outputs stay stable for external troubleshooting use.

## P4 Replay Workspace UI TDD

Goal: build a useful PySide6 workspace before serial hardware is required.

UI tests must use the root `DESIGN.md` as the contract. The app opens to the
working scan/replay workspace, not a landing page.

| Slice | First failing tests | Important edge cases |
|---|---|---|
| P4.S1 App Shell And Project Flow | `tests/ui/test_app_shell.py` | open/create DB, invalid path, clean shutdown, workspace-first shell |
| P4.S2 Replay Source Integration | `tests/integration/test_replay_pipeline.py` | deterministic replay, pause/stop, same map as stored events |
| P4.S3 Slave List And Map Table | `tests/ui/test_map_table_model.py` | slave switching, table selection, largest map surface, status text |
| P4.S4 Details, Formatting, And Bit Labels | `tests/ui/test_cell_detail_model.py` | display rule changes, bit label persistence, notes |
| P4.S5 Diagnostics And Export Actions | `tests/ui/test_export_actions.py` | log panel state, selected export, RX-only indicator, invalid frames visible |

Acceptance:

- the UI can display replayed data without hardware.
- table models are testable without a live COM port.
- export actions go through service boundaries rather than ad hoc UI logic.
- `DESIGN.md` workspace, toolbar, splitter, inspector, log dock, and status bar
  contract is represented in the UI model or smoke tests.

## P5 Live Serial Capture TDD

Goal: connect generic Windows COM ports safely and passively.

| Slice | First failing tests | Important edge cases |
|---|---|---|
| P5.S1 Serial Profile And Port Discovery | `tests/capture/test_serial_profiles.py` | default 9600 8E1, invalid settings, saved settings |
| P5.S2 RX Worker Thread | `tests/capture/test_serial_worker.py` | fake serial reads, stop request, no write calls |
| P5.S3 Live Capture Session Orchestration | `tests/integration/test_live_capture_pipeline.py` | fake serial stream, repeated start/stop, DB flush |
| P5.S4 Live Diagnostics | `tests/capture/test_live_diagnostics.py` | CRC failures, timing gaps, COM open failure |

Acceptance:

- fake serial streams produce the same map as replay.
- no normal TX path exists.
- serial errors appear as diagnostics rather than silent failure.

## P6 Field Hardening TDD

Goal: make the MVP repeatable for field use.

| Slice | First failing tests | Important edge cases |
|---|---|---|
| P6.S1 Long Capture Performance | `tests/integration/test_long_replay_performance.py` | large maps, batched DB writes, bounded table updates |
| P6.S2 Session Browser And Replay | `tests/ui/test_session_browser.py` | reopen closed session, export selected session |
| P6.S3 UI Polish And Accessibility | `tests/ui/test_accessibility_contract.py` | text overlap, status not color-only, keyboard navigation, accessible names and tooltips |
| P6.S4 Windows Packaging | packaging smoke checklist | packaged app starts, creates DB, exports files |

Acceptance:

- long captures remain responsive.
- packaged Windows app completes create/capture-or-replay/export workflow.
- UI states remain clear under repeated use.

## Test Fixture Plan

Fixtures should be small and explicit first:

- CRC vector frames.
- timestamped RTU byte stream for 9600 8E1.
- valid read holding register transaction.
- valid read coil transaction with packed bits.
- exception response transaction.
- invalid CRC frame.
- timeout/unpaired response sequence.
- stored replay session JSONL.
- fixture SQLite project DB created by migrations during tests.

Large fixtures should wait until P6 performance work.
