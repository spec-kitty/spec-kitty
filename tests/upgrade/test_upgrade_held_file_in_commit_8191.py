"""#8191: a file a migration wrote and asked to be reviewed is not reported as held back.

``4.0.0rc8_narrow_agent_gitignore`` rewrites ``.gitignore`` and, when it has warnings,
also lists it in ``preserved_paths`` with ``manual_review_required``. The upgrade commit
carries the rewritten file, yet the run printed "Held for manual review (not committed):
.gitignore". This drives the real ``upgrade`` command and its real commit with a stub
migration of that shape (the shipped migration itself needs a 3.2.7-born project).
"""

from __future__ import annotations

import contextlib
import subprocess
from pathlib import Path
from typing import Any

import pytest
import typer
from typer.testing import CliRunner

from specify_cli.cli.commands import upgrade as upgrade_module
from specify_cli.cli.console import console
from specify_cli.upgrade.migrations.base import BaseMigration, MigrationResult
from tests.upgrade.test_upgrade_outcome_rendering import _init_project

pytestmark = [pytest.mark.integration, pytest.mark.git_repo]

_TARGET = "4.0.0a4"
_app = typer.Typer(add_completion=False)
_app.command()(upgrade_module.upgrade)


class _RewritesAndAsksForReview(BaseMigration):
    migration_id = "4.0.0a4_rewrite_gitignore_for_review"
    description = "stub"
    target_version = _TARGET

    def detect(self, project_path: Path) -> bool:
        return "# narrowed" not in (project_path / ".gitignore").read_text(encoding="utf-8")

    def can_apply(self, project_path: Path) -> tuple[bool, str]:  # noqa: ARG002
        return True, ""

    def apply(self, project_path: Path, dry_run: bool = False) -> MigrationResult:
        if not dry_run:
            with (project_path / ".gitignore").open("a", encoding="utf-8") as handle:
                handle.write("# narrowed\n")
        return MigrationResult(
            success=True,
            changes_made=["Wrote .gitignore"],
            warnings=["Git now shows files the old rules hid"],
            manual_review_required=True,
            preserved_paths=[str(project_path / ".gitignore")],
        )


def _invoke(project: Path, args: list[str]) -> Any:
    with contextlib.chdir(project):
        return CliRunner().invoke(_app, args, catch_exceptions=False)


def test_a_held_file_the_commit_carries_is_reported_as_committed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(upgrade_module, "show_banner", lambda: None)
    console.size = (200, 40)
    monkeypatch.setattr("specify_cli.upgrade.registry.MigrationRegistry.get_applicable", lambda *_a, **_kw: [_RewritesAndAsksForReview()])
    project = tmp_path / "project"
    _init_project(project)
    (project / ".gitignore").write_text(".claude/\n", encoding="utf-8")
    subprocess.run(["git", "add", ".gitignore"], cwd=project, check=True)
    subprocess.run(["git", "commit", "-qm", "seed gitignore"], cwd=project, check=True)

    result = _invoke(project, ["--target", _TARGET, "--yes", "--no-worktrees"])

    committed = subprocess.run(["git", "show", "--name-only", "--format=", "HEAD"], cwd=project, check=True, capture_output=True, text=True).stdout.split()
    assert ".gitignore" in committed, result.output
    assert "not committed" not in result.output, result.output
    assert "Changed by this upgrade and included in its commit; review them: .gitignore" in result.output
