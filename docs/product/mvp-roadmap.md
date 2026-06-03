---
title: MVP Roadmap
keywords: [mvp, roadmap, phases, implementation, modbus]
related: [docs/product/product-direction.md, docs/architecture/implementation-structure.md, docs/development/phase-slice-plan.md]
created: 2026-06-03
last_used: 2026-06-03
---

# MVP Roadmap

This roadmap defines the MVP phase goals. The detailed implementation breakdown
lives in [Phase And Slice Implementation Plan](../development/phase-slice-plan.md)
and [Slice Backlog](../development/slice-backlog.md).

## Phase 1 - Protocol Core

Goal: prove Modbus RTU parsing without UI or hardware dependency.

Deliverables:

- CRC-16 implementation and tests.
- RTU frame assembler with timing inputs and tests.
- Function decoders for 01, 02, 03, 04, 05, 06, 0F, 10, and exceptions.
- Request/response transaction matcher.
- Map mutation rules.
- Recorded byte-stream replay fixture.

Acceptance:

- Protocol tests pass from deterministic byte arrays.
- Invalid CRC and malformed frames never update maps.
- Broadcast requests are logged but do not mutate all slave maps.

## Phase 2 - Storage And Export

Goal: make captured facts durable and exportable.

Deliverables:

- One project SQLite database.
- Migration/version table.
- Tables for sessions, frames, decoded frames, transactions, map cells,
  format rules, bit labels, and annotations.
- CSV map export.
- JSONL export for raw, decoded, transaction, and map-update logs.

Acceptance:

- A replayed capture can be stored and exported.
- CSV map export is spreadsheet-readable.
- JSONL logs preserve session and frame IDs.

## Phase 3 - PySide6 Live Workspace

Goal: provide the first useful desktop interface.

Deliverables:

- Main window with serial toolbar, slave list, map table, details panel, and log
  panel.
- Project open/create flow.
- Serial settings persisted in the project DB.
- RX-only indicator and wiring-guide link.
- Worker-thread capture updates delivered to UI without blocking.

Acceptance:

- UI can display replayed data without hardware.
- User can annotate cells and bits.
- User can export maps and logs from the UI.

## Phase 4 - Hardware Capture

Goal: connect generic UART-to-RS485 adapters.

Deliverables:

- COM-port scan and connect/disconnect.
- `pyserial` RX worker.
- Live frame counters and diagnostics.
- Capture session start/stop.

Acceptance:

- Capture works with a generic Windows COM port.
- The app does not call serial write APIs.
- Bad serial settings surface as diagnostics rather than silent failure.

## Phase 5 - Field Hardening

Goal: make the MVP comfortable for repeated field use.

Deliverables:

- Better project/session browser.
- Capture replay from stored sessions.
- Filter/search in logs and maps.
- UI polish and table performance tuning.
- PyInstaller packaging.

Acceptance:

- Long captures remain responsive.
- Exported evidence can be used for troubleshooting reports.
