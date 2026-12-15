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
exit of ``--dry-run --json`` is the real run's too, 1: a preview of a refused
upgrade does not exit successfully (#8152).

``upgrade --plan-json`` refuses the same project with exit 1, and its embedded
version-1 ``compatibility`` envelope does not permit what the plan refuses.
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
from specify_cli.upgrade.floor import PROJECT_TOO_NEW, UPGRADE_FLOOR_REFUSED, UPGRADE_FLOOR_VERSION, upgrade_eligibility_refusal

pytestmark = [pytest.mark.unit, pytest.mark.fast]

_CONTRACT_PATH = Path(__file__).parents[3] / "src" / "specify_cli" / "compat" / "compat-planner.json"

#: The archived version-1 contract, the ``compatibility`` envelope of the frozen ``--plan-json`` contract.
_V1_CONTRACT_PATH = Path(__file__).parents[3] / "kitty-specs" / "cli-upgrade-nag-lazy-project-migrations-01KQ6YDN" / "contracts" / "compat-planner.json"

_app = typer.Typer(add_completion=False)
_app.command()(upgrade)
_runner = CliRunner()


#: Sentinel for ``_project(schema=...)``: write no ``schema_version`` line at all.
_NO_SCHEMA = object()

#: Sentinel for ``_project(version=...)``: a ``metadata.yaml`` that does not parse.
_UNPARSEABLE = "unparseable"


def _project(root: Path, *, version: str | None, schema: object = MAX_SUPPORTED_SCHEMA) -> Path:
    """A minimal project; ``version=None`` writes no ``metadata.yaml`` (version unknown).

    *schema* is the recorded ``schema_version``: an older one makes the planner see a
    stale project, ``_NO_SCHEMA`` a legacy one, an out-of-range one a corrupt one.
    """
    kittify = root / ".kittify"
    kittify.mkdir(parents=True)
    (kittify / "config.yaml").write_text("vcs:\n  type: git\n", encoding="utf-8")
    if version == _UNPARSEABLE:
        (kittify / "metadata.yaml").write_text("spec_kitty: [unclosed\n", encoding="utf-8")
    elif version is not None:
        schema_line = "" if schema is _NO_SCHEMA else f"  schema_version: {schema}\n"
        (kittify / "metadata.yaml").write_text(f'spec_kitty:\n  version: "{version}"\n{schema_line}', encoding="utf-8")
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


#: Below-floor shapes. The real run refuses every one with ``UPGRADE_FLOOR_REFUSED``
#: (exit 1) before it looks at the schema, so the planner's own schema block (stale,
#: legacy or corrupt metadata) must not mask the refusal in the preview.
_BELOW_FLOOR = [
    pytest.param("3.2.6", MAX_SUPPORTED_SCHEMA, id="below-floor"),
    pytest.param(None, MAX_SUPPORTED_SCHEMA, id="version-unknown"),
    pytest.param(_UNPARSEABLE, MAX_SUPPORTED_SCHEMA, id="metadata-unparseable"),
    pytest.param("2.1.0", 1, id="below-floor-old-schema"),
    pytest.param("2.1.0", _NO_SCHEMA, id="below-floor-no-schema"),
    pytest.param("2.1.0", -5, id="below-floor-corrupt-schema"),
]


@pytest.mark.parametrize(("version", "schema"), _BELOW_FLOOR)
def test_a_floor_refusal_preview_reads_as_refused_in_structured_fields(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, version: str | None, schema: object
) -> None:
    project = _project(tmp_path / "p", version=version, schema=schema)

    process_exit, payload = _preview(project, monkeypatch)

    assert payload["decision"] == "BLOCK_UPGRADE_FLOOR"
    assert payload["case"] == "project_below_upgrade_floor"
    assert payload["refusal_code"] == UPGRADE_FLOOR_REFUSED
    assert payload["exit_code"] == 1
    assert payload["project"]["state"] == "below_floor"  # type: ignore[index]
    assert payload["pending_migrations"] == []
    assert str(payload["rendered_human"]).startswith(UPGRADE_FLOOR_REFUSED)
    assert process_exit == 1, "a preview of a refused upgrade exits as the real run does"


@pytest.mark.parametrize(("version", "schema"), _BELOW_FLOOR)
def test_the_real_refusal_is_unchanged_and_the_preview_reports_its_exit_code(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, version: str | None, schema: object
) -> None:
    project = _project(tmp_path / "p", version=version, schema=schema)
    metadata_path = project / ".kittify" / "metadata.yaml"
    metadata_before = metadata_path.read_bytes() if metadata_path.exists() else None

    preview_exit, payload = _preview(project, monkeypatch)
    real_exit, real_output = _invoke(project, ["--json", "--no-nag", "--no-worktrees", "--yes"], monkeypatch)

    assert real_exit == 1
    assert preview_exit == real_exit
    report = json.loads(real_output)
    assert report["success"] is False
    assert any(error.startswith(UPGRADE_FLOOR_REFUSED) for error in report["errors"])
    assert not report.get("migrations"), "a refused run applies no migration"
    assert (metadata_path.read_bytes() if metadata_path.exists() else None) == metadata_before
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
    ("version", "schema", "may_proceed"),
    [
        ("3.2.6", MAX_SUPPORTED_SCHEMA, False),
        (None, MAX_SUPPORTED_SCHEMA, False),
        ("2.1.0", 1, False),
        (UPGRADE_FLOOR_VERSION, MAX_SUPPORTED_SCHEMA, True),
    ],
    ids=["below-floor-refused", "version-unknown-refused", "old-schema-below-floor-refused", "at-floor-permitted"],
)
def test_an_automated_consumer_reads_the_preview_as_the_real_run_will_act(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, version: str | None, schema: object, may_proceed: bool
) -> None:
    project = _project(tmp_path / "p", version=version, schema=schema)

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


def _full_plan(project: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[int, dict[str, object]]:
    code, output = _invoke(project, ["--plan-json", "--no-nag"], monkeypatch)
    plan = json.loads(output)
    jsonschema.validate(plan["compatibility"], json.loads(_V1_CONTRACT_PATH.read_text(encoding="utf-8")))
    return code, plan


def _envelope_permits(plan: dict[str, object]) -> bool:
    """Whether the plan's ``compatibility`` envelope reads as a permit in either field a consumer may branch on."""
    envelope = plan["compatibility"]
    assert isinstance(envelope, dict)
    return envelope["decision"] in {"ALLOW", "ALLOW_WITH_NAG"} or envelope["exit_code"] == 0


@pytest.mark.parametrize(("version", "schema"), _BELOW_FLOOR)
def test_the_full_plan_refuses_a_below_floor_project_as_the_real_run_does(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, version: str | None, schema: object
) -> None:
    """``--plan-json`` follows the real run's order: the floor refusal comes before the schema state."""
    project = _project(tmp_path / "p", version=version, schema=schema)

    plan_exit, plan = _full_plan(project, monkeypatch)
    real_exit, _ = _invoke(project, ["--json", "--no-nag", "--no-worktrees", "--yes"], monkeypatch)

    assert real_exit == 1
    assert (plan_exit, plan["process_exit_code"], plan["decision"]) == (real_exit, real_exit, "blocked")
    codes = [item["code"] for item in plan["diagnostics"]]  # type: ignore[union-attr]
    assert "upgrade_floor_refused" in codes
    assert "project_corrupt" not in codes and "invalid_target" not in codes
    assert plan["migrations"] == [] and plan["effects"] == [], "a refused run changes nothing"


@pytest.mark.parametrize(("version", "schema"), _BELOW_FLOOR)
def test_the_full_plan_compatibility_envelope_does_not_permit_a_floor_refused_upgrade(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, version: str | None, schema: object
) -> None:
    """The embedded verdict and the plan around it are one decision (#8152)."""
    project = _project(tmp_path / "p", version=version, schema=schema)

    _, plan = _full_plan(project, monkeypatch)

    envelope = plan["compatibility"]
    assert envelope["decision"] == "BLOCK_INCOMPATIBLE_FLAGS", "version 1 has no floor decision"  # type: ignore[index]
    assert envelope["exit_code"] == plan["process_exit_code"] == 1  # type: ignore[index]
    assert str(envelope["rendered_human"]).startswith(UPGRADE_FLOOR_REFUSED)  # type: ignore[index]
    assert envelope["pending_migrations"] == []  # type: ignore[index]


def test_both_previews_refuse_a_too_new_project_before_the_floor(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    project = _project(tmp_path / "p", version="3.2.6", schema=MAX_SUPPORTED_SCHEMA + 1)

    plan_exit, _ = _full_plan(project, monkeypatch)
    preview_exit, preview = _preview(project, monkeypatch)
    real_exit, _ = _invoke(project, ["--json", "--no-nag", "--no-worktrees", "--yes"], monkeypatch)

    assert plan_exit == preview_exit == preview["exit_code"] == real_exit == 5
    assert preview["decision"] == "BLOCK_CLI_UPGRADE"
    assert preview["refusal_code"] is None


def test_the_eligibility_verdict_refuses_too_new_before_the_floor(tmp_path: Path) -> None:
    """The one verdict every surface consumes: too new, then the floor, then nothing."""
    too_new = _project(tmp_path / "too-new", version="3.2.6", schema=MAX_SUPPORTED_SCHEMA + 1)
    below = _project(tmp_path / "below", version="3.2.6")
    at_floor = _project(tmp_path / "at", version=UPGRADE_FLOOR_VERSION)

    assert _verdict_code(too_new, "3.2.6") == PROJECT_TOO_NEW
    assert _verdict_code(below, "3.2.6") == UPGRADE_FLOOR_REFUSED
    assert upgrade_eligibility_refusal(at_floor, UPGRADE_FLOOR_VERSION, "99.0.0") is None


def _verdict_code(project: Path, version: str) -> str | None:
    refusal = upgrade_eligibility_refusal(project, version, "99.0.0")
    assert refusal is not None
    assert refusal.message.startswith(f"{refusal.code}: ")
    return refusal.code


def test_the_full_plan_names_an_unparseable_project_version_as_such(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The exit stays 2 (the ``--plan-json`` contract); only the label names the real cause."""
    project = _project(tmp_path / "p", version="not.a.version!")

    plan_exit, plan = _full_plan(project, monkeypatch)

    assert plan_exit == 2
    codes = [item["code"] for item in plan["diagnostics"]]  # type: ignore[union-attr]
    assert "invalid_project_version" in codes and "invalid_target" not in codes
    assert not _envelope_permits(plan)


def test_the_full_plan_does_not_floor_refuse_a_project_at_the_floor(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    project = _project(tmp_path / "p", version=UPGRADE_FLOOR_VERSION)

    _, plan = _full_plan(project, monkeypatch)

    assert "upgrade_floor_refused" not in [item["code"] for item in plan["diagnostics"]]  # type: ignore[union-attr]
    assert plan["target"]["valid"] is True  # type: ignore[index]
    envelope = plan["compatibility"]
    assert envelope["decision"] in {"ALLOW", "ALLOW_WITH_NAG"} and envelope["exit_code"] == 0  # type: ignore[index]


@pytest.mark.parametrize("target", ["3.2.8", "not-a-version"], ids=["downgrade", "invalid-target"])
def test_the_full_plan_compatibility_envelope_does_not_permit_a_refused_target(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, target: str) -> None:
    project = _project(tmp_path / "p", version="3.9.0")

    code, output = _invoke(project, ["--plan-json", "--no-nag", f"--target={target}"], monkeypatch)
    plan = json.loads(output)

    assert (code, plan["decision"]) == (2, "blocked")
    assert not _envelope_permits(plan)


@pytest.mark.parametrize(
    ("schema", "state"),
    [(MAX_SUPPORTED_SCHEMA, "compatible"), (0, "stale"), (_NO_SCHEMA, "legacy")],
    ids=["compatible", "stale", "legacy"],
)
def test_the_version_1_envelope_reads_a_below_floor_project_by_its_schema_state(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, schema: object, state: str
) -> None:
    """Version 1 has no ``below_floor`` state: the envelope names the schema state it overrides."""
    project = _project(tmp_path / "p", version="3.2.6", schema=schema)

    _, plan = _full_plan(project, monkeypatch)

    assert plan["compatibility"]["project"]["state"] == state  # type: ignore[index]


def test_a_plan_blocked_before_eligibility_keeps_a_version_1_envelope(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A flag conflict blocks the plan first; the planner's own floor verdict still fits version 1."""
    project = _project(tmp_path / "p", version="3.2.6")

    code, output = _invoke(project, ["--plan-json", "--no-nag", "--all-worktrees", "--no-worktrees"], monkeypatch)
    plan = json.loads(output)

    assert code == 2
    jsonschema.validate(plan["compatibility"], json.loads(_V1_CONTRACT_PATH.read_text(encoding="utf-8")))
    assert not _envelope_permits(plan)


def test_the_full_plan_of_a_too_new_project_still_describes_its_target(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The too-new refusal decides the exit; the ``target`` block still tells the truth about the target."""
    project = _project(tmp_path / "p", version="3.9.0", schema=MAX_SUPPORTED_SCHEMA + 1)

    code, output = _invoke(project, ["--plan-json", "--no-nag", "--target=not-a-version"], monkeypatch)
    plan = json.loads(output)

    assert code == 5
    assert plan["target"]["valid"] is False
    assert "not-a-version" in plan["target"]["reason"]


def test_a_release_index_source_reads_in_each_preview_in_its_own_contract_vocabulary(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A cached release-index lookup keeps both previews inside their contracts.

    Since the move to GitHub Releases the upgrade check records its source as
    ``simple_index``. The live (version-2) preview reports it as itself; the frozen
    ``--plan-json`` envelope (version 1) knows only ``pypi`` and ``none`` and names
    the remote lookup ``pypi``. Seeding the cache makes this independent of the
    network and of which test touched the cache first.
    """
    from kernel.clock import now_utc

    from specify_cli.compat.cache import NagCache, NagCacheRecord
    from specify_cli.compat.planner import _cache_version_key, _get_installed_version
    from specify_cli.core.channel import prerelease_enabled

    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    NagCache.default().write(
        NagCacheRecord(
            cli_version_key=_cache_version_key(_get_installed_version(), prerelease=prerelease_enabled()),
            latest_version=_get_installed_version(),
            latest_source="simple_index",
            fetched_at=now_utc(),
            last_shown_at=None,
        )
    )
    project = _project(tmp_path / "p", version=UPGRADE_FLOOR_VERSION)

    _, preview = _preview(project, monkeypatch)
    _, plan = _full_plan(project, monkeypatch)

    assert preview["cli"]["latest_source"] == "simple_index"  # type: ignore[index]
    assert plan["compatibility"]["cli"]["latest_source"] == "pypi"  # type: ignore[index]
