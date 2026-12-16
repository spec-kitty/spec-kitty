"""An ungoverned project runs a Mission from a definition it supplies explicitly.

The project supplies ``.kittify/mission-types/checks/`` in the packs-contract
layout; ``checks`` is not a mission type Core ships or the project activated.
Drives the REAL CLI end to end in an isolated HOME and checks the guarantees the
executor owes such a Mission:

* the definition is recorded in the Mission at create, so later changes to the
  supplied copy do not alter the running Mission;
* ``next`` issues the definition's own steps, in its order, with its own prompt
  text;
* a step is held until the outputs its definition declares blocking exist;
* the work package lifecycle, acceptance and consolidation run unchanged, with no
  analysis report demanded of a definition that declares no ``analyze`` step.

A supplied definition the executor cannot run refuses create before anything is
written.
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

pytestmark = [pytest.mark.integration, pytest.mark.git_repo, pytest.mark.slow, pytest.mark.timeout(900)]

_CLI = [sys.executable, "-m", "specify_cli"]
_FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "mission_definitions" / "checks"


def _env(home: Path) -> dict[str, str]:
    env = dict(os.environ)
    env.update(
        HOME=str(home / "home"),
        XDG_CONFIG_HOME=str(home / "xc"),
        XDG_CACHE_HOME=str(home / "xcache"),
        XDG_DATA_HOME=str(home / "xd"),
        SPEC_KITTY_NO_UPGRADE_CHECK="1",
        SPEC_KITTY_NON_INTERACTIVE="1",
        SPEC_KITTY_WORKTREE_REMOVAL_DELAY="0",
        COLUMNS="500",
        NO_COLOR="1",
    )
    for key in ("home", "xc", "xcache", "xd"):
        (home / key).mkdir(parents=True, exist_ok=True)
    return env


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, text=True).stdout.strip()


def _commit_all(repo: Path, message: str) -> None:
    if _git(repo, "status", "--porcelain"):
        _git(repo, "add", "-A")
        _git(repo, "commit", "-qm", message)


class _Project:
    def __init__(self, tmp_path: Path) -> None:
        self.repo = tmp_path / "repo"
        self.repo.mkdir()
        self.env = _env(tmp_path)
        for args in (
            ("init", "-q", "-b", "trunk"),
            ("config", "user.name", "QA"),
            ("config", "user.email", "qa@example.invalid"),
            ("config", "commit.gpgsign", "false"),
            ("commit", "-q", "--allow-empty", "-m", "root"),
        ):
            _git(self.repo, *args)
        self.sk("init", "--ai", "claude", "--non-interactive", check=True)
        self.supplied = self.repo / ".kittify" / "mission-types" / "checks"
        shutil.copytree(_FIXTURE, self.supplied)
        _commit_all(self.repo, "init")
        _git(self.repo, "checkout", "-qb", "dev")

    def sk(self, *args: str, check: bool = False, cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
        proc = subprocess.run([*_CLI, *args], cwd=cwd or self.repo, env=self.env, capture_output=True, text=True, timeout=400)
        if check and proc.returncode != 0:
            raise AssertionError(f"spec-kitty {' '.join(args)}\nrc={proc.returncode}\nstdout:\n{proc.stdout}\nstderr:\n{proc.stderr}")
        return proc

    def create(self) -> subprocess.CompletedProcess[str]:
        return self.sk(
            "agent", "mission", "create", "demo", "--mission-type", "checks", "--topology", "single_branch",
            "--target-branch", "dev", "--friendly-name", "demo", "--purpose-tldr", "demo", "--purpose-context", "Fixture.", "--json",
        )  # fmt: skip


def _json(proc: subprocess.CompletedProcess[str]) -> dict[str, Any]:
    text = proc.stdout
    loaded: dict[str, Any] = json.JSONDecoder().raw_decode(text[text.index("{") :])[0]
    return loaded


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


_WP = (
    "---\nwork_package_id: WP01\ntitle: WP01\ndependencies: []\nrequirement_refs: [FR-001]\n"
    "authoritative_surface: src/demo/\nowned_files:\n  - src/demo/**\nsubtasks:\n  - T001\n---\n# WP01\n\n- [ ] T001 do\n"
)


def test_a_mission_runs_from_the_definition_the_project_supplies(tmp_path: Path) -> None:
    project = _Project(tmp_path)
    created = project.create()
    assert created.returncode == 0, created.stdout + created.stderr
    slug = _json(created)["mission_slug"]
    feature_dir = project.repo / "kitty-specs" / slug

    # Recorded at create, committed with the scaffold, and isolated from later edits.
    assert "kitty-specs/" + slug + "/mission-type/checks.mission-type.yaml" in _git(project.repo, "ls-files")
    assert (feature_dir / "spec.md").read_text(encoding="utf-8").startswith("# Specification")
    (project.supplied / "steps" / "plan.prompt.md").write_text("EDITED AFTER CREATE\n", encoding="utf-8")

    def next_step(*extra: str) -> dict[str, Any]:
        return _json(project.sk("next", "--agent", "claude", "--mission", slug, "--json", *extra))

    def prompt(decision: dict[str, Any]) -> str:
        return Path(decision["prompt_file"]).read_text(encoding="utf-8")

    next_step()  # query
    specify = next_step("--result", "success")
    assert specify["step_id"] == "specify"
    assert "CHECKS-PROMPT-specify" in prompt(specify)
    assert "CHECKS-GUIDELINES-specify" in prompt(specify)

    _write(feature_dir / "spec.md", "# Spec\n\n## Requirements\n\n- **FR-001**: things work.\n")
    _commit_all(project.repo, "spec")
    plan = next_step("--result", "success")
    assert plan["step_id"] == "plan"
    assert "CHECKS-PROMPT-plan" in prompt(plan)
    assert "EDITED AFTER CREATE" not in prompt(plan)

    # plan.md is declared blocking: the step is issued again until it exists.
    held = next_step("--result", "success")
    assert held["step_id"] == "plan"
    assert "plan.md" in " ".join(held["guard_failures"])

    _write(feature_dir / "plan.md", "# Plan\n")
    _commit_all(project.repo, "plan")
    tasks = next_step("--result", "success")
    assert tasks["step_id"] == "tasks"
    _write(feature_dir / "tasks.md", "# Tasks\n\n## Work Package WP01: WP01\n\n**Dependencies**: None\n\nRequirement refs: FR-001\n\n- [ ] T001 do\n\n")
    _write(feature_dir / "tasks" / "WP01-a.md", _WP)
    _commit_all(project.repo, "tasks")
    project.sk("agent", "mission", "finalize-tasks", "--mission", slug, "--json", check=True)
    _commit_all(project.repo, "finalize")

    implement = next_step("--result", "success")
    assert (implement["step_id"], implement["wp_id"]) == ("implement", "WP01")
    workspace = Path(implement.get("workspace_path") or project.repo)
    # No analyze step is declared, so no analysis report is demanded.
    project.sk("agent", "action", "implement", "WP01", "--mission", slug, "--agent", "claude", check=True)
    _write(workspace / "src" / "demo" / "a.py", "X = 1\n")
    _commit_all(workspace, "feat(WP01): implement")
    project.sk("agent", "tasks", "mark-status", "T001", "--wp", "WP01", "--status", "done", "--mission", slug, check=True, cwd=workspace)
    project.sk("agent", "tasks", "move-task", "WP01", "--to", "for_review", "--mission", slug, "--agent", "claude", check=True, cwd=workspace)

    review = next_step("--result", "success")
    assert (review["step_id"], review["wp_id"]) == ("review", "WP01")
    project.sk("agent", "action", "review", "WP01", "--mission", slug, "--agent", "reviewer-bot", check=True)
    project.sk("agent", "tasks", "move-task", "WP01", "--to", "approved", "--mission", slug, "--agent", "reviewer-bot", "--note", "LGTM", check=True)

    accept_step = next_step("--result", "success")
    assert accept_step["step_id"] == "accept"
    assert "CHECKS-PROMPT-accept" in prompt(accept_step)
    _write(feature_dir / "report.md", "# Report\n")
    _commit_all(project.repo, "report")
    assert next_step("--result", "success")["kind"] == "terminal"

    project.sk(
        "agent", "acceptance-verdict", "--mission", slug, "--criterion", "FR-001", "--result", "pass", "--actor", "operator", "--evidence", "qa",
        check=True,
    )  # fmt: skip
    _commit_all(project.repo, "residue")
    project.sk("accept", "--mission", slug, "--json", check=True)
    project.sk("consolidate", "--mission", slug, check=True)
    assert _git(project.repo, "show", "dev:src/demo/a.py") == "X = 1"


def test_a_supplied_definition_the_executor_cannot_run_refuses_create(tmp_path: Path) -> None:
    project = _Project(tmp_path)
    (project.supplied / "steps" / "plan.prompt.md").unlink()

    created = project.create()

    assert created.returncode != 0
    assert "plan.prompt.md" in created.stdout + created.stderr
    assert not list((project.repo / "kitty-specs").glob("demo-*"))
