"""Generate Codex surfaces from the canonical Claude and harness sources.

Usage: python scripts/generate_agent_derivatives.py [--check]

Sources                                  Generated
HARNESS.md                            -> AGENTS.md
.claude/skills/<slug>/SKILL.md        -> .agents/skills/<slug>/SKILL.md
.claude/agents/<slug>.md              -> .codex/agents/<slug>.toml

Generation is deterministic and removes stale outputs. `--check` writes nothing and exits 1 when a
generated surface is missing, stale, or extra.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = "scripts/generate_agent_derivatives.py"
WRITE_TOOLS = {"Write", "Edit", "MultiEdit", "NotebookEdit", "Bash"}

AGENTS_CODEX_NOTES = """
## Codex runtime notes

- Project skills are generated under `.agents/skills/`; project agents under `.codex/agents/`.
  Edit their `.claude/` sources and run `python scripts/generate_agent_derivatives.py`.
- Approval, sandbox, and network policy belong to the operator's Codex configuration, not this
  repository.
"""


def split_frontmatter(text: str, source: str) -> tuple[dict[str, str], str]:
    lines = text.splitlines(keepends=True)
    if not lines or lines[0].strip() != "---":
        raise ValueError(f"{source}: missing YAML frontmatter")
    for index in range(1, len(lines)):
        if lines[index].strip() == "---":
            fields: dict[str, str] = {}
            for line in lines[1:index]:
                if ":" in line:
                    key, value = line.split(":", 1)
                    fields[key.strip()] = value.strip().strip('"')
            return fields, "".join(lines[index + 1 :])
    raise ValueError(f"{source}: unterminated YAML frontmatter")


def marker(source: str) -> str:
    return f"GENERATED FILE: edit {source} and run python {SCRIPT}"


def render_agents_md() -> str:
    harness = (ROOT / "HARNESS.md").read_text(encoding="utf-8")
    return f"<!-- {marker('HARNESS.md')} -->\n\n{harness.rstrip()}\n{AGENTS_CODEX_NOTES}"


def render_skill(source: Path) -> str:
    text = source.read_text(encoding="utf-8")
    rel = source.relative_to(ROOT).as_posix()
    fields, body = split_frontmatter(text, rel)
    if not fields.get("name"):
        raise ValueError(f"{rel}: frontmatter needs a name")
    head = text[: len(text) - len(body)]
    return f"{head}\n<!-- {marker(rel)} -->\n{body}"


def toml_string(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)


def render_agent(source: Path) -> str:
    rel = source.relative_to(ROOT).as_posix()
    fields, body = split_frontmatter(source.read_text(encoding="utf-8"), rel)
    name = fields.get("name", "")
    if not name:
        raise ValueError(f"{rel}: frontmatter needs a name")
    tools = {t.strip() for t in fields.get("tools", "").split(",") if t.strip()}
    denied = {t.strip() for t in fields.get("disallowedTools", "").split(",") if t.strip()}
    read_only = (bool(tools) and not (tools & WRITE_TOOLS)) or {"Write", "Edit"} <= denied
    lines = [
        f"# {marker(rel)}",
        f"name = {toml_string(name)}",
        f"description = {toml_string(fields.get('description', ''))}",
    ]
    if read_only:
        lines.append('sandbox_mode = "read-only"')
    instructions = "Use `AGENTS.md` as the shared repository contract.\n\n" + body.strip() + "\n"
    if "'''" in instructions:
        lines.append(f"developer_instructions = {toml_string(instructions)}")
    else:
        lines.append(f"developer_instructions = '''\n{instructions}'''")
    return "\n".join(lines) + "\n"


def expected_outputs() -> dict[Path, str]:
    outputs = {ROOT / "AGENTS.md": render_agents_md()}
    for source in sorted((ROOT / ".claude" / "skills").glob("*/SKILL.md")):
        target = ROOT / ".agents" / "skills" / source.parent.name / "SKILL.md"
        outputs[target] = render_skill(source)
    for source in sorted((ROOT / ".claude" / "agents").glob("*.md")):
        outputs[ROOT / ".codex" / "agents" / f"{source.stem}.toml"] = render_agent(source)
    return outputs


def existing_generated() -> set[Path]:
    found = set((ROOT / ".agents" / "skills").glob("*/SKILL.md"))
    found |= set((ROOT / ".codex" / "agents").glob("*.toml"))
    return found


def main(argv: list[str]) -> int:
    check = "--check" in argv
    outputs = expected_outputs()
    stale = sorted(existing_generated() - set(outputs))
    drift = [
        path
        for path, content in outputs.items()
        if not path.exists() or path.read_text(encoding="utf-8") != content
    ]
    if check:
        for path in drift:
            print(f"[derivatives] stale or missing: {path.relative_to(ROOT).as_posix()}")
        for path in stale:
            print(f"[derivatives] extra: {path.relative_to(ROOT).as_posix()}")
        return 1 if drift or stale else 0
    for path in drift:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(outputs[path], encoding="utf-8", newline="\n")
    for path in stale:
        path.unlink()
        if path.parent != ROOT / ".codex" / "agents" and not any(path.parent.iterdir()):
            path.parent.rmdir()
    print(f"[derivatives] {len(drift)} written, {len(stale)} removed, {len(outputs)} total")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
