---
title: Overall Program Design
keywords: [program-design, product, architecture, modbus, live-scan]
related: [docs/product/product-direction.md, docs/product/concrete-program-design.md, docs/architecture/module-blueprints.md, docs/ui/workflows-and-wireframes.md]
created: 2026-06-03
last_used: 2026-06-03
---

# Overall Program Design

## Design Objective

Build a Windows desktop program that passively observes Modbus RTU traffic from
a generic UART-to-RS485 adapter, decodes valid traffic, and turns what appears
on the wire into a live slave-by-slave data map.

The concrete service, screen, and state breakdown is maintained in
[Concrete Program Design](concrete-program-design.md).

The program must meet three simultaneous goals:

- Field safety: no normal TX path and clear RX-only guidance.
- Protocol correctness: official Modbus RTU framing, CRC, function-code
  semantics, and map mutation rules.
- Operator usefulness: visible live maps, display formatting, annotations,
  diagnostics, SQLite persistence, CSV map export, and JSONL evidence logs.

## Operating Assumptions

| Topic | Assumption |
|---|---|
| OS | Windows first. |
| UI | PySide6 desktop UI. |
| Serial | Generic COM port through pyserial. |
| Adapter | Generic UART-to-RS485 adapter; no model-specific dependency. |
| Mode | Passive RX-only observation. |
| Serial default | 9600 baud, 8 data bits, even parity, 1 stop bit. |
| Storage | One SQLite database per project/workspace. |
| Map export | CSV. |
| Log export | JSONL for raw, decoded, transaction, and map-update logs. |

## User-Facing Product Flow

```mermaid
flowchart TD
  A["Create or open project"] --> B["Review RX-only wiring guidance"]
  B --> C["Select COM port and serial profile"]
  C --> D["Start capture"]
  D --> E["Observe slaves and diagnostics"]
  E --> F["Open slave map"]
  F --> G["Format values and label bits"]
  G --> H["Export CSV map or JSONL logs"]
  D --> I["Stop capture"]
  I --> J["Review stored session"]
```

## System Layers

| Layer | Responsibility | Owns |
|---|---|---|
| App shell | Project lifecycle and dependency wiring | startup, open/create project, session orchestration |
| Capture | COM-port receive loop and replay input | timestamped byte chunks, start/stop |
| Protocol | Modbus RTU frame and PDU interpretation | CRC, RTU timing, function decoders |
| Transaction | Request/response inference | pending requests, timeouts, confidence |
| Map | Slave/table/address state | map cells, value updates, source frames |
| Storage | Durable project state | SQLite repositories, migrations |
| Export | Evidence and map output | CSV maps, JSONL logs |
| UI | Operator workspace | PySide6 widgets, table models, dialogs |
| Safety | RX-only invariants | no-TX guard, warning text, wiring guide links |

## Primary Runtime Pipeline

```mermaid
flowchart LR
  COM["COM port / replay source"] --> CHUNK["Timestamped byte chunks"]
  CHUNK --> FRAME["RTU frame assembler"]
  FRAME --> CRC["CRC validator"]
  CRC --> DECODE["Function decoder"]
  DECODE --> MATCH["Transaction matcher"]
  MATCH --> MAP["Map updater"]
  MATCH --> LOG["Event log writer"]
  MAP --> DB["SQLite project DB"]
  LOG --> DB
  DB --> UI["PySide6 display models"]
  DB --> EXPORT["CSV / JSONL export"]
```

The UI should be able to consume either live events or replayed stored sessions.
This keeps the first UI useful before hardware capture is complete.

## Capture Session Lifecycle

```mermaid
stateDiagram-v2
  [*] --> NoProject
  NoProject --> ProjectOpen: create/open project DB
  ProjectOpen --> Configured: select serial profile
  Configured --> Capturing: start capture
  Capturing --> Capturing: receive/process/store events
  Capturing --> Stopping: stop requested
  Stopping --> SessionClosed: worker stopped and DB flushed
  SessionClosed --> Configured: start another session
  SessionClosed --> ProjectOpen: review/export
```

Session shutdown must flush queued events before marking the session closed.

## Data Ownership

| Data | Source of truth | Display/export source |
|---|---|---|
| raw frame evidence | SQLite `frame_events` | JSONL raw log, event table |
| decoded protocol facts | SQLite `decoded_frames` | decoded log table, JSONL decoded log |
| request/response pairing | SQLite `transactions` | transaction panel, JSONL transaction log |
| latest slave values | SQLite `map_cells` | slave map table, CSV export |
| user names/notes | SQLite `annotations` | map table/details panel |
| display formatting | SQLite `format_rules`, `bit_labels` | map table/details panel |
| serial defaults/settings | SQLite `serial_profiles` | connection toolbar |

## Map Semantics

The live map is an observed map, not a complete device declaration.

Map row states:

- `requested`: master requested this address/range but no response value was
  decoded yet.
- `observed`: a valid response or confirmed write produced a value.
- `stale`: value was observed before but not in the current time window.
- `error`: related transaction ended in timeout or exception.
- `annotated`: user added a name, note, format rule, or bit label.

The app must keep raw value and display rule separate. Changing a format rule
does not change captured data.

## Direction And Confidence

The program observes a single byte stream. Direction is inferred unless future
hardware exposes reliable direction metadata.

Confidence states:

- `confirmed`: request and response matched by address, function, range, and
  timing.
- `inferred`: valid frame shape was decoded, but pairing/direction remains
  partially inferred.
- `unpaired`: valid request or response candidate without a compatible pair.
- `invalid`: CRC, timing, length, address, or semantic validation failed.

The UI must show confidence rather than silently pretending every frame is fully
understood.

## MVP Implementation Contract

The first implementation should be built in this order:

1. Protocol core: CRC, timing, frame assembly, basic decoders.
2. Domain models and map update rules.
3. SQLite schema and repositories.
4. CSV/JSONL export.
5. Replay capture source.
6. PySide6 workspace that can display replayed/stored data.
7. pyserial live capture.
8. Packaging and field hardening.

Implementation changes should keep tests close to the affected module and run
the relevant protocol, storage, capture, export, and UI regressions before
release.
The full phase and slice breakdown is maintained in
[Phase And Slice Implementation Plan](../development/phase-slice-plan.md).

## Acceptance Criteria

MVP acceptance:

- The program starts as a Windows desktop app.
- The user can create/open a project DB.
- The user can inspect RX-only wiring guidance before capture.
- The user can select COM port settings with 9600 8E1 as the default.
- The program can receive or replay RTU bytes without writing to serial.
- CRC-valid frames are decoded and invalid frames are logged.
- Detected slave addresses appear in a slave list.
- Map tables update from confirmed transactions.
- The user can choose bit/decimal/hex display and label bits.
- The user can export selected maps as CSV.
- The user can export raw, decoded, transaction, and map-update logs as JSONL.

## Design Boundaries

Do not add active polling, write commands, or vendor-specific decoders in the
MVP. Those require separate decisions because they change the product safety
model or the protocol interpretation contract.
