# Modbus Live Scan — Claude Entrypoint

@HARNESS.md

## Claude runtime notes

- Project skills and agents live in `.claude/skills/` and `.claude/agents/`; they are the canonical
  sources for the generated Codex surfaces.
- After editing `HARNESS.md` or anything under `.claude/skills/` or `.claude/agents/`, run
  `python scripts/generate_agent_derivatives.py` and include the regenerated files.
- Keep `tasks/plan.md` and `tasks/handoffs/session-handoff-LATEST.md` current at the end of a
  substantial session.
