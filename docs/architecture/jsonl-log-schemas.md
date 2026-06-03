---
title: JSONL Log Schemas
keywords: [jsonl, logs, schema, export, capture]
related: [docs/architecture/storage-and-export-model.md]
created: 2026-06-03
last_used: 2026-06-03
---

# JSONL Log Schemas

## Format Rules

- One JSON object per line.
- UTF-8 encoding.
- ISO-8601 timestamps with timezone or UTC suffix.
- Stable IDs for project, session, frame, transaction, and map update.
- Hex strings are uppercase without spaces unless a display field explicitly
  includes spacing.

## Raw Frame Log

```json
{
  "type": "raw_frame",
  "project_id": "project-uuid",
  "session_id": "session-uuid",
  "frame_id": "frame-uuid",
  "timestamp_start": "2026-06-03T00:00:00.000Z",
  "timestamp_end": "2026-06-03T00:00:00.012Z",
  "raw_hex": "010300000002C40B",
  "length": 8,
  "timing_status": "complete",
  "crc_status": "valid"
}
```

## Decoded Frame Log

```json
{
  "type": "decoded_frame",
  "project_id": "project-uuid",
  "session_id": "session-uuid",
  "frame_id": "frame-uuid",
  "slave_address": 1,
  "function_code": 3,
  "direction_inference": "request",
  "decode_status": "valid",
  "fields": {
    "table": "holding_register",
    "start_address": 0,
    "quantity": 2
  }
}
```

## Transaction Log

```json
{
  "type": "transaction",
  "project_id": "project-uuid",
  "session_id": "session-uuid",
  "transaction_id": "transaction-uuid",
  "slave_address": 1,
  "function_code": 3,
  "request_frame_id": "frame-request-uuid",
  "response_frame_id": "frame-response-uuid",
  "status": "confirmed",
  "confidence": "confirmed",
  "table": "holding_register",
  "start_address": 0,
  "quantity": 2,
  "exception_code": null
}
```

## Map Update Log

```json
{
  "type": "map_update",
  "project_id": "project-uuid",
  "session_id": "session-uuid",
  "update_id": "update-uuid",
  "transaction_id": "transaction-uuid",
  "slave_address": 1,
  "table": "holding_register",
  "address": 0,
  "raw_value": 1234,
  "value_width_bits": 16,
  "confidence": "confirmed",
  "source_frame_id": "frame-response-uuid"
}
```

## Status Enums

`crc_status`:

- `valid`
- `invalid`
- `missing`

`timing_status`:

- `complete`
- `gap_split`
- `incomplete`
- `oversize`

`decode_status`:

- `valid`
- `unsupported_function`
- `malformed`
- `reserved_address`
- `crc_error`

`confidence`:

- `confirmed`
- `inferred`
- `unpaired`
- `invalid`
