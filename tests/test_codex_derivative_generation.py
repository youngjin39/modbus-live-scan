"""Regression tests for generated Codex derivative artifacts."""

import tomllib
from pathlib import Path


def test_codex_agent_derivatives_skip_nameless_sources():
    agents_dir = Path(".codex/agents")
    empty_agent_path = agents_dir / ".toml"

    assert not empty_agent_path.exists()


def test_codex_agent_derivatives_have_non_empty_names():
    agents_dir = Path(".codex/agents")
    agent_files = sorted(agents_dir.glob("*.toml"))

    assert agent_files
    for agent_file in agent_files:
        payload = tomllib.loads(agent_file.read_text(encoding="utf-8"))
        assert payload.get("name"), f"{agent_file} has an empty name"
