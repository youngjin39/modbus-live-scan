---
title: Concrete Program Design
keywords: [program-design, concrete-design, product, implementation, modbus]
related: [docs/product/program-design.md, docs/architecture/live-scan-architecture.md, docs/ui/ui-ux-design-system.md]
created: 2026-06-03
last_used: 2026-06-03
---

# Concrete Program Design

This document turns the high-level product design into concrete behavior,
screens, services, data contracts, and phase-ready implementation boundaries.

## Product Definition

Modbus Live Scan is a Windows desktop engineering tool that passively observes
an existing Modbus RTU line through a generic UART-to-RS485 adapter. It reads
RX bytes only, decodes valid Modbus RTU frames, infers request/response
transactions, and builds live maps by slave address.

The application is not a Modbus master in the MVP. It does not poll, write, or
transmit. It is a passive observer and evidence tool.

## Operator Scenario

1. The operator opens or creates a project database.
2. The operator connects a UART-to-RS485 adapter to the existing RS-485 line
   according to the RX-only wiring guide.
3. The operator selects a COM port and serial profile.
4. The operator starts capture.
5. The application receives timestamped bytes and assembles RTU frame
   candidates.
6. Valid frames are decoded and paired into transactions where possible.
7. Slave addresses appear in the slave list.
8. Observed maps grow automatically as requests and responses reveal address
   ranges and values.
9. The operator inspects maps, changes display formats, labels bits, and adds
   notes.
10. The operator exports map CSV files and JSONL evidence logs.

## Application Surfaces

| Surface | Purpose | Primary data |
|---|---|---|
| Project shell | create/open project, recent projects, database status | project metadata |
| Connection toolbar | COM port, serial profile, connect/stop, RX-only status | serial settings, capture state |
| Slave navigator | detected slave addresses and health summary | slave snapshots, counters |
| Map workspace | table-specific observed values | map cells, format rules, annotations |
| Cell details | selected address/range configuration | raw value, display rule, bit labels, notes |
| Event log | raw/decoded/transaction evidence | frame events, decoded events, transactions |
| Diagnostics panel | capture health and protocol errors | counters, warnings, serial errors |
| Export flow | CSV and JSONL outputs | stored DB state |
| Replay flow | inspect stored sessions without hardware | saved sessions and events |

## Screen-Level Information Architecture

```text
MainWindow
  MenuBar
    File: New Project, Open Project, Recent Projects, Close Project, Exit
    Capture: Connect, Stop, Replay Session
    Export: Map CSV, Raw JSONL, Decoded JSONL, Transaction JSONL, Map Update JSONL
    View: Address Style, Table Columns, Theme
    Help: RX-Only Wiring Guide, About
  ConnectionToolbar
  QSplitter horizontal
    LeftRail
      SlaveNavigator
      DiagnosticsSummary
    CenterStack
      MapHeader
      TableTypeTabs
      MapTableView
    RightInspector
      CellSummary
      FormatEditor
      BitLabelEditor
      NotesEditor
  BottomDock
    EventLogTabs
    DiagnosticLog
  StatusBar
```

The default first screen is the main workspace. There is no landing page.

## Runtime Service Boundaries

| Service | Responsibility | Must not do |
|---|---|---|
| ProjectService | create/open/close project DB and active session context | parse Modbus bytes |
| SerialProfileService | validate and persist serial settings | open serial port directly |
| CaptureService | start/stop replay or serial source | mutate map state directly |
| ProtocolPipeline | assemble, validate, decode, and match frames | import PySide6 widgets |
| MapService | apply confirmed or inferred facts to observed maps | read from serial port |
| StorageService | persist sessions, frames, transactions, maps, annotations | decide display formatting policy |
| ExportService | produce CSV and JSONL outputs from DB state | mutate capture/session state |
| UiPresentationService | convert domain snapshots into table/detail models | decode raw RTU bytes |
| SafetyService | expose RX-only invariant and warning copy | enable TX in MVP |

## Capture Modes

### Replay Capture

Replay capture is implemented before live serial capture. It feeds deterministic
events or timestamped bytes into the same pipeline used by live capture.

Replay is required because it enables:

- UI development without hardware.
- repeatable protocol and map tests.
- regression tests for storage and export.
- field-session review after a capture is complete.

### Live Serial Capture

Live capture opens a Windows COM port with pyserial and reads bytes in a worker
thread. The default profile is `9600 8E1`. The operator can choose baud rate,
data bits, parity, stop bits, and timeout.

The normal product path must not expose a write command. Any future active
polling or write support requires a separate safety ADR.

## Protocol Pipeline Contract

```mermaid
flowchart LR
  Source["Replay or Serial Source"] --> ByteChunk["Timestamped Byte Chunk"]
  ByteChunk --> Frame["RTU Frame Candidate"]
  Frame --> Validation["CRC and Shape Validation"]
  Validation --> Decode["Decoded Function Fact"]
  Decode --> Match["Transaction Match"]
  Match --> MapUpdate["Map Update Event"]
  Match --> Evidence["Evidence Events"]
```

Pipeline rules:

- RTU frame boundaries are timing-based.
- CRC validation happens before semantic map updates.
- Unknown function codes remain loggable but do not crash the pipeline.
- Invalid frames are stored as evidence but never mutate maps.
- Direction is inferred from frame shape and nearby transactions unless a future
  source provides direction metadata.

## Map Tables

The observed map is stored by:

- slave address.
- table type.
- zero-based protocol address.

Table types:

| Table | Modbus area | Typical reference prefix |
|---|---|---|
| coils | read/write bits | 0xxxx |
| discrete inputs | read-only bits | 1xxxx |
| input registers | read-only 16-bit registers | 3xxxx |
| holding registers | read/write 16-bit registers | 4xxxx |

The UI can show conventional references, but internal state uses explicit table
type plus zero-based protocol address.

## Map Cell State

Each map cell stores:

- slave address.
- table type.
- protocol address.
- conventional display reference.
- raw value.
- value width.
- observed state.
- confidence.
- source transaction ID.
- source frame IDs.
- first seen time.
- last seen time.
- display rule ID.
- annotation ID.

Cell states:

| State | Meaning |
|---|---|
| requested | a master requested this range but no value is confirmed |
| observed | a response or confirmed write produced a value |
| inferred | valid traffic suggests a value but pairing is incomplete |
| exception | related transaction returned a Modbus exception |
| timeout | request had no compatible response in the observation window |
| stale | previously observed but not recently updated |
| annotated | operator supplied metadata exists |

## Display Format Model

Captured values and display rules are separate.

Supported MVP display modes:

- raw.
- unsigned decimal.
- signed decimal.
- hexadecimal.
- binary.
- bit list.

Future compatible modes:

- scaled engineering value.
- enum labels.
- multi-register signed/unsigned integers.
- floating-point interpretations.
- custom byte/word order.

Format rule scope:

- single cell.
- address range.
- composed field spanning multiple registers.
- bit inside a register.

## Evidence Model

Evidence is stored so a technician can explain what was seen later.

Evidence types:

- raw frame event.
- decoded frame event.
- transaction event.
- map update event.
- diagnostic event.

Evidence outputs:

- raw JSONL.
- decoded JSONL.
- transaction JSONL.
- map-update JSONL.
- map CSV.

## Error And Diagnostic Categories

| Category | Examples | UI location |
|---|---|---|
| serial | COM open failure, timeout, access denied | connection toolbar, diagnostics log |
| timing | t1.5/t3.5 ambiguity, partial frame | diagnostics log, event row |
| CRC | invalid CRC, too-short frame | event log |
| protocol | malformed PDU, unknown function, illegal quantity | event log |
| transaction | unpaired response, timeout, echo mismatch | transaction log, map row status |
| storage | DB open failure, migration failure, export failure | modal/error banner |
| safety | RX-only warning, wiring guide reminder | toolbar and setup flow |

## User Preferences

Stored per project:

- serial profile.
- address style.
- visible map columns.
- display rules.
- bit labels.
- annotations.
- recent selected slave/table.

Stored outside project only when necessary:

- recent project list.
- window geometry.
- theme preference.

## Concrete MVP Build Order

1. Complete protocol core through frame assembly, ADU/PDU decode, function
   decode, and event contracts.
2. Build transaction matching and in-memory map mutation.
3. Add SQLite schema, repositories, and export outputs.
4. Build replay source and replay-to-map integration.
5. Build PySide6 workspace around replay data.
6. Add pyserial live capture.
7. Add field hardening, session browser, and packaging.

## Open Design Questions

No blocker exists for P1/P2.

Later decisions:

- Windows packaging installer format.
- device profile import/export schema.
- active polling/write support after MVP.
- whether to support external direction metadata if a specialized adapter
  provides it.
