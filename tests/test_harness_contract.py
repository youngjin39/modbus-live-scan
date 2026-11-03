"""Regression tests for the repository-owned Claude/Codex harness contract."""

import importlib.util
import re
import tomllib
from pathlib import Path

PLUGIN_SKILL_SLUGS = {
    "app-investigation",
    "automation",
    "bluebricks",
    "code-review",
    "commit",
    "design",
    "efficiency",
    "governance",
    "knowledge",
    "memory-evaluation",
    "memory-gc",
    "ontology",
    "reference-app-profile",
    "repo-maintenance",
    "rust",
    "selective-relations",
    "spec-architect",
    "testing",
    "verify",
}


def _load_script(name):
    spec = importlib.util.spec_from_file_location(name, Path("scripts") / f"{name}.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_claude_entrypoint_imports_the_canonical_harness():
    claude = Path("CLAUDE.md").read_text(encoding="utf-8")

    assert "\n@HARNESS.md\n" in claude
    assert Path("HARNESS.md").exists()


def test_generated_codex_surfaces_match_their_claude_sources():
    module = _load_script("generate_agent_derivatives")

    assert module.main(["--check"]) == 0


def test_codex_agents_parse_and_review_agents_are_read_only():
    agents = sorted(Path(".codex/agents").glob("*.toml"))

    assert agents
    for agent in agents:
        payload = tomllib.loads(agent.read_text(encoding="utf-8"))
        assert payload["name"] == agent.stem
        if agent.stem.endswith("-reviewer"):
            assert payload["sandbox_mode"] == "read-only"


def test_project_skills_do_not_shadow_common_plugin_skills():
    local = {path.parent.name for path in Path(".claude/skills").glob("*/SKILL.md")}

    assert local
    assert not local & PLUGIN_SKILL_SLUGS
    assert all(slug.startswith("modbus-live-scan-") for slug in local)


def test_memory_index_is_configured_and_ignored():
    config = tomllib.loads(Path("harness_a.toml").read_text(encoding="utf-8"))
    ignored = Path(".gitignore").read_text(encoding="utf-8").splitlines()

    assert config["memory"]["backend"] == "sqlite_fts5"
    assert config["memory"]["db_path"] == ".mir/memory.db"
    assert ".mir/" in ignored


def test_mir_wrapper_pins_an_exact_provider_revision():
    module = _load_script("mir")

    assert re.fullmatch(r"[0-9a-f]{40}", module.MIR_YOKE_REVISION)
    assert module.command(["--help"])[-2:] == ["mir", "--help"]


def test_claude_settings_register_no_shell_hooks():
    settings = Path(".claude/settings.json").read_text(encoding="utf-8")

    assert ".sh" not in settings
    assert "bash" not in settings.lower()
