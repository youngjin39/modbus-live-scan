---
title: SQLite Schema Plan
keywords: [sqlite, schema, migration, storage, project-db]
related: [docs/architecture/storage-and-export-model.md, docs/architecture/jsonl-log-schemas.md]
created: 2026-06-03
last_used: 2026-06-03
---

# SQLite Schema Plan

## Migration Policy

Use SQL migration files from the first implementation.

```text
src/modbus_live_scan/storage/migrations/
  001_initial.sql
```

The database contains a `schema_version` table. Application startup verifies the
current version before opening a project for capture.

## Core Tables

```text
schema_version(version, applied_at)
projects(id, name, created_at, updated_at)
serial_profiles(id, name, baud_rate, data_bits, parity, stop_bits, is_default)
capture_sessions(id, project_id, serial_profile_id, started_at, ended_at, status)
frame_events(id, session_id, timestamp_start, timestamp_end, raw_hex, length, timing_status, crc_status)
decoded_frames(id, frame_id, slave_address, function_code, direction_inference, decode_status, fields_json)
transactions(id, session_id, slave_address, function_code, request_frame_id, response_frame_id, status, confidence, table_name, start_address, quantity, exception_code)
slave_maps(id, project_id, slave_address, created_at, updated_at)
map_cells(id, slave_map_id, table_name, address, raw_value, value_width_bits, last_seen, source_frame_id, confidence, format_rule_id)
format_rules(id, project_id, scope_type, scope_ref, display_mode, width_bits, byte_order, word_order, scale, offset, unit)
bit_labels(id, format_rule_id, bit_index, label, zero_text, one_text)
annotations(id, project_id, target_type, target_ref, note, created_at, updated_at)
map_updates(id, session_id, transaction_id, slave_address, table_name, address, raw_value, value_width_bits, confidence, source_frame_id, created_at)
```

## Indexes

Minimum useful indexes:

- `frame_events(session_id, timestamp_start)`
- `decoded_frames(frame_id)`
- `transactions(session_id, slave_address, function_code)`
- `slave_maps(project_id, slave_address)`
- `map_cells(slave_map_id, table_name, address)`
- `map_updates(session_id, transaction_id)`

## JSON Fields

Use JSON text fields only for flexible decoded function-code payloads and export
metadata. Core map addresses and values should stay in typed columns so the UI
can filter and sort efficiently.
