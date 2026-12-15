"""#8152: the upgrade previews and the real run agree on invalid project metadata.

Operator ruling 2026-12-13 ("upgrade repairs, reported"): ``spec-kitty upgrade`` is the
repair route for a ``schema_version`` that is not a valid stamp. The real run migrates
and records the schema it supports, and says so. The previews report that upgrade, not a
corrupt-metadata refusal, and each of them (``--dry-run``, ``--dry-run --json`` and
``--plan-json``) names the stamp write. Establishing an absent stamp is reported apart
from replacing an invalid one. A ``metadata.yaml`` that is not valid YAML is refused with
exit 6 before any migration, and the previews report that refusal.

Before the fix, for ``schema_version: -5`` both JSON previews reported
``BLOCK_PROJECT_CORRUPT``/exit 6 while the real run migrated (exit 0) and overwrote the
value without a word. For unparseable YAML on a project with a migration ledger, both
previews reported the upgrade as ready, while the real run applied a migration and then
failed with a traceback.

Drives the real ``spec-kitty`` CLI by subprocess.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest
import yaml

from specify_cli.migration.schema_version import REQUIRED_SCHEMA_VERSION

pytestmark = [pytest.mark.e2e, pytest.mark.git_repo]


def _git(root: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=root, check=True, capture_output=True, text=True).stdout


def _project(root: Path, metadata_text: str | None, *, ledger: bool = False) -> Path:
    """A committed project; ``None`` leaves ``.kittify/metadata.yaml`` out."""
    root.mkdir()
    _git(root, "init", "-q", "--initial-branch=main")
    _git(root, "config", "user.email", "e2e@example.com")
    _git(root, "config", "user.name", "E2E Test")
    kittify = root / ".kittify"
    kittify.mkdir()
    if metadata_text is not None:
        (kittify / "metadata.yaml").write_text(metadata_text, encoding="utf-8")
    if ledger:
        # A project a 4.x release upgraded records its migrations here; with no readable
        # version, the ledger is what lets it past the 3.2.7 floor.
        record = {"id": "4.0.0rc8_backfill_migration_ledger", "applied_at": "2026-12-01T00:00:00+00:00", "result": "success", "cli_version": "4.0.0rc8"}
        (kittify / "migration-ledger.jsonl").write_text(json.dumps(record) + "\n", encoding="utf-8")
    _git(root, "add", ".")
    _git(root, "commit", "-qm", "project")
    return root


def _unwrapped(text: str) -> str:
    """Console output with its line wrapping undone, so a whole sentence can be matched."""
    return " ".join(text.split())


def _preview(run_cli, project: Path) -> dict[str, object]:
    result = run_cli(project, "upgrade", "--dry-run", "--json", "--no-nag")
    payload: dict[str, object] = json.loads(result.stdout)
    return payload


_REPLACED = "schema_version {old} in .kittify/metadata.yaml {verb} not a valid schema stamp; {outcome} {new}."
_MIGRATION_NEEDED = ("BLOCK_PROJECT_MIGRATION", 4)


@pytest.mark.parametrize(
    ("schema_line", "decision", "state", "diagnostic", "old"),
    [
        ("  schema_version: -5\n", _MIGRATION_NEEDED, "stale", ("SCHEMA_STAMP_REPLACED", "warning"), "-5"),
        ("  schema_version: abc\n", _MIGRATION_NEEDED, "stale", ("SCHEMA_STAMP_REPLACED", "warning"), "'abc'"),
        # YAML reads ``true`` as a boolean, which Python counts as the integer 1; it is not a stamp.
        ("  schema_version: true\n", _MIGRATION_NEEDED, "stale", ("SCHEMA_STAMP_REPLACED", "warning"), "True"),
        # Read as the number 3 by every other command, so the project is compatible; the
        # upgrade still rewrites the value as an integer, and says so.
        ("  schema_version: '3'\n", ("ALLOW", 0), "compatible", ("SCHEMA_STAMP_REPLACED", "warning"), "'3'"),
        ("", _MIGRATION_NEEDED, "legacy", ("SCHEMA_STAMP_ESTABLISHED", "info"), None),
    ],
    ids=["negative-replaced", "non-integer-replaced", "boolean-replaced", "numeric-string-replaced", "absent-established"],
)
def test_the_stamp_write_is_reported_by_the_real_run_and_described_by_every_preview(
    tmp_path: Path, run_cli, schema_line: str, decision: tuple[str, int], state: str, diagnostic: tuple[str, str], old: str | None
) -> None:
    """Replacing an invalid stamp and establishing an absent one are reported, and told apart, on all four surfaces."""
    new = REQUIRED_SCHEMA_VERSION
    if old is None:
        preview_line = f"No schema_version is recorded in .kittify/metadata.yaml; the upgrade would record {new}."
        applied_line = f"No schema_version was recorded in .kittify/metadata.yaml; recorded {new}."
    else:
        preview_line = _REPLACED.format(old=old, verb="is", outcome="the upgrade would replace it with", new=new)
        applied_line = _REPLACED.format(old=old, verb="was", outcome="replaced with", new=new)
    project = _project(tmp_path / "p", f'spec_kitty:\n  version: "3.2.7"\n{schema_line}')

    preview = _preview(run_cli, project)
    assert (preview["decision"], preview["exit_code"]) == decision, preview
    assert preview["pending_migrations"], "the preview must list what the real run applies"
    assert preview["project"]["state"] == state  # type: ignore[index]
    assert preview_line in str(preview["rendered_human"]).splitlines()
    plan_run = run_cli(project, "upgrade", "--plan-json", "--no-nag")
    assert plan_run.returncode == 0, plan_run.stdout + plan_run.stderr
    plan = json.loads(plan_run.stdout)
    assert plan["decision"] == "ready"
    stamp_diagnostics = [(item["code"], item["severity"], item["message"]) for item in plan["diagnostics"] if item["code"].startswith("SCHEMA_STAMP_")]
    assert stamp_diagnostics == [(*diagnostic, preview_line)]
    text_preview = run_cli(project, "upgrade", "--dry-run", "--no-nag")
    assert text_preview.returncode == 0, text_preview.stdout + text_preview.stderr
    assert preview_line in _unwrapped(text_preview.stdout)
    assert _git(project, "status", "--porcelain") == "", "a preview changed the checkout"

    real = run_cli(project, "upgrade", "--yes")

    assert real.returncode == 0, real.stdout + real.stderr
    assert applied_line in _unwrapped(real.stdout), real.stdout
    stamped = yaml.safe_load((project / ".kittify" / "metadata.yaml").read_text(encoding="utf-8"))
    assert stamped["spec_kitty"]["schema_version"] == REQUIRED_SCHEMA_VERSION


@pytest.mark.parametrize("metadata_text", ["", None], ids=["empty", "missing"])
def test_an_empty_or_missing_metadata_file_gets_the_established_line_on_every_surface(tmp_path: Path, run_cli, metadata_text: str | None) -> None:
    """The upgrade writes a missing or empty ``metadata.yaml``, stamp included; that write is reported like any established stamp."""
    project = _project(tmp_path / "p", metadata_text, ledger=True)
    preview_line = f"No schema_version is recorded in .kittify/metadata.yaml; the upgrade would record {REQUIRED_SCHEMA_VERSION}."

    preview = _preview(run_cli, project)
    plan = json.loads(run_cli(project, "upgrade", "--plan-json", "--no-nag").stdout)
    text_preview = run_cli(project, "upgrade", "--dry-run", "--no-nag")
    real = run_cli(project, "upgrade", "--yes")

    assert preview_line in str(preview["rendered_human"]).splitlines()
    assert [item["code"] for item in plan["diagnostics"] if item["code"].startswith("SCHEMA_STAMP_")] == ["SCHEMA_STAMP_ESTABLISHED"]
    assert preview_line in _unwrapped(text_preview.stdout)
    assert real.returncode == 0, real.stdout + real.stderr
    assert f"No schema_version was recorded in .kittify/metadata.yaml; recorded {REQUIRED_SCHEMA_VERSION}." in _unwrapped(real.stdout)
    stamped = yaml.safe_load((project / ".kittify" / "metadata.yaml").read_text(encoding="utf-8"))
    assert stamped["spec_kitty"]["schema_version"] == REQUIRED_SCHEMA_VERSION


def test_a_refused_upgrade_promises_no_stamp_write(tmp_path: Path, run_cli) -> None:
    """Below the upgrade floor the real run writes nothing, so no preview names a stamp it would record."""
    project = _project(tmp_path / "p", 'spec_kitty:\n  version: "3.2.6"\n')

    preview = _preview(run_cli, project)
    plan = json.loads(run_cli(project, "upgrade", "--plan-json", "--no-nag").stdout)
    real = run_cli(project, "upgrade", "--yes")

    assert preview["decision"] == "BLOCK_UPGRADE_FLOOR", preview
    assert "schema_version" not in str(preview["rendered_human"])
    assert plan["decision"] == "blocked"
    assert not [item for item in plan["diagnostics"] if item["code"].startswith("SCHEMA_STAMP_")]
    assert real.returncode == 1, real.stdout + real.stderr
    assert "schema_version" not in real.stdout
    assert _git(project, "status", "--porcelain") == ""


def test_a_stamp_above_the_supported_schema_is_too_new_on_every_surface_and_is_never_stamped_down(tmp_path: Path, run_cli) -> None:
    """A newer CLI wrote this project: every surface answers exit 5, and none rewrites the stamp to the schema this CLI knows."""
    project = _project(tmp_path / "p", 'spec_kitty:\n  version: "3.2.7"\n  schema_version: 999999\n')
    metadata = project / ".kittify" / "metadata.yaml"
    before = metadata.read_bytes()

    preview = _preview(run_cli, project)
    runs = {
        "--plan-json": run_cli(project, "upgrade", "--plan-json", "--no-nag"),
        "--dry-run --json": run_cli(project, "upgrade", "--dry-run", "--json", "--no-nag"),
        "--dry-run": run_cli(project, "upgrade", "--dry-run", "--no-nag"),
        "upgrade": run_cli(project, "upgrade", "--yes"),
    }

    assert (preview["decision"], preview["exit_code"]) == ("BLOCK_CLI_UPGRADE", 5), preview
    for surface, run in runs.items():
        assert run.returncode == 5, f"{surface}: {run.stdout}{run.stderr}"
        assert "not a valid schema stamp" not in _unwrapped(run.stdout + run.stderr), surface
    assert "schema 999999" in _unwrapped(runs["upgrade"].stdout + runs["upgrade"].stderr)
    assert metadata.read_bytes() == before
    assert _git(project, "status", "--porcelain", "--ignored") == "", "a refused run changed the checkout"


def test_a_valid_stamp_gets_no_stamp_line_on_any_surface(tmp_path: Path, run_cli) -> None:
    """Advancing or keeping a valid stamp is the ordinary upgrade: no surface reports a repair."""
    project = _project(tmp_path / "p", f'spec_kitty:\n  version: "3.2.7"\n  schema_version: {REQUIRED_SCHEMA_VERSION}\n')

    preview = _preview(run_cli, project)
    plan = json.loads(run_cli(project, "upgrade", "--plan-json", "--no-nag").stdout)
    real = run_cli(project, "upgrade", "--yes")

    assert "schema_version" not in str(preview["rendered_human"])
    assert not [item for item in plan["diagnostics"] if item["code"].startswith("SCHEMA_STAMP_")]
    assert real.returncode == 0, real.stdout + real.stderr
    assert "schema_version" not in real.stdout


@pytest.mark.parametrize(
    "metadata_text",
    [
        'spec_kitty:\n  version: "4.0.0rc8"\n  schema_version: [unclosed\n',
        "- a\n- b\n",
        "spec_kitty: 5\n",
    ],
    ids=["invalid-yaml", "not-a-mapping", "spec-kitty-not-a-mapping"],
)
def test_unreadable_metadata_is_refused_before_any_migration_and_the_previews_say_so(tmp_path: Path, run_cli, metadata_text: str) -> None:
    project = _project(tmp_path / "p", metadata_text, ledger=True)
    exclude = project / ".git" / "info" / "exclude"
    exclude_before = exclude.read_bytes() if exclude.exists() else b""

    json_preview = run_cli(project, "upgrade", "--dry-run", "--json", "--no-nag")
    preview = json.loads(json_preview.stdout)
    assert (preview["decision"], preview["exit_code"]) == ("BLOCK_PROJECT_CORRUPT", 6), preview
    # The documented rule of this preview: the verdict is in the document and the process
    # exits 0, except for a project too new for the CLI and one below the upgrade floor.
    assert json_preview.returncode == 0, json_preview.stdout + json_preview.stderr
    plan = run_cli(project, "upgrade", "--plan-json", "--no-nag")
    assert plan.returncode == 6, plan.stdout + plan.stderr

    real = run_cli(project, "upgrade", "--yes")

    assert real.returncode == 6, real.stdout + real.stderr
    assert "BLOCK_PROJECT_CORRUPT" in real.stdout
    assert "Traceback" not in real.stdout + real.stderr
    assert _git(project, "status", "--porcelain", "--ignored") == "", "the refused run changed the checkout"
    assert (exclude.read_bytes() if exclude.exists() else b"") == exclude_before, "a clone-local migration ran"


_NOT_UTF8 = b'spec_kitty:\n  version: "4.0.0rc8"\n  schema_version: 3\n  note: caf\xe9\n'


def _not_utf8_project(root: Path) -> Path:
    """A project a 4.x release upgraded whose ``metadata.yaml`` then gained a stray Latin-1 byte."""
    project = _project(root, 'spec_kitty:\n  version: "4.0.0rc8"\n  schema_version: 3\n', ledger=True)
    (project / ".kittify" / "metadata.yaml").write_bytes(_NOT_UTF8)
    _git(project, "commit", "-qam", "a Latin-1 byte")
    return project


def test_metadata_that_is_not_utf8_refuses_upgrade_and_mutating_commands_on_every_surface(tmp_path: Path, run_cli) -> None:
    """A stray Latin-1 byte makes the file unreadable: ``upgrade``, its previews and mutating commands exit 6 without a traceback and write nothing."""
    project = _not_utf8_project(tmp_path / "p")

    preview = _preview(run_cli, project)
    assert (preview["decision"], preview["exit_code"]) == ("BLOCK_PROJECT_CORRUPT", 6), preview
    runs = {
        "--plan-json": run_cli(project, "upgrade", "--plan-json", "--no-nag"),
        "--dry-run": run_cli(project, "upgrade", "--dry-run", "--no-nag"),
        "upgrade": run_cli(project, "upgrade", "--yes"),
        "a mutating command": run_cli(project, "agent", "config", "add", "codex"),
        "a doctor repair": run_cli(project, "doctor", "skills", "--fix"),
        "a migrate repair": run_cli(project, "migrate", "backfill-identity"),
    }

    for surface, run in runs.items():
        assert run.returncode == 6, f"{surface}: {run.stdout}{run.stderr}"
        assert "Traceback" not in run.stdout + run.stderr, surface
    assert "BLOCK_PROJECT_CORRUPT" in runs["upgrade"].stdout
    assert (project / ".kittify" / "metadata.yaml").read_bytes() == _NOT_UTF8
    assert _git(project, "status", "--porcelain", "--ignored") == "", "a refused run changed the checkout"


def test_read_only_reports_still_run_on_unreadable_metadata(tmp_path: Path, run_cli) -> None:
    """Operator ruling 2026-12-14: unreadable metadata refuses what changes the project, not a report of it."""
    project = _not_utf8_project(tmp_path / "p")

    status = run_cli(project, "agent", "tasks", "status", "--mission", "none")
    ledger = run_cli(project, "migrate", "ledger")
    preview = run_cli(project, "migrate", "backfill-identity", "--dry-run")

    reported = status.stdout + status.stderr
    assert 'No mission found for handle "none"' in reported and "unreadable" not in reported, reported
    for surface, run in {"migrate ledger": ledger, "migrate backfill-identity --dry-run": preview}.items():
        assert run.returncode == 0, f"{surface}: {run.stdout}{run.stderr}"
    for run in (status, ledger, preview):
        assert "Traceback" not in run.stdout + run.stderr and "internal error" not in run.stdout + run.stderr, run.stdout + run.stderr
    assert _git(project, "status", "--porcelain", "--ignored") == "", "a report changed the checkout"


_STAMPED = 'spec_kitty:\n  version: "4.0.0rc8"\n  schema_version: 3\n'


@pytest.mark.parametrize(
    "metadata_text",
    [
        _STAMPED + "  when: 2001-99-99\n",
        "a: " + "[" * 3000 + "]" * 3000 + "\n",
        _STAMPED + "#" + "x" * 300_000 + "\n",
    ],
    ids=["a-timestamp-that-is-no-date", "nesting-past-the-recursion-limit", "over-the-size-limit"],
)
def test_metadata_no_reader_can_load_gets_one_answer_on_every_surface(tmp_path: Path, run_cli, metadata_text: str) -> None:
    """Metadata PyYAML fails on outside its own error type, or over the size limit, is unreadable everywhere.

    Before the fix the first two crashed ``upgrade``, its previews and ``migrate`` with a
    traceback (exit 1), and the third was refused by the JSON previews and mutating
    commands while ``upgrade``, its text preview and ``migrate backfill-identity`` ran.
    """
    project = _project(tmp_path / "p", metadata_text, ledger=True)

    preview = _preview(run_cli, project)
    assert (preview["decision"], preview["exit_code"]) == ("BLOCK_PROJECT_CORRUPT", 6), preview
    refused = {
        "--plan-json": run_cli(project, "upgrade", "--plan-json", "--no-nag"),
        "--dry-run": run_cli(project, "upgrade", "--dry-run", "--no-nag"),
        "upgrade": run_cli(project, "upgrade", "--yes"),
        "a mutating command": run_cli(project, "agent", "config", "add", "codex"),
        "a migrate repair": run_cli(project, "migrate", "backfill-identity"),
    }
    report = run_cli(project, "migrate", "ledger")

    for surface, run in refused.items():
        assert run.returncode == 6, f"{surface}: {run.stdout}{run.stderr}"
    assert report.returncode == 0, report.stdout + report.stderr
    for surface, run in {**refused, "migrate ledger": report}.items():
        assert "Traceback" not in run.stdout + run.stderr, surface
    assert "BLOCK_PROJECT_CORRUPT" in refused["upgrade"].stdout
    assert (project / ".kittify" / "metadata.yaml").read_text(encoding="utf-8") == metadata_text
    assert _git(project, "status", "--porcelain", "--ignored") == "", "a refused run or a report changed the checkout"
