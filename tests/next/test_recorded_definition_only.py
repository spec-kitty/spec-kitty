"""A running Mission reads only the definition recorded in it at create (FR-003, T010).

Drives the real ``spec-kitty next`` in an isolated HOME. The project supplies a
definition whose ``specify`` prompt carries a sentinel; after ``agent mission
create`` records it, the supplied copy is first edited, then deleted. Both times
the issued prompt still carries the recorded sentinel and never the edit.

This is a regression guard for FR-003, not proof that no other source exists: it
also holds on the base revision since #8316. The non-vacuous evidence that no
incumbent resolution path survives is WP05's capability census. The positive
control is the first issue: the sentinel reaches the agent through ``next`` at all.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

pytestmark = [pytest.mark.integration, pytest.mark.git_repo, pytest.mark.slow, pytest.mark.timeout(600)]

_CLI = [sys.executable, "-m", "specify_cli"]
_FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "mission_definitions" / "checks"
_SENTINEL = "RECORDED-SENTINEL-7d1f"
_EDIT = "EDITED-AFTER-CREATE-7d1f"


def _env(base: Path) -> dict[str, str]:
    env = dict(os.environ)
    for key in ("home", "xc", "xcache", "xd"):
        (base / key).mkdir(parents=True, exist_ok=True)
    env.update(
        HOME=str(base / "home"),
        XDG_CONFIG_HOME=str(base / "xc"),
        XDG_CACHE_HOME=str(base / "xcache"),
        XDG_DATA_HOME=str(base / "xd"),
        SPEC_KITTY_NO_UPGRADE_CHECK="1",
        SPEC_KITTY_NON_INTERACTIVE="1",
        COLUMNS="500",
        NO_COLOR="1",
    )
    return env


def _git(repo: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, text=True)


def _sk(repo: Path, env: dict[str, str], *args: str) -> str:
    proc = subprocess.run([*_CLI, *args], cwd=repo, env=env, capture_output=True, text=True, check=False)
    assert proc.returncode == 0, f"spec-kitty {' '.join(args)}\nrc={proc.returncode}\nstdout:\n{proc.stdout}\nstderr:\n{proc.stderr}"
    return proc.stdout


def _json(text: str) -> dict[str, Any]:
    loaded: dict[str, Any] = json.JSONDecoder().raw_decode(text[text.index("{") :])[0]
    return loaded


def _specify_prompt(repo: Path, env: dict[str, str], slug: str) -> str:
    """The prompt ``next`` issues for the Mission's first step, from a fresh run each time."""
    shutil.rmtree(repo / ".kittify" / "runtime", ignore_errors=True)  # a fresh run re-reads its template
    decision = _json(_sk(repo, env, "next", "--agent", "claude", "--mission", slug, "--json", "--result", "success"))
    assert decision["step_id"] == "specify", decision
    return Path(decision["prompt_file"]).read_text(encoding="utf-8")


def test_the_running_mission_keeps_its_recorded_definition(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    env = _env(tmp_path)
    for args in (
        ("init", "-q", "-b", "trunk"),
        ("config", "user.name", "QA"),
        ("config", "user.email", "qa@example.invalid"),
        ("config", "commit.gpgsign", "false"),
        ("commit", "-q", "--allow-empty", "-m", "root"),
    ):
        _git(repo, *args)
    supplied = repo / ".kittify" / "mission-types" / "checks"
    shutil.copytree(_FIXTURE, supplied)
    prompt_file = supplied / "steps" / "specify.prompt.md"
    prompt_file.write_text(f"# specify\n\n{_SENTINEL}\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "supply")

    created = _json(_sk(repo, env, "agent", "mission", "create", "recorded", "--mission-type", "checks", "--json"))
    slug = created["mission_slug"]
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "create")

    # Positive control: the recorded sentinel reaches the agent.
    assert _SENTINEL in _specify_prompt(repo, env, slug)

    prompt_file.write_text(f"# specify\n\n{_EDIT}\n", encoding="utf-8")
    edited = _specify_prompt(repo, env, slug)
    assert _SENTINEL in edited
    assert _EDIT not in edited

    shutil.rmtree(supplied)
    deleted = _specify_prompt(repo, env, slug)
    assert _SENTINEL in deleted
    assert _EDIT not in deleted
