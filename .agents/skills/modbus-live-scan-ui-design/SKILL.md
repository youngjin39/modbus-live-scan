---
name: modbus-live-scan-ui-design
description: UI design gate for Modbus Live Scan PySide6 screens, dialogs, toolbars, menus, tables, and icons. Use before writing or changing UI code under src/modbus_live_scan/ui. Not for protocol, storage, or export logic without a visible UI change.
---

<!-- GENERATED FILE: edit .claude/skills/modbus-live-scan-ui-design/SKILL.md and run python scripts/generate_agent_derivatives.py -->

# Modbus Live Scan UI Design

Produce a short design note before UI code, then implement it test-first.

## Read first

- `DESIGN.md` — the root UI contract.
- `docs/ui/ui-ux-design-system.md`, `docs/ui/workflows-and-wireframes.md`,
  `docs/ui/register-map-display.md`.
- The affected modules in `src/modbus_live_scan/ui/` and tests in `tests/ui/`.

## Design note

1. User flow: entry point, steps, and the state each step reads or changes.
2. Wireframe: a text layout of the affected window, dock, dialog, or table.
3. Component spec: widgets, models, Qt roles, signals and slots, keyboard shortcuts, accessible
   names, tooltips, and empty, error, and long-capture states.
4. Status is never color-only; RX-only state stays visible and no control implies transmission.

## Implementation checks

- Add or update an offscreen test in `tests/ui/` that exercises the real slot, not only `QAction`
  metadata.
- Keep capture data off the GUI thread; deliver it through signals.
- Run `python scripts/verify.py`. For visible changes, also run the app and inspect the screen.
