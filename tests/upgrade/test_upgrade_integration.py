"""Integration tests for the `spec-kitty upgrade` finalizer wiring (WP04, T023).

Mission: upgrade-command-hardening-01M0N5N4.

These tests drive the REAL command entry point (via a ``typer.Typer`` test
app + ``CliRunner``, mirroring
``tests/specify_cli/upgrade/test_upgrade_provisions_mission_type_activations.py``)
rather than mocking the finalizer wiring away, so a regression in the T017
integration (the single ``finalize_upgrade`` call, the normalized
no-migrations branch, the exit-once invariant) is caught here even though the
seam itself is already unit-pinned by ``tests/upgrade/test_finalizer.py``.

Covers:
  * C4/D-3 — the no-migrations (up-to-date) branch prints a completion
    outcome AND exits 0, derived from the single ``UpgradeOutcome`` (distinct
    from the NFR-001 no-op idempotency assertion in
    ``test_upgrade_idempotency.py``).
  * FR-008/#3392 — ``upgrade --project --yes`` full success exits 0 with a
    printed outcome.
  * T022/D-5 — a FAILED run's exit code equals ``UpgradeOutcome.exit_code``,
    not a stray ``typer.Exit`` surviving somewhere in the tail (the
    pre-refactor code raised directly at upgrade.py:912/924/968/1101 and
    inside ``_run_upgrade_surface_repair``).
"""

from __future__ import annotations

import json
import contextlib
import subprocess
from pathlib import Path
from unittest.mock import MagicMock

import pytest
import typer
from typer.testing import CliRunner

import specify_cli.cli.commands.upgrade as upgrade_cmd
from specify_cli.cli.commands.upgrade import upgrade
from specify_cli.upgrade import autocommit
from specify_cli.upgrade.migrations.base import MigrationResult
from specify_cli.upgrade.runner import UpgradeResult

pytestmark = [pytest.mark.integration, pytest.mark.git_repo]


@pytest.mark.parametrize("current", ["unknown", "3.2.7rc1"])
@pytest.mark.parametrize("target", ["", "not-a-version", "3.2.7\\x1b[31m"])
def test_target_validator_refuses_malformed_before_selection(current: str, target: str) -> None:
    from specify_cli.upgrade.floor import validate_upgrade_target

    error = validate_upgrade_target(current, target)
    assert error is not None
    assert error.startswith("Invalid upgrade target version: ")
    assert all(character.isprintable() for character in error)


@pytest.mark.parametrize("target", ["4.0.0rc1", "4.0.0rc2", "4.0.0", "4.0.1", "99.0"])
def test_target_validator_keeps_equal_and_higher_eligibility(target: str) -> None:
    from specify_cli.upgrade.floor import validate_upgrade_target

    assert validate_upgrade_target("4.0.0rc1", target) is None


def test_target_validator_diagnoses_malformed_known_current() -> None:
    from specify_cli.upgrade.floor import validate_upgrade_target

    assert validate_upgrade_target("broken", "3.2.7rc1") == "Invalid project metadata version: broken"


@pytest.mark.parametrize("current", ["0.6.4", "2.0.11", "3.2.6.2", "3.2.7rc1"])
def test_target_validator_refuses_a_project_below_the_upgrade_floor(current: str) -> None:
    """A project last upgraded before 3.2.7 is refused, naming the release to upgrade through."""
    from specify_cli.upgrade.floor import UPGRADE_FLOOR_REFUSED, UPGRADE_FLOOR_VERSION, validate_upgrade_target

    error = validate_upgrade_target(current, "4.0.0")

    assert error is not None
    assert error.startswith(f"{UPGRADE_FLOOR_REFUSED}: ")
    assert current in error
    assert f"spec-kitty-cli=={UPGRADE_FLOOR_VERSION}" in error
    assert "spec-kitty upgrade" in error


@pytest.mark.parametrize("current", ["3.2.7", "3.2.8", "4.0.0rc1", "4.0.0rc8"])
def test_target_validator_accepts_a_project_at_or_above_the_upgrade_floor(current: str) -> None:
    from specify_cli.upgrade.floor import validate_upgrade_target

    assert validate_upgrade_target(current, "4.0.0") is None


def test_target_validator_refuses_an_unknown_version_project_without_a_ledger(tmp_path: Path) -> None:
    """No readable version and no migration ledger: the project cannot be shown to be at the floor."""
    from specify_cli.upgrade.floor import UPGRADE_FLOOR_REFUSED, validate_upgrade_target

    (tmp_path / ".kittify").mkdir()

    error = validate_upgrade_target("unknown", "4.0.0", tmp_path)

    assert error is not None
    assert error.startswith(f"{UPGRADE_FLOOR_REFUSED}: ")
    assert ".kittify/metadata.yaml" in error


@pytest.mark.parametrize(
    ("current", "target", "with_kittify", "code"),
    [
        ("3.2.6", "4.0.0", False, "UPGRADE_FLOOR_REFUSED"),
        ("unknown", "4.0.0", True, "UPGRADE_FLOOR_REFUSED"),
        ("4.0.0", "3.2.7", False, None),
        ("broken", "4.0.0", False, "INVALID_PROJECT_VERSION"),
        ("4.0.0", "not-a-version", False, None),
    ],
    ids=["below-floor", "unknown-without-ledger", "downgrade", "bad-current", "bad-target"],
)
def test_a_target_refusal_carries_the_code_callers_branch_on(tmp_path: Path, current: str, target: str, with_kittify: bool, code: str | None) -> None:
    """Callers branch on the refusal's code, not its text (#8143).

    The floor refusal and an unparseable recorded version are coded (#8152); a bad
    target and a downgrade are not. The text a caller shows is unchanged:
    ``validate_upgrade_target`` returns the same message, and only the floor's
    starts with its code.
    """
    from specify_cli.upgrade.floor import upgrade_target_refusal, validate_upgrade_target

    if with_kittify:
        (tmp_path / ".kittify").mkdir()

    refusal = upgrade_target_refusal(current, target, tmp_path)

    assert refusal is not None
    assert refusal.code == code
    assert validate_upgrade_target(current, target, tmp_path) == refusal.message
    if code == "UPGRADE_FLOOR_REFUSED":
        assert refusal.message.startswith(f"{code}: ")


_LEDGER_PARTITIONS = [".kittify/migration-ledger.jsonl", ".kittify/migrations/clone-local.jsonl"]


def _ledger_line(cli_version: str, migration_id: str = "4.0.0rc8_backfill_migration_ledger") -> str:
    return json.dumps(
        {
            "id": migration_id,
            "applied_at": "2026-11-01T12:00:00+00:00",
            "result": "success",
            "identity": migration_id,
            "content_hash": "0" * 64,
            "cli_version": cli_version,
        }
    )


def _write_ledger(root: Path, partition: str, lines: list[str]) -> None:
    (root / ".kittify").mkdir(exist_ok=True)
    (root / partition).parent.mkdir(parents=True, exist_ok=True)
    (root / partition).write_text("".join(f"{line}\n" for line in lines), encoding="utf-8")


@pytest.mark.parametrize("partition", _LEDGER_PARTITIONS)
def test_target_validator_accepts_an_unknown_version_project_whose_ledger_proves_the_floor(tmp_path: Path, partition: str) -> None:
    """A well-formed ledger record written by a release at or above the floor establishes eligibility."""
    from specify_cli.upgrade.floor import validate_upgrade_target

    _write_ledger(tmp_path, partition, [_ledger_line("4.0.0rc1", "3.2.6_retired_step"), _ledger_line("4.0.0rc8")])

    assert validate_upgrade_target("unknown", "4.0.0", tmp_path) is None


def test_a_malformed_ledger_line_does_not_hide_a_record_at_the_floor(tmp_path: Path) -> None:
    """A leftover merge marker is skipped; the well-formed record beside it still proves the floor (#8216)."""
    from specify_cli.upgrade.floor import validate_upgrade_target

    _write_ledger(tmp_path, _LEDGER_PARTITIONS[0], ["<<<<<<< HEAD", _ledger_line("4.0.0rc8"), '{"id": "no-other-fields"}'])

    assert validate_upgrade_target("unknown", "4.0.0", tmp_path) is None


@pytest.mark.parametrize(
    ("lines", "reason"),
    [
        ([], "is empty"),
        (["{not json"], "skipped line 1 of migration-ledger.jsonl"),
        ([_ledger_line("3.2.6"), '{"id": "no-other-fields"}'], "skipped line 2 of migration-ledger.jsonl"),
        (['["a", "list"]'], "skipped line 1 of migration-ledger.jsonl"),
        ([_ledger_line("3.2.6"), _ledger_line("0.0.0-dev")], "no well-formed record"),
        ([_ledger_line("unknown")], "no well-formed record"),
        ([_ledger_line("3.2.6").replace('"3.2.6"', "4")], "no well-formed record"),
    ],
    ids=["empty", "not-json", "record-missing-fields", "not-an-object", "below-floor-versions", "no-version", "non-string-version"],
)
def test_target_validator_refuses_an_unknown_version_project_whose_ledger_proves_nothing(tmp_path: Path, lines: list[str], reason: str) -> None:
    """An empty, malformed or implausible ledger is not evidence that the project is at the floor."""
    from specify_cli.upgrade.floor import UPGRADE_FLOOR_REFUSED, validate_upgrade_target

    _write_ledger(tmp_path, _LEDGER_PARTITIONS[0], lines)

    error = validate_upgrade_target("unknown", "4.0.0", tmp_path)

    assert error is not None
    assert error.startswith(f"{UPGRADE_FLOOR_REFUSED}: ")
    assert reason in error


@pytest.mark.parametrize("build", ["0.5.0-dev", "0.0.0-dev"])
def test_a_development_build_below_the_floor_is_not_held_to_it(tmp_path: Path, build: str) -> None:
    """The floor binds releases; a dev or test build below it upgrades what it stamped itself."""
    from specify_cli.upgrade.floor import validate_upgrade_target

    (tmp_path / ".kittify").mkdir()

    assert validate_upgrade_target(build, build) is None
    assert validate_upgrade_target("unknown", build, tmp_path) is None
    # A release target still refuses what that build stamped.
    assert validate_upgrade_target(build, "4.0.0") is not None


def test_target_validator_leaves_a_directory_without_kittify_alone(tmp_path: Path) -> None:
    from specify_cli.upgrade.floor import validate_upgrade_target

    assert validate_upgrade_target("unknown", "4.0.0", tmp_path) is None


def test_upgrade_refuses_a_project_below_the_floor_and_writes_nothing(tmp_path: Path) -> None:
    """The real command exits non-zero with the floor remedy, before any migration runs."""
    from specify_cli.upgrade.floor import UPGRADE_FLOOR_REFUSED

    project = tmp_path / "proj"
    _init_project(project, version="3.2.6")
    metadata_before = (project / ".kittify/metadata.yaml").read_bytes()

    result = _run_upgrade(["--yes", "--no-worktrees", "--json"], cwd=project)

    assert result.exit_code != 0, result.output
    assert UPGRADE_FLOOR_REFUSED in result.output
    assert (project / ".kittify/metadata.yaml").read_bytes() == metadata_before
    assert not (project / ".kittify/migration-ledger.jsonl").exists()
    status = subprocess.run(["git", "status", "--porcelain"], cwd=project, capture_output=True, text=True, check=True)
    assert status.stdout == ""


_test_app = typer.Typer(add_completion=False)
_test_app.command()(upgrade)
_runner = CliRunner()

_METADATA_YAML = (
    "spec_kitty:\n"
    "  version: '{version}'\n"
    "  initialized_at: '2026-01-01T00:00:00'\n"
    "environment:\n"
    "  python_version: '3.12'\n"
    "  platform: linux\n"
    "  platform_version: ''\n"
    "migrations:\n"
    "  applied: []\n"
)


def _seed_full_ledger(root: Path) -> None:
    """Record every declared migration as applied so the project is genuinely up to date.

    Under ledger-diff selection (ADR 2026-10-17-1) the two-partition ledger --
    not a retired version window -- is the applied authority, so an up-to-date
    fixture must carry a ``success`` record for every declared migration; else
    every migration is re-selected and the run reports ``success`` (migrations
    ran) rather than ``up_to_date``.
    """
    from specify_cli.upgrade.ledger import MigrationLedger, build_record
    from specify_cli.upgrade.migrations import auto_discover_migrations
    from specify_cli.upgrade.registry import MigrationRegistry

    auto_discover_migrations()
    ledger = MigrationLedger(root)
    for migration in MigrationRegistry.get_all():
        ledger.append(build_record(migration, "success"))


def _init_project(root: Path, *, version: str = "4.0.0a1", up_to_date: bool = False) -> None:
    """A minimal, real git-backed Spec Kitty project.

    With ``up_to_date=True`` the full migration ledger is seeded before the
    initial commit, so ledger-diff selects nothing and the run takes the
    no-migrations branch (the honest state the version string alone used to
    imply before the version window was retired).
    """
    root.mkdir(parents=True, exist_ok=True)
    kittify = root / ".kittify"
    kittify.mkdir()
    (kittify / "metadata.yaml").write_text(_METADATA_YAML.format(version=version), encoding="utf-8")
    if up_to_date:
        _seed_full_ledger(root)
    subprocess.run(["git", "init", "-q", "-b", "main"], cwd=root, check=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=root, check=True)
    subprocess.run(["git", "config", "user.name", "Test"], cwd=root, check=True)
    # No background `git maintenance run --auto --detach` after commits: it can
    # write under .git/objects while a test compares filesystem snapshots (#4113).
    subprocess.run(["git", "config", "maintenance.auto", "false"], cwd=root, check=True)
    subprocess.run(["git", "add", "-A"], cwd=root, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "init"], cwd=root, check=True)


def _run_upgrade(args: list[str], cwd: Path):
    """Invoke the real `upgrade` command from *cwd* (mirrors the sibling harness)."""
    with contextlib.chdir(cwd):
        return _runner.invoke(_test_app, args, catch_exceptions=False)


def _last_json_line(output: str) -> dict[str, object]:
    """Decode the final line of stdout as JSON (banner/log lines may precede it)."""
    lines = [line for line in output.strip().splitlines() if line.strip()]
    return json.loads(lines[-1])


# ---------------------------------------------------------------------------
# (a) No-migrations branch: completion outcome AND exit 0 from one outcome
# ---------------------------------------------------------------------------


def test_no_migrations_outcome_prints_completion_and_exits_zero(tmp_path: Path) -> None:
    """C4/D-3: the normalized no-migrations branch prints a completion
    outcome AND derives exit 0 from the single ``UpgradeOutcome`` — distinct
    from the NFR-001 no-op idempotency assertion (test_upgrade_idempotency.py)."""
    project = tmp_path / "proj"
    _init_project(project, up_to_date=True)

    result = _run_upgrade(
        ["--target", "4.0.0a1", "--yes", "--no-worktrees", "--json"],
        cwd=project,
    )

    assert result.exit_code == 0, result.output
    payload = _last_json_line(result.output)
    assert payload["status"] == "up_to_date"
    assert payload["success"] is True
    assert payload["errors"] == []


def test_no_migrations_outcome_prints_completion_human_mode(tmp_path: Path) -> None:
    """Same branch, human-readable renderer: a completion line is printed and
    the command exits 0 (no stray raise anywhere in the tail)."""
    project = tmp_path / "proj"
    _init_project(project, up_to_date=True)

    result = _run_upgrade(["--target", "4.0.0a1", "--yes", "--no-worktrees"], cwd=project)

    assert result.exit_code == 0, result.output
    assert "already up to date" in result.output.lower()


# ---------------------------------------------------------------------------
# (b) #3392 — `upgrade --project --yes` full success exits 0
# ---------------------------------------------------------------------------


def test_project_yes_full_success_exits_zero_with_printed_outcome(tmp_path: Path) -> None:
    """#3392: `upgrade --project --yes` full success prints an outcome and
    exits 0 — the exact regression this mission fixes (the pre-refactor code
    had three independent, divergent success/exit-code formulas)."""
    project = tmp_path / "proj"
    _init_project(project, up_to_date=True)

    result = _run_upgrade(
        ["--project", "--yes", "--no-worktrees", "--target", "4.0.0a1"],
        cwd=project,
    )

    assert result.exit_code == 0, result.output
    assert "already up to date" in result.output.lower()


# ---------------------------------------------------------------------------
# T022/D-5 — exit-once: a FAILED run's exit code == UpgradeOutcome.exit_code
# ---------------------------------------------------------------------------


def _fail_retained_activation_apply(_self: object) -> bool:
    raise ValueError("forced activation failure")


def test_failed_run_exit_code_equals_outcome_exit_code(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A FAILED run's exit code comes from ``UpgradeOutcome.exit_code`` — not
    a stray ``typer.Exit`` surviving in the tail (post-tasks squad concern;
    the pre-refactor code raised independently at several sites). Forces the
    failure through the activation-provisioning channel (D-11), the exact
    signal the pre-refactor code used to mutate ``result``/`errors` for."""
    project = tmp_path / "proj"
    _init_project(project)

    monkeypatch.setattr(
        "charter.activation.compiler._PreparedMissionTypeActivations.apply",
        _fail_retained_activation_apply,
    )

    result = _run_upgrade(
        ["--target", "4.0.0a1", "--yes", "--no-worktrees", "--json"],
        cwd=project,
    )

    assert result.exit_code == 1
    payload = _last_json_line(result.output)
    assert payload["success"] is False
    assert "forced activation failure" in payload["errors"]


def test_failed_run_exit_code_equals_outcome_exit_code_human_mode(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Same failure channel, human-readable renderer: still exits 1, and the
    failure is rendered (not silently swallowed)."""
    project = tmp_path / "proj"
    _init_project(project)

    monkeypatch.setattr(
        "charter.activation.compiler._PreparedMissionTypeActivations.apply",
        _fail_retained_activation_apply,
    )

    result = _run_upgrade(["--target", "4.0.0a1", "--yes", "--no-worktrees"], cwd=project)

    assert result.exit_code == 1
    # The error is rendered AND the run closes on the failure verdict, with no
    # stray typer.Exit short-circuiting the tail before the renderer runs.
    assert "forced activation failure" in result.output
    assert result.output.rstrip().splitlines()[-1] == "Upgrade failed."
    assert "already up to date" not in result.output.lower()


# ---------------------------------------------------------------------------
# FIX 1 (MEDIUM-1, FR-003/#3654) — human-mode "left uncommitted" report
# ---------------------------------------------------------------------------
#
# Pre-merge adversarial-squad finding: FR-003/User Story 2 scenario 1 requires
# that "the command reports that changes were left uncommitted" when
# `auto_commit: false` is configured and the run produces real churn. Before
# this fold, the human renderer only ever printed something when a commit
# WAS made (`→ Auto-committed …`) — the config-opt-out-with-real-churn case
# printed nothing at all, leaving the acceptance scenario undischarged even
# though the JSON contract already carried `auto_committed: false` honestly.
#
# These tests drive the real `upgrade()` entry point directly (mirroring
# ``tests/upgrade/test_upgrade_char_net.py``'s call-level harness) rather than
# through a real git repo: `autocommit.git_status_paths` is spied so the
# "would there have been churn to commit" detection (`prepare_upgrade_commit_
# files`) sees a deterministic, test-controlled diff without needing an actual
# git-backed fixture project.


def _setup_minimal_kittify_project(project_path: Path) -> None:
    """The same minimal `.kittify` scaffold `test_upgrade_char_net.py` uses,
    duplicated locally so this file's fixtures don't reach across WP
    boundaries."""
    project_path.mkdir(parents=True, exist_ok=True)
    kittify_dir = project_path / ".kittify"
    kittify_dir.mkdir()
    (kittify_dir / "metadata.yaml").write_text(
        "spec_kitty:\n"
        "  version: '4.0.0a1'\n"
        "  initialized_at: '2026-01-01T00:00:00'\n"
        "environment:\n"
        "  python_version: '3.12'\n"
        "  platform: linux\n"
        "  platform_version: ''\n"
        "migrations:\n"
        "  applied: []\n"
    )


def _stub_fake_migration_run(monkeypatch: pytest.MonkeyPatch) -> None:
    """Force one applicable, successfully-applied migration (real migration
    mechanics are out of scope here — only the finalizer's post-migration
    reporting tail is under test)."""
    fake_migration = MagicMock(
        migration_id="4.0.0a4_fake_churn_migration",
        description="fake migration for FIX-1 coverage",
        target_version="4.0.0a4",
    )
    monkeypatch.setattr(
        "specify_cli.upgrade.registry.MigrationRegistry.get_applicable",
        lambda *_a, **_kw: [fake_migration],
    )
    monkeypatch.setattr(
        "specify_cli.upgrade.runner.MigrationRunner.upgrade",
        lambda self, *args, **kwargs: UpgradeResult(
            success=True,
            from_version="4.0.0a1",
            to_version="4.0.0a4",
            migrations_applied=["4.0.0a4_fake_churn_migration"],
            migration_results={"4.0.0a4_fake_churn_migration": MigrationResult(success=True)},
        ),
    )


def _stub_churn_git_status(monkeypatch: pytest.MonkeyPatch, churn_paths: set[str]) -> None:
    """First `git_status_paths` call is the pre-migration baseline (clean);
    every later call reports *churn_paths* — the real post-migration diff the
    left-uncommitted detector (`prepare_upgrade_commit_files`) reads."""
    calls = {"count": 0}

    def _fake_status(_repo_path: Path) -> set[str]:
        calls["count"] += 1
        if calls["count"] == 1:
            return set()
        return set(churn_paths)

    monkeypatch.setattr(autocommit, "git_status_paths", _fake_status)


def test_auto_commit_disabled_reports_left_uncommitted_human_mode(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    """FR-003/US2 scenario 1: `auto_commit: false` + real churn must print an
    explicit "left uncommitted" line in human-mode output — not stay silent."""
    project_path = tmp_path / "proj"
    _setup_minimal_kittify_project(project_path)
    monkeypatch.setattr(Path, "cwd", lambda: project_path)
    monkeypatch.setattr(autocommit, "get_auto_commit_default", lambda _repo: False)
    _stub_churn_git_status(monkeypatch, {".kittify/metadata.yaml"})
    _stub_fake_migration_run(monkeypatch)

    upgrade_cmd.upgrade(
        dry_run=False,
        plan_json=False,
        yes=False,
        no_nag=False,
        force=True,
        target="4.0.0a4",
        json_output=False,
        verbose=False,
        no_worktrees=True,
        cli=False,
        project=False,
        agent_check=False,
        agent_choice=None,
        agent_latest=None,
    )

    output = capsys.readouterr().out
    assert "left uncommitted" in output.lower(), output
    assert "auto_commit is disabled" in output


def test_auto_commit_disabled_json_mode_still_reports_auto_committed_false(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Same scenario, `--json`: the machine contract must keep reporting
    `auto_committed: false` honestly (unchanged by this fold — JSON consumers
    already had the honest signal; only human mode was silent)."""
    project_path = tmp_path / "proj"
    _setup_minimal_kittify_project(project_path)
    monkeypatch.setattr(Path, "cwd", lambda: project_path)
    monkeypatch.setattr(autocommit, "get_auto_commit_default", lambda _repo: False)
    _stub_churn_git_status(monkeypatch, {".kittify/metadata.yaml"})
    _stub_fake_migration_run(monkeypatch)

    upgrade_cmd.upgrade(
        dry_run=False,
        plan_json=False,
        yes=False,
        no_nag=False,
        force=True,
        target="4.0.0a4",
        json_output=True,
        verbose=False,
        no_worktrees=True,
        cli=False,
        project=False,
        agent_check=False,
        agent_choice=None,
        agent_latest=None,
    )

    data = json.loads(capsys.readouterr().out.strip())
    assert data["auto_committed"] is False
    assert data["success"] is True


# ---------------------------------------------------------------------------
# FIX 2 (MEDIUM-2, SC-002) — the worktree opt-out decision genuinely reaches
# the fan-out, not just `should_auto_commit_for_worktree` in isolation
# ---------------------------------------------------------------------------


def test_auto_commit_disabled_worktree_decision_reaches_runner_fanout(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    """SC-002 end-to-end: with `auto_commit: false`, (1)
    ``should_auto_commit_for_worktree`` itself returns False, AND (2) that
    decision genuinely reaches ``MigrationRunner.upgrade``'s ``auto_commit``
    kwarg — the seam the worktree fan-out (`runner._upgrade_worktrees`)
    consults for every sibling worktree (main-checkout coverage alone would
    not prove the worktree-scope decision was actually wired through)."""
    project_path = tmp_path / "proj"
    _setup_minimal_kittify_project(project_path)
    monkeypatch.setattr(Path, "cwd", lambda: project_path)
    monkeypatch.setattr(autocommit, "get_auto_commit_default", lambda _repo: False)
    _stub_churn_git_status(monkeypatch, {".kittify/metadata.yaml"})

    assert autocommit.should_auto_commit_for_worktree(project_path, dry_run=False) is False

    fake_migration = MagicMock(
        migration_id="4.0.0a4_fake_churn_migration",
        description="fake migration for FIX-2 coverage",
        target_version="4.0.0a4",
    )
    monkeypatch.setattr(
        "specify_cli.upgrade.registry.MigrationRegistry.get_applicable",
        lambda *_a, **_kw: [fake_migration],
    )

    captured_auto_commit: list[bool] = []

    def _spy_runner_upgrade(self: object, *args: object, **kwargs: object) -> UpgradeResult:
        captured_auto_commit.append(bool(kwargs.get("auto_commit")))
        return UpgradeResult(
            success=True,
            from_version="4.0.0a1",
            to_version="4.0.0a4",
            migrations_applied=["4.0.0a4_fake_churn_migration"],
            migration_results={"4.0.0a4_fake_churn_migration": MigrationResult(success=True)},
        )

    monkeypatch.setattr(
        "specify_cli.upgrade.runner.MigrationRunner.upgrade",
        _spy_runner_upgrade,
    )

    upgrade_cmd.upgrade(
        dry_run=False,
        plan_json=False,
        yes=False,
        no_nag=False,
        force=True,
        target="4.0.0a4",
        json_output=True,
        verbose=False,
        no_worktrees=False,  # the fan-out decision is only wired when worktrees are in play
        cli=False,
        project=False,
        agent_check=False,
        agent_choice=None,
        agent_latest=None,
    )

    assert captured_auto_commit == [False], (
        "the config opt-out must reach MigrationRunner.upgrade's auto_commit kwarg (the seam runner._upgrade_worktrees fans out to every worktree from)"
    )


# ---------------------------------------------------------------------------
# Static guard — no stray typer.Exit left in the tail (reviewer guidance)
# ---------------------------------------------------------------------------


def test_no_stray_noqa_c901_marker() -> None:
    """DoD: ``ruff``'s complexity suppression must be gone from ``upgrade()``
    (T021) — the entry decomposition must have brought it under the ceiling
    without a suppression comment."""
    import inspect

    from specify_cli.cli.commands import upgrade as upgrade_module

    source = inspect.getsource(upgrade_module)
    assert "noqa: C901" not in source


@pytest.mark.parametrize("machine", [False, True], ids=["human", "legacy-json"])
@pytest.mark.parametrize("fault", ["incomplete", "exception"])
@pytest.mark.parametrize("schema_version", [3, 1], ids=["compatible", "stale"])
def test_dry_run_repair_assessment_failure_is_visible_and_write_free(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    machine: bool,
    fault: str,
    schema_version: int,
) -> None:
    from dataclasses import replace
    from specify_cli.tool_surface.operations import Diagnostic
    from specify_cli.upgrade import assessment as repair_assessment
    from tests.upgrade.preview_support.snapshot import assert_unchanged, snapshot

    project = tmp_path / "project"
    _init_project(project)
    metadata = project / ".kittify/metadata.yaml"
    metadata.write_text(metadata.read_text().replace("spec_kitty:\n", f"spec_kitty:\n  schema_version: {schema_version}\n"))
    # Match the public preview witness: read-only git queries must not refresh
    # the index through optional locks while we compare exact node identities.
    monkeypatch.setenv("GIT_OPTIONAL_LOCKS", "0")
    original = repair_assessment.prepare_upgrade_repairs

    def failed_assessment(*args, **kwargs):
        if fault == "exception":
            raise OSError("fixture repair inventory unavailable")
        prepared = original(*args, **kwargs)
        return replace(
            prepared,
            diagnostics=(
                Diagnostic(
                    "fixture_incomplete",
                    "upgrade",
                    "error",
                    "fixture repair inventory incomplete",
                ),
            ),
        )

    monkeypatch.setattr(repair_assessment, "prepare_upgrade_repairs", failed_assessment)
    before = snapshot({"project": project})
    args = ["--dry-run", "--target", "4.0.0a1", "--no-worktrees", "--yes"]
    result = _run_upgrade(args + (["--json"] if machine else []), cwd=project)
    assert result.exit_code == 1, result.output
    assert "Supporting repair preview incomplete" in result.output
    assert "fixture repair inventory" in result.output
    if machine:
        payload = json.loads(result.output)
        assert len(payload["rendered_human"]) <= 1024
        assert payload["exit_code"] == 1
        assert payload["decision"] == ("ALLOW" if schema_version == 3 else "BLOCK_PROJECT_MIGRATION")
        assert payload["project"]["state"] == ("compatible" if schema_version == 3 else "stale")
    assert_unchanged(before, snapshot({"project": project}))


def test_dry_run_oversized_repair_notice_respects_json_text_bound(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from tests.upgrade.preview_support.snapshot import assert_unchanged, snapshot

    project = tmp_path / "project"
    _init_project(project)
    monkeypatch.setenv("GIT_OPTIONAL_LOCKS", "0")
    notice = "Supporting repair preview incomplete: " + "x" * 2048
    monkeypatch.setattr(upgrade_cmd, "_supporting_repair_preview", lambda _: (notice, True))
    before = snapshot({"project": project})
    result = _run_upgrade(["--dry-run", "--target", "4.0.0a1", "--no-worktrees", "--yes", "--json"], cwd=project)
    assert result.exit_code == 1, result.output
    payload = json.loads(result.output)
    assert len(payload["rendered_human"]) <= 1024
    assert "Supporting repair preview incomplete" in payload["rendered_human"]
    assert payload["exit_code"] == result.exit_code
    assert_unchanged(before, snapshot({"project": project}))
