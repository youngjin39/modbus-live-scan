# Modbus Live Scan DESIGN.md

This file defines the UI design language for Modbus Live Scan. It is written
for coding and design agents that will implement the PySide6 desktop interface.

The format follows the DESIGN.md idea popularized by AI UI design-system
documents: define atmosphere, tokens, components, layout, rules, responsive
behavior, and implementation prompts in plain Markdown.

## 1. Visual Theme And Atmosphere

Modbus Live Scan is a Windows desktop engineering diagnostic workspace.

The UI should feel:

- precise.
- calm.
- data-dense.
- field-ready.
- trustworthy.
- operational rather than decorative.

Design influences:

- IBM/Carbon-style enterprise precision: flat surfaces, hairline separators,
  disciplined spacing, clear semantic status.
- Linear-style product workspace discipline: minimal chrome, strong focus on
  the working surface, subtle panel hierarchy.
- ClickHouse-style technical density: raw values, logs, and code-like evidence
  should be legible and prominent.
- Sentry-style diagnostic clarity: errors, warnings, invalid frames, and
  timeouts are first-class evidence, not hidden failures.

Do not copy any brand identity directly. Adapt the useful design principles to
a Windows PySide6 engineering tool.

## 2. Color Palette And Roles

Use neutral surfaces with semantic accents. The app must not be dominated by a
single hue family.

Light theme default:

| Role | Color | Use |
|---|---|---|
| canvas | `#f7f8fa` | app background |
| surface | `#ffffff` | panes, dialogs, toolbar |
| surface-muted | `#f0f2f5` | table headers, alternate rows |
| border | `#d8dde5` | splitters, row dividers, input borders |
| text | `#1f2933` | primary text |
| text-muted | `#596575` | secondary text |
| text-subtle | `#7b8794` | helper text and disabled labels |
| accent | `#2563eb` | selected item, focus, connected/capturing |
| success | `#168a3a` | confirmed, valid |
| warning | `#b7791f` | inferred, stale, ambiguous timing |
| danger | `#c2413b` | invalid, exception, CRC error |
| info | `#0f766e` | diagnostics, replay |
| rx-only | `#334155` | RX-only status badge |

Dark theme optional:

| Role | Color | Use |
|---|---|---|
| canvas | `#111827` | app background |
| surface | `#1f2937` | panes and dialogs |
| surface-muted | `#273244` | table headers and alternate rows |
| border | `#3b4556` | separators |
| text | `#f8fafc` | primary text |
| text-muted | `#cbd5e1` | secondary text |
| accent | `#60a5fa` | selected item and focus |
| success | `#4ade80` | confirmed, valid |
| warning | `#facc15` | inferred, stale |
| danger | `#f87171` | invalid, exception |

Color rules:

- Status is never color-only. Always pair color with text or icon.
- Keep selection blue and semantic states green/yellow/red.
- Do not use purple-blue gradients as a dominant visual language.
- Do not use decorative gradient blobs or atmospheric backgrounds.

## 3. Typography Rules

Use the Windows system UI font through Qt by default.

| Token | Size | Weight | Use |
|---|---|---|---|
| title | 18 px | 600 | pane title, selected slave header |
| section | 14 px | 600 | inspector section label |
| body | 13 px | 400 | normal UI text |
| body-strong | 13 px | 600 | active state, table emphasis |
| caption | 12 px | 400 | status metadata, timestamps |
| table | 13 px | 400 | table cells |
| mono | 12-13 px | 400 | raw hex, CRC, frame IDs, register hex |

Typography rules:

- Letter spacing is 0.
- Do not scale font size with viewport width.
- Use monospaced text only for raw protocol evidence, hex values, and IDs.
- Keep toolbar and table typography compact.
- Avoid oversized hero-style type inside app panels.

## 4. Component Styling

### App Shell

Use `QMainWindow` with:

- menu bar.
- top connection toolbar.
- central splitter workspace.
- right inspector.
- bottom log dock.
- status bar.

### Connection Toolbar

Controls:

- project name.
- COM port selector.
- refresh port icon button.
- baud/data/parity/stop selectors.
- connect/stop button.
- RX-only badge.
- wiring guide button.

Rules:

- capture controls are disabled until a project is open.
- serial settings are locked while capturing.
- connect becomes stop during capture.
- RX-only badge is always visible near capture actions.

### Slave Navigator

Use a compact list or table.

Columns:

- slave address.
- state.
- values.
- errors.
- last seen.

States:

- active.
- quiet.
- timeout.
- crc-error.
- exception.

### Map Table

Use `QTableView` with `QAbstractTableModel`.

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
- note marker.

Rules:

- raw values and frame IDs use mono font.
- updated rows may briefly highlight.
- invalid or uncertain rows stay visible.
- row height target is 24-30 px.
- table sorting/filtering can be added after the first replay UI.

### Inspector

Sections:

- selected address summary.
- source transaction.
- format rule.
- bit labels.
- annotation notes.

Use compact form controls. Do not place cards inside cards.

### Event Logs

Use bottom tabs:

- raw.
- decoded.
- transactions.
- map updates.
- diagnostics.

Selecting an event should highlight related map cells when that relationship is
available.

## 5. Layout Principles

Main layout:

```text
MenuBar
ConnectionToolbar
HorizontalSplitter
  Left: SlaveNavigator + DiagnosticsSummary
  Center: MapHeader + TableTypeTabs + MapTable
  Right: CellDetailsInspector
BottomDock: EventLogs
StatusBar
```

Spacing:

- base unit: 4 px.
- common spacing: 8 px.
- pane padding: 8-12 px.
- toolbar height: 36-44 px.
- splitter handles use platform default size.

Pane sizing:

- left pane: 220-280 px.
- center pane: flexible and largest.
- right pane: 320-420 px.
- bottom log dock: 180-260 px.

## 6. Depth And Elevation

Use flat hierarchy:

- borders and splitters define pane boundaries.
- table headers and alternate rows use muted surfaces.
- dialogs may use normal platform elevation.
- avoid decorative shadows in the main workspace.
- border radius is 0-6 px, only where native widgets need it.

## 7. Do And Do Not

Do:

- start on the working scan workspace.
- show RX-only status before capture.
- use tables, panes, splitters, toolbars, and dialogs.
- keep invalid frames and diagnostics visible.
- show confidence explicitly.
- keep raw captured data separate from display rules.
- prefer Qt standard widgets and layouts.
- add tooltips and accessible names for icon buttons.

Do not:

- create a marketing landing page.
- hide uncertainty or invalid data.
- use cards as the main layout system.
- use decorative gradients, blobs, illustrations, or hero imagery.
- use color as the only state indicator.
- use negative letter spacing.
- parse Modbus bytes inside UI widgets.
- expose serial TX controls in the MVP.

## 8. Responsive Desktop Behavior

Minimum useful desktop size: `1280 x 720`.

If width is constrained:

- keep toolbar visible.
- allow the right inspector to collapse.
- allow bottom logs to collapse.
- keep the map table as the central primary surface.

If height is constrained:

- shrink bottom dock first.
- preserve toolbar and map table.
- keep status bar visible.

## 9. Agent Prompt Guide

When implementing UI, follow this prompt:

```text
Build a PySide6 Windows desktop engineering workspace for Modbus Live Scan.
Use QMainWindow, a connection toolbar, split panes, QTableView model/view
tables, a right inspector, bottom log tabs, and a status bar. Keep the style
flat, neutral, compact, and status-driven. Show RX-only safety, serial settings,
slave maps, cell details, and evidence logs. Do not build a landing page. Do not
use decorative cards, gradients, or illustrations. Keep protocol decoding out
of UI widgets.
```

Before finishing a UI slice:

- verify text does not overlap at `1280 x 720`.
- verify status is not color-only.
- verify icon-only buttons have accessible names and tooltips.
- verify the UI can run from replay data without serial hardware.
