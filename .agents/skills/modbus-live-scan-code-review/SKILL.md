---
name: modbus-live-scan-code-review
description: Project-specific review checklist for Modbus Live Scan changes under src/modbus_live_scan, tests, packaging, or CI. Use when reviewing a diff, branch, or slice of this repository. Not for generic review of other repositories; use mir-code:code-review for repository-neutral guidance.
---

<!-- GENERATED FILE: edit .claude/skills/modbus-live-scan-code-review/SKILL.md and run python scripts/generate_agent_derivatives.py -->

# Modbus Live Scan Code Review

Read `HARNESS.md`, the requested change, and the bounded diff. Then check the risks below and cite
file and line evidence for every finding. Return `Sound` or `Changes requested`.

## Product risks

- RX-only: no serial `write`, TX helper, or bus-driving API may appear in
  `src/modbus_live_scan/capture/` or anywhere else; `safety/rx_only.py` and
  `tests/protocol/test_safety_contract.py` must stay consistent.
- Protocol: RTU framing and inter-frame timing (`protocol/rtu_frame.py`), CRC-16/A001
  (`protocol/crc.py`), function decode for public codes, exception responses, and
  request/response pairing (`protocol/transaction_matcher.py`) against
  `docs/protocol/modbus-rtu-observer.md`.
- Maps: address growth, 0/1-based reference display, raw value vs display format separation
  (`domain/map.py`, `domain/format_rules.py`, `domain/map_update.py`).
- Storage: one SQLite DB per project, forward-only migrations in `storage/migrations/`,
  transactional writes, schema matching `docs/architecture/sqlite-schema-plan.md`.
- Export: deterministic CSV columns and JSONL records matching
  `docs/architecture/jsonl-log-schemas.md` and `docs/architecture/storage-and-export-model.md`.
- UI: Qt objects touched only on the GUI thread, worker signals for capture data, actions wired to
  real slots, accessibility names and non-color-only status per `DESIGN.md` and `docs/ui/`.
- Packaging and CI: `packaging/windows/modbus-live-scan.spec`, `scripts/build_commit_artifacts.py`,
  and `.github/workflows/build.yml`; signing secrets never echoed or committed.

## Evidence rules

- Changed behavior needs a test in the matching `tests/<area>/` directory.
- Verification is `python scripts/verify.py`; a missing or failed run is unevaluated, not a pass.
- Separate blockers from optional improvements. Do not modify the repository while reviewing.
