---
title: ADR-53 Product-Specific Harness Profile
keywords: [adr, harness, agents, skills, modbus-live-scan]
related: [docs/decisions/adr-54-mir-yoke-harness-modernization.md]
created: 2026-06-03
last_used: 2026-06-03
---

# ADR-53 Product-Specific Harness Profile

## Status

Superseded by [ADR-54](adr-54-mir-yoke-harness-modernization.md) on 2026-11-04. The agents,
skills, and profile files named below were removed.

## Decision

The project harness is configured for Modbus Live Scan as a Windows Python /
PySide6 code application, not as the original public harness template.

Keep active:

- main-orchestrator
- executor-agent
- codex-final-reviewer
- quality-agent
- fleet-doc-steward
- cwe-auditor
- dep-auditor
- ui-reviewer
- runtime-contract-reviewer

Remove from the active project profile:

- pipeline-validator
- ontology-validator
- template-sync-validator

Keep active skills:

- design
- verify
- code-review
- testing
- ui-design
- governance
- automation
- bluebricks
- commit

Remove default skills:

- knowledge
- efficiency

## Rationale

The project is a desktop protocol-observer application. It needs strong code,
dependency, UI, runtime-contract, testing, and governance review. It does not
need data-pipeline, content-ontology, or public-template sync specialists in the
default active profile.

## Consequences

- `CLAUDE.md` and generated `AGENTS.md` describe the Modbus Live Scan profile.
- `.mir/harness-config.json` and `config/repos/modbus-live-scan.json` use the
  product-specific active agent and skill lists.
- Implementation remains design-first and TDD-led.
- Product invariants are part of the harness role policy:
  - RX-only Modbus RTU observer
  - one SQLite database per project
  - CSV map export
  - JSONL event-log export
