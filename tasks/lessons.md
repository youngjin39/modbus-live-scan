# Lessons

Tracked rules learned in this repository. Add a rule after a pattern fires twice. The memory index
picks this file up on the next `python scripts/memory_sync.py`.

## Do not register Bash-based agent hooks on this Windows host
- Why: the template's shell hooks opened repeated Git Bash windows during Claude and Codex
  sessions and had to be disabled.
- How to apply: implement any needed hook behavior as a Python entrypoint, or keep it in the Git
  pre-commit hook.
- Evidence: `.codex/hooks.json` note before ADR-54; ADR-54.

## Run the pinned Mir provider with Git long paths enabled per process
- Why: the Mir Yoke checkout contains paths longer than the Windows path limit, so `uvx` failed
  with "Filename too long".
- How to apply: always go through `python scripts/mir.py`; never change global Git configuration
  to work around it.
- Evidence: harness modernization session, 2026-11-04.
