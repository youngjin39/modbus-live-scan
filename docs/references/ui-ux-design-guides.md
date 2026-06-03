---
title: UI UX Design Guide References
keywords: [ui, ux, references, windows, fluent, qt, accessibility, design-md]
related: [DESIGN.md, docs/ui/ui-ux-design-system.md, docs/ui/workflows-and-wireframes.md, docs/references/awesome-design-md-analysis.md]
created: 2026-06-03
last_used: 2026-06-03
---

# UI UX Design Guide References

These references should guide Modbus Live Scan UI/UX decisions.

## AI Design-System Reference

### VoltAgent Awesome DESIGN.md

URL: https://github.com/VoltAgent/awesome-design-md

Use for:

- structuring an AI-readable `DESIGN.md`.
- documenting visual theme, color roles, typography, components, layout,
  elevation, guardrails, responsive behavior, and prompt guidance.

Project interpretation:

- use the `DESIGN.md` format, not a copied brand skin.
- adapt useful principles from enterprise, developer-tool, data-tool, and
  observability references.
- keep the result specific to a Windows PySide6 Modbus diagnostic workspace.

## Primary References

### Microsoft Windows App Design

URL: https://learn.microsoft.com/en-us/windows/apps/design/

Use for:

- Windows user expectations.
- layout, navigation, input, typography, motion, and app consistency guidance.
- Fluent-aligned Windows application behavior.

Project interpretation:

- The app should feel like a Windows desktop tool.
- Use familiar menus, toolbar, splitters, table views, dialogs, and status bar.
- Do not build a marketing-style landing page.

### Microsoft Fluent 2

URL: https://fluent2.microsoft.design/

Use for:

- modern Microsoft visual language.
- component naming and interaction patterns.
- icon, focus order, color contrast, and accessibility design resources.

Project interpretation:

- Borrow restrained typography, spacing, status, focus, and icon behavior.
- Do not attempt to clone web Fluent components inside PySide6.
- Keep native Qt/Windows behavior where it is clearer for desktop users.

### Microsoft Windows Accessibility Checklist

URL: https://learn.microsoft.com/en-us/windows/apps/design/accessibility/accessibility-checklist

Use for:

- accessible names and descriptions.
- keyboard accessibility.
- readable text.
- contrast and high-contrast checks.
- screen reader and accessibility tooling checks.

Project interpretation:

- every icon-only button needs an accessible name and tooltip.
- status must not depend on color alone.
- the main workflow should be keyboard-operable.

### Qt Model/View Programming

URL: https://doc.qt.io/qt-6/model-view-programming.html

Use for:

- table/list/tree architecture.
- separation between data, views, and delegates.
- scalable map and log tables.

Project interpretation:

- map and event log surfaces should use `QTableView` with custom models.
- selection and display roles should be explicit.
- data should live in domain/storage services, not inside widgets.

### PySide6 QtWidgets

URL: https://doc.qt.io/qtforpython-6.8/PySide6/QtWidgets/index.html

Use for:

- standard widgets.
- layouts.
- model/view classes.
- Qt style behavior.

Project interpretation:

- prefer standard Qt widgets for maintainability.
- rely on layout managers instead of fixed positioning.
- customize appearance lightly.

### Qt Accessibility

URL: https://doc.qt.io/qt-6/accessible.html

Use for:

- scalable UI.
- keyboard navigation.
- colors and contrast.
- assistive tool support.

Project interpretation:

- prefer native widgets and layouts.
- respect OS fonts and color settings where possible.
- set accessibility metadata for custom controls.

## Domain References

### Modbus Official Specifications

Project reference: `docs/references/modbus-official-specs.md`

Use for:

- RTU framing.
- CRC behavior.
- function-code semantics.
- address and exception handling.

Project interpretation:

- UI labels should distinguish observed facts from inferred facts.
- address display must make zero-based and conventional references explicit.

## UI Design Decision

The product UI should be a dense engineering workspace:

- first screen is the live/replay scan workspace.
- primary layout is panes and tables.
- status and diagnostics are always visible.
- interaction style follows Windows and Qt desktop conventions.
- accessibility follows Microsoft and Qt guidance.
