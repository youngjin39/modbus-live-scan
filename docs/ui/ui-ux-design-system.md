---
title: UI UX Design System
keywords: [ui, ux, design-system, pyside6, fluent, windows, engineering-tool]
related: [DESIGN.md, docs/ui/workflows-and-wireframes.md, docs/ui/register-map-display.md, docs/product/concrete-program-design.md, docs/references/ui-ux-design-guides.md, docs/references/awesome-design-md-analysis.md]
created: 2026-06-03
last_used: 2026-06-03
---

# UI UX Design System

Modbus Live Scan is an engineering diagnostic tool, not a marketing product.
The UI must feel quiet, direct, dense, and reliable. The first screen is the
working scan interface.

The canonical agent-facing style guide is the project-root
[`DESIGN.md`](../../DESIGN.md). This document explains the product reasoning
behind that file.

## Design Goals

1. Make live bus state visible within seconds.
2. Keep RX-only safety visible before and during capture.
3. Let users move quickly between slave list, map table, selected cell, and
   evidence logs.
4. Preserve uncertainty: confirmed, inferred, unpaired, invalid, timeout, and
   exception states must be visible.
5. Keep raw captured data separate from formatting and annotations.
6. Use familiar Windows desktop controls and Qt model/view patterns.

## Reference Style

The visual language should borrow from modern Windows/Fluent guidance while
remaining practical inside PySide6 Qt Widgets.

The `awesome-design-md` review confirmed that a plain Markdown design-system
document is useful for AI implementation consistency. The project therefore
uses a custom `DESIGN.md` rather than copying a brand-specific one.

Project interpretation:

- Use native-feeling widgets, menus, toolbars, splitters, tabs, tables, dialogs,
  and status bars.
- Prefer restrained colors and typography over decorative surfaces.
- Borrow IBM/Carbon-like precision, Linear-like workspace discipline,
  ClickHouse-like technical data readability, and Sentry-like diagnostic
  clarity.
- Use icon buttons for common actions and text+icon buttons for high-risk or
  high-importance commands.
- Avoid hero sections, decorative cards, large illustrations, and marketing
  composition.
- Avoid rounded card-heavy layouts in the main workspace.
- Reject brand-specific palettes, mascots, marketing hero layouts, and dominant
  dark/purple/yellow themes.

## Design Decision

The chosen UI is a neutral light Windows engineering workspace with optional
dark theme later. It uses flat pane hierarchy, hairline borders, compact
tables, semantic status colors, and explicit RX-only safety indicators.

The UI is not:

- a marketing site.
- a dashboard landing page.
- a decorative card grid.
- a clone of any referenced brand.

## Information Priority

Priority order:

1. Capture state: disconnected, connected, capturing, stopping, error.
2. RX-only state and wiring guide access.
3. Serial profile and COM port.
4. Observed slaves and health.
5. Selected slave map values.
6. Selected cell details and formatting.
7. Raw/decoded/transaction evidence logs.
8. Export and replay controls.

## Main Layout

Default desktop layout:

```text
+--------------------------------------------------------------------------------+
| Menu: File Capture Export View Help                                             |
+--------------------------------------------------------------------------------+
| Project: Line-A.db | COM3 v | 9600 | 8 E 1 | Refresh | Connect | RX-only | Guide |
+----------------------+------------------------------------+--------------------+
| Slaves               | Slave 01 - Holding Registers       | Cell Details       |
| 01  OK        128    | [Coils][Discrete][Input][Holding]  | Address 40001      |
| 02  Timeout    12    | Address | Raw | Display | Status   | Name               |
| 03  CRC Err     4    | 00000   | 123 | 123     | Confirmed| Format controls    |
|                      | 00001   | 0x2 | 0x0002  | Inferred | Bit labels         |
| Diagnostics          | ...                                | Notes              |
+----------------------+------------------------------------+--------------------+
| Event Log: Raw | Decoded | Transactions | Map Updates | Diagnostics             |
+--------------------------------------------------------------------------------+
| Status: Capturing | bytes 18244 | valid 322 | invalid 3 | last frame 120 ms ago  |
+--------------------------------------------------------------------------------+
```

Use `QMainWindow` with:

- menu bar.
- top connection toolbar.
- central horizontal splitter.
- optional bottom dock for logs.
- status bar.

## Responsive Desktop Behavior

Minimum useful size target: `1280 x 720`.

Wide desktop:

- left slave pane: 220-280 px.
- center map workspace: flexible, largest area.
- right details pane: 320-420 px.
- bottom log dock: 180-260 px.

Narrow desktop:

- keep toolbar visible.
- allow right inspector to collapse.
- allow bottom log dock to hide/show.
- map table remains the primary area.

## Navigation Model

Primary navigation is workspace selection, not page navigation.

| Area | Control | Behavior |
|---|---|---|
| Project | menu commands | create/open/close project |
| Capture | toolbar buttons | connect, stop, replay |
| Slave | list selection | changes map context |
| Table | tabs | coils, discrete inputs, input registers, holding registers |
| Address style | segmented control or combo | zero-based, one-based, conventional references |
| Details | inspector sections | format, bits, notes |
| Logs | bottom tabs | raw, decoded, transaction, map update, diagnostics |

## Component Specification

### Connection Toolbar

Controls:

- project label.
- COM port combo box.
- refresh icon button.
- baud rate combo/edit.
- data bits selector.
- parity selector.
- stop bits selector.
- connect/stop button.
- RX-only status indicator.
- wiring guide button.

Behavior:

- disabled until project is open.
- serial controls disabled while capturing.
- connect changes to stop while capturing.
- RX-only indicator remains visible in every capture state.
- serial errors appear as inline status plus diagnostic log entry.

### Slave Navigator

Rows:

- slave address.
- state badge.
- latest table count or value count.
- last seen.
- error counter.

States:

- active.
- quiet.
- timeout.
- crc-error.
- exception.
- hidden/filtered.

Behavior:

- selecting a slave updates the center map.
- multiple pinning is future-compatible but not required for MVP.

### Map Table

Use `QTableView` and a `QAbstractTableModel`-based model.

Columns:

- address.
- reference.
- name.
- raw value.
- display value.
- bit summary.
- status.
- confidence.
- source function.
- last seen.
- notes marker.

Rules:

- raw value uses monospaced text.
- changed rows flash subtly for a short time.
- status uses text plus color or icon, never color alone.
- values remain readable in both light and dark themes.
- no data mutation occurs inside the table view.

### Cell Details Inspector

Sections:

- selected address summary.
- source transaction and last frame reference.
- format rule editor.
- bit label editor.
- annotation editor.

Controls:

- display mode combo.
- width selector.
- byte order selector.
- word order selector.
- scale and offset inputs.
- unit input.
- bit label table.
- notes text box.

Behavior:

- edits update SQLite-backed format/annotation state.
- raw captured value never changes.
- pending unsaved edits are obvious.

### Event Log

Use `QTableView` for raw/decoded/transaction/map-update logs.

Columns vary by tab but should always include:

- timestamp.
- slave.
- function.
- status.
- confidence.
- summary.
- source frame or transaction ID.

Behavior:

- selecting a log row highlights affected map cells.
- invalid frames remain visible.
- log filters can be added after MVP.

### Diagnostics

Diagnostics should be visible but not noisy.

Use:

- compact counters in left pane or status bar.
- detailed diagnostics in bottom log tab.
- modal dialogs only for blocking errors such as DB migration failure.

## Visual Tokens

Use restrained Windows-like tokens:

| Token | Value |
|---|---|
| base font | system UI font |
| table font | system UI, monospaced only for raw hex/value cells |
| base spacing | 8 px |
| compact spacing | 4 px |
| pane padding | 8-12 px |
| border radius | 4-6 px where needed |
| toolbar height | 36-44 px |
| row height | 24-30 px |
| details label width | stable per section |

Avoid viewport-scaled font sizes. Do not use negative letter spacing.

The detailed color, typography, spacing, component, and prompt tokens live in
`DESIGN.md`.

## Color Semantics

The product should not be dominated by one color family. Use neutral surfaces
with semantic accents.

Recommended semantic roles:

| Role | Meaning |
|---|---|
| neutral | normal panes, tables, toolbar |
| blue | connected/capturing or selected item |
| green | confirmed/valid |
| yellow | inferred/warning/stale |
| red | invalid/error/exception |
| gray | inactive/unknown |

Color must never be the only signal. Pair it with text, icon, or status label.

## Icons

Use built-in Qt style icons first where available. If the project later adds an
icon library or resources, keep icon meanings stable.

Required icon concepts:

- refresh ports.
- connect.
- stop.
- export.
- guide/help.
- filter.
- warning.
- error.
- confirmed/check.
- copy raw frame.

Buttons with unfamiliar icons must have tooltips.

## Keyboard And Interaction

Minimum keyboard support:

- `Ctrl+N`: new project.
- `Ctrl+O`: open project.
- `Ctrl+E`: export.
- `F5`: refresh COM ports.
- `Space` or `Enter`: activate focused button.
- arrow keys: navigate slave list and tables.
- `Ctrl+F`: focus filter/search when implemented.
- `Esc`: cancel dialog or clear transient selection.

Tab order:

1. project/connection toolbar.
2. slave navigator.
3. table tabs.
4. map table.
5. details controls.
6. event log.
7. status/export actions.

## Accessibility Contract

Required:

- accessible names for icon-only buttons.
- labels associated with form controls.
- keyboard operation for capture setup, map selection, and export.
- contrast of at least 4.5:1 for normal text.
- high-contrast theme smoke check when feasible.
- status not conveyed by color alone.
- table cells expose meaningful display text.

Qt implementation notes:

- prefer standard widgets where possible.
- set accessible names/descriptions on custom controls.
- rely on Qt layouts instead of absolute positioning.
- avoid custom-painted controls unless necessary.

## UX Copy

Tone:

- short.
- operational.
- precise.
- no marketing phrasing.

Examples:

| Context | Copy |
|---|---|
| RX-only indicator | RX-only |
| capture ready | Select a COM port to start capture. |
| connected | Capturing from COM3 at 9600 8E1. |
| invalid frame | CRC mismatch. Frame stored as evidence. |
| timeout | Request observed with no matching response. |
| export complete | CSV export complete. |

## First UI Milestone

The first UI milestone should be replay-only:

- open project.
- load replay fixture or stored session.
- show detected slaves.
- show map table.
- show selected cell details.
- edit display mode and bit labels.
- export CSV/JSONL.

Live serial capture should connect to the same UI after the replay path proves
the display and storage model.
