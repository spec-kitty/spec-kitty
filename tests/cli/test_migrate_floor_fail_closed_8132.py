"""``migrate`` judges the current project when it cannot read its subcommand's arguments (#8132).

The group's floor check reads ``--dry-run`` and ``--project-root`` from the command line the
root group recorded. An in-process caller that invokes the ``migrate`` app itself records
none, so the arguments are unknown. The check must then fail closed, not skip.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from typer.testing import CliRunner

import specify_cli
from specify_cli.cli.commands import migrate_cmd

pytestmark = [pytest.mark.fast]

_GATE_TEXT = "this command cannot run"


@pytest.fixture()
def below_floor_project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    kittify = tmp_path / ".kittify"
    kittify.mkdir()
    (kittify / "metadata.yaml").write_text("spec_kitty:\n  version: 3.2.6\n  schema_version: 3\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("SPECIFY_REPO_ROOT", raising=False)
    monkeypatch.setattr(specify_cli, "__version__", "4.0.0", raising=False)  # a release the floor governs
    monkeypatch.setattr(sys, "argv", ["spec-kitty"])  # not the command line of an in-process invocation
    return tmp_path


def test_unreadable_arguments_are_judged_as_a_real_run_on_the_current_project(below_floor_project: Path) -> None:
    refused = CliRunner().invoke(migrate_cmd.app, ["backfill-identity", "--dry-run"])

    assert refused.exit_code == 1, refused.output
    assert _GATE_TEXT in refused.output
    assert not (below_floor_project / "kitty-specs").exists()


def test_a_subcommand_that_writes_no_project_state_still_runs(below_floor_project: Path) -> None:
    ran = CliRunner().invoke(migrate_cmd.app, ["ledger"])

    assert _GATE_TEXT not in ran.output
