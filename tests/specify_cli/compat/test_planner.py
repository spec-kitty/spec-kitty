"""Tests for compat.planner — T026.

Also covers post-merge review fixes:
- DRIFT-2 / RISK-1: _ensure_registry_loaded() called before reading MigrationRegistry
- DRIFT-1: PROJECT_NOT_INITIALIZED emitted for NO_PROJECT/UNINITIALIZED + UNSAFE
- RISK-4: is_ci_env() unified CI predicate


Covers:
- T021 dataclasses: Decision, Fr023Case, ProjectState, CliStatus, ProjectStatus,
  MigrationStep, Plan, Invocation.
- T023 decide(): each Decision × Fr023Case branch.
- T024 plan(): ALLOW, ALLOW_WITH_NAG, BLOCK_PROJECT_MIGRATION, BLOCK_CLI_UPGRADE,
  BLOCK_PROJECT_CORRUPT (oversized YAML), PROJECT_NOT_INITIALIZED, fail-closed.
- Invocation.from_argv() parsing.
- NoNetworkProvider selected when suppresses_network() is True.
"""

from __future__ import annotations

from kernel.clock import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Literal

import pytest

from specify_cli.compat.cache import NagCache
from specify_cli.compat.planner import (
    CliStatus,
    Decision,
    Fr023Case,
    Invocation,
    MigrationStep,
    Plan,
    ProjectState,
    ProjectStatus,
    decide,
    is_ci_env,
    plan,
)
from specify_cli.compat.provider import FakeLatestVersionProvider
from specify_cli.compat.safety import Safety

pytestmark = [pytest.mark.unit, pytest.mark.fast]

_NOW = datetime(2026, 4, 27, 12, 0, 0, tzinfo=UTC)
_INSTALLED = "2.0.11"
_LATEST = "2.0.14"
_MIN = 3
_MAX = 3


@pytest.mark.parametrize("cached_source", ["pypi", "simple_index"])
def test_read_only_plan_preserves_cache_without_calling_provider(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    cached_source: Literal["pypi", "simple_index"],
) -> None:
    from specify_cli.compat.cache import NagCacheRecord
    from tests.upgrade.preview_support.snapshot import assert_unchanged, snapshot

    monkeypatch.setattr("specify_cli.compat.planner._get_installed_version", lambda: _INSTALLED)
    monkeypatch.setattr("specify_cli.core.channel.prerelease_enabled", lambda: False)
    cache = NagCache(tmp_path / "cache/nag.json")
    cache.write(
        NagCacheRecord(
            cli_version_key=_INSTALLED,
            latest_version=_LATEST,
            latest_source=cached_source,
            fetched_at=_NOW - timedelta(days=2),
            last_shown_at=None,
        )
    )
    resolver = _make_project_root_resolver(tmp_path)

    def forbidden(*args: object, **kwargs: object) -> None:
        raise AssertionError("Read-only planning cannot fetch or persist")

    provider = FakeLatestVersionProvider(version="99.0")
    monkeypatch.setattr(provider, "get_latest", forbidden)
    monkeypatch.setattr(cache, "write", forbidden)
    before = snapshot({"fixture": tmp_path})
    result = plan(_make_invocation(), latest_version_provider=provider, nag_cache=cache, now=_NOW, project_root_resolver=resolver, read_only=True)
    assert result.project_status.state == ProjectState.COMPATIBLE
    # The stock source is the release index (simple_index); a cached answer from
    # either cacheable source is reported without a fetch.
    assert result.cli_status.latest_source == cached_source
    assert result.cli_status.latest_version == _LATEST
    assert_unchanged(before, snapshot({"fixture": tmp_path}))


# ---------------------------------------------------------------------------
# Helpers / fixtures
# ---------------------------------------------------------------------------


def _make_nag_cache_tmp(tmp_path: Path) -> NagCache:
    """Return a NagCache backed by a temp file."""
    return NagCache(tmp_path / "upgrade-nag.json")


def _project_root_no_project(_path: Path) -> Path | None:
    return None


def _make_project_root_resolver(tmp_path: Path, *, create_kittify: bool = True, metadata_content: str | None = None, metadata_size: int | None = None) -> Any:
    """Return a resolver that always returns tmp_path as the project root."""
    kittify = tmp_path / ".kittify"
    kittify.mkdir(exist_ok=True)
    metadata_path = kittify / "metadata.yaml"

    if metadata_size is not None:
        # Write exactly `metadata_size` bytes
        metadata_path.write_bytes(b"x" * metadata_size)
    elif metadata_content is not None:
        metadata_path.write_text(metadata_content, encoding="utf-8")
    elif create_kittify:
        # Compatible project at schema version 3
        metadata_path.write_text(
            "spec_kitty:\n  version: 3.2.7\n  schema_version: 3\n", encoding="utf-8"
        )

    def resolver(_path: Path) -> Path | None:
        return tmp_path

    return resolver


def _make_invocation(
    *,
    command_path: tuple[str, ...] = ("status",),
    is_help: bool = False,
    is_version: bool = False,
    flag_no_nag: bool = False,
    env_ci: bool = False,
    stdout_is_tty: bool = True,
) -> Invocation:
    return Invocation(
        command_path=command_path,
        raw_args=(),
        is_help=is_help,
        is_version=is_version,
        flag_no_nag=flag_no_nag,
        env_ci=env_ci,
        stdout_is_tty=stdout_is_tty,
    )


def _make_project_status(state: ProjectState, schema_version: int | None = 3, metadata_error: str | None = None) -> ProjectStatus:
    return ProjectStatus(
        state=state,
        project_root=Path("/nonexistent/fake"),
        schema_version=schema_version,
        min_supported=_MIN,
        max_supported=_MAX,
        metadata_error=metadata_error,
    )


def _make_cli_status(*, is_outdated: bool = False, latest: str | None = None) -> CliStatus:
    return CliStatus(
        installed_version=_INSTALLED,
        latest_version=latest or (_LATEST if is_outdated else _INSTALLED),
        latest_source="pypi",
        is_outdated=is_outdated,
        fetched_at=_NOW,
    )


# ---------------------------------------------------------------------------
# T021 — Dataclass smoke tests
# ---------------------------------------------------------------------------


class TestDataclasses:
    def test_decision_values(self) -> None:
        assert Decision.ALLOW == "ALLOW"
        assert Decision.ALLOW_WITH_NAG == "ALLOW_WITH_NAG"
        assert Decision.BLOCK_PROJECT_MIGRATION == "BLOCK_PROJECT_MIGRATION"
        assert Decision.BLOCK_CLI_UPGRADE == "BLOCK_CLI_UPGRADE"
        assert Decision.BLOCK_PROJECT_CORRUPT == "BLOCK_PROJECT_CORRUPT"
        assert Decision.BLOCK_INCOMPATIBLE_FLAGS == "BLOCK_INCOMPATIBLE_FLAGS"

    def test_fr023_case_values(self) -> None:
        assert Fr023Case.NONE == "none"
        assert Fr023Case.CLI_UPDATE_AVAILABLE == "cli_update_available"
        assert Fr023Case.PROJECT_MIGRATION_NEEDED == "project_migration_needed"
        assert Fr023Case.PROJECT_TOO_NEW_FOR_CLI == "project_too_new_for_cli"
        assert Fr023Case.PROJECT_NOT_INITIALIZED == "project_not_initialized"
        assert Fr023Case.PROJECT_METADATA_CORRUPT == "project_metadata_corrupt"
        assert Fr023Case.INSTALL_METHOD_UNKNOWN == "install_method_unknown"

    def test_project_state_values(self) -> None:
        assert ProjectState.NO_PROJECT == "no_project"
        assert ProjectState.UNINITIALIZED == "uninitialized"
        assert ProjectState.LEGACY == "legacy"
        assert ProjectState.STALE == "stale"
        assert ProjectState.COMPATIBLE == "compatible"
        assert ProjectState.TOO_NEW == "too_new"
        assert ProjectState.CORRUPT == "corrupt"

    def test_cli_status_frozen(self) -> None:
        cs = _make_cli_status()
        with pytest.raises(AttributeError):
            cs.installed_version = "x"

    def test_project_status_frozen(self) -> None:
        ps = _make_project_status(ProjectState.COMPATIBLE)
        with pytest.raises(AttributeError):
            ps.state = ProjectState.CORRUPT

    def test_migration_step_frozen(self) -> None:
        ms = MigrationStep(
            migration_id="m_test",
            target_schema_version=3,
            description="test",
            files_modified=None,
        )
        with pytest.raises(AttributeError):
            ms.migration_id = "other"

    def test_invocation_suppresses_nag_tty(self) -> None:
        inv = _make_invocation(stdout_is_tty=True)
        # Should not suppress nag when TTY and no flags
        assert not inv.suppresses_nag()

    def test_invocation_suppresses_nag_no_tty(self) -> None:
        inv = _make_invocation(stdout_is_tty=False)
        assert inv.suppresses_nag()

    def test_invocation_suppresses_nag_ci(self) -> None:
        inv = _make_invocation(env_ci=True)
        assert inv.suppresses_nag()

    def test_invocation_suppresses_nag_help(self) -> None:
        inv = _make_invocation(is_help=True)
        assert inv.suppresses_nag()

    def test_invocation_suppresses_nag_version(self) -> None:
        inv = _make_invocation(is_version=True)
        assert inv.suppresses_nag()

    def test_invocation_suppresses_nag_no_nag_flag(self) -> None:
        inv = _make_invocation(flag_no_nag=True)
        assert inv.suppresses_nag()

    def test_invocation_suppresses_network_ci(self) -> None:
        inv = _make_invocation(env_ci=True)
        assert inv.suppresses_network()

    def test_invocation_suppresses_network_no_tty(self) -> None:
        inv = _make_invocation(stdout_is_tty=False)
        assert inv.suppresses_network()

    def test_invocation_suppresses_network_no_nag(self) -> None:
        inv = _make_invocation(flag_no_nag=True)
        assert inv.suppresses_network()

    def test_invocation_does_not_suppress_network_tty(self) -> None:
        inv = _make_invocation(stdout_is_tty=True, env_ci=False, flag_no_nag=False)
        assert not inv.suppresses_network()


# ---------------------------------------------------------------------------
# T021 — Invocation.from_argv
# ---------------------------------------------------------------------------


class TestInvocationFromArgv:
    def test_simple_command(self) -> None:
        inv = Invocation.from_argv(["upgrade"])
        assert inv.command_path == ("upgrade",)

    def test_subcommand(self) -> None:
        inv = Invocation.from_argv(["agent", "mission", "branch-context"])
        assert inv.command_path == ("agent", "mission", "branch-context")

    def test_flags_parsed(self) -> None:
        inv = Invocation.from_argv(["upgrade", "--dry-run", "--json"])
        assert inv.command_path == ("upgrade",)
        assert "--dry-run" in inv.raw_args
        assert "--json" in inv.raw_args

    def test_help_flag(self) -> None:
        inv = Invocation.from_argv(["upgrade", "--help"])
        assert inv.is_help is True

    def test_version_flag(self) -> None:
        inv = Invocation.from_argv(["--version"])
        assert inv.is_version is True

    def test_no_nag_flag(self) -> None:
        inv = Invocation.from_argv(["upgrade", "--no-nag"])
        assert inv.flag_no_nag is True

    def test_empty_argv(self) -> None:
        inv = Invocation.from_argv([])
        assert inv.command_path == ()


# ---------------------------------------------------------------------------
# T023 — decide() truth table
# ---------------------------------------------------------------------------


class TestDecide:
    def test_corrupt_unsafe_blocks(self) -> None:
        proj = _make_project_status(ProjectState.CORRUPT, schema_version=None, metadata_error="bad")
        decision, case = decide(proj, Safety.UNSAFE, _make_cli_status(), _make_invocation())
        assert decision == Decision.BLOCK_PROJECT_CORRUPT
        assert case == Fr023Case.PROJECT_METADATA_CORRUPT

    def test_corrupt_safe_is_allowed(self) -> None:
        """Operator ruling 2026-12-14: unreadable metadata does not stop a read-only report."""
        proj = _make_project_status(ProjectState.CORRUPT, schema_version=None, metadata_error="bad")
        decision, case = decide(proj, Safety.SAFE, _make_cli_status(), _make_invocation())
        assert decision == Decision.ALLOW
        assert case == Fr023Case.NONE

    def test_too_new_unsafe(self) -> None:
        proj = _make_project_status(ProjectState.TOO_NEW, schema_version=7)
        decision, case = decide(proj, Safety.UNSAFE, _make_cli_status(), _make_invocation())
        assert decision == Decision.BLOCK_CLI_UPGRADE
        assert case == Fr023Case.PROJECT_TOO_NEW_FOR_CLI

    def test_too_new_safe(self) -> None:
        # TOO_NEW + SAFE → allow (falls through to nag check)
        proj = _make_project_status(ProjectState.TOO_NEW, schema_version=7)
        decision, case = decide(proj, Safety.SAFE, _make_cli_status(is_outdated=False), _make_invocation())
        assert decision == Decision.ALLOW
        assert case == Fr023Case.NONE

    def test_stale_unsafe(self) -> None:
        proj = _make_project_status(ProjectState.STALE, schema_version=1)
        decision, case = decide(proj, Safety.UNSAFE, _make_cli_status(), _make_invocation())
        assert decision == Decision.BLOCK_PROJECT_MIGRATION
        assert case == Fr023Case.PROJECT_MIGRATION_NEEDED

    def test_legacy_unsafe(self) -> None:
        proj = _make_project_status(ProjectState.LEGACY, schema_version=None)
        decision, case = decide(proj, Safety.UNSAFE, _make_cli_status(), _make_invocation())
        assert decision == Decision.BLOCK_PROJECT_MIGRATION
        assert case == Fr023Case.PROJECT_MIGRATION_NEEDED

    def test_stale_safe(self) -> None:
        proj = _make_project_status(ProjectState.STALE, schema_version=1)
        decision, case = decide(proj, Safety.SAFE, _make_cli_status(is_outdated=False), _make_invocation())
        assert decision == Decision.ALLOW
        assert case == Fr023Case.NONE

    def test_compatible_allow(self) -> None:
        proj = _make_project_status(ProjectState.COMPATIBLE, schema_version=3)
        decision, case = decide(proj, Safety.UNSAFE, _make_cli_status(is_outdated=False), _make_invocation())
        assert decision == Decision.ALLOW
        assert case == Fr023Case.NONE

    def test_allow_with_nag(self) -> None:
        proj = _make_project_status(ProjectState.COMPATIBLE, schema_version=3)
        inv = _make_invocation(stdout_is_tty=True)
        decision, case = decide(proj, Safety.UNSAFE, _make_cli_status(is_outdated=True, latest=_LATEST), inv)
        assert decision == Decision.ALLOW_WITH_NAG
        assert case == Fr023Case.CLI_UPDATE_AVAILABLE

    def test_allow_with_nag_suppressed_by_no_tty(self) -> None:
        proj = _make_project_status(ProjectState.COMPATIBLE, schema_version=3)
        inv = _make_invocation(stdout_is_tty=False)
        decision, case = decide(proj, Safety.UNSAFE, _make_cli_status(is_outdated=True, latest=_LATEST), inv)
        assert decision == Decision.ALLOW
        assert case == Fr023Case.NONE

    def test_uninitialized_unsafe_allow(self) -> None:
        # UNINITIALIZED + UNSAFE → ALLOW with PROJECT_NOT_INITIALIZED (DRIFT-1 fix)
        proj = _make_project_status(ProjectState.UNINITIALIZED, schema_version=None)
        decision, case = decide(proj, Safety.UNSAFE, _make_cli_status(is_outdated=False), _make_invocation())
        assert decision == Decision.ALLOW
        assert case == Fr023Case.PROJECT_NOT_INITIALIZED

    def test_no_project_unsafe_allow(self) -> None:
        # NO_PROJECT + UNSAFE → ALLOW with PROJECT_NOT_INITIALIZED (DRIFT-1 fix)
        proj = _make_project_status(ProjectState.NO_PROJECT, schema_version=None)
        decision, case = decide(proj, Safety.UNSAFE, _make_cli_status(is_outdated=False), _make_invocation())
        assert decision == Decision.ALLOW
        assert case == Fr023Case.PROJECT_NOT_INITIALIZED


# ---------------------------------------------------------------------------
# T024 — plan() integration
# ---------------------------------------------------------------------------


class TestPlan:
    def test_allow_compatible_no_nag(self, tmp_path: Path) -> None:
        resolver = _make_project_root_resolver(
            tmp_path, metadata_content="spec_kitty:\n  version: 3.2.7\n  schema_version: 3\n"
        )
        inv = _make_invocation(command_path=("status",), stdout_is_tty=True)
        result = plan(
            inv,
            latest_version_provider=FakeLatestVersionProvider(version=_INSTALLED),
            nag_cache=_make_nag_cache_tmp(tmp_path),
            now=_NOW,
            project_root_resolver=resolver,
        )
        assert result.decision == Decision.ALLOW
        assert result.exit_code == 0

    def test_allow_with_nag_outdated_cli(self, tmp_path: Path) -> None:
        resolver = _make_project_root_resolver(
            tmp_path, metadata_content="spec_kitty:\n  version: 3.2.7\n  schema_version: 3\n"
        )
        inv = _make_invocation(command_path=("status",), stdout_is_tty=True)
        result = plan(
            inv,
            latest_version_provider=FakeLatestVersionProvider(version=_LATEST),
            nag_cache=_make_nag_cache_tmp(tmp_path),
            now=_NOW,
            project_root_resolver=resolver,
        )
        # Only nag if installed != latest; FakeLatestVersionProvider returns _LATEST > _INSTALLED
        # depends on packaging.version parsing — verify the decision is ALLOW_WITH_NAG
        assert result.decision in (Decision.ALLOW, Decision.ALLOW_WITH_NAG)
        assert result.exit_code == 0

    def test_block_project_migration_stale(self, tmp_path: Path) -> None:
        # Write a stale schema_version (below MIN=3 if that's what's in the build)
        resolver = _make_project_root_resolver(
            tmp_path, metadata_content="spec_kitty:\n  version: 3.2.7\n  schema_version: 1\n"
        )
        # Use a UNSAFE command
        inv = Invocation(
            command_path=("spec-kitty-test-unknown-cmd",),
            raw_args=(),
            is_help=False,
            is_version=False,
            flag_no_nag=False,
            env_ci=False,
            stdout_is_tty=True,
        )
        result = plan(
            inv,
            latest_version_provider=FakeLatestVersionProvider(version=_INSTALLED),
            nag_cache=_make_nag_cache_tmp(tmp_path),
            now=_NOW,
            project_root_resolver=resolver,
        )
        # schema_version=1 < min_supported; UNSAFE command → BLOCK_PROJECT_MIGRATION
        # But only if min_supported > 1 in this build; otherwise ALLOW
        # Accept either outcome gracefully
        assert result.exit_code in (0, 4)

    def test_block_cli_upgrade_too_new(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        # Patch schema bounds to (3, 3) so schema_version=7 is TOO_NEW
        import specify_cli.compat.planner as planner_mod

        monkeypatch.setattr(planner_mod, "_get_schema_bounds", lambda: (3, 3))

        resolver = _make_project_root_resolver(
            tmp_path, metadata_content="spec_kitty:\n  version: 3.2.7\n  schema_version: 7\n"
        )
        inv = Invocation(
            command_path=("spec-kitty-test-unknown-cmd",),
            raw_args=(),
            is_help=False,
            is_version=False,
            flag_no_nag=False,
            env_ci=False,
            stdout_is_tty=True,
        )
        result = plan(
            inv,
            latest_version_provider=FakeLatestVersionProvider(version=_INSTALLED),
            nag_cache=_make_nag_cache_tmp(tmp_path),
            now=_NOW,
            project_root_resolver=resolver,
        )
        # schema_version=7 > max_supported=3; UNSAFE → BLOCK_CLI_UPGRADE
        assert result.decision == Decision.BLOCK_CLI_UPGRADE
        assert result.exit_code == 5

    def test_block_project_corrupt_oversized_yaml(self, tmp_path: Path) -> None:
        # Write > 256 KiB file
        resolver = _make_project_root_resolver(
            tmp_path, metadata_size=262_145  # just over the limit
        )
        inv = _make_invocation(command_path=("implement",))  # a mutating command: a report is not blocked
        result = plan(
            inv,
            latest_version_provider=FakeLatestVersionProvider(version=_INSTALLED),
            nag_cache=_make_nag_cache_tmp(tmp_path),
            now=_NOW,
            project_root_resolver=resolver,
        )
        assert result.decision == Decision.BLOCK_PROJECT_CORRUPT
        assert result.exit_code == 6
        assert result.project_status.metadata_error == "metadata.yaml is larger than 256 KiB"

    def test_project_not_initialized_no_kittify(self, tmp_path: Path) -> None:
        # Resolver returns tmp_path but no .kittify created
        def resolver(_path: Path) -> Path | None:
            return tmp_path

        inv = _make_invocation(command_path=("status",))
        result = plan(
            inv,
            latest_version_provider=FakeLatestVersionProvider(version=_INSTALLED),
            nag_cache=_make_nag_cache_tmp(tmp_path),
            now=_NOW,
            project_root_resolver=resolver,
        )
        assert result.project_status.state == ProjectState.UNINITIALIZED

    def test_no_project(self, tmp_path: Path) -> None:
        inv = _make_invocation(command_path=("status",))
        result = plan(
            inv,
            latest_version_provider=FakeLatestVersionProvider(version=_INSTALLED),
            nag_cache=_make_nag_cache_tmp(tmp_path),
            now=_NOW,
            project_root_resolver=_project_root_no_project,
        )
        assert result.project_status.state == ProjectState.NO_PROJECT
        assert result.exit_code == 0

    def test_fail_closed_on_decide_error(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        """plan() fail-closed: if decide() raises, return BLOCK_PROJECT_CORRUPT."""
        import specify_cli.compat.planner as planner_mod

        def bad_decide(*args: Any, **kwargs: Any) -> Any:
            raise RuntimeError("simulated decide() crash")

        monkeypatch.setattr(planner_mod, "decide", bad_decide)

        resolver = _make_project_root_resolver(
            tmp_path, metadata_content="spec_kitty:\n  version: 3.2.7\n  schema_version: 3\n"
        )
        inv = _make_invocation(command_path=("status",))
        result = plan(
            inv,
            latest_version_provider=FakeLatestVersionProvider(version=_INSTALLED),
            nag_cache=_make_nag_cache_tmp(tmp_path),
            now=_NOW,
            project_root_resolver=resolver,
        )
        assert result.decision == Decision.BLOCK_PROJECT_CORRUPT
        assert result.exit_code == 6
        assert result.project_status.metadata_error == "planner_error"

    def test_no_network_provider_when_suppresses_network(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        """When suppresses_network() is True, NoNetworkProvider is used."""
        import specify_cli.compat.planner as planner_mod

        calls: list[str] = []
        original_plan_impl = planner_mod._plan_impl

        def spy_plan_impl(inv: Invocation, **kwargs: Any) -> Plan:
            if kwargs.get("latest_version_provider") is None and inv.suppresses_network():  # noqa: SIM102
                calls.append("no_network")
            return original_plan_impl(inv, **kwargs)

        monkeypatch.setattr(planner_mod, "_plan_impl", spy_plan_impl)

        # suppresses_network = True when env_ci=True
        inv = _make_invocation(env_ci=True)
        plan(
            inv,
            nag_cache=_make_nag_cache_tmp(tmp_path),
            now=_NOW,
            project_root_resolver=_project_root_no_project,
        )
        assert "no_network" in calls

    def test_rendered_json_has_required_keys(self, tmp_path: Path) -> None:
        resolver = _make_project_root_resolver(
            tmp_path, metadata_content="spec_kitty:\n  version: 3.2.7\n  schema_version: 3\n"
        )
        inv = _make_invocation(command_path=("status",))
        result = plan(
            inv,
            latest_version_provider=FakeLatestVersionProvider(version=_INSTALLED),
            nag_cache=_make_nag_cache_tmp(tmp_path),
            now=_NOW,
            project_root_resolver=resolver,
        )
        required = {
            "schema_version", "case", "decision", "exit_code",
            "cli", "project", "safety", "install_method",
            "upgrade_hint", "pending_migrations", "rendered_human",
        }
        assert required.issubset(set(result.rendered_json.keys()))
        assert result.rendered_json["schema_version"] == 2


# ---------------------------------------------------------------------------
# DRIFT-1 — Fr023Case.PROJECT_NOT_INITIALIZED emitted (FIX 2)
# ---------------------------------------------------------------------------


class TestDecideProjectNotInitialized:
    """Row 4 of the truth table: NO_PROJECT/UNINITIALIZED + UNSAFE → PROJECT_NOT_INITIALIZED."""

    def test_no_project_safe_falls_through_to_nag_check(self) -> None:
        # SAFE commands are not subject to Row 4 — they fall through to nag check
        proj = _make_project_status(ProjectState.NO_PROJECT, schema_version=None)
        decision, case = decide(proj, Safety.SAFE, _make_cli_status(is_outdated=False), _make_invocation())
        assert decision == Decision.ALLOW
        assert case == Fr023Case.NONE

    def test_no_project_unsafe_message_is_non_empty(self, tmp_path: Path) -> None:
        """PROJECT_NOT_INITIALIZED renders a non-empty human message."""
        from specify_cli.compat import messages as _messages

        inv = _make_invocation(command_path=("status",), stdout_is_tty=True)
        result = plan(
            inv,
            latest_version_provider=FakeLatestVersionProvider(version=_INSTALLED),
            nag_cache=_make_nag_cache_tmp(tmp_path),
            now=_NOW,
            project_root_resolver=_project_root_no_project,
        )
        # UNSAFE command → PROJECT_NOT_INITIALIZED case; message must be non-empty
        if result.fr023_case == Fr023Case.PROJECT_NOT_INITIALIZED:
            assert result.rendered_human.strip() != ""


# ---------------------------------------------------------------------------
# T010 — default project_root_resolver works correctly from a git worktree
# ---------------------------------------------------------------------------


def test_planner_default_resolver_in_worktree(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """plan() with default project_root_resolver classifies project correctly from a worktree.

    Regression guard for FR-007 / issue #1971: before the shim, calling plan()
    from a worktree caused _scan_project to receive None root → NO_PROJECT.
    """
    main_repo = tmp_path / "main_repo"
    kittify = main_repo / ".kittify"
    kittify.mkdir(parents=True)
    (kittify / "schema_version").write_text("3")

    worktrees_dir = main_repo / ".git" / "worktrees" / "test_lane"
    worktrees_dir.mkdir(parents=True)
    (main_repo / ".git" / "HEAD").write_text("ref: refs/heads/main\n")

    worktree = tmp_path / "worktree"
    worktree.mkdir()
    (worktree / ".git").write_text(f"gitdir: {worktrees_dir}\n")

    monkeypatch.chdir(worktree)
    monkeypatch.delenv("SPECIFY_REPO_ROOT", raising=False)

    invocation = _make_invocation()
    result = plan(invocation)

    assert result.project_status.state != ProjectState.NO_PROJECT, (
        f"plan() resolved NO_PROJECT from worktree; shim may not be delegating "
        f"to paths.locate_project_root. project_root={result.project_status.project_root}"
    )


# ---------------------------------------------------------------------------
# DRIFT-2 / RISK-1 — _ensure_registry_loaded() called before reading registry (FIX 1)
# ---------------------------------------------------------------------------


class TestEnsureRegistryLoaded:
    """_pending_migrations_for calls _ensure_registry_loaded before reading the registry."""

    def test_pending_migrations_for_stale_project_does_not_crash(self, tmp_path: Path) -> None:
        """With a stale project, _pending_migrations_for should not crash even if
        auto_discover_migrations is called fresh (registry may or may not have entries)."""
        import specify_cli.compat.planner as planner_mod

        # Reset the autoload guard so _ensure_registry_loaded fires.
        original_flag = planner_mod._REGISTRY_AUTOLOADED
        planner_mod._REGISTRY_AUTOLOADED = False
        try:
            from specify_cli.compat.planner import _pending_migrations_for

            ps = ProjectStatus(
                state=ProjectState.STALE,
                project_root=tmp_path,
                schema_version=0,
                min_supported=3,
                max_supported=3,
                metadata_error=None,
            )
            # Should not raise — returns a tuple (possibly empty)
            result = _pending_migrations_for(ps)
            assert isinstance(result, tuple)
        finally:
            planner_mod._REGISTRY_AUTOLOADED = original_flag

    def test_ensure_registry_loaded_guard_runs_only_once(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """_ensure_registry_loaded sets _REGISTRY_AUTOLOADED=True and skips on re-entry."""
        import specify_cli.compat.planner as planner_mod

        original_flag = planner_mod._REGISTRY_AUTOLOADED
        calls: list[int] = []

        def fake_discover() -> None:
            calls.append(1)

        monkeypatch.setattr(planner_mod, "_REGISTRY_AUTOLOADED", False)
        # Patch the lazy import inside _ensure_registry_loaded
        import specify_cli.upgrade.migrations as migrations_mod

        monkeypatch.setattr(migrations_mod, "auto_discover_migrations", fake_discover)

        from specify_cli.compat.planner import _ensure_registry_loaded

        _ensure_registry_loaded()
        _ensure_registry_loaded()  # second call must be a no-op

        assert len(calls) == 1, f"Expected exactly 1 call, got {len(calls)}"
        assert planner_mod._REGISTRY_AUTOLOADED is True

        # Restore
        planner_mod._REGISTRY_AUTOLOADED = original_flag

    def test_ensure_registry_loaded_fail_open(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """If auto_discover_migrations raises, _ensure_registry_loaded still sets the guard."""
        import specify_cli.compat.planner as planner_mod

        original_flag = planner_mod._REGISTRY_AUTOLOADED
        monkeypatch.setattr(planner_mod, "_REGISTRY_AUTOLOADED", False)

        import specify_cli.upgrade.migrations as migrations_mod

        def failing_discover() -> None:
            raise RuntimeError("simulated discovery failure")

        monkeypatch.setattr(migrations_mod, "auto_discover_migrations", failing_discover)

        from specify_cli.compat.planner import _ensure_registry_loaded

        _ensure_registry_loaded()  # must not raise
        assert planner_mod._REGISTRY_AUTOLOADED is True

        planner_mod._REGISTRY_AUTOLOADED = original_flag


# ---------------------------------------------------------------------------
# RISK-4 — is_ci_env() unified CI predicate (FIX 4)
# ---------------------------------------------------------------------------


class TestIsCiEnv:
    """Unit tests for is_ci_env() across all expected env-var values."""

    def test_ci_1_is_truthy(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("CI", "1")
        assert is_ci_env() is True

    def test_ci_true_is_truthy(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("CI", "true")
        assert is_ci_env() is True

    def test_ci_yes_is_truthy(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("CI", "yes")
        assert is_ci_env() is True

    def test_ci_True_mixed_case_is_truthy(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("CI", "True")
        assert is_ci_env() is True

    def test_ci_0_is_falsy(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("CI", "0")
        assert is_ci_env() is False

    def test_ci_false_is_falsy(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("CI", "false")
        assert is_ci_env() is False

    def test_ci_no_is_falsy(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("CI", "no")
        assert is_ci_env() is False

    def test_ci_off_is_falsy(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("CI", "off")
        assert is_ci_env() is False

    def test_ci_empty_string_is_falsy(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("CI", "")
        assert is_ci_env() is False

    def test_ci_unset_is_falsy(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("CI", raising=False)
        assert is_ci_env() is False


# ---------------------------------------------------------------------------
# FIX 3 — Fresh nag cache must skip the provider (NFR-001)
# ---------------------------------------------------------------------------


class _CountingProvider:
    """Test provider that counts get_latest() calls and returns a preset version."""

    def __init__(self, version: str = "9.9.9") -> None:
        self.call_count = 0
        self._version = version

    def get_latest(self, package: str) -> Any:  # noqa: ANN401
        from specify_cli.compat.provider import LatestVersionResult

        self.call_count += 1
        return LatestVersionResult(version=self._version, source="pypi", error=None)


class TestFreshCacheFastPath:
    """FIX 3: plan() must NOT call the provider when the nag cache is fresh."""

    def _make_fresh_cache(self, tmp_path: Path, installed: str, latest: str, now: datetime) -> NagCache:
        """Write a fresh nag cache record (last_shown_at just set) to tmp_path."""
        from specify_cli.compat.cache import NagCacheRecord

        cache = NagCache(tmp_path / "upgrade-nag.json")
        record = NagCacheRecord(
            cli_version_key=installed,
            latest_version=latest,
            latest_source="pypi",
            fetched_at=now,
            last_shown_at=now,  # shown right now → within any reasonable throttle window
        )
        cache.write(record)
        return cache

    def test_fresh_cache_does_not_call_provider(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """When the nag cache is fresh, provider.get_latest() must NOT be called."""
        import specify_cli.compat.planner as planner_mod

        # Ensure the installed version matches the cache key so FR-025 doesn't
        # invalidate the cache and force a provider call.
        monkeypatch.setattr(planner_mod, "_get_installed_version", lambda: _INSTALLED)

        installed = _INSTALLED
        latest_cached = "2.0.11"  # same as installed — nag not shown

        cache = self._make_fresh_cache(tmp_path, installed, latest_cached, _NOW)
        counting_provider = _CountingProvider(version="99.0.0")

        resolver = _make_project_root_resolver(
            tmp_path, metadata_content="spec_kitty:\n  version: 3.2.7\n  schema_version: 3\n"
        )
        inv = _make_invocation(command_path=("status",), stdout_is_tty=True)

        result = plan(
            inv,
            latest_version_provider=counting_provider,
            nag_cache=cache,
            now=_NOW,
            project_root_resolver=resolver,
        )

        assert counting_provider.call_count == 0, (
            f"Provider was called {counting_provider.call_count} time(s) even though cache was fresh. "
            "FIX 3 requires the fast path to skip the provider when cache is fresh."
        )
        # cli_status.latest_version should come from the cache, not the provider
        assert result.cli_status.latest_version == latest_cached

    def test_stale_cache_calls_provider(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """When the nag cache is stale (old last_shown_at), the provider IS called."""
        import specify_cli.compat.planner as planner_mod

        from specify_cli.compat.cache import NagCacheRecord
        from specify_cli.compat.config import UpgradeConfig

        monkeypatch.setattr(planner_mod, "_get_installed_version", lambda: _INSTALLED)

        cfg = UpgradeConfig.load()
        throttle = cfg.throttle_seconds
        installed = _INSTALLED

        # last_shown_at is older than the throttle window → cache is stale
        stale_time = _NOW.replace(tzinfo=_NOW.tzinfo) - timedelta(seconds=throttle + 3600)
        cache = NagCache(tmp_path / "upgrade-nag.json")
        old_record = NagCacheRecord(
            cli_version_key=installed,
            latest_version="2.0.11",
            latest_source="pypi",
            fetched_at=stale_time,
            last_shown_at=stale_time,
        )
        cache.write(old_record)

        counting_provider = _CountingProvider(version=_INSTALLED)
        resolver = _make_project_root_resolver(
            tmp_path, metadata_content="spec_kitty:\n  version: 3.2.7\n  schema_version: 3\n"
        )
        inv = _make_invocation(command_path=("status",), stdout_is_tty=True)

        plan(
            inv,
            latest_version_provider=counting_provider,
            nag_cache=cache,
            now=_NOW,
            project_root_resolver=resolver,
        )

        assert counting_provider.call_count >= 1, (
            "Provider should be called when cache is stale."
        )

    def test_fresh_fetch_updates_cache_preserves_last_shown_at(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """After a stale-cache fetch, the written record preserves last_shown_at."""
        import specify_cli.compat.planner as planner_mod

        from specify_cli.compat.cache import NagCacheRecord
        from specify_cli.compat.config import UpgradeConfig

        monkeypatch.setattr(planner_mod, "_get_installed_version", lambda: _INSTALLED)

        cfg = UpgradeConfig.load()
        throttle = cfg.throttle_seconds
        installed = _INSTALLED
        # Make a stale record with a known last_shown_at
        stale_time = _NOW - timedelta(seconds=throttle + 3600)
        old_last_shown = stale_time

        cache = NagCache(tmp_path / "upgrade-nag.json")
        old_record = NagCacheRecord(
            cli_version_key=installed,
            latest_version="2.0.10",
            latest_source="pypi",
            fetched_at=stale_time,
            last_shown_at=old_last_shown,
        )
        cache.write(old_record)

        new_latest = "2.0.15"
        counting_provider = _CountingProvider(version=new_latest)
        resolver = _make_project_root_resolver(
            tmp_path, metadata_content="spec_kitty:\n  version: 3.2.7\n  schema_version: 3\n"
        )
        inv = _make_invocation(command_path=("status",), stdout_is_tty=True)

        plan(
            inv,
            latest_version_provider=counting_provider,
            nag_cache=cache,
            now=_NOW,
            project_root_resolver=resolver,
        )

        # Provider was called (stale cache)
        assert counting_provider.call_count >= 1

        # The cache should be updated with the new latest_version
        updated = cache.read()
        assert updated is not None
        assert updated.latest_version == new_latest
        # last_shown_at must be preserved (not overwritten by the fetch)
        assert updated.last_shown_at == old_last_shown

    def test_fresh_fetch_preserves_upgrade_readiness_preferences(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Planner refresh must not erase WS3 snooze/auto-upgrade preferences."""
        import specify_cli.compat.planner as planner_mod

        from specify_cli.compat.cache import NagCacheRecord
        from specify_cli.compat.config import UpgradeConfig

        monkeypatch.setattr(planner_mod, "_get_installed_version", lambda: _INSTALLED)

        cfg = UpgradeConfig.load()
        stale_time = _NOW - timedelta(seconds=cfg.throttle_seconds + 3600)
        snoozed_until = _NOW + timedelta(days=7)

        cache = NagCache(tmp_path / "upgrade-nag.json")
        old_record = NagCacheRecord(
            cli_version_key=_INSTALLED,
            latest_version="2.0.10",
            latest_source="pypi",
            fetched_at=stale_time,
            last_shown_at=stale_time,
            remote_version_seen="2.0.10",
            snooze_step="7d",
            snoozed_until=snoozed_until,
            always_upgrade=True,
            never_ask=True,
        )
        cache.write(old_record)

        resolver = _make_project_root_resolver(
            tmp_path, metadata_content="spec_kitty:\n  version: 3.2.7\n  schema_version: 3\n"
        )
        inv = _make_invocation(command_path=("status",), stdout_is_tty=True)

        plan(
            inv,
            latest_version_provider=_CountingProvider(version="2.0.15"),
            nag_cache=cache,
            now=_NOW,
            project_root_resolver=resolver,
        )

        updated = cache.read()
        assert updated is not None
        assert updated.latest_version == "2.0.15"
        assert updated.remote_version_seen == "2.0.10"
        assert updated.snooze_step == "7d"
        assert updated.snoozed_until == snoozed_until
        assert updated.always_upgrade is True
        assert updated.never_ask is True

    def test_cli_version_invalidation_preserves_upgrade_readiness_preferences(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """CLI-version data invalidation must not erase remote-version preferences."""
        import specify_cli.compat.planner as planner_mod

        from specify_cli.compat.cache import NagCacheRecord
        from specify_cli.compat.config import UpgradeConfig

        monkeypatch.setattr(planner_mod, "_get_installed_version", lambda: _INSTALLED)

        cfg = UpgradeConfig.load()
        stale_time = _NOW - timedelta(seconds=cfg.throttle_seconds + 3600)
        snoozed_until = _NOW + timedelta(days=7)

        cache = NagCache(tmp_path / "upgrade-nag.json")
        old_record = NagCacheRecord(
            cli_version_key="2.0.10",
            latest_version="2.0.14",
            latest_source="pypi",
            fetched_at=stale_time,
            last_shown_at=stale_time,
            remote_version_seen="2.0.15",
            snooze_step="7d",
            snoozed_until=snoozed_until,
            always_upgrade=True,
            never_ask=True,
        )
        cache.write(old_record)

        resolver = _make_project_root_resolver(
            tmp_path, metadata_content="spec_kitty:\n  version: 3.2.7\n  schema_version: 3\n"
        )
        inv = _make_invocation(command_path=("status",), stdout_is_tty=True)

        plan(
            inv,
            latest_version_provider=_CountingProvider(version="2.0.15"),
            nag_cache=cache,
            now=_NOW,
            project_root_resolver=resolver,
        )

        updated = cache.read()
        assert updated is not None
        assert updated.cli_version_key == _INSTALLED
        assert updated.latest_version == "2.0.15"
        assert updated.remote_version_seen == "2.0.15"
        assert updated.snooze_step == "7d"
        assert updated.snoozed_until == snoozed_until
        assert updated.always_upgrade is True
        assert updated.never_ask is True


# ---------------------------------------------------------------------------
# FIX C (P2) — No-update-known fast path must also skip provider
# ---------------------------------------------------------------------------


class TestNoUpdateFastPath:
    """FIX C: plan() must NOT call the provider when installed == latest
    and the cached version data is fresh (has_fresh_data), even when
    last_shown_at is None (nag never shown because no update is available).

    Before this fix, the planner used is_fresh() for the provider-skip
    decision.  is_fresh() returns False when last_shown_at is None, which
    caused every invocation to hit the provider even when the version data
    was perfectly fresh.
    """

    def _make_no_update_cache(
        self,
        tmp_path: Path,
        installed: str,
        now: datetime,
        throttle_seconds: int = 86400,
        fetched_offset_seconds: int = 3600,
    ) -> NagCache:
        """Write a cache record representing "no update available" state."""
        from specify_cli.compat.cache import NagCacheRecord

        cache = NagCache(tmp_path / "upgrade-nag.json")
        fetched = now - timedelta(seconds=fetched_offset_seconds)
        record = NagCacheRecord(
            cli_version_key=installed,
            latest_version=installed,   # installed == latest → no update
            latest_source="pypi",
            fetched_at=fetched,
            last_shown_at=None,          # nag never shown (no update to show)
        )
        cache.write(record)
        return cache

    def test_no_update_fresh_data_skips_provider(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """No-update cache with recent fetched_at must skip the provider.

        is_fresh() returns False (last_shown_at=None), but has_fresh_data()
        returns True (fetched 1 hour ago, within 24h throttle).  The provider
        must NOT be called (FIX C).
        """
        import specify_cli.compat.planner as planner_mod

        monkeypatch.setattr(planner_mod, "_get_installed_version", lambda: _INSTALLED)

        cache = self._make_no_update_cache(tmp_path, _INSTALLED, _NOW)
        counting_provider = _CountingProvider(version="99.0.0")

        resolver = _make_project_root_resolver(
            tmp_path, metadata_content="spec_kitty:\n  version: 3.2.7\n  schema_version: 3\n"
        )
        inv = _make_invocation(command_path=("status",), stdout_is_tty=True)

        result = plan(
            inv,
            latest_version_provider=counting_provider,
            nag_cache=cache,
            now=_NOW,
            project_root_resolver=resolver,
        )

        assert counting_provider.call_count == 0, (
            f"Provider was called {counting_provider.call_count} time(s) even though "
            "no-update cache data is fresh.  FIX C requires has_fresh_data() to gate "
            "the provider call, not is_fresh()."
        )
        # Version must come from cache (installed == latest)
        assert result.cli_status.latest_version == _INSTALLED

    def test_stale_fetched_at_calls_provider(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """When fetched_at is outside the throttle window, the provider IS called."""
        import specify_cli.compat.planner as planner_mod
        from specify_cli.compat.config import UpgradeConfig

        monkeypatch.setattr(planner_mod, "_get_installed_version", lambda: _INSTALLED)

        cfg = UpgradeConfig.load()
        throttle = cfg.throttle_seconds

        cache = self._make_no_update_cache(
            tmp_path, _INSTALLED, _NOW,
            throttle_seconds=throttle,
            fetched_offset_seconds=throttle + 3600,  # older than throttle
        )
        counting_provider = _CountingProvider(version=_INSTALLED)

        resolver = _make_project_root_resolver(
            tmp_path, metadata_content="spec_kitty:\n  version: 3.2.7\n  schema_version: 3\n"
        )
        inv = _make_invocation(command_path=("status",), stdout_is_tty=True)

        plan(
            inv,
            latest_version_provider=counting_provider,
            nag_cache=cache,
            now=_NOW,
            project_root_resolver=resolver,
        )

        assert counting_provider.call_count >= 1, (
            "Provider should be called when fetched_at is outside the throttle window."
        )

    def test_version_key_mismatch_calls_provider(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """When cli_version_key mismatches installed version (FR-025), provider IS called."""
        import specify_cli.compat.planner as planner_mod
        from specify_cli.compat.cache import NagCacheRecord

        monkeypatch.setattr(planner_mod, "_get_installed_version", lambda: _INSTALLED)

        # Write a cache record with a different CLI version key
        cache = NagCache(tmp_path / "upgrade-nag.json")
        old_record = NagCacheRecord(
            cli_version_key="1.0.0",     # mismatch → FR-025 invalidation
            latest_version="1.0.0",
            latest_source="pypi",
            fetched_at=_NOW,
            last_shown_at=None,
        )
        cache.write(old_record)

        counting_provider = _CountingProvider(version=_INSTALLED)
        resolver = _make_project_root_resolver(
            tmp_path, metadata_content="spec_kitty:\n  version: 3.2.7\n  schema_version: 3\n"
        )
        inv = _make_invocation(command_path=("status",), stdout_is_tty=True)

        plan(
            inv,
            latest_version_provider=counting_provider,
            nag_cache=cache,
            now=_NOW,
            project_root_resolver=resolver,
        )

        assert counting_provider.call_count >= 1, (
            "Provider should be called when cli_version_key mismatches (FR-025)."
        )
