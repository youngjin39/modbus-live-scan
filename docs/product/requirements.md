---
title: Modbus Live Scan Product Requirements
keywords: [modbus, rtu, live-scan, requirements, passive-rx]
related: [docs/protocol/modbus-rtu-observer.md, docs/ui/register-map-display.md]
created: 2026-06-03
last_used: 2026-06-03
---

# Modbus Live Scan Product Requirements

## Product Intent

Build a Windows desktop program that listens to an already-working RS-485
Modbus RTU line through a generic UART-to-RS485 adapter, decodes the traffic,
and creates a live map of the slave devices and data addresses observed on the
bus.

The tool is for verification, troubleshooting, commissioning, and reverse
mapping. It must observe without disturbing the field bus.

## Non-Negotiable Requirements

- RX only. The program must not transmit Modbus frames.
- Use official Modbus RTU framing and public function-code semantics.
- Validate RTU CRC before a frame can update a live map.
- Separate observed data by slave address.
- Track master request frames and slave response frames as transactions.
- Grow each slave map automatically as valid traffic reveals addresses.
- Preserve raw traffic history for troubleshooting even when a frame cannot
  update the map.
- Allow display configuration per address, range, or named signal.
- Support bit-level interpretation with user-defined labels.
- Support decimal and hexadecimal display for register values.
- Support bit views that can display one register, combined multi-register
  fields, or fixed bit widths such as 24 bits when the user defines such a field.
- Use Python and PySide6 for the first Windows-only implementation.
- Use 9600 8E1 as the default serial setting.
- Let users change and save serial settings.
- Persist capture sessions and discovered maps in SQLite.
- Export map tables as CSV.
- Extract raw, decoded, transaction, and map-update logs as JSONL for
  troubleshooting and replay.
- Use one SQLite database per project/workspace.
- Store map annotations in SQLite first, with future device profile
  export/import.
- Include an RX-only wiring guide and in-app RX-only safety cues.

## Passive Capture Constraints

Passive RX can only discover what appears on the wire.

- If the master never reads or writes an address, the program cannot know that
  address exists.
- If a slave never responds, the program can show the request and a timeout, but
  cannot invent the slave data.
- Modbus RTU does not include a master address. The program can identify slave
  addresses directly, but master identity is inferred from request/response
  timing and function-code structure.
- With a simple two-wire RS-485 tap, the UART usually sees one combined byte
  stream. Physical direction may not be available. Direction is inferred by
  pairing request-shaped and response-shaped frames.
- Broadcast address 0 can be logged, but it should not update every slave map by
  default because passive observation cannot prove which devices applied it.

## Primary User Workflows

1. Connect a UART-to-RS485 adapter in receive-only tap mode to an active Modbus
   RTU RS-485 line.
2. Select serial port settings such as COM port, baud rate, parity, data bits,
   stop bits, and RTU timing mode. The default profile is 9600 8E1.
3. Start capture.
4. Watch live frames, decoded transactions, and detected slave addresses.
5. Open a slave address and view its map by table type.
6. Change display formatting for a value or range.
7. Assign names and bit meanings to discovered addresses.
8. Save or export a captured map and event log.

## Map Tables

Each slave has independent table maps:

| Table | Object type | Access meaning | Common function codes |
|---|---|---|---|
| Coils | Single bit | Read/write | 01, 05, 15 |
| Discrete inputs | Single bit | Read-only | 02 |
| Input registers | 16-bit word | Read-only | 04 |
| Holding registers | 16-bit word | Read/write | 03, 06, 16, 22, 23 |

## Data Display Modes

Display format is separate from raw captured value.

| Format | Applies to | Notes |
|---|---|---|
| Bit | Coil, discrete input, register field | Shows 0/1 bits with optional labels. |
| Decimal unsigned | Register or composed field | Default numeric display for words. |
| Decimal signed | Register or composed field | Requires signed width setting. |
| Hexadecimal | Register or composed field | Shows fixed-width hex. |
| Binary packed | Register or composed field | Useful for status words. |
| Raw bytes | Any frame payload | Event-log troubleshooting view. |

Future display modes may include float32, int32, uint32, scaled engineering
units, byte/word swap variants, and enumerations.

## Resolved Platform Decisions

| Topic | Decision |
|---|---|
| Runtime | Python |
| UI toolkit | PySide6 |
| First OS target | Windows only |
| Serial adapter | Generic UART-to-RS485 adapter; no model-specific dependency |
| Serial default | 9600 baud, 8 data bits, even parity, 1 stop bit |
| Settings | User-selectable and persisted |
| Primary storage | SQLite |
| Database scope | One SQLite database per project/workspace |
| Annotations | Stored in SQLite first; device profile export/import later |
| Export | CSV map export plus JSONL data logs |
| Wiring guide | Required for RX-only passive tap safety |

## MVP

The first implementation should prove the passive RTU workflow:

- Serial capture from a user-selected COM port.
- RTU frame reconstruction using inter-frame silence.
- CRC validation.
- Decode function codes 01, 02, 03, 04, 05, 06, 15, and 16 first.
- Pair requests and responses.
- Build live maps for coils, discrete inputs, input registers, and holding
  registers.
- Show slave list, raw frame log, transaction log, and selected slave map.
- Let the user set bit/decimal/hex display for discovered entries.
- Save sessions, maps, and display settings in SQLite.
- Export selected map tables to CSV.
- Extract raw, decoded, transaction, and map-update JSONL logs from a capture
  session.

## V1 Expansion

- Decode the remaining public serial and register-oriented function codes.
- Add exception-response decoding.
- Add richer map import/export.
- Add named signals and reusable device profiles.
- Add capture file replay.
- Add direction confidence and transaction confidence indicators.
- Add noise, CRC error, timeout, and malformed-frame diagnostics.

## Implementation Decisions

- JSONL log schemas are defined in `docs/architecture/jsonl-log-schemas.md`.
- SQLite schema and migration strategy are defined in
  `docs/architecture/sqlite-schema-plan.md`.
- PySide6 worker/threading strategy and package layout are defined in
  `docs/architecture/implementation-structure.md`.
