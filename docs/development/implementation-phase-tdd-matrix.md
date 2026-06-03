---
title: Implementation Phase And TDD Matrix
keywords: [implementation, phase, tdd, ui, ux, protocol, storage, capture]
related: [docs/development/phase-slice-plan.md, docs/development/tdd-strategy.md, docs/development/development-start-plan.md, docs/development/design-phase-tdd-completion.md, DESIGN.md]
created: 2026-06-03
last_used: 2026-06-03
---

# Implementation Phase And TDD Matrix

This document links implementation phases to the test strategy. It expands the
phase plan with the UI/UX design gate from `DESIGN.md`.

## Implementation State

The project is still before full application development.

Completed implementation slice:

- `P1.S1 CRC-16/A001`

Prepared but not fully implemented:

- app package skeleton.
- protocol constants.
- RX-only safety contract.
- product design documents.
- root `DESIGN.md`.
- phase-level TDD plan.
- next-session development start plan.
- development handoff.

## Phase Gate Summary

| Phase | Build focus | Entry gate | Exit gate |
|---|---|---|---|
| P0 | harness and skeleton | harness cloned and configured | package imports, harness checks pass |
| P1 | protocol core | TDD ledger opened per slice | deterministic byte fixtures decode safely |
| P2 | map engine | protocol decoded events exist | in-memory maps update with confidence |
| P3 | storage/export | map domain exists | replay data persists and exports |
| P4 | replay UI | DB/export and `DESIGN.md` ready | replay workspace works without hardware |
| P5 | live serial | replay pipeline stable | COM-port RX updates maps without TX |
| P6 | hardening/package | live capture works | packaged Windows MVP completes workflow |

## TDD Categories By Phase

| Phase | Unit | Integration | UI/UX | Edge | Safety | Load/Soak |
|---|---|---|---|---|---|---|
| P1 | CRC, timing, ADU, function decode | none or tiny fixtures | not applicable | malformed frames, invalid CRC, unknown function | invalid frames do not mutate maps | not applicable |
| P2 | transaction matcher, map mutation, format rules | decoded events to map state | display rule contract only | broadcast, timeout, exception, stale response | no unsafe map mutation | not applicable |
| P3 | migrations, repositories, exporters | replay to DB to export | export usability headers | missing annotations, invalid sessions | evidence preserved | DB batch groundwork |
| P4 | table models, inspector models, action models | replay to UI service | layout, accessibility, keyboard, status semantics | empty project, no slaves, invalid DB path | RX-only visible | large map fixture smoke |
| P5 | serial profile, worker, diagnostics | fake serial to pipeline | live diagnostics clarity | COM errors, timing gaps, CRC failures | no serial write calls | repeated start/stop |
| P6 | session browser, package helpers | packaged workflow | visual QA, high contrast, text fit | long captures, large logs | RX-only persists in package | long replay and export soak |

## UI/UX TDD Gates

UI code should not start until these artifacts exist:

- `DESIGN.md`
- `docs/ui/ui-ux-design-system.md`
- `docs/ui/workflows-and-wireframes.md`
- `docs/product/concrete-program-design.md`

For each UI slice, add tests before implementation:

| Slice | Test file | Red condition |
|---|---|---|
| P4.S1 App Shell And Project Flow | `tests/ui/test_app_shell.py` | app shell object does not exist |
| P4.S2 Replay Source Integration | `tests/integration/test_replay_pipeline.py` | replay cannot feed display state |
| P4.S3 Slave List And Map Table | `tests/ui/test_map_table_model.py` | map model cannot expose rows/columns |
| P4.S4 Details, Formatting, And Bit Labels | `tests/ui/test_cell_detail_model.py` | inspector model cannot render/edit format rules |
| P4.S5 Diagnostics And Export Actions | `tests/ui/test_export_actions.py` | export/diagnostic action model does not exist |
| P6.S3 UI Polish And Accessibility | `tests/ui/test_accessibility_contract.py` | required accessible names or status text missing |

## Visual Verification Checklist

Run this checklist before closing a UI slice:

- main workspace opens directly, no landing page.
- RX-only badge is visible near capture controls.
- map table is the largest surface.
- event logs are reachable without leaving the workspace.
- text fits at `1280 x 720`.
- status uses text plus color/icon.
- icon-only controls have tooltips and accessible names.
- raw hex and frame IDs use monospaced text.
- UI state can be produced from replay data without serial hardware.

## Phase-Specific TDD Notes

### P1 Protocol Core

Write protocol tests as pure unit tests. They should not import PySide6,
pyserial, or SQLite.

### P2 Map Engine

Use decoded event fixtures. Avoid UI widgets. Verify confidence and map state
explicitly.

### P3 Storage And Export

Use temporary SQLite databases created by migrations. Export tests should assert
headers, line counts, stable IDs, and raw/display separation.

### P4 Replay UI

Start with model and service tests before widget rendering tests. The first
workspace should run from replay or stored data.

### P5 Live Serial

Use fake serial objects. Test that normal product code never calls write APIs.

### P6 Hardening

Introduce larger fixtures only here. Keep performance tests deterministic and
bounded enough for regular development runs.
