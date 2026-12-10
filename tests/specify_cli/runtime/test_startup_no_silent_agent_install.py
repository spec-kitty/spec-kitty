"""DL6 (R-6): ordinary CLI use never installs into an agent's home folder.

The root callback used to install the canonical skills into the user-global
root of *every* skill-capable agent (``~/.claude/skills``, ``~/.agents/skills``,
``~/.qwen/skills`` ...) on each command, even outside a repository, and to
first-install the configured agents' global commands. Now startup only
*refreshes* what Spec Kitty already installed, for the agents the project at the
working directory configures (``.kittify/config.yaml``). A first install happens
only through an explicit command: ``init``, ``agent config add``, ``agent config
sync --create-missing``, ``upgrade`` or ``doctor ... --fix``.

The CLI runs through the real root callback and error hook, as in
``test_readonly_home_startup.py``.
"""

from __future__ import annotations

import logging
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

import specify_cli
import specify_cli.runtime.agent_commands as agent_commands
import specify_cli.runtime.agent_skills as agent_skills
from specify_cli.core.config import AGENT_COMMAND_CONFIG, AGENT_SKILL_CONFIG
from specify_cli.skills.paths import get_primary_global_skill_root
from specify_cli.skills.registry import SkillRegistry

pytestmark = [pytest.mark.unit, pytest.mark.fast]

_SKILL = "spec-kitty-test-skill"
_NOTICE = "no longer installs agent skills"


@pytest.fixture()
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("SPEC_KITTY_HOME", str(home / ".kittify"))
    for name in ("OPENCODE_CONFIG_DIR", "XDG_CONFIG_HOME", "LLXPRT_CONFIG_HOME", "CLAUDE_CONFIG_DIR", "SPECIFY_REPO_ROOT"):
        monkeypatch.delenv(name, raising=False)
    return home


@pytest.fixture()
def sources(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Small deterministic sources for the three startup owners."""
    from specify_cli.shims.registry import PROMPT_DRIVEN_COMMANDS

    missions = tmp_path / "package" / "missions"
    (missions / "software-dev" / "templates").mkdir(parents=True)
    (missions / "software-dev" / "mission.yaml").write_text("test-mission")
    (missions / "software-dev" / "templates" / "spec.md").write_text("test-template")
    (tmp_path / "package" / "scripts").mkdir()
    (tmp_path / "package" / "scripts" / "validate.py").write_text("# validate")
    (tmp_path / "package" / "AGENTS.md").write_text("# Agents")
    monkeypatch.setenv("SPEC_KITTY_TEMPLATE_ROOT", str(missions))

    templates = tmp_path / "command-templates"
    for command in PROMPT_DRIVEN_COMMANDS:
        (templates / command).mkdir(parents=True)
        (templates / command / "prompt.md").write_text(f"---\ndescription: {command}\n---\n# {command}\n", encoding="utf-8")
    monkeypatch.setattr(agent_commands, "_get_command_templates_dir", lambda: templates)

    skill_dir = tmp_path / "doctrine_skills" / _SKILL
    skill_dir.mkdir(parents=True)
    (skill_dir / "SKILL.md").write_text(f"---\nname: {_SKILL}\ndescription: test\n---\n# test\n", encoding="utf-8")
    registry = SkillRegistry(tmp_path / "doctrine_skills")
    monkeypatch.setattr(agent_skills, "_discover_registry", lambda: registry)


@pytest.fixture(autouse=True)
def _fresh_app(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    # _get_app() memoizes a process-global app narrowed to sys.argv.
    monkeypatch.setattr(specify_cli, "_APP", None)
    yield


def _run(argv: list[str], monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "argv", ["spec-kitty", *argv])
    with pytest.raises(SystemExit):
        specify_cli._run_app_with_error_hook(specify_cli._get_app(), json_mode="--json" in argv)


def _project(root: Path, agents: list[str]) -> Path:
    (root / ".kittify").mkdir(parents=True)
    lines = ["agents:", "  available:", *(f"    - {agent}" for agent in agents)]
    (root / ".kittify" / "config.yaml").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return root


def _agent_roots() -> set[Path]:
    """Every user-global skill and command root of every supported agent."""
    roots = {root for agent in AGENT_SKILL_CONFIG if (root := get_primary_global_skill_root(agent)) is not None}
    return roots | {agent_commands.get_global_command_dir(agent) for agent in AGENT_COMMAND_CONFIG}


def _written_agent_roots() -> list[Path]:
    return sorted(root for root in _agent_roots() if root.exists())


def test_command_outside_a_repository_writes_no_agent_root(home: Path, sources: None, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    monkeypatch.chdir(outside)

    _run(["agent", "tasks", "status", "--json"], monkeypatch)

    assert _written_agent_roots() == []
    assert (home / ".kittify").is_dir(), "spec-kitty's own runtime state is still prepared"


def test_command_in_a_configured_project_does_not_first_install(home: Path, sources: None, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A committed config naming ``claude`` is not consent to write ``~/.claude``."""
    monkeypatch.chdir(_project(tmp_path / "proj", ["claude", "codex"]))

    _run(["agent", "tasks", "status", "--json"], monkeypatch)

    assert _written_agent_roots() == []


def test_startup_refreshes_only_installed_configured_agents(home: Path, sources: None, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The ``pipx upgrade`` promise of ADR 2026-04-07-1 holds for what was installed."""
    agent_skills.ensure_global_agent_skills()  # an earlier every-agent install
    agent_commands.ensure_global_agent_commands(agent_keys=["claude"])
    claude_skill = get_primary_global_skill_root("claude") / _SKILL / "SKILL.md"  # type: ignore[operator]
    qwen_skill = get_primary_global_skill_root("qwen") / _SKILL / "SKILL.md"  # type: ignore[operator]
    command = agent_commands.get_global_command_dir("claude") / "spec-kitty.specify.md"
    claude_skill.unlink()
    qwen_skill.unlink()
    command.unlink()
    monkeypatch.chdir(_project(tmp_path / "proj", ["claude", "gemini"]))

    _run(["agent", "tasks", "status", "--json"], monkeypatch)

    assert claude_skill.is_file(), "an installed, configured agent's skills are refreshed"
    assert command.is_file(), "an installed, configured agent's commands are refreshed"
    assert not qwen_skill.exists(), "an agent the project does not configure is left alone"
    assert not agent_commands.get_global_command_dir("gemini").exists(), "a configured but never-installed agent is not first-installed"


def test_users_of_the_automatic_install_see_a_one_time_notice(
    home: Path, sources: None, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """The notice reaches the user on stderr, and --json (silenced) must not consume it."""
    legacy_stamp = home / ".kittify" / "cache" / "agent-skills.lock"
    legacy_stamp.parent.mkdir(parents=True)
    legacy_stamp.write_text("4.0.0rc8", encoding="utf-8")
    outside = tmp_path / "outside"
    outside.mkdir()
    monkeypatch.chdir(outside)

    _run(["agent", "tasks", "status", "--json"], monkeypatch)
    json_run = capsys.readouterr()
    assert _NOTICE not in json_run.err
    assert legacy_stamp.is_file(), "a --json run cannot show the notice, so it must keep the stamp"

    monkeypatch.setattr(specify_cli, "_APP", None)
    _run(["agent", "tasks", "status"], monkeypatch)
    first = capsys.readouterr().err
    assert first.count(_NOTICE) == 1
    assert "spec-kitty agent config sync --create-missing" in first
    assert not legacy_stamp.exists()

    monkeypatch.setattr(specify_cli, "_APP", None)
    _run(["agent", "tasks", "status"], monkeypatch)
    assert _NOTICE not in capsys.readouterr().err


def test_fresh_home_sees_no_notice(home: Path, sources: None, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    monkeypatch.chdir(outside)
    caplog.set_level(logging.WARNING)

    _run(["agent", "tasks", "status", "--json"], monkeypatch)

    assert [r for r in caplog.records if _NOTICE in r.getMessage()] == []


def test_sync_create_missing_installs_exactly_the_configured_agents(home: Path, sources: None, tmp_path: Path) -> None:
    """The explicit step: commands and skills for the configured agents, nothing else."""
    from unittest.mock import patch

    from typer.testing import CliRunner

    from specify_cli.cli.commands.agent.config import app

    project = _project(tmp_path / "proj", ["claude", "gemini"])
    with patch("specify_cli.cli.commands.agent.config.find_repo_root", return_value=project):
        result = CliRunner().invoke(app, ["sync", "--create-missing", "--keep-orphaned"])

    assert result.exit_code == 0, result.output
    expected = {
        agent_commands.get_global_command_dir("claude"),
        agent_commands.get_global_command_dir("gemini"),
        get_primary_global_skill_root("claude"),
        get_primary_global_skill_root("gemini"),
    }
    assert set(_written_agent_roots()) == {root for root in expected if root is not None}
    assert (get_primary_global_skill_root("claude") / _SKILL / "SKILL.md").is_file()  # type: ignore[operator]
    assert sorted(agent_commands.get_global_command_dir("claude").glob("spec-kitty.*.md"))


def test_sync_create_missing_reports_a_global_write_failure(home: Path, sources: None, tmp_path: Path) -> None:
    from unittest.mock import patch

    from typer.testing import CliRunner

    from specify_cli.cli.commands.agent.config import app

    project = _project(tmp_path / "proj", ["claude"])
    with (
        patch("specify_cli.cli.commands.agent.config.find_repo_root", return_value=project),
        patch("specify_cli.runtime.agent_skills.ensure_global_agent_skills", side_effect=RuntimeError("boom")),
    ):
        result = CliRunner().invoke(app, ["sync", "--create-missing", "--keep-orphaned"])

    assert result.exit_code == 1, result.output
    assert "Could not write global skills for claude" in result.output


def test_init_installs_exactly_the_selected_agents(home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """``init`` is an explicit install: the selected agent's commands and skills, no other agent's."""
    import io

    from rich.console import Console
    from typer import Typer
    from typer.testing import CliRunner

    from specify_cli.cli.commands import init as init_module
    from specify_cli.template.manager import TemplateCopyResult

    def _fake_copy(project_path: Path) -> TemplateCopyResult:
        kittify = project_path / ".kittify"
        kittify.mkdir(parents=True, exist_ok=True)
        return TemplateCopyResult(kittify / "templates" / "command-templates", templates_created=True)

    app = Typer()
    init_module.register_init_command(
        app,
        console=Console(file=io.StringIO(), force_terminal=False),
        show_banner=lambda: None,
        activate_mission=lambda proj, mtype, mdisplay, _con: mdisplay,
        ensure_executable_scripts=lambda path, tracker=None: None,
    )
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(init_module, "get_local_repo_root", lambda override_path=None: None)
    monkeypatch.setattr(init_module, "copy_specify_base_from_package", _fake_copy)

    result = CliRunner().invoke(app, ["init", "proj", "--ai", "claude", "--non-interactive"])

    assert result.exit_code == 0, result.output
    claude_commands = agent_commands.get_global_command_dir("claude")
    assert sorted(claude_commands.glob("spec-kitty.*.md")), "init writes the selected agent's global commands"
    assert set(_written_agent_roots()) == {claude_commands, get_primary_global_skill_root("claude")}
