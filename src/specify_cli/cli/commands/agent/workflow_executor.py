"""I/O-heavy executor phases for the ``agent/workflow.py`` decomposition (WP02, T008).

coord-authority-trio-degod-01KX7094: the counterpart to
``workflow_cores.py`` -- this module holds the pieces of ``implement()`` /
``review()`` that open worktrees, run git, read/write status artifacts, or
otherwise touch the outside world. ``implement``/``review``/
``_resolve_review_context`` themselves stay defined in ``workflow.py`` (the
Typer-shell layer) and call these phase functions in sequence.

Monkeypatch-safety (load-bearing, read before editing): several existing
test files replace names via ``monkeypatch.setattr(workflow, "<name>",
...)`` / ``monkeypatch.setattr(workflow_module, "<name>", ...)`` /
``unittest.mock.patch("specify_cli.cli.commands.agent.workflow.<name>",
...)`` / ``patch.object(workflow_module, "<name>", ...)`` (catalogued by an
exhaustive repo-wide grep across ALL FOUR patch idioms before this split):
``_commit_via_coordination_transaction``, ``_commit_workflow_change``,
``build_charter_context``, ``feature_status_lock``, ``get_main_repo_root``,
``is_worktree_context``, ``_load_coord_branch_meta``, ``locate_project_root``,
``locate_work_package``, ``resolve_planning_read_dir``,
``resolve_workspace_for_wp``, ``_revert_coordination_commit``,
``safe_commit``, ``_sync_lane_after_coordination_commit``,
``top_level_implement``. A bare
``from specify_cli.cli.commands.agent.workflow import <name>`` at this
module's top level would FREEZE a reference to the pre-patch function
object at import time -- a test's ``monkeypatch.setattr(workflow, ...)``
mutates ``workflow.__dict__``, which a frozen import never re-reads.  Every
call in this module into a name still defined in ``workflow.py`` therefore
goes through :func:`_wf`, a lazy accessor that re-reads
``workflow.__dict__`` on every call (the same pattern ``workflow.py``'s own
``_workflow_placement_seam`` already uses for ``mission_runtime.
placement_seam``) -- this is also what avoids a circular import at module
load time (``workflow.py`` imports this module for its re-export shims).
"""

from __future__ import annotations

import logging
import sys
from collections.abc import Callable
from contextlib import ExitStack
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType
from typing import TYPE_CHECKING, Any, NoReturn, cast

import typer

from kernel.git import GitCommandError, status_entries

from mission_runtime import ActionContextError, MissionArtifactKind, OwnedCheckout, placement_seam
from specify_cli.cli.commands._commit_recipes import safe_commit_recipe
from specify_cli.core.commit_recipe import implementation_commit_step
from specify_cli.cli.commands.implement_claim import DispatchedClaimIdentity, claim_status_pair_paths
from specify_cli.cli.commands.agent.workflow_cores import (
    has_prior_rejection,
    is_missing_canonical_status_error,
    missing_canonical_status_message,
    render_isolation_banner,
    render_resolved_agent_identity,
    render_wp_prompt_wrapper,
    resolve_review_feedback_context,
    shared_artifact_guidance,
    workspace_contract_description,
)
from specify_cli.core.constants import MISSION_TYPE_RESEARCH
from specify_cli.core.subtask_recipe import mark_status_recipe
from specify_cli.missions._read_path_resolver import mission_write_lock_dir
from specify_cli.requirement_mapping.text import CitedRequirement
from specify_cli.review.context_block import describe_gap, render_review_context, review_diff_command, review_header_line, review_log_command
from specify_cli.review.context_inputs import cited_requirements
from specify_cli.review.wp_range import WpReviewRange, resolve_wp_review_range
from specify_cli.review.lane_test_invocation import (
    render_lane_test_invocation_failure_lines,
    render_lane_test_invocation_lines,
    workspace_lane_test_invocation,
)
from specify_cli.mission import get_deliverables_path, get_mission_type
from specify_cli.status import FORCE_NOTE_HINT, ActorRole, Lane, StoreError, WorkPackageClaimConflict, WorkPackageStartRejected, read_wp_frontmatter
from specify_cli.status import RollbackOutcome, RollbackPoint, RollbackRefusal, UNBOUNDED_LOCK_WAIT, appended_event_ids, capture_rollback_point, mission_write_lock
from specify_cli import status as _status_facade
from specify_cli.task_utils import extract_scalar
from specify_cli.workspace.context import MISSION_BRANCH_CHECKOUT_KIND, ResolvedWorkspace, husk_resolution_error

if TYPE_CHECKING:
    from specify_cli.coordination.types import CommitReceipt
    from specify_cli.status import AgentAssignment
    from specify_cli.status.resolved_binding import ResolvedBinding
    from specify_cli.status.wp_metadata import WPMetadata
    from specify_cli.task_utils import WorkPackage

logger = logging.getLogger(__name__)


def _wf() -> ModuleType:
    """Lazy accessor for the ``workflow`` module -- see module docstring.

    Explicit local annotation re-narrows the import from ``Any`` back to
    ``ModuleType`` -- the project's ``follow_imports = "skip"`` mypy config
    for ``specify_cli.*`` (pyproject.toml) means a cross-module late import
    is otherwise seen as ``Any`` (the same pattern documented in
    ``missions/_read_path_resolver.py``).
    """
    from specify_cli.cli.commands.agent import workflow as _workflow_module

    module: ModuleType = _workflow_module
    return module


def _locate_wp(repo_root: Path, mission_slug: str, normalized_wp_id: str) -> WorkPackage:
    """Typed accessor for ``workflow.locate_work_package`` (#2675 T054).

    ``_wf()`` returns ``ModuleType``, so ``.locate_work_package(...)`` leaks
    ``Any`` through every call site. This is the ONE sanctioned ``cast`` in
    this module -- every ``locate_work_package`` call site (erroring or not)
    routes through here instead of scattering casts at each read site.
    """
    return cast(
        "WorkPackage",
        _wf().locate_work_package(repo_root, mission_slug, normalized_wp_id),
    )


# ---------------------------------------------------------------------------
# T008 -- the two functions the WP names explicitly
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class _CommitFailureContext:
    """The status-artifact rollback inputs threaded to :func:`_handle_commit_failure`.

    The rollback point is captured under the Mission write lock before the claim's
    first status write; ``repo_root`` locates that lock for the rollback itself.
    """

    rollback_point: RollbackPoint
    repo_root: Path


def _committed_receipt_sha(repo_root: Path, ref: str) -> str | None:
    """Tip of *ref* (the commit that carries an already-committed claim), or ``None`` when unreadable."""
    from kernel.git import run_git

    result = run_git(repo_root, "rev-parse", "--verify", "--quiet", ref, check=False)
    if result.returncode != 0:
        return None
    return result.stdout.decode("utf-8", "replace").strip() or None


def _report_refused_rollback(outcome: RollbackOutcome, *, wp_id: str, operation: str, exc: BaseException | None, failed_step: str | None = None) -> bool:
    """Print the truthful account of a rollback that left the files alone; return ``True`` when the claim was committed.

    *failed_step* names what failed after the claim was committed; it defaults to the follow-up
    commit of *operation* (the lane-sync caller names the lane sync instead).
    """
    if outcome.refusal is RollbackRefusal.TAIL_ALREADY_COMMITTED:
        cause = f": {exc}" if exc is not None else ""
        step = failed_step or f"follow-up {operation} commit"
        print(f"{wp_id} claim was committed; the {step} failed{cause}")
        return True
    print(outcome.message())
    return False


def _handle_commit_failure(
    *,
    exc: Exception,
    receipt_ref: str,
    message: str,
    wp_id: str,
    operation: str,
    rollback: _CommitFailureContext,
    error_prefix: str,
    include_recovery_note: bool,
) -> NoReturn:
    """Roll back status artifacts, record the receipt, surface, exit.

    coord-commit-integrity WP01/T002 (campsite): the shared body of the two
    copy-paste ``except`` arms in :func:`commit_workflow_change` (the
    BookkeepingTransaction arm and the legacy ``safe_commit`` arm).

    When a chained ``safe_commit`` recovery already created a commit
    (``_safe_commit_recovery_commit_sha`` returns a SHA) the status artifacts
    are NOT rolled back (the commit is real). Otherwise the rows this operation
    appended are cut under the Mission write lock; a rollback that refuses
    (``STATUS_ROLLBACK_REFUSED``) leaves the files untouched, and when the rows
    are already committed the claim is reported as committed (#5819, #5804) and
    its receipt recorded as ``committed``. ``error_prefix`` is the arm-specific
    message head (``": {exc}"`` is always appended); the legacy arm additionally
    appends a recovery note (``include_recovery_note``).
    """
    w = _wf()
    recovery_commit_sha = w._safe_commit_recovery_commit_sha(exc)
    outcome: RollbackOutcome | None = None
    if recovery_commit_sha is None:
        outcome = w._restore_status_artifacts(rollback_point=rollback.rollback_point, repo_root=rollback.repo_root)
    if outcome is not None and outcome.refusal is RollbackRefusal.TAIL_ALREADY_COMMITTED:
        w._record_receipt(receipt_ref, message, "committed", sha=_committed_receipt_sha(rollback.repo_root, receipt_ref), wp_id=wp_id)
        _report_refused_rollback(outcome, wp_id=wp_id, operation=operation, exc=exc)
        raise typer.Exit(1) from exc
    w._record_receipt(receipt_ref, message, "refused", sha=recovery_commit_sha, wp_id=wp_id)
    error_text = f"{error_prefix}: {exc}"
    if outcome is not None and not outcome.rolled_back:
        error_text = f"{error_text}. {outcome.message()}"
    elif include_recovery_note:
        recovery_note = (
            "Commit was created before staging recovery failed; status artifacts were not rolled back."
            if recovery_commit_sha is not None
            else "Event log rolled back to pre-emit state."
        )
        error_text = f"{error_text}. {recovery_note}"
    print(error_text)
    raise typer.Exit(1) from exc


def _sync_lane_or_revert(
    *,
    receipt: CommitReceipt,
    repo_root: Path,
    mission_slug: str,
    coord_branch: str,
    wp_id: str,
    operation: str,
    rollback_point: RollbackPoint,
    claim_event_ids: list[str] | None,
) -> None:
    """Auto-rebase the lane after a coordination commit; on refusal revert the commit and roll back.

    The revert and the rollback run under a re-acquired Mission write lock (the caller
    may have released it for the sync), and the rollback cuts only *claim_event_ids*,
    so a row another writer appended meanwhile makes it refuse instead of cutting it.
    """
    w = _wf()
    try:
        w._sync_lane_after_coordination_commit(
            repo_root=repo_root,
            mission_slug=mission_slug,
            wp_id=wp_id,
            coord_branch=coord_branch,
        )
    except Exception as exc:  # noqa: BLE001 — structured sync refusal
        try:
            with mission_write_lock(mission_write_lock_dir(repo_root, mission_slug), repo_root=repo_root, timeout=UNBOUNDED_LOCK_WAIT):
                w._revert_coordination_commit(receipt)
                # The real revert already removed the claim's rows from the log. An empty tail
                # is the finished state (still restore status.json); a non-empty one must be
                # exactly the claim's rows, so a foreign row makes the rollback refuse.
                reverted = appended_event_ids(rollback_point) == []
                if reverted or claim_event_ids is not None:
                    outcome = w._restore_status_artifacts(
                        rollback_point=rollback_point, repo_root=repo_root, expected_event_ids=None if reverted else claim_event_ids
                    )
                else:
                    # The claim's rows could not be read as whole rows while the lock was held, so
                    # there is no ownership proof for what follows the capture point: cut nothing.
                    outcome = RollbackOutcome(rolled_back=False, refusal=RollbackRefusal.TAIL_UNPARSEABLE, events_path=rollback_point.events_path)
            # A rows-still-committed tail means the revert left the claim in place: the
            # output says "committed", so the receipt stays committed too.
            if outcome.refusal is not RollbackRefusal.TAIL_ALREADY_COMMITTED:
                w._mark_receipt_refused(commit_sha=receipt.commit_sha)
            if not outcome.rolled_back:
                _report_refused_rollback(outcome, wp_id=wp_id, operation=operation, exc=exc, failed_step=f"lane sync after the {operation} commit")
        except Exception as rollback_exc:  # noqa: BLE001 — rollback is best-effort; the original sync error is rendered and re-raised below
            print(f"Error: Failed to rollback lifecycle state after lane sync refusal: {rollback_exc}")
            print(
                f"  {wp_id} stays claimed and its lane was not synced. Resolve the lane conflict, then run "
                f"`spec-kitty agent action implement {wp_id}` again to re-sync, or move it back with "
                f"`spec-kitty agent tasks move-task {wp_id} --to planned --mission {mission_slug}`."
            )
        w._render_lane_auto_rebase_failure(exc)
        raise typer.Exit(1) from exc


def commit_workflow_change(
    *,
    repo_root: Path,
    mission_slug: str,
    target_branch: str,
    paths: list[Path],
    message: str,
    operation: str,
    wp_id: str,
    rollback_point: RollbackPoint,
    auto_rebase_lane_after_commit: bool = False,
    before_lane_sync: Callable[[], None] | None = None,
) -> None:
    """Commit a workflow change with atomic event-log rollback on failure.

    For modern (post-WP03) missions with ``coordination_branch`` in
    meta.json, routes through :class:`BookkeepingTransaction` so the
    event-log append is atomically reversible (FR-010, FR-011) and the
    commit lands on the coordination branch (FR-005).

    For legacy missions without ``coordination_branch``, falls back to
    the bare :func:`safe_commit` path but still truncates the event log
    on commit failure to ``rollback_point``. WP08 will replace this
    fallback with a proper legacy bridge.

    Records the outcome via ``_record_receipt`` so the T029 terminal
    summary can render it.

    ``before_lane_sync`` runs once the commit has landed and before the lane
    auto-rebase (which may run ``uv lock``); a claim caller passes the release of
    its Mission write lock so the slow sync never holds the lock. A lane-sync
    refusal reverts the commit and rolls the log back under a re-acquired lock,
    cutting only the rows read from the log while the lock was still held.

    Raises:
        typer.Exit(1): On commit failure (after rollback).
    """
    w = _wf()

    # #2508 fix (FR-010, the #2160-class read-source bug): ``feature_dir`` is
    # the STATUS_STATE-partition read (a coord-topology mission's coord
    # WORKTREE, per ``_canonical_status_feature_dir``) -- but ``meta.json`` is
    # ``PRIMARY_METADATA``, a PRIMARY-partition kind that lives ONLY on the
    # primary checkout (mirrors ``worktree_allocator._read_coordination_branch``
    # and the dozen other ``MissionArtifactKind.PRIMARY_METADATA`` read sites).
    # A coord worktree's checked-out ``meta.json`` snapshot can be stale, absent,
    # or predate the ``coordination_branch`` field -- reading identity off it
    # silently returns ``(None, None, None)`` and misfires the legacy
    # ``safe_commit`` fallback below even for a genuine coord-topology mission.
    # Anchor this read on the primary surface via the same kind-aware seam
    # every other identity read in this module already uses.
    primary_meta_dir = w._resolve_workflow_read_dir(
        repo_root=repo_root, mission_slug=mission_slug, kind=MissionArtifactKind.PRIMARY_METADATA
    )
    coord_branch, mission_id, mid8 = w._load_coord_branch_meta(primary_meta_dir)
    rollback_ctx = _CommitFailureContext(rollback_point=rollback_point, repo_root=repo_root)
    # T017: the seam-resolved STATUS_STATE placement. The MECHANISM choice
    # below (BookkeepingTransaction vs. the legacy safe_commit fallback) still
    # keys off ``_load_coord_branch_meta`` — it needs the concrete
    # ``mission_id``/``mid8`` identity fields the transaction requires, which
    # the seam's ref-only CommitTarget does not carry. But the legacy leaf's
    # DESTINATION ref is threaded from this ONE resolution rather than the
    # raw, un-seam-resolved ``target_branch`` parameter (C-001).
    placement = w._resolve_workflow_placement(
        repo_root=repo_root, mission_slug=mission_slug, kind=MissionArtifactKind.STATUS_STATE
    )
    if placement.ref != target_branch:
        # Diagnostic only (never authoritative): the seam is the single
        # placement authority (C-001); ``target_branch`` is whatever ref the
        # caller had checked out (:func:`_ensure_target_branch_checked_out`
        # tracks the user's CURRENT branch, not necessarily the mission's
        # canonical target). A divergence here is exactly the ad hoc-vs-seam
        # drift this mission exists to surface.
        logger.debug(
            "_commit_workflow_change: seam-resolved STATUS_STATE placement %r "
            "diverges from the caller-supplied target_branch %r for mission %r",
            placement.ref,
            target_branch,
            mission_slug,
        )

    if coord_branch and mission_id and mid8:
        try:
            receipt = w._commit_via_coordination_transaction(
                coord_branch=str(coord_branch),
                repo_root=repo_root,
                mission_id=str(mission_id),
                mission_slug=mission_slug,
                mid8=str(mid8),
                paths=paths,
                message=message,
                operation=operation,
                wp_id=wp_id,
            )
        except typer.Exit:
            outcome = w._restore_status_artifacts(rollback_point=rollback_point, repo_root=repo_root)
            if not outcome.rolled_back and _report_refused_rollback(outcome, wp_id=wp_id, operation=operation, exc=None):
                w._record_receipt(str(coord_branch), message, "committed", sha=_committed_receipt_sha(repo_root, str(coord_branch)), wp_id=wp_id)
            raise
        except Exception as exc:  # noqa: BLE001 — surface + exit
            _handle_commit_failure(
                exc=exc,
                receipt_ref=str(coord_branch),
                message=message,
                wp_id=wp_id,
                operation=operation,
                rollback=rollback_ctx,
                error_prefix=f"Error: Failed to record {operation} via BookkeepingTransaction",
                include_recovery_note=False,
            )
        if auto_rebase_lane_after_commit:
            claim_event_ids = appended_event_ids(rollback_point)
            if before_lane_sync is not None:
                before_lane_sync()
            _sync_lane_or_revert(
                receipt=receipt,
                repo_root=repo_root,
                mission_slug=mission_slug,
                coord_branch=str(coord_branch),
                wp_id=wp_id,
                operation=operation,
                rollback_point=rollback_point,
                claim_event_ids=claim_event_ids,
            )
        return

    # FR-002(a) misroute-to-legacy guard (WP01/T003, #2861). We only reach here
    # when the modern branch above was NOT taken, i.e. the identity triple is
    # incomplete (``mission_id``/``mid8`` unresolved). If ``coord_branch`` is
    # nonetheless present, this is a COORD-routed topology with a corrupt/partial
    # identity: falling through to ``_commit_via_legacy_safe_commit`` would commit
    # coordination artifacts from ``repo_root`` (whose HEAD is the caller's target
    # branch, not the coord branch) — the silent-misroute class behind #2861
    # (either a ``SafeCommitHeadMismatch`` or, worse, a phantom "already
    # committed" no-op over gitignored ``.worktrees/`` paths). Fail loud instead;
    # never route coord paths through the legacy repo_root leaf.
    if coord_branch:
        print(
            f"Error: coord-commit misroute prevented for {wp_id}: mission "
            f"{mission_slug!r} declares coordination_branch {str(coord_branch)!r} but "
            f"its identity triple is incomplete (mission_id/mid8 unresolved). Refusing "
            f"to commit coordination artifacts from the repository root. Repair "
            f"meta.json (mission_id/mid8) and retry."
        )
        raise typer.Exit(1)

    # Legacy fallback (TODO(WP08): replace with the legacy bridge). Genuinely
    # coord-less (no coordination_branch); ``_commit_via_legacy_safe_commit``
    # commits, and runs its pre-check, in the placement seam's status checkout
    # for ``mission_slug`` (#7633).
    try:
        w._commit_via_legacy_safe_commit(
            repo_root=repo_root,
            target_branch=placement.ref,
            paths=paths,
            message=message,
            wp_id=wp_id,
            mission_slug=mission_slug,
        )
    except Exception as exc:  # noqa: BLE001 — surface + truncate + exit
        _handle_commit_failure(
            exc=exc,
            receipt_ref=placement.ref,
            message=message,
            wp_id=wp_id,
            operation=operation,
            rollback=rollback_ctx,
            error_prefix=f"Error: Failed to commit workflow status update for {wp_id}",
            include_recovery_note=True,
        )


def claim_status_dir(main_repo_root: Path, mission_slug: str) -> Path:
    """The status write surface a claim locks on (#5819): the one key both claim paths share.

    ``agent action implement`` and ``implement`` must take the same Mission write lock for one
    Mission, so both key it on this directory's name (the coordination worktree's Mission
    directory on a coord Mission, which can differ from the primary directory name).
    """
    status_dir: Path = _wf()._canonical_status_feature_dir(main_repo_root, mission_slug)
    return status_dir


def enter_checkout_claim_lock(stack: ExitStack, main_repo_root: Path, mission_slug: str, workspace: ResolvedWorkspace) -> None:
    """Hold the write-checkout claim lock on *stack* for a single_branch repo-root claim (#5796).

    Taken before the occupancy scan and kept until *stack* closes, i.e. through the
    claim emit, so two claimants of the one shared checkout cannot both pass the
    scan. A lane worktree (or a non-single_branch Mission) takes nothing. Lock
    order: this lock first, then any Mission write lock.
    """
    from specify_cli.lanes.checkout_occupancy import is_single_branch_repo_root_lane
    from specify_cli.status import write_checkout_claim_lock

    if is_single_branch_repo_root_lane(main_repo_root, mission_slug, workspace):
        stack.enter_context(write_checkout_claim_lock(main_repo_root))


def warn_shared_workspace_writers(
    main_repo_root: Path, mission_slug: str, wp_id: str, workspace: ResolvedWorkspace, agent: str | None
) -> list[str]:
    """Print the advisory #5099 warning for every other actor writing in *workspace*; return the lines.

    Advisory only: the commands have no JSON mode, so the lines are human output. An
    ``OSError``, ``ValueError``, ``RuntimeError`` (an unreadable status ref or worktree
    registry) or ``StoreError`` from the probe degrades to no warning. A
    ``StatusReadPathNotFound``, such as ``CoordinationBranchDeleted`` for a deleted
    coordination branch, is not caught and escapes to the command.
    """
    from specify_cli.lanes.checkout_occupancy import SharedWorkspaceWriter, shared_workspace_writers

    writers: list[SharedWorkspaceWriter]
    try:
        writers = shared_workspace_writers(main_repo_root, mission_slug, wp_id, workspace, agent)
    except (OSError, ValueError, RuntimeError, StoreError):
        logger.debug("shared-workspace probe failed for %s/%s", mission_slug, wp_id, exc_info=True)
        return []
    lines = [writer.warning() for writer in writers]
    for line in lines:
        print(line)
    return lines


def _record_shared_checkout_claim_base(main_repo_root: Path, mission_slug: str, wp_id: str, workspace: ResolvedWorkspace) -> None:
    """Record a non-single_branch planning WP's claim base from its shared checkout (#7860, FR-011).

    No-op for any other resolution kind (a lane worktree records its own at creation). A
    checkout whose ``HEAD`` does not resolve (an unborn branch) records nothing and is logged:
    the claim still proceeds as it did before this record existed, and the ``for_review`` gate
    then refuses with no recorded claim base rather than passing vacuously.
    """
    from specify_cli.lanes.claim_base import record_claim_base
    from specify_cli.workspace.context import is_shared_checkout_kind

    if not is_shared_checkout_kind(workspace.resolution_kind):
        return
    try:
        record_claim_base(main_repo_root, workspace.worktree_path, mission_slug, wp_id)
    except RuntimeError as exc:
        logger.warning("no claim base recorded for %s/%s: %s", mission_slug, wp_id, exc)


def guard_repo_root_claim(main_repo_root: Path, mission_slug: str, wp_id: str, workspace: ResolvedWorkspace) -> None:
    """Run the shared repo-root claim seam for ``agent action implement`` (#5459).

    A no-op for an ordinary lane worktree, whose guard and claim base run
    inside workspace creation. For a single_branch repo-root lane it delegates
    to :func:`specify_cli.lanes.implement_support.guard_repo_root_claim` and
    renders a write-checkout refusal as an ``Error:`` line with exit 1, before
    any status event is written. For the planning lane of any other topology
    (a shared checkout: the repository root checkout, or the Mission-branch
    checkout of a default Mission that has not landed) it runs no
    write-checkout refusal but records the claim base from that checkout, so
    the ``for_review`` gate has a starting point (#7860, FR-011), exactly as
    native ``implement`` does through workspace creation.
    """
    from specify_cli.lanes.checkout_occupancy import is_single_branch_repo_root_lane
    from specify_cli.lanes.implement_support import (
        WriteCheckoutDirtyError,
        WriteCheckoutOccupiedError,
        WriteCheckoutWrongBranchError,
        guard_repo_root_claim as _guard,
    )

    if not is_single_branch_repo_root_lane(main_repo_root, mission_slug, workspace):
        _record_shared_checkout_claim_base(main_repo_root, mission_slug, wp_id, workspace)
        return
    try:
        _guard(main_repo_root, mission_slug, wp_id, workspace)
    except (WriteCheckoutWrongBranchError, WriteCheckoutOccupiedError, WriteCheckoutDirtyError) as e:
        print(f"Error: {e} ({e.error_code})")
        raise typer.Exit(1) from e


def ensure_workspace_materialized(
    workspace: ResolvedWorkspace,
    wp_id: str,
    create_workspace: Callable[[], None],
    reenter_self_heal: Callable[[], None],
) -> None:
    """Ensure the already-resolved *workspace* is materialized on disk.

    FR-008/#1832 (C-IC05) — single resolution path. *workspace* is the
    canonical resolution produced once by the caller. This helper consumes that
    resolved context; it never re-runs ``resolve_workspace_for_wp``. A husk
    (path present, no ``.git``) is absent-but-blocked (#1833). When the
    workspace does not yet exist, *create_workspace* is invoked to materialize
    the worktree at the already-resolved path; ``ResolvedWorkspace.exists`` then
    re-stats disk, so the same contract reflects the freshly-created worktree.
    A second resolution authority — which could independently report "no
    workspace could be resolved" on a verified read-path — is exactly what this
    function eliminates.

    FR-005/#3281 (C-006): when the workspace already exists, *reenter_self_heal*
    is invoked instead of a bare early return — a retry over a leftover lane
    worktree (missing the recorded planning SHA, or an approved dependency-lane
    tip merged after this worktree was created) must re-enter the allocator's
    idempotent reuse-path self-heal, not silently short-circuit. This does NOT
    break the #1832/#1833 single-resolution invariant: *create_workspace* (a
    SECOND resolution authority / full ``top_level_implement``) still never
    runs when the workspace exists — only the dedicated, already-idempotent
    self-heal callable does, and it is a true no-op resume when the workspace's
    ancestry is already correct (the merge helpers' own
    ``git merge-base --is-ancestor`` short-circuit makes "ancestry-correct" and
    "stale" converge on the same call with different observable effect).

    A pure side-effect seam: it mutates disk (and re-stats the resolved context
    in place) but returns nothing — the caller already holds the canonical
    ``ResolvedWorkspace`` and must not rebind it to a second value.

    Raises:
        typer.Exit: husk detected, creation attempted from a worktree, the
            path was not materialized after creation, or self-heal raised.
    """
    if workspace.is_husk:
        print(f"Error: {husk_resolution_error(workspace.worktree_path)}")
        raise typer.Exit(1)

    if workspace.exists:
        try:
            reenter_self_heal()
        except typer.Exit:
            raise
        except Exception as e:
            print(f"Error self-healing workspace for {wp_id}: {e}")
            raise typer.Exit(1) from e
        return

    cwd = Path.cwd().resolve()
    if _wf().is_worktree_context(cwd):
        print("Error: Workspace does not exist and cannot be created from a worktree.")
        print("Run this command from the main repository:")
        print(f"  spec-kitty agent action implement {wp_id} --agent <your-name>")
        raise typer.Exit(1)

    print(f"Creating workspace for {wp_id}...")
    try:
        create_workspace()
    except typer.Exit:
        # Worktree creation failed - propagate error
        raise
    except Exception as e:
        print(f"Error creating worktree: {e}")
        raise typer.Exit(1) from e

    # Single resolution path: re-stat the already-resolved workspace; do NOT
    # re-resolve via a second authority.
    if not workspace.exists:
        print(
            f"Error: implement completed but the workspace at {workspace.worktree_path} "
            f"for {wp_id} was not materialized."
        )
        raise typer.Exit(1)


def refuse_without_governance(main_repo_root: Path, mission_slug: str, *, action: str, wp_id: str) -> None:
    """Consult an established governance provider before ``action`` claims ``wp_id``.

    Exits before any transition when the provider refuses, or is unavailable under
    the project's ``on_unavailable: refuse``; under ``report`` it continues and says
    so on stderr. A project with no provider established is not asked anything.
    """
    from specify_cli.core.governance_provider import GovernanceRefusal, gap_notice, preflight  # noqa: PLC0415

    mission_type, _deliverables = implement_resolve_mission_type(main_repo_root, mission_slug)
    operation = f"agent action {action} {wp_id} ({mission_slug})"
    try:
        guidance = preflight(main_repo_root, mission_type=mission_type, action=action, operation=operation)
    except GovernanceRefusal as exc:
        print(f"Error: {exc.error_code}: {exc}")
        raise typer.Exit(1) from exc
    notice = gap_notice(guidance, operation)
    if notice:
        print(notice, file=sys.stderr)


def render_charter_context_text(
    repo_root: Path, action: str, *, mission_type: str | None = None
) -> str:
    """Render charter context for workflow prompts.

    WP11 (T062/B-8/FR-012): ``mission_type`` is forwarded to
    ``build_charter_context`` so the action doctrine bundle resolves for the
    mission's grain. Without it the grain is typeless and degrades to an empty
    bundle (FR-003a) — governance declared but not delivered.

    When a governance provider is established, its answer (or its stated
    unavailability) is the governance; nothing local is consulted in its place.
    """
    from specify_cli.core.governance_provider import consult, render  # noqa: PLC0415

    provided = render(consult(repo_root, mission_type=mission_type, action=action))
    if provided is not None:
        return provided
    try:
        context = _wf().build_charter_context(
            repo_root, action=action, mark_loaded=True, mission_type=mission_type
        )
        text: str = context.text
        return text
    except Exception as exc:
        return f"Governance: unavailable ({exc})"


# ---------------------------------------------------------------------------
# Shared: writing a full prompt to the scoped /tmp namespace
# ---------------------------------------------------------------------------


def write_prompt_to_file(
    command_type: str,
    mission_slug: str,
    wp_id: str,
    content: str,
    *,
    repo_root: Path,
) -> Path:
    """Write full prompt content to a temp file for agents with output limits.

    The filename is scoped by ``mission_slug`` so that concurrent missions
    sharing a WP id (e.g. two missions both with ``WP01``) do not collide on the
    same ``/tmp`` path and overwrite each other's prompt (#1831).
    """
    from runtime.next._tmp_namespace import prompt_tmp_dir, write_prompt_file

    prompt_file = prompt_tmp_dir(repo_root) / f"spec-kitty-{command_type}-{mission_slug}-{wp_id}.md"
    write_prompt_file(prompt_file, content)
    return prompt_file


# ---------------------------------------------------------------------------
# ``implement()`` phase extractions (T009)
# ---------------------------------------------------------------------------


def implement_sparse_checkout_preflight(
    repo_root: Path, mission_slug: str, agent: str | None, allow_sparse_checkout: bool
) -> None:
    """WP05/T021 FR-007: sparse-checkout preflight, run before any worktree
    creation or state change. Raises ``typer.Exit(1)`` on refusal.

    *repo_root* is already the main repo root by the time ``implement()``
    calls this (resolved via ``get_main_repo_root`` at the top of the
    command) — re-deriving it here would be idempotent, so this phase takes
    it as given rather than re-calling ``get_main_repo_root``.
    """
    from specify_cli.git.sparse_checkout import SparseCheckoutPreflightError, require_no_sparse_checkout
    from specify_cli.mission_metadata import resolve_mission_identity

    mission_id_for_preflight: str | None = None
    try:
        # FR-005 (#2186): anchor the preflight ``mission_id`` on the PRIMARY
        # checkout. The kind-blind coord-aware resolvers
        # (``candidate_feature_dir_for_mission`` / ``resolve_feature_dir_for_mission``)
        # land on the STATUS-only husk (no meta.json) — a wrong/empty id for the
        # sparse-checkout override log. read-side-seam-primary-primitive-closure-01KYKMMT
        # WP05/FR-004: routed through the kind-aware seam instead — PRIMARY_METADATA
        # is a PRIMARY-partition kind, so it short-circuits to PRIMARY before any
        # coord probe and never lands on that husk.
        identity = resolve_mission_identity(
            placement_seam(repo_root, mission_slug).read_dir(MissionArtifactKind.PRIMARY_METADATA)
        )
        mission_id_for_preflight = identity.mission_id
    except Exception:  # noqa: BLE001 — meta.json may not exist for legacy missions
        mission_id_for_preflight = None

    try:
        require_no_sparse_checkout(
            repo_root=repo_root,
            command="spec-kitty agent action implement",
            override_flag=allow_sparse_checkout,
            actor=agent,
            mission_slug=mission_slug,
            mission_id=mission_id_for_preflight,
        )
    except SparseCheckoutPreflightError as exc:
        # Surface as a user-facing error. No worktree is created.
        print(f"Error: {exc}")
        raise typer.Exit(1) from exc


def implement_locate_wp(repo_root: Path, mission_slug: str, normalized_wp_id: str) -> WorkPackage:
    """Find the WP file, translating the canonical-status-missing case."""
    try:
        return _locate_wp(repo_root, mission_slug, normalized_wp_id)
    except RuntimeError as e:
        if is_missing_canonical_status_error(e):
            print(f"Error: {missing_canonical_status_message(normalized_wp_id, mission_slug)}")
            raise typer.Exit(1) from e
        print(f"Error locating work package: {e}")
        raise typer.Exit(1) from e
    except Exception as e:
        print(f"Error locating work package: {e}")
        raise typer.Exit(1) from e


def implement_check_wp_charter_precondition(main_repo_root: Path, wp: WorkPackage, normalized_wp_id: str) -> None:
    """C-006 charter precondition: check BEFORE any worktree creation or status transition."""
    wp_profile = extract_scalar(getattr(wp, "frontmatter", None) or "", "agent_profile")
    if not wp_profile:
        return

    from charter.activation.exceptions import CharterActivationError
    from charter.activation.invocation_context import ProjectContext

    from charter.drg import ArtifactKind

    pack_ctx = ProjectContext.from_repo(main_repo_root).require_pack_context()
    # Effective membership (FR-016): an explicit allow list or a deny entry excludes the profile.
    if not pack_ctx.admits(ArtifactKind.AGENT_PROFILE, wp_profile, available=frozenset({wp_profile})):
        activated = pack_ctx.allow_for(ArtifactKind.AGENT_PROFILE)
        activated_list = "(all except deactivated)" if activated is None else ", ".join(sorted(activated)) or "(none)"
        resolution_cmd = f"spec-kitty charter activate agent-profile {wp_profile}"
        print(
            f"Error: WP{normalized_wp_id} charter precondition FAILED\n"
            f"  Assigned profile '{wp_profile}' is not accessible through "
            f"the active charter.\n"
            f"  Currently activated: {activated_list}\n"
            f"  Run: {resolution_cmd}"
        )
        raise CharterActivationError(
            f"artifact={wp_profile!r}, "
            f"activated={activated_list!r}, "
            f"resolution={resolution_cmd!r}"
        )


def implement_check_dependency_gate(
    main_repo_root: Path, mission_slug: str, normalized_wp_id: str, wp_meta: WPMetadata
) -> None:
    """Gate the not-yet-started claim transition on dependency readiness.

    Re-invoking implement on a WP that is already
    in_progress/for_review/.../approved (resume, prompt redisplay,
    fix-cycle) must not be rejected just because a dependency later
    regressed out of approved/done — the lifecycle treats those
    re-invocations as no-op resumes, not new claims.
    """
    from specify_cli.core.dependency_graph import dependency_readiness_for_wp
    from specify_cli.status import read_events as dep_read_events
    from specify_cli.status import reduce as dep_reduce_events
    from specify_cli.status import resolve_lane_alias as dep_resolve_alias

    w = _wf()
    dependency_feature_dir = w._canonical_status_feature_dir(main_repo_root, mission_slug)
    dependency_snapshot = dep_reduce_events(dep_read_events(dependency_feature_dir))
    dependency_lanes = {
        wp_id: state.get("lane", Lane.PLANNED) for wp_id, state in dependency_snapshot.work_packages.items()
    }
    if normalized_wp_id not in dependency_snapshot.work_packages:
        print(f"Error: {missing_canonical_status_message(normalized_wp_id, mission_slug)}")
        raise typer.Exit(1)

    try:
        self_lane = Lane(dep_resolve_alias(str(dependency_lanes.get(normalized_wp_id, Lane.PLANNED))))
    except ValueError:
        self_lane = Lane.PLANNED
    if self_lane not in (Lane.PLANNED, Lane.CLAIMED):
        return

    # Thread per-dependency provenance (the reduced snapshot state dicts) into
    # the gate so a canceled-with-operator-provenance dependency counts as
    # resolved (FR-009). Collapsing to the lane-only map here would make the
    # provenance-aware authority inert at the CLI claim path (pedro HIGH).
    # Pre-flight UX only (FR-014, fsm-write-path-integrity WP04). The authoritative
    # dependency gate is `GuardContext.dependency_ready`, resolved in-lock by the emit shells.
    readiness = dependency_readiness_for_wp(
        normalized_wp_id,
        wp_meta.dependencies,
        dependency_lanes,
        provenance=dependency_snapshot.work_packages,
    )
    if not readiness.satisfied:
        blocked = ", ".join(readiness.unsatisfied)
        print(
            f"Error: dependencies_not_satisfied: {normalized_wp_id} depends on {blocked}; "
            "all dependencies must be approved or done before implementation can start"
        )
        raise typer.Exit(1)


def implement_resolve_feedback_and_gate(
    main_repo_root: Path,
    mission_slug: str,
    normalized_wp_id: str,
    wp: WorkPackage,
) -> tuple[Path, bool, str | None, Path | None, str | None]:
    """Resolve the review-feedback context and enforce the analysis-report gate.

    Returns ``(feature_dir, has_feedback, review_feedback_ref,
    review_feedback_file, review_feedback_source)``.
    """
    w = _wf()

    # IC-04/T017: review-feedback-context READ. WORK_PACKAGE_TASK is a
    # PRIMARY-partition kind (review-cycle artifacts + this WP's baseline
    # artifact both live under tasks/<wp_slug>/, reused later at the
    # fix-mode and baseline-commit sites) — routes through the kind-aware
    # seam instead of the kind-blind coord husk (NFR-001 / Directive-041).
    feature_dir = w._resolve_workflow_read_dir(
        repo_root=main_repo_root, mission_slug=mission_slug, kind=MissionArtifactKind.WORK_PACKAGE_TASK
    )
    has_feedback, review_feedback_ref, review_feedback_file, review_feedback_source = resolve_review_feedback_context(
        feature_dir=feature_dir,
        wp_id=normalized_wp_id,
        wp_frontmatter=getattr(wp, "frontmatter", "") or "",
    )

    if review_feedback_source == "canonical" and review_feedback_file is None:
        print(f"Error: {normalized_wp_id} review feedback artifact is missing or unreadable: {review_feedback_ref}")
        print("Re-run move-task with --review-feedback-file so the fix cycle can attach the canonical review artifact.")
        raise typer.Exit(1)

    # #1989 (read-side companion to WP01): read the report from the PRIMARY
    # checkout where record-analysis writes it (see _analysis_report_gate_dir).
    analysis_dir = w._analysis_report_gate_dir(main_repo_root, mission_slug)
    if _mission_declares_analysis(analysis_dir):
        w._require_current_analysis_report(analysis_dir, main_repo_root, mission_slug)

    return feature_dir, has_feedback, review_feedback_ref, review_feedback_file, review_feedback_source


def _mission_declares_analysis(feature_dir: Path) -> bool:
    """Whether implementation waits for a current analysis report.

    A Mission created from a recorded definition waits only when that definition
    declares an ``analyze`` step; every other Mission waits, as before.
    """
    from runtime.next.mission_definition import frozen_definition  # noqa: PLC0415

    definition = frozen_definition(feature_dir)
    return definition is None or definition.step("analyze") is not None


def implement_resolve_mission_type(repo_root: Path, mission_slug: str) -> tuple[str, str | None]:
    """Resolve the mission type + (for research missions) the deliverables path.

    FR-005 (#2186): the mission TYPE is a meta.json read and meta.json lives
    ONLY on PRIMARY — always resolved off its OWN PRIMARY-anchored dir, not
    the STATUS-leg ``feature_dir`` the surrounding flow otherwise threads. The
    kind-blind coord-aware resolvers would land on the STATUS-only husk for a
    coord-topology mission (no meta.json there). read-side-seam-primary-
    primitive-closure-01KYKMMT WP05/FR-004: routed through the kind-aware seam
    instead — PRIMARY_METADATA is a PRIMARY-partition kind, so it resolves
    PRIMARY for every topology without ever consulting that husk.
    """
    mission_type_dir = placement_seam(repo_root, mission_slug).read_dir(MissionArtifactKind.PRIMARY_METADATA)
    mission_type = get_mission_type(mission_type_dir)
    deliverables_path = None
    if mission_type == MISSION_TYPE_RESEARCH:
        deliverables_path = get_deliverables_path(mission_type_dir, mission_slug)
    return mission_type, deliverables_path


@dataclass(slots=True, kw_only=True)
class ImplementClaimResult:
    """Return value of :func:`implement_claim_transition`."""

    wp: WorkPackage
    current_lane: Lane
    fix_mode_active: bool
    wp_slug: str
    wp_agent_assignment: AgentAssignment


def _print_review_lane_hint(current_lane: Lane, wp_id: str) -> None:
    """Name the legitimate routes out of ``in_review`` after a refused claim (#5446).

    A refused ``for_review`` withdrawal needs no hint: its conflict message already names the routes.
    """
    if current_lane == Lane.IN_REVIEW:
        print(f"  {wp_id} is under review: wait for the reviewer's verdict, or as an operator re-run with {FORCE_NOTE_HINT}.")


def _implement_start_claim(
    *,
    main_repo_root: Path,
    feature_dir: Path,
    mission_slug: str,
    normalized_wp_id: str,
    agent: str | None,
    wp_agent_assignment: AgentAssignment,
    current_lane: Lane,
    status_execution_mode: str,
    workspace_path: Path,
    resolved_binding: ResolvedBinding | None,
    operator_force_note: str | None = None,
) -> str:
    """Emit the claim status event, guarded by the runtime operational-context
    precondition. Returns ``shell_pid``. Raises ``typer.Exit(1)`` on
    conflict/rejection.
    """
    import os

    from runtime.next.runtime_bridge import build_operational_context_for_claim
    from specify_cli.status import start_implementation_status

    shell_pid = str(os.getppid())  # Parent process ID (the shell running this command)
    actor = agent or "unknown"
    claim_identity = implementer_claim_identity(agent, wp_agent_assignment, resolved_binding)

    # FR-017 / NFR-004: build and validate the runtime OperationalContext
    # via the shared claim builder BEFORE emitting the claim status event
    # or allocating any worktree. The builder is read-only; running its
    # guard here means a missing-context precondition failure aborts
    # before start_implementation_status, leaving zero new status events
    # and zero new worktree paths.
    operational_context = build_operational_context_for_claim(
        repo_root=main_repo_root,
        feature_dir=feature_dir,
        mission_slug=mission_slug,
        wp_id=normalized_wp_id,
        actor=actor,
        active_model=(
            resolved_binding.model
            if resolved_binding is not None and resolved_binding.model is not None
            else wp_agent_assignment.model
        ),
        active_role=wp_agent_assignment.role or actor,
        current_activity="implement",
        active_profile=(
            resolved_binding.agent_profile
            if resolved_binding is not None
            else None
        ),
    )
    operational_context.require_active_role()

    try:
        start_implementation_status(
            feature_dir=feature_dir,
            mission_slug=mission_slug,
            wp_id=normalized_wp_id,
            actor=claim_identity.actor,
            workspace_context=f"{status_execution_mode}:{workspace_path}",
            execution_mode=status_execution_mode,
            repo_root=main_repo_root,
            # #5446: only this command may leave a review lane, and only as the
            # implementer of record or with an operator force + note.
            review_lane_exit=True,
            operator_force_note=operator_force_note,
            # WP07/T026 (FR-004/FR-014): the claim triple rides the
            # planned -> claimed transition's policy_metadata sidecar
            # instead of a separate WP-file write -- WP01's reducer folds
            # these exact keys into the reduced snapshot.
            policy_metadata=_status_facade.claim_policy_metadata(int(shell_pid), actor),
            annotation_delta=claim_identity.annotation_delta,
        )
    except WorkPackageClaimConflict as exc:
        print(f"Error: {exc}")
        _print_review_lane_hint(current_lane, normalized_wp_id)
        raise typer.Exit(1) from exc
    except WorkPackageStartRejected as exc:
        print(f"Error: {exc}")
        raise typer.Exit(1) from exc

    return shell_pid


def _implement_write_claim_and_commit(
    *,
    agent: str | None,
    main_repo_root: Path,
    feature_dir: Path,
    mission_slug: str,
    normalized_wp_id: str,
    target_branch: str,
    rollback_point: RollbackPoint,
    release_lock: Callable[[], None],
) -> None:
    """Auto-commit the claim's event-log/status artifacts (enables instant
    status sync). The WP file is not mutated for the claim (byte-stable, SC-004);
    reload is the caller's responsibility."""
    w = _wf()

    # ``agent`` is guaranteed truthy here (#2675 T054): the caller only
    # reaches this helper inside the ``if current_lane != Lane.IN_PROGRESS or
    # needs_agent_assignment or agent:`` branch, and only after the
    # `--agent required` guard (`if not agent and not (current_lane ==
    # Lane.IN_PROGRESS and not needs_agent_assignment): raise`) has passed.
    # The only way to satisfy both is ``agent`` truthy -- the falsy-agent
    # disjunct of that guard (``current_lane == IN_PROGRESS and not
    # needs_agent_assignment``) is exactly the case the outer ``if`` already
    # excludes. Narrow explicitly rather than widen ``set_scalar``'s
    # parameter type.
    assert agent, "agent must be non-empty; caller validates this before calling _implement_write_claim_and_commit"

    # WP04/T015 (FR-004/NFR-003/SC-004): the claim triple rides the
    # transition's policy_metadata sidecar (see _implement_start_claim) -- the
    # WP file is NOT mutated for the claim. The former frontmatter dual-write
    # mirror (agent/shell_pid/activity-log) was removed in the #2816 unconditional
    # cutover, so this function writes 0 runtime bytes to the WP file.

    # Auto-commit to target branch (enables instant status sync)
    # #5673: exactly the paths the claim wrote -- the status pair. This claim never stamps the WP prompt
    # (workspace allocation is ``implement``'s) and never rewrites ``tasks.md``, so neither joins the commit.
    # WP06 T027: route through BookkeepingTransaction when the
    # mission has a coordination branch, fall back to safe_commit
    # with surgical event-log truncate on failure otherwise.
    w._commit_workflow_change(
        repo_root=main_repo_root,
        mission_slug=mission_slug,
        target_branch=target_branch,
        paths=claim_status_pair_paths(w._collect_status_artifacts(feature_dir)),
        message=f"chore: Start {normalized_wp_id} implementation [{agent}]",
        operation=f"planned -> claimed for {normalized_wp_id}",
        wp_id=normalized_wp_id,
        rollback_point=rollback_point,
        auto_rebase_lane_after_commit=True,
        before_lane_sync=release_lock,
    )


def _implementer_actor(
    agent: str | None,
    wp_agent_assignment: AgentAssignment,
    resolved_binding: ResolvedBinding | None,
) -> dict[str, str | None]:
    """The implementer's structured actor for the claim and its annotations (#6400, FR-009).

    FR-005: the compact ``--agent`` value goes through the single self-asserting
    actor seam: only the parsed BARE tool reaches ``actor.tool``, an absent segment
    stays None (no synthetic default), and the dispatch binding wins over the
    self-asserted parse. Without ``--agent`` the recorded assignment's tool fills
    the slot.
    """
    from specify_cli.status import build_status_actor

    actor: dict[str, str | None] = build_status_actor(
        role=_IMPLEMENT_CLAIM_ROLE,
        agent=agent,
        fallback_tool=wp_agent_assignment.tool,
        binding=resolved_binding,
    )
    return actor


def _warn_profileless_claim(wp_id: str, actor: object) -> None:
    """Warn on stderr when the recorded implementer identity is the tool alone (#7712)."""
    from specify_cli.status import profileless_identity_warning

    try:
        warning = profileless_identity_warning(wp_id, actor)
    except Exception:
        # Advisory only, printed after the claim landed: never turns a recorded claim into a failure.
        logger.debug("could not classify the claim warning for %s", wp_id, exc_info=True)
        return
    if warning is not None:
        typer.echo(warning, err=True)


def implementer_claim_identity(
    agent: str | None,
    wp_agent_assignment: AgentAssignment,
    resolved_binding: ResolvedBinding | None,
) -> DispatchedClaimIdentity:
    """The structured actor and binding annotation every implement claim records (#6400, #7159).

    One builder for both claim emitters of ``agent action implement``: the
    structured claim in :func:`_implement_start_claim`, and the fresh code lane's
    claim that the top-level ``implement`` command emits inside
    ``implement_claim.dispatched_claim_identity``.
    """
    return DispatchedClaimIdentity(
        actor=_implementer_actor(agent, wp_agent_assignment, resolved_binding),
        annotation_delta=resolved_binding.to_delta(role=_IMPLEMENT_CLAIM_ROLE) if resolved_binding is not None else None,
    )


def _implement_emit_resume_refresh(
    *,
    feature_dir: Path,
    wp_id: str,
    mission_slug: str,
    actor: str | dict[str, str | None],  # ActorField (not on the status facade)
    repo_root: Path,
    resolved_binding: ResolvedBinding | None = None,
) -> None:
    """WP07/T029a (FR-004/US3): refresh ``shell_pid`` on resume/re-claim of an
    already ``in_progress`` WP via an off-axis ``InnerStateChanged``
    annotation.  When the resume came through a dispatch invocation, the
    resolved binding rides the same annotation so liveness and provenance
    cannot be durably split by a crash.

    Resume is NOT a ``planned -> claimed`` transition, so this never routes
    through ``policy_metadata`` (that sidecar is reserved for the real claim
    transition, T026/T027). Historically this path wrote nothing at all (a
    true no-op) -- it still writes nothing to the WP file here (no
    frontmatter mutation, no dual-write bridge needed: SC-001/SC-005
    byte-stability holds unconditionally across a resume). Persistence is
    authoritative: append failures propagate and abort the resume.
    """
    import os

    from specify_cli.core.process_liveness import capture_creation_time_baseline
    from specify_cli.status import emit_inner_state_changed
    from specify_cli.status import WPInnerStateDelta

    shell_pid = os.getppid()
    baseline = capture_creation_time_baseline(shell_pid)
    delta_values: dict[str, Any] = {
        "shell_pid": shell_pid,
        "shell_pid_created_at": baseline,
    }
    if resolved_binding is not None:
        delta_values.update(resolved_binding.to_delta(role=_IMPLEMENT_CLAIM_ROLE).to_dict())
    emit_inner_state_changed(
        feature_dir,
        wp_id,
        WPInnerStateDelta.from_dict(delta_values),
        actor=actor,
        mission_slug=mission_slug,
        repo_root=repo_root,
    )


#: The *actual* role that ran at each claim seam — the resolved-binding ``role``
#: is the role that executed, NOT the authored frontmatter recommendation (INV-6).
_IMPLEMENT_CLAIM_ROLE = str(ActorRole.IMPLEMENTER)
_REVIEW_CLAIM_ROLE = str(ActorRole.REVIEWER)


def implement_claim_transition(
    *,
    repo_root: Path,
    main_repo_root: Path,
    mission_slug: str,
    normalized_wp_id: str,
    wp: WorkPackage,
    wp_meta: WPMetadata,
    feature_dir: Path,
    agent: str | None,
    target_branch: str,
    workspace_path: Path,
    status_execution_mode: str,
    resolved_binding: ResolvedBinding | None = None,
    operator_force_note: str | None = None,
) -> ImplementClaimResult:
    """Claim a WP for ``agent action implement`` inside ONE Mission write-lock hold (#5819).

    The lane read, the rollback-point capture, the claim emit, the commit and any
    rollback all run under the lock keyed on the status write surface
    (``wf_feature_dir``; the coordination worktree's Mission directory on a coord
    Mission), so no other writer can append between the capture and the rollback.
    The wait is unbounded, like the review window.
    """
    wf_feature_dir = claim_status_dir(main_repo_root, mission_slug)
    with ExitStack() as hold:
        hold.enter_context(mission_write_lock(mission_write_lock_dir(main_repo_root, mission_slug), repo_root=main_repo_root, timeout=UNBOUNDED_LOCK_WAIT))
        return _implement_claim_transition_body(
            release_lock=hold.close,
            wf_feature_dir=wf_feature_dir,
            repo_root=repo_root,
            main_repo_root=main_repo_root,
            mission_slug=mission_slug,
            normalized_wp_id=normalized_wp_id,
            wp=wp,
            wp_meta=wp_meta,
            feature_dir=feature_dir,
            agent=agent,
            target_branch=target_branch,
            workspace_path=workspace_path,
            status_execution_mode=status_execution_mode,
            resolved_binding=resolved_binding,
            operator_force_note=operator_force_note,
        )


def _implement_claim_transition_body(
    *,
    release_lock: Callable[[], None],
    wf_feature_dir: Path,
    repo_root: Path,
    main_repo_root: Path,
    mission_slug: str,
    normalized_wp_id: str,
    wp: WorkPackage,
    wp_meta: WPMetadata,
    feature_dir: Path,
    agent: str | None,
    target_branch: str,
    workspace_path: Path,
    status_execution_mode: str,
    resolved_binding: ResolvedBinding | None = None,
    operator_force_note: str | None = None,
) -> ImplementClaimResult:
    """Move a WP to ``in_progress`` (claiming it) if not already there.

    ``status_execution_mode`` is passed in already resolved from the
    caller's ``workspace`` (FR-008/#1832 C-IC05 single resolution path) --
    this function does not re-derive it, so it does not need ``workspace``
    itself, only ``workspace_path`` (for the status-event context string).

    Mirrors the pre-extraction inline block byte-for-byte: computes
    ``current_lane``/``fix_mode_active``/``wp_slug`` unconditionally, then
    only runs the claim/commit/dossier-sync/reload sequence when the WP is
    not already ``in_progress`` with an assigned agent.
    """
    from specify_cli.status import get_wp_lane as wf_get_wp_lane
    from specify_cli.status import read_events as wf_read_events
    from specify_cli.status import reduce as wf_reduce

    w = _wf()

    # Move to in_progress lane if not already there, and ensure agent is recorded
    # Lane is event-log-only; read from canonical event log (no frontmatter fallback)
    wf_events = wf_read_events(wf_feature_dir)
    wf_snapshot = wf_reduce(wf_events) if wf_events else None
    wf_has_canonical = wf_snapshot is not None and normalized_wp_id in wf_snapshot.work_packages
    if not wf_has_canonical:
        raise RuntimeError(missing_canonical_status_message(normalized_wp_id, mission_slug, wf_feature_dir))
    current_lane = wf_get_wp_lane(wf_feature_dir, normalized_wp_id)

    # Resolve structured agent assignment from WP metadata (centralizes legacy coercion)
    wp_agent_assignment = wp_meta.resolved_agent()
    logger.debug("WP agent assignment: tool=%s model=%s", wp_agent_assignment.tool, wp_agent_assignment.model)
    needs_agent_assignment = wp_agent_assignment.tool == "unknown"
    wp_slug = wp.path.stem
    fix_mode_active = has_prior_rejection(feature_dir, wp_slug, normalized_wp_id)

    # Capture before every status mutation, including the bare-resume path, so
    # commit failure can restore both authoritative artifacts. The capture refuses
    # unless the caller holds the Mission write lock for ``wf_feature_dir``.
    rollback_point = capture_rollback_point(wf_feature_dir, repo_root=main_repo_root)

    if current_lane != Lane.IN_PROGRESS or needs_agent_assignment or agent:
        # Require --agent parameter to track who is working
        if not agent and not (current_lane == Lane.IN_PROGRESS and not needs_agent_assignment):
            print("Error: --agent parameter required when starting implementation.")
            print(f"  Usage: spec-kitty agent action implement {normalized_wp_id} --agent <your-name>")
            print("  Example: spec-kitty agent action implement WP01 --agent claude")
            print()
            print("If you're using a generated agent command file, --agent is already included.")
            print("This tracks WHO is working on the WP (prevents abandoned tasks).")
            raise typer.Exit(1)

        shell_pid = _implement_start_claim(
            main_repo_root=main_repo_root,
            feature_dir=wf_feature_dir,
            mission_slug=mission_slug,
            normalized_wp_id=normalized_wp_id,
            agent=agent,
            wp_agent_assignment=wp_agent_assignment,
            current_lane=current_lane,
            status_execution_mode=status_execution_mode,
            workspace_path=workspace_path,
            resolved_binding=resolved_binding,
            operator_force_note=operator_force_note,
        )

        if current_lane == Lane.IN_PROGRESS:
            _implement_emit_resume_refresh(
                feature_dir=wf_feature_dir,
                wp_id=normalized_wp_id,
                mission_slug=mission_slug,
                actor=_implementer_actor(agent, wp_agent_assignment, resolved_binding),
                resolved_binding=resolved_binding,
                repo_root=main_repo_root,
            )
        _implement_write_claim_and_commit(
            agent=agent,
            main_repo_root=main_repo_root,
            feature_dir=wf_feature_dir,
            mission_slug=mission_slug,
            normalized_wp_id=normalized_wp_id,
            target_branch=target_branch,
            rollback_point=rollback_point,
            release_lock=release_lock,
        )

        print(f"✓ Claimed {normalized_wp_id} (agent: {agent}, PID: {shell_pid}, target: {target_branch})")
        _warn_profileless_claim(normalized_wp_id, implementer_claim_identity(agent, wp_agent_assignment, resolved_binding).actor)

        # Reload to get updated content
        wp = _locate_wp(repo_root, mission_slug, normalized_wp_id)
    else:
        print(f"⚠️  {normalized_wp_id} is already in lane: {current_lane}. Action implement will not move it to in_progress.")
        _implement_emit_resume_refresh(
            feature_dir=wf_feature_dir,
            wp_id=normalized_wp_id,
            mission_slug=mission_slug,
            actor=_implementer_actor(agent, wp_agent_assignment, resolved_binding),
            repo_root=main_repo_root,
            resolved_binding=resolved_binding,
        )
        w._commit_workflow_change(
            repo_root=main_repo_root,
            mission_slug=mission_slug,
            target_branch=target_branch,
            paths=claim_status_pair_paths(w._collect_status_artifacts(wf_feature_dir)),
            message=f"chore: Refresh {normalized_wp_id} implementation liveness",
            operation=f"refresh implementation liveness for {normalized_wp_id}",
            wp_id=normalized_wp_id,
            rollback_point=rollback_point,
            auto_rebase_lane_after_commit=True,
            before_lane_sync=release_lock,
        )

    return ImplementClaimResult(
        wp=wp,
        current_lane=current_lane,
        fix_mode_active=fix_mode_active,
        wp_slug=wp_slug,
        wp_agent_assignment=wp_agent_assignment,
    )


def implement_try_render_fix_mode_prompt(
    *,
    fix_mode_active: bool,
    feature_dir: Path,
    wp_slug: str,
    review_feedback_ref: str | None,
    review_feedback_file: Path | None,
    workspace_path: Path,
    mission_slug: str,
    normalized_wp_id: str,
    repo_root: Path,
) -> Path | None:
    """Render the focused fix-mode prompt when the WP was rejected and has
    review-cycle artifacts. The fix-prompt completely replaces the full WP
    prompt (not appended). Returns the written prompt path, or ``None`` when
    fix-mode does not apply (caller should render the full prompt instead).

    ``feature_dir`` is retained for the stable public signature (this WP's
    only caller, ``workflow.py``, passes it by keyword) but is no longer
    read: WP05 (verdict-seam-write-unification-01KZ9Q35, T024) repointed the
    artifact-directory resolution onto ``repo_root``/``mission_slug`` via
    :func:`~specify_cli.review.cycle._review_cycle_wp_dir` (the T058 owner
    function) instead of a raw ``feature_dir``-anchored join.
    """
    del feature_dir  # WP05/T024: directory resolution now routes through repo_root + mission_slug
    if not fix_mode_active:
        return None

    try:
        from specify_cli.cli.console import console
        from specify_cli.review.artifacts import ReviewCycleArtifact
        from specify_cli.review.cycle import _review_cycle_wp_dir
        from specify_cli.review.fix_prompt import generate_fix_prompt

        # WP05 (verdict-seam-write-unification-01KZ9Q35, T024): routed through
        # the T058 owner function instead of a raw ``feature_dir / "tasks" /
        # wp_slug`` join -- one of the three sites WP04's review flagged as
        # unrouted (alongside
        # ``workflow_cores.py::has_prior_rejection`` and ``workflow.py::
        # review``). This function's own ``.from_file``/``.latest`` calls
        # below remain content/cycle-number loaders (squad #1 — KEPT, not
        # verdict readers), unaffected by this directory-resolution fix.
        sub_artifact_dir = _review_cycle_wp_dir(repo_root, mission_slug, wp_slug)
        # Declared up front (#2675 T054): ``.from_file(...)`` returns a
        # non-Optional ``ReviewCycleArtifact`` while ``.latest(...)`` returns
        # ``ReviewCycleArtifact | None`` -- without this explicit annotation
        # mypy infers ``latest_artifact``'s type from the first (non-Optional)
        # branch and flags the second assignment as an incompatible
        # redefinition.
        latest_artifact: ReviewCycleArtifact | None
        if review_feedback_ref and review_feedback_ref.startswith("review-cycle://") and review_feedback_file is not None:
            latest_artifact = ReviewCycleArtifact.from_file(review_feedback_file)
        else:
            latest_artifact = ReviewCycleArtifact.latest(sub_artifact_dir)
        if latest_artifact is None:
            return None

        console.print(
            f"[bold]Fix mode[/bold]: generating focused prompt from "
            f"review-cycle-{latest_artifact.cycle_number} "
            f"(Canonical feedback: {sub_artifact_dir / f'review-cycle-{latest_artifact.cycle_number}.md'})"
        )
        fix_prompt_text = generate_fix_prompt(
            artifact=latest_artifact,
            worktree_path=workspace_path,
            mission_slug=mission_slug,
            wp_id=normalized_wp_id,
        )
        fix_prompt_file = write_prompt_to_file("implement", mission_slug, normalized_wp_id, fix_prompt_text, repo_root=repo_root)
        print()
        print(f"📍 Workspace: cd {workspace_path}")
        print(f"🔧 Fix mode — Cycle {latest_artifact.cycle_number}: focused prompt from review artifact")
        print()
        print("▶▶▶ NEXT STEP: Read the full fix-mode prompt file now:")
        print(f"    cat {fix_prompt_file}")
        print()
        return fix_prompt_file
    except Exception as fix_mode_err:
        # FR-006/SC-003 (#5024): a fix-mode render failure must be
        # OPERATOR-VISIBLE on the surface the implementer actually reads (the
        # CLI console), never a silent logger-only fall-through. The full
        # prompt remains a legitimate fallback -- it must simply never be
        # substituted quietly. Escaped via ``rich.markup.escape`` because
        # ``fix_mode_err`` carries arbitrary exception text that may itself
        # contain bracketed substrings Rich would otherwise parse as markup.
        from rich.markup import escape

        from specify_cli.cli.console import console

        logger.warning("Fix-mode prompt generation failed, falling through to full prompt: %s", fix_mode_err)
        console.print(
            f"[bold red]⚠️  Fix-mode prompt generation failed for {escape(normalized_wp_id)}[/bold red]: "
            f"{escape(str(fix_mode_err))}\n"
            "[bold red]Falling back to the FULL prompt — it will NOT contain the review feedback "
            "summary above.[/bold red] Re-run with --review-feedback-file if the artifact is missing."
        )
        return None


def _baseline_artifact_needs_commit(repo_root: Path, artifact: Path) -> bool:
    """True if ``artifact`` has something to commit (untracked or modified) in ``repo_root``.

    A resume of an already-captured WP re-loads the cached, already-committed
    artifact; re-committing it would run ``git commit`` with nothing staged and
    raise "nothing to commit" — a misleading best-effort warning on every
    resume (#2895). Gating the commit on a non-empty ``git status --porcelain``
    for the artifact skips that no-op. Degrades to ``True`` (attempt the commit,
    preserving prior behaviour) if git is unusable here.
    """
    try:
        return bool(status_entries(repo_root, pathspecs=[str(artifact)], untracked=None))
    except GitCommandError:
        # Advisory: git absent/unusable (e.g. not a repo): don't suppress a
        # possibly-needed commit — preserve the prior "always attempt" behaviour.
        return True


def _baseline_commit_checkout(main_repo_root: Path, mission_slug: str, owned: OwnedCheckout | None) -> Path:
    """The checkout that holds a WP's baseline artifact, where it is probed and committed (#7551, FR-005).

    The baseline is a ``WORK_PACKAGE_TASK``-kind artifact, so the placement seam's ``write_dir``
    names the checkout containing it: the repository root checkout, the owned checkout, or -- for a
    default Mission settled before its landing -- the coordination worktree holding the topic branch.
    """
    location = placement_seam(main_repo_root, mission_slug, owned=owned).write_dir(MissionArtifactKind.WORK_PACKAGE_TASK)
    checkout: Path = location.surface_root
    return checkout


def _baseline_outside_checkout_warning(artifact: Path, checkout: Path) -> str | None:
    """A warning naming *artifact* and *checkout* when the artifact does not lie inside that checkout, else ``None``.

    Probing or committing a path outside the checkout finds nothing to commit and would drop the
    artifact silently (#7551); the caller reports this warning instead.
    """
    try:
        artifact.resolve().relative_to(checkout.resolve())
    except ValueError:
        return f"Baseline artifact {artifact} lies outside the checkout {checkout} that commits it; it was not committed."
    return None


def _baseline_checkout_unresolved_warning(artifact: Path, error: Exception) -> str:
    """The warning for a baseline whose holding checkout the placement seam could not name."""
    return f"Baseline artifact {artifact} was not committed: the checkout that holds it could not be resolved ({error})."


def _warn_baseline_not_committed(message: str, *, quiet: bool) -> None:
    """Report an uncommitted baseline on the module logger (every mode) and on the console unless *quiet*."""
    logger.warning("%s", message)
    if not quiet:
        from rich.markup import escape

        from specify_cli.cli.console import console

        console.print(f"[yellow]Warning: {escape(message)} A later move to for_review may block on it.[/yellow]")


def capture_and_commit_baseline(
    *,
    workspace_path: Path,
    target_branch: str,
    normalized_wp_id: str,
    mission_slug: str,
    feature_dir: Path,
    wp_slug: str,
    main_repo_root: Path,
    quiet: bool = False,
    owned: OwnedCheckout | None = None,
    test_timeout: int | None = None,
) -> None:
    """Capture (one-time, cached) baseline test results and best-effort commit
    the baseline artifact.

    #6062: this no longer runs on the ``agent action implement`` claim path —
    a claim must return promptly after materializing the lane worktree and
    moving the WP to ``doing``, never running the project's test suite
    synchronously. It is now invoked lazily (capture-if-missing) on the
    ``in_progress -> for_review`` edge, where the gate consumes the baseline
    and where blocking on a suite run is acceptable
    (``tasks_move_task_gates._mt_capture_baseline_if_missing``). The baseline
    is still captured on the base branch, so the ``for_review`` regression gate
    still diffs head against a base-branch baseline — now captured as of the
    ``for_review`` move rather than the claim.

    ``quiet`` (#6062) suppresses the human-readable baseline notices. The
    for_review caller passes ``quiet=st.json_output`` so a ``--json`` move-task
    envelope is never corrupted by a console line (the move-task path emits
    console only when ``not json_output``). Interactive callers (none today)
    keep the default ``False``. A quiet ``failed == -1`` capture is still
    logged as a warning, never silent.

    ``workspace_path`` is used ONLY to locate the repository root (walking up to
    the nearest ``.git``) from which the detached base-branch worktree is
    created; the suite never runs in it. The for_review caller passes
    ``st.main_repo_root``. ``owned`` selects command/config authority and the
    existing owned placement/commit seam without changing that Git identity.
    ``test_timeout`` is the transition's already-resolved review budget; when
    omitted it is resolved from the same ``authority_root``."""
    from specify_cli.core.commit_guard import GuardCapability

    w = _wf()
    try:
        from rich.markup import escape

        from specify_cli.cli.console import console
        from specify_cli.review.baseline import capture_baseline
        from specify_cli.review.scope_source import resolve_scope_source
        from specify_cli.review.test_timeout import resolve_review_test_timeout

        authority_root = owned.owned_root if owned is not None else main_repo_root

        # T015 (mission scopesource-gate-followup-01KY6S9P, FR-011/FR-014):
        # inject the shared factory so baseline capture activates
        # ``_capture_baseline_via_scope_source`` -- the SAME
        # test_command()/parse_results() authority the pre-review head run
        # uses. The factory resolves only ``DeclaredCommandScopeSource`` after
        # the workflow-derived source was retired. Resolved
        # against the validated owned root when selected; the primary is
        # a Git repository identity, not the owned command/config authority.
        baseline = capture_baseline(
            worktree_path=workspace_path,
            base_branch=target_branch,
            wp_id=normalized_wp_id,
            mission_slug=mission_slug,
            feature_dir=feature_dir,
            wp_slug=wp_slug,
            scope_source=resolve_scope_source(authority_root),
            timeout=test_timeout if test_timeout is not None else resolve_review_test_timeout(authority_root),
        )
        # Rich markup only renders through the CLI console seam; the builtin
        # print emitted the tags literally (#4163).
        if not quiet and baseline is not None and baseline.failed > 0:
            console.print(f"[dim]Baseline: {baseline.failed} pre-existing test failure(s) captured[/dim]")
        elif not quiet and baseline is not None and baseline.failed == -1:
            console.print("[yellow]Warning: baseline test capture failed — no baseline context available[/yellow]")
        if quiet and baseline is not None and baseline.failed == -1:
            logger.warning("Baseline test capture failed for %s — no baseline context available.", normalized_wp_id)

        # Commit the baseline artifact whenever capture actually wrote one
        # (any non-sentinel result, clean OR dirty) — NOT only when
        # ``failed > 0``. Landing fold (mission scopesource-gate-followup): the
        # unified ScopeSource capture path (T015) calls ``result.save(...)``
        # unconditionally, and the head-side gate LOADS this artifact to diff
        # against (``tasks_move_task.py`` ``_load_baseline``). So a clean
        # (``failed == 0``) baseline MUST be committed too — both to feed the
        # baseline↔head diff this mission unifies, and to keep the
        # ``for_review`` uncommitted-owned-file guard from blocking on an
        # otherwise-orphaned WP-owned artifact. The prior ``failed > 0`` gate
        # left every clean baseline uncommitted, which regressed
        # ``test_issue_2684`` once baseline capture began emitting one.
        # (The ``failed == -1`` sentinel is never persisted, so it never
        # reaches this commit.)
        baseline_artifact = feature_dir / "tasks" / wp_slug / "baseline-tests.json"
        if baseline is None or baseline.failed == -1 or not baseline_artifact.exists():
            return
        # #7551 (FR-005): probe and commit in the checkout that HOLDS the artifact. After a
        # default Mission settles, that is the coordination worktree, not the repository root
        # checkout (whose ``git status`` never sees a path under the ignored ``.worktrees/``).
        # ``authority_root`` stays the command/config authority above.
        from specify_cli.coordination.surface_resolver import StatusReadPathNotFound

        try:
            commit_checkout = _baseline_commit_checkout(main_repo_root, mission_slug, owned)
        except (ActionContextError, StatusReadPathNotFound) as checkout_exc:
            _warn_baseline_not_committed(_baseline_checkout_unresolved_warning(baseline_artifact, checkout_exc), quiet=quiet)
            return
        outside = _baseline_outside_checkout_warning(baseline_artifact, commit_checkout)
        if outside is not None:
            _warn_baseline_not_committed(outside, quiet=quiet)
            return
        if _baseline_artifact_needs_commit(commit_checkout, baseline_artifact):
            # Mechanical WP06 pre-step migration.
            try:
                # Baseline artifact (tasks/<wp>/baseline-tests.json) is a
                # WORK_PACKAGE_TASK-kind artifact — a PRIMARY-partition
                # kind (T017): it lands on the mission/lane
                # ``target_branch`` for EVERY topology, resolved via the
                # seam rather than constructed inline. STANDARD asserts
                # no protected-branch flow, so a protected target is
                # refused — the best-effort handler below logs the
                # refusal (FR-008).
                if owned is not None:
                    baseline_placement = placement_seam(
                        main_repo_root, mission_slug, owned=owned,
                    ).write_target(MissionArtifactKind.WORK_PACKAGE_TASK)
                else:
                    baseline_placement = w._resolve_workflow_placement(
                        repo_root=main_repo_root,
                        mission_slug=mission_slug,
                        kind=MissionArtifactKind.WORK_PACKAGE_TASK,
                    )
                w.safe_commit(
                    repo_root=main_repo_root,
                    worktree_root=commit_checkout,
                    target=baseline_placement,
                    message=f"chore: Capture baseline tests for {normalized_wp_id}",
                    paths=(baseline_artifact,),
                    capability=GuardCapability.STANDARD,
                    owned=owned,
                )
            except Exception as bl_commit_exc:  # noqa: BLE001 — best-effort
                # #2896: surface the real refusal reason visibly, not only to
                # the logger — otherwise a later `for_review` block on the
                # still-uncommitted artifact reads as a mysterious "uncommitted
                # owned file" with no trace of WHY the commit was refused (e.g.
                # a protected target / SafeCommitHeadMismatch).
                logger.warning("Baseline artifact commit failed: %s", bl_commit_exc)
                # The refusal text is arbitrary (git output such as
                # ``! [rejected] main -> main``): escape it so Rich neither
                # swallows bracketed words nor raises MarkupError on it.
                if not quiet:
                    console.print(
                        f"[yellow]Warning: baseline artifact was not committed "
                        f"({escape(str(bl_commit_exc))}); a later move to for_review may block on it.[/yellow]"
                    )
    except Exception as bl_err:
        logger.warning("Baseline capture error: %s", bl_err)


def _subtask_completion_recipe(normalized_wp_id: str, mission_slug: str, subtask_cmd: str) -> str:
    """Render the convert-all-subtasks-first recipe for the printed runbooks.

    The roster reaches these sites pre-joined (``workflow.py`` joins the WP's
    authored ``subtasks:`` list, or substitutes the ``<subtask-ids>`` placeholder
    when it declares none), so it is re-split here rather than threading a second
    parameter through three call sites. The work package id is always passed:
    subtask ids are mission-scoped, so an unscoped recipe is refused by
    ``mark-status`` on any mission whose WPs reuse ``T001..`` (#7108).
    """
    return mark_status_recipe(subtask_cmd.split(), wp_id=normalized_wp_id, mission_slug=mission_slug)


def _lane_test_invocation_prompt_lines(workspace: ResolvedWorkspace, workspace_path: Path, mission_slug: str, config_root: Path) -> list[str]:
    """The lane test invocation block of the implement and review prompts (#7547 FR-005).

    Re-derived and re-probed from the resolved workspace at render time, never
    read from a stored copy; empty for planning-artifact work. Fail-open like
    the topology block: an error renders as an unverified probe, never aborts
    the prompt.
    """
    try:
        invocation = workspace_lane_test_invocation(
            workspace_path,
            config_root=config_root,
            mission_slug=mission_slug,
            lane_id=workspace.lane_id,
            resolution_kind=workspace.resolution_kind,
            execution_mode=workspace.execution_mode,
        )
    except Exception as exc:  # fail-open: the prompt must render whatever the probe hit
        return [*render_lane_test_invocation_failure_lines(exc), ""]
    if invocation is None:
        return []
    return [*render_lane_test_invocation_lines(invocation), ""]


def build_implement_prompt_lines(
    *,
    normalized_wp_id: str,
    wp: WorkPackage,
    workspace: ResolvedWorkspace,
    workspace_path: Path,
    wp_agent_assignment: AgentAssignment,
    repo_root: Path,
    mission_slug: str,
    target_branch: str,
    subtask_cmd: str,
    has_feedback: bool,
    review_feedback_ref: str | None,
    review_feedback_file: Path | None,
    mission_type: str,
    deliverables_path: str | None,
    owned: OwnedCheckout | None = None,
) -> list[str]:
    """Assemble the full ``IMPLEMENT: <wp>`` prompt body."""
    lines: list[str] = []
    lines.append("=" * 80)
    lines.append(f"IMPLEMENT: {normalized_wp_id}")
    lines.append("=" * 80)
    lines.append("")
    lines.append(f"Source: {wp.path}")
    lines.append("")
    lines.append(f"Workspace: {workspace_path}")
    lines.append(workspace_contract_description(workspace, normalized_wp_id))
    lines.append("")
    # WP03 (#833): surface the resolved agent 4-tuple so model / profile_id /
    # role flow into the rendered prompt instead of being silently discarded.
    lines.extend(render_resolved_agent_identity(wp_agent_assignment))
    lines.append("")
    lines.append(render_charter_context_text(repo_root, "implement", mission_type=mission_type))
    lines.append("")

    # CRITICAL: WP isolation rules
    lines.extend(render_isolation_banner(normalized_wp_id, "implement"))
    lines.append("")

    # Inject worktree topology context for stacked branches
    try:
        from specify_cli.core.worktree_topology import materialize_worktree_topology, render_topology_json

        # owned is None until owned-mode implement/review is unblocked (#6321 forward-readiness)
        topology = materialize_worktree_topology(repo_root, mission_slug, owned=owned)
        if topology.has_stacking:
            lines.extend(render_topology_json(topology, current_wp_id=normalized_wp_id))
            lines.append("")
    except Exception as exc:
        lines.append(f"[Topology unavailable: {exc}]")
        lines.append("")

    # Next steps
    lines.append("=" * 80)
    lines.append("WHEN YOU'RE DONE:")
    lines.append("=" * 80)
    lines.append("✓ Implementation complete and tested:")
    lines.append("  1. **Commit your implementation files:**")
    lines.append("     git status  # Check what you changed")
    _implement_recipe = safe_commit_recipe(["<your-implementation-files>"], f"feat({normalized_wp_id}): <brief description>", workspace.branch_name)
    lines.append(f"     {_implement_recipe}  # NOT WP status files")
    lines.append("     git log -1 --oneline  # Verify commit succeeded")
    lines.append("  2. Mark all subtasks as done:")
    lines.append(f"     {_subtask_completion_recipe(normalized_wp_id, mission_slug, subtask_cmd)}")
    lines.append("  3. Move WP to review:")
    lines.append(f'     spec-kitty agent tasks move-task {normalized_wp_id} --to for_review --mission {mission_slug} --note "Ready for review"')
    lines.append("")
    lines.append("✗ Blocked or cannot complete:")
    lines.append(f'  spec-kitty agent tasks add-history {normalized_wp_id} --mission {mission_slug} --note "Blocked: <reason>"')
    lines.append("=" * 80)
    lines.append("")
    lines.append("📍 WORKING DIRECTORY:")
    lines.append(f"   cd {workspace_path}")
    if workspace.resolution_kind == MISSION_BRANCH_CHECKOUT_KIND:
        lines.append(f"   # Planning-artifact work for this WP is committed on {workspace.planning_branch_label}, in this checkout")
        lines.append("   # `spec-kitty consolidate` lands it on the target branch")
    elif workspace.lane_id:
        lines.append("   # All implementation work happens in this workspace")
        lines.append(f"   # When done, return to repo root: cd {repo_root}")
    else:
        lines.append("   # Planning-artifact work for this WP happens in the repository root")
    lines.append("")
    lines.extend(_lane_test_invocation_prompt_lines(workspace, workspace_path, mission_slug, repo_root))
    lines.extend(shared_artifact_guidance(workspace, repo_root, mission_slug))
    lines.append("")
    lines.append("📋 STATUS TRACKING:")
    lines.append(f"   Read status with: spec-kitty agent tasks status --mission {mission_slug}")
    lines.append("   Status changes are committed for you, to the Mission's coordination branch when it has one")
    lines.append("   ⚠️  You will see commits from other agents - IGNORE THEM")
    lines.append("=" * 80)
    lines.append("")

    if has_feedback:
        lines.append("⚠️  This work package has review feedback.")
        if review_feedback_ref:
            lines.append(f"   Canonical feedback reference: {review_feedback_ref}")
            if review_feedback_ref.startswith("feedback://"):
                lines.append("   WARNING: legacy feedback:// reference detected; readable but deprecated.")
            if review_feedback_file is not None:
                lines.append(f'   Read it first: cat "{review_feedback_file}"')
            else:
                lines.append("   WARNING: review feedback reference is set, but the artifact is missing/unreadable.")
                lines.append("   Ask reviewer to re-run move-task with --review-feedback-file.")
        else:
            lines.append("   WARNING: review_status=has_feedback but no review_feedback reference is set.")
            lines.append("   Ask reviewer to re-run move-task with --review-feedback-file.")
        lines.append("")

    # Research mission: Show deliverables path prominently
    if mission_type == MISSION_TYPE_RESEARCH and deliverables_path:
        lines.append("╔" + "=" * 78 + "╗")
        lines.append("║  🔬 RESEARCH MISSION - TWO ARTIFACT TYPES                                 ║")
        lines.append("╠" + "=" * 78 + "╣")
        lines.append("║                                                                          ║")
        lines.append("║  📁 RESEARCH DELIVERABLES (your output):                                 ║")
        deliv_line = f"║     {deliverables_path:<69} ║"
        lines.append(deliv_line)
        lines.append("║     ↳ Create findings, reports, data here                                ║")
        lines.append("║     ↳ Commit to worktree branch                                          ║")
        lines.append(f"║     ↳ Will merge to {target_branch:<62} ║")
        lines.append("║                                                                          ║")
        lines.append("║  📋 PLANNING ARTIFACTS (kitty-specs/):                                   ║")
        lines.append("║     ↳ evidence-log.csv, source-register.csv                              ║")
        lines.append("║     ↳ Edit in planning repo (rare during implementation)                 ║")
        lines.append("║                                                                          ║")
        lines.append("║  ⚠️  DO NOT put research deliverables in kitty-specs/!                   ║")
        lines.append("╚" + "=" * 78 + "╝")
        lines.append("")

    # WP content marker and content
    lines.extend(render_wp_prompt_wrapper(wp.path.read_text(encoding="utf-8")))

    # Completion instructions at end
    lines.append("=" * 80)
    lines.append("🎯 IMPLEMENTATION COMPLETE? RUN THESE COMMANDS:")
    lines.append("=" * 80)
    lines.append("")
    lines.append("✅ Implementation complete and tested:")
    lines.append("   1. **Commit your implementation files:**")
    lines.append("      git status  # Check what you changed")
    _completion_recipe = safe_commit_recipe(["<your-implementation-files>"], f"feat({normalized_wp_id}): <brief description>", workspace.branch_name)
    lines.append(f"      {_completion_recipe}  # NOT WP status files")
    lines.append("      git log -1 --oneline  # Verify commit succeeded")
    lines.append("      (Use fix: for bugs, chore: for maintenance, docs: for documentation)")
    lines.append("   2. Mark all subtasks as done:")
    lines.append(f"      {_subtask_completion_recipe(normalized_wp_id, mission_slug, subtask_cmd)}")
    lines.append("   3. Move WP to review (will check for uncommitted changes):")
    lines.append(f'      spec-kitty agent tasks move-task {normalized_wp_id} --to for_review --mission {mission_slug} --note "Ready for review: <summary>"')
    lines.append("")
    lines.append("⚠️  Blocked or cannot complete:")
    lines.append(f'   spec-kitty agent tasks add-history {normalized_wp_id} --mission {mission_slug} --note "Blocked: <reason>"')
    lines.append("")
    lines.append("⚠️  NOTE: The move-task command will FAIL if you have uncommitted changes!")
    lines.append("     Commit all implementation files BEFORE moving to for_review.")
    lines.append("     Dependent work packages need your committed changes.")
    lines.append("=" * 80)
    return lines


def implement_finalize_and_print(
    *,
    prompt_lines: list[str],
    mission_slug: str,
    normalized_wp_id: str,
    repo_root: Path,
    workspace: ResolvedWorkspace,
    workspace_path: Path,
    has_feedback: bool,
    review_feedback_ref: str | None,
    mission_type: str,
    deliverables_path: str | None,
    subtask_cmd: str,
) -> None:
    """Write the full prompt to its scoped tmp file and print the concise
    stdout summary directing the agent to read it."""
    full_content = "\n".join(prompt_lines)
    prompt_file = write_prompt_to_file("implement", mission_slug, normalized_wp_id, full_content, repo_root=repo_root)

    print()
    print(f"📍 Workspace: cd {workspace_path}")
    if workspace.lane_id:
        shared = ", ".join(workspace.lane_wp_ids or [normalized_wp_id])
        print(f"   Lane workspace: {workspace.lane_id} (shared by {shared})")
    else:
        print("   Repository-root planning workspace")
    if workspace.resolution_kind == MISSION_BRANCH_CHECKOUT_KIND:
        print(f"   Commit this WP's planning-artifact work on {workspace.planning_branch_label}, in this checkout")
    if has_feedback:
        if review_feedback_ref:
            print(f"⚠️  Has review feedback - read reference: {review_feedback_ref}")
            if review_feedback_ref.startswith("feedback://"):
                print("   Warning: legacy feedback:// reference detected; readable but deprecated.")
        else:
            print("⚠️  Has review feedback - but no review_feedback reference is set")
    if mission_type == MISSION_TYPE_RESEARCH and deliverables_path:
        print(f"🔬 Research deliverables: {deliverables_path}")
        print("   (NOT in kitty-specs/ - those are planning artifacts)")
    print()
    print("▶▶▶ NEXT STEP: Read the full prompt file now:")
    print(f"    cat {prompt_file}")
    print()
    print("After implementation, run:")
    print(f"  1. {implementation_commit_step(normalized_wp_id, workspace.branch_name)}")
    print(f"  2. {_subtask_completion_recipe(normalized_wp_id, mission_slug, subtask_cmd)}")
    print(f'  3. spec-kitty agent tasks move-task {normalized_wp_id} --to for_review --mission {mission_slug} --note "Ready for review"')
    print("     (Pre-flight check will verify no uncommitted changes)")


# ---------------------------------------------------------------------------
# ``review()`` phase extractions (T010)
# ---------------------------------------------------------------------------


@dataclass(slots=True, kw_only=True)
class ReviewLaneContext:
    """Return value of :func:`review_resolve_wp_and_lane_gate`."""

    wp: WorkPackage
    feature_dir: Path
    current_lane: Lane
    review_workspace: ResolvedWorkspace
    status_execution_mode: str
    is_review_claimed: bool


def _refuse_review_of_unmigrated_single_branch(main_repo_root: Path, mission_slug: str) -> None:
    """Fail loud (``SINGLE_BRANCH_CODE_LANES_UNMIGRATED``) for an unmigrated single_branch mission (#5100 T020b).

    Review, unlike ``implement`` (contracts/single-branch-execution.md), does
    NOT get this refusal for free from manifest-shape routing alone: an
    unmigrated single_branch mission's WPs still sit on CODE lanes in
    ``lanes.json``, so they would otherwise resolve to an ordinary
    ``.worktrees/`` lane workspace and review would silently create one --
    contradicting the mission's stored ``single_branch`` topology instead of
    surfacing the drift. This is the writer chokepoint that catches it before
    :func:`_prepare_review_workspace` would ever run ``git worktree add``.
    """
    from mission_runtime import (
        TopologyManifestMismatch,
        assert_topology_matches_manifest,
        is_single_branch,
        resolve_topology,
    )
    from specify_cli.lanes.compute import has_code_lanes
    from specify_cli.lanes.persistence import read_lanes_json

    topology = resolve_topology(main_repo_root, mission_slug)
    if not is_single_branch(topology):
        return
    lanes_dir = placement_seam(main_repo_root, mission_slug).read_dir(MissionArtifactKind.LANE_STATE)
    lanes_manifest = read_lanes_json(lanes_dir)
    if lanes_manifest is None:
        return
    try:
        assert_topology_matches_manifest(topology, has_code_lanes=has_code_lanes(lanes_manifest), mission_slug=mission_slug)
    except TopologyManifestMismatch as exc:
        print(f"Error: {exc}")
        raise typer.Exit(1) from exc


def review_resolve_wp_and_lane_gate(
    repo_root: Path, main_repo_root: Path, mission_slug: str, normalized_wp_id: str
) -> ReviewLaneContext:
    """Load the WP and enforce the "must be for_review (or review-claimed)" gate."""
    from specify_cli.cli.commands.agent.workflow_cores import event_is_review_claim
    from specify_cli.status import get_wp_lane as rv_get_wp_lane
    from specify_cli.status import read_events as rv_read_events
    from specify_cli.status import reduce as rv_reduce

    w = _wf()

    try:
        wp = _locate_wp(repo_root, mission_slug, normalized_wp_id)
    except RuntimeError as e:
        if is_missing_canonical_status_error(e):
            raise RuntimeError(missing_canonical_status_message(normalized_wp_id, mission_slug)) from e
        raise

    # Move to in_progress lane if not already there.
    # Explicit WP review requests must target for_review (or already review-claimed in_progress).
    # Lane is event-log-only; read from canonical event log (no frontmatter fallback)
    feature_dir = w._canonical_status_feature_dir(main_repo_root, mission_slug)
    rv_events = rv_read_events(feature_dir)
    rv_snapshot = rv_reduce(rv_events) if rv_events else None
    rv_has_canonical = rv_snapshot is not None and normalized_wp_id in rv_snapshot.work_packages
    if not rv_has_canonical:
        raise RuntimeError(missing_canonical_status_message(normalized_wp_id, mission_slug, feature_dir))
    current_lane = rv_get_wp_lane(feature_dir, normalized_wp_id)
    # Seam-B (WP03, #3128 / FR-005): the review WP-execution write chokepoint,
    # reached before the review-claim transition. Refuse a review invoked from a
    # checkout the mission does not own (canonically another mission's lane
    # worktree). write_intent gates the checkout-identity refusal; the pure read
    # vehicles leave it False so reads are never falsely refused.
    review_workspace = _wf().resolve_workspace_for_wp(
        main_repo_root, mission_slug, normalized_wp_id, write_intent=True
    )
    status_execution_mode = review_workspace.status_execution_mode
    _refuse_review_of_unmigrated_single_branch(main_repo_root, mission_slug)
    latest_event = None
    for event in reversed(rv_events):
        if getattr(event, "wp_id", None) == normalized_wp_id:
            latest_event = event
            break
    is_review_claimed = bool(latest_event is not None and event_is_review_claim(latest_event))
    if current_lane == Lane.IN_PROGRESS and not is_review_claimed:
        print(f"Error: {normalized_wp_id} is still being implemented, not claimed for review.")
        print("Only work packages in 'for_review' (or already review-claimed in_review) can start workflow review.")
        print(f"Move it first: spec-kitty agent tasks move-task {normalized_wp_id} --to for_review --mission {mission_slug}")
        raise typer.Exit(1)
    if current_lane not in {Lane.FOR_REVIEW, Lane.IN_REVIEW} and not is_review_claimed:
        print(f"Error: {normalized_wp_id} is in lane '{current_lane}', not 'for_review'.")
        print("Only work packages in 'for_review' (or already claimed for review) can start workflow review.")
        print(f"Move it first: spec-kitty agent tasks move-task {normalized_wp_id} --to for_review --mission {mission_slug}")
        raise typer.Exit(1)

    return ReviewLaneContext(
        wp=wp,
        feature_dir=feature_dir,
        current_lane=current_lane,
        review_workspace=review_workspace,
        status_execution_mode=status_execution_mode,
        is_review_claimed=is_review_claimed,
    )


def review_enforce_bulk_edit_gate(
    *,
    feature_dir: Path,
    main_repo_root: Path,
    mission_slug: str,
    wp_id: str,
) -> None:
    """Bulk edit occurrence classification + per-file diff compliance gate (FR-006/7/8).

    The diff is *wp_id*'s review range (#7726), so no target branch or workspace branch is read.
    """
    from specify_cli.bulk_edit.gate import (
        check_review_diff_compliance,
        ensure_occurrence_classification_ready,
        render_diff_check_failure,
        render_gate_failure,
    )
    from specify_cli.cli.console import console as rich_console

    gate_result = ensure_occurrence_classification_ready(feature_dir)
    if not gate_result.passed:
        render_gate_failure(gate_result, rich_console)
        raise typer.Exit(1)

    if gate_result.change_mode == "bulk_edit":
        _wf()._enforce_bulk_edit_diff_compliance(
            feature_dir=feature_dir,
            main_repo_root=main_repo_root,
            mission_slug=mission_slug,
            wp_id=wp_id,
            check_review_diff_compliance=check_review_diff_compliance,
            render_diff_check_failure=render_diff_check_failure,
            rich_console=rich_console,
        )


def review_claim_transition(
    *,
    wp: WorkPackage,
    feature_dir: Path,
    current_lane: Lane,
    agent: str | None,
    main_repo_root: Path,
    mission_slug: str,
    normalized_wp_id: str,
    target_branch: str,
    status_execution_mode: str,
    repo_root: Path,
    resolved_binding: ResolvedBinding | None = None,
) -> WorkPackage:
    """Claim a WP for review (``for_review`` -> ``in_review``) if applicable."""
    from specify_cli.status import start_review_status
    from specify_cli.status import emit_inner_state_changed
    from specify_cli.status import WPInnerStateDelta
    from specify_cli.status import build_status_actor

    w = _wf()

    if current_lane != Lane.FOR_REVIEW and not (current_lane == Lane.IN_REVIEW and agent):
        print(f"⚠️  {normalized_wp_id} is already in lane: {current_lane}. Workflow review will not move it to in_review.")
        return wp

    # Require --agent parameter to track who is reviewing
    if not agent:
        print("Error: --agent parameter required when starting review.")
        print(f"  Usage: spec-kitty agent action review {normalized_wp_id} --agent <your-name>")
        print("  Example: spec-kitty agent action review WP01 --agent claude")
        print()
        print("If you're using a generated agent command file, --agent is already included.")
        print("This tracks WHO is reviewing the WP (prevents abandoned reviews).")
        raise typer.Exit(1)

    import os

    shell_pid = str(os.getppid())  # Parent process ID (the shell running this command)
    claim_policy_metadata = _status_facade.claim_policy_metadata(int(shell_pid), agent)
    claim_delta_values: dict[str, Any] = {
        "shell_pid": int(shell_pid),
        "shell_pid_created_at": claim_policy_metadata.get("shell_pid_created_at"),
        "agent": agent,
    }
    if resolved_binding is not None:
        claim_delta_values.update(resolved_binding.to_delta(role=_REVIEW_CLAIM_ROLE).to_dict())
    claim_delta = WPInnerStateDelta.from_dict(claim_delta_values)
    # FR-005: route the compact ``--agent`` value through the single self-
    # asserting actor seam — only the parsed BARE tool reaches actor.tool, an
    # absent segment stays None, and the dispatch binding wins over the self-
    # asserted parse (``agent`` is guaranteed truthy here — the ``--agent``
    # required guard above already raised otherwise, so ``fallback_tool`` is
    # unreachable).
    transition_actor = build_status_actor(
        role=_REVIEW_CLAIM_ROLE,
        agent=agent,
        fallback_tool=None,
        binding=resolved_binding,
    )

    # ``feature_dir`` is the status write surface (``_canonical_status_feature_dir``): the
    # coordination worktree's Mission directory on a coord Mission (A15).
    with ExitStack() as hold:
        hold.enter_context(mission_write_lock(feature_dir, repo_root=main_repo_root, timeout=UNBOUNDED_LOCK_WAIT))
        # Capture inside the hold so a failed commit rolls back only this claim's rows.
        rollback_point_rev = capture_rollback_point(feature_dir, repo_root=main_repo_root)
        try:
            start_review_status(
                feature_dir=feature_dir,
                mission_slug=mission_slug,
                wp_id=normalized_wp_id,
                actor=transition_actor,
                review_ref="action-review-claim",
                workspace_context=f"action-review:{main_repo_root}",
                execution_mode=status_execution_mode,
                repo_root=main_repo_root,
                # WP07/T027 (FR-004/FR-014): mirror T026 -- carry the claim
                # triple on the for_review -> in_review transition's
                # policy_metadata sidecar too (provenance on the event even
                # though WP01's reducer only special-cases the
                # planned -> claimed fold; see the emit_inner_state_changed
                # annotation below for the snapshot-slot write this
                # transition alone does not perform).
                policy_metadata=claim_policy_metadata,
                annotation_delta=claim_delta,
            )
        except WorkPackageClaimConflict as exc:
            print(f"Error: {exc}")
            raise typer.Exit(1) from exc
        except WorkPackageStartRejected as exc:
            print(f"Error: {exc}")
            raise typer.Exit(1) from exc

        if current_lane == Lane.IN_REVIEW:
            emit_inner_state_changed(
                feature_dir,
                normalized_wp_id,
                claim_delta,
                actor=transition_actor,
                mission_slug=mission_slug,
                repo_root=main_repo_root,
            )

        # WP04/T015 (FR-004/NFR-003/SC-004): the review claim's shell_pid/agent
        # reach the reduced snapshot via the transaction-carried annotation (or
        # the single no-op re-claim annotation above).
        # The former frontmatter dual-write mirror was removed in the #2816
        # unconditional cutover, so this claim writes 0 runtime bytes to the WP
        # file (byte-stable across the claim).

        # #7637 (as the implement claim, #5673): commit exactly the paths the claim wrote, the
        # status pair. The claim writes no WP-file byte (#2816), and passing the unchanged
        # PRIMARY-partition WP file sent a second commit to the Mission's target branch, which a
        # protected target refuses before any content check.
        # WP06 T027: route through BookkeepingTransaction (modern
        # path) or surgical-truncate fallback (legacy path).
        w._commit_workflow_change(
            repo_root=main_repo_root,
            mission_slug=mission_slug,
            target_branch=target_branch,
            paths=claim_status_pair_paths(w._collect_status_artifacts(feature_dir)),
            message=f"chore: Start {normalized_wp_id} review [{agent}]",
            operation=f"for_review -> in_review for {normalized_wp_id}",
            wp_id=normalized_wp_id,
            rollback_point=rollback_point_rev,
            auto_rebase_lane_after_commit=True,
            before_lane_sync=hold.close,
        )

    print(f"✓ Claimed {normalized_wp_id} for review (agent: {agent}, PID: {shell_pid}, target: {target_branch})")

    # Reload to get updated content
    return _locate_wp(repo_root, mission_slug, normalized_wp_id)


def review_compute_dependents_warning(repo_root: Path, mission_slug: str, normalized_wp_id: str) -> list[str]:
    """Warn when other planned/in-flight WPs depend on the one under review."""
    from specify_cli.core.dependency_graph import build_dependency_graph, get_dependents

    dependents_warning: list[str] = []
    # WP04 / T018 / FR-002: build_dependency_graph reads tasks/ (PRIMARY-partition)
    # → route through the planning seam.  Status-event reads stay on the coord-aware
    # resolver (C-001) so dependents' lane comes from the authoritative event log.
    review_planning_dir = placement_seam(repo_root, mission_slug).read_dir(
        MissionArtifactKind.WORK_PACKAGE_TASK
    )
    graph = build_dependency_graph(review_planning_dir)
    dependents = get_dependents(normalized_wp_id, graph)
    if not dependents:
        return dependents_warning

    # Load lanes from event log (lane is event-log-only), through the one status
    # read door (ADR 2026-11-06-2, #7408).
    #
    # The status resolution lives INSIDE the best-effort guard on purpose. Under
    # the DELETED coord-branch shape the door fails loud with
    # ``CoordinationBranchDeleted`` (a ``StatusReadPathNotFound`` subclass, hence
    # an ``Exception`` subclass that the handler below catches), and an unreadable
    # ref raises ``StatusSurfaceRefUnreadable``. This helper only computes an
    # advisory warning, so an unreadable status surface must degrade to "no
    # dependents' lanes known" — it must never abort ``agent workflow review``.
    try:
        from specify_cli.status import read_status_events, resolve_status_read
        from specify_cli.status import reduce as rw_reduce

        rw_events = read_status_events(resolve_status_read(repo_root, mission_slug))
        rw_snapshot = rw_reduce(rw_events) if rw_events else None
        rw_lanes: dict[str, Lane] = {}
        if rw_snapshot:
            for rw_wp_id, rw_state in rw_snapshot.work_packages.items():
                rw_lanes[rw_wp_id] = Lane(rw_state.get("lane", Lane.PLANNED))
    except Exception:
        rw_lanes = {}

    incomplete: list[str] = [
        dependent_id for dependent_id in dependents if rw_lanes.get(dependent_id, Lane.PLANNED) in {Lane.PLANNED, Lane.IN_PROGRESS, Lane.FOR_REVIEW}
    ]
    if incomplete:
        dependents_list = ", ".join(sorted(incomplete))
        dependents_warning.append(f"⚠️  Dependency Alert: {dependents_list} depend on {normalized_wp_id} (not yet done)")
        dependents_warning.append("   If you request changes, notify those agents to rebase.")
    return dependents_warning


_REVIEW_CONTEXT_HEADING = "─── GIT REVIEW CONTEXT " + "─" * 57
_REVIEW_CONTEXT_RULE = "─" * 80
_DEFAULT_MISSION_TYPE = "software-dev"
_NO_REVIEW_RANGE_DIFF_COMMAND = "unavailable: no review range was resolved for this review"


def _review_range_of(review_ctx: dict[str, object]) -> WpReviewRange | None:
    """The WP review range ``_resolve_review_context`` resolved once for this review, if any."""
    found = review_ctx.get("review_range")
    return found if isinstance(found, WpReviewRange) else None


def _topology_review_diff_command(review_ctx: dict[str, object]) -> str:
    """The review prompt's topology ``diff_command``: the review range's own ``git diff`` line (operator ruling Q13, #7590).

    One source, the range resolved once for this review; an unavailable range names its gap and
    points at the REVIEW RANGE notice, and a review with no resolved range says so. Never a
    ``<base>..HEAD`` diff.
    """
    review_range = _review_range_of(review_ctx)
    return review_diff_command(review_range) if review_range is not None else _NO_REVIEW_RANGE_DIFF_COMMAND


def review_cited_requirements(
    *, repo_root: Path, mission_slug: str, wp: WorkPackage, mission_type: str | None, owned: OwnedCheckout | None
) -> tuple[CitedRequirement, ...]:
    """The work package's cited requirements with their texts from the Mission's spec (unreadable spec: none declared).

    Read exactly as ``spec-kitty next`` reads them (``review.context_inputs``), the owned checkout included.
    """
    wp_meta, _ = read_wp_frontmatter(wp.path)
    cited: tuple[CitedRequirement, ...] = cited_requirements(
        repo_root, mission_slug, list(wp_meta.requirement_refs or []), mission_type=mission_type or _DEFAULT_MISSION_TYPE, owned=owned
    )
    return cited


def _review_context_line(
    *, workspace_path: Path, review_ctx: dict[str, object], cited: tuple[CitedRequirement, ...], branch: str | None
) -> list[str]:
    """The "GIT REVIEW CONTEXT" frame around the shared review-context block (render site 2, FR-012).

    The block is :func:`render_review_context` of the range resolved once for this review, the
    same text ``spec-kitty next`` prints (SC-003); an unavailable range renders as its notice and
    the review proceeds (FR-013).
    """
    review_range = _review_range_of(review_ctx)
    if review_range is None:
        return []
    return [
        _REVIEW_CONTEXT_HEADING,
        f"cd {workspace_path}",
        "",
        *render_review_context(review_range, cited, branch=branch),
        "",
        _REVIEW_CONTEXT_RULE,
        "",
    ]


def _review_range_summary_lines(review_ctx: dict[str, object]) -> list[str]:
    """Render site 3: the block's header line and its ``git log`` command, from the renderer's own structured helpers.

    An unavailable range prints ``Review range unavailable — <reason>``.
    """
    review_range = _review_range_of(review_ctx)
    if review_range is None:
        return []
    log_command = review_log_command(review_range)
    if log_command is None:
        return [f"Review range unavailable — {describe_gap(review_range.gap)}"]
    return ["🔀 Review range (run in the workspace):", review_header_line(review_range), f"  {log_command}"]


def _review_baseline_context_lines(*, main_repo_root: Path, mission_slug: str, wp_slug: str) -> list[str]:
    """Render the "BASELINE TEST CONTEXT" block, if a cached baseline exists."""
    lines: list[str] = []
    w = _wf()
    # IC-04/T017: baseline-test READ, kept DISTINCT from the write in
    # capture_and_commit_baseline (campsite note #5 — they diverge
    # intentionally, never dedupe into one shared call/variable).
    # WORK_PACKAGE_TASK (tasks/<wp_slug>/) is a PRIMARY-partition kind —
    # routed via the kind-aware seam instead of the kind-blind coord husk
    # (NFR-001 / Directive-041).
    rv_feature_dir = w._resolve_workflow_read_dir(
        repo_root=main_repo_root, mission_slug=mission_slug, kind=MissionArtifactKind.WORK_PACKAGE_TASK
    )
    try:
        from specify_cli.review.baseline import BaselineTestResult

        rv_baseline_path = rv_feature_dir / "tasks" / wp_slug / "baseline-tests.json"
        rv_baseline = BaselineTestResult.load(rv_baseline_path)
        if rv_baseline is not None and rv_baseline.failed > 0:
            lines.append("─── BASELINE TEST CONTEXT " + "─" * 54)
            lines.append(
                f"**{rv_baseline.failed} test failure(s) existed BEFORE this WP** (base: {rv_baseline.base_branch} @ {rv_baseline.base_commit[:7]}):"
            )
            lines.append("")
            lines.append("| Test | Error | File |")
            lines.append("|------|-------|------|")
            for f in rv_baseline.failures:
                lines.append(f"| {f.test} | {f.error[:80]} | {f.file} |")
            lines.append("")
            lines.append("**These failures are NOT regressions introduced by this WP.** Only flag test failures that are NOT in this list.")
            lines.append("─" * 80)
            lines.append("")
        elif rv_baseline is not None and rv_baseline.failed == -1:
            lines.append("─── BASELINE TEST CONTEXT " + "─" * 54)
            lines.append(
                "**Warning**: Baseline test capture failed. "
                "Cannot distinguish pre-existing failures from regressions. "
                "Exercise caution when attributing test failures to this WP."
            )
            lines.append("─" * 80)
            lines.append("")
    except Exception as rv_bl_err:
        logger.warning("Baseline load error in review: %s", rv_bl_err)
    return lines


def resolve_review_completion_reviewer(*, main_repo_root: Path, mission_slug: str, normalized_wp_id: str) -> str:
    """Resolve the identity that claimed review (``for_review -> in_review``)
    for the generated approval/rejection completion commands (#4670,
    FR-004/FR-005).

    Reads the canonical event log directly (the same ``for_review ->
    in_review`` claim :func:`review_claim_transition` just recorded, or an
    earlier one on a resumed review) rather than trusting the WP's
    frontmatter-derived ``resolved_agent()`` -- that reflects the
    *implementer*'s assignment, not who is reviewing right now. Falls back to
    ``"user"`` -- the same default ``move-task``'s own event-log resolver
    (``_mt_resolve_active_reviewer_identity``) falls back to -- so a printed
    command's ``--agent`` value never diverges from what the CLI would
    resolve on its own when no claim is on record. The identity is the claim's
    compact FULL identity (:func:`~specify_cli.status.actor_compact_identity`,
    ``tool:model:profile``), so a reviewer who claimed with a profile is
    recorded with that profile again when the printed command runs (#6715).
    """
    from specify_cli.status import actor_compact_identity
    from specify_cli.status import read_events as _rrc_read_events

    w = _wf()
    feature_dir = w._canonical_status_feature_dir(main_repo_root, mission_slug)
    for existing_event in reversed(_rrc_read_events(feature_dir)):
        if existing_event.wp_id == normalized_wp_id and existing_event.to_lane == Lane.IN_REVIEW:
            # Annotated local: the ``specify_cli.*`` narrow-file mypy override
            # sets ``follow_imports = "skip"``, so this cross-module call
            # surfaces as ``Any`` under a single-file strict check; pinning it
            # re-establishes the known concrete return type without a
            # suppression (mirrors ``tasks_move_task.py``'s
            # ``_mt_resolve_pre_review_workspace``/``_mt_resolve_active_reviewer_identity``
            # idiom).
            identity: str | None = actor_compact_identity(existing_event.actor)
            if identity:
                return identity
    return "user"


def render_review_completion_commands(
    *,
    normalized_wp_id: str,
    mission_slug: str,
    review_feedback_path: Path,
    reviewer_identity: str,
    approve_note: str,
) -> tuple[str, str]:
    """THE single render seam for #4670's six completion-command sites (three
    call sites x approve+reject -- ``build_review_prompt_lines``'s two
    "WHEN YOU'RE DONE" / "REVIEW COMPLETE?" banners plus
    ``_review_print_finalize_summary``'s closing stdout lines) so every
    generated verdict command carries ``--agent <reviewer_identity>`` instead
    of silently letting the operator's git user become the recorded verdict
    actor (FR-004). There is no ``--to rejected`` lane in the 9-lane
    vocabulary -- a rejection is ``--to planned --review-feedback-file``.
    """
    agent_suffix = f" --agent {reviewer_identity}"
    approve_command = (
        f"spec-kitty agent tasks move-task {normalized_wp_id} --to approved "
        f'--mission {mission_slug}{agent_suffix} --note "{approve_note}"'
    )
    reject_command = (
        f"spec-kitty agent tasks move-task {normalized_wp_id} --to planned "
        f"--review-feedback-file {review_feedback_path} --mission {mission_slug}{agent_suffix}"
    )
    return approve_command, reject_command


def build_review_prompt_lines(
    *,
    normalized_wp_id: str,
    wp: WorkPackage,
    workspace: ResolvedWorkspace,
    workspace_path: Path,
    review_agent_assignment: AgentAssignment | None,
    repo_root: Path,
    mission_slug: str,
    dependents_warning: list[str],
    review_ctx: dict[str, object],
    main_repo_root: Path,
    review_feedback_path: Path,
    owned: OwnedCheckout | None = None,
) -> list[str]:
    """Assemble the full ``REVIEW: <wp>`` prompt body."""
    lines: list[str] = []
    lines.append("=" * 80)
    lines.append(f"REVIEW: {normalized_wp_id}")
    lines.append("=" * 80)
    lines.append("")
    lines.append(f"Source: {wp.path}")
    lines.append("")
    lines.append(f"Workspace: {workspace_path}")
    lines.append(workspace_contract_description(workspace, normalized_wp_id))
    lines.append("")
    if review_agent_assignment is not None:
        lines.extend(render_resolved_agent_identity(review_agent_assignment))
        lines.append("")
    # WP11 (T062/B-8): resolve the mission-type grain from the mission scope so
    # review context delivers the action doctrine bundle rather than degrading
    # to typeless. A resolution failure degrades to ``None`` (typeless), the
    # pre-WP11 behaviour, rather than aborting the prompt.
    try:
        review_mission_type, _ = implement_resolve_mission_type(repo_root, mission_slug)
    except Exception:
        review_mission_type = None
    lines.append(
        render_charter_context_text(repo_root, "review", mission_type=review_mission_type)
    )
    lines.append("")

    if dependents_warning:
        lines.extend(dependents_warning)
        lines.append("")

    lines.extend(render_isolation_banner(normalized_wp_id, "review"))
    lines.append("")

    try:
        from specify_cli.core.worktree_topology import materialize_worktree_topology, render_topology_json

        # owned is None until owned-mode implement/review is unblocked (#6321 forward-readiness)
        topology = materialize_worktree_topology(repo_root, mission_slug, owned=owned)
        if topology.has_stacking:
            lines.extend(render_topology_json(topology, current_wp_id=normalized_wp_id, diff_command=_topology_review_diff_command(review_ctx)))
            lines.append("")
    except Exception as exc:
        lines.append(f"[Topology unavailable: {exc}]")
        lines.append("")

    cited = review_cited_requirements(repo_root=main_repo_root, mission_slug=mission_slug, wp=wp, mission_type=review_mission_type, owned=owned)
    lines.extend(_review_context_line(workspace_path=workspace_path, review_ctx=review_ctx, cited=cited, branch=workspace.branch_name))

    wp_slug = wp.path.stem
    lines.extend(_review_baseline_context_lines(main_repo_root=main_repo_root, mission_slug=mission_slug, wp_slug=wp_slug))

    reviewer_identity = resolve_review_completion_reviewer(
        main_repo_root=main_repo_root, mission_slug=mission_slug, normalized_wp_id=normalized_wp_id
    )
    approve_command, reject_command = render_review_completion_commands(
        normalized_wp_id=normalized_wp_id,
        mission_slug=mission_slug,
        review_feedback_path=review_feedback_path,
        reviewer_identity=reviewer_identity,
        approve_note="Review passed",
    )
    lines.append("=" * 80)
    lines.append("WHEN YOU'RE DONE:")
    lines.append("=" * 80)
    lines.append("✓ Review passed, no issues:")
    lines.append(f"  {approve_command}")
    lines.append("")
    lines.append("⚠️  Changes requested:")
    lines.append("  1. Write feedback to (in-repo draft; the rejection records it, then removes it):")
    lines.append(f"     {review_feedback_path}")
    lines.append(f"  2. {reject_command}")
    lines.append("  3. move-task writes review-cycle-N.md with your text, commits it, and removes the draft")
    lines.append("     (with --no-auto-commit nothing is committed, so the draft stays for you to commit)")
    lines.append("  4. move-task stores feedback reference in the event log and WP frontmatter")
    lines.append("=" * 80)
    lines.append("")
    lines.append("📍 WORKING DIRECTORY:")
    lines.append(f"   cd {workspace_path}")
    if workspace.lane_id:
        lines.append("   # Review the implementation in this workspace")
        lines.append("   # Read code, run tests, check against requirements")
        lines.append(f"   # When done, return to repo root: cd {repo_root}")
    else:
        lines.append("   # Review the planning-artifact changes directly in the repository root")
    lines.append("")
    lines.extend(_lane_test_invocation_prompt_lines(workspace, workspace_path, mission_slug, main_repo_root))
    lines.extend(shared_artifact_guidance(workspace, repo_root, mission_slug))
    lines.append("")
    lines.append("📋 STATUS TRACKING:")
    lines.append(f"   Read status with: spec-kitty agent tasks status --mission {mission_slug}")
    lines.append("   Status changes are committed for you, to the Mission's coordination branch when it has one")
    lines.append("   ⚠️  You will see commits from other agents - IGNORE THEM")
    lines.append("=" * 80)
    lines.append("")
    lines.append("Review the implementation against the requirements below.")
    lines.append("Check code quality, tests, documentation, and adherence to spec.")
    lines.append("")
    from specify_cli.review.antipattern_checklist import render_wp_review_antipattern_checklist

    lines.append(render_wp_review_antipattern_checklist())
    lines.append("")

    lines.extend(render_wp_prompt_wrapper(wp.path.read_text(encoding="utf-8")))

    lines.append("=" * 80)
    lines.append("🎯 REVIEW COMPLETE? RUN ONE OF THESE COMMANDS:")
    lines.append("=" * 80)
    lines.append("")
    approve_command_summary, reject_command_summary = render_review_completion_commands(
        normalized_wp_id=normalized_wp_id,
        mission_slug=mission_slug,
        review_feedback_path=review_feedback_path,
        reviewer_identity=reviewer_identity,
        approve_note="Review passed: <summary>",
    )
    lines.append("✅ APPROVE (no issues found):")
    lines.append(f"   {approve_command_summary}")
    lines.append("")
    lines.append("❌ REQUEST CHANGES (issues found):")
    lines.append("   1. Write feedback to the in-repo draft path:")
    lines.append(f"      cat > {review_feedback_path} <<'EOF'")
    lines.append("**Issue 1**: <description and how to fix>")
    lines.append("**Issue 2**: <description and how to fix>")
    lines.append("EOF")
    lines.append("")
    lines.append("   2. Move to planned with feedback:")
    lines.append(f"      {reject_command_summary}")
    lines.append("")
    lines.append("⚠️  NOTE: You MUST run one of these commands to complete the review!")
    lines.append("     The Python script records your feedback in review-cycle-N.md and removes the draft")
    lines.append("     once that record is committed; with --no-auto-commit the draft stays for you to commit.")
    lines.append("=" * 80)
    return lines


def review_finalize_and_print(
    *,
    prompt_lines: list[str],
    main_repo_root: Path,
    mission_slug: str,
    normalized_wp_id: str,
    workspace: ResolvedWorkspace,
    workspace_path: Path,
    review_ctx: dict[str, object],
    target_branch: str,
    dependents_warning: list[str],
    review_feedback_path: Path,
) -> None:
    """Write the review prompt (with metadata), validate it, and print the
    concise stdout summary."""
    from specify_cli.review.prompt_metadata import (
        build_review_prompt_metadata,
        validate_review_prompt_metadata,
        write_review_prompt_with_metadata,
    )
    from specify_cli.mission_metadata import resolve_mission_identity

    full_content = "\n".join(prompt_lines)
    # FR-005 (#2186): the review-prompt metadata ``mission_id`` is a meta.json
    # read → PRIMARY only. Anchor on the topology-blind PRIMARY dir, not the
    # kind-blind coord-aware resolver (which selects the meta-less husk).
    # read-side-seam-primary-primitive-closure-01KYKMMT WP05/FR-004: routed
    # through the kind-aware seam — PRIMARY_METADATA is a PRIMARY-partition
    # kind, so it short-circuits to PRIMARY before any coord probe and never
    # lands on that husk.
    mission_identity = resolve_mission_identity(
        placement_seam(main_repo_root, mission_slug).read_dir(MissionArtifactKind.PRIMARY_METADATA)
    )
    review_metadata = build_review_prompt_metadata(
        repo_root=main_repo_root,
        mission_id=mission_identity.mission_id,
        mission_slug=mission_slug,
        work_package_id=normalized_wp_id,
        lane_worktree=Path(workspace_path),
        mission_branch=str(review_ctx.get("mission_branch") or target_branch),
        lane_branch=str(review_ctx.get("lane_branch") or review_ctx.get("branch_name") or "HEAD"),
        base_ref=str(review_ctx.get("base_ref") or review_ctx.get("base_branch") or target_branch),
    )
    prompt_file = write_review_prompt_with_metadata(full_content, review_metadata)
    validate_review_prompt_metadata(prompt_file, review_metadata)

    _review_print_finalize_summary(
        prompt_file=prompt_file,
        main_repo_root=main_repo_root,
        mission_slug=mission_slug,
        normalized_wp_id=normalized_wp_id,
        workspace=workspace,
        workspace_path=workspace_path,
        review_ctx=review_ctx,
        dependents_warning=dependents_warning,
        review_feedback_path=review_feedback_path,
    )


def _review_print_finalize_summary(
    *,
    prompt_file: Path,
    main_repo_root: Path,
    mission_slug: str,
    normalized_wp_id: str,
    workspace: ResolvedWorkspace,
    workspace_path: Path,
    review_ctx: dict[str, object],
    dependents_warning: list[str],
    review_feedback_path: Path,
) -> None:
    """The concise stdout summary printed after the review prompt is written."""
    print()
    if dependents_warning:
        for line in dependents_warning:
            print(line)
        print()
    print(f"📍 Workspace: cd {workspace_path}")
    if workspace.lane_id:
        shared = ", ".join(workspace.lane_wp_ids or [normalized_wp_id])
        print(f"   Lane workspace: {workspace.lane_id} (shared by {shared})")
    else:
        print("   Repository-root planning workspace")
    for line in _review_range_summary_lines(review_ctx):
        print(line)
    print()
    print("▶▶▶ NEXT STEP: Read the full prompt file now:")
    print(f"    cat {prompt_file}")
    reviewer_identity = resolve_review_completion_reviewer(
        main_repo_root=main_repo_root, mission_slug=mission_slug, normalized_wp_id=normalized_wp_id
    )
    approve_command, reject_command = render_review_completion_commands(
        normalized_wp_id=normalized_wp_id,
        mission_slug=mission_slug,
        review_feedback_path=review_feedback_path,
        reviewer_identity=reviewer_identity,
        approve_note="Review passed",
    )
    print()
    print("After review, run:")
    print(f"  ✅ {approve_command}")
    print(f"  ❌ {reject_command}")


# ---------------------------------------------------------------------------
# ``_resolve_review_context()`` sub-phase extractions (T011)
# ---------------------------------------------------------------------------


def _fill_review_range(ctx: dict[str, object], review_range: WpReviewRange, branch_name: str | None) -> dict[str, object]:
    """Carry *review_range* in *ctx* and fill the legacy keys from it (one range per review, FR-012).

    ``base_branch`` / ``base_ref`` become the range base (a full SHA) and ``commit_count`` the
    number of listed implementation commits; an unavailable range leaves them ``"unknown"`` / ``0``.
    ``branch_name`` / ``lane_branch`` name the branch for display only: the review commands use the
    range's tip SHA.
    """
    ctx["review_range"] = review_range
    if branch_name:
        ctx["branch_name"] = branch_name
        ctx["lane_branch"] = branch_name
    if review_range.base is not None:
        ctx["base_branch"] = review_range.base
        ctx["base_ref"] = review_range.base
        ctx["commit_count"] = len(review_range.commits)
    return ctx


def review_context_for_repo_root_workspace(
    *, repo_root: Path, mission_slug: str, wp_id: str, owned_files: list[str], owned: OwnedCheckout | None, ctx: dict[str, object]
) -> dict[str, object]:
    """The ``resolution_kind == "repo_root"`` branch of ``_resolve_review_context``.

    A repository-root workspace has no lane worktree, so the branch shown is ``HEAD``; the base is
    the work package's review range base (its window open), never a claim commit (#7578).
    """
    review_range = resolve_wp_review_range(repo_root, mission_slug, wp_id, owned_files=owned_files, owned=owned)
    return _fill_review_range(ctx, review_range, "HEAD")


def review_context_for_worktree_branch(
    *,
    repo_root: Path,
    mission_slug: str,
    wp_id: str,
    workspace_path: Path,
    owned_files: list[str],
    owned: OwnedCheckout | None,
    ctx: dict[str, object],
) -> dict[str, object]:
    """The lane-worktree branch of ``_resolve_review_context``: the checked-out branch for display, the
    work package's review range for the base and commits (never a lane base or a scored branch search, #7578)."""
    from specify_cli.core.git_ops import get_current_branch

    review_range = resolve_wp_review_range(repo_root, mission_slug, wp_id, owned_files=owned_files, owned=owned)
    return _fill_review_range(ctx, review_range, get_current_branch(workspace_path))
