---
title: Modbus RTU Observer Protocol Design
keywords: [modbus, rtu, protocol, frame, crc, observer]
related: [docs/references/modbus-official-specs.md, docs/product/requirements.md]
created: 2026-06-03
last_used: 2026-06-03
---

# Modbus RTU Observer Protocol Design

## Scope

This document defines how the program observes Modbus RTU traffic passively.
It does not define a new protocol. It implements decoding according to official
Modbus RTU and Modbus Application Protocol specifications.

## Capture Mode

The program operates as a passive observer:

- Open a serial port for receiving bytes.
- Never write bytes to the serial port during normal operation.
- Timestamp received byte chunks as close to arrival time as the runtime allows.
- Reconstruct RTU frames from timing gaps and maximum frame size.
- Validate CRC before semantic decode.
- Keep invalid frames in diagnostics, but do not let invalid frames mutate maps.

## RTU Frame Model

RTU ADU:

```text
slave_address: 1 byte
function_code: 1 byte
data:          0..252 bytes
crc:           2 bytes, low byte first
```

Maximum RTU frame size is 256 bytes.

Frame boundary rules:

- End of frame is detected after an inter-frame silent interval.
- For baud rates at or below 19200 bps, derive t1.5 and t3.5 from character
  time.
- For baud rates above 19200 bps, use fixed timing defaults aligned with the
  serial-line guide: 750 microseconds for t1.5 and 1.750 ms for t3.5.
- A gap greater than t1.5 inside a candidate frame marks the frame incomplete.
- A gap greater than or equal to t3.5 closes the candidate frame.

Character time uses the configured serial framing. For common RTU 8E1, use 11
bits per character. For 8N2, also use 11 bits per character.

## CRC

The observer uses Modbus CRC-16 over all bytes except the CRC field.

- Initial value: 0xFFFF.
- Polynomial: 0xA001.
- Incoming CRC order: low byte, then high byte.
- A frame with mismatched CRC is logged as `crc_error` and does not update the
  map.

## Address Handling

| Address | Meaning | Observer behavior |
|---|---|---|
| 0 | Broadcast | Log request. Do not expect response. Do not update every slave by default. |
| 1..247 | Slave address | Create or update the slave entry when valid traffic is observed. |
| 248..255 | Reserved | Log as reserved-address traffic. Do not map by default. |

The master has no Modbus RTU address field. The observer maintains a logical
`master` side for transaction pairing, not a master address.

## Transaction Pairing

The observer receives a single byte stream. It classifies valid frames as:

- request candidate
- response candidate
- exception response
- ambiguous frame

Pairing strategy:

1. Decode frame shape by function code and payload length.
2. For request-shaped frames, create a pending transaction keyed by slave
   address, function code, requested table, starting address, quantity, and time.
3. For response-shaped frames, match to the nearest compatible pending request.
4. Apply a configurable response timeout.
5. Mark unmatched valid frames as orphan responses or ambiguous traffic.

The UI should expose confidence:

- `confirmed`: request and response matched and CRC valid.
- `inferred`: a valid frame was decoded but direction or pair is inferred.
- `unpaired`: valid but no matching opposite frame was found.
- `invalid`: CRC, timing, length, or semantic validation failed.

## Map Mutation Rules

Maps are updated only from valid, decoded Modbus semantics.

Read requests:

- Open the requested range as `requested`.
- Do not assign values until a matching response is decoded.

Read responses:

- Update the requested range with returned values.
- Set `last_seen`, `source_frame_id`, and confidence.

Write single requests:

- Stage the target value as `pending_write`.
- If a matching normal response echoes the write, commit the value.

Write multiple requests:

- Stage the provided values.
- If a matching response confirms the range, commit the staged values.

Exception responses:

- Attach exception information to the pending transaction.
- Do not update values.

Broadcast writes:

- Log the broadcast event.
- Do not update slave maps unless the user explicitly enables a dangerous
  "apply broadcast assumption" mode for configured slaves.

## Function Code Support Matrix

| Code | Name | Initial support | Map behavior |
|---|---|---|---|
| 01 | Read Coils | MVP | Updates coil bits from response. |
| 02 | Read Discrete Inputs | MVP | Updates discrete input bits from response. |
| 03 | Read Holding Registers | MVP | Updates holding registers from response. |
| 04 | Read Input Registers | MVP | Updates input registers from response. |
| 05 | Write Single Coil | MVP | Commits coil value after echoed response. |
| 06 | Write Single Register | MVP | Commits holding register after echoed response. |
| 07 | Read Exception Status | V1 | Event/diagnostic, no standard map update. |
| 08 | Diagnostics | V1 | Event/diagnostic counters. |
| 0B | Get Comm Event Counter | V1 | Event/diagnostic. |
| 0C | Get Comm Event Log | V1 | Event/diagnostic. |
| 0F | Write Multiple Coils | MVP | Commits coil range after response. |
| 10 | Write Multiple Registers | MVP | Commits holding-register range after response. |
| 11 | Report Server ID | V1 | Updates slave metadata. |
| 14 | Read File Record | V1 | Decoded event and optional file-record view. |
| 15 | Write File Record | V1 | Decoded event and optional file-record view. |
| 16 | Mask Write Register | V1 | Updates holding register when value can be derived. |
| 17 | Read/Write Multiple Registers | V1 | Updates read range and confirmed written range. |
| 18 | Read FIFO Queue | V1 | Decoded FIFO event view. |
| 2B/0D | CANopen General Reference | V1 | Decoded event only unless profile exists. |
| 2B/0E | Read Device Identification | V1 | Updates slave metadata. |
| 80..FF | Exception response | MVP | Updates transaction error state. |

Reserved and user-defined function codes are logged with raw payload and CRC
status. They require a custom decoder before they can update maps.

## Address Presentation

Internal protocol addresses remain zero-based.

The UI may show multiple labels:

- PDU address: 0..65535.
- Data model number: 1..65536.
- Conventional references:
  - coils: 00001 style
  - discrete inputs: 10001 style
  - input registers: 30001 style
  - holding registers: 40001 style

The user must be able to choose which address style is displayed because vendor
manuals vary.

## Parser Pipeline

```mermaid
flowchart LR
  A["UART bytes"] --> B["Timestamped byte buffer"]
  B --> C["RTU frame assembler"]
  C --> D["CRC validator"]
  D --> E["Function decoder"]
  E --> F["Transaction matcher"]
  F --> G["Slave map updater"]
  F --> H["Event log"]
  G --> I["Live UI model"]
```

## Diagnostics

The observer should count:

- received bytes
- candidate frames
- valid frames
- CRC errors
- timing splits
- incomplete frames
- reserved addresses
- unsupported function codes
- pending transactions
- timeouts
- orphan responses
- ambiguous frames

These counters are important because a passive tap often reveals wiring,
termination, baud/parity, and noise problems before it reveals useful register
data.
