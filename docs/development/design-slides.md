---
title: Development Design Slides
keywords: [slides, design, phase, slice, implementation, review]
related: [docs/development/phase-slice-plan.md, docs/product/program-design.md, docs/architecture/live-scan-architecture.md]
created: 2026-06-03
last_used: 2026-06-03
---

# Development Design Slides

This document is a slide-style review outline for the Modbus Live Scan
development plan. It is kept as Markdown so the same content can drive design
review, implementation planning, or a future PPT deck.

## Slide 1 - Product Mission

Build a Windows desktop tool that passively observes Modbus RTU traffic from an
existing RS-485 line, decodes valid traffic, and builds live slave maps without
transmitting bytes.

Key promise:

- observe live traffic.
- decode official Modbus RTU frames.
- map each slave address independently.
- preserve evidence through SQLite and JSONL.
- export maps as CSV.

## Slide 2 - Operating Context

The operator connects a UART-to-RS485 adapter to an already-working RS-485 bus
and opens the app on a Windows PC.

Default serial profile:

- 9600 baud.
- 8 data bits.
- even parity.
- 1 stop bit.

The settings are user-selectable and saved per project.

## Slide 3 - Product Boundary

MVP mode is passive RX-only.

Included:

- COM-port receive.
- RTU frame validation.
- request/response inference.
- live map updates.
- annotations and display rules.
- SQLite persistence.
- CSV/JSONL exports.

Excluded from MVP:

- active polling.
- Modbus writes.
- vendor-specific protocol assumptions.
- device profile import/export beyond the stored SQLite annotation model.

## Slide 4 - System Pipeline

```mermaid
flowchart LR
  RX["UART RX bytes"] --> Frame["RTU frame assembly"]
  Frame --> CRC["CRC validation"]
  CRC --> Decode["Function decode"]
  Decode --> Match["Transaction matching"]
  Match --> Map["Observed map update"]
  Map --> Store["SQLite project DB"]
  Store --> UI["PySide6 workspace"]
  Store --> Export["CSV / JSONL export"]
```

The same pipeline should work for both replay input and live serial input.

## Slide 5 - Core Data Model

Main entities:

- Project: one SQLite database.
- Session: one capture or replay run.
- Frame event: raw evidence with timing and CRC status.
- Decoded frame: protocol facts from a valid ADU/PDU.
- Transaction: request/response pairing and confidence.
- Map cell: latest observed value for a slave/table/address.
- Format rule: display style separate from captured raw value.
- Annotation: operator note, name, and bit labels.

## Slide 6 - Map Semantics

The map is observed, not declared.

Cell states:

- requested: range requested but no value confirmed.
- observed: value decoded from a valid confirmed transaction.
- stale: previously observed but not recently updated.
- error: related exception or timeout exists.
- annotated: user supplied metadata exists.

The UI must show confidence rather than hiding uncertainty.

## Slide 7 - Phase Overview

| Phase | Focus | Exit result |
|---|---|---|
| P0 | Harness and skeleton | app package and docs are ready |
| P1 | Protocol core | bytes decode into structured events |
| P2 | Map engine | decoded traffic mutates observed maps |
| P3 | Storage/export | project DB, CSV, and JSONL work |
| P4 | Replay UI | useful workspace without hardware |
| P5 | Live serial | generic COM-port RX capture works |
| P6 | Hardening/package | repeatable Windows field MVP |

## Slide 8 - P1 Protocol Core Slices

Protocol implementation order:

1. CRC-16/A001.
2. RTU timing and frame assembly.
3. ADU/PDU shape decode.
4. official public function decoders.
5. stable decoded event contract.

Phase exit:

- deterministic byte fixtures produce valid decoded events.
- CRC-invalid or malformed frames produce diagnostics only.

## Slide 9 - P2 Map Engine Slices

Map implementation order:

1. transaction matcher.
2. map domain model.
3. read response map mutation.
4. write echo map mutation.
5. display rule and bit label domain.

Phase exit:

- replayed protocol events can build in-memory maps per slave and table.
- raw values, display rules, and annotations are separate.

## Slide 10 - P3 Storage And Export Slices

Storage/export implementation order:

1. SQLite migration runner.
2. session and frame repositories.
3. map, annotation, and settings repositories.
4. CSV map export.
5. JSONL event exports.

Phase exit:

- replay data can be stored, reopened, and exported without UI or hardware.

## Slide 11 - P4 Replay Workspace Slices

UI implementation order:

1. app shell and project flow.
2. replay source integration.
3. slave list and map table.
4. details, formatting, and bit labels.
5. diagnostics and export actions.

Phase exit:

- operator can inspect and annotate a replayed session through PySide6.

## Slide 12 - P5 Live Capture Slices

Live capture implementation order:

1. serial profile and port discovery.
2. RX worker thread.
3. live capture session orchestration.
4. live diagnostics.

Phase exit:

- the app reads from a generic Windows COM port and updates maps live without
  transmitting.

## Slide 13 - P6 Field Hardening Slices

Hardening implementation order:

1. long capture performance.
2. session browser and replay.
3. UI polish and accessibility.
4. Windows packaging.

Phase exit:

- the MVP can be packaged and used for a full capture/replay/export workflow.

## Slide 14 - Verification Strategy

Verification layers:

- protocol unit tests for deterministic correctness.
- storage repository tests for durable state.
- export tests for CSV and JSONL output contracts.
- UI model and smoke tests for PySide6 workflows.
- fake serial integration tests before real hardware.
- packaged app smoke test on Windows.

Every implementation slice updates `tasks/tdd.json` before code edits.

## Slide 15 - Immediate Next Work

Start with `P1.S1 CRC-16/A001`.

The next implementation should:

- add known CRC vectors.
- implement CRC calculation and frame check helpers.
- verify short and corrupted frames fail safely.
- keep protocol code independent from UI, serial, and SQLite.

After that, move to `P1.S2 RTU Timing And Frame Assembly`.
