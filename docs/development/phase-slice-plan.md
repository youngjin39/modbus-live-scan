---
title: Phase And Slice Implementation Plan
keywords: [phase, slice, implementation, backlog, modbus, live-scan]
related: [DESIGN.md, docs/product/mvp-roadmap.md, docs/product/program-design.md, docs/architecture/module-blueprints.md, docs/development/tdd-strategy.md, docs/development/implementation-phase-tdd-matrix.md, tasks/tdd.json]
created: 2026-06-03
last_used: 2026-06-03
---

# Phase And Slice Implementation Plan

This plan breaks Modbus Live Scan into product phases and implementation
slices.

Definitions:

- Phase: a product-level milestone with a clear user-visible capability.
- Slice: a small, testable implementation unit that can be designed, built,
  reviewed, and verified independently.
- Gate: the evidence required before the next phase starts.

Every code slice must create or update the corresponding entry in
`tasks/tdd.json` before implementation files are edited.
The slice-level testing approach is defined in
[TDD Strategy](tdd-strategy.md).
The combined implementation phase and TDD gate matrix is defined in
[Implementation Phase And TDD Matrix](implementation-phase-tdd-matrix.md).

## Phase Map

| Phase | Name | User value | Primary verification |
|---|---|---|---|
| P0 | Harness And App Skeleton | The repository is ready for product work. | harness checks, package smoke tests |
| P1 | Protocol Core | RTU bytes can become validated decoded events. | protocol unit tests |
| P2 | Observed Map Engine | decoded traffic can update slave maps safely. | map mutation and transaction tests |
| P3 | Project Storage And Export | sessions, maps, and logs are durable and exportable. | SQLite/export tests |
| P4 | Replay Workspace UI | operators can inspect captured data without hardware. | UI model tests and replay smoke tests |
| P5 | Live Serial Capture | generic Windows COM ports can feed the scanner. | serial worker and integration tests |
| P6 | Field Hardening And Packaging | the MVP is usable repeatedly in the field. | long-run, packaging, and UX checks |

## Cross-Phase Invariants

- Normal product operation is RX-only.
- The app must not call serial write APIs in MVP operation.
- CRC-invalid frames never mutate maps.
- Map data must keep raw protocol value, display rule, and user annotation
  separate.
- UI must show confidence for inferred or unpaired traffic.
- Exports must be reproducible from the project SQLite database.
- Replay fixtures must be usable before real hardware is connected.

## P0 - Harness And App Skeleton

Status: mostly complete.

Goal: turn the public harness into a product-specific Windows desktop app
workspace.

### P0.S1 Repository Bootstrap

Scope:

- Preserve upstream harness as `harness-upstream`.
- Register `modbus-live-scan` as the active product profile.
- Remove example repositories from active loading.

Outputs:

- `.mir/repo-profile.toml`
- `config/repos/modbus-live-scan.json`
- harness profile report under `tasks/reports/`

Verification:

- repository management schema check passes.
- active repository config resolves to the current workspace.

### P0.S2 Product Package Skeleton

Scope:

- Convert package metadata from harness template to Modbus Live Scan.
- Add `src/modbus_live_scan` package boundaries.
- Add smoke tests for entrypoint, protocol constants, and RX-only safety.

Outputs:

- `pyproject.toml`
- `src/modbus_live_scan/`
- `tests/test_project_metadata.py`
- `tests/protocol/`

Verification:

- `python -m modbus_live_scan.app` exits successfully.
- pytest and ruff pass for the scaffold.

### P0.S3 Design Document Baseline

Scope:

- Capture product direction, requirements, protocol assumptions, UI workflow,
  storage/export plan, and safety boundary.

Outputs:

- `docs/product/`
- `docs/architecture/`
- `docs/protocol/`
- `docs/ui/`
- `docs/hardware/`
- ADRs 50-53.

Verification:

- design documents link from `README.md`.
- no unresolved design blockers remain for protocol-core implementation.

Gate:

- P0 exits when the app skeleton imports, the harness profile is product
  specific, and the first TDD ledger entry can be closed.

## P1 - Protocol Core

Goal: convert timestamped byte streams into valid Modbus RTU frame events and
decoded function facts without UI, SQLite, or hardware dependencies.

### P1.S1 CRC-16/A001

Scope:

- Implement official Modbus RTU CRC-16 using polynomial `0xA001`.
- Provide byte-order helpers for low-byte/high-byte RTU CRC fields.
- Reject frames with missing or mismatched CRC.

Inputs:

- known Modbus RTU CRC vectors.
- malformed frame vectors.

Outputs:

- `src/modbus_live_scan/protocol/crc.py`
- `tests/protocol/test_crc.py`

Verification:

- known vectors pass.
- single-bit mutation fails.
- short frames fail safely.

### P1.S2 RTU Timing And Frame Assembly

Scope:

- Convert timestamped byte chunks into frame candidates.
- Use t1.5 and t3.5 timing derived from serial profile.
- Preserve timing diagnostics for ambiguous gaps.

Inputs:

- `SerialProfile`
- timestamped byte stream fixture.

Outputs:

- `src/modbus_live_scan/protocol/rtu_frame.py`
- `tests/protocol/test_rtu_frame.py`

Verification:

- contiguous bytes form one frame.
- t3.5 gap closes a frame.
- partial trailing frame is kept pending until timeout/flush.

### P1.S3 ADU/PDU Shape Decode

Scope:

- Parse slave address, function code, PDU, CRC, and exception bit.
- Validate legal slave address range and minimum lengths.
- Classify unknown function codes without crashing.

Outputs:

- `src/modbus_live_scan/protocol/adu.py`
- decode status models in `domain`.

Verification:

- valid ADUs decode into structured objects.
- invalid address, length, and CRC return diagnostics.
- unknown functions remain loggable.

### P1.S4 Public Function Decoders

Scope:

- Decode official MVP function codes: `01`, `02`, `03`, `04`, `05`, `06`,
  `0F`, `10`, and exception responses.
- Support both request and response shapes where they differ.
- Preserve zero-based protocol addresses internally.

Outputs:

- `src/modbus_live_scan/protocol/function_decode.py`
- function-specific tests.

Verification:

- read coil/discrete/register requests expose start address and quantity.
- read responses expose packed bit values or register values.
- single/multiple write requests expose target ranges and written values.
- exception responses expose exception code.

### P1.S5 Decode Event Contract

Scope:

- Define stable domain events for raw frame, decoded frame, and protocol
  diagnostics.
- Make event objects serialization-ready for later JSONL export.

Outputs:

- `src/modbus_live_scan/domain/events.py`
- event serialization tests.

Verification:

- event IDs and timestamps survive round-trip serialization.
- invalid frames can be represented without map mutation.

Gate:

- P1 exits when deterministic byte fixtures can produce decoded events with
  CRC and shape validation, and invalid frames are harmless.

## P2 - Observed Map Engine

Goal: infer request/response relationships and update observed slave maps.

### P2.S1 Transaction Matcher

Scope:

- Track pending requests by slave address, function code, range, and timestamp.
- Pair compatible responses.
- Emit confirmed, inferred, unpaired, timeout, and exception transaction states.

Outputs:

- `src/modbus_live_scan/protocol/transaction_matcher.py`
- `tests/protocol/test_transaction_matcher.py`

Verification:

- read request/response pairs match.
- wrong address, wrong function, or stale response does not match.
- broadcast requests are logged but do not mutate every slave map.

### P2.S2 Map Domain Model

Scope:

- Model slave maps for coils, discrete inputs, input registers, and holding
  registers.
- Store raw values, observed range, last source frame, status, confidence, and
  timestamps.

Outputs:

- `src/modbus_live_scan/domain/map.py`
- `tests/domain/test_map_models.py`

Verification:

- address and table identity are explicit.
- raw value and display metadata remain separate.

### P2.S3 Read Response Map Mutation

Scope:

- Apply confirmed read responses to the correct slave/table/address range.
- Expand maps as new addresses are observed.
- Mark requested-only ranges when the request is seen but no value arrives.

Outputs:

- `src/modbus_live_scan/domain/map_update.py`
- map mutation tests.

Verification:

- register values update one cell per register.
- bit-packed coil/discrete responses update one cell per bit.
- invalid or unpaired responses do not silently appear as confirmed values.

### P2.S4 Write Request Map Mutation

Scope:

- Reflect confirmed write transactions when request and response echo match.
- Mark single and multiple write targets with source transaction references.
- Keep write-only inferred values distinct from read-confirmed values.

Outputs:

- write mutation tests.

Verification:

- `05` and `06` update one target on confirmed echo.
- `0F` and `10` update ranges on confirmed echo.
- mismatched echo produces diagnostics instead of confirmed map updates.

### P2.S5 Display Rule Domain

Scope:

- Define display modes: bit list, decimal, hexadecimal, raw, and future compound
  numeric formats.
- Define per-bit labels for 16-bit register style and packed bit maps.

Outputs:

- `src/modbus_live_scan/domain/format_rules.py`
- format rule tests.

Verification:

- raw values can render as decimal and hex.
- bit labels can be attached without changing raw values.
- unsupported display mode is rejected or diagnosed.

Gate:

- P2 exits when replayed decoded events can build in-memory slave maps with
  confidence, status, formatting metadata, and no unsafe mutation path.

## P3 - Project Storage And Export

Goal: persist project state, capture evidence, map state, and user annotations
in one SQLite database per project, then export maps and event logs.

### P3.S1 SQLite Migration Runner

Scope:

- Create versioned migrations and migration table.
- Open one project database per workspace.
- Support fresh create and existing open.

Outputs:

- `src/modbus_live_scan/storage/migrations/`
- `src/modbus_live_scan/storage/migration.py`
- migration tests.

Verification:

- fresh DB creates all tables.
- migration version is recorded.
- repeated migration is idempotent.

### P3.S2 Session And Frame Repositories

Scope:

- Store sessions, raw frame events, decoded frames, diagnostics, and
  transactions.
- Preserve stable ordering and timestamps.

Outputs:

- repository modules under `storage`.
- repository round-trip tests.

Verification:

- replayed fixture can be stored and read back.
- invalid frames are stored as evidence.
- session close updates status and timestamps.

### P3.S3 Map, Annotation, And Settings Repositories

Scope:

- Store map cells, format rules, bit labels, annotations, and serial profiles.
- Keep annotations project-scoped and SQLite-first.

Outputs:

- storage repository modules.
- map/settings round-trip tests.

Verification:

- map cell updates are upserted correctly.
- serial default `9600 8E1` appears for new projects.
- annotations survive app restart.

### P3.S4 CSV Map Export

Scope:

- Export selected slave/table maps as CSV.
- Include address, raw value, display value, format, labels, status, confidence,
  and timestamps.

Outputs:

- `src/modbus_live_scan/export/csv_maps.py`
- export tests.

Verification:

- output is spreadsheet-readable.
- headers are stable.
- empty annotations still produce valid columns.

### P3.S5 JSONL Event Exports

Scope:

- Export raw, decoded, transaction, and map-update logs as JSONL.
- Preserve session ID, event ID, source frame IDs, timestamps, and diagnostics.

Outputs:

- `src/modbus_live_scan/export/jsonl_logs.py`
- JSONL schema tests.

Verification:

- each line is valid JSON.
- event order is stable.
- exported logs can be replayed or inspected independently.

Gate:

- P3 exits when a replay capture can be stored, reopened, and exported as CSV
  and JSONL without hardware or UI.

## P4 - Replay Workspace UI

Goal: give users a useful PySide6 workspace before live serial hardware is
needed.

### P4.S1 App Shell And Project Flow

Scope:

- Create main window shell.
- Add project create/open flow.
- Open SQLite project DB and show current project/session state.
- Apply the root `DESIGN.md` layout contract: working workspace first,
  connection toolbar, split panes, bottom log dock, and status bar.

Outputs:

- `src/modbus_live_scan/ui/main_window.py`
- `src/modbus_live_scan/app/application.py`
- UI smoke tests.

Verification:

- app starts and closes cleanly.
- project DB can be opened from UI flow.
- missing/invalid DB path surfaces diagnostics.
- workspace opens directly without a marketing/landing page.
- RX-only status location exists in the toolbar.

### P4.S2 Replay Source Integration

Scope:

- Provide a replay source from fixture JSONL or stored sessions.
- Feed replayed events into the same processing path used by live capture.

Outputs:

- `src/modbus_live_scan/capture/replay_source.py`
- replay integration tests.

Verification:

- replay produces deterministic maps.
- replay can pause/stop without corrupting session state.

### P4.S3 Slave List And Map Table

Scope:

- Show observed slaves.
- Show selected slave table with address, raw value, display value, status,
  confidence, and last-seen time.
- Use Qt model/view classes for table performance.

Outputs:

- UI table models and widgets.
- model tests.

Verification:

- observed slaves appear after replay.
- switching slave/table does not lose selection state unexpectedly.
- large map fixtures remain responsive enough for MVP.
- map table remains the largest workspace surface.
- status is represented by text plus color/icon, not color alone.

### P4.S4 Details, Formatting, And Bit Labels

Scope:

- Add side panel for selected cell details.
- Allow decimal, hex, raw, and bit display settings.
- Allow bit labels and cell notes.

Outputs:

- detail panel widgets.
- format/annotation UI tests where practical.

Verification:

- display mode changes update the table without changing raw value.
- bit labels persist through storage.
- notes appear in details and export.

### P4.S5 Diagnostics And Export Actions

Scope:

- Add decoded/transaction log panel.
- Add CSV and JSONL export actions.
- Surface RX-only indicator and wiring guide link.

Outputs:

- UI actions and dialogs.
- export smoke tests through UI service layer.

Verification:

- replay logs can be inspected.
- export actions write selected output files.
- RX-only status is always visible during capture setup.
- invalid frames and diagnostics remain visible as evidence.

Gate:

- P4 exits when a user can open a project, replay a capture, inspect maps, edit
  formatting/labels, and export evidence without serial hardware.

## P5 - Live Serial Capture

Goal: connect generic Windows COM ports through pyserial and feed the same
pipeline used by replay.

### P5.S1 Serial Profile And Port Discovery

Scope:

- Discover Windows COM ports.
- Store user-selected baud, data bits, parity, stop bits, and timeout.
- Default new projects to `9600 8E1`.

Outputs:

- `src/modbus_live_scan/capture/serial_profiles.py`
- settings tests.

Verification:

- saved settings reload.
- invalid serial profile is diagnosed.
- default profile is exactly `9600 8E1`.

### P5.S2 RX Worker Thread

Scope:

- Implement pyserial read loop in a worker thread.
- Emit timestamped byte chunks.
- Stop promptly on user request.

Outputs:

- `src/modbus_live_scan/capture/serial_worker.py`
- worker tests with fake serial object.

Verification:

- worker reads bytes and emits chunks.
- stop closes or releases serial resource.
- normal code path exposes no write command.

### P5.S3 Live Capture Session Orchestration

Scope:

- Connect serial worker to protocol processing and storage.
- Start/stop sessions from UI.
- Record counters for bytes, valid frames, invalid frames, transactions, and
  map updates.

Outputs:

- app service orchestration.
- integration tests with fake serial data.

Verification:

- live-like fake stream produces the same map as replay.
- session close flushes events.
- repeated start/stop does not leak worker ownership.

### P5.S4 Live Diagnostics

Scope:

- Show COM-port status, serial errors, frame timing diagnostics, CRC failures,
  and transaction timeouts.
- Keep diagnostics visible without blocking normal map display.

Outputs:

- diagnostics domain and UI models.
- tests for diagnostic event generation.

Verification:

- bad settings show actionable error.
- CRC/timing errors appear in logs.
- valid traffic continues after invalid frames.

Gate:

- P5 exits when the application can passively observe a generic COM-port byte
  stream, update maps live, and stop without transmitting.

## P6 - Field Hardening And Packaging

Goal: make the MVP usable repeatedly by technicians and engineers.

### P6.S1 Long Capture Performance

Scope:

- Batch DB writes.
- Add map/log query indexes where needed.
- Keep UI table updates bounded and responsive.

Verification:

- long replay fixture remains responsive.
- memory growth stays within agreed budget.

### P6.S2 Session Browser And Replay

Scope:

- Browse stored sessions inside a project.
- Replay or inspect previous sessions.
- Compare latest map against selected session where practical.

Verification:

- closed sessions can be reopened and inspected.
- exported evidence references the selected session.

### P6.S3 UI Polish And Accessibility

Scope:

- Review dense engineering UI layout.
- Improve keyboard navigation, table resizing, status color usage, and
  diagnostics readability.

Verification:

- main workflows fit common desktop sizes.
- important text does not overlap.
- status is not color-only.
- icon-only controls have accessible names and tooltips.
- `DESIGN.md` visual verification checklist passes.

### P6.S4 Windows Packaging

Scope:

- Add PyInstaller packaging configuration.
- Produce a Windows executable bundle.
- Include RX-only wiring guide and default resources.

Verification:

- packaged app starts on Windows.
- package can create/open a project DB.
- export actions work from packaged app.

Gate:

- P6 exits when the MVP can be packaged, installed/test-run on Windows, and used
  for a complete passive capture/replay/export workflow.

## Slice Execution Template

Use this template when starting a slice:

```text
Slice ID:
Phase:
Goal:
Files expected to change:
TDD ledger entry:
Inputs/fixtures:
Implementation steps:
Verification commands:
Acceptance notes:
```

## Recommended Immediate Next Slice

Next slice: `P1.S2 RTU Timing And Frame Assembly`.

Why:

- CRC helpers are now available.
- RTU frame boundaries are the next dependency before ADU/PDU decoding.
- It can be verified without UI, SQLite, or hardware.

Initial verification commands:

```powershell
$env:PYTHONPATH='src'
uv --native-tls run --no-project --with pytest python -m pytest tests/protocol/test_rtu_frame.py
uv --native-tls run --no-project --with ruff ruff check src/modbus_live_scan tests/protocol
```
