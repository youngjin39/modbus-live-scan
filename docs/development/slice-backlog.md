---
title: Slice Backlog
keywords: [slice, backlog, implementation, tdd, tickets]
related: [DESIGN.md, docs/development/phase-slice-plan.md, docs/development/tdd-strategy.md, docs/development/implementation-phase-tdd-matrix.md, docs/product/mvp-roadmap.md, tasks/tdd.json]
created: 2026-06-03
last_used: 2026-06-03
---

# Slice Backlog

This backlog turns the phase plan into implementation tickets. Status values:

- `done`: completed and verified.
- `ready`: enough design exists to begin TDD.
- `blocked`: requires a prior slice or user decision.
- `planned`: defined but not ready for code yet.

## Current Status

| Slice | Status | Depends on | Primary artifact |
|---|---|---|---|
| P0.S1 Repository Bootstrap | done | none | product harness config |
| P0.S2 Product Package Skeleton | done | P0.S1 | package scaffold |
| P0.S3 Design Document Baseline | done | P0.S1 | design docs and ADRs |
| P1.S1 CRC-16/A001 | done | P0.S2 | `protocol/crc.py` |
| P1.S2 RTU Timing And Frame Assembly | done | P1.S1 | `protocol/rtu_frame.py` |
| P1.S3 ADU/PDU Shape Decode | done | P1.S1, P1.S2 | `protocol/adu.py` |
| P1.S4 Public Function Decoders | done | P1.S3 | `protocol/function_decode.py` |
| P1.S5 Decode Event Contract | done | P1.S3, P1.S4 | `domain/events.py` |
| P2.S1 Transaction Matcher | done | P1.S4, P1.S5 | `protocol/transaction_matcher.py` |
| P2.S2 Map Domain Model | done | P1.S5 | `domain/map.py` |
| P2.S3 Read Response Map Mutation | done | P2.S1, P2.S2 | `domain/map_update.py` |
| P2.S4 Write Request Map Mutation | done | P2.S1, P2.S2 | `domain/map_update.py` |
| P2.S5 Display Rule Domain | done | P2.S2 | `domain/format_rules.py` |
| P3.S1 SQLite Migration Runner | done | P2.S2 | `storage/migration.py` |
| P3.S2 Session And Frame Repositories | done | P3.S1, P1.S5 | storage repositories |
| P3.S3 Map, Annotation, And Settings Repositories | done | P3.S1, P2.S5 | storage repositories |
| P3.S4 CSV Map Export | done | P3.S3 | `export/csv_maps.py` |
| P3.S5 JSONL Event Exports | done | P3.S2 | `export/jsonl_logs.py` |
| P4.S1 App Shell And Project Flow | done | P3.S1 | PySide6 app shell |
| P4.S2 Replay Source Integration | done | P1.S5 | `capture/replay_source.py` |
| P4.S3 Slave List And Map Table | done | P4.S1, P3.S3 | UI table models |
| P4.S4 Details, Formatting, And Bit Labels | done | P4.S3, P2.S5 | UI details panel |
| P4.S5 Diagnostics And Export Actions | done | P4.S3, P3.S4, P3.S5 | UI actions |
| P5.S1 Serial Profile And Port Discovery | done | P3.S3, P4.S5 | serial profile service |
| P5.S2 RX Worker Thread | done | P5.S1, P1.S2 | serial worker |
| P5.S3 Live Capture Session Orchestration | done | P5.S2, P3.S2 | app orchestration |
| P5.S4 Live Diagnostics | done | P5.S3 | diagnostic models/UI |
| P6.S1 Long Capture Performance | done | P5.S3 | batching/index tuning |
| P6.S2 Session Browser And Replay | done | P3.S2, P4.S2 | session browser |
| P6.S3 UI Polish And Accessibility | done | P4.S5 | UI refinements |
| P6.S4 Windows Packaging | done | P5.S3 | PyInstaller package |

## Completed Slice Ticket - P1.S2 RTU Timing And Frame Assembly

Goal:

- Convert timestamped UART byte chunks into Modbus RTU frame candidates.

Expected file changes:

- `src/modbus_live_scan/protocol/rtu_frame.py`
- `tests/protocol/test_rtu_frame.py`
- `tasks/tdd.json`

Test-first checklist:

- Add serial timing tests for 9600 8E1.
- Add test that a t3.5 gap closes the current frame.
- Add test that contiguous bytes remain in one pending frame.
- Add test that explicit flush emits the final pending frame.

Implementation checklist:

- derive character time from `SerialProfile`.
- expose t1.5 and t3.5 thresholds.
- expose a frame assembler for timestamped byte events.
- keep CRC validation out of frame-boundary assembly.
- avoid imports from PySide6, pyserial, and SQLite.

Acceptance:

- protocol tests pass.
- ruff passes for `src/modbus_live_scan` and `tests/protocol`.
- global pytest and repo-agent-management verifier pass.
- next slice `P1.S3` can parse ADU/PDU shape from assembled frame bytes.

## Completed Slice Ticket - P1.S3 ADU/PDU Shape Decode

Goal:

- Parse assembled RTU frame bytes into ADU/PDU shape facts after CRC validation.

Expected file changes:

- `src/modbus_live_scan/protocol/adu.py`
- `tests/protocol/test_adu.py`
- `tasks/tdd.json`

Test-first checklist:

- Add tests for valid slave address, function code, payload, and CRC field extraction.
- Add tests for too-short ADUs.
- Add tests for invalid CRC.
- Add tests for reserved addresses and unknown function codes.

Implementation checklist:

- use `protocol.crc` helpers for CRC validation.
- preserve raw frame bytes for diagnostics.
- expose structured shape data without decoding function semantics.
- keep map mutation, transaction pairing, storage, UI, and serial I/O out of scope.

Acceptance:

- `tests/protocol/test_adu.py` passes.
- all protocol tests pass.
- ruff passes for protocol and protocol tests.
- global pytest and repo-agent-management verifier pass.
- invalid frames remain diagnostic facts and cannot mutate maps.

## Completed Slice Ticket - P1.S4 Public Function Decoders

Goal:

- Decode official MVP Modbus public function request and response shapes from CRC-valid ADU/PDU facts.

Expected file changes:

- `src/modbus_live_scan/protocol/function_decode.py`
- `tests/protocol/test_function_decode.py`
- `tasks/tdd.json`

Test-first checklist:

- Add tests for read coils, discrete inputs, holding registers, and input registers request shapes.
- Add tests for read bit/register response payload extraction.
- Add tests for single and multiple write request/response shapes.
- Add tests for exception responses and malformed byte counts.

Implementation checklist:

- consume `protocol.adu` shape objects rather than raw frame parsing.
- keep zero-based protocol addresses internally.
- preserve unknown or unsupported function codes as diagnostics.
- avoid transaction pairing, map mutation, storage, UI, serial I/O, and vendor-specific assumptions.

Acceptance:

- `tests/protocol/test_function_decode.py` passes.
- all protocol tests pass.
- ruff passes for protocol and protocol tests.
- global pytest and repo-agent-management verifier pass.
- malformed or unsupported function payloads remain diagnostic facts and cannot mutate maps.

## Completed Slice Ticket - P1.S5 Decode Event Contract

Goal:

- Define serialization-ready protocol/domain events for raw frames, ADU decode facts, function decode facts, and diagnostics.

Expected file changes:

- `src/modbus_live_scan/domain/events.py`
- `tests/domain/test_events.py`
- `tasks/tdd.json`

Test-first checklist:

- Add tests for stable event IDs, timestamps, and event type values.
- Add tests for raw frame evidence serialization.
- Add tests for decoded ADU/function facts serialization.
- Add tests for invalid-frame diagnostics that preserve raw bytes and never imply map mutation.

Implementation checklist:

- keep event models plain Python dataclasses/enums.
- keep bytes JSONL-ready through deterministic hex encoding.
- preserve source frame IDs for later storage/export.
- avoid storage, UI, serial I/O, transaction pairing, and map mutation.

Acceptance:

- `tests/domain/test_events.py` passes.
- all protocol/domain tests pass.
- ruff passes for app package and relevant tests.
- global pytest and repo-agent-management verifier pass.
- invalid frame events can be serialized as evidence without map mutation.

## Completed Slice Ticket - P2.S1 Transaction Matcher

Goal:

- Pair decoded request and response facts into transaction states without mutating maps.

Expected file changes:

- `src/modbus_live_scan/protocol/transaction_matcher.py`
- `tests/protocol/test_transaction_matcher.py`
- `tasks/tdd.json`

Test-first checklist:

- Add tests for read request/response matching by slave, function, range, and timeout window.
- Add tests for wrong slave, wrong function, stale response, and orphan response.
- Add tests for exception responses and broadcast requests.

Implementation checklist:

- consume function decode facts and event IDs from P1 outputs.
- emit confirmed, inferred/unpaired, timeout, exception, and broadcast-safe transaction facts.
- keep map mutation, storage, UI, serial I/O, and DB writes out of scope.
- keep broadcast requests loggable without mutating every slave map.

Acceptance:

- `tests/protocol/test_transaction_matcher.py` passes.
- all protocol/domain tests pass.
- ruff passes for app package and relevant tests.
- global pytest and repo-agent-management verifier pass.
- transaction facts are explicit enough for later map update slices.

## Completed Slice Ticket - P2.S2 Map Domain Model

Goal:

- Model observed slave maps for coils, discrete inputs, input registers, and holding registers.

Expected file changes:

- `src/modbus_live_scan/domain/map.py`
- `tests/domain/test_map_models.py`
- `tasks/tdd.json`

Test-first checklist:

- Add tests for explicit slave/table/address identity.
- Add tests for raw value, observed range, last source frame, status, confidence, and timestamps.
- Add tests that display metadata and annotations stay separate from raw protocol values.

Implementation checklist:

- keep map models plain Python dataclasses/enums.
- preserve zero-based protocol addresses internally.
- define confidence/status values needed by transaction and map mutation slices.
- avoid storage, UI, serial I/O, transaction pairing, and map mutation logic beyond model construction.

Acceptance:

- `tests/domain/test_map_models.py` passes.
- all domain/protocol tests pass.
- ruff passes for app package and relevant tests.
- global pytest and repo-agent-management verifier pass.
- raw protocol values remain separate from display settings and annotations.

## Completed Slice Ticket - P2.S3 Read Response Map Mutation

Goal:

- Apply confirmed read response transactions to the correct slave/table/address range in immutable map models.

Expected file changes:

- `src/modbus_live_scan/domain/map_update.py`
- `tests/domain/test_map_update.py`
- `tasks/tdd.json`

Test-first checklist:

- Add tests for confirmed register read responses updating one cell per register.
- Add tests for confirmed coil/discrete bit-packed responses updating one cell per bit.
- Add tests for read requests marking requested-only ranges.
- Add tests that invalid, unpaired, orphan, or mismatched transactions do not create confirmed values.

Implementation checklist:

- consume P2.S1 transaction facts plus P1 function payload facts where needed.
- return updated `SlaveMap` copies rather than mutating in place.
- preserve raw values, source frame IDs, timestamps, status, and confidence.
- keep write mutation, display rules, storage, UI, serial I/O, and SQLite out of scope.

Acceptance:

- `tests/domain/test_map_update.py` passes.
- all domain/protocol tests pass.
- ruff passes for app package and relevant tests.
- global pytest and repo-agent-management verifier pass.
- invalid or unpaired responses do not silently appear as confirmed map values.

## Completed Slice Ticket - P2.S4 Write Request Map Mutation

Goal:

- Reflect confirmed write transactions into observed maps while keeping write-inferred values distinct from read-confirmed values.

Expected file changes:

- `src/modbus_live_scan/domain/map_update.py`
- `tests/domain/test_write_map_update.py`
- `tasks/tdd.json`

Test-first checklist:

- Add tests for confirmed `05` and `06` write echoes updating one target.
- Add tests for confirmed `0F` and `10` write echoes updating ranges.
- Add tests that mismatched write echoes produce diagnostics or no confirmed map update.
- Add tests that write-derived values carry inferred or write-specific confidence/status distinct from read-confirmed values.

Implementation checklist:

- extend existing immutable map update helpers.
- consume transaction facts and function decode write payloads from P1/P2.S1.
- preserve existing annotations/display metadata.
- keep read mutation behavior intact.
- avoid storage, UI, serial I/O, display-rule domain, and SQLite.

Acceptance:

- `tests/domain/test_write_map_update.py` passes.
- all domain/protocol tests pass.
- ruff passes for app package and relevant tests.
- mismatched write echoes never produce confirmed observed values.

## Completed Slice Ticket - P2.S5 Display Rule Domain

Goal:

- Define display formatting rules for raw observed map values without changing stored protocol values.

Expected file changes:

- `src/modbus_live_scan/domain/format_rules.py`
- `tests/domain/test_format_rules.py`
- `tasks/tdd.json`

Test-first checklist:

- Add tests for raw, decimal, and hexadecimal register display modes.
- Add tests for bit-list display of 16-bit registers.
- Add tests for per-bit labels on registers and packed bit maps.
- Add tests that display rules never mutate raw values or user annotations.

Implementation checklist:

- keep display rules as pure Python domain models/helpers.
- keep raw map values and annotations separate from formatting metadata.
- support future compound numeric formats without implementing UI/storage.
- avoid PySide6, serial I/O, SQLite, export, and map mutation side effects.

Acceptance:

- `tests/domain/test_format_rules.py` passes.
- all domain/protocol tests pass.
- ruff passes for app package and relevant tests.
- display formatting is deterministic and side-effect free.

## Completed Slice Ticket - P3.S1 SQLite Migration Runner

Goal:

- Add the first project SQLite migration and an idempotent migration runner.

Expected file changes:

- `src/modbus_live_scan/storage/migrations/001_initial.sql`
- `src/modbus_live_scan/storage/migration.py`
- `tests/storage/test_migration.py`
- `tasks/tdd.json`

Test-first checklist:

- Add tests that a fresh database creates the required core tables.
- Add tests that migration version `1` is recorded.
- Add tests that repeated migration is idempotent.
- Add tests that the migration runner rejects an invalid existing schema version.

Implementation checklist:

- use standard-library `sqlite3` only in the storage layer.
- keep SQL migrations explicit and versioned.
- expose a small runner API that accepts a database path or connection.
- avoid protocol decoding, map mutation, UI, serial I/O, and export behavior.

Acceptance:

- `tests/storage/test_migration.py` passes.
- all protocol/domain/storage tests pass.
- ruff passes for app package and relevant tests.
- a temporary SQLite database can be migrated repeatedly without duplicate rows or schema drift.

Known follow-up risk:

- `uv --native-tls build --wheel` currently fails on a pre-existing Hatch
  `force-include` duplicate for `mir/core/engine/memory/migrations`; this is
  outside the P3.S1 migration-runner scope but should be fixed before packaging.

## Completed Slice Ticket - P3.S2 Session And Frame Repositories

Goal:

- Persist capture sessions, raw frame events, decoded frame facts, diagnostics, and transaction facts in the project SQLite database.

Expected file changes:

- `src/modbus_live_scan/storage/session_repository.py`
- `tests/storage/test_session_repository.py`
- `tasks/tdd.json`

Test-first checklist:

- Add tests for creating, closing, and reading capture sessions.
- Add tests for inserting raw frame evidence with stable ordering.
- Add tests for storing decoded frame payload JSON and diagnostics.
- Add tests for storing transaction facts with request/response frame references.

Implementation checklist:

- consume P3.S1 migration runner and temporary migrated SQLite databases.
- use standard-library `sqlite3` and explicit transactions.
- preserve timestamps, raw hex, source frame IDs, statuses, and diagnostics.
- keep map repositories, map mutation, export, UI, and serial I/O out of scope.

Acceptance:

- `tests/storage/test_session_repository.py` passes.
- all protocol/domain/storage tests pass.
- ruff passes for app package and relevant tests.
- stored session/frame/transaction evidence can be read back deterministically.

Known follow-up risk:

- The current `decoded_frames` schema has one JSON payload column, so decoded
  diagnostics are preserved inside that JSON payload instead of a separate
  diagnostics column.

## Completed Slice Ticket - P3.S3 Map, Annotation, And Settings Repositories

Goal:

- Persist observed maps, display rules, bit labels, annotations, and serial profiles in the project SQLite database.

Expected file changes:

- `src/modbus_live_scan/storage/map_repository.py`
- `tests/storage/test_map_repository.py`
- `tasks/tdd.json`

Test-first checklist:

- Add tests for upserting and reading map cells by slave/table/address.
- Add tests for preserving display format rule IDs separately from raw values.
- Add tests for persisting bit labels and annotations.
- Add tests for default `9600 8E1` serial profile creation or retrieval.

Implementation checklist:

- consume P3.S1 migration runner and P2 map/format domain contracts.
- use standard-library `sqlite3` and explicit transactions.
- keep map updates, session/frame repositories, export, UI, and serial I/O out of scope.
- preserve project-scoped annotations and settings.

Acceptance:

- `tests/storage/test_map_repository.py` passes.
- all protocol/domain/storage tests pass.
- ruff passes for app package and relevant tests.
- map cells, format rules, bit labels, annotations, and serial profiles round-trip deterministically.

Known follow-up risk:

- Annotation upsert is repository-level because the v1 schema has no unique
  constraint on `(project_id, target_type, target_ref)`.

## Completed Slice Ticket - P3.S4 CSV Map Export

Goal:

- Export selected slave/table maps as spreadsheet-readable CSV from stored project data.

Expected file changes:

- `src/modbus_live_scan/export/csv_maps.py`
- `tests/export/test_csv_maps.py`
- `tasks/tdd.json`

Test-first checklist:

- Add tests for a stable CSV header.
- Add tests that rows include address, raw value, display value, format, labels, status/confidence, source, timestamp, and notes.
- Add tests for empty annotations and missing format rules.
- Add tests for deterministic ordering by table/address.

Implementation checklist:

- consume P3.S3 map repository data and P2 display formatting contracts.
- keep export read-only and side-effect free.
- use standard-library `csv`/`io` only.
- avoid UI, serial I/O, map mutation, and JSONL export behavior.

Acceptance:

- `tests/export/test_csv_maps.py` passes.
- all protocol/domain/storage/export tests pass.
- ruff passes for app package and relevant tests.
- CSV output is deterministic and includes raw/display separation.

## Completed Slice Ticket - P3.S5 JSONL Event Exports

Goal:

- Export raw, decoded, transaction, and map-update logs as deterministic JSONL from stored project data.

Expected file changes:

- `src/modbus_live_scan/export/jsonl_logs.py`
- `tests/export/test_jsonl_logs.py`
- `tasks/tdd.json`

Test-first checklist:

- Add tests that each line is valid JSON.
- Add tests for raw frame, decoded frame, transaction, and map-update record shapes.
- Add tests for stable ordering and source IDs.
- Add tests that empty result sets still produce valid empty JSONL strings.

Implementation checklist:

- consume P3.S2 session/frame/transaction repository data and direct map-update rows where needed.
- keep export read-only and side-effect free.
- use standard-library `json` only.
- avoid UI, serial I/O, CSV export behavior, and map mutation.

Acceptance:

- `tests/export/test_jsonl_logs.py` passes.
- all protocol/domain/storage/export tests pass.
- ruff passes for app package and relevant tests.
- JSONL output preserves session, frame, transaction, and map-update evidence order.

## Completed Slice Ticket - P4.S1 App Shell And Project Flow

Goal:

- Create the initial PySide6 application shell and project create/open flow for replay-first workspace use.

Expected file changes:

- `src/modbus_live_scan/app/application.py`
- `src/modbus_live_scan/ui/main_window.py`
- `tests/ui/test_app_shell.py`
- `tasks/tdd.json`

Test-first checklist:

- Add tests that the app shell can be constructed and closed without serial hardware.
- Add tests that create/open project flow uses the P3 migration runner.
- Add tests that invalid project DB paths surface diagnostics.
- Add tests that the workspace starts on the scan/replay workspace with RX-only status visible.

Implementation checklist:

- follow `DESIGN.md` and the `ui-design` gate before UI code.
- use `QMainWindow`, connection toolbar, central splitter placeholder, bottom log placeholder, and status bar.
- keep protocol decoding, serial capture, map table models, and export actions out of scope.
- avoid serial TX controls and keep RX-only status text present.

Acceptance:

- `tests/ui/test_app_shell.py` passes.
- all protocol/domain/storage/export/ui smoke tests pass.
- ruff passes for app package and relevant tests.
- the shell is testable without a COM port or live hardware.

## Completed Slice Ticket - P4.S2 Replay Source Integration

Goal:

- Provide a deterministic replay source from stored JSONL-style events and feed replayed events through the existing protocol/map/storage contracts without serial hardware.

Expected file changes:

- `src/modbus_live_scan/capture/replay_source.py`
- `tests/integration/test_replay_pipeline.py`
- `tasks/tdd.json`

Test-first checklist:

- Add tests that replay source emits events in stable order.
- Add tests that replayed decoded transactions produce the same observed map state as direct domain map update.
- Add tests that replay can pause/stop without corrupting session state.
- Add tests that replay path does not import PySide6 or pyserial.

Implementation checklist:

- consume P1/P2/P3 contracts instead of re-decoding raw bytes in UI.
- keep live serial capture, UI table models, and worker threads out of scope.
- keep replay deterministic and testable from small in-memory fixtures.
- avoid serial TX paths.

Acceptance:

- `tests/integration/test_replay_pipeline.py` passes.
- all protocol/domain/storage/export/ui/integration tests pass.
- ruff passes for app package and relevant tests.
- replay can produce map/storage evidence without COM port hardware.

Main verification:

- focused replay integration: 6 passed.
- protocol/domain/storage/export/ui/integration regression: 166 passed.
- ruff for app package and relevant tests: passed.
- repo-agent-management verifier: passed.

## Completed Slice Ticket - P4.S3 Slave List And Map Table

Goal:

- Show observed slaves and the selected slave map table using PySide6 model/view classes while keeping replay UI testable without serial hardware.

Expected file changes:

- `src/modbus_live_scan/ui/map_table_model.py`
- `tests/ui/test_map_table_model.py`
- `tasks/tdd.json`

Test-first checklist:

- Add tests that observed slave IDs are exposed in stable order.
- Add tests that selected table rows show address, raw value, display value, status, confidence, and last-seen time.
- Add tests that switching slave/table preserves deterministic selection state.
- Add tests that status is represented by text plus a non-color-only role/icon signal.
- Add tests that the model has no serial or pyserial import boundary.

Implementation checklist:

- use Qt model/view classes for the table surface.
- consume `domain.map` and existing display metadata rather than re-decoding protocol bytes.
- keep cell detail editing, export actions, live capture, and serial workers out of scope.
- keep map table as the primary workspace surface described by `DESIGN.md`.

Acceptance:

- `tests/ui/test_map_table_model.py` passes.
- all protocol/domain/storage/export/ui/integration tests pass.
- ruff passes for app package and relevant tests.
- map table model remains usable without a COM port or live hardware.

Main verification:

- focused map table model tests: 6 passed.
- protocol/domain/storage/export/ui/integration regression: 172 passed.
- ruff for app package and relevant tests: passed.
- repo-agent-management verifier: passed.

## Completed Slice Ticket - P4.S4 Details, Formatting, And Bit Labels

Goal:

- Add selected-cell detail models for address/source metadata, display formatting, bit labels, and notes while preserving raw captured values.

Expected file changes:

- `src/modbus_live_scan/ui/cell_detail_model.py`
- `tests/ui/test_cell_detail_model.py`
- `tasks/tdd.json`

Test-first checklist:

- Add tests that selected-cell summaries expose address, reference, raw value, display value, status, confidence, source frame, first seen, and last seen.
- Add tests that display mode changes update formatted display text without changing `MapCell.raw_value`.
- Add tests that bit label rows expose bit index, label, active state, zero/one text where available, and stable display text.
- Add tests that annotation name/note edits return a new immutable cell/map snapshot and do not mutate the input cell.
- Add tests that the detail model has no serial, pyserial, capture worker, export, or protocol decode import boundary.

Implementation checklist:

- consume `domain.map`, `domain.format_rules`, and annotation metadata.
- keep persistence wiring, dialogs, export actions, live capture, and serial workers out of scope.
- expose compact data models suitable for a right-side inspector.
- keep raw captured values separate from display rules and annotations.

Acceptance:

- `tests/ui/test_cell_detail_model.py` passes.
- all protocol/domain/storage/export/ui/integration tests pass.
- ruff passes for app package and relevant tests.
- selected-cell details remain testable without a COM port or live hardware.

Main verification:

- focused cell detail model tests: 7 passed.
- protocol/domain/storage/export/ui/integration regression: 179 passed.
- ruff for app package and relevant tests: passed.
- repo-agent-management verifier: passed.

## Completed Slice Ticket - P4.S5 Diagnostics And Export Actions

Goal:

- Add replay-safe diagnostics and export action services for map CSV and JSONL evidence logs while keeping RX-only status visible and invalid evidence inspectable.

Expected file changes:

- `src/modbus_live_scan/ui/export_actions.py`
- `tests/ui/test_export_actions.py`
- `tasks/tdd.json`

Test-first checklist:

- Add tests that map CSV export action returns deterministic output for selected slave/table using existing export contract.
- Add tests that JSONL action routes raw, decoded, transaction, and map-update log types to existing JSONL exporters.
- Add tests that diagnostics summary rows expose invalid frames, transaction warnings, and export results with text plus semantic marker.
- Add tests that RX-only status text remains available from the action/service boundary.
- Add tests that export actions reject unsupported log/export types with clear diagnostics.
- Add tests that import boundaries exclude serial, pyserial, protocol decode, and live capture workers.

Implementation checklist:

- consume `export.csv_maps`, `export.jsonl_logs`, `storage.map_repository`, and `storage.session_repository`.
- keep actual file dialogs, QFileDialog widgets, live serial capture, and COM-port behavior out of scope.
- return strings/records for UI commands to write or preview later.
- keep invalid frames and diagnostics visible as evidence, not hidden exceptions.

Acceptance:

- `tests/ui/test_export_actions.py` passes.
- all protocol/domain/storage/export/ui/integration tests pass.
- ruff passes for app package and relevant tests.
- replay workspace can inspect diagnostics and produce CSV/JSONL evidence without serial hardware.

Main verification:

- focused export action tests: 6 passed.
- protocol/domain/storage/export/ui/integration regression: 185 passed.
- ruff for app package and relevant tests: passed.
- repo-agent-management verifier: passed.

## Completed Slice Ticket - P5.S1 Serial Profile And Port Discovery

Goal:

- Add serial profile validation and a Windows COM-port discovery adapter for live RX setup while preserving the MVP's RX-only/no-TX boundary.

Expected file changes:

- `src/modbus_live_scan/capture/serial_profiles.py`
- `tests/capture/test_serial_profiles.py`
- `tasks/tdd.json`

Test-first checklist:

- Add tests that the default serial profile is `9600 8E1` with positive timeout settings.
- Add tests that baud rate, data bits, parity, stop bits, and timeout validation reject unsupported/unsafe values.
- Add tests that profile records can round-trip to existing P3 serial profile storage fields.
- Add tests that port discovery consumes an injected provider and returns stable Windows COM-port records in deterministic order.
- Add tests that unavailable provider errors become diagnostics rather than crashes.
- Add tests that no serial write/TX API is exposed.

Implementation checklist:

- keep live serial worker, byte reads, protocol pipeline, and UI widgets out of scope.
- use dependency injection for port discovery so tests do not require hardware.
- do not import PySide6 or protocol decode modules.
- avoid opening COM ports in the discovery adapter unless explicitly supplied by a provider abstraction.

Acceptance:

- `tests/capture/test_serial_profiles.py` passes.
- all protocol/domain/storage/export/ui/integration/capture tests pass.
- ruff passes for app package and relevant tests.
- no normal product API exposes serial writes or active polling.

Main verification:

- focused serial profile tests: 9 passed.
- protocol/domain/storage/export/ui/integration/capture regression: 194 passed.
- in-scope ruff for `serial_profiles.py` and `test_serial_profiles.py`: passed.
- repo-agent-management verifier: passed.
- full `ruff check src tests` remains blocked by pre-existing out-of-scope `src/mir/cli` lint issues.

## Completed Slice Ticket - P5.S2 RX Worker Thread

Goal:

- Add a live serial RX worker thread abstraction that reads timestamped byte chunks from an injected/fake serial object and stops cleanly, while preserving the RX-only/no-TX product boundary.

Expected file changes:

- `src/modbus_live_scan/capture/serial_worker.py`
- `tests/capture/test_serial_worker.py`
- `tasks/tdd.json`

Test-first checklist:

- Add tests that the worker reads bytes from a fake serial object and emits timestamped byte chunks.
- Add tests that empty reads do not emit chunks and do not busy-loop in deterministic step mode.
- Add tests that serial read errors become diagnostics rather than crashing the caller.
- Add tests that stop closes or releases the fake serial resource promptly.
- Add tests that repeated start and stop does not leak worker ownership.
- Add tests that the worker boundary exposes no public write/TX/transmit/send API and never calls fake serial `write`.

Implementation checklist:

- consume the P5.S1 `SerialProfile` for timeout/profile values.
- use injection for the serial object/factory so tests do not require hardware.
- keep protocol decode, frame assembly, storage, UI widgets, and map mutation out of scope.
- keep the implementation safe for later PySide6 orchestration but do not wire UI controls in this slice.

Acceptance:

- `tests/capture/test_serial_worker.py` passes.
- all protocol/domain/storage/export/ui/integration/capture tests pass.
- ruff passes for app package and relevant tests.
- fake serial lifecycle proves normal product code reads RX bytes only.

Main verification:

- focused serial worker tests: 12 passed.
- protocol/domain/storage/export/ui/integration/capture regression: 206 passed.
- in-scope ruff for `serial_worker.py` and `test_serial_worker.py`: passed.
- repo-agent-management verifier: passed.
- full `ruff check src tests` remains blocked by pre-existing out-of-scope `src/mir/cli` lint issues.

## Completed Slice Ticket - P5.S3 Live Capture Session Orchestration

Goal:

- Compose fake serial RX chunks through the existing RTU frame assembly, ADU/function decode, transaction matching, map mutation, and session storage contracts so a live-like stream produces the same observed map and evidence rows as replay.

Expected file changes:

- `src/modbus_live_scan/capture/live_capture.py`
- `tests/integration/test_live_capture_pipeline.py`
- `tasks/tdd.json`

Test-first checklist:

- Add tests that a fake serial request/response stream records a capture session, raw frame evidence, decoded frame evidence, transaction facts, and observed map cells.
- Add tests that live-like fake traffic produces the same slave map as the equivalent replay records.
- Add tests that invalid CRC/timing-incomplete frames are stored as evidence but do not mutate the observed map.
- Add tests that session close flushes pending assembler frames and expires pending transaction timeouts.
- Add tests that repeated start/stop does not leak serial worker ownership.
- Add import-boundary tests that orchestration imports no PySide6 widgets and exposes no TX/write/transmit/send API.

Implementation checklist:

- use P5.S2 `SerialRxWorker` with injected fake serial/clock in tests.
- use existing `RtuFrameAssembler`, `decode_adu`, `decode_function`, `TransactionMatcher`, `apply_transaction_fact`, `SessionRepository`, and `MapRepository` contracts.
- keep UI widgets, file dialogs, packaging, long-run tuning, and live diagnostics presentation out of scope.
- persist evidence with deterministic timestamps suitable for JSONL export.

Acceptance:

- `tests/integration/test_live_capture_pipeline.py` passes.
- all protocol/domain/storage/export/ui/integration/capture tests pass.
- ruff passes for app package and relevant tests.
- repeated fake live sessions close cleanly without exposing serial writes.

Main verification:

- focused live capture pipeline tests: 5 passed.
- protocol/domain/storage/export/ui/integration/capture regression: 211 passed.
- in-scope ruff for `live_capture.py` and `test_live_capture_pipeline.py`: passed.
- repo-agent-management verifier: passed.
- full `ruff check src tests` remains blocked by pre-existing out-of-scope `src/mir/cli` lint issues.

## Completed Slice Ticket - P5.S4 Live Diagnostics

Goal:

- Expose live serial, frame, transaction, and capture-counter diagnostics as compact domain/UI-ready records so bad settings, CRC/timing errors, serial errors, and transaction warnings stay visible while valid traffic continues updating maps.

Expected file changes:

- `src/modbus_live_scan/capture/live_diagnostics.py`
- `tests/capture/test_live_diagnostics.py`
- `tasks/tdd.json`

Test-first checklist:

- Add tests that serial worker diagnostics become actionable rows with text, severity, semantic marker, and evidence refs.
- Add tests that live capture counters summarize bytes, valid frames, invalid frames, transactions, and map updates.
- Add tests that CRC and timing errors from stored raw frames become diagnostic rows.
- Add tests that transaction timeout/orphan/exception/ambiguous states become warning/error rows without hiding confirmed traffic.
- Add tests that valid traffic can coexist with invalid frames and diagnostics in one summary.
- Add import-boundary tests that diagnostics models import no PySide6 widgets, no serial hardware adapter, no file dialogs, and expose no TX/write/transmit/send API.

Implementation checklist:

- reuse existing P4 export action diagnostic row conventions where helpful.
- consume `LiveCaptureResult`, `LiveCaptureCounters`, `SerialWorkerDiagnostic`, and `SessionRepository` rows without mutating capture/session state.
- keep capture orchestration, UI widgets, serial port opening, export writing, and packaging out of scope.
- ensure status is not color-only: include severity text plus semantic marker.

Acceptance:

- `tests/capture/test_live_diagnostics.py` passes.
- all protocol/domain/storage/export/ui/integration/capture tests pass.
- ruff passes for app package and relevant tests.
- live diagnostics explain bad settings, CRC/timing errors, serial errors, and transaction warnings while confirmed traffic remains visible.

Main verification:

- focused live diagnostics tests: 6 passed.
- protocol/domain/storage/export/ui/integration/capture regression: 217 passed.
- in-scope ruff for `live_diagnostics.py` and `test_live_diagnostics.py`: passed.
- repo-agent-management verifier: passed.
- full `ruff check src tests` remains blocked by pre-existing out-of-scope `src/mir/cli` lint issues.

## Completed Slice Ticket - P6.S1 Long Capture Performance

Goal:

- Add deterministic long replay/live-capture performance guardrails for larger maps and evidence logs so field hardening has measurable batching, indexing, and bounded-update checks.

Expected file changes:

- `tests/integration/test_long_replay_performance.py`
- `src/modbus_live_scan/capture/live_capture.py` if batching/counter behavior needs a minimal performance-safe adjustment.
- `src/modbus_live_scan/storage/map_repository.py` or `src/modbus_live_scan/storage/migrations/001_initial.sql` only if a test exposes a concrete missing index or write bottleneck.
- `tasks/tdd.json`

Test-first checklist:

- Add a long replay/fake-live fixture that updates a multi-slave, multi-address map deterministically without hardware.
- Add assertions for bounded counters and map size, not wall-clock-only flaky thresholds.
- Add a conservative runtime guard using `time.perf_counter()` only with generous bounds and deterministic local fixtures.
- Add tests that batched or repeated map updates do not create duplicate map cells.
- Add tests that export/log query paths remain usable after the long capture fixture.

Implementation checklist:

- prefer deterministic structural performance checks over fragile timing assertions.
- avoid UI widget work, packaging, PyInstaller, and broad storage refactors.
- keep RX-only import/API boundaries intact.
- if indexing changes are needed, keep migration idempotent and verify storage tests.

Acceptance:

- `tests/integration/test_long_replay_performance.py` passes.
- all protocol/domain/storage/export/ui/integration/capture tests pass.
- ruff passes for app package and relevant tests.
- long fixture confirms bounded map growth and usable evidence export/query behavior.

Main verification:

- focused long replay performance tests: 2 passed.
- protocol/domain/storage/export/ui/integration/capture regression: 219 passed.
- in-scope ruff for `live_capture.py` and `test_long_replay_performance.py`: passed.
- repo-agent-management verifier with `jsonschema`: passed.
- full `ruff check src tests` remains blocked by pre-existing out-of-scope `src/mir/cli` lint issues.

## Completed Slice Ticket - P6.S2 Session Browser And Replay

Goal:

- Add a UI-ready session browser/replay inspection model so closed capture sessions can be listed, selected, inspected, and connected to stored evidence without serial hardware.

Expected file changes:

- `tests/ui/test_session_browser.py`
- `src/modbus_live_scan/ui/session_browser_model.py`
- `tasks/tdd.json`

Test-first checklist:

- Add tests that closed sessions list with stable IDs, labels, status, timestamps, and evidence counts.
- Add tests that selecting a session exposes raw/decoded/transaction/map evidence refs for replay inspection.
- Add tests that latest-session and selected-session map summaries can be compared where persisted map evidence exists.
- Add tests that empty projects and open/incomplete sessions render explicit non-color-only statuses.
- Add import-boundary tests that the model has no serial hardware dependency and exposes no TX/write/transmit/send API.

Implementation checklist:

- apply the `ui-design` gate before implementation.
- consume `SessionRepository`, `MapRepository`, and existing replay/export evidence shapes without mutating capture state.
- keep PySide6 widgets, live serial capture, packaging, and broad app-shell rewiring out of scope.
- keep labels/statuses text-based so color is never the only signal.

Acceptance:

- `tests/ui/test_session_browser.py` passes.
- all protocol/domain/storage/export/ui/integration/capture tests pass.
- ruff passes for app package and relevant tests.
- closed sessions can be reopened/inspected through deterministic UI-ready model state.

Main verification:

- focused session browser tests: 4 passed.
- protocol/domain/storage/export/ui/integration/capture regression: 223 passed.
- in-scope ruff for `session_browser_model.py` and `test_session_browser.py`: passed.
- repo-agent-management verifier with `jsonschema`: passed.
- full `ruff check src tests` remains blocked by pre-existing out-of-scope `src/mir/cli` lint issues.

## Completed Slice Ticket - P6.S3 UI Polish And Accessibility

Goal:

- Tighten the dense engineering UI accessibility contract so keyboard workflows, accessible names, status text, and evidence readability are testable before packaging.

Expected file changes:

- `tests/ui/test_accessibility_contract.py`
- `src/modbus_live_scan/ui/main_window.py`
- `src/modbus_live_scan/ui/map_table_model.py` if raw evidence font roles need a minimal model adjustment.
- `tasks/tdd.json`

Test-first checklist:

- Add tests for keyboard shortcuts covering project create/open, export, and COM-port refresh.
- Add tests that icon-only or compact toolbar controls have accessible names and tooltips.
- Add tests that RX-only and status-bar text are accessible and not color-only.
- Add tests that table/log tabs and evidence views have meaningful accessible names.
- Add tests that raw protocol evidence columns use a fixed-pitch font role where practical.

Implementation checklist:

- keep the workspace dense and widget-native per `DESIGN.md`.
- avoid layout rewrites, session browser changes, live capture changes, and packaging work.
- keep status text explicit; color or style must not be the only signal.
- prefer small metadata additions over visual restyling.

Acceptance:

- `tests/ui/test_accessibility_contract.py` passes.
- all UI/session browser tests pass.
- ruff passes for app package and relevant tests.
- UI contracts cover keyboard workflow, accessible names/tooltips, text status, and raw evidence readability.

Main verification:

- focused accessibility contract tests: 4 passed.
- UI regression: 34 passed.
- protocol/domain/storage/export/ui/integration/capture regression: 227 passed.
- in-scope ruff for `main_window.py`, `map_table_model.py`, and `test_accessibility_contract.py`: passed.
- repo-agent-management verifier with `jsonschema`: passed.
- full `ruff check src tests` remains blocked by pre-existing out-of-scope `src/mir/cli` lint issues.

## Completed Slice Ticket - P6.S4 Windows Packaging

Goal:

- Add verifiable Windows packaging support for the MVP executable while keeping the smoke path independent of live serial hardware.

Expected file changes:

- `tests/test_project_metadata.py`
- `tests/test_windows_packaging.py`
- `pyproject.toml`
- `src/modbus_live_scan/app/__main__.py`
- `src/modbus_live_scan/app/packaging_smoke.py`
- `packaging/windows/modbus-live-scan.spec`
- `tasks/tdd.json`

Test-first checklist:

- Add tests that wheel package metadata does not force-include files already inside declared packages.
- Add tests that PyInstaller spec targets the app entrypoint, names the executable `modbus-live-scan`, and bundles storage migrations plus the RX-only wiring guide.
- Add tests that packaging smoke can create/open a project DB and export CSV/JSONL evidence without serial hardware.
- Add tests or smoke command coverage for the app entrypoint packaging-smoke mode.

Implementation checklist:

- remove the known Hatch `force-include` duplicate rather than broadening build config.
- keep normal GUI startup simple: create `QApplication`, `ProjectController`, and `MainWindow`.
- keep smoke mode deterministic, temporary-path friendly, and RX-only.
- avoid installer-format decisions and live COM-port requirements.

Acceptance:

- `uv --native-tls build --wheel` succeeds.
- PyInstaller static packaging tests pass.
- packaging smoke helper tests pass without serial hardware.
- targeted app/UI/export/storage tests pass.

Main verification:

- focused packaging tests: 8 passed initially; 5 Windows packaging tests passed after repeat-smoke hardening.
- protocol/domain/storage/export/ui/integration/capture/project/packaging regression: 236 passed.
- in-scope ruff for packaging tests and app entry modules: passed.
- `uv --native-tls build --wheel`: passed and produced `dist/modbus_live_scan-0.1.0-py3-none-any.whl`.
- `uv --native-tls run --with pyinstaller pyinstaller --noconfirm --clean packaging/windows/modbus-live-scan.spec`: passed and produced `dist/modbus-live-scan/`.
- packaged executable smoke with `Start-Process -Wait`: passed twice against the same output directory and produced project DB plus CSV/raw/decoded/transaction/map-update JSONL artifacts.
- repo-agent-management verifier with `jsonschema`: passed.
- full `ruff check src tests` remains blocked by pre-existing out-of-scope `src/mir/cli` lint issues.

## Future User Decisions

No decision is required for the completed P6 MVP implementation gate.

Decisions that can wait until later phases:

- exact packaging installer format for Windows.
- whether future device profile import/export is JSON, YAML, or another schema.
- whether active polling is ever allowed after MVP. This requires a separate
  safety ADR before any implementation.
