---
title: Harness bootstrap and provenance
keywords: [harness, mir-yoke, claude, codex, memory, provenance]
related: [HARNESS.md, docs/decisions/adr-54-mir-yoke-harness-modernization.md]
created: 2026-11-04
---

# Harness Bootstrap And Provenance

## Reference

- Reference: [youngjin39/mir-yoke](https://github.com/youngjin39/mir-yoke) tag `v0.13.64`, commit
  `4774e56c85ebdb3cdee355eae974d4c92058ade8`. Used as read-only reference material following its
  existing-repository flow (Starter comparison, Harness Engineering Upgrade Guide, and Windows
  reference adaptation). Mir Yoke has no authority over this repository and its drift is not
  tracked.
- Replaced: the 2026-06 `youngjin39/claude-codex-harness` template install (see ADR-54).

## Canonical and generated surfaces

| Canonical source | Generated output | Command |
| --- | --- | --- |
| `HARNESS.md` | `AGENTS.md` | `python scripts/generate_agent_derivatives.py` |
| `.claude/skills/<slug>/SKILL.md` | `.agents/skills/<slug>/SKILL.md` | same |
| `.claude/agents/<slug>.md` | `.codex/agents/<slug>.toml` | same |
| `scripts/git-hooks/pre-commit` | `.git/hooks/pre-commit` (local copy) | copy the file |
| tracked Markdown in `harness_a.toml` | `.mir/memory.db` (ignored) | `python scripts/memory_sync.py --init` |

`CLAUDE.md` imports `HARNESS.md` with `@HARNESS.md`, so Claude loads the full contract while the
entrypoint stays thin. `python scripts/generate_agent_derivatives.py --check` fails on drift and
runs inside `python scripts/verify.py` and `tests/test_harness_contract.py`.

## Capabilities

- Common skills come from the user-scope Mir Yoke plugins `mir-core`, `mir-code`, and
  `mir-lifecycle-hooks` (SessionStart continuity reminder). No local skill shares a plugin slug.
- Project-owned: `modbus-live-scan-code-review` and `modbus-live-scan-ui-design` skills, and the
  read-only `modbus-live-scan-code-reviewer` agent.
- No project Claude or Codex hooks. The earlier Bash hooks opened Git Bash windows on this Windows
  host, so hook-time behavior is limited to the Git pre-commit hook.
- Repository Codex configuration holds no approval, sandbox, or routing policy; the operator's
  Codex configuration owns it.

## Memory

- Backend SQLite+FTS5, vectors off. The pinned provider runs through `python scripts/mir.py`, which
  calls `uvx` for the exact commit above and keeps uv caches, tools, temporary files, and XDG
  directories below ignored `.mir/runtime/`. It enables Git long paths for its own process only,
  because the provider checkout exceeds the Windows path limit.
- Rebuild from scratch: delete `.mir/memory.db`, then run `python scripts/memory_sync.py --init` and
  `python scripts/mir.py memory doctor --project-root . --json` (expect `"status":"ready"`).
- Task retrieval: `python scripts/mir.py context pull "<task query>" --db .mir/memory.db
  --project-root .`.

## Verification

- `python scripts/verify.py`: generated parity, `ruff check src/modbus_live_scan tests scripts`,
  and the offscreen pytest suite.
- The pre-commit hook syncs memory when the index exists (non-blocking), then builds the wheel and
  the PyInstaller bundle into `dist/` and stages it.

## Upgrading the reference

Change `MIR_YOKE_REVISION` in `scripts/mir.py`, update this file, rebuild the memory index, and run
`python scripts/verify.py`. Re-read the Mir Yoke upgrade guide for changes worth adopting; never
copy its maintainer checkout into this repository.
