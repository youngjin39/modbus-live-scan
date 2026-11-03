---
title: ADR-54 Mir Yoke Harness Modernization
keywords: [adr, harness, mir-yoke, claude, codex, memory]
related: [HARNESS.md, docs/harness/harness-bootstrap.md, docs/decisions/adr-53-product-specific-harness-profile.md]
created: 2026-11-04
---

# ADR-54 Mir Yoke Harness Modernization

## Status

Accepted. Supersedes ADR-53.

## Context

The repository carried the 2026-06 `claude-codex-harness` template: fleet-era ADRs and phase
documents, a vendored `src/mir` CLI shipped inside the product wheel with unused dependencies,
14 disabled Bash hooks, copied common skills that now collide with the user-scope Mir Yoke
plugins, a Codex configuration that set approval and sandbox policy, and a DB-canonical memory
contract whose database was never created.

## Decision

- Adopt the Mir Yoke existing-repository shape: repository-owned `HARNESS.md` as the single
  contract, thin `CLAUDE.md` (imports it) and generated `AGENTS.md`.
- Remove the template residue, including `src/mir`, its console script, entry point, and the
  `httpx`, `sqlite-vec`, and `markdown-it-py` dependencies from the product package.
- Take common workflows from the `mir-core` and `mir-code` plugins; keep only project-unique
  skills and one read-only reviewer agent, with a Python Claude-to-Codex generator and parity check.
- Add no project Claude or Codex hooks on this Windows host.
- Keep tracked Markdown as the memory source of truth and index it in an ignored SQLite+FTS5
  `.mir/memory.db` through a pinned provider wrapper, `scripts/mir.py`.

## Consequences

- The product wheel contains only `modbus_live_scan`.
- History of the removed template remains in Git.
- A provider upgrade is a deliberate change to the pinned revision, recorded in
  `docs/harness/harness-bootstrap.md`.
