---
title: Storage And Export Model
keywords: [sqlite, csv, export, log, capture, modbus]
related: [docs/product/requirements.md, docs/architecture/live-scan-architecture.md]
created: 2026-06-03
last_used: 2026-06-03
---

# Storage And Export Model

## Decision

Modbus Live Scan uses SQLite as the primary persistence layer. JSONL log
extraction and CSV map export are secondary outputs generated from stored
capture data.

The first implementation uses one SQLite database per project/workspace. Each
capture run is stored as a capture session inside that project database.

Map annotations are stored in SQLite first. Device profile export/import is a
later feature that will read from and write back into the SQLite-backed project
model.

## Storage Goals

- Persist long-running capture sessions.
- Preserve raw bytes and decoded protocol facts.
- Keep live maps reproducible from stored events.
- Store user display settings, names, bit labels, and serial profiles.
- Keep repeated capture sessions and user annotations together per project.
- Support export without losing protocol context.

## Initial SQLite Entities

| Entity | Purpose |
|---|---|
| app_settings | Saved UI and serial-port preferences. |
| serial_profiles | Named serial settings such as 9600 8E1. |
| capture_sessions | One capture run with start/end time and serial profile. |
| frame_events | Raw RTU frame candidates, CRC status, and timestamps. |
| decoded_frames | Parsed slave address, function code, payload facts, and errors. |
| transactions | Request/response pairing, confidence, timeout, and exception state. |
| slave_maps | One logical map per observed slave address. |
| map_cells | Discovered addresses, latest values, source frame, and freshness. |
| format_rules | Decimal, hex, bit, width, byte order, word order, scale, and unit rules. |
| bit_labels | Per-bit names and 0/1 meanings. |
| annotations | User notes for slaves, ranges, cells, and signals. |

## Capture Log Policy

The database keeps both raw and decoded views:

- Raw frame log: timestamp, raw hex, length, timing status, CRC status.
- Decoded frame log: slave, function, semantic fields, validation status.
- Transaction log: request frame, response frame, matched range, confidence.
- Map update log: cells affected by each confirmed transaction.

Invalid frames remain in the frame log. They do not update maps.

## Export Surfaces

CSV exports:

- selected slave table
- all tables for one slave
- all observed slave summary

JSONL data-log extraction:

- raw frame log
- decoded frame log
- transaction log
- map update log

The first implementation supports map exports as CSV and raw, decoded,
transaction, and map-update logs as JSONL.

JSONL is used for logs because each line can carry one timestamped event with
structured fields, preserving event order and making partial export/replay easy.
CSV is used for maps because map tables are naturally spreadsheet-shaped.

### CSV `bit_labels` Column

Entries are ordered by bit index and separated by `;`. A label without meanings
keeps the form `1:Fault`. Supplied meanings follow in brackets, in 0 then 1 order:
`1:Fault[0=Normal|1=Fault]`. A missing meaning is omitted (`1:Fault[1=Fault]`);
an explicitly empty meaning is preserved (`1:Fault[0=]`).

Within label and meaning text, escape `\`, `;`, `:`, `[`, `]`, `|`, and `=` by
prefixing a backslash. Encode newline as `\n` and carriage return as `\r`.
For example, label `A;B` exports as `0:A\;B`. To reverse the encoding, first
split on unescaped delimiters, then decode backslash escapes left to right
(`\\` is a literal backslash). This distinguishes missing and empty meanings
and preserves delimiter characters without ambiguity. CSV quoting is applied
independently by the CSV writer.

## Project Database Policy

Use one SQLite database per project/workspace. Each
capture run becomes a `capture_sessions` row. This keeps repeated scans and user
annotations together while still allowing session-level export.

Do not create one database per capture session in the MVP. Session-level export
is handled through CSV and JSONL extraction.

## Annotation Policy

The MVP stores annotations in SQLite:

- slave names
- register names
- bit labels
- 0/1 bit meanings
- format rules
- notes

V1 can add device profile export/import so annotation sets can be reused across
similar devices or projects.
