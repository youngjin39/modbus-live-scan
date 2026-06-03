# Harness Profile Report - Modbus Live Scan

Repository: `modbus-live-scan`
Type: `code_app`
Inspected at: `2026-06-03`

## Current Harness Surfaces

- `CLAUDE.md`
- `AGENTS.md`
- `.mir/repo-profile.toml`
- `.mir/harness-config.json`
- `config/repos/modbus-live-scan.json`
- `docs/harness/project-harness-profile.md`
- `tasks/plan.md`
- `tasks/checklist.md`

## Applied Profile

Product runtime:

- Windows desktop application
- Python
- PySide6
- pyserial COM-port capture
- SQLite project database

Product invariants:

- RX-only Modbus RTU observer
- no normal TX path
- one SQLite database per project/workspace
- CSV map export
- JSONL raw/decoded/transaction/map-update log export

## Active Agents

- `main-orchestrator`
- `executor-agent`
- `codex-final-reviewer`
- `quality-agent`
- `fleet-doc-steward`
- `cwe-auditor`
- `dep-auditor`
- `ui-reviewer`
- `runtime-contract-reviewer`

Removed from active project profile:

- `pipeline-validator`
- `ontology-validator`
- `template-sync-validator`

## Active Skills

- `design`
- `verify`
- `code-review`
- `testing`
- `ui-design`
- `governance`
- `automation`
- `bluebricks`
- `commit`

Removed from active project profile:

- `knowledge`
- `efficiency`

## Evidence

- Product direction: `docs/product/product-direction.md`
- Overall program design: `docs/product/program-design.md`
- Roadmap: `docs/product/mvp-roadmap.md`
- Implementation structure: `docs/architecture/implementation-structure.md`
- Module blueprints: `docs/architecture/module-blueprints.md`
- Data flow and state model: `docs/architecture/data-flow-and-state-model.md`
- Storage/export model: `docs/architecture/storage-and-export-model.md`
- SQLite plan: `docs/architecture/sqlite-schema-plan.md`
- JSONL schemas: `docs/architecture/jsonl-log-schemas.md`
- UI workflows: `docs/ui/workflows-and-wireframes.md`
- Harness profile: `docs/harness/project-harness-profile.md`
- Harness decision: `docs/decisions/adr-53-product-specific-harness-profile.md`

## Verification

- `uv --native-tls run --no-project --with jsonschema python scripts\verify_repo_agent_management.py` -> pass
- `uv --native-tls run --no-project --with pytest --with pytest-asyncio --with jsonschema --with httpx --with sqlite-vec --with markdown-it-py python -m pytest` -> pass, 5 tests

## Next Step

Create TDD ledger entries and scaffold the first protocol-core slice.
