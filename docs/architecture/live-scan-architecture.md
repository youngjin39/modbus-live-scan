---
title: Live Scan Architecture
keywords: [architecture, modbus, live-scan, serial, map]
related: [docs/product/requirements.md, docs/protocol/modbus-rtu-observer.md]
created: 2026-06-03
last_used: 2026-06-03
---

# Live Scan Architecture

## Architectural Goal

Separate physical capture, protocol decoding, transaction inference, map state,
and presentation so that the Modbus decoder can be tested independently from
the serial port and UI.

## Platform Decision

The first implementation is a Windows-only Python desktop application using
PySide6. Serial capture uses the standard serial-port abstraction available to
Python, so the product does not depend on a specific UART-to-RS485 adapter model.

Default serial settings:

- baud rate: 9600
- data bits: 8
- parity: even
- stop bits: 1

Users can change serial settings in the UI and the application persists the
selected profile.

## Components

| Component | Responsibility |
|---|---|
| SerialCapture | Opens the generic UART COM port and emits timestamped received bytes. |
| RtuFrameAssembler | Uses RTU timing rules to split byte stream into candidate frames. |
| CrcValidator | Validates Modbus CRC-16 and records invalid frames. |
| FunctionDecoder | Decodes public Modbus function-code request and response shapes. |
| TransactionMatcher | Pairs requests and responses and assigns confidence. |
| SlaveMapStore | Maintains observed slave maps, metadata, annotations, and freshness. |
| EventLogStore | Stores raw frames, decoded frames, diagnostics, and transaction history. |
| DisplayModel | Produces UI-ready table rows, bit panels, and formatted values. |
| ProfileStore | Saves user names, bit labels, address display style, and format rules. |
| SettingsStore | Saves serial-port settings, UI preferences, and recent projects. |

## Runtime Flow

```mermaid
sequenceDiagram
  participant U as UART Adapter
  participant C as SerialCapture
  participant A as RtuFrameAssembler
  participant D as FunctionDecoder
  participant T as TransactionMatcher
  participant M as SlaveMapStore
  participant UI as UI

  U->>C: RX bytes
  C->>A: timestamped chunks
  A->>D: candidate RTU frame
  D->>T: decoded frame or error
  T->>M: confirmed map fact
  T->>UI: transaction/event update
  M->>UI: live map snapshot
```

## Domain Model

```text
CaptureSession
  id
  serial_settings
  started_at
  counters

FrameEvent
  id
  timestamp_start
  timestamp_end
  raw_bytes
  crc_status
  timing_status
  slave_address
  function_code
  decode_status

Transaction
  id
  slave_address
  function_code
  request_frame_id
  response_frame_id
  status
  confidence
  requested_range
  exception_code

SlaveMap
  slave_address
  tables
  metadata

MapCell
  table
  pdu_address
  value
  value_width_bits
  last_seen
  source_frame_id
  confidence
  format_rule_id

FormatRule
  scope
  display_mode
  width_bits
  byte_order
  word_order
  scale
  unit
  bit_labels
```

## Storage Strategy

The first implementation uses SQLite as the primary persistence layer.

SQLite stores:

- capture sessions
- raw frame events
- decoded frame events
- transactions
- slave maps
- format rules
- bit labels and annotations
- saved serial settings

The MVP stores one SQLite database per project/workspace. Device profile
export/import is deferred until after SQLite-backed annotations are working.

Export surfaces:

- CSV export for selected map tables.
- JSONL data-log extraction for raw frames, decoded frames, transactions, and
  map updates.

The design should keep storage interfaces explicit so V1 can add capture replay,
device profile files, and richer export formats.

## UI Architecture Principle

The UI must not parse raw Modbus bytes directly. It consumes:

- frame events
- transaction events
- slave map snapshots
- diagnostics counters
- profile/format-rule state

This keeps the protocol core testable and allows replay tests without hardware.

## Testing Strategy

Protocol tests can start before UI implementation:

- CRC known vectors.
- Frame assembly with t1.5/t3.5 boundary cases.
- Read response decoding for 01, 02, 03, 04.
- Write confirmation decoding for 05, 06, 0F, 10.
- Exception response decoding.
- Request/response pairing and timeout behavior.
- Map update rules and broadcast non-update rule.

Hardware tests should be separated:

- Serial loopback or recorded byte stream replay.
- UART-to-RS485 adapter capture smoke test.
- Long capture stability test.

## Implementation Bias

The first implementation should favor a small, testable protocol core over a
large UI. The UI can be useful with only four panes:

- serial connection controls
- slave list and health
- selected slave map
- raw/decoded event log
