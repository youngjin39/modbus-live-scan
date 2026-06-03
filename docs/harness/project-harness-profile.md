---
title: Project Harness Profile
keywords: [harness, profile, agents, skills, governance, modbus-live-scan]
related: [config/repos/modbus-live-scan.json, .mir/repo-profile.toml]
created: 2026-06-03
last_used: 2026-06-03
---

# Project Harness Profile

## Purpose

Configure the harness for a Windows Python/PySide6 Modbus RTU desktop product,
not for the original public harness template.

## Active Agent Set

| Agent | Keep | Reason |
|---|---|---|
| main-orchestrator | Yes | Planning and orchestration. |
| executor-agent | Yes | Code/TDD execution lane. |
| codex-final-reviewer | Yes | Final implementation review. |
| quality-agent | Yes | Quality review fallback. |
| fleet-doc-steward | Yes | Harness and doc governance. |
| cwe-auditor | Yes | Serial, storage, export, and UI code need security review. |
| dep-auditor | Yes | PySide6, pyserial, packaging, and SQLite dependencies need drift review. |
| ui-reviewer | Yes | PySide6 UI and accessibility review. |
| runtime-contract-reviewer | Yes | Protocol/storage public contracts and error taxonomy. |
| pipeline-validator | No | This is not a data pipeline project. |
| ontology-validator | No | This is not a content taxonomy project. |
| template-sync-validator | No | This is no longer the public template source. |

## Active Skill Set

Keep:

- design
- verify
- code-review
- testing
- ui-design
- governance
- automation
- bluebricks
- commit

Remove by default:

- knowledge
- efficiency

## Harness Gates

- Design-first remains required before code implementation.
- `tasks/tdd.json` must be updated before implementation paths are edited.
- Protocol, storage, export, and UI tests are required for MVP code slices.
- RX-only behavior is a product safety invariant and should be covered by tests.

## Evidence Sinks

- Root UI design contract: `DESIGN.md`
- Product direction: `docs/product/product-direction.md`
- Overall program design: `docs/product/program-design.md`
- Concrete program design: `docs/product/concrete-program-design.md`
- MVP roadmap: `docs/product/mvp-roadmap.md`
- Phase/slice implementation plan: `docs/development/phase-slice-plan.md`
- Design/phase/TDD completion record: `docs/development/design-phase-tdd-completion.md`
- Development start plan: `docs/development/development-start-plan.md`
- Implementation phase/TDD matrix: `docs/development/implementation-phase-tdd-matrix.md`
- TDD strategy: `docs/development/tdd-strategy.md`
- Slide-style design review outline: `docs/development/design-slides.md`
- Slice backlog: `docs/development/slice-backlog.md`
- Protocol design: `docs/protocol/modbus-rtu-observer.md`
- Architecture: `docs/architecture/`
- Module blueprints: `docs/architecture/module-blueprints.md`
- Data flow and state model: `docs/architecture/data-flow-and-state-model.md`
- UI design: `docs/ui/register-map-display.md`
- UI UX design system: `docs/ui/ui-ux-design-system.md`
- UI workflows: `docs/ui/workflows-and-wireframes.md`
- UI UX guide references: `docs/references/ui-ux-design-guides.md`
- Awesome DESIGN.md analysis: `docs/references/awesome-design-md-analysis.md`
- Storage/export: `docs/architecture/storage-and-export-model.md`
- Wiring safety: `docs/hardware/rx-only-wiring-guide.md`
- Active plan: `tasks/plan.md`
- Implementation ledger: `tasks/tdd.json`
- Next-session handoff: `tasks/handoffs/development-start-handoff-2026-06-03.md`
