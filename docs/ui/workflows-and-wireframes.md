---
title: UI Workflows And Wireframes
keywords: [ui, workflow, wireframe, pyside6, desktop]
related: [docs/ui/register-map-display.md, docs/ui/ui-ux-design-system.md, docs/product/program-design.md]
created: 2026-06-03
last_used: 2026-06-03
---

# UI Workflows And Wireframes

The design system and interaction rules are maintained in
[UI UX Design System](ui-ux-design-system.md).

## Main Workspace

```text
+--------------------------------------------------------------------------------+
| Project: Line-A.db        COM3  9600 8E1  [Connect]  RX-only  [Export] [Guide] |
+----------------------+-------------------------------+-------------------------+
| Slaves               | Slave 1 - Holding Registers   | Details                 |
| 01  ok  128 values   | Tabs: Coils Discrete Input HR | Address: 40001          |
| 02  timeout          |                               | Name: Pump speed        |
| 03  crc errors       | Address  Raw  Format Last     | Format: Dec / Hex / Bit |
|                      | 00000    123  123    now      | Bit labels              |
| Diagnostics          | 00001    0x02 0x02   1s       | Notes                   |
| bytes, frames, crc   | ...                           |                         |
+----------------------+-------------------------------+-------------------------+
| Event Log: time | raw hex | slave | fn | direction | crc | confidence | summary |
+--------------------------------------------------------------------------------+
```

Cards should be avoided for the main tool surface. Use panes, splitters, tabs,
tables, toolbars, and dialogs because this is an engineering workspace.

## Workflow: Create Project

1. User selects `New Project`.
2. App asks for project database path.
3. App creates SQLite DB and applies migrations.
4. App creates default serial profile `9600 8E1`.
5. Main workspace opens with capture controls disabled until a COM port is
   selected.

## Workflow: Start Capture

1. User reviews COM port and serial profile.
2. UI shows RX-only warning near Connect.
3. User clicks Connect.
4. App creates a capture session row.
5. Capture worker starts.
6. Live diagnostics, event log, and slave list begin updating.

## Workflow: Inspect Slave Map

1. User selects a slave from the left pane.
2. Center pane shows tabs for table types.
3. User chooses table and address style.
4. Map rows show raw value, formatted value, confidence, last seen, and notes.
5. Clicking a row opens details and format rules.

## Workflow: Configure Display

1. User selects one cell, range, or composed field.
2. User chooses display mode:
   - bit
   - unsigned decimal
   - signed decimal
   - hexadecimal
   - binary
3. User sets width, byte order, word order, scale, offset, unit, and labels.
4. App stores the format rule in SQLite.
5. Map table refreshes formatted values without changing raw captured values.

## Workflow: Label Bits

1. User switches a register or field to bit view.
2. Details pane shows fixed bit rows.
3. User sets label, zero text, and one text per bit.
4. App stores `bit_labels`.
5. Map table bit summary uses the labels.

## Workflow: Export Evidence

CSV map export:

1. User selects slave/table or all tables for one slave.
2. App writes stable spreadsheet-friendly columns.
3. CSV includes raw value and formatted value.

JSONL log export:

1. User selects session and log type.
2. App exports raw, decoded, transaction, or map-update logs.
3. Each JSONL line includes stable IDs and timestamps.

## Required UI States

| State | UI behavior |
|---|---|
| no project | show project open/create controls |
| project open, disconnected | enable serial profile and connect controls |
| capturing | disable project close, show stop, update diagnostics |
| stopping | show busy status, block second stop |
| capture error | show error and allow reconnect |
| exporting | show progress and avoid blocking map interaction where practical |

## Required Controls

- COM port combo box with refresh icon.
- Baud rate combo/edit.
- Parity selector.
- Data bits selector.
- Stop bits selector.
- Connect/Stop button.
- RX-only indicator.
- Wiring guide button.
- Slave list.
- Table tabs.
- Address style selector.
- Format mode selector.
- CSV export command.
- JSONL export command.

Use PySide6 model/view tables for map and event log surfaces so large captures
can be optimized later without replacing the UI architecture.
