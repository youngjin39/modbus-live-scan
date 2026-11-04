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
  "timestamp_start": "2026-06-03T00:00:00.000Z",
  "timestamp_end": "2026-06-03T00:00:00.012Z",
  "slave_address": 1,
  "function_code": 3,
  "direction_inference": "request",
  "decode_status": "decoded",
  "fields": {
    "base_function_code": 3,
    "function_code": 3,
    "role": "request",
    "shape": "read_request",
    "raw_data_hex": "00000002",
    "payload": {
      "table": "holding_registers",
      "start_address": 0,
      "quantity": 2
    }
  },
  "diagnostics": []
}
```

`fields` is the persisted `decoded_frames.fields_json` object, including the
decode shape and payload. Register responses carry `payload.byte_count` and
`payload.registers`; bit responses carry `payload.bit_count`, `payload.byte_count`
and `payload.packed_bits_hex`. Decoded exports include their source frame's
`timestamp_start` and `timestamp_end`, preserving order and response timing.

Raw-frame logs replay by validating and decoding `raw_hex`. Decoded-frame logs
replay the stored decode payload without reconstructing wire bytes. Both routes
pair requests and responses before updating map values. `timestamp_end` is used
for pairing when no explicit replay `timestamp` is present.

Raw and decoded exports also include `response_timeout_ms` on each record. It is
read from the capture session's linked serial profile, defaulting to 1000 when
there is no profile. Replay uses this timeout for each project/session pair;
legacy logs without it default to 1.0 seconds. The optional
`replay_to_slave_map(..., response_timeout_seconds=...)` argument overrides the
recorded timeout. Decoded replay preserves the `dual_shape` diagnostic as the
matcher's ambiguity flag, so unanswered dual-shape frames create no cells.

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

Transaction exports describe pairing and ranges, but contain no register or bit
values. A transaction-only log cannot reconstruct a map: replay raises a clear
diagnostic requesting a raw or decoded frame log. Legacy replay transaction
records with embedded `request_decode`/`response_decode` payloads remain supported.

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
