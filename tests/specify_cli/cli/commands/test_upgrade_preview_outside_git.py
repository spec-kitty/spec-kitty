"""``upgrade --dry-run --verbose`` outside a git repository must not crash (#6539).

The verbose preview calls ``detect()`` / ``can_apply()`` directly. A migration that
resolves the canonical repo root raises ``NotInsideRepositoryError`` there, so the
preview reports a migration that declares ``requires_git_repository`` as not
applicable instead, without calling ``detect()``.
"""

from __future__ import annotations

import contextlib
import re
from pathlib import Path
from unittest.mock import patch

import pytest
import typer
from typer.testing import CliRunner

from charter.resolution import GitCommonDirUnavailableError
from specify_cli.cli.commands.upgrade import _show_migration_plan_and_confirm, upgrade
from specify_cli.upgrade.migrations.base import BaseMigration, MigrationResult

pytestmark = [pytest.mark.unit, pytest.mark.fast]

_ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")
_test_app = typer.Typer(add_completion=False)
_test_app.command()(upgrade)
_runner = CliRunner()


def _legacy_project(root: Path) -> Path:
    kittify = root / ".kittify"
    kittify.mkdir(parents=True)
    (kittify / "metadata.yaml").write_text("spec_kitty:\n  version: 3.2.7\n  schema_version: 3\n", encoding="utf-8")
    return root


def test_dry_run_verbose_outside_git_reports_repository_bound_migration_as_skipped(tmp_path: Path) -> None:
    project = _legacy_project(tmp_path)

    with contextlib.chdir(project):
        result = _runner.invoke(_test_app, ["--project", "--dry-run", "--verbose"], catch_exceptions=False)

    output = _ANSI_RE.sub("", result.output)
    assert result.exit_code == 0, output
    # The kept migration that resolves the canonical repo root (4.0.0rc8, pending for a 3.2.7 project).
    assert "4.0.0rc8_backfill_merged_at: skipped" in output
    assert "not inside a git repository" in output


class _Unflagged(BaseMigration):
    """A migration that does not declare ``requires_git_repository``."""

    migration_id = "stub_unflagged_preview"
    description = "stub"
    target_version = "3.1.0"

    def detect(self, project_path: Path) -> bool:
        return True

    def can_apply(self, project_path: Path) -> tuple[bool, str]:
        return True, ""

    def apply(self, project_path: Path, dry_run: bool = False) -> MigrationResult:
        return MigrationResult(success=True)


def _preview(migrations: list[BaseMigration], project: Path) -> None:
    _show_migration_plan_and_confirm(
        migrations,
        project_path=project,
        json_output=False,
        dry_run=True,
        verbose=True,
        confirm=True,
        target_version="4.0.0",
    )


def test_verbose_preview_never_probes_the_repository_for_unflagged_migrations(tmp_path: Path) -> None:
    probe_calls: list[Path] = []

    def _resolver(path: Path) -> Path:
        probe_calls.append(path)
        raise GitCommonDirUnavailableError(path, "git binary missing")

    with patch("specify_cli.upgrade.runner.resolve_canonical_repo_root", _resolver):
        _preview([_Unflagged()], _legacy_project(tmp_path))

    assert probe_calls == []


class _Flagged(_Unflagged):
    migration_id = "stub_flagged_preview"
    requires_git_repository = True

    def detect(self, project_path: Path) -> bool:
        raise AssertionError("detect() must not run when the repository cannot be determined")


def test_verbose_preview_reports_an_undeterminable_repository_as_would_fail(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    def _resolver(path: Path) -> Path:
        raise GitCommonDirUnavailableError(path, "git binary missing")

    with patch("specify_cli.upgrade.runner.resolve_canonical_repo_root", _resolver):
        _preview([_Flagged()], _legacy_project(tmp_path))

    output = _ANSI_RE.sub("", capsys.readouterr().out)
    assert "stub_flagged_preview: would fail" in output
    assert "stub_flagged_preview: skipped" not in output
    assert "cannot determine repository" in output
