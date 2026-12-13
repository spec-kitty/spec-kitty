"""Merge command implementation.

Lane worktrees are the only supported execution topology. ``spec-kitty consolidate``
always follows the same two-step flow, and the two steps are two *distinct*
"merge" operations (see the sense entries in ``docs/context/orchestration.md``):
1. Lane consolidation (``merge`` Sense 1, LOCAL): consolidate each lane branch
   into the mission branch — no remote push.
2. Branch integration / git merge (``merge`` Sense 2): integrate the mission
   branch into the target branch.
Neither step is publish-to-origin/main (``merge`` Sense 3): that operator-only
publish happens only under ``--push`` and is never implied by the command name.

Planning-artifact-only missions are the exception: their artifacts are already
committed to the target branch, so merge performs closeout bookkeeping directly
on that target branch without requiring a mission branch.

Recovery semantics (WP01 / 067):
- ConsolidationState is created at merge start and updated after each WP mark-done.
- On interruption, rerunning ``merge`` detects the existing state and resumes.
- ``--resume`` explicitly triggers resume; ``--abort`` cleans up state and exits.
- ``cleanup_merge_workspace`` preserves state.json so recovery works.
- ``clear_state`` is called only after confirmed full completion.
"""

# ─────────────────────────────────────────────────────────────────────────────
# #2057 DECOMPOSITION SHIM (matches the #2056 / #1623 convention).
#
# This module is the thin Typer command-registration shim for ``spec-kitty
# consolidate`` (renamed from ``merge`` in #3080). The former ~3383-LOC /
# maxCC-102 god-module was decomposed into cohesive, independently-tested
# seams under ``specify_cli/consolidation/``:
#
#   _constants.py            shared literals / type aliases / logger
#   git_probes.py            branch/tree/porcelain git primitives (+ public
#                            ``path_is_under_worktrees``)
#   resolve.py               slug / merge-state / target-branch resolution
#   preflight.py             git / target / mission-branch / canonical-status /
#                            review-artifact / hollow-review preflights
#   push_preflight.py        publish-layer push/target-sync preflight (#1706)
#   forecast.py              ``--dry-run`` preview + JSON/human payload build
#   mission_number/          stdlib-only ``is_assigned_mission_number`` leaf (__init__)
#                            + the mission-number bake cluster (bake.py, #2600)
#   done_bookkeeping.py      done/approved emission + done asserts + reconcile
#   bookkeeping_projection.py status-surface trust + snapshot/restore + projection
#   executor.py              ``_run_lane_based_consolidation[_locked]`` (entry, lock, rollback door)
#   run_state.py, phase_*.py, coord_strand.py, entry_preflight.py,
#   resume_recovery.py       the executor's phase helpers, split by phase (#2026)
#
# RULES (do NOT regress):
#   * This shim owns ONLY the ``consolidate`` command (plus the hidden
#     ``merge`` migration-error stub), its dispatch helpers, and the
#     re-export ``__all__`` (kept byte-stable so the 3 src consumers +
#     ~41 importing test files need zero edits — INV-4 / FR-006).
#   * One-way imports: seams never import this shim (no cycles — C-006/INV-2).
#   * Extract new responsibilities into a seam; never grow this module.
#
# De-godding effort: https://github.com/Priivacy-ai/spec-kitty/issues/2057
# ─────────────────────────────────────────────────────────────────────────────

from __future__ import annotations


from specify_cli.core.constants import KITTIFY_DIR
from mission_runtime import MissionArtifactKind, placement_seam
import json
from dataclasses import dataclass
from typing import TYPE_CHECKING, NamedTuple, NoReturn

import click
import typer
from rich.markup import escape

from kernel.git.read_cache import git_read_cache_scope

from specify_cli.version_utils import cli_version
from specify_cli.cli.console import console
from specify_cli.cli.helpers import show_banner
from specify_cli.context.mission_resolver import mission_not_found_message
from specify_cli.core.context_validation import require_main_repo
from specify_cli.core.paths import (
    MissionMetaReadError,
    UnsafePathSegmentError,
    get_main_repo_root,
    resolve_merge_retention,
)
from specify_cli.git.origin_freshness import ORIGIN_CHECK_CHOICES, ORIGIN_CHECK_ENV
from specify_cli.git.sparse_checkout import (
    SparseCheckoutPreflightError,
)
from specify_cli.lanes.persistence import CorruptLanesError, MissingLanesError
from specify_cli.consolidation.baseline import (
    BaselineMergeCommitError,
    _read_committed_meta_json,
    _recorded_baseline_from_working_meta,
    assert_baseline_merge_commit_on_target as _assert_baseline_merge_commit_on_target,
    record_baseline_merge_commit as _record_baseline_merge_commit,
)
from specify_cli.consolidation.config import MergeStrategy, load_merge_config

# WP02 (#2057): shared literals/type-aliases/logger live in the merge seam's
# ``_constants`` module so later seams import them from one home (S1192-safe).
# Re-imported here (and re-exported via ``__all__``) so the public surface and
# every importer stay byte-stable (FR-003, C-008, INV-8).
from specify_cli.consolidation._constants import (
    GLOBAL_MERGE_LOCK_ID,
    HollowReviewWarnings,
    LINEAR_HISTORY_REJECTION_TOKENS,
    MissionBranchBlocker,
    TARGET_BRANCH_NOT_SYNCHRONIZED,
    TARGET_BRANCH_SYNC_INVARIANT,
    _SAFE_PATH_SEGMENT_DIAGNOSTIC,
    _STATUS_EVENTS_FILENAME,
    _STATUS_FILENAME,
    logger,
)

# WP03 (#2057): low-level git probes/primitives live in the merge seam's
# ``git_probes`` module. Re-imported here (and re-exported via ``__all__``) so
# external consumers (doctor.py, agent/mission.py) and ~41 test files keep
# importing them — esp. the PUBLIC ``path_is_under_worktrees`` — with zero edits
# (FR-006, C-006). One-way import: ``git_probes`` never imports this shim.
from specify_cli.consolidation.git_probes import (
    _branch_trees_equal,
    _classify_porcelain_lines,
    _emit_remediation_hint,
    _has_branch_ref,
    _is_git_repo,
    _is_linear_history_rejection,
    _lane_already_integrated,
    _paths_have_status_changes,
    _raw_porcelain_status,
    _refresh_primary_checkout_after_merge,
    path_is_under_worktrees,
)

# #5653: the --dry-run "attestation not applied" notice is a pure decision.
from specify_cli.consolidation.approved_bound import ATTEST_APPROVED_FLAG
from specify_cli.consolidation.canceled_attestation import dry_run_attestation_notice
from specify_cli.consolidation.wp_evidence import ATTEST_NO_IMPLEMENTATION_FLAG

# WP06 (#2057): the merge --dry-run forecast (preview + payload build) lives in
# the merge seam's ``forecast`` module; the command body delegates to it.
from specify_cli.consolidation.forecast import run_dry_run_forecast
from specify_cli.consolidation.retention import (
    MISSION_RETENTION_CLEANUP_CONFLICT,
    load_mission_retention,
    retention_cleanup_conflicts,
)

# WP08 (#2057): done/approved transition emission, the done asserts, resume
# reconcile, and the per-WP recording loop live in the merge seam's
# ``done_bookkeeping`` module. _mark_wp_merged_done + the asserts are re-exported
# from the shim so orchestrator_api/consolidation.py and tests import unchanged
# (FR-006). One-way import: ``done_bookkeeping`` never imports this shim.
from specify_cli.consolidation.done_bookkeeping import (
    _assert_merged_wps_done_on_target,
    _assert_merged_wps_reached_done,
    _has_transition_to,
    _mark_wp_merged_done,
    _reconcile_completed_wps_for_resume,
    _resolve_merge_actor,
)

# WP10 (#2057): the lane-based merge executor (the global-lock wrapper + the
# decomposed CC-102 locked driver) lives in the merge seam's ``executor``
# module. Re-imported here (and re-exported via __all__) so the command body +
# the test/integration-imported _run_lane_based_consolidation[_locked] keep importing
# from the shim (FR-006). One-way import: ``executor`` never imports this shim.
from specify_cli.consolidation.executor import (
    _run_lane_based_consolidation,
    _run_lane_based_consolidation_locked,
)
from specify_cli.consolidation.run_state import CoordinationTeardownError
from specify_cli.coordination.teardown import CoordTeardownKeptOnlyCopy

# WP09 (#2057): status-surface trust + final-bookkeeping snapshot/restore +
# coord->target projection live in the merge seam's ``bookkeeping_projection``
# module. Re-imported here (and re-exported via __all__) so test-imported trust /
# snapshot / projection symbols keep importing from the shim with zero edits
# (FR-006, INV-6). One-way import: the seam never imports this shim.
# WP09 (T048 / TAO-3): the final-bookkeeping snapshot/restore compensator and its
# merge-side trust helper were retired from ``bookkeeping_projection`` — the merge
# executor now enrols those bytes with the single owner compensator in
# ``coordination.atomic_write``. Only the surviving trust + projection symbols are
# re-exported through this shim.
from specify_cli.consolidation.bookkeeping_projection import (
    AliasFoldRefusal,
    _assert_status_path_within_target_surface,
    _assert_status_surface_path_is_trusted,
    _project_status_bookkeeping_to_target,
    _target_bookkeeping_status_paths,
    _target_branch_still_at_baseline,
    _validate_mission_slug_path_segment,
)

# WP04 (#2057): slug / merge-state / target-branch resolution lives in the merge
# seam's ``resolve`` module (consuming merge/state.py). Re-imported here (and
# re-exported via ``__all__``) so test-imported resolvers keep importing from
# the shim with zero edits (FR-006, C-002). One-way import: ``resolve`` never
# imports this shim.
from specify_cli.consolidation.resolve import (
    _cleanup_merge_workspaces_for_state,
    _clear_merge_state_for_mission,
    _load_merge_state_entry_for_mission,
    _load_merge_state_for_mission,
    _load_or_create_merge_state,
    _resolve_mission_slug,
    _resolve_target_branch,
)

# WP07 (#2057) / #2600: the mission-number bake cluster lives in
# ``consolidation/mission_number/bake.py`` (moved out of ``ordering`` by #2600).
# Re-imported here so the shim body + the test-imported
# ``_bake_mission_number_into_mission_branch`` (re-exported via __all__) keep
# working (FR-006). Lazy imports inside the bake cluster stay lazy (C-007).
from specify_cli.consolidation.mission_number.bake import (
    _bake_mission_number_into_mission_branch,
)

# WP05 (#2057): git / target-branch / mission-branch / canonical-status /
# review-artifact / hollow-review preflights live in the merge seam's
# ``preflight`` module. Re-imported here (and re-exported via ``__all__``) so
# test-imported preflight symbols keep importing from the shim with zero edits
# (FR-006, C-002). One-way import: ``preflight`` never imports this shim.
from specify_cli.consolidation.preflight import (
    _check_mission_branch,
    _collect_hollow_review_warnings,
    _effective_push_requested,
    _enforce_canonical_status_history,
    _enforce_git_preflight,
    _enforce_planning_artifact_target_branch,
    _enforce_review_artifact_consistency,
    _validate_target_branch,
    _warn_or_confirm_hollow_reviews,
    target_branch_sync_remediation,
)

# WP05 (#2057): the push/target-sync preflight + its diagnostic payloads live in
# the publish-layer ``push_preflight`` module (domain ``preflight`` stays
# network-free, issue #1706). Re-exported for the test-imported surface.
from specify_cli.consolidation.push_preflight import (
    _enforce_target_branch_sync_preflight,
    _target_branch_sync_payload,
)
from specify_cli.consolidation.rollback import (
    BranchOutcomeKind,
    RollbackFollowUp,
    RollbackReport,
    movable_branch_tips,
    release_branch,
    rollback_to_snapshot,
    run_movable_branches,
)
from specify_cli.consolidation.state import (
    abort_git_merge,
    acquire_merge_lock,
    clear_state,
    has_active_consolidation,
    load_state,
    read_merge_lock_owner,
    release_merge_lock_if_owned,
    save_state,
)
from specify_cli.consolidation.workspace import get_merge_workspace_path, prune_dead_merge_scratch
from specify_cli.coordination.teardown import ProjectionTeardownAbort
from specify_cli.coordination.transaction_errors import BookkeepingPolicyRefused
from specify_cli.post_merge.retrospective_terminus import run_retrospective_postcondition
from specify_cli.task_utils import TaskCliError, find_repo_root

# WP05 (#2057): the git-ops primitive ``run_command`` and the git-preflight
# entrypoint ``run_git_preflight`` / payload builder
# ``build_git_preflight_failure_payload`` were relocated to ``core.git_ops`` /
# ``core.git_preflight`` by the decomposition. Re-imported here so the historical
# ``merge.<symbol>`` patch targets that ~several test modules monkeypatch keep
# resolving against the shim (FR-006, patch-target stability). Deliberately NOT
# in ``__all__``: ``__all__`` membership only affects ``from merge import *`` and
# nothing imports these FROM this shim, so listing them trips the dead-symbol
# gate. One-way import: the core modules never import this shim.
from specify_cli.core.git_ops import (
    run_command,  # noqa: F401 — re-exported as a monkeypatch target for tests/agent/test_commands.py + sparse-checkout integration tests; not part of the public *-import surface
)
from specify_cli.core.git_preflight import (
    build_git_preflight_failure_payload,  # noqa: F401 — re-exported as a monkeypatch target for the git-preflight tests; not part of the public *-import surface
    run_git_preflight,  # noqa: F401 — re-exported as a monkeypatch target for the git-preflight tests; not part of the public *-import surface
)

if TYPE_CHECKING:
    from pathlib import Path

    from specify_cli.consolidation.state import ConsolidationState


def _clean_mission_option(mission: object) -> str | None:
    """Guard a ``--mission`` value against an unresolved ``typer.Option`` default.

    ``mission: str = typer.Option(None, "--mission", ...)`` on the ``consolidate``
    Typer command resolves its default at CLI-runtime only. A caller that
    invokes ``consolidate()`` (or a helper threaded its raw ``mission`` parameter)
    directly as a plain Python function without supplying ``mission=`` gets
    the *unresolved* ``OptionInfo`` sentinel back instead of ``None`` — a
    truthy, non-``str`` object with no ``.strip()`` method. ``(mission or
    "").strip()`` then raises ``AttributeError`` instead of falling through
    to mission auto-detection / the clean "Use --mission" diagnostic.
    Mirrors the same guard in ``cli/selector_resolution._normalize_selector``.
    """
    if not isinstance(mission, str):
        return None
    return mission


def _resolve_slug_or_exit(repo_root: Path, mission: str | None) -> str | None:
    """Resolve the operator-supplied mission handle to a canonical slug.

    Shared by the abort/resume/main paths; raises ``typer.Exit(2)`` with the
    canonical path-segment diagnostic when the handle is traversal-unsafe, or
    the structured ambiguity error (#4723) when a bare human slug names more
    than one composed ``<slug>-<mid8>`` primary dir — previously uncaught
    here, producing a raw traceback instead of a clean diagnostic.
    """
    from specify_cli.missions._read_path_resolver import MissionSelectorAmbiguous

    mission_slug_raw = (_clean_mission_option(mission) or "").strip() or None
    try:
        return _resolve_mission_slug(repo_root, mission_slug_raw)
    except UnsafePathSegmentError as exc:
        console.print(f"[red]Error:[/red] {_SAFE_PATH_SEGMENT_DIAGNOSTIC}: {exc}")
        raise typer.Exit(2) from exc
    except MissionSelectorAmbiguous as exc:
        console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(2) from exc


def _resolved_mission_dir_exists(repo_root: Path, resolved_slug: str) -> bool:
    """Return True when the resolved handle names an existing mission dir.

    Mirrors the existence probe inside ``_resolve_mission_slug`` (which hands back
    the RAW handle, unchanged, on a miss): a handle that resolves to no
    PRIMARY-partition mission dir is a not-found. This is the predicate the
    fresh/resume gates use to refuse an unknown ``--mission`` with the canonical
    :func:`mission_not_found_message` instead of the misleading downstream errors
    ("lanes.json is required …" / "No interrupted merge to resume").

    Deliberately NOT folded into the shared ``_resolve_slug_or_exit`` helper:
    ``merge --abort`` shares that helper and MUST stay tolerant of an
    unresolvable handle (it cleans up a partial-state mission whose primary dir
    may already be gone), so the gate lives at the two live callers only (FR-005).

    ``StatusReadPathNotFound`` (the fail-closed coordination window) is treated as
    "exists" so this probe never pre-empts that path; for ``PRIMARY_METADATA`` the
    seam does not raise it today, but the defensive arm keeps the historical
    downstream behaviour intact if that ever changes.
    """
    from specify_cli.missions._read_path_resolver import StatusReadPathNotFound

    try:
        candidate = placement_seam(get_main_repo_root(repo_root), resolved_slug).read_dir(MissionArtifactKind.PRIMARY_METADATA)
    except StatusReadPathNotFound:
        return True
    return candidate.exists()


def _teardown_coordination_for_abort(
    repo_root: Path,
    resolved: str | None,
    state_entry: tuple[str | None, ConsolidationState] | None,
) -> None:
    """Coordination-topology teardown during ``--abort`` (FR-016).

    Idempotent; a no-op without active merge state and for legacy missions
    without coordination state. The slug/meta RESOLUTION stays best-effort (a
    partial-state abort may have no resolvable slug), but the actual teardown
    routes through the shared ``teardown_coordination_topology`` seam (FR-004)
    outside that swallow. Abort explicitly disables the seam's completion
    persistence because recovery is not successful mission completion (#4863).

    #3131 FR-012/T009: an ``--abort`` has no ``--keep-worktree`` flag of its
    own, so the mission's ``meta.json`` retention policy is the ONLY signal —
    resolved with both explicit flags unset (``None``). When the policy
    requests worktree retention, the destroy leg is skipped entirely (INV-1:
    no silent deletion) and a notice is printed. A corrupt ``meta.json`` here
    falls through the same best-effort slug/meta swallow as everything else in
    this resolution block (an abort must not itself crash on unreadable meta);
    the practical effect is fail-closed anyway — an unresolved policy means the
    destroy leg is skipped, never that it proceeds.
    """
    if state_entry is None:
        # #4863: resolving a mission proves only that the mission exists.  It
        # does not prove that a merge is active, so it cannot authorize the
        # destructive coordination-teardown path.
        return

    from specify_cli.coordination.teardown import teardown_coordination_topology
    from specify_cli.core.paths import load_meta_fail_closed as _load_meta

    abort_teardown_args: tuple[Path, str, str] | None = None
    retain_worktree = False
    try:
        main_for_abort = get_main_repo_root(repo_root)
        coord_slug = resolved
        if coord_slug is None and state_entry is not None:
            coord_slug = state_entry[1].mission_slug
        if not coord_slug:
            raise ValueError("cannot resolve mission slug for coordination cleanup")
        # FR-001 (#2185): ``meta.json`` (PRIMARY_METADATA, PRIMARY-partition) lives
        # ONLY on the PRIMARY checkout post-#2106. The ``--abort`` teardown reads it
        # to discover the mission identity (``mid8``) of the coord worktree to tear
        # down — reading off the kind-blind resolver lands on the STATUS-only
        # ``-coord`` husk, whose ``meta.json`` is absent or carries a stale/sentinel
        # identity. Route by kind so the teardown anchors on the real PRIMARY meta.
        feature_dir = placement_seam(main_for_abort, coord_slug).read_dir(MissionArtifactKind.PRIMARY_METADATA)
        meta = _load_meta(feature_dir)
        mid8 = str(meta.get("mid8", "")).strip() if isinstance(meta, dict) else ""
        retention = resolve_merge_retention(
            feature_dir,
            explicit_delete_branch=None,
            explicit_remove_worktree=None,
        )
        for warning in retention.warnings:
            console.print(f"[yellow]Warning:[/yellow] {warning}")
        retain_worktree = not retention.remove_worktree
        abort_teardown_args = (main_for_abort, coord_slug, mid8)
    except Exception as exc:  # noqa: BLE001 — slug/meta resolution is best-effort
        logger.debug(
            "Coordination teardown during --abort skipped (unresolved slug/meta): %s",
            exc,
        )

    if abort_teardown_args is None:
        return
    if retain_worktree:
        console.print("[yellow]Notice:[/yellow] retention honored for worktrees (source: meta.json) — coordination worktree kept during abort.")
        return
    # Aborting a merge is recovery, not successful mission completion.  Keep
    # the existing topology cleanup while bypassing the completion terminus.
    # #5965: a worktree holding the only copy of operator files is kept (never force-removed); the
    # consolidation record is kept too, so re-running ``--abort`` after the files are saved finishes it.
    try:
        teardown_coordination_topology(*abort_teardown_args, persist=False, follow_up_command=_ABORT_COMMAND)
    except CoordTeardownKeptOnlyCopy as exc:
        console.print(f"[red]Error:[/red] coordination teardown refused: {escape(str(exc))}")
        raise typer.Exit(exc.exit_code) from exc


_GLOBAL_MERGE_LOCK = GLOBAL_MERGE_LOCK_ID
_ABORT_COMMAND = "spec-kitty consolidate --abort"
_ABORT_NO_SNAPSHOT_NOTICE = (
    "[yellow]Notice:[/yellow] no pre-mutation snapshot was recorded for this consolidation (older record); aborting without restoring branches."
)
_ABORT_KEPT_RECORD = "[red]Kept the consolidation record[/red]"
_ABORT_KEPT_RECORD_MESSAGE = f"{_ABORT_KEPT_RECORD} so a later abort can finish the restore; resolve the branches named above, then re-run `{_ABORT_COMMAND}`."
_ABORT_KEPT_RECORD_NEXT_STEPS = f"{_ABORT_KEPT_RECORD} so a later abort can finish the restore; complete the next steps above to finish the abort."
_ABORT_KEPT_VERIFIED_LANDING = f"{_ABORT_KEPT_RECORD} and the verified landing; nothing was rolled back (see the next step above)."


def _abort_may_mutate_topology(state: ConsolidationState) -> bool:
    """True when this record still names coordination state, so the abort mutates more than its own file (#6770).

    A record with no pre-mutation snapshot was exempt from the global merge lock because "it
    moves no refs". That holds for a bare legacy record: the abort only unlinks ``state.json``.
    It does not hold for a record the rollback door re-baselined while keeping the reconciliation
    claim's coordination anchor, or for one carrying a stranded-coordination marker:
    ``_teardown_coordination_for_abort`` then removes a coordination worktree, branch and marker,
    which must never happen under another Mission's live consolidation.
    """
    return bool(state.pre_mutation_coord_sha or state.pre_mutation_coord_ref or state.pending_coord_reconcile)


def _abort_hold_global_lock_or_exit(repo_root: Path, state: ConsolidationState) -> None:
    """Hold the global consolidation lock for the abort, or refuse (exit 1) while a consolidation runs.

    Built from the public lock API only (no second lock path). #8097: the lock is an OS lock held
    by a running process, so a lock left by a killed run never blocks (the trailing release in
    ``_dispatch_abort`` removes its holder record), and one this abort cannot take is held by a
    live run, of this Mission or another: the abort refuses rather than restore branches under it.

    #6770: "no snapshot" no longer implies "nothing left to mutate". A rollback that restored
    everything re-baselines the record, so a snapshot-less record is now the normal
    post-failure state — and a record that still names coordination state can tear the
    coordination topology down (``_teardown_coordination_for_abort``), which must never
    happen under another Mission's live consolidation. That shape takes the lock; a bare
    snapshot-less record (the legacy shape this exemption was written for) still proceeds,
    since its abort only unlinks its own state file.
    """
    if not state.pre_mutation_refs and not _abort_may_mutate_topology(state):
        return
    if acquire_merge_lock(_GLOBAL_MERGE_LOCK, repo_root, owner_token=state.mission_id):
        return
    owner = read_merge_lock_owner(_GLOBAL_MERGE_LOCK, repo_root)
    held_by = f"the consolidation of Mission {owner}" if owner else "another consolidation"
    console.print(
        f"[red]Error:[/red] {escape(held_by)} is running in this repository and holds the merge lock; refusing to abort "
        "while it runs (nothing was restored or cleared). Let it finish (or stop it), then run this command again."
    )
    raise typer.Exit(1)


@dataclass(frozen=True)
class _ReleaseRequest:
    """``--release-branch`` / ``--release-reason`` after the flag-shape check (#5687 / FR-008)."""

    branches: tuple[str, ...] = ()
    reason: str = ""


_NO_RELEASE = _ReleaseRequest()
_RELEASE_INVALID_CODE = "Error code: RELEASE_BRANCH_INVALID."
_SHORT_SHA = 7


def _refuse_release(message: str) -> NoReturn:
    """Refuse an operator release (exit 2); called before anything is written."""
    console.print(f"[red]Error:[/red] {escape(message)} Nothing was changed. {_RELEASE_INVALID_CODE}")
    raise typer.Exit(2)


def _validated_release_flags(branches: object, reason: object, *, abort: bool) -> _ReleaseRequest:
    """CLI-boundary check of the release flags' shape, BEFORE any work runs (exit 2 on misuse).

    Like :func:`_validated_attestation_flags`, an unresolved ``typer.Option``
    sentinel (a direct Python call) counts as "not supplied".
    """
    names = branches if isinstance(branches, (list, tuple)) else ()
    text = reason.strip() if isinstance(reason, str) else ""
    requested = tuple(dict.fromkeys(b.strip() for b in names if isinstance(b, str) and b.strip()))
    if not requested:
        if text:
            console.print("[yellow]Note:[/yellow] --release-reason has no effect without --release-branch.")
        return _NO_RELEASE
    if not abort:
        _refuse_release("--release-branch only applies to `spec-kitty consolidate --abort`.")
    if not text:
        _refuse_release('--release-branch requires --release-reason "<why the branch is kept>" so the release records why.')
    return _ReleaseRequest(branches=requested, reason=text)


RETARGET_FLAG = "--retarget"
RETARGET_REASON_FLAG = "--retarget-reason"


def _refuse_retarget_usage(message: str) -> NoReturn:
    """Refuse a misused ``--retarget`` / ``--retarget-reason`` (exit 2); called before anything runs."""
    console.print(f"[red]Error:[/red] {escape(message)} Nothing was changed.")
    raise typer.Exit(2)


def _validated_retarget_flags(retarget: object, reason: object, target_branch: object, *, abort: bool) -> tuple[bool, str | None]:
    """CLI-boundary check of the #7692 retarget flags, BEFORE any work runs (exit 2 on misuse).

    Returns ``(retarget, reason)``; a blank reason is absent. Like
    :func:`_validated_release_flags`, an unresolved ``typer.Option`` sentinel (a direct
    Python call) counts as "not supplied". Whether ``--target`` names a different branch
    than the recorded one is the executor's call (FR-012), not a usage error.
    """
    requested = retarget is True
    text = reason.strip() if isinstance(reason, str) else ""
    if not requested:
        if text:
            _refuse_retarget_usage(f"{RETARGET_REASON_FLAG} requires {RETARGET_FLAG} (it is the reason recorded with the retarget).")
        return False, None
    if abort:
        _refuse_retarget_usage(f"{RETARGET_FLAG} does not apply to `spec-kitty consolidate --abort`: an abort has no target to adopt.")
    if not (isinstance(target_branch, str) and target_branch.strip()):
        _refuse_retarget_usage(f"{RETARGET_FLAG} requires --target <branch>: the branch to adopt as the mission's new recorded target.")
    return True, text or None


def _check_release_targets(state: ConsolidationState | None, release: _ReleaseRequest) -> None:
    """Refuse a release naming anything but a snapshotted run-movable branch of the record (never a lane)."""
    if not release.branches:
        return
    movable = run_movable_branches(state) if state is not None else []
    invalid = [b for b in release.branches if b not in movable]
    if invalid:
        allowed = ", ".join(movable) or "none"
        _refuse_release(
            f"--release-branch names {', '.join(invalid)}, which this consolidation record cannot release "
            f"(releasable: the record's target, mission or coordination branch: {allowed})."
        )


def _record_releases(repo_root: Path, state: ConsolidationState, release: _ReleaseRequest) -> None:
    """Bind each release to the branch's live tip, read under the abort's lock, and persist it BEFORE the rollback.

    Saving first keeps the release bound to that SHA even when the abort then
    fails part-way: a later move of the branch voids it (US3 AS4).
    """
    if not release.branches:
        return
    tips = movable_branch_tips(repo_root, state)
    bound = {branch: tips.get(branch) for branch in release.branches}
    unresolved = [branch for branch, live in bound.items() if live is None]
    if unresolved:
        _refuse_release(f"--release-branch names {', '.join(unresolved)}, which does not resolve to a commit.")
    for branch, live in bound.items():
        if live is not None:  # always true past the refusal; narrows the type
            release_branch(state, branch, live, release.reason)
    save_state(state, repo_root)


def _abort_restore_or_keep_record(repo_root: Path, state: ConsolidationState) -> tuple[bool, RollbackReport | None]:
    """Restore the pre-mutation snapshot BEFORE the record is cleared (#5318 / FR-005).

    Returns ``(proceed, report)``. ``proceed`` is ``True`` when the caller may
    clean up (fully restored, or an older record with no snapshot, which keeps
    today's behaviour; the report is then ``None``), ``False`` when the record
    must be kept because a branch could not be restored or a verified landing
    was kept (FR-011). Restoration is the single rollback authority's job; this
    helper only decides what ``--abort`` does with its report.
    """
    if not state.pre_mutation_refs:
        console.print(_ABORT_NO_SNAPSHOT_NOTICE)
        return True, None
    if _cleanup_interrupted(repo_root, state):
        _print_interrupted_cleanup(repo_root, state)
        return True, None
    report = rollback_to_snapshot(repo_root, state, target_branch=state.target_branch)
    console.print(report.render(follow_up=RollbackFollowUp.ABORT), markup=False, highlight=False)
    return bool(report.fully_restored), report


def _cleanup_interrupted(repo_root: Path, state: ConsolidationState) -> bool:
    """True when the record's run was interrupted inside the cleanup that follows a verified landing (S5)."""
    from specify_cli.consolidation.run_state import landing_verified_for_resume

    return state.cleanup_started and bool(landing_verified_for_resume(repo_root, state))


def _print_interrupted_cleanup(repo_root: Path, state: ConsolidationState) -> None:
    """``--abort`` after a partial cleanup: nothing is rolled back and no lane branch is restored (S5 edge case).

    The landing was verified and the coordination triple already came down, so there is nothing
    to restore; a lane branch the cleanup already deleted is only named with its recreate command.
    """
    from specify_cli.consolidation.lane_cleanup import branch_exists

    console.print("Cleanup had started after a verified landing: nothing is rolled back and no lane branch is restored.", markup=False)
    for branch in state.snapshot_lane_branches:
        sha = state.pre_mutation_refs.get(branch)
        if sha and not branch_exists(repo_root, branch):
            console.print(f"  deleted lane branch {branch}; recreate with: git branch {branch} {sha}", markup=False)


def _abort_kept_record_message(report: RollbackReport | None) -> str:
    """The closing line of an ``--abort`` that kept the record, matched to what the report left (#7600).

    A kept verified landing points at the labelled ``--resume`` step the report printed; a report
    that printed next steps (a dirty checkout, a branch another actor moved, a missing branch, a
    refused compare-and-swap restore, a coordination checkout left as found) points at them;
    anything else keeps the generic remedy.
    """
    if report is None:
        return _ABORT_KEPT_RECORD_MESSAGE
    if report.refused_verified_landing:
        return _ABORT_KEPT_VERIFIED_LANDING
    if report.coord_checkout_note or any(o.cause is not None and o.kind is BranchOutcomeKind.NOT_RESTORED for o in report.outcomes):
        return _ABORT_KEPT_RECORD_NEXT_STEPS
    return _ABORT_KEPT_RECORD_MESSAGE


def _abort_exit_keeping_record(repo_root: Path, state: ConsolidationState, report: RollbackReport | None = None) -> None:
    """Release the lock this abort took, tell the operator the record was kept, and exit 1."""
    release_merge_lock_if_owned(_GLOBAL_MERGE_LOCK, repo_root, owner_token=state.mission_id)
    console.print(_abort_kept_record_message(report))
    raise typer.Exit(1)


def _abort_merge_workspace(repo_root: Path, state: ConsolidationState) -> bool:
    """Abort a git merge left in THIS mission's own merge workspace; ``True`` when one was aborted.

    T015/#4754: a git-level merge abort is only ever legitimate when active
    spec-kitty consolidate state exists for THIS mission, and only scoped to that
    mission's own merge workspace (``.kittify/runtime/merge/<mission_id>/workspace/``)
    -- NEVER ``repo_root``: a MERGE_HEAD in ``repo_root`` is always the operator's
    OWN in-progress merge and must never be touched.
    """
    if not has_active_consolidation(repo_root, state.mission_id):
        return False
    workspace_path = get_merge_workspace_path(state.mission_id, repo_root)
    return workspace_path.exists() and bool(abort_git_merge(workspace_path))


def _kept_by_operator_text(report: RollbackReport | None) -> str:
    """``<b> (kept at <sha> by operator release)`` for every released branch (FR-009); empty when none.

    No markup escaping is needed: a git ref name cannot contain ``[``.
    """
    outcomes = report.outcomes if report is not None else ()
    kept = [f"{o.branch} (kept at {o.observed_sha[:_SHORT_SHA]} by operator release)" for o in outcomes if o.kind is BranchOutcomeKind.KEPT_BY_OPERATOR]
    return ", ".join(kept)


def _abort_success_line(resolved: str | None, *, restored: bool, resume_seeded: bool = False, report: RollbackReport | None = None) -> str:
    """The abort's closing line; says "restored" only for restored branches and names every kept one (FR-009)."""
    if not restored:
        return f"[green]Aborted[/green] merge for {resolved}. State and workspace cleaned up."
    commits = "snapshot commits (snapshot taken when this record was resumed)" if resume_seeded else "pre-consolidation commits"
    # F5: a restore to an ADR-A2 restore target is not a restore to the snapshot.
    restored_to = "the record's restore targets" if report is not None and report.restored_off_snapshot else f"their {commits}"
    kept = _kept_by_operator_text(report)
    if not kept:
        return f"[green]Aborted[/green] consolidation for {resolved}. Branches restored to {restored_to}; state and workspace cleaned up."
    if report is not None and any(o.kind is BranchOutcomeKind.RESTORED for o in report.outcomes):
        return f"[green]Aborted[/green] consolidation for {resolved}. Branches restored to {restored_to}, except {kept}; state and workspace cleaned up."
    return f"[green]Aborted[/green] consolidation for {resolved}. No branch was restored; {kept}; state and workspace cleaned up."


class _AbortResult(NamedTuple):
    """What ``--abort``'s locked phase did: the scoped git-merge abort, the record clear and the rollback report."""

    git_merge_aborted: bool
    cleared: bool
    report: RollbackReport | None


def _abort_lock_restore_clear(
    repo_root: Path,
    resolved: str | None,
    state_entry: tuple[str | None, ConsolidationState],
    release: _ReleaseRequest = _NO_RELEASE,
) -> _AbortResult:
    """Lock -> operator releases -> scratch merge workspace -> restore -> clear/teardown (post-tasks finding 7).

    Returns ``(git_merge_aborted, cleared, report)``. Operator releases (#5687) are
    bound to the live tips read under the lock and saved before anything else changes.

    Exits 1 (record kept) when the restore is incomplete. Any exception releases the lock this
    abort took (owner-gated) before propagating, so a failed abort never leaves ``__global_merge__``
    owned by a record that still has remaining WPs.
    """
    active_state = state_entry[1]
    _abort_hold_global_lock_or_exit(repo_root, active_state)
    try:
        _record_releases(repo_root, active_state, release)
        git_merge_aborted = _abort_merge_workspace(repo_root, active_state)
        # The merge workspace is spec-kitty-owned scratch (state.json survives its cleanup). Clean it
        # BEFORE the restore so a snapshotted branch checked out mid-merge cannot make the restore refuse.
        _print_kept(_cleanup_merge_workspaces_for_state(repo_root, mission_slug=resolved, state_entry=state_entry))
        proceed, report = _abort_restore_or_keep_record(repo_root, active_state)
        if not proceed:
            _abort_exit_keeping_record(repo_root, active_state, report)
        # Teardown BEFORE the record is cleared (#5965): a refusal (the coordination worktree holds the
        # only copy of operator files) keeps the record, so ``--abort`` can simply be re-run once they are saved.
        _teardown_coordination_for_abort(repo_root, resolved, state_entry)
        cleared = _clear_merge_state_for_mission(repo_root, resolved)
        if state_entry[0]:
            cleared = clear_state(repo_root, state_entry[0]) or cleared
        cleared = clear_state(repo_root, active_state.mission_id) or cleared
    except BaseException:
        release_merge_lock_if_owned(_GLOBAL_MERGE_LOCK, repo_root, owner_token=active_state.mission_id)
        raise
    return _AbortResult(git_merge_aborted, cleared, report)


def _print_kept(lines: tuple[str, ...]) -> None:
    """#7302 item 2: one line per commit the merge workspace's own refs held, kept before it went."""
    for line in lines:
        console.print(line, markup=False, soft_wrap=True)


def _dispatch_abort(repo_root: Path, mission: str | None, release: _ReleaseRequest = _NO_RELEASE) -> None:
    """Handle ``merge --abort``: clear state, locks, legacy files, git merge, coord."""
    from contextlib import suppress

    resolved = _resolve_slug_or_exit(repo_root, mission)
    state_entry = _load_merge_state_entry_for_mission(repo_root, resolved)
    if state_entry is None and resolved is None:
        state_entry = _load_merge_state_entry_for_mission(repo_root, None)
    if state_entry is not None and resolved is None:
        resolved = state_entry[1].mission_slug
    _check_release_targets(state_entry[1] if state_entry is not None else None, release)

    if state_entry is not None:
        active_state = state_entry[1]
        git_merge_aborted, cleared, report = _abort_lock_restore_clear(repo_root, resolved, state_entry, release)
        if cleared:
            console.print(
                _abort_success_line(
                    resolved,
                    restored=bool(active_state.pre_mutation_refs) and report is not None,
                    resume_seeded=bool(active_state.resume_seeded_refs),
                    report=report,
                )
            )
        else:
            console.print(f"[yellow]No active merge state found for {resolved}.[/yellow] Workspace cleaned up.")
        if git_merge_aborted:
            console.print("[green]Aborted[/green] in-progress git merge in the merge workspace.")
    elif resolved:
        # Runtime scratch without state is orphaned and may be cleaned, but an
        # active mission's coordination topology is not merge-runtime scratch.
        _print_kept(_cleanup_merge_workspaces_for_state(repo_root, mission_slug=resolved, state_entry=None))
        console.print(f"[yellow]No active merge state found for {resolved}.[/yellow] Coordination workspace left unchanged.")
    else:
        cleared = clear_state(repo_root)
        if cleared:
            console.print("[green]Aborted[/green] merge. State cleaned up.")
        else:
            console.print("[yellow]No active merge state to abort.[/yellow]")

    # T002 / WP09 (C-2, FR-008, #4996 second half): release the shared
    # ``__global_merge__`` lock ONLY when this abort provably owns it, or when
    # its owner is a merge that is no longer live. The pre-WP09 code blindly
    # unlinked the lock, so aborting mission A would free mission B's still-live
    # merge lock. The owner_token is this abort's merge-state-id (the aborted
    # mission's canonical id) — ``None`` when no state was resolved, in which
    # case only a provably-dead lock is reclaimable, never a live one.
    _abort_owner_token = state_entry[1].mission_id if state_entry is not None else None
    _lock_outcome = release_merge_lock_if_owned(_GLOBAL_MERGE_LOCK, repo_root, owner_token=_abort_owner_token)
    if _lock_outcome in ("released_owned", "released_stale"):
        console.print("[green]Removed merge lock.[/green]")
    elif _lock_outcome == "left_live":
        console.print("[yellow]Left the merge lock in place[/yellow] — a running consolidation holds it (not this abort's to release).")
    # #8097: a killed run's merge scratch worktree (one no live process holds) may hold the only copy of
    # its commit; it is kept on a ref and removed. A live run's scratch is never touched.
    for line in prune_dead_merge_scratch(repo_root):
        console.print(line, markup=False, soft_wrap=True)

    # T003: Remove the legacy .kittify/merge-state.json (pre-mission-scoped releases).
    _legacy_state_path = repo_root / KITTIFY_DIR / "merge-state.json"
    with suppress(FileNotFoundError):
        _legacy_state_path.unlink()
        console.print("[green]Removed legacy merge-state.[/green]")

    # T004 (#4754): the unconditional `abort_git_merge(repo_root)` call that
    # used to live here is REMOVED -- spec-kitty never runs `git merge`
    # against repo_root, so a MERGE_HEAD found there is always the
    # operator's own in-progress merge. The only legitimate git-level abort
    # (scoped to the spec-kitty consolidate workspace, gated on active state) now
    # runs above, before workspace cleanup.


def _dispatch_resume(repo_root: Path, mission: str | None, *, json_output: bool = False) -> str | None:
    """Handle ``merge --resume``: require interrupted state; return the mission slug.

    Returns the mission slug to thread into the main flow (the operator may have
    omitted ``--mission``, in which case the stored slug is adopted).
    """
    mission_slug_raw = (_clean_mission_option(mission) or "").strip() or None
    resolved = _resolve_slug_or_exit(repo_root, mission)
    # FR-004/FR-005: an unknown ``--mission`` handle is refused with the canonical
    # not-found BEFORE the no-state check, so a fat-fingered handle never masquerades
    # as "No interrupted merge to resume". The gate is confined to this caller (and
    # the fresh flow) — never the shared ``_resolve_slug_or_exit`` — so ``--abort``
    # stays tolerant.
    if resolved and not _resolved_mission_dir_exists(repo_root, resolved):
        error_msg = mission_not_found_message(resolved)
        if json_output:
            print(json.dumps({"spec_kitty_version": cli_version(), "error": error_msg}))
        else:
            console.print(f"[red]Error:[/red] {error_msg}")
        raise typer.Exit(1)
    existing_state = _load_merge_state_for_mission(repo_root, resolved)
    if existing_state is None:
        console.print("[red]Error:[/red] No interrupted merge to resume.")
        raise typer.Exit(1)
    console.print(
        f"[bold cyan]Resume requested[/bold cyan] for {existing_state.mission_slug} ({len(existing_state.completed_wps)}/{len(existing_state.wp_order)} done)"
    )
    return existing_state.mission_slug if not mission_slug_raw else mission


def _enforce_retention_cleanup(
    repo_root: Path,
    mission_slug: str,
    *,
    delete_branch: bool | None,
    remove_worktree: bool | None,
    json_output: bool,
) -> None:
    """Require explicit cleanup choices when a mission retains its artifacts."""

    retention = load_mission_retention(get_main_repo_root(repo_root), mission_slug)
    conflicts = retention_cleanup_conflicts(
        retention,
        delete_branch=delete_branch,
        remove_worktree=remove_worktree,
    )
    if not conflicts:
        return

    remediation = [
        "--keep-branch and/or --keep-worktree to retain those artifacts",
        "--delete-branch and/or --remove-worktree to separately direct cleanup",
    ]
    if json_output:
        print(
            json.dumps(
                {
                    "spec_kitty_version": cli_version(),
                    "mission_slug": mission_slug,
                    "blocked": True,
                    "blockers": [
                        {
                            "diagnostic_code": MISSION_RETENTION_CLEANUP_CONFLICT,
                            "retained": list(conflicts),
                            "constraint_id": retention.constraint_id if retention else None,
                            "remediation": remediation,
                        }
                    ],
                    "diagnostic_code": MISSION_RETENTION_CLEANUP_CONFLICT,
                }
            )
        )
    else:
        console.print(
            f"[red]Error:[/red] Mission retention constraint {retention.constraint_id if retention else '<unknown>'} requires an explicit cleanup decision."
        )
        console.print("Omitted cleanup flags default to deletion; retained fields: " + ", ".join(conflicts) + ".")
        console.print(f"  diagnostic_code: {MISSION_RETENTION_CLEANUP_CONFLICT}")
        for action in remediation:
            console.print(f"  - {action}")
    raise typer.Exit(1)


def _run_real_merge(
    repo_root: Path,
    *,
    resolved_mission: str,
    resolved_target_branch: str,
    resolved_strategy: MergeStrategy,
    delete_branch: bool | None,
    remove_worktree: bool | None,
    push: bool,
    allow_sparse_checkout: bool,
    yes: bool,
    skip_review_artifact_check: bool = False,
    skip_note: str | None = None,
    skip_lanes: bool = False,
    attest_canceled_superseded: tuple[str, ...] = (),
    attest_reason: str | None = None,
    attest_approved_reviewed: tuple[str, ...] = (),
    attest_no_implementation: tuple[str, ...] = (),
    origin_check: str | None = None,
    dependency_refs: tuple[str, ...] = (),
    retarget: bool = False,
    retarget_reason: str | None = None,
) -> None:
    """Run the real lane-based merge + post-merge retrospective / next-step hints."""
    try:
        _run_lane_based_consolidation(
            repo_root=repo_root,
            mission_slug=resolved_mission,
            push=push,
            delete_branch=delete_branch,
            remove_worktree=remove_worktree,
            target_override=resolved_target_branch,
            strategy=resolved_strategy,
            allow_sparse_checkout=allow_sparse_checkout,
            assume_yes=yes,
            skip_review_artifact_check=skip_review_artifact_check,
            skip_note=skip_note,
            skip_lanes=skip_lanes,
            attest_canceled_superseded=attest_canceled_superseded,
            attest_reason=attest_reason,
            attest_approved_reviewed=attest_approved_reviewed,
            attest_no_implementation=attest_no_implementation,
            origin_check=origin_check,
            dependency_refs=dependency_refs,
            retarget=retarget,
            retarget_reason=retarget_reason,
        )
    except SparseCheckoutPreflightError as exc:
        # WP05/T020: surface sparse-checkout preflight as a user-facing error and
        # exit non-zero WITHOUT writing any merge state.
        console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(1) from exc
    except (MissingLanesError, CorruptLanesError) as exc:
        console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(1) from exc
    except BookkeepingPolicyRefused as exc:
        # #5385: a policy refusal that escapes the executor (the rollback door has
        # already restored what the run moved) is an operator-facing refusal, not
        # a crash -- render the policy's own code, message and remedy.
        console.print(f"[red]Error:[/red] Bookkeeping policy refused consolidation: {exc.verdict.error_code}: {exc.verdict.message}")
        console.print(f"  Next step: {exc.verdict.next_step}")
        raise typer.Exit(1) from exc
    except CoordinationTeardownError as exc:
        # #3926: the merge itself landed; only the coord triple did not come
        # down. Report it as the partial state it is — a success line here
        # would send the operator away from a stranded coord worktree/branch.
        # #5570/#5613: a branch that moved after landing reports its own exit code
        # (``exc.exit_code``, 75); every other teardown refusal stays 1.
        console.print(f"[red]Error:[/red] coordination teardown incomplete: {escape(str(exc))}")
        raise typer.Exit(exc.exit_code) from exc
    except CoordTeardownKeptOnlyCopy as exc:
        # #5965: the landing is done and verified (teardown runs after the rollback door, so nothing
        # is rolled back); the coordination worktree holds the only copy of operator files, so the
        # coordination branch, worktree and marker were all kept. Own exit code, remedy in the text.
        console.print(f"[red]Error:[/red] coordination teardown refused: {escape(str(exc))}")
        raise typer.Exit(exc.exit_code) from exc
    except AliasFoldRefusal as exc:
        # #5750 / #5651: the one-directory fold of a bare-slug coordination Mission could not prove
        # every event of the composed directory's log present in the primary Mission directory's event log,
        # or a coordination file of that directory redundant with the primary Mission directory's copy.
        # The rollback door already ran and nothing was deleted: render the refusal with
        # its code instead of a traceback.
        console.print(f"[red]Error:[/red] {escape(exc.refusal_text(resolved_mission))}")
        raise typer.Exit(1) from exc
    except ProjectionTeardownAbort as exc:
        # #5637: the coordination tip moved between the projection capture and the
        # teardown gate. Nothing was torn down; render the
        # refusal like its siblings (code + message, which names the remedy) rather
        # than let a raw traceback escape. Generic refusal exit code, not 75.
        console.print(f"[red]Error:[/red] coordination teardown refused: {exc.error_code}: {exc}")
        raise typer.Exit(1) from exc

    # -- Post-merge: WP07/FR-007 retrospective postcondition (fail-open) --
    # #7201: hand the terminus the branch this run resolved and landed on. Without it
    # the terminus re-derives the destination from `meta.json`'s `target_branch`, which
    # is stale for a `--target <branch>` consolidation, so `safe_commit` refuses the
    # bookkeeping commit and the fail-open terminus leaves the retrospective and its
    # event-log append uncommitted.
    run_retrospective_postcondition(
        mission_slug=resolved_mission,
        repo_root=repo_root,
        destination_ref=resolved_target_branch,
    )

    # -- Post-merge: suggest mission review + retrospective review/synthesis --
    console.print(
        "\n[cyan]Next:[/cyan] Run [bold]/spec-kitty-mission-review[/bold] to audit the merged mission for spec→code fidelity, drift, risks, and security."
    )
    console.print(
        "[cyan]Then, while context is fresh, review the retrospective that was"
        " captured at terminus:[/cyan]\n"
        "  [bold]spec-kitty retrospect summary[/bold] — cross-mission view\n"
        f"  [bold]spec-kitty agent retrospect synthesize --mission {resolved_mission}[/bold]"
        " — apply staged proposals (dry-run; add --apply to mutate)"
    )


class MergeStrategyFlipError(RuntimeError):
    """Raised when a ``--resume`` carries a ``--strategy`` that flips the persisted one.

    terminus-integrity-followups-01M393QR WP04 (WS2, FR-003, INV-2, H1): a
    resumed merge must run the *same* strategy the interrupted attempt executed.
    An explicit ``--strategy`` that contradicts the persisted
    :attr:`ConsolidationState.strategy` is a strategy flip across the crash boundary — a
    hazard on a recovery path, never a silent override — so it is refused
    fail-closed rather than honored.
    """

    def __init__(self, explicit: MergeStrategy, persisted: MergeStrategy) -> None:
        self.explicit = explicit
        self.persisted = persisted
        super().__init__(
            f"--strategy {explicit.value} contradicts the persisted strategy "
            f"{persisted.value} of the interrupted merge. A strategy flip across "
            "--resume is refused: resume with no --strategy to honor the persisted "
            "strategy, or --abort to start the merge fresh."
        )


def _persisted_strategy(state: ConsolidationState) -> MergeStrategy | None:
    """Coerce a persisted ``ConsolidationState.strategy`` string to :class:`MergeStrategy`.

    Returns ``None`` when the persisted value is empty or not a recognized
    strategy — the precedence chain then falls through to config/default rather
    than crashing on a corrupt field.
    """
    raw = (state.strategy or "").strip()
    if not raw:
        return None
    try:
        return MergeStrategy(raw)
    except ValueError:
        return None


def _resolve_effective_merge_strategy(
    *,
    explicit: MergeStrategy | None,
    persisted: MergeStrategy | None,
    config: MergeStrategy | None,
    is_resume: bool,
) -> MergeStrategy:
    """Resolve the effective merge strategy with the FR-003 precedence.

    * Fresh run: ``explicit > config > SQUASH`` (the persisted value is never
      consulted — a fresh merge has no prior attempt to honor).
    * Resume: ``explicit > persisted > config > SQUASH``. An explicit
      ``--strategy`` that contradicts the persisted value raises
      :class:`MergeStrategyFlipError` (H1); an equal explicit value is honored,
      not a flip.
    """
    if is_resume:
        if explicit is not None and persisted is not None and explicit != persisted:
            raise MergeStrategyFlipError(explicit, persisted)
        return explicit or persisted or config or MergeStrategy.SQUASH
    return explicit or config or MergeStrategy.SQUASH


@dataclass(frozen=True)
class ConsolidateOptions:
    """Every ``spec-kitty consolidate`` option, with its real CLI default (#3457).

    The Typer command builds one of these from its parsed options and hands it to
    :func:`run_consolidate`. A direct Python caller builds it instead of calling
    the Typer function with every keyword: an option it does not name takes the
    CLI default here, never an unresolved ``typer.OptionInfo`` sentinel. Field
    order and defaults mirror :func:`consolidate`'s parameters (pinned by
    ``tests/consolidation/test_consolidate_options.py``).
    """

    strategy: MergeStrategy | None = None
    delete_branch: bool | None = None
    remove_worktree: bool | None = None
    push: bool = False
    target_branch: str | None = None
    dry_run: bool = False
    json_output: bool = False
    mission: str | None = None
    resume: bool = False
    abort: bool = False
    context_token: str | None = None
    keep_workspace: bool = False
    allow_sparse_checkout: bool = False
    yes: bool = False
    skip_review_artifact_check: bool = False
    note: str | None = None
    skip_lanes: bool = False
    attest_canceled_superseded: list[str] | None = None
    attest_approved_reviewed: list[str] | None = None
    attest_no_implementation: list[str] | None = None
    attest_reason: str | None = None
    release_branch: list[str] | None = None
    release_reason: str | None = None
    dependency_refs: list[str] | None = None
    origin_check: str | None = None
    retarget: bool = False
    retarget_reason: str | None = None


@require_main_repo
def consolidate(
    strategy: MergeStrategy | None = typer.Option(
        None,
        "--strategy",
        help="Strategy for the branch-integration step (git merge of mission\u2192target): merge | squash | rebase. Default: squash.",
    ),
    delete_branch: bool | None = typer.Option(
        None,
        "--delete-branch/--keep-branch",
        help=(
            "Delete lane branches after merge. Unset (the default) defers to the "
            "mission's meta.json retention policy (#3131), falling back to "
            "delete when no policy is recorded. Passing either flag explicitly "
            "always wins over the mission's policy."
        ),
    ),
    remove_worktree: bool | None = typer.Option(
        None,
        "--remove-worktree/--keep-worktree",
        help=(
            "Remove lane worktrees after merge. Unset (the default) defers to "
            "the mission's meta.json retention policy (#3131), falling back to "
            "remove when no policy is recorded. Passing either flag explicitly "
            "always wins over the mission's policy."
        ),
    ),
    push: bool = typer.Option(False, "--push", help="Publish to origin after the local merge (the operator publish step; distinct from local lane consolidation)"),
    target_branch: str = typer.Option(None, "--target", help="Target branch for the branch-integration step (auto-detected)"),
    dry_run: bool = typer.Option(
        False, "--dry-run", help="Show what would be done without executing; refuses like the real run when the mission branch is missing"
    ),
    json_output: bool = typer.Option(False, "--json", help="Output deterministic JSON (dry-run mode)"),
    mission: str = typer.Option(None, "--mission", help="Mission slug when merging from main branch"),
    resume: bool = typer.Option(False, "--resume", help="Resume an interrupted merge from the last incomplete WP"),
    abort: bool = typer.Option(False, "--abort", help="Abort an in-progress merge, cleaning up state and worktrees"),
    context_token: str = typer.Option(None, "--context", help="Unused compatibility flag"),
    keep_workspace: bool = typer.Option(False, "--keep-workspace", help="Unused compatibility flag"),
    allow_sparse_checkout: bool = typer.Option(
        False,
        "--allow-sparse-checkout",
        help=("Proceed even if legacy sparse-checkout state is detected. Use of this override is logged. Does not bypass the commit-time data-loss backstop."),
    ),
    yes: bool = typer.Option(False, "--yes", "-y", help="Proceed after merge warnings without prompts"),
    skip_review_artifact_check: bool = typer.Option(
        False,
        "--skip-review-artifact-check",
        help=(
            "Bypass the review-artifact consistency gate (the #2959 escape hatch). "
            "Requires --note; the skip is recorded as durable override evidence in "
            "the status log, never a silent bypass."
        ),
    ),
    note: str | None = typer.Option(
        None,
        "--note",
        help="Reason recorded as override evidence when using --skip-review-artifact-check (required with it).",
    ),
    skip_lanes: bool = typer.Option(
        False,
        "--skip-lanes",
        "--no-lanes",
        help=(
            "Complete a merge-ready direct-on-target mission that has no lane "
            "branch (#2745, FR-012): when lanes.json is genuinely absent, "
            "synthesize a no-lane manifest instead of hard-failing with the "
            "missing-lanes error. A mission that has real lanes is unaffected "
            "-- an existing lanes.json is always honored as-is. Does NOT "
            "bypass the merge-ready precondition: a not-merge-ready mission "
            "still refuses before any mutation."
        ),
    ),
    attest_canceled_superseded: list[str] | None = typer.Option(
        None,
        "--attest-canceled-superseded",
        help=(
            "Operator attestation (repeatable, one WP id each): the named canceled WP's "
            "content is absent or superseded, verified by hand. Lifts, for that WP only, a "
            "REFUSE whose attribution evidence can never appear later (a mixed lane, or an "
            "unstamped canceled WP on a canceled dependency lane); never lifts a FAIL. "
            "Requires --attest-reason; recorded durably in the status event log."
        ),
    ),
    attest_approved_reviewed: list[str] | None = typer.Option(
        None,
        "--attest-approved-reviewed",
        help=(
            "Operator attestation (repeatable, one WP id each): the named approved work package, "
            "whose approval recorded no lane head, was reviewed as it stands on its lane. "
            "Requires --attest-reason. Does not lift a refusal for commits made after a recorded approval."
        ),
    ),
    attest_no_implementation: list[str] | None = typer.Option(
        None,
        ATTEST_NO_IMPLEMENTATION_FLAG,
        help=(
            "Operator attestation (repeatable, one WP id each): the named approved work package owes no "
            "implementation (for example its deliverable already exists). Lifts IMPLEMENTATION_MISSING for that "
            "work package only; never lifts REVIEW_NOT_INDEPENDENT and is never read as a review. "
            "Requires --attest-reason; recorded durably in the status event log."
        ),
    ),
    attest_reason: str | None = typer.Option(
        None,
        "--attest-reason",
        help=(
            "What you checked, recorded with --attest-canceled-superseded, --attest-approved-reviewed or "
            f"{ATTEST_NO_IMPLEMENTATION_FLAG} (required with each); one reason serves every attestation of the run."
        ),
    ),
    release_branch: list[str] | None = typer.Option(
        None,
        "--release-branch",
        help=(
            "With --abort (repeatable): keep this branch at its current commit instead of refusing "
            "because it cannot be restored. The branch keeps all of its current commits, including "
            "this consolidation's unverified changes; review them afterwards. Only the record's "
            "target, mission or coordination branch can be released. Requires --release-reason."
        ),
    ),
    release_reason: str | None = typer.Option(
        None,
        "--release-reason",
        help="Why the released branches are kept, printed in the --abort report (required with --release-branch).",
    ),
    dependency_refs: list[str] | None = typer.Option(
        None,
        "--dependency-ref",
        help=(
            "External dependency ref (repeatable) that a work-package branch brought in with "
            "(for example `git merge --no-ff <dep>`), so its commits are attributed as inherited history "
            "instead of removed/canceled work (#6771). Verified fail-closed: the ref must resolve, the mission "
            "branch must reach it, and no commit of any mission lane or mission branch may sit in it. "
            "Without a declaration the closed-world check stays exactly as strict as before."
        ),
    ),
    origin_check: str | None = typer.Option(
        None,
        "--origin-check",
        click_type=click.Choice(ORIGIN_CHECK_CHOICES),
        help=(
            "Origin freshness check before anything lands: enforce (the default) refuses when the remote's "
            "status log or an approved lane branch of this Mission is ahead of this clone, or the remote cannot be reached; "
            f"warn reports the same findings and continues; off contacts nothing and accepts stale evidence. Overrides {ORIGIN_CHECK_ENV}."
        ),
    ),
    retarget: bool = typer.Option(
        False,
        RETARGET_FLAG,
        help=(
            "Adopt --target as the mission's new recorded target for this run, and record it "
            "(meta.json target_branch + retarget_history) before anything else moves. Requires --target; "
            "--target naming the recorded target is not a retarget. Not with --abort."
        ),
    ),
    retarget_reason: str | None = typer.Option(
        None,
        RETARGET_REASON_FLAG,
        help="Why the mission is retargeted, recorded in retarget_history with --retarget (requires --retarget).",
    ),
) -> None:
    """Consolidate a lane-based mission into its target branch.

    Exit codes: 0 on success. 75 (error code COORD_MOVED_AFTER_LANDING) when the
    landing stands but the coordination or mission branch moved after it and was
    kept instead of deleted; for a coordination branch, --resume lands the late
    commits and finishes the teardown. Any other non-zero code is a refusal or
    failure.
    """
    run_consolidate(
        ConsolidateOptions(
            strategy=strategy,
            delete_branch=delete_branch,
            remove_worktree=remove_worktree,
            push=push,
            target_branch=target_branch,
            dry_run=dry_run,
            json_output=json_output,
            mission=mission,
            resume=resume,
            abort=abort,
            context_token=context_token,
            keep_workspace=keep_workspace,
            allow_sparse_checkout=allow_sparse_checkout,
            yes=yes,
            skip_review_artifact_check=skip_review_artifact_check,
            note=note,
            skip_lanes=skip_lanes,
            attest_canceled_superseded=attest_canceled_superseded,
            attest_reason=attest_reason,
            attest_approved_reviewed=attest_approved_reviewed,
            attest_no_implementation=attest_no_implementation,
            release_branch=release_branch,
            release_reason=release_reason,
            origin_check=origin_check,
            dependency_refs=dependency_refs,
            retarget=retarget,
            retarget_reason=retarget_reason,
        )
    )


def run_consolidate(options: ConsolidateOptions) -> None:
    """Run ``spec-kitty consolidate`` with *options* (the command body, #3457).

    :func:`consolidate` (the Typer command) only builds the options object;
    direct callers call this with one, so they never enumerate every option.
    Like ``consolidate.__wrapped__``, this does not apply ``require_main_repo``.

    The whole run reads repeated git queries through one git read cache scope
    (#7689): a repeat is answered without a process while the repository's git
    metadata is unchanged, and any ref, checkout, worktree or config write
    invalidates it (:mod:`kernel.git.read_cache`).
    """
    with git_read_cache_scope():
        _run_consolidate_in_scope(options)


def _run_consolidate_in_scope(options: ConsolidateOptions) -> None:
    """The body of :func:`run_consolidate`, run inside its git read cache scope."""
    strategy = options.strategy
    delete_branch = options.delete_branch
    remove_worktree = options.remove_worktree
    push = options.push
    target_branch = options.target_branch
    dry_run = options.dry_run
    json_output = options.json_output
    mission = options.mission
    resume = options.resume
    abort = options.abort
    context_token = options.context_token
    keep_workspace = options.keep_workspace
    allow_sparse_checkout = options.allow_sparse_checkout
    yes = options.yes
    skip_review_artifact_check = options.skip_review_artifact_check
    note = options.note
    skip_lanes = options.skip_lanes
    attest_canceled_superseded = options.attest_canceled_superseded
    attest_reason = options.attest_reason
    origin_check = options.origin_check
    dependency_refs = _clean_dependency_refs(options.dependency_refs)

    del context_token, keep_workspace
    attested_wps = _validated_attestation_flags(attest_canceled_superseded, attest_reason, options.attest_approved_reviewed, options.attest_no_implementation)
    approved_attested_wps = _validated_approved_attestation_flags(options.attest_approved_reviewed, attest_reason)
    no_implementation_wps = _validated_no_implementation_attestation_flags(options.attest_no_implementation, attest_reason)
    release = _validated_release_flags(options.release_branch, options.release_reason, abort=abort)
    retarget, retarget_reason = _validated_retarget_flags(options.retarget, options.retarget_reason, target_branch, abort=abort)

    # #2959 escape hatch — a skip is never silent: refuse it without a reason
    # BEFORE any merge work runs, so the evidence record always carries a note.
    if skip_review_artifact_check and not (note and note.strip()):
        console.print('[red]Error:[/red] --skip-review-artifact-check requires --note "<reason>" so the bypass is recorded as override evidence.')
        raise typer.Exit(2)
    # --note only carries meaning as the reason for a skip; passed alone it is
    # inert. Warn rather than fail so a stray flag never blocks a merge (squad note).
    if note and note.strip() and not skip_review_artifact_check:
        console.print(
            "[yellow]Note:[/yellow] --note has no effect without --skip-review-artifact-check; it is only recorded when the review-artifact gate is bypassed."
        )

    if not json_output:
        show_banner()

    try:
        repo_root = find_repo_root()
    except TaskCliError as exc:
        console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(1) from exc

    if abort:
        _dispatch_abort(repo_root, mission, release)
        return

    # WP04 (terminus-integrity-followups, FR-003/H1): the persisted strategy of
    # an interrupted merge, recovered on --resume so it wins over config/default
    # but yields to an explicit --strategy (and a contradicting --strategy is
    # refused below). Stays ``None`` on a fresh run, where the persisted value
    # is never consulted.
    persisted_strategy: MergeStrategy | None = None
    if resume:
        mission = _dispatch_resume(repo_root, mission, json_output=json_output)
        # Fall through to the normal merge flow which will detect the state.
        # FOLD-F2 (terminus-safety-invariant-01M2XFT7, T021/FR-012): a
        # genuinely-lanes.json-absent direct-on-target mission's
        # --skip-lanes/--no-lanes choice must survive --resume without the
        # operator re-passing the flag -- the lanes-manifest decision below
        # runs BEFORE ConsolidationState is loaded inside the executor, so recover
        # the persisted choice here and OR it into this invocation's flag.
        resumed_state = _load_merge_state_for_mission(repo_root, mission)
        if resumed_state is not None:
            # H2 legacy-marker fence (skip_lanes / FR-012) stays ordered BEFORE
            # any strategy consumption (post-plan HELD).
            if resumed_state.skip_lanes:
                skip_lanes = True
            persisted_strategy = _persisted_strategy(resumed_state)

    _enforce_git_preflight(repo_root, json_output=json_output)

    # T009 / WP04 FR-003 — Resolve strategy precedence:
    #   fresh:  explicit --strategy > config > SQUASH
    #   resume: explicit --strategy > persisted > config > SQUASH,
    #           and an explicit --strategy that flips the persisted one REFUSEs (H1).
    try:
        resolved_strategy: MergeStrategy = _resolve_effective_merge_strategy(
            explicit=strategy,
            persisted=persisted_strategy,
            config=load_merge_config(repo_root).strategy,
            is_resume=resume,
        )
    except MergeStrategyFlipError as exc:
        console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(1) from exc

    resolved_mission = _resolve_slug_or_exit(repo_root, mission)

    # FR-004/FR-005: refuse an unknown ``--mission`` handle with the canonical
    # not-found BEFORE the lanes load (which would otherwise raise the misleading
    # "lanes.json is required …" MissingLanesError). Confined to this fresh caller
    # (and ``_dispatch_resume``) — never the shared ``_resolve_slug_or_exit`` — so
    # ``merge --abort`` keeps tolerating a partial-state, dir-gone handle. Scoped to
    # the fresh flow (``not resume``): the resume flow has its OWN gate in
    # ``_dispatch_resume`` and, when it adopts a slug from active merge state, that
    # mission is known-good — re-probing the dir here would wrongly reject it.
    if not resume and resolved_mission and not _resolved_mission_dir_exists(repo_root, resolved_mission):
        error_msg = mission_not_found_message(resolved_mission)
        if json_output:
            print(json.dumps({"spec_kitty_version": cli_version(), "error": error_msg}))
        else:
            console.print(f"[red]Error:[/red] {error_msg}")
        raise typer.Exit(1)

    # T004: Auto-detect existing state when running merge without --resume
    if not resume and resolved_mission:
        existing_state = load_state(repo_root, resolved_mission)
        if existing_state is not None and existing_state.remaining_wps:
            console.print(
                f"[bold cyan]Detected interrupted merge[/bold cyan] for {resolved_mission} "
                f"({len(existing_state.completed_wps)}/{len(existing_state.wp_order)} WPs done). "
                "Auto-resuming."
            )

    try:
        resolved_target_branch, target_source = _resolve_target_branch(repo_root, resolved_mission, target_branch)
    except MissionMetaReadError as exc:
        # FR-005 fail-closed: a corrupt/unreadable meta.json must abort the merge
        # with a clean, visible error and non-zero exit — never a raw traceback,
        # and never a silent fall-through to the repo default branch. The error
        # is surfaced (corruption visible), not swallowed.
        error_msg = f"Cannot resolve the merge target branch: {exc}. meta.json exists but is corrupt or unreadable; fix it before merging."
        if json_output:
            print(json.dumps({"spec_kitty_version": cli_version(), "error": error_msg}))
        else:
            console.print(f"[red]Error:[/red] {error_msg}")
        raise typer.Exit(1) from exc
    _validate_target_branch(
        repo_root,
        resolved_mission,
        resolved_target_branch,
        target_source,
        json_output=json_output,
    )

    if json_output and not dry_run:
        print(
            json.dumps(
                {
                    "spec_kitty_version": cli_version(),
                    "error": "--json is currently supported with --dry-run only.",
                }
            )
        )
        raise typer.Exit(1)

    if resolved_mission:
        _enforce_retention_cleanup(
            repo_root,
            resolved_mission,
            delete_branch=delete_branch,
            remove_worktree=remove_worktree,
            json_output=json_output,
        )

    if dry_run:
        # FR-012 / #5653: the notice decision is the pure
        # ``canceled_attestation.dry_run_attestation_notice``.
        for notice in _dry_run_attestation_notices(attested_wps, approved_attested_wps, no_implementation_wps, json_output=json_output):
            console.print(f"[yellow]Note:[/yellow] {notice}")
        # WP06 (#2057): the dry-run preview + payload build lives in the
        # ``forecast`` seam. Behavior + JSON key set preserved byte-for-byte
        # (FR-001, FR-004); ``run_dry_run_forecast`` terminates the dry-run path.
        #
        # #3131 FR-008: the RAW tri-state flags are threaded through so the
        # forecast resolves the effective cleanup decision through
        # ``resolve_merge_retention`` (against the mission's primary meta.json)
        # exactly as the real merge path does. An unset flag (``None``) therefore
        # lets a mission's retention policy govern the preview — the dry-run
        # forecast now reflects the resolved retain/delete decision, not the
        # pre-#3131 delete/remove default.
        run_dry_run_forecast(
            repo_root=repo_root,
            resolved_feature=resolved_mission,
            resolved_target_branch=resolved_target_branch,
            resolved_strategy=resolved_strategy,
            delete_branch=delete_branch,
            remove_worktree=remove_worktree,
            push=push,
            json_output=json_output,
            dependency_refs=dependency_refs,
            retarget=retarget,
        )
        return

    if not resolved_mission:
        console.print("[red]Error:[/red] Mission slug could not be resolved. Use --mission <slug>.")
        raise typer.Exit(2)

    _run_real_merge(
        repo_root,
        resolved_mission=resolved_mission,
        resolved_target_branch=resolved_target_branch,
        resolved_strategy=resolved_strategy,
        delete_branch=delete_branch,
        remove_worktree=remove_worktree,
        push=push,
        allow_sparse_checkout=allow_sparse_checkout,
        yes=yes,
        skip_review_artifact_check=skip_review_artifact_check,
        skip_note=note,
        skip_lanes=skip_lanes,
        attest_canceled_superseded=attested_wps,
        attest_reason=attest_reason if (attested_wps or approved_attested_wps or no_implementation_wps) else None,
        attest_approved_reviewed=approved_attested_wps,
        attest_no_implementation=no_implementation_wps,
        origin_check=origin_check if isinstance(origin_check, str) else None,
        dependency_refs=dependency_refs,
        retarget=retarget,
        retarget_reason=retarget_reason,
    )


def _clean_attestation_inputs(wp_ids: object, reason: object) -> tuple[tuple[str, ...], str | None]:
    """Normalise raw attestation flag values: stripped, de-duplicated WP ids and a string reason (or ``None``).

    Like :func:`_clean_mission_option`, a direct Python call of ``consolidate()``
    that omits these parameters passes the unresolved ``typer.Option``
    sentinel; anything that is not a list of strings / a string is treated as
    "not supplied" rather than iterated.
    """
    if not isinstance(wp_ids, (list, tuple)):
        wp_ids = ()
    if not isinstance(reason, str):
        reason = None
    return tuple(dict.fromkeys(wp.strip() for wp in wp_ids if isinstance(wp, str) and wp.strip())), reason


def _clean_dependency_refs(raw: object) -> tuple[str, ...]:
    """Normalise the raw ``--dependency-ref`` values: stripped, de-duplicated, order kept (#6771).

    Like :func:`_clean_attestation_inputs`, a direct Python call of ``consolidate()`` that omits
    the parameter passes the unresolved ``typer.Option`` sentinel; anything that is not a list of
    strings is "not supplied" rather than iterated.
    """
    if not isinstance(raw, (list, tuple)):
        return ()
    return tuple(dict.fromkeys(ref.strip() for ref in raw if isinstance(ref, str) and ref.strip()))


def _validated_attestation_flags(wp_ids: object, reason: object, approved_wp_ids: object = None, no_implementation_wp_ids: object = None) -> tuple[str, ...]:
    """CLI-boundary check for FR-012's flags, BEFORE any merge work runs.

    ``--attest-canceled-superseded`` without a non-blank ``--attest-reason`` is
    refused (exit 2) so the attestation always records why. ``--attest-reason``
    alone (no attestation flag; *approved_wp_ids* and *no_implementation_wp_ids* being
    ``--attest-approved-reviewed``'s and ``--attest-no-implementation``'s) is inert:
    warn, never fail (mirrors ``--note``).
    """
    requested, reason = _clean_attestation_inputs(wp_ids, reason)
    if requested and not (reason and reason.strip()):
        console.print('[red]Error:[/red] --attest-canceled-superseded requires --attest-reason "<what you checked>" so the attestation records why.')
        raise typer.Exit(2)
    other_requests = _clean_attestation_inputs(approved_wp_ids, None)[0] + _clean_attestation_inputs(no_implementation_wp_ids, None)[0]
    if reason and reason.strip() and not requested and not other_requests:
        console.print(
            f"[yellow]Note:[/yellow] --attest-reason has no effect without --attest-canceled-superseded, {ATTEST_APPROVED_FLAG} or {ATTEST_NO_IMPLEMENTATION_FLAG}."
        )
    return requested


def _validated_approved_attestation_flags(wp_ids: object, reason: object) -> tuple[str, ...]:
    """CLI-boundary check for ``--attest-approved-reviewed`` (#5668): without a non-blank ``--attest-reason`` it is refused (exit 2)."""
    requested, reason = _clean_attestation_inputs(wp_ids, reason)
    if requested and not (reason and reason.strip()):
        console.print(f'[red]Error:[/red] {ATTEST_APPROVED_FLAG} requires --attest-reason "<what you checked>" so the attestation records why.')
        raise typer.Exit(2)
    return requested


def _validated_no_implementation_attestation_flags(wp_ids: object, reason: object) -> tuple[str, ...]:
    """CLI-boundary check for ``--attest-no-implementation`` (#6715): without a non-blank ``--attest-reason`` it is refused (exit 2)."""
    requested, reason = _clean_attestation_inputs(wp_ids, reason)
    if requested and not (reason and reason.strip()):
        console.print(
            f'[red]Error:[/red] {ATTEST_NO_IMPLEMENTATION_FLAG} requires --attest-reason "<why no implementation is owed>" so the attestation records why.'
        )
        raise typer.Exit(2)
    return requested


def _dry_run_attestation_notices(
    canceled_wps: tuple[str, ...], approved_wps: tuple[str, ...], no_implementation_wps: tuple[str, ...] = (), *, json_output: bool
) -> list[str]:
    """The ``--dry-run`` "attestation not applied" notices, one per attestation flag in use (FR-012, #5653, #5668, #6715)."""
    candidates = (
        dry_run_attestation_notice(canceled_wps, dry_run=True, json_output=json_output),
        dry_run_attestation_notice(approved_wps, dry_run=True, json_output=json_output, flag=ATTEST_APPROVED_FLAG, unevaluated="the approved bound"),
        dry_run_attestation_notice(
            no_implementation_wps, dry_run=True, json_output=json_output, flag=ATTEST_NO_IMPLEMENTATION_FLAG, unevaluated="implementation evidence"
        ),
    )
    return [notice for notice in candidates if notice is not None]


# ─────────────────────────────────────────────────────────────────────────────
# Migration stub (#3080, C-004, FR-002): the ``merge`` command was renamed to
# ``spec-kitty consolidate``. This command is registered HIDDEN + deprecated
# and carries NO working body -- it never runs consolidation, never shares the
# real ``consolidate()`` logic, and never silently succeeds. It only exists so
# a caller still typing the old command name gets a loud, actionable error
# instead of Click's generic "no such command". ``context_settings`` makes the
# stub swallow every flag (--resume/--abort/--dry-run/...) via Click's
# ignore-unknown-options + allow-extra-args pass-through so ANY former
# ``merge`` invocation reaches this function and prints the migration message,
# rather than failing earlier on an "unknown option" parse error.
# ─────────────────────────────────────────────────────────────────────────────
_MERGE_RENAMED_MESSAGE = "[red]Error:[/red] The `merge` command has been renamed to `spec-kitty consolidate`. Re-run with `spec-kitty consolidate` (same flags)."


def merge_removed_stub(ctx: typer.Context) -> None:
    """[REMOVED] Renamed to ``spec-kitty consolidate`` -- this stub always fails."""
    del ctx
    console.print(_MERGE_RENAMED_MESSAGE)
    raise typer.Exit(1)


__all__ = [
    "_has_transition_to",
    "_assert_merged_wps_reached_done",
    "_assert_merged_wps_done_on_target",
    "_reconcile_completed_wps_for_resume",
    "_assert_baseline_merge_commit_on_target",
    "_record_baseline_merge_commit",
    "_recorded_baseline_from_working_meta",
    "_read_committed_meta_json",
    "BaselineMergeCommitError",
    "_mark_wp_merged_done",
    "_project_status_bookkeeping_to_target",
    "_validate_mission_slug_path_segment",
    "_target_bookkeeping_status_paths",
    "_assert_status_path_within_target_surface",
    "_assert_status_surface_path_is_trusted",
    "_target_branch_still_at_baseline",
    "_load_merge_state_for_mission",
    "_load_or_create_merge_state",
    "_clear_merge_state_for_mission",
    "_run_lane_based_consolidation",
    "_run_lane_based_consolidation_locked",
    "_classify_porcelain_lines",
    "_lane_already_integrated",
    "_raw_porcelain_status",
    "_paths_have_status_changes",
    "_resolve_merge_actor",
    "_refresh_primary_checkout_after_merge",
    "_effective_push_requested",
    "_enforce_canonical_status_history",
    "_enforce_planning_artifact_target_branch",
    "_warn_or_confirm_hollow_reviews",
    "_is_linear_history_rejection",
    "_emit_remediation_hint",
    "_branch_trees_equal",
    "_check_mission_branch",
    "_has_branch_ref",
    "_is_git_repo",
    "_enforce_target_branch_sync_preflight",
    "_enforce_review_artifact_consistency",
    "_collect_hollow_review_warnings",
    "_target_branch_sync_payload",
    "_bake_mission_number_into_mission_branch",
    "target_branch_sync_remediation",
    "TARGET_BRANCH_NOT_SYNCHRONIZED",
    "TARGET_BRANCH_SYNC_INVARIANT",
    "_STATUS_EVENTS_FILENAME",
    "_STATUS_FILENAME",
    "MissionBranchBlocker",
    "HollowReviewWarnings",
    "LINEAR_HISTORY_REJECTION_TOKENS",
    "path_is_under_worktrees",
    "consolidate",
    "merge_removed_stub",
]
