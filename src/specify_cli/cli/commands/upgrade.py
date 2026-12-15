"""Upgrade command implementation for Spec Kitty CLI.

This module exposes ``spec-kitty upgrade`` with the following flag surface
(C-006 — all existing flags preserved, new flags are additive):

Existing flags (preserved unchanged):
  --dry-run           Preview changes without applying.
  --force             Skip confirmation prompts.
  --target VERSION    Target version (defaults to current CLI version).
  --json              Output results as JSON (project-upgrade contract).
  --verbose / -v      Show detailed migration information.
  --no-worktrees      Skip upgrading worktrees.

New flags (WP09):
  --cli               Restrict to CLI guidance only (FR-014).  Works outside
                      any project; skip project-side flow entirely.
  --project           Restrict to current-project compat + migrations (FR-015).
                      Errors when invoked outside a project.
  --yes / -y          Non-interactive confirmation; alias for --force (FR-017).
                      Upgrade never runs the mission-state repair; use
                      `spec-kitty doctor mission-state --fix`.
  --no-nag            Suppress upgrade-nag output explicitly.

Mutual exclusion:
  --cli + --project together → exit 2 (BLOCK_INCOMPATIBLE_FLAGS).

JSON contract (--json with --cli or --project):
  Emits the compat-planner contract from
  ``src/specify_cli/compat/compat-planner.json`` (schema_version: 2, #8143).  See R-09.

Exit codes (R-08):
  0  ALLOW / ALLOW_WITH_NAG / a completed ``--dry-run`` preview
  1  BLOCK_UPGRADE_FLOOR (project below the upgrade floor), previews included
  2  BLOCK_INCOMPATIBLE_FLAGS (--cli + --project)
  4  BLOCK_PROJECT_MIGRATION
  5  BLOCK_CLI_UPGRADE (project too new — not overridable by --yes)
  6  BLOCK_PROJECT_CORRUPT

See also: docs/guides/how-to/installation/install-and-upgrade.md
"""

from __future__ import annotations

import functools
import json
import os
import subprocess
import sys
from collections.abc import Iterator, Sequence
from contextlib import contextmanager, suppress
from dataclasses import dataclass
from kernel.clock import now_utc
from pathlib import Path
from typing import TYPE_CHECKING, Annotated, Any

import typer

if TYPE_CHECKING:
    from specify_cli.migration.schema_version import SchemaStampChange
    from specify_cli.upgrade.assessment import PreparedUpgradeRepairs
    from specify_cli.tool_surface.operations import FileState
    from specify_cli.tool_surface.repair import DriftPolicySummary
    from specify_cli.upgrade.migrations.base import BaseMigration
    from specify_cli.upgrade.floor import UpgradeTargetRefusal
from rich.markup import escape
from rich.panel import Panel
from rich.table import Table

from charter.resolution import GitCommonDirUnavailableError
from specify_cli.cli.click_context import current_click_context
from specify_cli.cli.console import console
from specify_cli.cli.helpers import show_banner
from specify_cli.cli.commands._confirm import safe_confirm
from specify_cli.cli.commands._teamspace_mission_state_gate import (
    report_teamspace_mission_state_blockers,
)
from specify_cli.core.constants import WORKTREES_DIR
from specify_cli.core.env import is_truthy
from specify_cli.core.version_compare import is_version_newer
from specify_cli.git.commit_helpers import SafeCommitRecoveryFailed
from specify_cli.gitignore_manager import GitignorePathError
from specify_cli.upgrade import autocommit
from specify_cli.upgrade.autocommit import (
    capture_upgrade_baseline,
    should_auto_commit,
    should_auto_commit_for_worktree,
)
from specify_cli.upgrade.outcome import (
    SUCCESS_KINDS,
    MergeDriverConfigState,
    MissionStateReportOutcome,
    SurfaceRepairReport,
    UpgradeFailureReason,
    UpgradeOutcome,
    UpgradeOutcomeKind,
)
from specify_cli.upgrade.checkout_guard import upgrade_checkout_refusal
from specify_cli.upgrade.ledger import MigrationLedgerLockTimeoutError
from specify_cli.upgrade.runner import RepositoryProbe, UpgradeResult, migration_skipped_outside_repository, sequenced_predecessors
from specify_cli.upgrade.version_stamp_boundary import version_stamp_boundary
from specify_cli.upgrade.worktree_selection import (
    DispositionAction,
    UnknownWorktreeError,
    WorktreeDisposition,
    WorktreeOutcome,
    SelectionMode,
    WorktreeRunResult,
    WorktreeSelection,
    validate_named,
    initial_results,
    worktree_dispositions,
)


_PROJECT_COMPAT_CHECK_COMMAND = ("__project_compat_check__",)

_LEFT_UNCOMMITTED_MESSAGE = "[yellow]⚠ Changes were left uncommitted (auto_commit is disabled) — commit them yourself.[/yellow]"

# Rich style of the closing line, by outcome kind. A completed dry run that applied
# migrations uses ``_DRY_RUN_CLOSING_STYLE`` instead: nothing was applied.
_CLOSING_STYLES: dict[UpgradeOutcomeKind, str] = {
    UpgradeOutcomeKind.APPLIED: "bold green",
    UpgradeOutcomeKind.NO_OP: "green",
    UpgradeOutcomeKind.DRIFT_UNRESOLVED: "bold red",
    UpgradeOutcomeKind.FAILED: "bold red",
}
_DRY_RUN_CLOSING_STYLE = "bold yellow"
_REPAIR_OK_OUTCOMES = frozenset({"applied", "skipped"})
_WARNINGS_HEADER = "[yellow]Warnings:[/yellow]"
_ERRORS_HEADER = "[red]Errors:[/red]"
_MANUAL_REVIEW_HEADER = "[yellow]Manual review required:[/yellow]"
_REPAIR_NOT_PREPARED_MESSAGE = "Tool-surface repair was not prepared; re-run 'spec-kitty upgrade'."
_AUTO_COMMITTED_LINE = "[cyan]→ Auto-committed upgrade changes ({count} files)[/cyan]"
_AUTO_COMMITTED_UNLISTED_LINE = "[cyan]→ Auto-committed upgrade changes[/cyan]"
_COMMAND_SKILL_RENAME_MIGRATION_ID = "4.0.0rc8_command_skill_hyphen_names"
_ANTIGRAVITY_MIGRATION_ID = "4.0.0rc8_retire_antigravity_workflows"
_ARCHIVED_PREFIX = "Archived "
_ANTIGRAVITY_WORKFLOWS_PREFIX = ".agent/workflows/"
#: FR-006: the one line naming the new command-skill invocation after the #6475 rename.
_COMMAND_SKILL_RENAME_NOTICE = (
    "Command skills are now named spec-kitty-<command> (for example `{codex}` in Codex, `{slash}` in Vibe, Letta and Antigravity, `{pi}` in Pi)."
)
_LEGACY_COMMAND_REPORT_KINDS = frozenset({"legacy_removed", "legacy_kept"})
_WORKTREES_SKIPPED_LINE = "Worktrees: skipped (--no-worktrees)"
_WORKTREE_OPTIONS_CONFLICT = "--no-worktrees cannot be combined with --include-worktree or --all-worktrees (conflicting options)"
_WORKTREE_OPTIONS_WITH_CLI = "--include-worktree and --all-worktrees cannot be combined with --cli (conflicting options)"

# #7173 (FR-010): ``--plan-json`` reports the worktree selection and each
# ``.worktrees/`` entry as ``info`` diagnostics, the one extensible array of the
# frozen ``upgrade-plan`` schema (schema_version 1), so the document stays valid.
_DIAG_WORKTREE_SELECTION = "WORKTREE_SELECTION"
_DIAG_WORKTREE_SELECTED = "WORKTREE_SELECTED"
_DIAG_WORKTREE_SKIPPED_MISSION = "WORKTREE_SKIPPED_MISSION"
_DIAG_WORKTREE_SKIPPED_NOT_SELECTED = "WORKTREE_SKIPPED_NOT_SELECTED"
_DISPOSITION_DIAGNOSTIC_CODES = {
    DispositionAction.UPGRADE: _DIAG_WORKTREE_SELECTED,
    DispositionAction.SKIP_MISSION: _DIAG_WORKTREE_SKIPPED_MISSION,
    DispositionAction.SKIP_NOT_SELECTED: _DIAG_WORKTREE_SKIPPED_NOT_SELECTED,
}


def command_skill_rename_notice() -> str:
    """The new-invocation notice, with each token from the naming authority (FR-006)."""
    from specify_cli.skills.command_skill_names import skill_invocation_token

    def token(agent: str) -> str:
        return skill_invocation_token(agent, "specify", is_skill_agent=True)

    return _COMMAND_SKILL_RENAME_NOTICE.format(codex=token("codex"), slash=token("vibe"), pi=token("pi"))


def _rename_migration_ran(result: UpgradeResult) -> bool:
    """True when this (real) run's rename migration retired or installed command skills,
    or the Antigravity migration found legacy workflow files (FR-006: an Antigravity-only
    project has no dotted skill for the rename migration to touch)."""
    if result.dry_run:
        return False
    migration_result = result.migration_results.get(_COMMAND_SKILL_RENAME_MIGRATION_ID)
    if migration_result is not None and migration_result.success and (migration_result.changes_made or migration_result.preserved_paths):
        return True
    return _antigravity_workflows_retired(result)


def _antigravity_workflows_retired(result: UpgradeResult) -> bool:
    """True when the Antigravity migration archived, or kept, a legacy ``.agent/workflows`` file."""
    migration_result = result.migration_results.get(_ANTIGRAVITY_MIGRATION_ID)
    if migration_result is None or not migration_result.success:
        return False
    archived = any(change.startswith(_ARCHIVED_PREFIX) for change in migration_result.changes_made)
    kept = any(path.startswith(_ANTIGRAVITY_WORKFLOWS_PREFIX) for path in migration_result.preserved_paths)
    return archived or kept


def _collect_manual_review_paths(migration_results: dict[str, object]) -> list[str]:
    """Return sorted preserved/archive paths that require operator review."""
    manual_review_paths: set[str] = set()
    for result in migration_results.values():
        if not getattr(result, "manual_review_required", False):
            continue
        manual_review_paths.update(getattr(result, "preserved_paths", []))
    return sorted(manual_review_paths)


# ---------------------------------------------------------------------------
# T035 — --cli mode helper
# ---------------------------------------------------------------------------


def _render_ledger_lock_refusal(exc: MigrationLedgerLockTimeoutError, *, json_output: bool) -> None:
    """Render the refusal (the command then exits 1) when the migration ledger lock stayed held; the append never happened."""
    if json_output:
        print(json.dumps({"ok": False, "error": {"code": "MIGRATION_LEDGER_LOCK_TIMEOUT", "message": str(exc)}}, indent=2))
    else:
        console.print(f"[red]Refused:[/red] {escape(str(exc))}")


def _run_cli_mode(
    *,
    json_output: bool,
    dry_run: bool,
    no_nag: bool,
    latest_version_provider: object = None,
) -> None:
    """Execute the --cli mode: emit CLI guidance without touching the project.

    Builds an Invocation with command_path=("upgrade",), calls compat.plan(),
    and either prints rendered_human (default) or renders_json (--json).

    This path is project-agnostic; it succeeds even outside any Spec Kitty
    project (FR-014).

    Args:
        json_output: When True, emit JSON instead of human text.
        dry_run: Passed through to exit-code logic (dry-run → always exit 0).
        no_nag: When True, set flag_no_nag in the Invocation.
        latest_version_provider: Optional override for tests.
    """
    from specify_cli.compat.planner import Invocation, is_ci_env, plan

    raw_args: tuple[str, ...] = ("--cli",)
    if dry_run:
        raw_args = raw_args + ("--dry-run",)

    # Keep the real environment for output policy; an explicit query can fetch
    # the version even when stdout is piped or CI is set.
    invocation = Invocation(
        command_path=("upgrade",),
        raw_args=raw_args,
        is_help=False,
        is_version=False,
        flag_no_nag=no_nag,
        env_ci=is_ci_env(),
        stdout_is_tty=sys.stdout.isatty(),
    )

    kwargs: dict[str, object] = {}
    if latest_version_provider is not None:
        kwargs["latest_version_provider"] = latest_version_provider

    result = plan(invocation, read_only=True, query_latest=True, **kwargs)  # type: ignore[arg-type]

    if json_output:
        exit_code = 0 if dry_run else result.exit_code
        payload = dict(result.rendered_json)
        print(json.dumps(payload, indent=2))
        raise typer.Exit(exit_code)

    if result.rendered_human:
        print(result.rendered_human)

    raise typer.Exit(0)


# ---------------------------------------------------------------------------
# Agent-host upgrade prompt helpers
# ---------------------------------------------------------------------------


def _agent_check_payload() -> dict[str, object]:
    """Return machine-readable upgrade readiness for agent prompt preambles."""
    from specify_cli.compat import (
        Invocation,
        NagCache,
        UpgradeConfig,
        build_upgrade_hint,
        detect_runtime,
        is_ci_env,
        plan as compat_plan,
    )
    from specify_cli.compat._detect.install_method import is_safe_for_auto_upgrade
    from specify_cli.readiness.upgrade_ux import (
        ENV_UPGRADE_DISABLED,
        is_currently_snoozed,
        needs_reset,
        resolve_effective_preference,
    )

    now = now_utc()
    invocation = Invocation(
        command_path=("upgrade",),
        raw_args=("--agent-check", "--json"),
        is_help=False,
        is_version=False,
        flag_no_nag=False,
        env_ci=is_ci_env(),
        stdout_is_tty=True,
    )
    result = compat_plan(invocation, now=now)
    cli_status = result.cli_status
    install_method = detect_runtime().install_method
    latest_version = cli_status.latest_version
    hint = build_upgrade_hint(install_method, target_version=latest_version)

    payload: dict[str, object] = {
        "schema_version": 1,
        "action": "none",
        "installed_version": cli_status.installed_version,
        "latest_version": cli_status.latest_version,
        "latest_source": cli_status.latest_source,
        "install_method": str(install_method),
        "upgrade_command": hint.command,
        "upgrade_note": hint.note,
        "reason": "up_to_date",
    }

    config = UpgradeConfig.load()
    if not config.nag_enabled:
        payload["reason"] = "nag_disabled"
        return payload

    if not is_version_newer(latest_version, cli_status.installed_version):
        return payload

    if is_truthy(os.environ.get(ENV_UPGRADE_DISABLED)):
        payload["reason"] = "upgrade_disabled"
        return payload

    cache = NagCache.default()
    existing = cache.read()
    remote_version_seen = existing.remote_version_seen if existing is not None else None
    reset_anchor = needs_reset(record_remote_version=remote_version_seen, current_latest=latest_version)
    snoozed_until = None if reset_anchor or existing is None else existing.snoozed_until
    persisted_never_ask = False if reset_anchor or existing is None else existing.never_ask
    persisted_always_upgrade = False if existing is None else existing.always_upgrade

    pref = resolve_effective_preference(
        persisted_never_ask=persisted_never_ask,
        persisted_always_upgrade=persisted_always_upgrade,
    )
    if pref.disabled:
        payload["reason"] = "upgrade_disabled"
        return payload
    if pref.never_ask:
        payload["reason"] = "never_ask"
        return payload
    if is_currently_snoozed(snoozed_until=snoozed_until, now=now):
        payload["reason"] = "snoozed"
        return payload

    safe = is_safe_for_auto_upgrade(install_method)
    if pref.always_upgrade:
        payload["action"] = "auto_upgrade" if safe and hint.command is not None else "guidance"
        payload["reason"] = "always_upgrade"
        return payload

    if hint.command is None:
        payload["action"] = "guidance"
        payload["reason"] = "manual_upgrade_required"
        return payload

    payload["action"] = "prompt"
    payload["reason"] = "upgrade_available"
    return payload


def _run_agent_check(*, json_output: bool) -> None:
    payload = _agent_check_payload()
    if json_output:
        print(json.dumps(payload, indent=2))
    elif payload.get("action") != "none":
        latest = payload.get("latest_version") or "unknown"
        installed = payload.get("installed_version") or "unknown"
        print(f"Spec Kitty upgrade available: {installed} -> {latest}")
    raise typer.Exit(0)


def _record_agent_choice(
    *,
    choice_raw: str,
    latest_version: str | None,
    json_output: bool,
) -> None:
    from specify_cli import __version__
    from specify_cli.compat import NagCache, NagCacheRecord
    from specify_cli.readiness.upgrade_ux import UpgradeChoice, apply_choice, needs_reset

    try:
        choice = UpgradeChoice(choice_raw)
    except ValueError:
        payload = {"status": "error", "error": "invalid_agent_choice", "choice": choice_raw}
        print(json.dumps(payload) if json_output else "Error: invalid agent choice")
        raise typer.Exit(2) from None

    if not latest_version:
        payload = {"status": "error", "error": "missing_agent_latest"}
        print(json.dumps(payload) if json_output else "Error: --agent-latest is required")
        raise typer.Exit(2)

    now = now_utc()
    cache = NagCache.default()
    existing = cache.read()
    reset_anchor = existing is not None and needs_reset(
        record_remote_version=existing.remote_version_seen,
        current_latest=latest_version,
    )
    record_kwargs: dict[str, object] = {
        "cli_version_key": __version__,
        "latest_version": latest_version,
        "latest_source": "pypi",
        "fetched_at": now,
        "last_shown_at": now,
        "remote_version_seen": None if reset_anchor or existing is None else existing.remote_version_seen,
        "snooze_step": None if reset_anchor or existing is None else existing.snooze_step,
        "snoozed_until": None if reset_anchor or existing is None else existing.snoozed_until,
        "always_upgrade": False if existing is None else existing.always_upgrade,
        "never_ask": False if reset_anchor or existing is None else existing.never_ask,
    }
    updated = apply_choice(record_kwargs, choice=choice, current_latest=latest_version, now=now)
    cache.write(NagCacheRecord(**updated))

    payload = {"status": "recorded", "choice": choice.value, "latest_version": latest_version}
    print(json.dumps(payload, indent=2) if json_output else f"Recorded {choice.value}")
    raise typer.Exit(0)


def _dispatch_agent_flags(
    *,
    agent_check: bool,
    agent_choice: str | None,
    agent_latest: str | None,
    json_output: bool,
) -> None:
    """T018: handle the ``--agent-check``/``--agent-choice`` mux.

    Every reachable branch here raises ``typer.Exit`` (via ``_run_agent_check``
    / ``_record_agent_choice`` / the mutual-exclusion error) — this function
    only returns normally when NEITHER flag was supplied, in which case the
    caller continues the normal upgrade flow. Pure extraction; behavior
    identical to the pre-extraction inline checks.
    """
    if agent_check and agent_choice is not None:
        console.print("[red]Error:[/red] --agent-check and --agent-choice are mutually exclusive.")
        raise typer.Exit(2)
    if agent_check:
        _run_agent_check(json_output=json_output)
        return
    if agent_choice is not None:
        _record_agent_choice(
            choice_raw=agent_choice,
            latest_version=agent_latest,
            json_output=json_output,
        )
        return


# ---------------------------------------------------------------------------
# T036 — helpers for project mode (skip CLI nag in output)
# ---------------------------------------------------------------------------


def _is_in_project(project_path: Path) -> bool:
    """Return True when *project_path* appears to be a Spec Kitty project."""
    return (project_path / ".kittify").exists() or (project_path / ".specify").exists()


def _guard_project_or_fallback_to_cli(
    project_path: Path,
    *,
    project: bool,
    json_output: bool,
    dry_run: bool,
    no_nag: bool,
) -> None:
    """T019: fail fast for ``--project`` outside a project, or fall back to
    ``--cli`` guidance for the default (bare) invocation.

    Pure extraction of the pre-refactor inline guard — detection semantics are
    unchanged (#3652 stays out of scope, C-001). Returns normally only when
    *project_path* is a real Spec Kitty project; every other path raises
    ``typer.Exit`` (directly, or via ``_run_cli_mode``, which always exits).
    """
    if _is_in_project(project_path):
        return

    if project:
        # --project was explicit; surface a clear "no project" error.
        if json_output:
            print(json.dumps({"error": "Not a Spec Kitty project", "case": "project_not_initialized"}))
        else:
            console.print("[red]Error:[/red] Not a Spec Kitty project.")
            console.print("[dim]Run 'spec-kitty init' to initialize a project.[/dim]")
            console.print("[dim]Tip: use 'spec-kitty upgrade --cli' for CLI guidance outside a project.[/dim]")
        raise typer.Exit(1)

    # Default mode (bare `spec-kitty upgrade` outside any project):
    # FR-014 says this should fall through to CLI guidance behavior rather
    # than erroring. Only error when --project is explicit.
    _run_cli_mode(json_output=json_output, dry_run=dry_run, no_nag=no_nag)


def _surface_repair_payload(
    summary: DriftPolicySummary | None,
) -> dict[str, list[str]]:
    """Return a machine-readable drift-policy summary for upgrade JSON."""
    if summary is None:
        return {
            "created": [],
            "repaired": [],
            "regenerated": [],
            "drifted_overwritten": [],
            "drifted_reported": [],
            "skipped": [],
        }
    return {
        "created": [str(path) for path in summary.created],
        "repaired": [str(path) for path in summary.repaired],
        "regenerated": [str(path) for path in summary.regenerated],
        "drifted_overwritten": [str(path) for path in summary.drifted_overwritten],
        "drifted_reported": [str(path) for path in summary.drifted_reported],
        "skipped": [str(path) for path in summary.skipped],
    }


def _provision_missing_mission_type_activations(project_path: Path, *, dry_run: bool) -> list[str]:
    """Backfill a missing ``mission_type_activations`` key on upgrade.

    Fold for PR #3246 (mission ``resolution-activation-foundation-01KZ9FKG``,
    WP04): removing the config-absent implicit "all four built-ins" backfill
    made mission creation fail closed (``ActiveCharterConfigError``) whenever
    the project's activation authority lacks ``mission_type_activations``.
    Fresh ``spec-kitty init`` got a provisioner
    (:func:`specify_cli.provisioning.default_charter.provision_default_mission_type_activations`)
    but ``upgrade`` had no equivalent — the only seeder was the version-pinned
    ``3.2.0rc35_activate_builtin_mission_types`` migration, and
    ``MigrationRegistry.get_applicable``'s ``from_v < target <= to_v`` window
    never selects it for a project first initialised on rc36-rc38 (already
    past rc35) upgrading to a later target. Such projects are stranded: every
    ``mission create`` fails, even though the create-gate's own error message
    tells the operator to run ``spec-kitty upgrade``.

    WP01 (#3282): the fix above wrote into ``.kittify/config.yaml``
    unconditionally, but a pointer-based/migrated project (``config.yaml``
    carries a ``charter:`` pointer) reads activations from the pointed-at
    ``charter.yaml`` (``PackContext.from_config`` — INV-2). The write side
    was pointer-blind, so the key it wrote was never read by anything. This
    now seeds through :func:`charter.activation.compiler.provision_mission_type_activations`
    — the SAME pointer-aware writer ``spec-kitty charter generate``/``activate``
    use, which resolves the write target via
    :func:`charter.activation.pack_manager.resolve_activation_write_target` (``charter.yaml``
    for a migrated project, ``config.yaml`` for a legacy one — the identical
    authority the read side already consults). This is an intentional
    divergence from fresh ``init``, not a regression: ``init`` still seeds
    through the pointer-blind ``provision_default_mission_type_activations``
    (a freshly-initialised project has no pointer yet, so there is nothing to
    resolve), while ``upgrade`` may be healing an already-migrated project and
    must target whichever authority that project actually reads.

    Both provisioners share the same seed-read, the built-in pack's
    ``default`` preset (:func:`charter.activation.compiler.default_preset_mission_types`),
    so they can never seed a divergent activation set — only the write target
    differs, additive-only (never overwrites an authored list, including an
    authored empty ``[]``), idempotent (a second call is a no-op), and
    fail-closed when that preset is missing (``DEFAULT_PRESET_MISSING``) or the
    resolved ``charter:`` pointer is dangling/unreadable.

    Must run on every real ``upgrade`` invocation, mirroring the surface
    repair's "even when no migrations are pending" wiring (FR-001/FR-002;
    both run from the shared finalizer tail) — this exact gap is why the rc36-rc38 stranding
    survived the version-pinned migration path. Never writes during
    ``--dry-run``.

    Returns:
        A list of human-readable error messages (empty on success/no-op).
    """
    if dry_run:
        return []

    from charter.activation.compiler import DefaultPresetMissingError, provision_mission_type_activations
    from charter.activation.pack_context import ActiveCharterConfigError

    try:
        provision_mission_type_activations(project_path)
    except ActiveCharterConfigError as exc:
        return [exc.body]
    except DefaultPresetMissingError as exc:
        return [_preparation_error_text(exc)]
    return []


def _mission_type_activation_provisioning_pending(project_path: Path) -> bool:
    """Return True when a real upgrade would seed ``mission_type_activations``.

    Mirrors :func:`charter.activation.compiler.provision_mission_type_activations`'s
    additive no-op rule (FR-009 preview parity, C-WP01): the seed writes only
    when the key is *entirely absent* from the resolved write target. A
    ``--dry-run`` skips the real seed, so this predicate is how the preview
    stays honest about it.

    WP01 (#3282): keys on KEY-PRESENCE in the resolved write target itself —
    the same ``(path, data, save)`` triple
    :func:`charter.activation.pack_manager.resolve_activation_write_target` hands the
    real writer (``charter.yaml`` for a pointer/migrated project,
    ``config.yaml`` for a legacy one) — NOT on
    ``PackContext.from_config(...).activated_mission_types`` non-emptiness.
    That distinction matters: an authored empty ``mission_type_activations: []``
    resolves to an EMPTY ``activated_mission_types`` frozenset, which would
    make a non-emptiness check falsely report ``pending=True`` even though a
    real upgrade correctly leaves the deliberate empty list untouched —
    breaking authored-empty preview parity for pointer projects.

    A dangling/unreadable ``charter:`` pointer makes the resolver fail-loud
    with ``ActiveCharterConfigError`` (INV-5) — the correct contract for the
    REAL write (there is nowhere safe to seed). This PREVIEW predicate keeps
    a defined, non-crashing contract instead: it reports ``True`` (pending)
    rather than letting the exception propagate through the dry-run surface,
    or silently returning ``False`` and hiding the broken pointer from the
    operator.

    Args:
        project_path: Root of the project directory (``.kittify``'s parent).

    Returns:
        True if the seed would create the key on a real run, else False.
    """
    from charter.activation.pack_context import ActiveCharterConfigError
    from specify_cli.upgrade.migrations.base import legacy_upgrade_scope

    try:
        from charter.activation.pack_manager import resolve_activation_write_target

        # A preview of a run that has not moved anything yet: read the legacy
        # surface the migrations will act on (the upgrade-only scope, FR-017).
        with legacy_upgrade_scope(project_path):
            _target_path, data, _save = resolve_activation_write_target(project_path)
    except ActiveCharterConfigError:
        return True
    except Exception:  # noqa: BLE001 — unreadable/malformed config: do not claim a pending seed
        return False
    return "mission_type_activations" not in data


def _print_dry_run_provisioning_notice(project_path: Path, *, dry_run: bool, json_output: bool) -> None:
    """Print a human-readable preview line for the provisioning seed.

    FR-009: a ``--dry-run`` skips the real ``mission_type_activations`` seed, so
    the human preview must still say it would happen. No-ops outside dry-run and
    for the ``--json`` surface (which reports ``pending_provisioning`` instead).
    """
    if not dry_run or json_output:
        return
    if _mission_type_activation_provisioning_pending(project_path):
        console.print("[dim]Would provision missing mission_type_activations (seeded on a real upgrade).[/dim]")


def _check_project_not_too_new(
    project_path: Path,
    *,
    json_output: bool,
) -> None:
    """Exit 5 if the project schema is newer than this CLI supports.

    CHK037 / A-006: ``--yes`` and ``--force`` do NOT bypass this check.
    A too-new project cannot be migrated downward from the project side;
    the only fix is to upgrade the CLI.  The function always exits 5 on a
    too-new project regardless of ``--dry-run`` (see WP09 T036 spec).

    Args:
        project_path: Path to the current project directory.
        json_output: When True, emit a JSON error payload.
    """
    try:
        from specify_cli.migration.schema_version import MAX_SUPPORTED_SCHEMA
        from specify_cli.upgrade.floor import project_schema_too_new

        # The first leg of ``upgrade_eligibility_refusal``; it runs here, before the
        # JSON preview and the baseline capture, so ``--yes`` never reaches past it.
        schema_v = project_schema_too_new(project_path)
        if schema_v is not None:
            if json_output:
                from specify_cli.compat.planner import Invocation, plan as _plan

                inv = Invocation(
                    # This JSON describes current-project compatibility, not
                    # the safe remediation command itself.
                    command_path=_PROJECT_COMPAT_CHECK_COMMAND,
                    raw_args=("--project",),
                    is_help=False,
                    is_version=False,
                    flag_no_nag=True,
                    env_ci=False,
                    stdout_is_tty=False,
                )
                result = _plan(inv)
                print(json.dumps(result.rendered_json, indent=2))
            else:
                from specify_cli.compat._detect.runtime import detect_runtime as _detect_runtime
                from specify_cli.compat.upgrade_hint import build_upgrade_hint

                method = _detect_runtime().install_method
                hint = build_upgrade_hint(method)
                hint_str = hint.command if hint.command is not None else hint.note or "Upgrade your CLI."
                console.print(
                    f"[red]Error:[/red] This project uses Spec Kitty project schema {schema_v}, but this CLI supports up to schema {MAX_SUPPORTED_SCHEMA}."
                )
                console.print(f"[cyan]Upgrade your CLI:[/cyan] {hint_str}")
            raise typer.Exit(5)
    except typer.Exit:
        raise
    except Exception:  # noqa: BLE001 — fail-open; let the runner handle other errors
        pass


# ---------------------------------------------------------------------------
# Main upgrade command
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class _MigrationForecast:
    """What a dry run of the candidate migrations says the run would apply (#7993).

    The plan table and the confirm prompt are built from this, not from the candidate
    list: the candidates are every declared migration the ledger has not settled, and
    most of them are usually not needed on the tree in front of the run.
    """

    candidates: int
    would_apply: frozenset[str] = frozenset()
    not_needed: frozenset[str] = frozenset()
    #: The migration whose dry run failed and stopped the forecast, or ``None``.
    stopped_at: str | None = None
    #: Why no forecast could be made at all, or ``None`` when one was made.
    unavailable: str | None = None

    @property
    def count(self) -> int:
        return len(self.would_apply)

    def verdict(self, migration_id: str) -> str:
        if migration_id in self.would_apply:
            return "would apply"
        if migration_id in self.not_needed:
            return "not needed"
        if migration_id == self.stopped_at:
            return "would fail"
        return "not forecast"

    def title(self) -> str:
        if self.unavailable is not None:
            return f"Migration Plan: {self.candidates} candidates (no forecast)"
        return f"Migration Plan: {self.count} of {self.candidates} would apply"

    def prompt(self) -> str:
        if self.unavailable is not None:
            return f"Apply up to {self.candidates} migration(s)? (no forecast: {self.unavailable})"
        if self.stopped_at is not None:
            return f"Apply {self.count} migration(s)? (the forecast stopped at {self.stopped_at}, which would fail; later candidates were not checked)"
        if self.count == self.candidates:
            return f"Apply {self.count} migration(s)?"
        return f"Apply {self.count} migration(s)? ({self.candidates - self.count} of the {self.candidates} candidates are not needed on the current tree)"


def _forecast_migrations(
    project_path: Path,
    target_version: str,
    migrations: Sequence[BaseMigration],
    *,
    dry_run_result: UpgradeResult | None = None,
) -> _MigrationForecast:
    """Dry-run the main checkout's migrations: the verdicts ``upgrade --dry-run`` reports (#7993).

    The runner is the one authority for what a run applies, so the forecast asks it in
    dry-run mode (no worktree pass, nothing written) rather than counting candidates.
    ``upgrade --dry-run`` passes its own run's result, so it dry-runs only once.
    """
    from specify_cli.upgrade.runner import MigrationRunner

    if not migrations:
        return _MigrationForecast(candidates=0)
    if dry_run_result is not None:
        return _forecast_from_result(dry_run_result, candidates=len(migrations))
    try:
        # The runner never prints (it only collects warnings), so the forecast needs no console of its own.
        result = MigrationRunner(project_path).upgrade(target_version, dry_run=True, include_worktrees=False, candidates=migrations)
    except Exception as exc:  # noqa: BLE001 -- the forecast only informs the prompt; the real run reports its own failure
        return _MigrationForecast(candidates=len(migrations), unavailable=str(exc) or type(exc).__name__)
    return _forecast_from_result(result, candidates=len(migrations))


def _forecast_from_result(result: UpgradeResult, *, candidates: int) -> _MigrationForecast:
    """The forecast a dry run's result gives; ``upgrade --dry-run`` reads its own run this way."""
    settled = set(result.migrations_applied) | set(result.migrations_skipped)
    stopped_at = next((mid for mid in result.migration_results if mid not in settled), None)
    if not result.success and stopped_at is None:
        return _MigrationForecast(candidates=candidates, unavailable="; ".join(result.errors) or "the dry run failed")
    return _MigrationForecast(
        candidates=candidates,
        would_apply=frozenset(result.migrations_applied),
        not_needed=frozenset(result.migrations_skipped),
        stopped_at=stopped_at if not result.success else None,
    )


def _worktrees_also_migrated(project_path: Path, *, no_worktrees: bool) -> bool:
    """Whether the run also visits ``.worktrees/``, which the forecast does not count."""
    worktrees = project_path / WORKTREES_DIR
    return not no_worktrees and worktrees.is_dir() and any(worktrees.iterdir())


def _print_migration_plan(forecast: _MigrationForecast, migrations_needed: Sequence[BaseMigration], *, project_path: Path, no_worktrees: bool) -> None:
    """The plan table, one forecast verdict per candidate (#7993)."""
    table = Table(title=forecast.title(), show_lines=False, header_style="bold cyan")
    table.add_column("Migration", style="bright_white")
    table.add_column("Description", style="dim")
    table.add_column("Target", style="cyan")
    table.add_column("Forecast")

    for migration in migrations_needed:
        table.add_row(
            migration.migration_id,
            migration.description,
            migration.target_version,
            forecast.verdict(migration.migration_id),
        )

    console.print(table)
    if _worktrees_also_migrated(project_path, no_worktrees=no_worktrees):
        console.print("[dim]The forecast counts the repository root checkout only; the run also migrates worktrees under .worktrees/.[/dim]")


def _show_migration_plan_and_confirm(
    migrations_needed: Sequence[BaseMigration],
    *,
    project_path: Path,
    json_output: bool,
    dry_run: bool,
    verbose: bool,
    confirm: bool,
    target_version: str,
    no_worktrees: bool = True,
    dry_run_result: UpgradeResult | None = None,
) -> None:
    """T021: render the migration-plan table and gate on the confirm prompt.

    Pure display plus a legitimate PRE-finalizer gate: no migration has run
    yet at this point, so a decline here (``raise typer.Exit(0)``) is a
    user-cancellation exit, not one of the tail's outcome-derived exits (C4
    reviewer note — pre-finalizer exits are allowed; only the tail must derive
    its exit code exactly once).

    The confirmation itself goes through :func:`safe_confirm` (NFR-005): a
    non-interactive caller that omits ``--yes``/``--force`` and hits EOF at
    this prompt is treated as a plain decline (cancels cleanly, exit 0)
    instead of letting ``typer.confirm``'s ``typer.Abort`` crash an otherwise
    healthy run.
    """
    prompts = not dry_run and not confirm
    if json_output and not prompts:
        return
    # A dry run already holds the verdicts; only a real run needs its own forecast first.
    forecast = _forecast_migrations(project_path, target_version, migrations_needed, dry_run_result=dry_run_result)
    if not json_output:
        _print_migration_plan(forecast, migrations_needed, project_path=project_path, no_worktrees=no_worktrees)
        console.print()

        _print_dry_run_provisioning_notice(project_path, dry_run=dry_run, json_output=json_output)

        if verbose:
            # Show detection results
            console.print("[dim]Detection results:[/dim]")
            repository_probe = RepositoryProbe(project_path)
            # Migrations this PREVIEW reports ready. The preview runs before any migration,
            # so it is a forecast in both modes: a migration whose declared detect-input
            # predecessors are already ready here is ready too, through the same one
            # sequencing decision the runner uses (#6552). Without it this preview says
            # `skipped` for a migration the run -- or the dry-run summary below -- reports
            # applied.
            preview_ready: set[str] = set()
            for migration in migrations_needed:
                try:
                    outside_repository = migration_skipped_outside_repository(migration, repository_probe)
                except GitCommonDirUnavailableError as exc:
                    # The real run records this as a failure (the runner's probe
                    # catch), so the preview says it would fail, not skip.
                    console.print(f"  {migration.migration_id}: [red]would fail[/red]")
                    console.print(f"    [dim]cannot determine repository: {escape(str(exc))}[/dim]")
                    continue
                if outside_repository:
                    # Same rule as the runner's pre-detect gate (#6539): detect() of a
                    # repository-bound migration resolves the repo root and would raise.
                    console.print(f"  {migration.migration_id}: [yellow]skipped[/yellow]")
                    console.print("    [dim]not applicable here (not inside a git repository)[/dim]")
                    continue
                # A symlinked `.gitignore`/`.claudeignore` makes detect() fail
                # closed with GitignorePathError rather than follow it
                # (gitignore_manager.py) -- report it as skipped instead of
                # crashing the whole upgrade command in verbose mode.
                try:
                    detected = migration.detect(project_path)
                    detect_error: str | None = None
                except GitignorePathError as exc:
                    detected = False
                    detect_error = str(exc)
                can_apply, reason = migration.can_apply(project_path)
                predicted = sequenced_predecessors(migration, preview_ready)
                ready = can_apply and (detected or bool(predicted))
                if ready:
                    preview_ready.add(migration.migration_id)
                status = "[green]ready[/green]" if ready else "[yellow]skipped[/yellow]"
                if predicted and not detected:
                    console.print(f"  {migration.migration_id}: {status} [dim](would apply after {escape(', '.join(predicted))})[/dim]")
                else:
                    console.print(f"  {migration.migration_id}: {status}")
                if detect_error:
                    console.print(f"    [dim]{detect_error}[/dim]")
                elif not can_apply and reason:
                    console.print(f"    [dim]{reason}[/dim]")
            console.print()

    # T034 — confirm uses `confirm` (yes or force) instead of bare `force`
    if prompts:
        proceed = safe_confirm(forecast.prompt(), default=True)
        if not proceed:
            console.print("[yellow]Upgrade cancelled.[/yellow]")
            raise typer.Exit(0)


def _run_migrations(
    project_path: Path,
    *,
    target_version: str,
    dry_run: bool,
    confirm: bool,
    no_worktrees: bool,
    worktree_selection: WorktreeSelection,
    json_output: bool,
) -> UpgradeResult:
    """The command's one migration run (dry or real)."""
    from specify_cli.upgrade.runner import MigrationRunner

    # auto_commit: the runner commits each worktree's upgrade churn on its
    # own branch (#2385) so a later `spec-kitty consolidate` isn't blocked by
    # dirty coord/lane worktrees. D-10: the worktree-scope decision, not a
    # bare `not dry_run`. The main checkout is committed by the finalizer.
    try:
        return MigrationRunner(project_path, console).upgrade(
            target_version,
            dry_run=dry_run,
            force=confirm,  # pass the unified confirm flag
            include_worktrees=not no_worktrees,
            auto_commit=should_auto_commit_for_worktree(project_path, dry_run=dry_run),
            worktree_selection=worktree_selection,
        )
    except MigrationLedgerLockTimeoutError as exc:
        # Another process holds the ledger lock: a refusal, not a crash (#6613).
        _render_ledger_lock_refusal(exc, json_output=json_output)
        raise typer.Exit(1) from exc


def _stamp_no_migrations_metadata(kittify_dir: Path, *, target_version: str, dry_run: bool) -> None:
    """Bump the version stamp (and repair a missing schema stamp, #1158) when
    no migrations ran but the target version differs from the recorded one.

    The environment block (python_version / platform / platform_version,
    #4160) is re-stamped in the same write so a project upgraded across a
    platform-affecting release never carries a version from one build and an
    environment string from an earlier one."""
    import platform as platform_module

    from specify_cli.upgrade.metadata import ProjectMetadata

    metadata = ProjectMetadata.load(kittify_dir)
    if metadata and metadata.version != target_version and not dry_run:
        metadata.version = target_version
        metadata.last_upgraded_at = now_utc()
        metadata.python_version = platform_module.python_version()
        metadata.platform = sys.platform
        metadata.platform_version = platform_module.platform()
        metadata.save(kittify_dir)

    if not dry_run:
        from specify_cli.migration.schema_version import REQUIRED_SCHEMA_VERSION
        from specify_cli.upgrade.runner import MigrationRunner

        if REQUIRED_SCHEMA_VERSION is not None:
            MigrationRunner._stamp_schema_version(kittify_dir, REQUIRED_SCHEMA_VERSION)


def _run_no_migrations_worktree_stamp(
    project_path: Path,
    *,
    target_version: str,
    current_version: str,
    dry_run: bool,
    no_worktrees: bool,
    worktree_selection: WorktreeSelection | None = None,
    results_out: list[WorktreeRunResult] | None = None,
) -> tuple[list[str], list[str]]:
    """Stamp worktree metadata when the main checkout is already current.

    Mirrors the pre-refactor no-migrations branch's worktree-only stamp pass;
    only the worktrees ``worktree_selection`` opts in are written (#7173).
    Returns ``(warnings, worktree_failures)`` for the caller to fold into the
    synthesized outcome (FR-012); what the pass did per worktree is appended
    to ``results_out`` when given (FR-009). When the versions differ the pass
    does not run, so every selected worktree reports nothing to upgrade.
    """
    if no_worktrees:
        return [], []
    if current_version != target_version:
        if results_out is not None:
            selection = worktree_selection or WorktreeSelection.none()
            results_out.extend(initial_results(worktree_dispositions(project_path / WORKTREES_DIR, selection)).values())
        return [], []

    from specify_cli.upgrade.runner import MigrationRunner

    # auto_commit: each worktree's upgrade churn lands on its own branch
    # (#2385) so a later `spec-kitty consolidate` isn't blocked by dirty coord/lane
    # worktrees. D-10: the worktree-scope decision, not a bare `not dry_run`.
    worktrees_result = MigrationRunner(project_path, console).upgrade_worktrees_only(
        target_version,
        dry_run=dry_run,
        auto_commit=should_auto_commit_for_worktree(project_path, dry_run=dry_run),
        worktree_selection=worktree_selection,
    )
    warnings = list(worktrees_result.get("warnings", []))
    if worktrees_result.get("errors"):
        warnings.extend(worktrees_result["errors"])
        warnings.append("Some worktrees had issues - check errors above")
    worktree_failures = list(worktrees_result.get("worktree_failures", []))
    if results_out is not None:
        results_out.extend(worktrees_result.get("worktree_results", []))
    return warnings, worktree_failures


def _worktree_head(disposition: WorktreeDisposition, project_path: Path) -> tuple[str, str]:
    """``("  <rel> (<branch>): ", rel)`` for one ``Worktrees:`` line."""
    rel = disposition.display_path(relative_to=project_path)
    label = (disposition.branch or "detached") if disposition.git_worktree else "not a git worktree"
    return f"  {rel} ({label}): ", rel


def _skip_text(disposition: WorktreeDisposition, rel: str) -> str:
    if disposition.action is DispositionAction.SKIP_MISSION:
        return "skipped, Mission worktree"
    if not disposition.selectable:
        return "skipped, resolves outside .worktrees/ (cannot be selected)"
    return f"skipped, not selected (use --include-worktree {rel} or --all-worktrees)"


def _preview_line(disposition: WorktreeDisposition, project_path: Path, *, auto_commit: bool, pass_runs: bool) -> str:
    """One preview line: the selection, in the future tense (FR-009)."""
    head, rel = _worktree_head(disposition, project_path)
    if disposition.action is not DispositionAction.UPGRADE:
        return head + _skip_text(disposition, rel)
    if not pass_runs:
        return head + "selected, nothing to upgrade (nothing will be written)"
    return head + ("will be upgraded and committed" if auto_commit else "will be upgraded, not committed (auto-commit off)")


def _info_diagnostic(code: str, owner: str | None, message: str) -> dict[str, object]:
    return {"code": code, "owner": owner, "severity": "info", "message": message}


def _selection_diagnostic(selection: WorktreeSelection, project_path: Path) -> dict[str, object]:
    """``worktree selection: <mode>[ (<named>, ...)]`` for ``--plan-json`` (FR-010)."""
    named = selection.to_json(relative_to=project_path)["named"]
    suffix = f" ({', '.join(str(path) for path in named)})" if isinstance(named, list) and named else ""
    return _info_diagnostic(_DIAG_WORKTREE_SELECTION, None, f"worktree selection: {selection.mode.value}{suffix}")


def _disposition_diagnostic(disposition: WorktreeDisposition, project_path: Path) -> dict[str, object]:
    """One ``.worktrees/`` entry and what upgrade does with it, for ``--plan-json`` (FR-010)."""
    head, rel = _worktree_head(disposition, project_path)
    text = "selected for upgrade" if disposition.action is DispositionAction.UPGRADE else _skip_text(disposition, rel)
    return _info_diagnostic(_DISPOSITION_DIAGNOSTIC_CODES[disposition.action], rel, head.strip() + " " + text)


def _worktree_plan_diagnostics(
    selection: WorktreeSelection,
    dispositions: Sequence[WorktreeDisposition],
    project_path: Path,
) -> list[dict[str, object]]:
    """The selection diagnostic, then one per ``.worktrees/`` entry in name order."""
    return [_selection_diagnostic(selection, project_path), *(_disposition_diagnostic(d, project_path) for d in dispositions)]


_RUN_OUTCOME_TEXT = {
    WorktreeOutcome.UPGRADED_COMMITTED: "upgraded and committed",
    WorktreeOutcome.NOTHING_TO_UPGRADE: "selected, nothing to upgrade (nothing written)",
    WorktreeOutcome.FAILED: "selected, migrations failed here, nothing committed (see errors)",
}


def _run_line(run: WorktreeRunResult, project_path: Path, *, auto_commit: bool) -> str:
    """One post-run line: what the run did there, in the past tense (FR-009)."""
    head, rel = _worktree_head(run.disposition, project_path)
    if run.outcome in (WorktreeOutcome.SKIPPED_MISSION, WorktreeOutcome.SKIPPED_NOT_SELECTED):
        return head + _skip_text(run.disposition, rel)
    if run.outcome is WorktreeOutcome.UPGRADED_NOT_COMMITTED:
        return head + ("upgraded, not committed (see warnings)" if auto_commit else "upgraded, not committed (auto-commit off)")
    return head + _RUN_OUTCOME_TEXT[run.outcome]


def _print_worktree_block(lines: Sequence[str], *, no_worktrees: bool) -> None:
    """Print the ``Worktrees:`` block; one skip line instead under ``--no-worktrees``.

    Prints nothing when there is no worktree under ``.worktrees/`` (``lines`` empty).
    """
    if not lines:
        return
    if no_worktrees:
        console.print(_WORKTREES_SKIPPED_LINE, markup=False, highlight=False, soft_wrap=True)
        return
    console.print("Worktrees:", markup=False, highlight=False)
    for line in lines:
        console.print(line, markup=False, highlight=False, soft_wrap=True)
    console.print()


def _preview_worktree_dispositions(
    project_path: Path,
    selection: WorktreeSelection,
    *,
    no_worktrees: bool,
    json_output: bool,
    dry_run: bool,
    prompts: bool,
    pass_runs: bool,
) -> None:
    """Print the ``Worktrees:`` block before anything is written (FR-009).

    Shown for a ``--dry-run`` preview and before the confirm prompt, so the
    operator sees where upgrade writes before agreeing. Reads only. ``pass_runs``
    is False when the worktree pass will not run, so a selected worktree is not written.
    """
    if json_output or not (dry_run or prompts):
        return
    auto_commit = should_auto_commit_for_worktree(project_path, dry_run=False)
    dispositions = worktree_dispositions(project_path / WORKTREES_DIR, selection)
    _print_worktree_block([_preview_line(d, project_path, auto_commit=auto_commit, pass_runs=pass_runs) for d in dispositions], no_worktrees=no_worktrees)


def _report_worktree_dispositions(outcome: UpgradeOutcome, *, project_path: Path, no_worktrees: bool, json_output: bool, dry_run: bool) -> None:
    """Print what the worktree pass did after a real run (FR-009); the preview covers ``--dry-run``."""
    if json_output or dry_run:
        return
    if no_worktrees:
        # Only whether ``.worktrees/`` holds an entry matters for the one skip line.
        present = worktree_dispositions(project_path / WORKTREES_DIR, WorktreeSelection.none())
        _print_worktree_block([_WORKTREES_SKIPPED_LINE] if present else [], no_worktrees=True)
        return
    auto_commit = should_auto_commit_for_worktree(project_path, dry_run=False)
    _print_worktree_block([_run_line(run, project_path, auto_commit=auto_commit) for run in outcome.result.worktree_results], no_worktrees=False)


def _requested_selection(include: Sequence[Path] | None, all_worktrees: bool) -> WorktreeSelection:
    """The selection the operator asked for, as given (unvalidated), for a refusal's plan (FR-010)."""
    if all_worktrees:
        return WorktreeSelection(mode=SelectionMode.ALL, named=tuple(include or ()))
    if include:
        return WorktreeSelection.named_paths(include)
    return WorktreeSelection.none()


def _refuse_worktree_selection(
    message: str,
    *,
    code: str,
    plan_json: bool,
    json_output: bool,
    project_path: Path,
    target: str | None,
    project: bool,
    no_worktrees: bool,
    requested: WorktreeSelection,
) -> None:
    """Refuse a worktree opt-in before any write: exit 2 (FR-008).

    A ``--plan-json`` refusal carries ``requested``, the selection as the
    operator gave it, so the plan says what was refused (FR-010).
    """
    if plan_json:
        _emit_blocked_full_plan(
            project_path=project_path,
            target=target,
            project=project,
            no_worktrees=no_worktrees,
            confirm=False,
            code=2,
            diagnostic_code=code,
            message=message,
            worktree_selection=requested,
        )
    if json_output:
        print(json.dumps({"success": False, "error_code": code, "message": message}))
    else:
        console.print(f"Error: {message}", markup=False, highlight=False, soft_wrap=True)
    raise typer.Exit(2)


def _refuse_upgrade_outside_root_checkout(
    project_path: Path,
    *,
    plan_json: bool,
    json_output: bool,
    target: str | None,
    project: bool,
    no_worktrees: bool,
    dry_run: bool,
) -> None:
    """Refuse, before any write, an upgrade whose commit would escape review, or that writes on a detached HEAD (R-3): exit 1."""
    refusal = upgrade_checkout_refusal(project_path, writes=not (dry_run or plan_json))
    if refusal is None:
        return
    if plan_json:
        _emit_blocked_full_plan(
            project_path=project_path,
            target=target,
            project=project,
            no_worktrees=no_worktrees,
            confirm=False,
            code=1,
            diagnostic_code=refusal.code,
            message=" ".join((refusal.message, *refusal.remedy)),
        )
    if json_output:
        print(json.dumps({"success": False, "error_code": refusal.code, "message": refusal.message, "remedy": list(refusal.remedy)}))
    else:
        console.print(f"Error [{refusal.code}]: {refusal.message}", markup=False, highlight=False, soft_wrap=True)
        for step in refusal.remedy:
            console.print(f"  {step}", markup=False, highlight=False, soft_wrap=True)
    raise typer.Exit(1)


def _check_worktree_flag_conflicts(
    *,
    include: Sequence[Path] | None,
    all_worktrees: bool,
    no_worktrees: bool,
    cli: bool,
    plan_json: bool,
    json_output: bool,
    target: str | None,
    project: bool,
) -> None:
    """Refuse a worktree opt-in that conflicts with another flag: exit 2 (FR-008).

    Runs before the ``--cli`` and outside-a-project guidance paths, so the
    refusal does not depend on where the command is run.
    """
    if not (include or all_worktrees):
        return
    conflict = _WORKTREE_OPTIONS_WITH_CLI if cli else _WORKTREE_OPTIONS_CONFLICT if no_worktrees else None
    if conflict is not None:
        _refuse_worktree_selection(
            conflict,
            code="incompatible_flags",
            plan_json=plan_json,
            json_output=json_output,
            project_path=Path.cwd(),
            target=target,
            project=project,
            no_worktrees=no_worktrees,
            requested=_requested_selection(include, all_worktrees),
        )


def _worktree_selection_from_options(
    project_path: Path,
    include: Sequence[Path] | None,
    all_worktrees: bool,
    no_worktrees: bool,
    *,
    plan_json: bool = False,
    json_output: bool = False,
    target: str | None = None,
    project: bool = False,
) -> WorktreeSelection:
    """Build the operator's worktree selection, refusing a bad one before any write (FR-008).

    A ``--include-worktree`` path that is not a direct child of ``.worktrees/``
    (``UPGRADE_WORKTREE_NOT_FOUND``) exits 2, also alongside ``--all-worktrees``;
    flag conflicts were already refused by :func:`_check_worktree_flag_conflicts`.
    The default selects no non-Mission worktree (FR-007).
    """
    refuse = functools.partial(
        _refuse_worktree_selection,
        plan_json=plan_json,
        json_output=json_output,
        project_path=project_path,
        target=target,
        project=project,
        no_worktrees=no_worktrees,
    )
    if no_worktrees:
        return WorktreeSelection.none()
    named: list[Path] = []
    if include:
        try:
            named = validate_named(project_path, include)
        except UnknownWorktreeError as exc:
            refuse(str(exc), code=exc.code, requested=_requested_selection(include, all_worktrees))
            raise  # unreachable: refuse() always raises typer.Exit
    if all_worktrees:
        return WorktreeSelection.all()
    return WorktreeSelection.named_paths(named) if named else WorktreeSelection.none()


def _build_no_migrations_outcome(
    *,
    project_path: Path,
    kittify_dir: Path,
    current_version: str,
    target_version: str,
    dry_run: bool,
    no_worktrees: bool,
    worktree_selection: WorktreeSelection | None = None,
) -> UpgradeOutcome:
    """T017/D-3: normalize the no-migrations branch into a synthetic
    ``UpgradeResult`` wrapped in an ``UpgradeOutcome`` — the SAME shape the
    finalizer consumes for the migrations-pending branch, so both branches
    converge on one tail (one finalizer call, one renderer, one exit code)."""
    _stamp_no_migrations_metadata(kittify_dir, target_version=target_version, dry_run=dry_run)
    worktree_results: list[WorktreeRunResult] = []
    worktree_warnings, worktree_failures = _run_no_migrations_worktree_stamp(
        project_path,
        target_version=target_version,
        current_version=current_version,
        dry_run=dry_run,
        no_worktrees=no_worktrees,
        worktree_selection=worktree_selection,
        results_out=worktree_results,
    )
    result = UpgradeResult(
        success=True,
        from_version=current_version,
        to_version=target_version,
        dry_run=dry_run,
        warnings=worktree_warnings,
        worktree_results=worktree_results,
    )
    return UpgradeOutcome(result=result, worktree_failures=worktree_failures, project_root=project_path)


def _build_migration_json_payload(
    outcome: UpgradeOutcome,
    migrations_needed: Sequence[BaseMigration],
    *,
    manual_review_paths: list[str],
    auto_commit_paths: list[str],
    surface_repair_summary: DriftPolicySummary | None,
) -> dict[str, object]:
    """T020: build the JSON payload for the migrations-pending path.

    A pure function of the finalized ``UpgradeOutcome`` — no printing, no
    exit derivation (that happens exactly once, at the command boundary, D-5).
    """
    result = outcome.result
    migrations_detail = []
    for migration in migrations_needed:
        if migration.migration_id in result.migrations_applied:
            status = "applied"
        elif migration.migration_id in result.migrations_skipped:
            status = "skipped"
        else:
            status = "pending"
        migrations_detail.append(
            {
                "id": migration.migration_id,
                "description": migration.description,
                "target_version": migration.target_version,
                "status": status,
                "manual_review_required": (
                    result.migration_results.get(migration.migration_id).manual_review_required if migration.migration_id in result.migration_results else False
                ),
                "preserved_paths": (
                    result.migration_results.get(migration.migration_id).preserved_paths if migration.migration_id in result.migration_results else []
                ),
            }
        )

    # Surface per-migration schema-shaped JSON reports (e.g. the
    # 3.2.0rc35_unified_bundle contract-shaped payload). Each migration emits
    # its report as a single JSON string inside
    # ``MigrationResult.changes_made[0]``; decode it so operators see a
    # structured object rather than an opaque string.
    migration_reports: dict[str, object] = {}
    for mid, mres in result.migration_results.items():
        if not mres.changes_made:
            continue
        payload = mres.changes_made[0]
        try:
            migration_reports[mid] = json.loads(payload)
        except (TypeError, ValueError):
            # Migration emitted a non-JSON change string; skip rather than
            # break the operator contract.
            continue

    return {
        "status": outcome.status,
        "outcome": outcome.kind.value,
        "failure_reasons": [reason.value for reason in outcome.reasons],
        "current_version": result.from_version,
        "target_version": result.to_version,
        "dry_run": result.dry_run,
        "migrations": migrations_detail,
        "migrations_applied": result.migrations_applied,
        "migrations_skipped": result.migrations_skipped,
        "migration_reports": migration_reports,
        "success": outcome.effective_success,
        "errors": outcome.errors(),
        "warnings": outcome.warnings(),
        "manual_review_required": bool(manual_review_paths),
        "manual_review_paths": manual_review_paths,
        "auto_committed": outcome.committed,
        "auto_commit_paths": auto_commit_paths,
        "merge_driver_config": outcome.merge_driver_config,
        "surface_repair": _surface_repair_payload(surface_repair_summary),
    }


def _build_no_migrations_json_payload(
    outcome: UpgradeOutcome,
    *,
    auto_commit_paths: list[str],
    surface_repair_summary: DriftPolicySummary | None,
) -> dict[str, object]:
    """Build the JSON payload for the up-to-date (no-migrations) path.

    Keeps the pre-existing ``status: up_to_date`` contract shape (pinned by
    ``tests/upgrade/test_upgrade_auto_commit_unit.py``) while sourcing every
    value from the finalized ``UpgradeOutcome`` (D-3/D-5) instead of the old,
    separately-computed ``upgrade_failed`` formula (#3392).
    """
    result = outcome.result
    return {
        "status": outcome.status,
        "outcome": outcome.kind.value,
        "failure_reasons": [reason.value for reason in outcome.reasons],
        "current_version": result.from_version,
        "target_version": result.to_version,
        "success": outcome.effective_success,
        "errors": outcome.errors(),
        "auto_committed": outcome.committed,
        "auto_commit_paths": auto_commit_paths,
        "warnings": outcome.warnings(),
        "merge_driver_config": outcome.merge_driver_config,
        "surface_repair": _surface_repair_payload(surface_repair_summary),
    }


def _print_closing_line(outcome: UpgradeOutcome) -> None:
    """Print the outcome's closing line, styled by its kind (a completed dry run is not green)."""
    dry_run_applied = outcome.kind is UpgradeOutcomeKind.APPLIED and outcome.result.dry_run
    style = _DRY_RUN_CLOSING_STYLE if dry_run_applied else _CLOSING_STYLES[outcome.kind]
    console.print(outcome.closing_line(), style=style, markup=False, highlight=False)


def _print_commit_line(outcome: UpgradeOutcome, *, auto_commit_paths: list[str], left_uncommitted: bool) -> None:
    """Report whether the upgrade churn was committed or deliberately left uncommitted."""
    if outcome.committed:
        console.print(_AUTO_COMMITTED_LINE.format(count=len(auto_commit_paths)) if auto_commit_paths else _AUTO_COMMITTED_UNLISTED_LINE)
    elif left_uncommitted:
        console.print(_LEFT_UNCOMMITTED_MESSAGE)


def _render_no_op_tail(outcome: UpgradeOutcome, *, auto_commit_paths: list[str], left_uncommitted: bool) -> None:
    """The no-op layout: closing line first, then inline warnings, then the commit line."""
    _print_closing_line(outcome)
    for warning in outcome.warnings():
        console.print(f"[yellow]Warning:[/yellow] {escape(warning)}", soft_wrap=True)
    for error in outcome.errors():
        console.print(f"[red]Error:[/red] {escape(error)}", soft_wrap=True)
    _print_commit_line(outcome, auto_commit_paths=auto_commit_paths, left_uncommitted=left_uncommitted)


def _print_migration_summaries(result: UpgradeResult) -> None:
    """Print the per-item change lines of every migration that reports a JSON summary.

    A migration that carries a structured report puts it in ``changes_made[0]``
    (decoded for ``--json`` as ``migration_reports``) and one human line per
    change after it; those lines are printed under the migration id. Kept and
    review lines are migration warnings and print in the Warnings section.
    """
    for migration_id, migration_result in result.migration_results.items():
        changes = migration_result.changes_made
        try:
            structured = bool(changes) and isinstance(json.loads(changes[0]), dict)
        except (TypeError, ValueError):
            structured = False
        if structured:
            _print_upgrade_section(f"[cyan]{escape(migration_id)}:[/cyan]", changes[1:], "  [cyan]•[/cyan] ")


def _render_outcome_tail(
    outcome: UpgradeOutcome,
    *,
    manual_review_paths: list[str],
    auto_commit_paths: list[str],
    left_uncommitted: bool,
) -> None:
    """Render everything a completed run prints after its migration sections.

    Pure rendering (T022, FR-008/#3392): never raises, and reads every message
    and the closing line from ``outcome`` alone. The caller derives the exit code
    exactly once, from ``UpgradeOutcome.exit_code`` (D-5).

    A no-op keeps its established layout. Every other kind, on either path, prints
    warnings, then errors, then the manual-review paths, a blank line and the closing
    line last, so a non-zero exit always shows its reasons before the verdict. The
    commit line follows the closing line on a success and precedes it otherwise; a
    dry run never prints it.
    """
    if outcome.kind is UpgradeOutcomeKind.NO_OP:
        _render_no_op_tail(outcome, auto_commit_paths=auto_commit_paths, left_uncommitted=left_uncommitted)
        return
    _print_migration_summaries(outcome.result)
    _print_upgrade_section(_WARNINGS_HEADER, outcome.warnings(), "  [yellow]![/yellow] ")
    _print_upgrade_section(_ERRORS_HEADER, outcome.errors(), "  [red]✗[/red] ")
    _print_upgrade_section(_MANUAL_REVIEW_HEADER, manual_review_paths, "  [yellow]![/yellow] ")
    commit_line_applies = not outcome.result.dry_run
    if commit_line_applies and outcome.kind not in SUCCESS_KINDS:
        # The churn commit runs before the verdict, so a non-success run can have committed
        # (JSON says ``auto_committed``); say so before the verdict, which stays last.
        _print_commit_line(outcome, auto_commit_paths=auto_commit_paths, left_uncommitted=left_uncommitted)
    console.print()
    _print_closing_line(outcome)
    if commit_line_applies and outcome.kind in SUCCESS_KINDS:
        _print_commit_line(outcome, auto_commit_paths=auto_commit_paths, left_uncommitted=left_uncommitted)


def _render_text_report(
    outcome: UpgradeOutcome,
    *,
    manual_review_paths: list[str],
    auto_commit_paths: list[str],
    left_uncommitted: bool,
    project_path: Path,
    dry_run: bool,
    surface_repair_summary: DriftPolicySummary | None = None,
    command_skills_renamed: bool = False,
) -> None:
    """Render a completed run in text mode, for both the migrations and no-migrations paths."""
    if outcome.had_migrations:
        _display_upgrade_results(outcome.result)
    for notice in outcome.notices():
        console.print(notice, style="dim", markup=False, highlight=False)
    if command_skills_renamed or _rename_migration_ran(outcome.result):
        console.print(command_skill_rename_notice(), markup=False, highlight=False)
    # #6155 item 1: name each regenerated DERIVED command-skill projection. These are owned by
    # the surface-repair summary (not the outcome), so this does not assemble outcome messages.
    if surface_repair_summary is not None:
        from specify_cli.tool_surface.repair import render_regenerated_surface_lines

        for regenerated_line in render_regenerated_surface_lines(surface_repair_summary.regenerated):
            console.print(regenerated_line, markup=False, highlight=False)
    # Dry-run parity: the finalizer provisions mission_type_activations on BOTH paths, so an
    # up-to-date project still missing the key is seeded on a real run; a dry run must preview
    # that too (no-op for --json and outside dry-run). A no-op keeps it after the closing line;
    # any other kind prints it first so its closing line stays last.
    notice_before_tail = not outcome.had_migrations and outcome.kind is not UpgradeOutcomeKind.NO_OP
    if notice_before_tail:
        _print_dry_run_provisioning_notice(project_path, dry_run=dry_run, json_output=False)
    _render_outcome_tail(
        outcome,
        manual_review_paths=manual_review_paths,
        auto_commit_paths=auto_commit_paths,
        left_uncommitted=left_uncommitted,
    )
    if not outcome.had_migrations and not notice_before_tail:
        _print_dry_run_provisioning_notice(project_path, dry_run=dry_run, json_output=False)


class _FinalizerRenderContext:
    """Mutable side-channel for the finalizer's injected callables (T017/T018-21).

    ``finalize_upgrade``'s step contracts return only what the exit-code
    computation needs (``list[str]``/``bool``/``MissionStateReportOutcome`` — see C4).
    The renderers additionally need the surface-repair summary object and the
    concrete committed paths, which are not part of that contract — this
    small holder threads them out of the ``functools.partial``-bound step
    functions below without resorting to closures (closures nested inside
    ``upgrade()`` inflate its cyclomatic complexity past the NFR-004 ceiling,
    D-12).
    """

    def __init__(self) -> None:
        self.surface_repair_summary: DriftPolicySummary | None = None
        self.commit_paths: list[str] = []
        self.commit_warning: str | None = None
        self.prepared_repairs: PreparedUpgradeRepairs | None = None
        #: The surface repair retired legacy dotted command skills (#6475), so the notice prints.
        self.command_skills_renamed = False


def _finalizer_step_provision(project_path: Path, *, dry_run: bool, prepared: PreparedUpgradeRepairs | None = None) -> list[str]:
    """Injected ``provision_activations`` step (C4 order position 1).

    *prepared* is the provisioning write the finalizer prepared AFTER the
    migrations ran and outside the legacy activation scope (WP08 T049, m6/M3):
    once ``4.0.0rc8_activation_ledger`` moved the keys, its target is the
    ledger, and a keyless pre-ledger project resolves as fresh, so the write
    never lands on (or holds a stale compare-and-swap of) the legacy surface.
    """
    if prepared is None:
        return _provision_missing_mission_type_activations(project_path, dry_run=dry_run)
    try:
        prepared.provisioning.apply()
    except (OSError, ValueError) as exc:
        return [str(exc)]
    return []


def _preparation_error_text(exc: Exception) -> str:
    """The operator-facing text of a repair-preparation failure.

    A charter-pack config error carries only its code in ``str(exc)``; the explanation
    (what is wrong and how to fix it) is its ``body``. A missing built-in ``default``
    preset renders as ``Error (DEFAULT_PRESET_MISSING): <body>``, the text ``init`` and
    ``charter generate`` print for it.
    """
    from charter.activation.compiler import DefaultPresetMissingError
    from charter.activation.pack_context import ActiveCharterConfigError

    if isinstance(exc, DefaultPresetMissingError):
        return f"Error ({exc.code}): {exc.body}"
    return exc.body or str(exc) if isinstance(exc, ActiveCharterConfigError) else str(exc)


def _prepare_finalizer_repairs(project_path: Path, ctx: _FinalizerRenderContext) -> tuple[str, ...]:
    from charter.activation.compiler import DefaultPresetMissingError
    from charter.activation.pack_context import ActiveCharterConfigError
    from specify_cli.upgrade.assessment import prepare_upgrade_repairs
    from specify_cli.tool_surface.operations import ApplyConsent
    from specify_cli.core.agent_config import AgentConfigError

    try:
        ctx.prepared_repairs = prepare_upgrade_repairs(project_path, consent=ApplyConsent(automatic=True))
    except (OSError, ValueError, AgentConfigError, ActiveCharterConfigError, DefaultPresetMissingError) as exc:
        return (_preparation_error_text(exc),)
    return ()


@contextmanager
def _finalizer_repair_preflight(prepared: PreparedUpgradeRepairs | None, errors: tuple[str, ...]) -> Iterator[tuple[str, ...]]:
    if prepared is None:
        yield errors
        return
    from specify_cli.upgrade.assessment import preflight_upgrade_repairs

    with preflight_upgrade_repairs(prepared) as diagnostics:
        yield errors + tuple(d.message for d in diagnostics)


def _clause(text: str) -> str:
    """*text* without its closing period, so a caller can end the sentence once."""
    return text.rstrip().rstrip(".")


def _supporting_repair_preview(project_path: Path) -> tuple[str, bool]:
    """Describe canonical retained effects without entering any write boundary."""
    from charter.activation.compiler import DefaultPresetMissingError
    from charter.activation.pack_context import ActiveCharterConfigError
    from specify_cli.core.agent_config import AgentConfigError
    from specify_cli.tool_surface.operations import ApplyConsent
    from specify_cli.upgrade.assessment import prepare_upgrade_repairs

    from specify_cli.upgrade.migrations.base import legacy_upgrade_scope

    hint = "Use --plan-json for full repair details."
    try:
        with legacy_upgrade_scope(project_path):
            prepared = prepare_upgrade_repairs(project_path, consent=ApplyConsent())
        if not prepared.complete:
            detail = "; ".join(d.message for d in prepared.diagnostics if d.severity == "error")
            return f"Supporting repair preview incomplete: {_clause(detail[:350]) or 'Required owner assessment incomplete'}. {hint}", True
        effects = prepared.effects
    except (OSError, ValueError, AgentConfigError, ActiveCharterConfigError, DefaultPresetMissingError) as exc:
        return f"Supporting repair preview incomplete: {_clause(_preparation_error_text(exc)[:350])}. {hint}", True
    preserved = sum(d.state == "consent_required" for owner in prepared.owners for d in owner.dispositions)
    if not effects and not preserved:
        return "", False
    manifests = sum(effect.after.kind != "directory" and "manifest" in Path(effect.path).name.lower() for effect in effects)
    lines = [f"Would repair {len(effects)} supporting surface paths (including {manifests} manifests)."] if effects else []
    if preserved:
        lines.append(f"Would preserve {preserved} paths requiring separate consent.")
    return " ".join((*lines, hint)), False


def _dry_run_surface_report(project_path: Path, *, json_output: bool) -> SurfaceRepairReport:
    """Dry-run leg of the surface-repair step: describe, never write.

    A complete preview's notice is printed here (text mode). An incomplete preview's
    notice travels in the report and is printed once, by the renderer's error section.
    """
    notice, incomplete = _supporting_repair_preview(project_path)
    if incomplete:
        return SurfaceRepairReport(preview_incomplete=True, failure_messages=(notice,))
    if notice and not json_output:
        console.print(notice, markup=False)
    return SurfaceRepairReport()


def _unapplied_repair_messages(results: Sequence[Any]) -> tuple[str, ...]:
    """One reason per non-applied repair that gave no error diagnostic of its own."""
    return tuple(
        f"Tool-surface repair for {result.owner_key} was not applied ({result.outcome}); re-run 'spec-kitty upgrade'."
        for result in results
        if result.outcome not in _REPAIR_OK_OUTCOMES and not any(d.severity == "error" for d in result.diagnostics)
    )


def _preserved_for_consent(prepared: PreparedUpgradeRepairs) -> dict[Path, str]:
    """Managed files left alone because the operator edited them, each with the reason it was kept."""
    preserved: dict[Path, str] = {}
    for owner in prepared.owners:
        for disposition in owner.dispositions:
            if disposition.state == "consent_required" and disposition.path is not None:
                preserved.setdefault(owner.root.path / disposition.path, disposition.reason)
    return preserved


def _regenerated_paths(prepared: PreparedUpgradeRepairs) -> set[Path]:
    """Destinations of drifted DERIVED command-skill projections regenerated this run (#6155).

    The command-skill installer stamps a ``regenerated`` ``report_kind`` on the
    ``PreparedCommand`` of each drifted git-ignored projection it rewrote to the canonical
    render (see ``command_installer._CommandBatch``), so these are reported per-path rather than
    folded into the ``repaired`` count. The path is built the same way an effect's
    ``destination`` is, so membership against ``effect.destination`` matches.
    """
    from specify_cli.skills.command_installer import PreparedCommands

    regenerated: set[Path] = set()
    for owner in prepared.owners:
        payload = owner.prepared
        if not isinstance(payload, PreparedCommands):
            continue
        regenerated.update(owner.root.path.joinpath(*command.path.split("/")) for command in payload.commands if command.report_kind == "regenerated")
    return regenerated


def _command_skill_warnings(prepared: PreparedUpgradeRepairs) -> list[str]:
    """Collision / kept-legacy warnings of the command-skill repair, one per path (FR-019/FR-020)."""
    from specify_cli.tool_surface.providers.command_skills import warning_message

    warnings: list[str] = []
    for owner in prepared.owners:
        for disposition in owner.dispositions:
            message = warning_message(disposition)
            if message is not None and message not in warnings:
                warnings.append(message)
    return warnings


def _command_skill_legacy_retired(prepared: PreparedUpgradeRepairs) -> bool:
    """True when the command-skill repair retired a legacy dotted entry (deleted or kept)."""
    from specify_cli.skills.command_installer import PreparedCommands

    return any(
        command.report_kind in _LEGACY_COMMAND_REPORT_KINDS
        for owner in prepared.owners
        if isinstance(owner.prepared, PreparedCommands)
        for command in owner.prepared.commands
    )


def _apply_prepared_surface_repairs(outcome: UpgradeOutcome, ctx: _FinalizerRenderContext, prepared: PreparedUpgradeRepairs) -> SurfaceRepairReport:
    """Apply the prepared repairs and report drift, failures and the summary the JSON payload reads."""
    from specify_cli.upgrade.assessment import apply_upgrade_repairs
    from specify_cli.tool_surface.repair import DriftPolicySummary

    results = apply_upgrade_repairs(prepared)
    succeeded = {effect_id for result in results for effect_id in result.succeeded}
    regenerated = _regenerated_paths(prepared)
    summary = DriftPolicySummary()
    for effect in prepared.effects:
        if effect.id not in succeeded:
            continue
        if effect.destination in regenerated:
            summary.regenerated.append(effect.destination)
        elif effect.action == "create":
            summary.created.append(effect.destination)
        else:
            summary.repaired.append(effect.destination)
    drifted_reasons = _preserved_for_consent(prepared)
    summary.drifted_reported.extend(drifted_reasons)
    ctx.surface_repair_summary = summary
    ctx.command_skills_renamed = _command_skill_legacy_retired(prepared)
    outcome.result.warnings.extend(w for w in _command_skill_warnings(prepared) if w not in outcome.result.warnings)
    outcome.result.errors.extend(d.message for result in results for d in result.diagnostics if d.severity == "error")
    return SurfaceRepairReport(
        drifted_paths=tuple(summary.drifted_reported),
        drifted_reasons=drifted_reasons,
        failed=any(result.outcome not in _REPAIR_OK_OUTCOMES for result in results),
        failure_messages=_unapplied_repair_messages(results),
    )


def _finalizer_step_surface_repair(
    outcome: UpgradeOutcome,
    ctx: _FinalizerRenderContext,
    *,
    project_path: Path,
    dry_run: bool,
    json_output: bool,
) -> SurfaceRepairReport:
    """Injected ``run_surface_repair`` step (C4 order position 2).

    Returns a :class:`SurfaceRepairReport` that keeps the three conditions apart:
    managed files left alone pending consent (``drifted_paths``), a repair that was
    not applied (``failed``) and a dry-run preview that could not be completed
    (``preview_incomplete``).

    Gated on ``outcome.result.success`` — surface repair (and its own
    JSON/human output) never runs after a failed migration, mirroring the
    pre-refactor behavior. Preparation either sets ``ctx.prepared_repairs`` or reports an
    error, and the finalizer skips this step on an error; a real run that reaches here
    with nothing prepared is a broken invariant and fails closed rather than reporting
    a repair that was never attempted as a success.
    """
    if not outcome.result.success:
        return SurfaceRepairReport()
    if dry_run:
        return _dry_run_surface_report(project_path, json_output=json_output)
    if ctx.prepared_repairs is None:
        return SurfaceRepairReport(failed=True, failure_messages=(_REPAIR_NOT_PREPARED_MESSAGE,))
    report = _apply_prepared_surface_repairs(outcome, ctx, ctx.prepared_repairs)
    _refresh_agent_ignore_block(outcome, project_path)
    return report


def _refresh_agent_ignore_block(outcome: UpgradeOutcome, project_path: Path) -> None:
    """List the skill folders just installed in the .gitignore agent-files block (#6474).

    Runs before the churn commit, so the refreshed block is committed with the
    rest of the upgrade. A refresh that cannot run is a warning, never a failure.
    """
    from specify_cli.gitignore_manager import refresh_agent_block

    warning = refresh_agent_block(project_path)
    if warning and warning not in outcome.result.warnings:
        outcome.result.warnings.append(warning)


def _render_safe_commit_recovery_failed(exc: SafeCommitRecoveryFailed) -> str:
    """Render a ``SafeCommitRecoveryFailed`` honestly (#4888/FR-012).

    Names the orphaned stash ref (if any) and states plainly whether the
    commit landed, so ``upgrade`` never exits 0 with a message that hides an
    orphaned stash or misstates the landed SHA.
    """
    landed = f"Commit {exc.commit_sha} DID land." if exc.commit_sha else "No commit landed."
    stash = (
        f" Your pre-existing staged changes were stashed at {exc.orphan_stash_ref!r} and must be "
        f"restored manually (`git stash pop --index {exc.orphan_stash_ref}`)."
        if exc.orphan_stash_ref
        else ""
    )
    return f"Auto-commit of upgrade changes failed to restore your staging: {exc}. {landed}{stash}"


def _finalizer_step_merge_driver_config(outcome: UpgradeOutcome, *, project_path: Path, dry_run: bool) -> MergeDriverConfigState:
    """Injected ``install_merge_driver_config`` step (#5759): per-clone ``merge.*`` git config.

    ``.gitattributes`` travels with the repository but ``merge.<key>.*`` lives in
    ``.git/config``, and the runner skips recorded migrations, so a teammate's clone
    would otherwise never get the drivers. Idempotent (``present`` when nothing
    changed), skipped on a dry run or outside a git repository, and a git failure is a warning only.
    """
    from specify_cli.lanes.consolidation import install_merge_driver_config, is_git_checkout_root, merge_driver_customization_warnings

    if dry_run or not is_git_checkout_root(project_path):
        return "skipped"
    try:
        state = install_merge_driver_config(project_path)
        if state == "customized":
            outcome.result.warnings.extend(merge_driver_customization_warnings(project_path))
        return state
    except (OSError, subprocess.CalledProcessError, UnicodeError) as exc:
        outcome.result.warnings.append(f"Could not install clone-local merge-driver settings: {exc}")
        return "failed"


_REASONS_THAT_KEEP_THE_MAIN_COMMIT = frozenset({UpgradeFailureReason.WORKTREE_FAILURE, UpgradeFailureReason.SURFACE_DRIFT})
"""Reasons that do not make the main checkout's own run a failure: a failed worktree gates only
its own commit (``runner._commit_worktree_churn``), and drift held for consent is an upgrade that
finished and commits the rest (FR-021)."""


def _main_checkout_run_failed(outcome: UpgradeOutcome) -> bool:
    """True when the outcome already reports a failure of the main checkout's run (FR-019).

    Read when the commit step runs, so a failure recorded after the migrations, such as a
    tool-surface repair that was not applied, counts as well as a failed migration.
    """
    return not set(outcome.reasons) <= _REASONS_THAT_KEEP_THE_MAIN_COMMIT


def _finalizer_step_commit_churn(
    outcome: UpgradeOutcome,
    ctx: _FinalizerRenderContext,
    *,
    project_path: Path,
    baseline_changed_paths: set[str] | None,
) -> bool:
    """Injected ``commit_churn`` step (C4 order position 3) — the single
    main-checkout churn commit, run only when ``should_commit`` is True.

    Commits the run's clean-at-baseline writes; held files are never written by
    the run, so they are never candidates.

    A ``SafeCommitRecoveryFailed`` (#4888/FR-012) is never folded into the
    generic ``commit_warning`` skip message: it is a genuine failure that
    must flip the exit code non-zero and name the orphaned stash ref + landed
    SHA, not a silent "please commit manually" that hides both. It is recorded
    as its own failure reason (``commit_recovery_failed``), not as a failed
    migration: the migrations themselves completed. The commit itself may have
    landed (``exc.commit_sha``), and then the outcome reports it as committed;
    the files it held are unknown here, so ``commit_paths`` stays empty.

    A run the outcome already reports as failed commits nothing (FR-019): ``finalize_upgrade``
    reaches this step after a tool-surface repair that was not applied, and the no-commit
    reason is then the failed-run one (:func:`_no_commit_reason`).
    """
    if _main_checkout_run_failed(outcome):
        ctx.commit_paths = []
        return False
    try:
        committed, paths, warning = autocommit.commit_touched_checkout(
            project_path,
            baseline_changed_paths,
            outcome.result.from_version,
            outcome.result.to_version,
        )
    except SafeCommitRecoveryFailed as exc:
        ctx.commit_paths = []
        outcome.commit_recovery_failed = True
        outcome.result.errors.append(_render_safe_commit_recovery_failed(exc))
        return bool(exc.commit_sha)  # the commit may have landed even though restoring the staging failed
    ctx.commit_paths = paths
    ctx.commit_warning = warning
    return committed


def _churn_left_uncommitted_by_config(
    outcome: UpgradeOutcome,
    *,
    dry_run: bool,
    should_commit_main: bool,
    project_path: Path,
    baseline_changed_paths: set[str] | None,
) -> bool:
    """True when main-checkout churn exists but was left uncommitted purely
    because the project's ``auto_commit`` config is disabled (FR-003 /
    User Story 2 scenario 1: "the command reports that changes were left
    uncommitted").

    Deliberately excludes the other "not committed" paths that already
    report their own state and must not be double-warned: ``--dry-run``
    (nothing was ever meant to be written or committed, FR-003 scenario 3)
    and a failed run (its own reason, ``FAILED_RUN_LEFT_UNCOMMITTED_WARNING``,
    is appended by :func:`_report_commit_outcome`). What remains —
    ``should_commit_main`` False for neither of those reasons — can only be the
    config opt-out (``autocommit.should_auto_commit``'s sole remaining gate, C2).

    Uses :func:`autocommit.prepare_upgrade_commit_files` — the same,
    side-effect-free churn-detection routine ``commit_touched_checkout``
    itself uses — so "would there have been anything to commit" never
    duplicates or drifts from the real eligibility/baseline-diff rules.
    """
    if dry_run or not outcome.result.success or should_commit_main or outcome.committed:
        return False
    return bool(autocommit.prepare_upgrade_commit_files(project_path, baseline_changed_paths))


def _no_commit_reason(
    outcome: UpgradeOutcome,
    *,
    dry_run: bool,
    should_commit_main: bool,
    baseline_available: bool,
    metadata_dirty_at_baseline: bool,
    churn_present: bool,
) -> str | None:
    """Return the single explicit reason nothing was committed, or ``None`` (FR-023).

    Precedence: dry run and a committed run need no reason; a failed run says its changes
    were left uncommitted (only when there are changes); a project with ``auto_commit``
    disabled is reported by :func:`_churn_left_uncommitted_by_config`; then an unavailable
    baseline, activation or repair-preparation errors (``finalize_upgrade`` skips the commit
    silently for those), a later failure such as a tool-surface repair that was not applied
    (the failed-run reason again; :func:`_finalizer_step_commit_churn` committed nothing),
    and a ``.kittify/metadata.yaml`` that was dirty before the run.
    Detached HEAD, branch-detection and ``safe_commit`` failures already carry their own
    ``commit_warning``, and held files are named by :func:`_held_files_warnings`.
    """
    if dry_run or outcome.committed:
        return None
    if not outcome.result.success:
        return autocommit.FAILED_RUN_LEFT_UNCOMMITTED_WARNING if churn_present else None
    if not should_commit_main:
        return None
    if not baseline_available:
        return autocommit.BASELINE_UNAVAILABLE_WARNING
    if outcome.activation_errors or outcome.repair_preparation_errors:
        return autocommit.REPAIR_ERRORS_LEFT_UNCOMMITTED_WARNING
    if _main_checkout_run_failed(outcome):
        return autocommit.FAILED_RUN_LEFT_UNCOMMITTED_WARNING if churn_present else None
    if metadata_dirty_at_baseline and not churn_present:
        return autocommit.METADATA_DIRTY_AT_BASELINE_WARNING
    return None


def _held_files_warnings(outcome: UpgradeOutcome, *, dry_run: bool, committed_paths: Sequence[str]) -> list[str]:
    """Name the files held for manual review, worded by what the commit did (FR-021, #8191).

    A migration may write a file and still ask for it to be reviewed, so a held file can be
    in the commit; :func:`autocommit.held_for_review_warnings` says which. Dry runs and
    failed runs print their own state instead.
    """
    if dry_run or not outcome.result.success or not outcome.manual_review_paths:
        return []
    return autocommit.held_for_review_warnings(
        outcome.project_root or Path.cwd(),
        outcome.manual_review_paths,
        committed=outcome.committed,
        committed_paths=committed_paths,
    )


def _report_commit_outcome(
    outcome: UpgradeOutcome,
    *,
    dry_run: bool,
    should_commit_main: bool,
    project_path: Path,
    baseline: set[str] | None,
    commit_warned: bool,
    committed_paths: Sequence[str] = (),
) -> None:
    """Append the held-file warning and the one no-commit reason (FR-021, FR-023).

    A commit that was attempted and failed already printed its own warning
    (*commit_warned*): no second reason is added for it.
    """
    outcome.result.warnings.extend(_held_files_warnings(outcome, dry_run=dry_run, committed_paths=committed_paths))
    if commit_warned:
        return
    needs_churn_probe = not dry_run and not outcome.committed and baseline is not None
    churn_present = bool(needs_churn_probe and autocommit.prepare_upgrade_commit_files(project_path, baseline))
    reason = _no_commit_reason(
        outcome,
        dry_run=dry_run,
        should_commit_main=should_commit_main,
        baseline_available=baseline is not None,
        metadata_dirty_at_baseline=baseline is not None and ".kittify/metadata.yaml" in baseline,
        churn_present=churn_present,
    )
    if reason:
        outcome.result.warnings.append(reason)


def _finalizer_step_report_mission_state(
    outcome: UpgradeOutcome,
    *,
    project_path: Path,
    json_output: bool,
) -> MissionStateReportOutcome:
    """Injected ``report_mission_state`` step (C4 order position 4): report only.

    ``upgrade`` never runs the mission-state repair and never prompts, so
    ``--yes`` stays fully non-interactive (ADR 2026-10-07-1). Under hosted
    drain the gate reports the blockers and names
    ``spec-kitty doctor mission-state --fix``; with drain off it evaluates
    nothing. Skipped under ``--json``, after a failed migration, and after a
    failed commit recovery (the checkout's staging restore just failed).
    """
    if json_output or not outcome.result.success or outcome.commit_recovery_failed:
        return MissionStateReportOutcome(pending=True, message="Mission-state report skipped (json output, failed migration or failed commit recovery).")
    return report_teamspace_mission_state_blockers(project_path, console=console)


def _resolve_upgrade_target(target: str | None) -> str:
    if target is not None:
        return target
    from specify_cli import __version__

    return __version__


def _reject_downgrade_target(validation_error: str | None, *, current_version: str, target_version: str, json_output: bool) -> None:
    """Raise ``typer.Exit(1)`` when *validation_error* is set (a downgrade
    target); a no-op otherwise. Pure extraction — this is a legitimate
    pre-finalizer gate (no ``UpgradeOutcome`` exists yet at this point)."""
    if not validation_error:
        return
    if json_output:
        print(
            json.dumps(
                {
                    "status": "failed",
                    "current_version": current_version,
                    "target_version": target_version,
                    "success": False,
                    "errors": [validation_error],
                    "warnings": [],
                    "auto_committed": False,
                    "auto_commit_paths": [],
                }
            )
        )
    else:
        console.print(f"[red]Error:[/red] {validation_error}")
    raise typer.Exit(1)


def _schema_stamp_notice(project_path: Path, pending: SchemaStampChange | None, *, dry_run: bool, success: bool) -> str | None:
    """The line that reports a ``schema_version`` the run established or replaced, or would (#8152).

    ``upgrade`` records the schema it supports on every successful run. Operator ruling
    2026-12-13: that write is reported when it establishes an absent stamp or replaces
    a value that was not a valid one, and the two are worded apart. The real run reports
    it only when no such change is pending afterwards, so the line states what happened.
    """
    if pending is None or not success:
        return None
    if dry_run:
        return pending.preview_line()
    from specify_cli.migration.schema_version import pending_schema_stamp_change

    return None if pending_schema_stamp_change(project_path) is not None else pending.applied_line()


def _report_schema_stamp(outcome: UpgradeOutcome, project_path: Path, pending: SchemaStampChange | None, *, dry_run: bool, json_output: bool) -> None:
    """Put the stamp line on the outcome: a warning for a replaced stamp, a notice for an established one.

    ``--json`` has no notice list and its top-level keys are frozen, so there an
    established stamp joins ``warnings``, the payload's only message list.
    """
    line = _schema_stamp_notice(project_path, pending, dry_run=dry_run, success=outcome.result.success)
    if line is None or pending is None:
        return
    if pending.severity == "warning" or json_output:
        outcome.result.warnings.append(line)
    else:
        outcome.schema_stamp_notice = line


def _append_rendered_human(payload: dict[str, object], notice: str) -> None:
    """Add ``notice`` as a line of the preview's ``rendered_human``, within the contract's 1024 characters.

    The notice is kept whole; the text already there gives up the room.
    """
    notice = notice[:1023]
    existing = str(payload["rendered_human"])
    payload["rendered_human"] = existing[: max(0, 1023 - len(notice))] + "\n" + notice


def _reject_unreadable_metadata(project_path: Path, *, current_version: str, target_version: str, json_output: bool) -> None:
    """Refuse, exit 6, a project whose ``.kittify/metadata.yaml`` cannot be read (#8152).

    Checked after the too-new and floor refusals (the real run's order) and before any
    migration. Without it the run applied migrations and then failed with a traceback
    when it saved the metadata, while both previews reported the upgrade as ready; the
    previews and this refusal now read the same answer
    (:func:`~specify_cli.migration.schema_version.metadata_parse_error`).
    """
    from specify_cli.migration.schema_version import metadata_parse_error

    reason = metadata_parse_error(project_path)
    if reason is None:
        return
    message = (
        f"BLOCK_PROJECT_CORRUPT: {reason}. Nothing was changed. Restore .kittify/metadata.yaml "
        f"from the project's history (for example `git checkout HEAD -- .kittify/metadata.yaml`) "
        f"or repair the YAML by hand, then run `spec-kitty upgrade` again."
    )
    if json_output:
        print(
            json.dumps(
                {
                    "status": "failed",
                    "current_version": current_version,
                    "target_version": target_version,
                    "success": False,
                    "errors": [message],
                    "warnings": [],
                    "auto_committed": False,
                    "auto_commit_paths": [],
                }
            )
        )
    else:
        console.print(f"[red]Error:[/red] {message}")
    raise typer.Exit(6)


#: ``schema_version`` of the compat-planner envelope inside the frozen ``upgrade-plan``
#: contract, which references compat-planner version 1 by ``$id`` (#8143).
_FULL_PLAN_COMPAT_SCHEMA_VERSION = 1


def _version_1_project(project: object) -> object:
    """*project* with the version-2-only ``below_floor`` state read as the schema state it overrides.

    The planner reports ``below_floor`` in place of ``legacy``, ``stale`` or ``compatible``
    only; the recorded ``schema_version`` tells which, by the planner's own bounds.
    """
    from specify_cli.compat.planner import ProjectState

    if not isinstance(project, dict) or project.get("state") != str(ProjectState.BELOW_FLOOR):
        return project
    schema = project.get("schema_version")
    if schema is None:
        return {**project, "state": str(ProjectState.LEGACY)}
    state = ProjectState.STALE if schema < project["min_supported"] else ProjectState.COMPATIBLE
    return {**project, "state": str(state)}


def _full_plan_compatibility(project_path: Path, refusal: UpgradeTargetRefusal | None = None) -> tuple[dict[str, object], int]:
    """Return the frozen compatibility envelope without network or writes.

    *refusal* is the shared eligibility verdict. It is projected onto the envelope
    exactly as ``--dry-run --json`` projects it (:func:`_project_target_refusal`), so
    the envelope of a plan that reached the eligibility decision never permits an
    upgrade that decision refuses (#8152). A plan blocked before it (a flag conflict,
    a refused worktree selection: :func:`_emit_blocked_full_plan`) passes no verdict
    and embeds the planner's own schema verdict.

    The frozen ``upgrade-plan`` contract embeds compat-planner version 1, so the
    envelope keeps that shape. Version 1 has no ``refusal_code`` field and no floor
    decision, case or project state (#8143): a floor refusal reads there as
    ``BLOCK_INCOMPATIBLE_FLAGS``, the version-1 decision of every other target
    refusal, with the refusal as ``rendered_human``. Within version 1 only its
    ``exit_code``, the real run's 1, tells it from another target refusal (2);
    ``project.state`` is the project's schema state (:func:`_version_1_project`). The plan's own
    ``upgrade_floor_refused`` diagnostic names the refusal.
    """
    from specify_cli.compat.planner import Decision, Fr023Case, Invocation, plan

    result = plan(
        Invocation(
            command_path=_PROJECT_COMPAT_CHECK_COMMAND,
            raw_args=("--project", "--plan-json"),
            is_help=False,
            is_version=False,
            flag_no_nag=True,
            env_ci=True,
            stdout_is_tty=False,
        ),
        read_only=True,
        project_root_resolver=lambda _path: project_path,
        include_migrations=False,
    )
    envelope = dict(result.rendered_json)
    exit_code = result.exit_code
    planner_project = envelope["project"]
    if refusal is not None:
        exit_code = _project_target_refusal(envelope, refusal, exit_code)
    # Version 1 knows no floor token, whoever set it: the projection above, or the
    # planner itself for a recorded version below the floor (#8132).
    if envelope["decision"] == str(Decision.BLOCK_UPGRADE_FLOOR):
        envelope["decision"] = str(Decision.BLOCK_INCOMPATIBLE_FLAGS)
    if envelope["case"] == str(Fr023Case.PROJECT_BELOW_UPGRADE_FLOOR):
        envelope["case"] = str(Fr023Case.NONE)
    envelope["project"] = _version_1_project(planner_project)
    envelope["cli"] = _version_1_cli(envelope["cli"])
    envelope.pop("refusal_code", None)
    envelope["schema_version"] = _FULL_PLAN_COMPAT_SCHEMA_VERSION
    return envelope, exit_code


def _version_1_cli(cli: object) -> object:
    """Project the planner's ``cli`` block onto the version-1 ``latest_source`` vocabulary.

    Version 1 knows two sources, ``pypi`` and ``none``. The release index
    (``simple_index``, the stock source since the move to GitHub Releases) is a
    remote package-index lookup, which version 1 can only name ``pypi``; the
    version-2 contract reports it as itself.
    """
    if isinstance(cli, dict) and cli.get("latest_source") == "simple_index":
        return {**cli, "latest_source": "pypi"}
    return cli


def _empty_full_plan(
    *,
    project_path: Path,
    target: str | None,
    project: bool,
    no_worktrees: bool,
    confirm: bool,
) -> dict[str, object]:
    return {
        "schema_version": 1,
        "mode": "preview",
        "intent": {
            "project_mode": project,
            "requested_target": target,
            "include_worktrees": not no_worktrees,
            "confirm": confirm,
        },
        "target": {"current": None, "requested": target, "relation": "unknown", "valid": False, "reason": ""},
        "compatibility": {},
        "complete": False,
        "decision": "blocked",
        "process_exit_code": 1,
        "roots": [{"id": "project", "scope": "project", "path": str(project_path.resolve())}],
        "migrations": [],
        "effects": [],
        "dispositions": [],
        "diagnostics": [],
        "execution_artifacts": [],
        "commit_policy": {"project_enabled": False, "worktrees_enabled": False, "mission_repair_included": False},
    }


def _emit_blocked_full_plan(
    *,
    project_path: Path,
    target: str | None,
    project: bool,
    no_worktrees: bool,
    confirm: bool,
    code: int,
    diagnostic_code: str,
    message: str,
    worktree_selection: WorktreeSelection | None = None,
) -> None:
    """Print a blocked plan and exit ``code``.

    ``worktree_selection`` (a refused opt-in, or the selection of the plan being
    blocked) adds its ``WORKTREE_SELECTION`` diagnostic after the error (FR-010).
    """
    payload = _empty_full_plan(
        project_path=project_path,
        target=target,
        project=project,
        no_worktrees=no_worktrees,
        confirm=confirm,
    )
    payload["process_exit_code"] = code
    with suppress(Exception):
        payload["compatibility"], _compat_code = _full_plan_compatibility(project_path)
    payload["target"] = {
        "current": None,
        "requested": target,
        "relation": "unknown",
        "valid": diagnostic_code != "invalid_target",
        "reason": message,
    }
    diagnostics: list[dict[str, object]] = [{"code": diagnostic_code, "owner": None, "severity": "error", "message": message}]
    if worktree_selection is not None:
        diagnostics.append(_selection_diagnostic(worktree_selection, project_path))
    payload["diagnostics"] = diagnostics
    print(json.dumps(payload, indent=2))
    raise typer.Exit(code)


def _print_full_plan(payload: dict[str, object], worktree_diagnostics: Sequence[dict[str, object]]) -> None:
    """Print ``payload`` with the worktree ``info`` diagnostics after its own (FR-010)."""
    diagnostics = payload["diagnostics"]
    payload["diagnostics"] = [*(diagnostics if isinstance(diagnostics, list) else []), *worktree_diagnostics]
    print(json.dumps(payload, indent=2))


def _state_json(state: FileState) -> dict[str, object]:
    return {
        "kind": state.kind,
        "sha256": state.sha256,
        "target": state.target,
        "mode": state.mode,
    }


def _run_full_plan_json(
    *,
    project_path: Path,
    requested_target: str | None,
    project: bool,
    include_worktrees: bool,
    confirm: bool,
    worktree_selection: WorktreeSelection | None = None,
) -> None:
    """Render the complete retained assessment. The document is never replayable."""
    from packaging.version import InvalidVersion, Version
    from specify_cli.migration.schema_version import MAX_SUPPORTED_SCHEMA, get_project_schema_version, pending_schema_stamp_change
    from specify_cli.tool_surface.operations import ApplyConsent
    from specify_cli.upgrade.assessment import prepare_upgrade_repairs
    from specify_cli.upgrade.detector import VersionDetector
    from specify_cli.upgrade.floor import (
        INVALID_PROJECT_VERSION,
        PROJECT_TOO_NEW,
        UPGRADE_FLOOR_REFUSED,
        upgrade_eligibility_refusal,
        upgrade_target_refusal,
    )

    target = _resolve_upgrade_target(requested_target)
    current = VersionDetector(project_path).detect_version()
    eligibility = upgrade_eligibility_refusal(project_path, current, target)
    compatibility, _compat_code = _full_plan_compatibility(project_path, eligibility)
    payload = _empty_full_plan(
        project_path=project_path,
        target=requested_target,
        project=project,
        no_worktrees=not include_worktrees,
        confirm=confirm,
    )
    selection = worktree_selection or WorktreeSelection.none()
    # ``--no-worktrees`` excludes the worktree pass, so the plan reports no worktree.
    dispositions = worktree_dispositions(project_path / WORKTREES_DIR, selection) if include_worktrees else []
    worktree_diagnostics = _worktree_plan_diagnostics(selection, dispositions, project_path) if include_worktrees else []
    payload["compatibility"] = compatibility
    relation = "unknown"
    try:
        requested_v = Version(target)
        relation = "unknown" if current == "unknown" else ("lower" if requested_v < Version(current) else "equal" if requested_v == Version(current) else "higher")
    except InvalidVersion:
        relation = "invalid"
    # The ``target`` block describes the target itself, also for a project refused
    # earlier as too new; the exits below follow the eligibility verdict's order.
    too_new = eligibility is not None and eligibility.code == PROJECT_TOO_NEW
    target_refusal = upgrade_target_refusal(current, target, project_path) if too_new else eligibility
    target_error = target_refusal.message if target_refusal is not None else None
    payload["target"] = {
        "current": current,
        "requested": target,
        "relation": relation,
        "valid": target_error is None,
        "reason": target_error or "Target is valid",
    }
    schema_version = get_project_schema_version(project_path)
    # The eligibility verdict is the real run's: too new (exit 5), then the floor
    # (exit 1). The corrupt-metadata block below follows the floor in the real run too
    # (``_reject_unreadable_metadata``, exit 6) for a ``metadata.yaml`` that cannot be
    # read as metadata, a file over the size limit included: the planner and the real
    # run ask the same ``metadata_parse_error`` (#8143, #8152).
    if too_new:
        payload.update(decision="blocked", process_exit_code=5)
        payload["diagnostics"] = [
            {
                "code": "cli_upgrade_required",
                "owner": None,
                "severity": "error",
                "message": f"Project schema {schema_version} exceeds supported schema {MAX_SUPPORTED_SCHEMA}",
            }
        ]
        _print_full_plan(payload, worktree_diagnostics)
        raise typer.Exit(5)
    if eligibility is not None and eligibility.code == UPGRADE_FLOOR_REFUSED:
        payload.update(decision="blocked", process_exit_code=1)
        payload["diagnostics"] = [{"code": "upgrade_floor_refused", "owner": None, "severity": "error", "message": eligibility.message}]
        _print_full_plan(payload, worktree_diagnostics)
        raise typer.Exit(1)
    compatibility_decision = compatibility.get("decision")
    if compatibility_decision == "BLOCK_PROJECT_CORRUPT":
        payload.update(decision="blocked", process_exit_code=6)
        payload["diagnostics"] = [
            {
                "code": "project_corrupt",
                "owner": None,
                "severity": "error",
                "message": str(compatibility.get("rendered_human") or "Project metadata is corrupt"),
            }
        ]
        _print_full_plan(payload, worktree_diagnostics)
        raise typer.Exit(6)
    if schema_version is not None and not isinstance(schema_version, int):
        _emit_blocked_full_plan(
            project_path=project_path,
            target=requested_target,
            project=project,
            no_worktrees=not include_worktrees,
            confirm=confirm,
            code=6,
            diagnostic_code="project_corrupt",
            message="Project metadata schema version is corrupt",
            worktree_selection=selection,
        )
    if target_error:
        payload.update(decision="blocked", process_exit_code=2)
        diagnostic = "invalid_project_version" if target_refusal is not None and target_refusal.code == INVALID_PROJECT_VERSION else "invalid_target"
        payload["diagnostics"] = [{"code": diagnostic, "owner": None, "severity": "error", "message": target_error}]
        _print_full_plan(payload, worktree_diagnostics)
        raise typer.Exit(2)
    from specify_cli.upgrade.migrations.base import legacy_upgrade_scope

    try:
        with legacy_upgrade_scope(project_path):
            prepared = prepare_upgrade_repairs(project_path, consent=ApplyConsent())
    except Exception as exc:  # noqa: BLE001 - assessment failure is contract data
        payload.update(decision="incomplete", process_exit_code=1)
        payload["diagnostics"] = [{"code": "assessment_failed", "owner": None, "severity": "error", "message": _preparation_error_text(exc)}]
        _print_full_plan(payload, worktree_diagnostics)
        raise typer.Exit(1) from None

    owners = prepared.owners
    roots = {owner.root.root_id: owner.root for owner in owners}
    roots[prepared.root.root_id] = prepared.root
    payload["roots"] = [{"id": root.root_id, "scope": root.scope, "path": str(root.path)} for root in sorted(roots.values(), key=lambda item: item.root_id)]
    payload["migrations"] = _real_pending_migrations_contract(project_path, target)
    payload["effects"] = [
        {
            "id": effect.id,
            "phase": effect.phase,
            "owner": effect.owner,
            "logical_owners": list(effect.logical_owners),
            "surface_ids": list(effect.surface_ids),
            "root_id": effect.root.root_id,
            "path": effect.path,
            "action": effect.action,
            "before": _state_json(effect.before),
            "after": _state_json(effect.after),
            "reason": effect.reason,
            "ownership": {"kind": effect.ownership[0].kind, "reference": effect.ownership[0].reference},
        }
        for effect in prepared.effects
    ]
    payload["dispositions"] = [
        {"owner": item.owner, "root_id": item.root_id, "path": item.path, "state": item.state, "reason": item.reason}
        for owner in owners
        for item in owner.dispositions
    ]
    plan_diagnostics: list[dict[str, object]] = [
        {"code": item.code, "owner": item.owner, "severity": item.severity, "message": item.message} for item in prepared.diagnostics
    ]
    # #8152: a stamp the real run would establish or replace is a persistent change of
    # this plan, named by its own code (established and replaced are told apart).
    stamp_change = pending_schema_stamp_change(project_path)
    if stamp_change is not None:
        plan_diagnostics.append({"code": stamp_change.code, "owner": None, "severity": stamp_change.severity, "message": stamp_change.preview_line()})
    payload["diagnostics"] = plan_diagnostics
    artifacts: list[dict[str, object]] = []
    for owner in owners:
        for artifact in getattr(owner.prepared, "execution_artifacts", ()):
            if hasattr(artifact, "directory"):
                directory, pattern, purpose = artifact.directory, artifact.name_pattern, artifact.purpose
            else:
                directory, pattern, purpose = artifact
            artifacts.append(
                {
                    "owner": owner.owner_key,
                    "root_id": owner.root.root_id,
                    "directory": directory,
                    "name_pattern": pattern,
                    "purpose": purpose,
                }
            )
    payload["execution_artifacts"] = artifacts
    payload["complete"] = prepared.complete
    payload["decision"] = "ready" if prepared.complete else "incomplete"
    payload["process_exit_code"] = 0 if prepared.complete else 1
    payload["commit_policy"] = {
        "project_enabled": should_auto_commit(project_path, dry_run=False),
        "worktrees_enabled": any(item.action is DispositionAction.UPGRADE for item in dispositions),
        "mission_repair_included": False,
    }
    _print_full_plan(payload, worktree_diagnostics)
    raise typer.Exit(int(payload["process_exit_code"]))


def _check_upgrade_intent_conflicts(
    *,
    json_output: bool,
    plan_json: bool,
    target: str | None,
    project: bool,
    no_worktrees: bool,
) -> None:
    """Preserve the parser conflict contract before dispatching upgrade work."""
    current_context = current_click_context()
    intent = current_context.meta.get("upgrade_intent") if current_context is not None else None
    if intent is not None and intent.conflicts:
        message = "\n".join(intent.conflicts)
        if json_output or plan_json:
            if plan_json:
                _emit_blocked_full_plan(
                    project_path=Path.cwd(),
                    target=target,
                    project=project,
                    no_worktrees=no_worktrees,
                    confirm=False,
                    code=2,
                    diagnostic_code="incompatible_flags",
                    message=message,
                )
            from specify_cli.compat.planner import Invocation, plan

            payload = dict(
                plan(
                    Invocation(
                        command_path=("upgrade",),
                        raw_args=("--cli", "--project"),
                        is_help=False,
                        is_version=False,
                        flag_no_nag=True,
                        env_ci=True,
                        stdout_is_tty=False,
                    ),
                    read_only=True,
                    project_root_resolver=lambda _path: Path.cwd(),
                    include_migrations=False,
                ).rendered_json
            )
            payload.update(decision="BLOCK_INCOMPATIBLE_FLAGS", case="none", exit_code=2, pending_migrations=[], rendered_human=message[:1024])
            print(json.dumps(payload))
        else:
            console.print(message, markup=False)
        raise typer.Exit(2)


def _load_upgrade_system_with_heal() -> tuple[Any, Any, Any, Any]:
    """Import the upgrade system and auto-discover migrations (#4124 heal seam).

    The lazy imports avoid circular imports; the heal wrapper repairs a stale
    ``.pyc`` bytecode cache (interrupted install) once before treating an
    import failure as real. Returns ``(VersionDetector, MigrationRegistry,
    MigrationRunner, validate_upgrade_target)``.
    """
    from specify_cli.bytecode_heal import invoke_with_bytecode_heal

    def _load() -> tuple[Any, Any, Any, Any]:
        from specify_cli.upgrade.detector import VersionDetector
        from specify_cli.upgrade.migrations import auto_discover_migrations
        from specify_cli.upgrade.registry import MigrationRegistry
        from specify_cli.upgrade.floor import validate_upgrade_target
        from specify_cli.upgrade.runner import MigrationRunner

        auto_discover_migrations()
        return VersionDetector, MigrationRegistry, MigrationRunner, validate_upgrade_target

    def _report_heal(removed: int) -> None:
        console.print(f"[yellow]Repaired {removed} stale bytecode cache file(s) left by an interrupted install; migrations reloaded from source.[/yellow]")

    return invoke_with_bytecode_heal(_load, on_healed=_report_heal)


def upgrade(
    dry_run: bool = typer.Option(False, "--dry-run", help="Preview changes without applying"),
    force: bool = typer.Option(False, "--force", help="Skip confirmation prompts"),
    target: str | None = typer.Option(None, "--target", help="Target version (defaults to current CLI version)"),
    json_output: bool = typer.Option(False, "--json", help="Output results as JSON"),
    plan_json: bool = typer.Option(False, "--plan-json", help="Output the complete preview plan as JSON"),
    verbose: bool = typer.Option(False, "--verbose", "-v", help="Show detailed migration information"),
    no_worktrees: bool = typer.Option(False, "--no-worktrees", help="Skip upgrading worktrees"),
    # Annotated, so a direct call of ``upgrade()`` (tests) gets plain defaults (#7173).
    include_worktree: Annotated[
        list[Path] | None,
        typer.Option("--include-worktree", help="Upgrade and commit into this non-Mission worktree (repeatable)"),
    ] = None,
    all_worktrees: Annotated[
        bool,
        typer.Option("--all-worktrees", help="Upgrade and commit into every non-Mission worktree under .worktrees/"),
    ] = False,
    # --- WP09 new flags (T034) ---
    cli: bool = typer.Option(False, "--cli", help="Restrict to CLI guidance only; works outside any project (FR-014)"),
    project: bool = typer.Option(False, "--project", help="Restrict to current-project compat + migrations (FR-015)"),
    yes: bool = typer.Option(
        False,
        "--yes",
        "-y",
        help=(
            "Non-interactive confirmation; alias for --force (FR-017). Upgrade never runs the mission-state repair; use `spec-kitty doctor mission-state --fix`."
        ),
    ),
    no_nag: bool = typer.Option(False, "--no-nag", help="Suppress upgrade-nag output explicitly"),
    agent_check: bool = typer.Option(False, "--agent-check", help="Emit agent-host upgrade prompt JSON", hidden=True),
    agent_choice: str | None = typer.Option(None, "--agent-choice", help="Record an agent-host upgrade choice", hidden=True),
    agent_latest: str | None = typer.Option(None, "--agent-latest", help="Latest version for --agent-choice", hidden=True),
) -> None:
    """Upgrade a Spec Kitty project to the current version.

    Detects the project's current version and applies all necessary migrations
    to bring it to the installed CLI version.

    **New flags (WP09)**:
      ``--cli``     Emit CLI upgrade guidance only.  No project detection;
                    succeeds outside any project (FR-014).
      ``--project`` Run project migrations only; suppresses CLI nag.
                    Errors outside a project.
      ``--yes``/``-y``  Non-interactive confirmation (alias for ``--force``).
                        Does NOT bypass schema-incompatibility blocks (CHK037/A-006).
      ``--no-nag``  Suppress upgrade-nag banner even when a CLI update exists.

    Mutual exclusion: ``--cli`` and ``--project`` together exit 2.

    **Exit codes** (R-08):
      0  Success / ALLOW / ALLOW_WITH_NAG / a completed ``--dry-run`` preview
      2  ``--cli --project`` flag conflict; ``--no-worktrees`` or ``--cli``
         combined with ``--include-worktree`` / ``--all-worktrees``; an
         ``--include-worktree`` path that is not a worktree directly under
         ``.worktrees/`` (UPGRADE_WORKTREE_NOT_FOUND)
      4  Project migration required (BLOCK_PROJECT_MIGRATION)
      5  Project is too new for this CLI (BLOCK_CLI_UPGRADE) — not bypassable
      6  Project metadata corrupt (BLOCK_PROJECT_CORRUPT)
      1  General error; a project below the upgrade floor (UPGRADE_FLOOR_REFUSED),
         previews included; a run in a worktree under ``.worktrees/``, on a Mission
         branch where the upgrade commit would escape review, or a writing run on
         a detached HEAD (UPGRADE_IN_WORKTREE / UPGRADE_ON_MISSION_BRANCH /
         UPGRADE_ON_DETACHED_HEAD); a managed file left for your review, or a ``--dry-run``
         preview that could not be completed

    See also: ``docs/guides/how-to/installation/install-and-upgrade.md``

    Examples:
        spec-kitty upgrade              # Upgrade to current version
        spec-kitty upgrade --dry-run    # Preview changes
        spec-kitty upgrade --target 0.6.5  # Upgrade to specific version
        spec-kitty upgrade --cli        # Show CLI upgrade hint, no project needed
        spec-kitty upgrade --project    # Project migrations only
        spec-kitty upgrade --yes        # Non-interactive (same as --force)
        spec-kitty upgrade --dry-run --json  # Machine-readable plan
    """
    _check_upgrade_intent_conflicts(
        json_output=json_output,
        plan_json=plan_json,
        target=target,
        project=project,
        no_worktrees=no_worktrees,
    )

    _dispatch_agent_flags(
        agent_check=agent_check,
        agent_choice=agent_choice,
        agent_latest=agent_latest,
        json_output=json_output,
    )

    # #7173 (FR-008): a conflicting worktree opt-in is refused before any guidance path.
    _check_worktree_flag_conflicts(
        include=include_worktree,
        all_worktrees=all_worktrees,
        no_worktrees=no_worktrees,
        cli=cli,
        plan_json=plan_json,
        json_output=json_output,
        target=target,
        project=project,
    )

    # T034 — mutual exclusion check
    if cli and project:
        console.print("[red]Error:[/red] --cli and --project are mutually exclusive.")
        console.print("[dim]Use --cli for CLI guidance only, or --project for project migrations only.[/dim]")
        raise typer.Exit(2)

    # T034 — --yes aliases --force (both remain functional)
    confirm = (yes is True) or (force is True)

    # T035 — --cli mode: project-agnostic CLI guidance
    if cli:
        _run_cli_mode(
            json_output=json_output,
            dry_run=dry_run,
            no_nag=no_nag,
        )
        return  # _run_cli_mode always raises typer.Exit; belt-and-suspenders

    # --- Project-mode and default upgrade flow ---

    # T036/T019 — in --project mode, fail fast outside a project; the
    # default (bare) invocation falls back to --cli guidance instead.
    project_path = Path.cwd()
    kittify_dir = project_path / ".kittify"
    if plan_json and not _is_in_project(project_path):
        _emit_blocked_full_plan(
            project_path=project_path,
            target=target,
            project=project,
            no_worktrees=no_worktrees,
            confirm=False,
            code=1,
            diagnostic_code="project_not_initialized",
            message="Not a Spec Kitty project",
        )
    _guard_project_or_fallback_to_cli(
        project_path,
        project=project,
        json_output=json_output,
        dry_run=dry_run,
        no_nag=no_nag,
    )

    # R-3: upgrade commits onto the checked-out branch; never where that commit escapes review.
    _refuse_upgrade_outside_root_checkout(
        project_path,
        plan_json=plan_json,
        json_output=json_output,
        target=target,
        project=project,
        no_worktrees=no_worktrees,
        dry_run=dry_run,
    )

    # #7173 (FR-007/FR-008): non-Mission worktrees are written only when opted in;
    # a bad opt-in is refused here, before any write.
    worktree_selection = _worktree_selection_from_options(
        project_path,
        include_worktree,
        all_worktrees,
        no_worktrees,
        plan_json=plan_json,
        json_output=json_output,
        target=target,
        project=project,
    )

    if plan_json:
        _run_full_plan_json(
            project_path=project_path,
            requested_target=target,
            project=project,
            include_worktrees=not no_worktrees,
            confirm=False,
            worktree_selection=worktree_selection,
        )

    # CHK037 / A-006 — Check if project is too new for this CLI.
    # This check runs BEFORE the existing upgrade flow so that
    # --yes / --force do NOT bypass the block.
    # The upgrade command is SAFE (remediation path), so the planner's
    # decide() would ALLOW it, but the command itself must refuse to
    # run migrations against a project with schema > MAX_SUPPORTED.
    _check_project_not_too_new(project_path, json_output=json_output)

    # T037 — --json with compat-planner contract (for --project or default with --json)
    # When --json is passed (with or without --dry-run), we emit the contract
    # from compat/compat-planner.json in addition to (or instead of) the
    # old project-upgrade JSON.  For --project mode, the planner is always
    # consulted; for default mode, the planner runs only when --json is used.
    if json_output and (project or dry_run):
        # Emit compat-planner contract. FR-009: the pending set is computed
        # against the same target the real run would use (explicit --target, or
        # the installed CLI version) so the preview matches the applied set.
        _run_planner_json(
            dry_run=dry_run,
            no_nag=no_nag,
            project_path=project_path,
            target_version=_resolve_upgrade_target(target),
        )
        return  # _run_planner_json always raises typer.Exit

    if not json_output:
        show_banner()

    baseline_changed_paths = capture_upgrade_baseline(project_path)

    # Import upgrade system (lazy to avoid circular imports), healing a stale
    # bytecode cache once if the import chain is broken by an interrupted
    # install (#4124).
    VersionDetector, MigrationRegistry, MigrationRunner, validate_upgrade_target = _load_upgrade_system_with_heal()

    # Detect current version
    detector = VersionDetector(project_path)
    current_version = detector.detect_version()

    # Determine target version
    target_version = _resolve_upgrade_target(target)

    validation_error = validate_upgrade_target(current_version, target_version, project_path)
    _reject_downgrade_target(
        validation_error,
        current_version=current_version,
        target_version=target_version,
        json_output=json_output,
    )
    _reject_unreadable_metadata(project_path, current_version=current_version, target_version=target_version, json_output=json_output)

    if not json_output:
        console.print(f"[cyan]Current version:[/cyan] {current_version}")
        console.print(f"[cyan]Target version:[/cyan]  {target_version}")
        console.print()

    # Get needed migrations
    # Handle "unknown" version by treating it as very old (0.0.0)
    version_for_migration = "0.0.0" if current_version == "unknown" else current_version
    migrations_needed = MigrationRegistry.get_applicable(version_for_migration, target_version, project_path=project_path)

    _preview_worktree_dispositions(
        project_path,
        worktree_selection,
        no_worktrees=no_worktrees,
        json_output=json_output,
        dry_run=dry_run,
        prompts=bool(migrations_needed) and not confirm,
        pass_runs=bool(migrations_needed) or current_version == target_version,
    )

    manual_review_paths: list[str] = []
    from specify_cli.migration.schema_version import pending_schema_stamp_change

    pending_stamp_change = pending_schema_stamp_change(project_path)
    # #4275: every write of the version trio below (runner, no-migrations stamp, final
    # surface repair) happens inside one boundary that puts the pre-run stamp back when
    # the run fails or raises, so a failed upgrade never leaves the new version recorded.
    with version_stamp_boundary(
        kittify_dir,
        dry_run=dry_run,
        on_restored=None if json_output else lambda notice: console.print(f"[yellow]{notice}[/yellow]"),
    ) as settle_version_stamp:
        if not migrations_needed:
            outcome = _build_no_migrations_outcome(
                project_path=project_path,
                kittify_dir=kittify_dir,
                current_version=current_version,
                target_version=target_version,
                dry_run=dry_run,
                no_worktrees=no_worktrees,
                worktree_selection=worktree_selection,
            )
        else:
            run_migrations = functools.partial(
                _run_migrations,
                project_path,
                target_version=target_version,
                dry_run=dry_run,
                confirm=confirm,
                no_worktrees=no_worktrees,
                worktree_selection=worktree_selection,
                json_output=json_output,
            )
            # A dry run renders the plan from its own result (one dry run, #7993);
            # a real run forecasts first, because the prompt comes before it.
            result = run_migrations() if dry_run else None
            _show_migration_plan_and_confirm(
                migrations_needed,
                project_path=project_path,
                json_output=json_output,
                dry_run=dry_run,
                verbose=verbose,
                confirm=confirm,
                target_version=target_version,
                no_worktrees=no_worktrees,
                dry_run_result=result,
            )
            if result is None:
                result = run_migrations()
            manual_review_paths = _collect_manual_review_paths(result.migration_results)
            outcome = UpgradeOutcome(
                result=result,
                manual_review_paths=[Path(p) for p in manual_review_paths],
                worktree_failures=list(result.worktree_failures),
                had_migrations=True,
                project_root=project_path,
            )

        # T017/C4 — one shared tail: wire the finalizer with the step
        # implementations as injected callables (the finalizer itself does not
        # import cli.commands — see upgrade/finalize.py's module docstring).
        # A failed run commits nothing (FR-019); held files never suppress the commit (FR-021).
        should_commit_main = outcome.result.success and should_auto_commit(project_path, dry_run=dry_run)
        render_ctx = _FinalizerRenderContext()
        preparation_errors: tuple[str, ...] = ()
        if not dry_run and outcome.result.success:
            # After the migrations and outside the legacy activation scope (the
            # runner closed it): the provisioning target is re-resolved here, so
            # it names the ledger the ledger migration just wrote (T049).
            preparation_errors = _prepare_finalizer_repairs(project_path, render_ctx)

        from specify_cli.upgrade.finalize import finalize_upgrade

        outcome = finalize_upgrade(
            outcome,
            provision_activations=functools.partial(_finalizer_step_provision, project_path, dry_run=dry_run, prepared=render_ctx.prepared_repairs),
            run_surface_repair=functools.partial(
                _finalizer_step_surface_repair,
                outcome,
                render_ctx,
                project_path=project_path,
                dry_run=dry_run,
                json_output=json_output,
            ),
            commit_churn=functools.partial(
                _finalizer_step_commit_churn,
                outcome,
                render_ctx,
                project_path=project_path,
                baseline_changed_paths=baseline_changed_paths,
            ),
            report_mission_state=functools.partial(
                _finalizer_step_report_mission_state,
                outcome,
                project_path=project_path,
                json_output=json_output,
            ),
            should_commit=should_commit_main,
            repair_preflight=_finalizer_repair_preflight(render_ctx.prepared_repairs, preparation_errors),
            install_merge_driver_config=functools.partial(_finalizer_step_merge_driver_config, outcome, project_path=project_path, dry_run=dry_run),
        )
        settle_version_stamp(outcome)

    surface_repair_summary = render_ctx.surface_repair_summary
    if render_ctx.commit_warning:
        outcome.result.warnings.append(render_ctx.commit_warning)
    _report_schema_stamp(outcome, project_path, pending_stamp_change, dry_run=dry_run, json_output=json_output)
    _report_commit_outcome(
        outcome,
        dry_run=dry_run,
        should_commit_main=should_commit_main,
        project_path=project_path,
        baseline=baseline_changed_paths,
        commit_warned=bool(render_ctx.commit_warning),
        committed_paths=render_ctx.commit_paths,
    )
    auto_commit_paths = list(render_ctx.commit_paths)
    # Human-mode-only (FR-003/US2 scenario 1): the JSON contract already
    # reports the config opt-out honestly via `auto_committed: false`, so
    # this extra churn-detection git-status call is skipped for `--json`.
    left_uncommitted = not json_output and _churn_left_uncommitted_by_config(
        outcome,
        dry_run=dry_run,
        should_commit_main=should_commit_main,
        project_path=project_path,
        baseline_changed_paths=baseline_changed_paths,
    )

    if json_output:
        json_payload = (
            _build_migration_json_payload(
                outcome,
                migrations_needed,
                manual_review_paths=manual_review_paths,
                auto_commit_paths=auto_commit_paths,
                surface_repair_summary=surface_repair_summary,
            )
            if migrations_needed
            else _build_no_migrations_json_payload(
                outcome,
                auto_commit_paths=auto_commit_paths,
                surface_repair_summary=surface_repair_summary,
            )
        )
        print(json.dumps(json_payload))
    else:
        _report_worktree_dispositions(outcome, project_path=project_path, no_worktrees=no_worktrees, json_output=json_output, dry_run=dry_run)
        _render_text_report(
            outcome,
            manual_review_paths=manual_review_paths,
            auto_commit_paths=auto_commit_paths,
            left_uncommitted=left_uncommitted,
            project_path=project_path,
            dry_run=dry_run,
            surface_repair_summary=surface_repair_summary,
            command_skills_renamed=render_ctx.command_skills_renamed,
        )

    # D-5 — the exit code is derived exactly once, here, from the finalized
    # outcome. No other site in the tail may raise typer.Exit. A successful
    # outcome falls through to a bare return (exit code 0 either via Click's
    # normal command-return path, or — for tests that call this function
    # directly — without raising at all, matching the pre-refactor contract).
    if outcome.exit_code != 0:
        raise typer.Exit(outcome.exit_code)


def _print_upgrade_section(header: str, items: list[str], item_prefix: str) -> None:
    """Print a titled list section, emitting nothing when *items* is empty."""
    if not items:
        return
    console.print(header)
    for item in items:
        console.print(f"{item_prefix}{escape(item)}", soft_wrap=True)


def _display_upgrade_results(result: UpgradeResult) -> None:
    """Render the migrations-only part of a run: the dry-run panel and the migration lists.

    Pure rendering (T022, FR-008/#3392): this function never raises. Everything
    that explains or summarises the run (warnings, errors, manual-review paths and
    the closing line) is rendered by :func:`_render_outcome_tail` from the finalized
    ``UpgradeOutcome``, and the caller derives the exit code exactly once, from
    ``UpgradeOutcome.exit_code`` (D-5), after every renderer has run.

    The heading and marker above the migration list follow the mode from one place:
    a dry run applies nothing, so it says what it *would* apply and marks each entry
    with a non-success arrow (#6234); a real run keeps the applied wording and `✓`.
    """
    console.print()

    if result.dry_run:
        console.print(
            Panel(
                "[yellow]DRY RUN[/yellow] - No changes were made",
                border_style="yellow",
            )
        )
        applied_header = "[yellow]Migrations that would be applied:[/yellow]"
        applied_prefix = "  [yellow]→[/yellow] "
    else:
        applied_header = "[green]Migrations applied:[/green]"
        applied_prefix = "  [green]✓[/green] "

    _print_upgrade_section(applied_header, result.migrations_applied, applied_prefix)
    _print_upgrade_section(
        "[dim]Migrations skipped (already applied or not needed):[/dim]",
        result.migrations_skipped,
        "  [dim]○[/dim] ",
    )
    _print_predicted_verdicts(result)


def _print_predicted_verdicts(result: UpgradeResult) -> None:
    """Name the dry-run verdicts this run PREDICTED and the migration each one follows (#6552).

    A dry run applies nothing, so a migration whose ``detect()`` reads an earlier
    migration's write is reported applied on the strength of its declared
    ``sequenced_after`` predecessors rather than a direct detection. Without this line the
    operator cannot tell the two apart in the run's applied list; a real run never
    predicts, so this section is empty there.
    """
    predicted = {
        migration_id: migration_result.predicted_after for migration_id, migration_result in result.migration_results.items() if migration_result.predicted_after
    }
    if not result.dry_run or not predicted:
        return
    console.print("[dim]Predicted by an earlier migration in this run (dry run):[/dim]")
    for migration_id, predecessors in predicted.items():
        console.print(
            f"  [dim]•[/dim] {escape(migration_id)} [dim]would apply after {escape(', '.join(predecessors))}[/dim]",
            soft_wrap=True,
        )


# ---------------------------------------------------------------------------
# T037 — planner JSON helper (emits compat-planner.json contract)
# ---------------------------------------------------------------------------


def _real_pending_migrations_contract(project_path: Path, target_version: str) -> list[dict[str, object]]:
    """Return the contract-shaped pending-migration list the real run applies.

    Drives the preview through :meth:`VersionDetector.applicable_migrations`
    (→ :meth:`MigrationRegistry.get_applicable`) — the *same* selector the real
    ``upgrade`` run uses — so the reported pending set can never under-report
    the applied set (FR-009 / SC-004). The dict shape matches
    ``compat.messages.render_json``'s ``pending_migrations`` entries.

    Args:
        project_path: Root of the project directory.
        target_version: Version the real run would target.

    Returns:
        A list of ``{migration_id, target_schema_version, description,
        files_modified}`` dicts, in application order.
    """
    from specify_cli.compat.planner import _migration_step_from
    from specify_cli.upgrade.detector import VersionDetector

    steps = [_migration_step_from(m) for m in VersionDetector(project_path).applicable_migrations(target_version)]
    return [
        {
            "migration_id": step.migration_id,
            "target_schema_version": int(step.target_schema_version),
            "description": step.description,
            "files_modified": ([str(f) for f in step.files_modified] if step.files_modified is not None else None),
        }
        for step in steps
    ]


def _run_planner_json(
    *,
    dry_run: bool,
    no_nag: bool,
    project_path: Path,
    target_version: str,
    latest_version_provider: object = None,
) -> None:
    """Emit the compat-planner JSON contract to stdout and raise typer.Exit.

    Suppresses all human output.  Exit code follows R-08 unless ``dry_run``
    is True, except for a stronger refusal or incomplete supporting-repair preview.

    FR-009: the compat planner gates its own ``pending_migrations`` on a block
    decision, so a schema-compatible-but-stale project would preview ``[]``.
    Here we overwrite that field with the *real* applied set (the same
    ``MigrationRegistry.get_applicable`` selection the real run uses) so the
    preview never under-reports the migrations a real run would apply.

    The ``mission_type_activations`` provisioning seed (the second FR-009
    divergence) is surfaced on the human ``--dry-run`` preview
    (:func:`_print_dry_run_provisioning_notice`) rather than here: the
    ``compat-planner.json`` contract is externally frozen
    (``additionalProperties: false``) and owns no provisioning field, so the
    machine surface stays contract-clean.

    Args:
        dry_run: Preview without writes; incomplete repair assessment fails closed.
        no_nag: Suppress nag flag passed to the Invocation.
        project_path: Root of the project being previewed.
        target_version: Resolved target version for the pending-set computation.
        latest_version_provider: Optional override for tests.
    """
    from specify_cli.compat.planner import Invocation, is_ci_env, plan

    raw_args: tuple[str, ...] = ("--project",)
    if dry_run:
        raw_args = raw_args + ("--dry-run",)

    # Keep the real environment for output policy; JSON preview still queries
    # the version when stdout is piped or CI is set.
    invocation = Invocation(
        # Emit the compatibility plan for normal project-mutating commands.
        # ``upgrade`` itself is registered SAFE so users can remediate stale
        # schemas; using it here would hide project_migration_needed.
        command_path=_PROJECT_COMPAT_CHECK_COMMAND,
        raw_args=raw_args,
        is_help=False,
        is_version=False,
        flag_no_nag=no_nag,
        env_ci=is_ci_env(),
        stdout_is_tty=sys.stdout.isatty(),
    )

    kwargs: dict[str, object] = {}
    if latest_version_provider is not None:
        kwargs["latest_version_provider"] = latest_version_provider

    from specify_cli.upgrade.detector import VersionDetector
    from specify_cli.upgrade.floor import UPGRADE_FLOOR_REFUSED, upgrade_eligibility_refusal

    current_version = VersionDetector(project_path).detect_version()
    target_refusal = upgrade_eligibility_refusal(project_path, current_version, target_version)
    result = plan(invocation, read_only=True, query_latest=True, include_migrations=False, **kwargs)  # type: ignore[arg-type]

    payload = dict(result.rendered_json)
    semantic_code = result.exit_code
    if target_refusal is not None:
        payload["pending_migrations"] = []
        semantic_code = _project_target_refusal(payload, target_refusal, semantic_code)
    else:
        payload["pending_migrations"] = _real_pending_migrations_contract(project_path, target_version)

    # This preview exits 0 with its verdict in the document, except for the two coded
    # eligibility refusals, which exit as the real run does: a project too new for this
    # CLI (5) and one below the upgrade floor (1). A schema block is no refusal of the
    # upgrade (``upgrade`` is its remedy). Any other target refusal keeps the documented
    # document code 2 with process exit 0, while the real run exits 1 (#8152 residual).
    floor_refused = target_refusal is not None and target_refusal.code == UPGRADE_FLOOR_REFUSED
    exit_code = semantic_code if not dry_run or semantic_code == 5 or floor_refused else 0
    if dry_run and target_refusal is None and semantic_code not in {2, 5, 6}:
        # #8152: the preview names the stamp the real run would establish or replace,
        # in the words the text preview uses. ``project.state`` is ``legacy`` only when
        # no stamp is recorded; ``--plan-json`` carries the machine code of the change.
        from specify_cli.migration.schema_version import pending_schema_stamp_change

        stamp_change = pending_schema_stamp_change(project_path)
        if stamp_change is not None:
            _append_rendered_human(payload, stamp_change.preview_line())
        notice, incomplete = _supporting_repair_preview(project_path)
        if notice:
            _append_rendered_human(payload, notice)
        if incomplete:
            exit_code = 1
            payload["exit_code"] = exit_code
    print(json.dumps(payload, indent=2))
    raise typer.Exit(exit_code)


def _project_target_refusal(payload: dict[str, object], refusal: UpgradeTargetRefusal, semantic_code: int) -> int:
    """Project a target refusal onto the preview without changing truthful schema compatibility.

    A refusal by the upgrade floor (``refusal.code == UPGRADE_FLOOR_REFUSED``) is carried
    in structured fields a machine consumer can branch on (#8143): its own decision and
    case, the ``below_floor`` project state, the ``refusal_code`` and the real run's exit
    code.

    *refusal* is the shared ``upgrade_eligibility_refusal`` verdict, so its order is
    the real run's: a project too new for this CLI (``PROJECT_TOO_NEW``, which the
    planner already blocks as ``BLOCK_CLI_UPGRADE``, exit 5), then the floor (exit 1),
    both before the project's schema state. So the floor refusal overrides
    ``BLOCK_PROJECT_MIGRATION`` and ``BLOCK_PROJECT_CORRUPT`` (keeping the project's
    ``metadata_error``). Any other target refusal (an unparseable version or a
    downgrade) yields to all three planner blocks.
    """
    from specify_cli.compat.planner import Decision, Fr023Case, ProjectState, exit_code_for
    from specify_cli.upgrade.floor import PROJECT_TOO_NEW, UPGRADE_FLOOR_REFUSED

    if refusal.code == PROJECT_TOO_NEW:
        return semantic_code
    floor_refusal = refusal.code == UPGRADE_FLOOR_REFUSED
    reason = refusal.message
    if floor_refusal:
        payload["refusal_code"] = refusal.code
    stronger = set() if floor_refusal else {"BLOCK_PROJECT_CORRUPT", "BLOCK_CLI_UPGRADE", "BLOCK_PROJECT_MIGRATION"}
    if payload["decision"] in stronger:
        payload["rendered_human"] = str(payload["rendered_human"])[:512] + "\n" + reason[:511]
        return semantic_code
    if floor_refusal:
        exit_code = exit_code_for(Decision.BLOCK_UPGRADE_FLOOR)
        current_project = payload["project"]
        project = dict(current_project) if isinstance(current_project, dict) else {}
        project["state"] = str(ProjectState.BELOW_FLOOR)
        payload.update(
            decision=str(Decision.BLOCK_UPGRADE_FLOOR),
            case=str(Fr023Case.PROJECT_BELOW_UPGRADE_FLOOR),
            exit_code=exit_code,
            project=project,
            # The real run applies nothing, whatever the planner listed (#8143).
            pending_migrations=[],
            rendered_human=reason[:1024],
        )
        return exit_code
    payload.update(decision="BLOCK_INCOMPATIBLE_FLAGS", case="none", exit_code=2, rendered_human=reason)
    return 2


__all__ = ["upgrade"]
