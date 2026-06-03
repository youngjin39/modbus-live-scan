---
title: Data Flow And State Model
keywords: [data-flow, states, capture, transaction, map, diagnostics]
related: [docs/product/program-design.md, docs/architecture/module-blueprints.md]
created: 2026-06-03
last_used: 2026-06-03
---

# Data Flow And State Model

## Event Types

| Event | Created by | Consumed by |
|---|---|---|
| `ByteChunkReceived` | capture worker | frame assembler |
| `FrameCandidateClosed` | RTU frame assembler | CRC validator |
| `RawFrameRecorded` | CRC/timing stage | storage, UI event log |
| `DecodedFrameRecorded` | function decoder | transaction matcher, storage |
| `TransactionUpdated` | transaction matcher | map updater, UI, storage |
| `MapCellUpdated` | map updater | storage, UI map model |
| `DiagnosticCounterChanged` | any processing stage | UI diagnostics |

## Processing Flow

```mermaid
flowchart TD
  A["ByteChunkReceived"] --> B["Append to RTU buffer"]
  B --> C{"Gap >= t3.5?"}
  C -- no --> B
  C -- yes --> D["Close frame candidate"]
  D --> E{"Length <= 256?"}
  E -- no --> F["Record oversize invalid frame"]
  E -- yes --> G{"CRC valid?"}
  G -- no --> H["Record CRC error"]
  G -- yes --> I["Decode function shape"]
  I --> J{"Request or response?"}
  J -- request --> K["Open pending transaction"]
  J -- response --> L["Match pending transaction"]
  L --> M{"Confirmed?"}
  M -- yes --> N["Update slave map"]
  M -- no --> O["Record inferred/unpaired event"]
  N --> P["Persist map update"]
```

## Capture State

| State | Meaning | Allowed next states |
|---|---|---|
| `idle` | no active project capture | `configured` |
| `configured` | project and serial profile selected | `capturing`, `idle` |
| `capturing` | worker is reading bytes | `stopping`, `error` |
| `stopping` | stop requested, flushing queues | `stopped`, `error` |
| `stopped` | session closed cleanly | `configured`, `idle` |
| `error` | capture failed | `configured`, `idle` |

## Transaction State

| State | Meaning |
|---|---|
| `pending_request` | request candidate decoded and awaiting compatible response |
| `confirmed` | matching response decoded |
| `exception` | matching Modbus exception response decoded |
| `timeout` | no compatible response before timeout |
| `orphan_response` | response-shaped frame without matching request |
| `ambiguous` | valid frame but direction/pairing is not reliable |

## Map Cell State

| State | Meaning |
|---|---|
| `requested` | address/range observed in a request but no value yet |
| `observed` | valid value from response or confirmed write |
| `stale` | observed value has not appeared recently |
| `error` | latest related transaction produced timeout or exception |
| `annotated` | user metadata exists for this address or field |

## Diagnostic Counters

Maintain counters per session:

- received bytes
- frame candidates
- valid frames
- CRC errors
- timing splits
- incomplete frames
- oversize frames
- unsupported function codes
- reserved addresses
- pending transactions
- confirmed transactions
- timeouts
- orphan responses
- map updates

Counters should update live and be stored at session close for historical
review.

## Queue Boundaries

Recommended MVP queues:

- capture worker to processing: timestamped byte chunks.
- processing to storage: raw frame, decoded frame, transaction, and map update
  batches.
- storage/UI refresh: snapshot or event notifications.

Do not let the UI thread own the serial read loop or synchronous long-running DB
flushes.
