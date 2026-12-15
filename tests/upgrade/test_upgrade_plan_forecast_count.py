"""#7993: the plan and the ``Apply N migration(s)?`` prompt count what the dry run forecasts.

The candidates are every declared migration the ledger has not settled. Most are usually
not needed on the tree in front of the run, and ``upgrade --dry-run`` says so, yet the
plan listed them all and the prompt asked to apply all of them. These tests drive the
real ``upgrade`` command and the real runner; only the candidate set is stubbed.
"""

from __future__ import annotations

import contextlib
from pathlib import Path
from typing import Any

import pytest
import typer
from typer.testing import CliRunner

from specify_cli.cli.commands import upgrade as upgrade_module
from specify_cli.cli.console import console
from specify_cli.upgrade.migrations.base import BaseMigration, MigrationResult
from tests.upgrade.test_upgrade_outcome_rendering import _PROJECT_VERSION, _init_project

pytestmark = [pytest.mark.integration, pytest.mark.git_repo]

_TARGET = "4.0.0a4"
_app = typer.Typer(add_completion=False)
_app.command()(upgrade_module.upgrade)


def _invoke(project: Path, args: list[str], input: str | None = None) -> Any:  # noqa: A002 -- CliRunner's own name
    with contextlib.chdir(project):
        return CliRunner().invoke(_app, args, input=input, catch_exceptions=False)


class _Fake(BaseMigration):
    """A candidate whose ``detect()`` answer is fixed: needed or not needed on this tree."""

    def __init__(self, migration_id: str, *, needed: bool) -> None:
        self.migration_id = migration_id
        self.description = "fake"
        self.target_version = _TARGET
        self._needed = needed

    def detect(self, project_path: Path) -> bool:  # noqa: ARG002
        return self._needed

    def can_apply(self, project_path: Path) -> tuple[bool, str]:  # noqa: ARG002
        return True, ""

    def apply(self, project_path: Path, dry_run: bool = False) -> MigrationResult:  # noqa: ARG002
        return MigrationResult(success=True, changes_made=[] if dry_run else ["applied"])


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(upgrade_module, "show_banner", lambda: None)
    console.size = (120, 40)
    candidates = [
        _Fake("4.0.0a2_needed", needed=True),
        _Fake("4.0.0a3_not_needed_one", needed=False),
        _Fake("4.0.0a4_not_needed_two", needed=False),
    ]
    monkeypatch.setattr("specify_cli.upgrade.registry.MigrationRegistry.get_applicable", lambda *_a, **_kw: list(candidates))
    root = tmp_path / "project"
    _init_project(root)
    return root


def test_the_prompt_counts_the_forecast_not_the_candidates(project: Path) -> None:
    result = _invoke(project, ["--target", _TARGET, "--no-worktrees"], input="n\n")

    assert "Apply 1 migration(s)? (2 of the 3 candidates are not needed on the current tree)" in result.output, result.output
    assert "Apply 3 migration(s)?" not in result.output
    assert "Upgrade cancelled." in result.output


def test_the_plan_marks_each_candidate_with_the_dry_run_verdict(project: Path) -> None:
    dry = _invoke(project, ["--target", _TARGET, "--no-worktrees", "--dry-run"])
    assert dry.exit_code == 0, dry.output

    assert "Migration Plan: 1 of 3 would apply" in dry.output, dry.output
    plan_rows = {line.split("│")[1].strip(): line for line in dry.output.splitlines() if line.startswith("│ 4.0.0a")}
    assert "would apply" in plan_rows["4.0.0a2_needed"]
    assert "not needed" in plan_rows["4.0.0a3_not_needed_one"]
    assert "not needed" in plan_rows["4.0.0a4_not_needed_two"]
    # The plan agrees with the dry run's own summary below it.
    assert "→ 4.0.0a2_needed" in dry.output
    assert "→ 4.0.0a3_not_needed_one" not in dry.output


def test_the_forecast_writes_nothing(project: Path) -> None:
    ledger = project / ".kittify" / "migration-ledger.jsonl"
    before = ledger.read_bytes() if ledger.exists() else None

    _invoke(project, ["--target", _TARGET, "--no-worktrees"], input="n\n")

    assert (ledger.read_bytes() if ledger.exists() else None) == before
    assert _PROJECT_VERSION in (project / ".kittify" / "metadata.yaml").read_text(encoding="utf-8")


def test_a_human_dry_run_runs_the_dry_run_once(project: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from specify_cli.upgrade.runner import MigrationRunner

    calls: list[bool] = []
    real_upgrade = MigrationRunner.upgrade

    def counting_upgrade(self: MigrationRunner, *args: Any, **kwargs: Any) -> Any:
        calls.append(bool(kwargs.get("dry_run")))
        return real_upgrade(self, *args, **kwargs)

    monkeypatch.setattr(MigrationRunner, "upgrade", counting_upgrade)
    dry = _invoke(project, ["--target", _TARGET, "--no-worktrees", "--dry-run"])

    assert dry.exit_code == 0, dry.output
    assert "Migration Plan: 1 of 3 would apply" in dry.output, dry.output
    assert calls == [True]


def test_the_plan_says_when_worktrees_are_not_counted(project: Path) -> None:
    (project / ".worktrees" / "some-lane").mkdir(parents=True)
    dry = _invoke(project, ["--target", _TARGET, "--dry-run"])

    assert "counts the repository root checkout only" in " ".join(dry.output.split()), dry.output
