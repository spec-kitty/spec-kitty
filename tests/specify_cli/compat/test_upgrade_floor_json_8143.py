"""A below-floor project's ``upgrade --dry-run --json`` reads as refused (#8143).

A project below the 3.2.7 upgrade floor is refused by the real ``upgrade``
(``UPGRADE_FLOOR_REFUSED``, exit 1). Its machine preview must say so in
structured fields a consumer can branch on without parsing ``rendered_human``:

* ``decision`` is the dedicated ``BLOCK_UPGRADE_FLOOR``;
* ``case`` is ``project_below_upgrade_floor`` (not ``none``);
* ``project.state`` is ``below_floor`` (not ``compatible``);
* ``refusal_code`` carries ``UPGRADE_FLOOR_REFUSED``;
* ``exit_code`` is the real run's exit code, 1;
* ``pending_migrations`` is empty: the real run applies nothing.

The payload validates against the live contract, ``src/specify_cli/compat/compat-planner.json``
(schema_version 2). The process
exit of ``--dry-run --json`` stays 0, the contract's preview convention; the
refusal is carried by the fields above.
"""

from __future__ import annotations

import contextlib
import json
import subprocess
from pathlib import Path

import jsonschema
import pytest
import typer
from typer.testing import CliRunner

from specify_cli.cli.commands.upgrade import upgrade
from specify_cli.migration.schema_version import MAX_SUPPORTED_SCHEMA
from specify_cli.upgrade.runner import UPGRADE_FLOOR_REFUSED, UPGRADE_FLOOR_VERSION

pytestmark = [pytest.mark.unit, pytest.mark.fast]

_CONTRACT_PATH = Path(__file__).parents[3] / "src" / "specify_cli" / "compat" / "compat-planner.json"

_app = typer.Typer(add_completion=False)
_app.command()(upgrade)
_runner = CliRunner()


def _project(root: Path, *, version: str | None) -> Path:
    """A minimal project; ``version=None`` writes no ``metadata.yaml`` (version unknown)."""
    kittify = root / ".kittify"
    kittify.mkdir(parents=True)
    (kittify / "config.yaml").write_text("vcs:\n  type: git\n", encoding="utf-8")
    if version is not None:
        (kittify / "metadata.yaml").write_text(
            f'spec_kitty:\n  version: "{version}"\n  schema_version: {MAX_SUPPORTED_SCHEMA}\n',
            encoding="utf-8",
        )
    subprocess.run(["git", "init", "-q", "-b", "main"], cwd=root, check=True)
    return root


def _invoke(project: Path, args: list[str], monkeypatch: pytest.MonkeyPatch) -> tuple[int, str]:
    monkeypatch.setenv("CI", "1")
    with contextlib.chdir(project):
        result = _runner.invoke(_app, args, catch_exceptions=False)
    return result.exit_code, result.output


def _preview(project: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[int, dict[str, object]]:
    code, output = _invoke(project, ["--dry-run", "--json", "--no-nag"], monkeypatch)
    payload = json.loads(output)
    jsonschema.validate(payload, json.loads(_CONTRACT_PATH.read_text(encoding="utf-8")))
    return code, payload


@pytest.mark.parametrize("version", ["3.2.6", None], ids=["below-floor", "version-unknown"])
def test_a_floor_refusal_preview_reads_as_refused_in_structured_fields(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, version: str | None) -> None:
    project = _project(tmp_path / "p", version=version)

    process_exit, payload = _preview(project, monkeypatch)

    assert payload["decision"] == "BLOCK_UPGRADE_FLOOR"
    assert payload["case"] == "project_below_upgrade_floor"
    assert payload["refusal_code"] == UPGRADE_FLOOR_REFUSED
    assert payload["exit_code"] == 1
    assert payload["project"]["state"] == "below_floor"  # type: ignore[index]
    assert payload["pending_migrations"] == []
    assert str(payload["rendered_human"]).startswith(UPGRADE_FLOOR_REFUSED)
    assert process_exit == 0, "--dry-run --json keeps the preview process-exit convention"


def test_the_real_refusal_is_unchanged_and_the_preview_reports_its_exit_code(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    project = _project(tmp_path / "p", version="3.2.6")
    metadata_before = (project / ".kittify" / "metadata.yaml").read_bytes()

    _, payload = _preview(project, monkeypatch)
    real_exit, real_output = _invoke(project, ["--json", "--no-nag", "--no-worktrees", "--yes"], monkeypatch)

    assert real_exit == 1
    report = json.loads(real_output)
    assert report["success"] is False
    assert any(error.startswith(UPGRADE_FLOOR_REFUSED) for error in report["errors"])
    assert not report.get("migrations"), "a refused run applies no migration"
    assert (project / ".kittify" / "metadata.yaml").read_bytes() == metadata_before
    assert not (project / ".kittify" / "migration-ledger.jsonl").exists()
    assert payload["exit_code"] == real_exit


def _consumer_may_proceed(stdout: str) -> bool:
    """What an automated consumer of the contract decides from the preview alone.

    It reads only the structured fields of ``compat-planner.json`` (never
    ``rendered_human``) and proceeds only on an explicit permit.
    """
    payload = json.loads(stdout)
    if payload["schema_version"] != 2:
        raise AssertionError(f"consumer written for schema_version 2, got {payload['schema_version']!r}")
    return payload["decision"] in {"ALLOW", "ALLOW_WITH_NAG"} and payload["refusal_code"] is None and payload["exit_code"] == 0


@pytest.mark.parametrize(
    ("version", "may_proceed"),
    [("3.2.6", False), (None, False), (UPGRADE_FLOOR_VERSION, True)],
    ids=["below-floor-refused", "version-unknown-refused", "at-floor-permitted"],
)
def test_an_automated_consumer_reads_the_preview_as_the_real_run_will_act(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, version: str | None, may_proceed: bool
) -> None:
    project = _project(tmp_path / "p", version=version)

    _, stdout = _invoke(project, ["--dry-run", "--json", "--no-nag"], monkeypatch)

    assert _consumer_may_proceed(stdout) is may_proceed


def test_a_project_at_the_floor_carries_no_refusal(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    project = _project(tmp_path / "p", version=UPGRADE_FLOOR_VERSION)

    process_exit, payload = _preview(project, monkeypatch)

    assert payload["refusal_code"] is None
    assert payload["decision"] != "BLOCK_UPGRADE_FLOOR"
    assert payload["project"]["state"] != "below_floor"  # type: ignore[index]
    assert payload["pending_migrations"], "a project at the floor still previews the migrations a real run applies"
    assert process_exit == 0
