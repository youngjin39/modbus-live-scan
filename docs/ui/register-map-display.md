---
title: Register Map Display Design
keywords: [ui, modbus, register-map, bit-view, display-format]
related: [docs/product/requirements.md, docs/protocol/modbus-rtu-observer.md, docs/ui/ui-ux-design-system.md]
created: 2026-06-03
last_used: 2026-06-03
---

# Register Map Display Design

## Product Surface

The first screen should be the live scanning workspace, not a landing page. The
first implementation is a Windows desktop UI built with PySide6.

Suggested layout:

- Top toolbar: serial port, baud rate, parity, stop bits, connect/disconnect,
  capture status, RX-only indicator. Defaults should show 9600 8E1.
- Left pane: detected slaves and per-slave health counters.
- Center pane: selected slave map with tabs for table type.
- Right pane: selected address details, format settings, bit labels, and notes.
- Bottom pane: raw frame log and decoded transaction log.

## Slave List

Each slave row should show:

- address
- last seen time
- valid frame count
- error/timeout count
- known table count
- confidence summary

The user can open one slave at a time or pin multiple slaves for comparison.

## Map Table

Columns:

- address
- conventional reference
- name
- raw value
- formatted value
- bit summary
- last seen
- source function code
- confidence
- notes

Rows are created when:

- a read request opens an address range
- a read response returns values
- a confirmed write updates a value
- the user manually adds an annotation for an expected address

## Display Settings

Format rules can apply to:

- one cell
- a contiguous range
- a named field spanning multiple registers
- a bit inside a register

Settings:

- display mode: bit, unsigned decimal, signed decimal, hexadecimal, binary
- width: 1, 8, 16, 24, 32, 64, or custom bit width
- byte order
- word order for multi-register fields
- scale and offset
- unit
- enumeration labels
- bit labels

## Bit View

Bit view must support both native Modbus bit tables and register bit fields.

For coils and discrete inputs:

- each address is a single bit
- label each bit address independently

For registers:

- default bit width is 16 bits per register
- user may compose multiple registers into 24-bit, 32-bit, or larger fields
- each bit can have a label and optional active/inactive text

Example register bit labels:

| Bit | Label | 0 meaning | 1 meaning |
|---|---|---|---|
| 0 | Run command | Off | On |
| 1 | Fault | Normal | Fault |
| 2 | Remote mode | Local | Remote |

## Event Log

The event log should show:

- timestamp
- raw hex frame
- slave address
- function code
- direction inference
- decode summary
- CRC status
- transaction id

Clicking an event should highlight the map cells affected by that event.

## UX Safeguards

- Always show an RX-only indicator while connected.
- Link to the RX-only wiring guide from the connection/settings area.
- If the runtime stack exposes serial write APIs, keep TX disabled in the
  product core and UI.
- Show a warning when the user selects adapter settings that may not match common
  Modbus RTU defaults.
- Show invalid frames separately from decoded map changes.
- Make address-style selection obvious because vendor manuals disagree about
  zero-based and one-based references.
- Persist serial settings so repeat captures start with the user's last selected
  profile while still offering 9600 8E1 as the factory default.
