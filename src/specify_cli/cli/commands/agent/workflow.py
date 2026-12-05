"""Action commands for AI agents - display prompts and instructions.

WP04 (#676) — Review-cycle counter inventory
============================================
The ``review-cycle-N.md`` artifact and the counter ``N`` (allocated by the
rejection writer as ``max(parsed) + 1`` through
``ReviewCycleArtifact.next_cycle_number`` — never a count of files present,
#3243) are mutated by
``_persist_review_feedback``, which lives in
``src/specify_cli/cli/commands/agent/tasks_materialization.py`` — see that
function's own docstring for the current behaviour rather than a line-number
pin here, which would only go stale again (``tasks.py`` re-exports the same
symbol as a compatibility shim; it does not define it). That helper is
invoked from a single call site — ``move-task ... --to planned
--review-feedback-file <path>`` — which is the canonical reviewer-rejection
event.

**Correction (WP16/T072, review-cycle-verdict-seam-rebuild-01KZ2W7W):** the
original claim above — that this is the **exactly one** mutation point for a
review-cycle verdict across the whole runtime — was already false when
written, and more so after this mission's WP07/WP10/WP12 landed. The
authoritative count of verdict writers, location resolvers, and frontmatter
readers is no longer restated as a number in this docstring. Live code is the
authority; this docstring intentionally carries no second frozen count that
can go stale silently.

Sites in this module and its ``workflow_cores`` / ``workflow_executor``
helpers that **mention** ``review-cycle-*`` artifacts but do **not** mutate
the counter or write any artifact:

* ``workflow_cores.resolve_review_feedback_pointer``'s docstring, describing
  the canonical pointer scheme.
* ``workflow_cores.has_prior_rejection``, which performs a read-only ``glob``
  check.
* fix-mode prompt rendering, which reads the latest artifact via
  ``ReviewCycleArtifact.from_file`` / ``.latest``; no write.
* review-prompt rendering, which computes a *placeholder* path
  ``review-feedback-{next_cycle}.md`` for inclusion in instructional output
  to the human reviewer, numbered through the shared read-only seam
  :func:`specify_cli.review.cycle.next_review_feedback_source_path`
  (``ReviewCycleArtifact.next_cycle_number``, the SAME max+1 authority the
  rejection writer allocates with — #3243; the prompt used to count files
  instead, diverging from the allocation on any numbering gap). Nothing is
  written; the reviewer authors that file and the ``review-cycle-N.md``
  artifact only materialises when they subsequently run ``move-task --to
  planned``.

Re-running ``spec-kitty agent action implement WPNN`` is therefore a
counter-no-op by construction: this module never calls
``ReviewCycleArtifact.write``, and its only ``next_cycle_number`` use is the
read-only derivation inside the shared advertised-path seam above.
The unit and integration tests under
``tests/specify_cli/cli/commands/agent/test_review_cycle_counter.py`` and
``tests/integration/test_review_cycle_rejection_only.py`` lock in this
contract.
"""

from __future__ import annotations

import json
import logging
import subprocess
import contextlib
from pathlib import Path
from collections.abc import Callable, Sequence
from typing import TYPE_CHECKING, Annotated, NamedTuple

import typer

from kernel.git import GitCommandError, status_entries

if TYPE_CHECKING:
    from rich.console import Console

    from mission_runtime import PlacementSeam
    from specify_cli.bulk_edit.gate import DiffCheckResult
    from specify_cli.review.wp_range import WpReviewRange
    from specify_cli.coordination.transaction import BookkeepingTransaction
    from specify_cli.git.origin_freshness import ReviewLaneAction
    from specify_cli.invocation.record import OpStartedEvent

from charter.activation.context import build_charter_context
from specify_cli.cli.commands._owned_checkout import owned_checkout_option
from specify_cli.cli.commands.agent.tasks import _collect_status_artifacts  # noqa: F401 -- late-bound via workflow_executor._wf() / patched by tests
from specify_cli.cli.commands.implement import implement as top_level_implement
from specify_cli.cli.commands.implement_claim import dispatched_claim_identity
from specify_cli.cli.selector_resolution import resolve_mission_handle
from specify_cli.coordination.types import CommitReceipt
from specify_cli.core.paths import get_feature_target_branch, get_main_repo_root, is_worktree_context, locate_project_root  # noqa: F401 -- late-bound via workflow_executor._wf() / patched by tests
from mission_runtime import CommitTarget, MissionArtifactKind, is_primary_artifact_kind, kind_for_mission_file
from specify_cli.core.commit_guard import GuardCapability
from specify_cli.git import safe_commit
from specify_cli.git.commit_helpers import SafeCommitRecoveryFailed, SafeCommitStagedTreeUnchanged
from specify_cli.git.merge_conclusion import run_committing_op
from specify_cli.lanes.incorporate import INCORPORATE_CONFLICT_EXIT, IncorporateOutcome, IncorporateRefused, SiblingStamp
from specify_cli.mission_metadata import resolve_mission_identity
from specify_cli.review.cycle import (
    REVIEW_FEEDBACK_SENTINELS,
    next_review_feedback_source_path,
)
from specify_cli.status import feature_status_lock  # noqa: F401 -- late-bound via workflow_executor._wf() / patched by tests
from specify_cli.status import FeatureStatusLockTimeoutError, Lane
from specify_cli.status import RollbackOutcome, RollbackPoint, rollback_io_failure, rollback_status_artifacts
from specify_cli.status import (
    ResolvedBinding,
    read_wp_frontmatter,
)
from specify_cli.task_utils import (
    extract_scalar,
    locate_work_package,  # noqa: F401 -- late-bound via workflow_executor._wf() / patched by tests
    split_frontmatter,
)
from specify_cli.workspace.context import (
    ResolvedWorkspace,
    husk_resolution_error,
    resolve_workspace_for_wp,
)

# WP02 (coord-authority-trio-degod-01KX7094, T013): pieces of the former god
# functions now live in workflow_cores.py / workflow_executor.py and are
# imported from there directly. Only five names are still re-exported here,
# each marked ``noqa: F401``: ``_collect_status_artifacts``,
# ``is_worktree_context``, ``feature_status_lock``, ``locate_work_package`` and
# ``_commit_workflow_change``. workflow_executor reads them late through
# ``_wf()``, so ``monkeypatch.setattr(workflow, "<name>", ...)`` intercepts
# them. Everything else is imported frozen by workflow_executor, so patching
# it on this module would be vacuous: import and patch it at its home module.
from specify_cli.cli.commands.agent.workflow_cores import (
    ImplementRequest,
    validate_force_note,
    ReviewRequest,
    auto_claim_failure_message as _auto_claim_failure_message,
    normalize_wp_id as _normalize_wp_id,
    wp_owned_files,
)
from specify_cli.cli.commands.agent.workflow_executor import (
    commit_workflow_change as _commit_workflow_change,  # noqa: F401 -- late-bound via workflow_executor._wf() / patched by tests
    ensure_workspace_materialized as _ensure_workspace_materialized,
    guard_repo_root_claim as _guard_repo_root_claim,
)

# Phase functions the implement()/review()/_resolve_review_context() shells
# delegate to (T009/T010/T011) -- new names, no prior test/import surface to
# preserve, so imported under their own names (no shim needed).
from specify_cli.cli.commands.agent import workflow_executor as _executor

logger = logging.getLogger(__name__)

_REVIEW_FEEDBACK_SENTINELS = REVIEW_FEEDBACK_SENTINELS
_STATUS_EVENTS_FILENAME = "status.events.jsonl"
_STATUS_FILENAME = "status.json"


# ---------------------------------------------------------------------------
# WP06 T027/T029 -- BookkeepingTransaction routing helpers
# ---------------------------------------------------------------------------
#
# These small helpers centralize the policy: when the mission has a
# coordination_branch in meta.json (post-WP03 missions), every lifecycle
# write is routed through BookkeepingTransaction so the event-log append
# is atomically reversible on commit failure (FR-010, fixes #1348).
# Legacy missions fall back to the bare safe_commit path that WP08 will
# replace.

# Module-level accumulator of CommitReceipts for the T029 terminal
# summary. Reset by each top-level invocation.
_WORKFLOW_COMMIT_RECEIPTS: list[dict[str, object]] = []


class _GateTopology(NamedTuple):
    """What the bulk-edit gate reads of the Mission beside the review range (#7726)."""

    single_branch: bool
    #: A ``single_branch`` Mission whose write branch is its target (no minted Mission branch).
    commit_to_target: bool
    #: ``False`` for a planning-lane work package (no lane branch stamps it).
    lane_stamped: bool
    #: The lane branch's (or ``single_branch`` write branch's) live head, ``None`` when it has none.
    live_head: str | None
    mission_dir_name: str
    #: The planning write branch when the status events sit on another branch (ruling Q10's case), else ``None``.
    planning_branch_apart: str | None


class _GateWindow(NamedTuple):
    """The commits the gate judges: ``base..head`` without ``excludes``, plus notes on what it did not judge.

    ``first_parent_only`` (ruling B) judges only the paths the non-merge first-parent commits touched,
    on a branch other people also commit to: a commit-to-target Mission's target, a planning branch.
    """

    base: str
    head: str
    excludes: tuple[str, ...]
    first_parent_only: bool = False
    notes: tuple[str, ...] = ()


def _enforce_bulk_edit_diff_compliance(
    *,
    feature_dir: Path,
    main_repo_root: Path,
    mission_slug: str,
    wp_id: str,
    check_review_diff_compliance: Callable[..., DiffCheckResult | None],
    render_diff_check_failure: Callable[..., None],
    rich_console: Console,
) -> None:
    """Enforce per-file bulk-edit diff compliance for a WP under review (FR-007/8).

    Judges the work package's own review range, window open .. ``for_review`` submission, from
    the one review-range owner (``review.wp_range.resolve_wp_review_range``) on every topology
    (#7726). Before, the base was ``lanes.json``'s ``mission_branch`` and the head the review
    workspace branch: on ``single_branch`` both are the same branch, so the gate diffed ``X..X``
    and passed having checked nothing, and a missing local Mission branch refused on
    ``rev-parse``. The range ends are recorded commits, never a local Mission branch name.

    The head is the submission on ``single_branch`` (commits past it can be another work
    package's) and the lane's live head on a lane topology, as before, so a commit added to a
    lane after its submission is still judged. A planning-lane work package of ruling Q10's case
    (its status events on a coordination branch apart from its work, so no range is recorded) is
    judged from its recorded claim base to its planning branch's head. On a branch others commit
    to (a commit-to-target target, a planning branch), only the non-merge first-parent commits'
    paths are judged (ruling B). The diff leaves out only the Mission's own status files and task index (not ``.kittify/``).

    Raises ``typer.Exit(1)`` on a violation, and on a window it cannot judge
    (``BULK_EDIT_REVIEW_RANGE_UNAVAILABLE`` / ``_EMPTY`` / ``BULK_EDIT_REVIEW_TIP_REWRITTEN``): a
    gate with nothing to judge refuses, it never passes. Surfaces ``manual_review`` warnings
    without blocking.
    """
    from rich.markup import escape

    window = _bulk_edit_review_window(main_repo_root, mission_slug, wp_id)
    if isinstance(window, str):
        rich_console.print(f"[red]Bulk Edit Review: Diff Compliance[/] {escape(window)}")
        raise typer.Exit(1)
    _diff_result = check_review_diff_compliance(
        feature_dir=feature_dir,
        repo_root=main_repo_root,
        base_ref=window.base,
        head_ref=window.head,
        exclude_pathspecs=window.excludes,
        first_parent_only=window.first_parent_only,
    )
    if _diff_result is None:
        # Non-bulk-edit mission — skip silently. check_review_diff_compliance
        # returns None when change_mode is not bulk_edit, which shouldn't
        # happen here given the outer guard, but belt-and-braces.
        pass
    elif not _diff_result.passed:
        render_diff_check_failure(_diff_result, rich_console)
        raise typer.Exit(1)
    elif _diff_result.warnings:
        _render_diff_check_warnings(_diff_result, rich_console)
    for note in window.notes:
        rich_console.print(f"[yellow]Bulk-edit review gate:[/] {escape(note)}")


def _bulk_edit_review_window(repo_root: Path, mission_slug: str, wp_id: str) -> _GateWindow | str:
    """The window the bulk-edit gate judges for *wp_id*, or its refusal text (#7726)."""
    from specify_cli.bulk_edit.gate import ReviewRangeFacts, review_range_refusal
    from specify_cli.review.wp_range import mission_bookkeeping_pathspecs, resolve_wp_review_range

    # No owned_files: the ends do not depend on them, the occurrence map judges every path the
    # range touches, and the unscoped commit listing (bookkeeping excluded) is what "empty" means.
    review_range = resolve_wp_review_range(repo_root, mission_slug, wp_id, owned_files=())
    topology = _review_gate_topology(repo_root, mission_slug, wp_id)
    planning_branch = _planning_branch_without_range(review_range, topology)
    if planning_branch is not None and topology is not None:
        return _planning_lane_window(repo_root, topology.mission_dir_name, planning_branch, mission_slug, wp_id)
    facts = ReviewRangeFacts(
        base=review_range.base,
        tip=review_range.tip,
        gap=review_range.gap,
        commit_count=len(review_range.commits),
        listing_gap=review_range.listing_gap,
        tip_off_branch=review_range.tip_off_branch,
    )
    refusal = review_range_refusal(facts, wp_id=wp_id, mission_slug=mission_slug)
    base, tip = review_range.base, review_range.tip
    if refusal is not None:
        return refusal
    # A missing end is already a refusal above; ``base``/``tip`` are named here only to narrow them.
    if topology is None or base is None or tip is None:
        return _status_surface_unreadable_refusal(wp_id, mission_slug)
    head = tip if topology.single_branch or topology.live_head is None else topology.live_head
    notes = _unjudged_commit_notes(review_range, wp_id, mission_slug) if topology.single_branch else ()
    return _GateWindow(
        base=base,
        head=head,
        excludes=mission_bookkeeping_pathspecs(topology.mission_dir_name),
        first_parent_only=topology.commit_to_target,
        notes=notes,
    )


def _status_surface_unreadable_refusal(wp_id: str, mission_slug: str) -> str:
    """The refusal when the range resolved but the Mission's status surface could not be read (#7726)."""
    from specify_cli.bulk_edit.gate import BULK_EDIT_REVIEW_RANGE_UNAVAILABLE

    return (
        f"{BULK_EDIT_REVIEW_RANGE_UNAVAILABLE}: the bulk-edit review gate cannot judge {wp_id}: the status surface of "
        f"Mission {mission_slug} could not be read, so the gate cannot tell its topology or the lane's head. Run "
        f"`spec-kitty agent tasks status --mission {mission_slug}` to see why, fix it, then retry."
    )


def _planning_branch_without_range(review_range: WpReviewRange, topology: _GateTopology | None) -> str | None:
    """The planning branch in exactly ruling Q10's case (an unstamped work package, events apart from its work, no range), else ``None``.

    Every other missing range keeps the range owner's own refusal (``no_submission``, an
    unresolvable SHA, ...), so this never stands in for a range that should exist.
    """
    if topology is None or topology.single_branch or topology.lane_stamped:
        return None
    if review_range.base is not None or review_range.gap != "not_recorded":
        return None
    return topology.planning_branch_apart


def _review_gate_topology(repo_root: Path, mission_slug: str, wp_id: str) -> _GateTopology | None:
    """The Mission facts the gate reads beside the range, or ``None`` when the status surface cannot be read.

    ``None`` never passes: the range resolution reports the same failure, so the gate refuses.
    """
    from mission_runtime import is_single_branch
    from specify_cli.lanes.single_branch_landing import is_commit_to_target_meta
    from specify_cli.mission_metadata import load_meta_or_empty
    from specify_cli.review.wp_range import planning_branch_apart_from_status
    from specify_cli.status import read_lane_head, resolve_status_read

    try:
        surface = resolve_status_read(repo_root, mission_slug)
    except Exception:  # the door raises several types; the range resolution reports the same failure as a refusal
        logger.debug("bulk-edit gate: status surface of %s unreadable", mission_slug, exc_info=True)
        return None
    reading = read_lane_head(repo_root=repo_root, mission_slug=surface.mission_dir_name, wp_id=wp_id)
    return _GateTopology(
        single_branch=is_single_branch(surface.topology),
        commit_to_target=is_commit_to_target_meta(load_meta_or_empty(surface.parser_dir)),
        lane_stamped=bool(reading.applicable),
        live_head=reading.sha,
        mission_dir_name=surface.mission_dir_name,
        planning_branch_apart=planning_branch_apart_from_status(surface),
    )


def _planning_lane_window(repo_root: Path, mission_dir_name: str, branch: str, mission_slug: str, wp_id: str) -> _GateWindow | str:
    """A planning-lane work package's window in ruling Q10's case (#7726): claim base .. *branch* head.

    Its work is committed on its planning write branch *branch*, named from ``meta.json`` (never
    whatever the reviewer has checked out), from its recorded claim base (``refs/spec-kitty/wp-base/
    <mission>/<wp>``, written where the work package was claimed). Others commit to that branch
    too, so only the non-merge first-parent commits' paths are judged (ruling B). No wider base
    stands in for a missing claim base: the refusal names what is missing.
    """
    from specify_cli.bulk_edit.gate import BULK_EDIT_REVIEW_RANGE_EMPTY, BULK_EDIT_REVIEW_RANGE_UNAVAILABLE
    from specify_cli.lanes.claim_base import read_claim_base
    from specify_cli.review.wp_range import bookkeeping_pathspecs, mission_bookkeeping_pathspecs

    prefix = f"{BULK_EDIT_REVIEW_RANGE_UNAVAILABLE}: the bulk-edit review gate cannot judge planning-lane work package {wp_id}:"
    base = read_claim_base(repo_root, mission_dir_name, wp_id)
    if base is None:
        return (
            f"{prefix} no claim base is recorded in this clone (it is written where the work package was claimed). "
            f"Review it in the clone that claimed it, or claim it here with "
            f"`spec-kitty agent action implement {wp_id} --mission {mission_slug}` before its work, then retry."
        )
    head = _commit_of(repo_root, f"refs/heads/{branch}")
    if head is None or not _is_ancestor(repo_root, base, head):
        return (
            f"{prefix} its planning branch {branch!r} is absent here or does not descend from its claim base "
            f"{base[:12]}. Fetch or check out {branch!r} with the work package's commits, then retry."
        )
    excludes = bookkeeping_pathspecs(mission_dir_name)
    count = _count_commits(repo_root, base, head, excludes)
    if count is None:
        return (
            f"{prefix} the commits of {base[:12]}..{head[:12]} on {branch!r} could not be listed. "
            "Check that the repository is readable, then retry."
        )
    if count == 0:
        return (
            f"{BULK_EDIT_REVIEW_RANGE_EMPTY}: the bulk-edit review gate has nothing to judge for {wp_id}: "
            f"{base[:12]}..{head[:12]} on {branch!r} holds no commit outside Mission bookkeeping."
        )
    # Count with the full bookkeeping set (EMPTY), judge with the Mission's own files only, so a
    # ``.kittify/`` edit the occurrence map forbids is still judged.
    return _GateWindow(base=base, head=head, excludes=mission_bookkeeping_pathspecs(mission_dir_name), first_parent_only=True)


def _commit_of(repo_root: Path, ref: str) -> str | None:
    """*ref* as a commit SHA, ``None`` when it does not resolve."""
    result = subprocess.run(
        ["git", "-C", str(repo_root), "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}"],
        capture_output=True, text=True, check=False, timeout=30,
    )
    if result.returncode != 0:
        return None
    return result.stdout.strip() or None


def _is_ancestor(repo_root: Path, ancestor: str, descendant: str) -> bool:
    result = subprocess.run(
        ["git", "-C", str(repo_root), "merge-base", "--is-ancestor", ancestor, descendant],
        capture_output=True, check=False, timeout=30,
    )
    return result.returncode == 0


def _count_commits(repo_root: Path, base: str, head: str, excludes: tuple[str, ...]) -> int | None:
    """Commits in ``base..head`` that touch a path outside *excludes*; ``None`` on a git failure."""
    result = subprocess.run(
        ["git", "-C", str(repo_root), "rev-list", "--count", f"{base}..{head}", "--", ".", *excludes],
        capture_output=True, text=True, check=False, timeout=30,
    )
    if result.returncode != 0:
        return None
    return int(result.stdout.strip() or "0")


def _unjudged_commit_notes(review_range: WpReviewRange, wp_id: str, mission_slug: str) -> tuple[str, ...]:
    """On ``single_branch``, which commits of the write branch the gate did not judge (the range ends at the submission)."""
    from specify_cli.bulk_edit.gate import resubmit_command

    to_review = resubmit_command(wp_id, mission_slug)
    if "moved-past" in (review_range.listing_gap or "").split(", "):
        return (
            f"could not count the commits past {wp_id}'s submitted tip; the gate judged the submitted range only. "
            f"Re-submit to judge later commits: {to_review}",
        )
    if review_range.moved_past:
        return (
            f"the branch moved {review_range.moved_past} commit(s) past {wp_id}'s submitted tip; the gate judged "
            f"the submitted range only. Re-submit to judge them: {to_review}",
        )
    return ()


# Informational note kinds: nothing here asks for a decision. Each is shown
# as a count plus a sample under a label that does not claim it needs review.
_INFO_KINDS: tuple[tuple[str, str], ...] = (
    ("added", "created by this diff"),
    ("non-occurrence", "carry no textual occurrence"),
    ("runtime-state", "this mission's own bookkeeping"),
    ("path-heuristic", "classified by path, no review needed"),
    ("exception", "allowed by a map exception"),
    ("move", "declared structural moves"),
)

# Above this many paths of one informational kind, print a count and a sample
# rather than every path. An ingest work package legitimately adds hundreds of
# files; one line each buries the handful that actually want a human.
_WARNING_LIST_LIMIT = 12


def _render_diff_check_warnings(result: DiffCheckResult, console: Console) -> None:
    """Summarise the non-blocking diff-check notes.

    Every row that needs a human (``action == manual_review``, whatever its
    source) and every structural-target bypass is listed in full. The purely
    informational kinds are summarised as a count plus a sample, so the rows
    that ask for judgement are not buried among them.
    """
    passing = [a for a in result.assessments if not a.violation]
    review = sorted(a.path for a in passing if a.action == "manual_review")
    bypass = sorted(a.path for a in passing if a.source == "structural-target")
    needs_attention = {*review, *bypass}

    console.print("[yellow]Bulk-edit diff notes[/] (non-blocking):")
    _print_paths(console, "need manual review", review, limit=None)
    _print_paths(
        console, "structural-target exemptions (do_not_change bypass)", bypass, limit=None
    )
    for source, label in _INFO_KINDS:
        paths = sorted(
            a.path for a in passing if a.source == source and a.path not in needs_attention
        )
        _print_paths(console, label, paths, limit=_WARNING_LIST_LIMIT)

    # Field-scoped exception pins are per-FIELD, not per-path, so they carry
    # information the grouping above would drop. Printed verbatim.
    for warning in result.warnings:
        if "field-path exception pins" in warning:
            console.print(f"  [yellow]•[/] {warning}")


def _print_paths(console: Console, label: str, paths: list[str], *, limit: int | None) -> None:
    """Print one labelled group; ``limit=None`` lists every path."""
    if not paths:
        return
    console.print(f"  [yellow]{len(paths)}[/] {label}:")
    shown = paths if limit is None or len(paths) <= limit else paths[:limit]
    for path in shown:
        console.print(f"    {path}")
    if len(shown) < len(paths):
        console.print(f"    … and {len(paths) - len(shown)} more")


def _reset_workflow_receipts() -> None:
    """Clear the per-invocation commit-receipt accumulator."""
    _WORKFLOW_COMMIT_RECEIPTS.clear()


def _record_receipt(
    destination_ref: str,
    message: str,
    outcome: str,
    *,
    sha: str | None = None,
    wp_id: str | None = None,
) -> None:
    """Record a single workflow commit receipt for the T029 summary.

    FR-013 (#5440): a ``committed`` receipt should name the commit that
    actually carries the change whenever one can be verified. A call site
    may legitimately pass ``sha=None`` when it genuinely cannot verify a
    commit (see :func:`_already_present_receipt_sha` for the legacy no-op
    arm, cycle-2 correction: an honest absence beats a fabricated id). This
    guard only observes and logs that case -- an UNEXPLAINED ``sha=None`` on
    a ``committed`` receipt is exactly the misleading evidence #5440 read as
    "implement leaks status" -- it never raises, so a caller that genuinely
    cannot resolve one does not crash the workflow.
    """
    if outcome == "committed" and not sha:
        logger.warning(
            "_record_receipt: committed receipt for %r (wp_id=%r) carries no "
            "commit sha -- every committed receipt must name a real commit (FR-013)",
            destination_ref,
            wp_id,
        )
    _WORKFLOW_COMMIT_RECEIPTS.append({
        "destination_ref": destination_ref,
        "message": message,
        "outcome": outcome,  # "committed" or "refused"
        "sha": sha,
        "wp_id": wp_id,
    })


def _mark_receipt_refused(*, commit_sha: str) -> None:
    """Mark a previously committed receipt refused after rollback."""
    for receipt in reversed(_WORKFLOW_COMMIT_RECEIPTS):
        if receipt.get("sha") == commit_sha:
            receipt["outcome"] = "refused"
            return


def _restore_status_artifacts(
    *,
    rollback_point: RollbackPoint,
    repo_root: Path | None = None,
    expected_event_ids: Sequence[str] | None = None,
) -> RollbackOutcome:
    """Roll the canonical status files back to *rollback_point* after a failed workflow commit.

    Cuts only the rows this operation appended and refuses (``STATUS_ROLLBACK_REFUSED``,
    files left byte-identical) when the tail is not exactly that, e.g. because it is
    already committed (#5819, #5804), or when the filesystem fails mid-rollback (``IO_ERROR``).
    The caller reports the returned outcome.
    """
    try:
        return rollback_status_artifacts(rollback_point, repo_root=repo_root, expected_event_ids=expected_event_ids)
    except OSError as exc:
        # The caller is already surfacing the original commit failure; a filesystem error here
        # must not replace it with a traceback.
        return rollback_io_failure(rollback_point, exc)


def _safe_commit_recovery_commit_sha(exc: BaseException) -> str | None:
    """Return commit SHA when a chained safe_commit recovery failure committed."""
    current: BaseException | None = exc
    while current is not None:
        if isinstance(current, SafeCommitRecoveryFailed) and current.commit_sha is not None:
            return current.commit_sha
        current = current.__cause__
    return None


def _transaction_path_for(
    *,
    source_path: Path,
    repo_root: Path,
    worktree_root: Path,
) -> Path:
    """Map a canonical-repo path to the same relative path in a worktree."""
    source_path = source_path.resolve()
    try:
        relative_path = source_path.relative_to(repo_root.resolve())
    except ValueError as exc:
        raise ValueError(
            f"Refusing to mirror path outside repo/worktree scope: {source_path}"
        ) from exc
    return worktree_root / relative_path


def _load_coord_branch_meta(feature_dir: Path) -> tuple[str | None, str | None, str | None]:
    """Read (coordination_branch, mission_id, mid8) from meta.json.

    Returns ``(None, None, None)`` for legacy missions or when meta.json
    is missing / unreadable. Never raises.
    """
    from specify_cli.lanes.branch_naming import resolve_mid8
    from specify_cli.core.paths import MissionMetaReadError, load_meta_fail_closed

    try:
        meta = load_meta_fail_closed(feature_dir)
    except (OSError, MissionMetaReadError):  # corrupt/unreadable meta.json is legacy-tolerated here
        return (None, None, None)
    if not isinstance(meta, dict):
        return (None, None, None)
    coord = meta.get("coordination_branch") or None
    mid = meta.get("mission_id") or None
    # Route the mission_id truncation through the canonical resolver (FR-001);
    # the isinstance/>= 8 guard keeps the ``else None`` fallback byte-identical.
    mid8 = meta.get("mid8") or (
        resolve_mid8(feature_dir.name, mission_id=mid)
        if isinstance(mid, str) and len(mid) >= 8
        else None
    )
    return (coord, mid, mid8)


def _canonical_status_feature_dir(main_repo_root: Path, mission_slug: str) -> Path:
    """Resolve the canonical read-side mission directory for status state.

    Routes through the single guarded read-side seam
    (:func:`resolve_handle_to_read_path`, WP01/IC-01): the seam reads the
    PRIMARY ``meta.json`` to learn the declared identity, runs the ONE
    sanctioned mid8 cascade (``resolve_declared_mid8``), and returns the
    existence-gated topology-aware directory. This subsumes the prior bespoke
    ``candidate_feature_dir_for_mission`` → ``_load_coord_branch_meta`` →
    ``resolve_mid8`` → ``resolve_mission_read_path`` cascade. (FR-002, C-007)

    Subsumption note: the retired ``_mid8_for_mission_read_path`` read the COORD
    branch's meta via ``_load_coord_branch_meta`` to derive mid8, while the seam
    anchors on PRIMARY meta. mid8 is mission *identity* (``mission_id`` / ``mid8``
    are identical on both surfaces), so the primary anchor yields the same mid8;
    no caller of ``_canonical_status_feature_dir`` consumed any coord-branch-only
    meta field (all three read callers only need the resolved directory).
    """
    from specify_cli.missions._read_path_resolver import resolve_handle_to_read_path

    return resolve_handle_to_read_path(main_repo_root, mission_slug)


def _merge_event_log_bytes(existing: bytes, incoming: bytes) -> bytes:
    """Compatibility wrapper for the explicit coordination merge contract."""
    from specify_cli.coordination.status_service import (
        merge_append_preserving_coordination_event_log_bytes,
    )

    return merge_append_preserving_coordination_event_log_bytes(existing, incoming)


def _partition_paths_by_primary_kind(
    paths: list[Path], *, mission_slug: str
) -> tuple[list[Path], list[Path]]:
    """Split staged paths into (primary_bound, coord_bound) by artifact kind.

    coord-staging-partition (#4905): a PRIMARY-partition path (``WORK_
    PACKAGE_TASK``, spec/plan/tasks) must never be written into the
    coordination worktree / committed to the coordination branch — only
    coordination records (``STATUS_STATE`` bookkeeping, tracer files, ...) stay on
    coord. Classification reuses the ONE classifier authority
    (:func:`mission_runtime.kind_for_mission_file`) + the ONE partition authority
    (:func:`mission_runtime.is_primary_artifact_kind`) rather than re-deriving the
    partition here — the same pair ``coherence.is_coordination_kind_file`` wraps.
    A path is coord-bound IFF it classifies to a recognised, non-primary mission
    artifact; a path that does not classify (``kind is None`` — e.g. a repo-root
    ``meta.json``/config file some callers also stage) is primary-bound (#5697),
    matching the #2533 write-side authority: an unclassified kind is "not a
    coordination record". ``mission_slug`` is unused for classification (the
    classifier keys on basename/dir, not the mission-dir segment, so a
    ``<slug>-<mid8>`` directory is handled with no slug-precision coupling) and is
    retained only for the call-site signature.
    """
    del mission_slug  # classification is slug-independent (basename/dir-keyed); kept for signature stability
    primary_bound: list[Path] = []
    coord_bound: list[Path] = []
    for path in paths:
        kind = kind_for_mission_file(path)
        if kind is not None and not is_primary_artifact_kind(kind):
            coord_bound.append(path)
        else:
            primary_bound.append(path)
    return primary_bound, coord_bound


def _stage_transaction_paths(txn: BookkeepingTransaction, paths: list[Path], *, repo_root: Path) -> None:
    """Stage every existing path into *txn*'s worktree.

    Extracted from :func:`_commit_via_coordination_transaction` (#4905) so
    both the coord-bound and the primary-bound transaction below share one
    staging loop. When ``commit_to_primary_target=True`` (the primary-bound
    caller), ``txn.worktree_root`` is ``repo_root`` (see
    ``BookkeepingTransaction.acquire``'s docstring), so every path here
    already lives under it and takes the ``stage_path`` fast path below --
    except for a ``topology_source: default`` Mission that has not landed
    (FR-061, #7372): its PRIMARY target is its topic branch and
    ``txn.worktree_root`` is the checkout holding it. Paths inside that
    holder take the fast path; any other path is remapped into it through
    ``_transaction_path_for``.
    """
    for path in paths:
        if not path.exists():
            continue
        if path.resolve().is_relative_to(txn.worktree_root.resolve()):
            txn.stage_path(path)
            continue
        txn_path = _transaction_path_for(
            source_path=path,
            repo_root=repo_root,
            worktree_root=txn.worktree_root,
        )
        if txn_path.resolve() == path.resolve():
            txn.stage_path(path)
        else:
            incoming = path.read_bytes()
            # #1602: the canonical event log is append-only. Never let a
            # main-checkout copy overwrite (clobber) the coordination
            # branch's lane history — union-merge instead so existing
            # coord events always survive.
            if path.name == _STATUS_EVENTS_FILENAME and txn_path.exists():
                incoming = _merge_event_log_bytes(txn_path.read_bytes(), incoming)
            txn.write_artifact(txn_path, incoming)


def _commit_primary_partition_group(
    *,
    repo_root: Path,
    mission_slug: str,
    mission_id: str,
    mid8: str,
    paths: list[Path],
    message: str,
    operation: str,
    wp_id: str,
) -> None:
    """Commit the PRIMARY-bound path group to the mission's primary target ref.

    coord-staging-partition (#4905): the SECOND sanctioned
    ``commit_to_primary_target=True`` caller of ``BookkeepingTransaction.
    acquire`` (``coordination/transaction.py:248``'s docstring names the
    first: ``implement_planning_commit.py::_run_planning_artifact_commit``), so a
    ``WORK_PACKAGE_TASK`` (or other PRIMARY-partition) path lands on the
    mission's own PRIMARY target branch instead of being redirected onto the
    coordination branch. Resolves the destination via the same placement
    seam :func:`commit_workflow_change` already uses for ``STATUS_STATE`` —
    every PRIMARY kind resolves to the identical ref for a given mission.
    """
    from specify_cli.coordination.transaction import (
        BookkeepingPolicyRefused,
        BookkeepingTransaction,
    )

    primary_ref = _resolve_workflow_placement(
        repo_root=repo_root, mission_slug=mission_slug, kind=MissionArtifactKind.WORK_PACKAGE_TASK
    ).ref

    try:
        with BookkeepingTransaction.acquire(
            repo_root=repo_root,
            mission_id=mission_id,
            mission_slug=mission_slug,
            mid8=mid8,
            destination_ref=primary_ref,
            operation=operation,
            commit_to_primary_target=True,
        ) as txn:
            _stage_transaction_paths(txn, paths, repo_root=repo_root)
            receipt = txn.commit_idempotent(message)
    except BookkeepingPolicyRefused as policy_exc:
        _record_receipt(primary_ref, message, "refused", wp_id=wp_id)
        print(
            f"Error: Bookkeeping policy refused {operation}: "
            f"{policy_exc.verdict.error_code}: {policy_exc.verdict.message}"
        )
        raise typer.Exit(1) from policy_exc

    _record_receipt(primary_ref, message, "committed", sha=receipt.commit_sha, wp_id=wp_id)


def _commit_via_coordination_transaction(
    *,
    coord_branch: str,
    repo_root: Path,
    mission_slug: str,
    paths: list[Path],
    message: str,
    operation: str,
    mission_id: str,
    mid8: str,
    wp_id: str,
) -> CommitReceipt:
    """Commit workflow changes via BookkeepingTransaction.

    coord-staging-partition (#4905): every claim / resume-refresh /
    review-claim staging site funnels through this ONE sink, so ``paths`` is
    partitioned by artifact kind here, by construction, before anything is
    staged: a PRIMARY-partition path (``WORK_PACKAGE_TASK``, spec/plan/tasks)
    routes to the mission's PRIMARY target branch via a second,
    ``commit_to_primary_target=True`` transaction (:func:`
    _commit_primary_partition_group`) and NEVER reaches the coordination
    worktree; only ``STATUS_STATE`` bookkeeping (status.events.jsonl /
    status.json) is committed to ``coord_branch`` here, exactly as before.
    This closes the class of add/add conflicts a later lane's FR-009
    planning merge hit when cut from a coord tip that carried a WP file. The
    returned receipt is always the COORD-branch commit — the only one
    downstream callers (lane auto-rebase revert/sync) consume; the PRIMARY
    commit's receipt is recorded for the T029 summary but not otherwise
    surfaced.
    """
    from specify_cli.coordination.transaction import (
        BookkeepingPolicyRefused,
        BookkeepingTransaction,
    )

    primary_paths, coord_paths = _partition_paths_by_primary_kind(paths, mission_slug=mission_slug)

    if primary_paths:
        _commit_primary_partition_group(
            repo_root=repo_root,
            mission_slug=mission_slug,
            mission_id=mission_id,
            mid8=mid8,
            paths=primary_paths,
            message=message,
            operation=operation,
            wp_id=wp_id,
        )

    try:
        with BookkeepingTransaction.acquire(
            repo_root=repo_root,
            mission_id=mission_id,
            mission_slug=mission_slug,
            mid8=mid8,
            destination_ref=coord_branch,
            operation=operation,
        ) as txn:
            _stage_transaction_paths(txn, coord_paths, repo_root=repo_root)
            # WP04/T015 (FR-004, #2861): the transactional status emit already
            # committed this lane transition to the coord worktree, so the
            # staged paths are byte-identical to HEAD. Use the idempotent commit
            # so that empty second commit is a clean no-op (pinned at HEAD)
            # instead of the "nothing to commit" refusal that blocked #2861.
            receipt = txn.commit_idempotent(message)
    except BookkeepingPolicyRefused as policy_exc:
        _record_receipt(
            coord_branch,
            message,
            "refused",
            wp_id=wp_id,
        )
        print(
            f"Error: Bookkeeping policy refused {operation}: "
            f"{policy_exc.verdict.error_code}: {policy_exc.verdict.message}"
        )
        raise typer.Exit(1) from policy_exc

    _record_receipt(
        coord_branch,
        message,
        "committed",
        sha=receipt.commit_sha,
        wp_id=wp_id,
    )
    return receipt


def _render_lane_auto_rebase_failure(exc: BaseException) -> None:
    from specify_cli.lanes.lifecycle_sync import LaneAutoRebaseSyncError

    if not isinstance(exc, LaneAutoRebaseSyncError):
        print(f"Error: {exc}")
        return

    payload = exc.to_dict()
    print(f"Error: {payload['error_code']}: {payload['halt_reason']}")
    print(f"  lane_id: {payload['lane_id']}")
    print(f"  lane_worktree_path: {payload['lane_worktree_path']}")
    print(f"  coordination_branch: {payload['coordination_branch']}")
    print(f"  coordination_head: {payload['coordination_head']}")


def _sync_lane_after_coordination_commit(
    *,
    repo_root: Path,
    mission_slug: str,
    wp_id: str,
    coord_branch: str,
) -> None:
    from specify_cli.lanes.lifecycle_sync import sync_lane_after_coordination_commit

    # No ``feature_dir``: ``sync_lane_after_coordination_commit`` self-resolves the
    # LANE_STATE (lanes.json) read onto the PRIMARY anchor (#2185). Passing the
    # coord-aware STATUS dir here previously routed the lanes read onto the husk.
    sync_lane_after_coordination_commit(
        repo_root=repo_root,
        mission_slug=mission_slug,
        wp_id=wp_id,
        coordination_branch=coord_branch,
    )


def _revert_coordination_commit(receipt: CommitReceipt) -> None:
    """Undo a lifecycle coordination commit after lane sync refusal."""
    # WP04/T015 (FR-004, #2861): a no-op receipt means THIS transaction created
    # no commit — the transition commit belongs to the prior transactional emit
    # (single write authority). ``receipt.commit_sha`` merely pins that
    # pre-existing HEAD, so reverting it would wrongly undo a durable, separate
    # commit. Nothing to roll back here.
    if receipt.is_noop:
        return
    head_result = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=receipt.worktree_root,
        capture_output=True,
        text=True,
        check=False,
    )
    if head_result.returncode != 0:
        raise RuntimeError(
            "could not inspect coordination worktree HEAD before rollback: "
            f"{(head_result.stderr or head_result.stdout).strip()}"
        )
    if head_result.stdout.strip() != receipt.commit_sha:
        raise RuntimeError(
            "refusing to rollback lifecycle commit because coordination branch "
            f"advanced from {receipt.commit_sha} to {head_result.stdout.strip()}"
        )

    # env=None: the rollback inherits the caller's environment, as it always has.
    revert_result = run_committing_op(Path(receipt.worktree_root), "revert", ["--no-edit", receipt.commit_sha], env=None, disable_gpgsign=True)
    if revert_result.returncode != 0:
        raise RuntimeError(
            "failed to rollback lifecycle coordination commit after lane sync "
            f"refusal: {(revert_result.stderr or revert_result.stdout).strip()}"
        )


def _workflow_placement_seam(repo_root: Path, mission_slug: str) -> PlacementSeam:
    """Construct the ONE placement-seam instance every workflow.py wrapper shares.

    read-surface-ssot-closeout WP04 (T017/T018): the pre-existing
    ``_resolve_workflow_placement`` (coord-primary-partition-lock) was the
    lone raw ``placement_seam(...)`` construction in this module — a pinned
    invariant (``test_workflow_has_exactly_one_placement_seam_call_site``).
    Adding the sibling READ-side wrapper (:func:`_resolve_workflow_read_dir`)
    for IC-04's routing without a SECOND raw construction means both wrappers
    now share this one constructor instead of each importing/calling
    ``placement_seam`` independently — the invariant's *intent* (no per-site
    re-derivation) is preserved even though its enclosing-function detail
    moves here.
    """
    from mission_runtime import placement_seam

    return placement_seam(repo_root, mission_slug)


def _resolve_workflow_placement(
    *, repo_root: Path, mission_slug: str, kind: MissionArtifactKind
) -> CommitTarget:
    """Resolve the write :class:`CommitTarget` for ``kind`` via the placement seam.

    The SINGLE choke point every workflow.py lifecycle/status write site
    routes through (coord-primary-partition-lock C-001 / C-005): a thin
    wrapper over :func:`_workflow_placement_seam` — never re-derived
    inline at each write site (reviewer guidance explicitly forbids 4x
    inlining the seam call across a 2800-line module). Callers that already
    hold identity metadata for a DIFFERENT purpose (e.g. the
    ``coord_branch``/``mission_id``/``mid8`` triple
    :func:`_load_coord_branch_meta` reads to select the BookkeepingTransaction
    mechanism) keep reading that separately — this helper answers only "where
    does a write of this kind land", the seam's one job.
    """
    return _workflow_placement_seam(repo_root, mission_slug).write_target(kind)


def _resolve_workflow_read_dir(
    *, repo_root: Path, mission_slug: str, kind: MissionArtifactKind
) -> Path:
    """Resolve the read directory for ``kind`` via the placement seam (IC-04/T017).

    The sibling READ-side choke point to :func:`_resolve_workflow_placement`:
    every workflow.py site that read a mission directory through the
    kind-blind ``resolve_feature_dir_for_mission`` husk (NFR-001 /
    Directive-041 — do not pin the old kind-blind coord husk) now routes
    through this ONE wrapper over :func:`_workflow_placement_seam`
    ``.read_dir(kind)`` instead of re-deriving the seam call inline at each
    read site.
    """
    read_dir: Path = _workflow_placement_seam(repo_root, mission_slug).read_dir(kind)
    return read_dir


def _legacy_commit_checkout(repo_root: Path, mission_slug: str | None, target_branch: str) -> Path:
    """The checkout the legacy leaf commits in, and where its pre-check asks git (#7633).

    The placement seam's status checkout when the Mission is known (the checkout the status
    read door reads and the transactional emit committed in), else *repo_root*. A leftover
    ``.worktrees/<slug>-coord`` directory never redirects it: no directory is probed.
    """
    if not mission_slug:
        return repo_root
    from specify_cli.coordination.transaction import seam_commit_checkout

    return seam_commit_checkout(repo_root, mission_slug, target_branch, MissionArtifactKind.STATUS_STATE)


def _paths_inside_checkout(checkout: Path, paths: list[Path]) -> bool:
    """Whether every path lives in *checkout* itself, not in a nested or sibling checkout (#2684)."""
    from kernel.git_anchor import checkout_root_in_spelling

    resolved = checkout.resolve()
    for path in paths:
        holder = checkout_root_in_spelling(path if path.is_absolute() else checkout / path)
        if holder is None or holder.resolve() != resolved:
            return False
    return True


def _legacy_paths_already_committed(root: Path, paths: list[Path]) -> bool:
    """True when git positively reports nothing pending for *paths* in *root*.

    No ``--untracked-files`` flag, as before. Advisory: this pre-check only lets
    an already-committed state skip the commit; when git cannot answer, report
    ``False`` so ``safe_commit`` (which guards and reports its own failure)
    runs, rather than skip a commit or record a receipt for state that never
    landed.
    """
    try:
        return not status_entries(root, pathspecs=[str(p) for p in paths], untracked=None)
    except GitCommandError:
        return False


def _paths_tracked_at_commit(porcelain_root: Path, sha: str, paths: list[Path]) -> bool:
    """Whether every path in *paths* is a tracked blob at commit *sha*.

    A path outside ``porcelain_root`` cannot be expressed as a ``<sha>:<rel>``
    pathspec, so it is treated as untracked (fail closed, never raise).

    Cycle-3 (reviewer-renata N6): a relative ``path`` is anchored on
    ``porcelain_root`` -- not resolved against the process cwd -- before the
    ``relative_to`` check, matching the ``cwd=porcelain_root`` every git
    subprocess in this module already runs with. Every current caller passes
    absolute paths, so this was latent, not reachable; a future relative-path
    caller would otherwise silently reject a genuinely in-scope path.
    """
    for path in paths:
        anchored = path if path.is_absolute() else porcelain_root / path
        try:
            relpath = anchored.resolve().relative_to(porcelain_root.resolve())
        except ValueError:
            return False
        probe = subprocess.run(
            ["git", "cat-file", "-e", f"{sha}:{relpath.as_posix()}"],
            cwd=porcelain_root,
            capture_output=True,
            text=True,
            check=False,
        )
        if probe.returncode != 0:
            return False
    return True


def _already_present_receipt_sha(
    *, porcelain_root: Path, target_branch: str, paths: list[Path]
) -> str | None:
    """Resolve the VERIFIED commit that already carries *paths* on *target_branch*.

    WP19/T104 (FR-013/US6, D17). **Cycle-2 correction (reviewer B1):** the
    cycle-1 version anchored on ``git log -1 <target_branch> -- <paths>`` and
    fell back to ``git rev-parse <target_branch>`` (the branch tip) whenever
    that history walk found nothing. Both were wrong in ways a reviewer
    reproduced against the real function:

    1. **Ignored / never-committed path.** When ``paths`` is gitignored or
       was never committed, the history walk finds nothing and the tip
       fallback fires -- naming a commit that does NOT contain the path at
       all (``git cat-file -e <tip>:<path>`` fails).
    2. **``porcelain_root``'s checked-out HEAD differs from ``target_branch``.**
       ``git log -1 <target_branch> -- <paths>`` searches ``target_branch``'s
       OWN history, which can be stale relative to what the porcelain
       pre-check actually just proved clean at ``porcelain_root`` (its
       checked-out HEAD, not necessarily ``target_branch`` --
       ``_commit_workflow_change``'s own debug branch documents this
       divergence as a real, not merely theoretical, case).

    The fix anchors on what the porcelain check actually proved -- the tip of
    whatever ``porcelain_root`` has checked out (``HEAD``) -- and verifies it
    two ways before trusting it: the candidate commit must (a) actually track
    every path in ``paths`` (:func:`_paths_tracked_at_commit`), and (b) be an
    ancestor of ``target_branch`` (so the receipt's named branch truthfully
    contains it). There is NO unverified fallback: when no candidate passes
    both checks, this returns ``None`` so :func:`_record_receipt`'s warning
    fires -- an honest absence beats a plausible but wrong commit id.
    """
    log_result = subprocess.run(
        ["git", "log", "-1", "--format=%H", "HEAD", "--", *[str(p) for p in paths]],
        cwd=porcelain_root,
        capture_output=True,
        text=True,
        check=False,
    )
    sha = log_result.stdout.strip()
    if log_result.returncode != 0 or not sha:
        logger.debug(
            "_already_present_receipt_sha: no HEAD history match for %r at %r",
            paths,
            porcelain_root,
        )
        return None

    if not _paths_tracked_at_commit(porcelain_root, sha, paths):
        logger.debug(
            "_already_present_receipt_sha: candidate %r does not track %r at %r",
            sha,
            paths,
            porcelain_root,
        )
        return None

    ancestor_check = subprocess.run(
        ["git", "merge-base", "--is-ancestor", sha, target_branch],
        cwd=porcelain_root,
        capture_output=True,
        text=True,
        check=False,
    )
    if ancestor_check.returncode != 0:
        logger.debug(
            "_already_present_receipt_sha: candidate %r is not an ancestor of %r",
            sha,
            target_branch,
        )
        return None

    return sha


def _commit_via_legacy_safe_commit(
    *,
    repo_root: Path,
    target_branch: str,
    paths: list[Path],
    message: str,
    wp_id: str,
    mission_slug: str | None = None,
) -> None:
    """Commit workflow changes directly on legacy mission branches."""
    # #2684: nothing-to-commit is a benign no-op, not a hard failure. When the
    # phase-1 snapshot authority is ON, the claim's status transition is emitted
    # AND committed by the transactional emit path (``start_implementation_status``)
    # *before* this legacy follow-up commit runs, and the WP-file dual-write is
    # disabled — so every requested path is already byte-identical to HEAD and
    # there is genuinely nothing left to stage. Pre-#2684 the redundant ``git
    # commit`` merely warned; the mission's stricter transactional emit now makes
    # the empty commit hard-fail (and rolls the event log back), refusing an
    # already-persisted claim. Detect the no-op and return successfully WITHOUT
    # rolling back the (correctly-persisted) event log. ``git status --porcelain``
    # reports both modified AND untracked paths, so a genuine first-time write
    # (new status.json) still has a non-empty pending set and proceeds to commit.
    #
    # #7633: the pre-check asks the checkout the commit runs in (the seam's status checkout),
    # and answers only for paths inside that checkout: a path in a nested or sibling checkout
    # (a gitignored ``.worktrees/`` file) reads clean from here, so it never short-cuts (#2684).
    commit_root = _legacy_commit_checkout(repo_root, mission_slug, target_branch)
    if _paths_inside_checkout(commit_root, paths) and _legacy_paths_already_committed(commit_root, paths):
        # State already present at HEAD (persisted by the transactional emit).
        # FR-013/US6 (#5440): name the VERIFIED commit that actually carries
        # it when one can be confirmed; otherwise an honest ``None`` (which
        # makes ``_record_receipt`` warn) rather than a fabricated id -- see
        # :func:`_already_present_receipt_sha`.
        _record_receipt(
            target_branch,
            message,
            "committed",
            sha=_already_present_receipt_sha(
                porcelain_root=commit_root, target_branch=target_branch, paths=paths
            ),
            wp_id=wp_id,
        )
        return

    # Legacy mission-branch workflow commits land on ``target_branch`` (a lane /
    # mission branch), which is normally not protected. STANDARD asserts no
    # protected-branch flow: a protected ``target_branch`` (legacy missions
    # tracking ``main``) is REFUSED by the guard, never waived (FR-008).
    try:
        result = safe_commit(
            repo_root=repo_root,
            worktree_root=commit_root,
            target=CommitTarget(ref=target_branch),
            message=message,
            paths=tuple(paths),
            capability=GuardCapability.STANDARD,
        )
    except SafeCommitStagedTreeUnchanged:
        # #7589: the pre-check above is advisory and can fail to answer (git cannot
        # read the checkout, or a path is not inside the commit checkout, #7633).
        # ``safe_commit``'s index authority then finds the staged tree
        # equal to HEAD: the paths are already committed, the benign no-op the
        # type names. Record the commit that carries them, as the pre-check would.
        _record_receipt(
            target_branch,
            message,
            "committed",
            sha=_already_present_receipt_sha(porcelain_root=commit_root, target_branch=target_branch, paths=paths),
            wp_id=wp_id,
        )
        return
    _record_receipt(
        target_branch,
        message,
        "committed",
        sha=getattr(result, "sha", None),
        wp_id=wp_id,
    )


#: Short-sha display width (FR-013/T105), matching the repo's existing
#: ``sha[:7]`` convention (e.g. ``workflow_executor.py``'s baseline summary).
_SHORT_SHA_LEN = 7
#: Placeholder printed in place of a short sha when a receipt carries none
#: (a ``refused`` entry never committed, so it has no commit to name).
_NO_SHA_PLACEHOLDER = "-------"


def _print_commit_summary(*, command_name: str, json_output: bool = False) -> None:
    """T029: render the accumulated commit summary to the terminal.

    Human format::

        [implement] Commits recorded:
          - <branch>  <short sha>  <message>  [ok]
          - <branch>  -------  <message>  [refused]

    FR-013/T105: an ``[ok]`` line carries the short commit id whenever one
    could be verified, so an operator can resolve it with
    ``git branch --contains <sha>``. An UNEXPLAINED ``committed`` receipt
    with no sha was the #5440 misleading-receipt defect this closes --
    :func:`_record_receipt`'s warning guard makes that case observable
    instead of silently printing a blank id or a fabricated one.

    JSON format: prints ``{"commits": [...]}`` on its own line so
    machine consumers can parse the trailing record. Every existing key is
    kept unchanged.
    """
    if not _WORKFLOW_COMMIT_RECEIPTS:
        return
    if json_output:
        import json as _json
        print(_json.dumps({"commits": list(_WORKFLOW_COMMIT_RECEIPTS)}))
        return
    print(f"[{command_name}] Commits recorded:")
    for receipt in _WORKFLOW_COMMIT_RECEIPTS:
        glyph = "[ok]" if receipt.get("outcome") == "committed" else "[refused]"
        sha = receipt.get("sha")
        short_sha = str(sha)[:_SHORT_SHA_LEN] if sha else _NO_SHA_PLACEHOLDER
        print(
            f"  - {receipt['destination_ref']}  {short_sha}  {receipt['message']}  {glyph}"
        )


def _render_charter_context(
    repo_root: Path, action: str, *, mission_type: str | None = None
) -> str:
    """Render charter context for workflow prompts.

    WP11 (T062/B-8/FR-012): ``mission_type`` is forwarded so the action
    doctrine bundle resolves for the mission grain instead of degrading to a
    typeless (empty) bundle.
    """
    try:
        context = build_charter_context(
            repo_root, action=action, mark_loaded=True, mission_type=mission_type
        )
        return context.text
    except Exception as exc:
        return f"Governance: unavailable ({exc})"


app = typer.Typer(name="action", help="Mission action commands that display prompts and instructions for agents", no_args_is_help=True)


def _refuse_owned_action(owned_claim: Path, mission: str | None, *, action: str) -> None:
    """Refuse ``agent action implement`` / ``review`` under ``--owned-checkout`` (FR-018, US6).

    WP08 owns :func:`refuse_owned_action` and its validation order (a
    ``--mission`` handle runs full ownership validation first, so an invalid
    path gets its own FR-020 code before the unconditional
    ``OWNED_ACTION_UNSUPPORTED`` refusal below it). This helper only locates
    the repository root, delegates, and renders the typed refusal on stderr
    -- there is no ``--json`` flag on these commands (NFR-004 carve-out), so
    ``json_output`` is always ``False``.

    Refused: owned checkouts use ``spec-kitty next --owned-checkout`` and
    ``spec-kitty agent tasks move-task --owned-checkout`` instead.
    """
    from mission_runtime import ActionContextError

    from specify_cli.cli.commands._owned_checkout import emit_owned_refusal, refuse_owned_action

    repo_root = locate_project_root()
    if repo_root is None:
        print("Error: Could not locate project root")
        raise typer.Exit(1)
    repo_root = get_main_repo_root(repo_root)
    try:
        refuse_owned_action(repo_root, owned_claim, mission, action=action)
    except ActionContextError as exc:
        emit_owned_refusal(exc, json_output=False)


def _ensure_target_branch_checked_out(repo_root: Path, mission_slug: str) -> tuple[Path, str]:
    """Resolve branch context without auto-checkout (respects user's current branch).

    Returns the planning repo root and the user's current branch.
    Shows a consistent branch banner.

    Routes target-branch resolution through ``resolve_action_context`` (FR-033:
    MissionExecutionContext hardening — route residue surfaces).  This is the canonical
    OHS entry point; ``target_branch`` is read from its returned MissionExecutionContext
    rather than derived independently.
    """
    from mission_runtime import ActionContextError, resolve_action_context
    from specify_cli.core.git_ops import get_current_branch

    main_repo_root = get_main_repo_root(repo_root)

    # Check for detached HEAD using robust branch detection
    current_branch = get_current_branch(main_repo_root)
    if current_branch is None:
        print("Error: Detached HEAD — checkout a branch before continuing.")
        raise typer.Exit(1)

    # Canonical target-branch resolution through the OHS entry point.
    try:
        _ctx = resolve_action_context(
            main_repo_root,
            action="tasks",
            feature=mission_slug,
        )
        target = _ctx.target_branch
    except ActionContextError:
        # Fall back to the direct helper if execution context cannot be resolved
        # (e.g. mission directory not yet created during early planning).
        target = get_feature_target_branch(main_repo_root, mission_slug)

    # Show consistent branch banner
    if current_branch == target:
        print(f"Branch: {current_branch} (target for this mission)")
    else:
        print(f"Branch: on '{current_branch}', mission targets '{target}'")

    # Return current branch (no checkout performed)
    return main_repo_root, current_branch


def _find_mission_slug(
    explicit_mission: str | None = None,
    repo_root: Path | None = None,
) -> str:
    """Require an explicit mission slug (no auto-detection).

    When repo_root is supplied the handle is resolved via the canonical
    mission resolver which handles ambiguous numeric-prefix handles, mid8
    prefixes, and full ULID forms.

    Args:
        explicit_mission: Mission slug provided explicitly.
        repo_root: Repository root; if provided, enables canonical resolver.

    Returns:
        Mission slug (e.g., "008-unified-python-cli")

    Raises:
        typer.Exit: If mission slug is not provided.
    """
    if not explicit_mission or not explicit_mission.strip():
        print("Error: --mission <slug> is required")
        raise typer.Exit(1)

    raw_handle = explicit_mission.strip()
    if repo_root is not None:
        from specify_cli.missions._read_path_resolver import MissionSelectorAmbiguous

        try:
            legacy_dir = _resolve_workflow_read_dir(
                repo_root=get_main_repo_root(repo_root),
                mission_slug=raw_handle,
                kind=MissionArtifactKind.PRIMARY_METADATA,
            )
        except MissionSelectorAmbiguous as exc:
            # #450: this short-circuit call runs BEFORE resolve_mission_handle
            # below, so an ambiguous handle must not propagate uncaught — these
            # commands have no --json mode, so a plain "Error: ..." + exit 1
            # (matching this function's other --mission-required error case
            # above) is the whole fix, mirroring #241's try/except shape.
            print(f"Error: {exc}")
            raise typer.Exit(1) from exc
        if legacy_dir.exists():
            # F-001: the candidate resolver canonicalizes mid8/ULID/numeric
            # handles, so the resolved directory's NAME — not the raw operator
            # handle — is the canonical mission slug downstream consumers need.
            return legacy_dir.name
        try:
            resolved = resolve_mission_handle(raw_handle, repo_root)
            return resolved.mission_slug
        except (SystemExit, typer.Exit):
            if legacy_dir.exists():
                return legacy_dir.name
            raise

    return raw_handle




def _preview_claimable_wp_for_mission(repo_root: Path, mission_slug: str):
    """Return the shared claimable preview for *mission_slug*, if tasks exist.

    WP04 / T016 / FR-002: tasks/ and dependency reads route to the PRIMARY
    checkout via ``PlacementSeam.read_dir(WORK_PACKAGE_TASK)`` so a
    coord-topology mission (whose tasks/ live on PRIMARY, not the STATUS-only
    coord surface) is never reported as having no tasks. The status-event read
    uses ``PlacementSeam.read_dir(STATUS_STATE)`` so lanes come from the
    authoritative coord surface — never a worktree-local copy, which may lag
    the latest status commit (dependency gate invariant preserved).
    """
    from runtime.next.discovery import preview_claimable_wp

    main_root = get_main_repo_root(repo_root)
    # WORK_PACKAGE_TASK is PRIMARY-partition: routes to the primary checkout
    # regardless of coord topology (no shadowing by STATUS-only coord husk).
    planning_dir = _resolve_workflow_read_dir(
        repo_root=main_root,
        mission_slug=mission_slug,
        kind=MissionArtifactKind.WORK_PACKAGE_TASK,
    )
    if not (planning_dir / "tasks").is_dir():
        return None
    # status_dir: coord-aware so events come from the coord surface under coord
    # topology (STATUS_STATE is the COORD-partition leg).
    status_dir = _resolve_workflow_read_dir(
        repo_root=main_root,
        mission_slug=mission_slug,
        kind=MissionArtifactKind.STATUS_STATE,
    )
    return preview_claimable_wp(planning_dir, status_dir=status_dir)




def _analysis_report_gate_dir(main_repo_root: Path, mission_slug: str) -> Path:
    """Resolve the mission dir the implement gate reads ``analysis-report.md`` from.

    #1989: this MUST be the topology-blind primary checkout — where
    ``record-analysis`` writes the report — NOT the coord-aware
    ``candidate_feature_dir_for_mission`` (which resolves to the coordination
    worktree once one exists, and that worktree lacks the report + ``spec.md`` for
    the freshness hash, so the gate would falsely report it missing). Extracted as
    a named seam so the read-anchor decision is unit-testable in isolation.
    """
    # read-side-seam-primary-primitive-closure-01KYKMMT WP05/FR-004: routed
    # through the kind-aware seam (ANALYSIS_REPORT is a PRIMARY-partition kind)
    # instead of the kind-blind coord husk. For a PRIMARY-partition kind the
    # seam short-circuits to PRIMARY before any coord probe, so it never lands
    # on the coordination worktree the way ``candidate_feature_dir_for_mission``
    # / ``resolve_feature_dir_for_mission`` (both kind-blind) can.
    return _resolve_workflow_read_dir(
        repo_root=main_repo_root,
        mission_slug=mission_slug,
        kind=MissionArtifactKind.ANALYSIS_REPORT,
    )


def _mission_id_for_claim(main_repo_root: Path, mission_slug: str) -> str:
    """Resolve claim identity from the canonical primary planning surface."""
    # read-side-seam-primary-primitive-closure-01KYKMMT WP05/FR-004: meta.json
    # lives only on PRIMARY (PRIMARY_METADATA is a PRIMARY-partition kind), so
    # the kind-aware seam resolves it identically for every topology without
    # ever consulting the coordination worktree.
    primary_dir = _resolve_workflow_read_dir(
        repo_root=main_repo_root,
        mission_slug=mission_slug,
        kind=MissionArtifactKind.PRIMARY_METADATA,
    )
    return resolve_mission_identity(primary_dir).mission_id


def _require_current_analysis_report(feature_dir: Path, repo_root: Path, mission_slug: str) -> None:
    """Block implementation until `/spec-kitty.analyze` is persisted and fresh."""
    from specify_cli.analysis_report import (
        ANALYSIS_REPORT_REASON_CARRIER_FORMAT,
        check_analysis_report_current,
    )

    analysis_freshness = check_analysis_report_current(feature_dir, repo_root)
    if analysis_freshness.ok:
        return

    # Header line is always emitted first, in every branch.
    print("Error: analysis_report_required: /spec-kitty.analyze must be run inside your coding agent (Claude Code, Codex, Cursor) before implementation.")

    if analysis_freshness.reason == ANALYSIS_REPORT_REASON_CARRIER_FORMAT:
        print(
            "  Reason: analysis-report.md is in carrier format (analysis-findings/v1) — written directly\n"
            "          rather than via record-analysis. The implement gate requires the persisted\n"
            "          outer-wrapper format (artifact_type: spec-kitty.analysis-report)."
        )
        print(
            "  Recovery: spec-kitty agent mission record-analysis "
            f"--mission {mission_slug} --input-file {analysis_freshness.path}"
        )
    elif analysis_freshness.missing:
        print(f"  Missing: {analysis_freshness.path}")
        print("  Run step 1: /spec-kitty.analyze")
        print(
            "  Run step 2: spec-kitty agent mission record-analysis "
            f"--mission {mission_slug} --input-file -"
        )
    elif analysis_freshness.mismatches:
        print(f"  Reason: {analysis_freshness.reason}")
        print("  Stale inputs:")
        for artifact_name in sorted(analysis_freshness.mismatches):
            print(f"    - {artifact_name}")
        print(f"  Run: /spec-kitty.analyze --mission {mission_slug}")
    else:
        if analysis_freshness.reason:
            print(f"  Reason: {analysis_freshness.reason}")
        print(f"  Run: /spec-kitty.analyze --mission {mission_slug}")

    raise typer.Exit(1)


#: Help text for the dispatch→claim resolved-binding options (FR-014). Shared by
#: ``implement()`` and ``review()`` so the wording stays canonical in both.
_MODEL_OPT_HELP = (
    "Retired for claims: the correlated Op record carries no model identifier (#7013), "
    "so --model is refused; omit it and the claim records the model as explicitly absent"
)
_PROFILE_OPT_HELP = (
    "Agent profile id — a dispatch registry / Op record profile or a local "
    "charter profile (the same ids `agent profile show` resolves). When "
    "omitted, the work package's frontmatter agent_profile is used."
)
_INVOCATION_ID_OPT_HELP = "Correlated Op record ULID whose mission, WP, action and profile are authoritative (the record carries no model, #7013)"


def _read_op_started_event(invocation_id: str, repo_root: Path) -> OpStartedEvent:
    """Read and validate the durable started event for an invocation assertion.

    The ID is validated before path composition. ``InvocationWriter`` then
    enforces resolved containment under ``kitty-ops``. The embedded ID must
    equal the requested ID so a renamed or substituted record cannot supply
    provenance for another claim.
    """
    from specify_cli.invocation.record import (
        OpStartedEvent,
        parse_op_event,
        validate_invocation_id,
    )
    from specify_cli.invocation.writer import InvocationWriter

    from specify_cli.invocation.op_custody import locate_op_record_root, resolve_op_record_root

    validate_invocation_id(invocation_id)
    try:
        # #6564: an Op opened from a linked worktree keeps its record there.
        record_root = locate_op_record_root(repo_root, invocation_id, preferred=resolve_op_record_root(repo_root)) or repo_root
        path = InvocationWriter(record_root).invocation_path(invocation_id)
        if not path.exists():
            raise ValueError(f"Op record not found for invocation_id={invocation_id!r}")
        lines = path.read_text(encoding="utf-8").splitlines()
        if not lines:
            raise ValueError(f"Op record is empty for invocation_id={invocation_id!r}")
        event = parse_op_event(json.loads(lines[0]))
        if not isinstance(event, OpStartedEvent):
            raise ValueError(
                f"First Op record is not a started event for invocation_id={invocation_id!r}"
            )
        if event.invocation_id != invocation_id:
            raise ValueError(
                "Op record invocation_id "
                f"{event.invocation_id!r} does not match requested {invocation_id!r}"
            )
        return event
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError(
            f"Could not read Op record for invocation_id={invocation_id!r}: {exc}"
        ) from exc


def _validate_op_claim_correlation(
    *,
    event: OpStartedEvent,
    mission_id: str | None,
    wp_id: str | None,
    action: str | None,
) -> None:
    """Reject durable Op evidence that does not identify this exact claim."""
    recorded_mission_id = getattr(event, "mission_id", None)
    recorded_wp_id = getattr(event, "wp_id", None)
    recorded_action = getattr(event, "action", None)
    if mission_id is None or recorded_mission_id != mission_id:
        raise ValueError(
            "Dispatch Op mission identity does not match claim target: "
            f"recorded={recorded_mission_id!r}, target={mission_id!r}"
        )
    if wp_id is None or recorded_wp_id != wp_id:
        raise ValueError(
            "Dispatch Op work package does not match claim target: "
            f"recorded={recorded_wp_id!r}, target={wp_id!r}"
        )
    if action is None or recorded_action != action:
        raise ValueError(
            "Dispatch Op action does not match claim target: "
            f"recorded={recorded_action!r}, target={action!r}"
        )


def _resolved_profile_version(profile_id: str | None, repo_root: Path) -> str | None:
    """Read the resolved profile schema version from the canonical registry.

    #4120: resolves through ``ProfileRegistry.resolve_local`` — every local
    layer, same activation gate — not the dispatch routing catalog
    (``resolve``), which at the time did not carry the doctrine project layer
    and therefore rejected every project-local charter-activated profile id
    with an empty ``Available: []`` (routing now carries the activation-gated
    project layer too — #4128 — but ``resolve_local`` remains the correct seam:
    it applies no ``_CHARTER_PACK_ROUTING_LAYERS`` provenance filter). An
    operator-supplied ``--profile <id>`` names
    the same ids ``agent profile show`` resolves and ``finalize-tasks``
    records in WP ``agent_profile`` frontmatter; those must resolve here even
    with no hosted registry / dispatch Op in play.
    """
    if profile_id is None:
        return None
    try:
        from specify_cli.invocation.registry import ProfileRegistry

        return str(
            ProfileRegistry(repo_root).resolve_local(profile_id).schema_version
        )
    except Exception as exc:
        raise ValueError(
            f"Could not resolve --profile {profile_id!r}: {exc}. "
            "Omit --profile to use the work package's own frontmatter "
            "agent_profile instead."
        ) from exc


def _resolve_dispatch_binding(
    *,
    model: str | None,
    profile: str | None,
    invocation_id: str | None,
    repo_root: Path,
    mission_id: str | None = None,
    wp_id: str | None = None,
    action: str | None = None,
) -> ResolvedBinding:
    """Build the genuinely dispatch-resolved binding for a claim seam (FR-014, T037).

    Sources the resolved ``agent_profile`` from the invocation/Op path — the
    ``--profile`` value the orchestrator threaded from ``registry.resolve`` and,
    when ``--invocation-id`` is supplied, the authoritative ``profile_id`` read
    back from the Op record. A supplied profile that disagrees with the durable
    Op evidence is rejected; no caller label silently overrides provenance.

    Since #7013 the Op record carries no model identifier, so there is no durable
    evidence for a resolved model: a supplied ``--model`` is refused (it cannot
    be proven, and recording it would fabricate a resolved actual), and the
    binding's model slot is left empty so the claim seam records the
    model-absent sentinel (SC-011) rather than an invented value.

    **NEVER** reads the frontmatter ``agent_profile`` string (C-007 / INV-6) —
    this function has no access to frontmatter by construction, so a resolved
    binding can never be a frontmatter copy. When no dispatch context was
    supplied, returns an explicit-absence binding.
    """
    resolved_profile = profile
    if invocation_id:
        event = _read_op_started_event(invocation_id, repo_root)
        _validate_op_claim_correlation(
            event=event,
            mission_id=mission_id,
            wp_id=wp_id,
            action=action,
        )
        op_profile = event.profile_id
        if profile is not None and profile != op_profile:
            raise ValueError(
                "Dispatch Op profile does not match --profile: "
                f"recorded={op_profile!r}, supplied={profile!r}"
            )
        if model is not None:
            # #7013: the Op record no longer carries a model identifier, so there
            # is no durable dispatch evidence to assert a --model against.
            # Recording the supplied string anyway would turn an unprovable claim
            # into a fabricated resolved actual; the claim records explicit
            # absence instead (ResolvedBinding.to_delta / RESOLVED_MODEL_ABSENT).
            raise ValueError(
                "--model cannot be recorded as a resolved actual: the correlated "
                f"dispatch Op {invocation_id} no longer carries a model (see #7013). "
                "Omit --model."
            )
        resolved_profile = op_profile
    elif model is not None:
        raise ValueError(
            "--model cannot be recorded as resolved actual without correlated "
            "durable dispatch evidence; pass --invocation-id"
        )
    return ResolvedBinding(
        agent_profile=resolved_profile,
        agent_profile_version=_resolved_profile_version(resolved_profile, repo_root),
        # #7013: no model is derivable from the Op record; explicit absence only.
        model=None,
        provider=None,
    )


_INCORPORATE_OPT_HELP = (
    "Merge the named sibling lane, at its newest approval stamp, into this work package's lane checkout. "
    f"Stops on a conflict for hand resolution and exits {INCORPORATE_CONFLICT_EXIT}. "
    "Only for a work package that is claimed or in progress."
)


def _incorporate_preflight(repo_root: Path, mission_slug: str, wp_id: str, incorporate: str | None) -> SiblingStamp | None:
    """Every ``--incorporate`` precondition, read only, before any workspace or claim side effect (FR-001)."""
    if incorporate is None:
        return None
    from specify_cli.lanes.incorporate import prepare_incorporation

    return prepare_incorporation(repo_root, mission_slug, wp_id, incorporate)


def _run_incorporation(
    repo_root: Path,
    mission_slug: str,
    wp_id: str,
    workspace: ResolvedWorkspace,
    sibling: SiblingStamp | None,
) -> IncorporateOutcome | None:
    """Merge *sibling* at its approval stamp into the resolved lane checkout and print the outcome."""
    if sibling is None:
        return None
    from specify_cli.lanes.incorporate import IncorporateCode, incorporate_sibling, prepare_incorporation, render_outcome

    if workspace.runs_in_checkout_root:
        raise IncorporateRefused(IncorporateCode.PLANNING_LANE, f"{wp_id} runs in the repository root checkout; it has no lane checkout to incorporate into.")
    # The status log may have moved since the preflight (e.g. the sibling was approved again): re-read the stamp.
    current = prepare_incorporation(repo_root, mission_slug, wp_id, sibling.lane_id, check_wp=False)
    if current.stamp != sibling.stamp:
        print(f"{sibling.lane_id}'s newest approval stamp moved from {sibling.stamp[:12]} to {current.stamp[:12]}; incorporating the new one.")
    outcome = incorporate_sibling(workspace.worktree_path, current)
    for line in render_outcome(outcome, wp_id, mission_slug):
        print(line)
    return outcome


def _exit_if_incorporate_conflict(outcome: IncorporateOutcome | None) -> None:
    """A conflicted incorporation exits non-zero (operator ruling 2026-11-20), after the prompt was printed."""
    if outcome is not None and outcome.conflicted:
        raise typer.Exit(INCORPORATE_CONFLICT_EXIT)


@app.command(name="implement")
def implement(
    wp_id: Annotated[str | None, typer.Argument(help="Work package ID (e.g., WP01, wp01, WP01-slug) - auto-detects first planned if omitted")] = None,
    mission: Annotated[str | None, typer.Option("--mission", help="Mission slug")] = None,
    agent: Annotated[
        str | None,
        typer.Option(
            "--agent",
            help=(
                "Agent name (required for auto-move to in_progress). With --force, name the agent that "
                "will implement: it is recorded as the implementer of record."
            ),
        ),
    ] = None,
    model: Annotated[str | None, typer.Option("--model", help=_MODEL_OPT_HELP)] = None,
    profile: Annotated[str | None, typer.Option("--profile", help=_PROFILE_OPT_HELP)] = None,
    invocation_id: Annotated[str | None, typer.Option("--invocation-id", help=_INVOCATION_ID_OPT_HELP)] = None,
    force: Annotated[
        bool,
        typer.Option(
            "--force",
            help=(
                "Operator override: take a WP out of for_review, in_review or approved. Requires --note. "
                "Refused for a WP in any other lane."
            ),
        ),
    ] = False,
    note: Annotated[
        str | None,
        typer.Option("--note", help="Why the review lane is being left; recorded in the status event. Only valid with --force."),
    ] = None,
    allow_sparse_checkout: Annotated[
        bool,
        typer.Option(
            "--allow-sparse-checkout",
            help=(
                "Proceed even if legacy sparse-checkout state is detected. "
                "Use of this override is logged. Does not bypass the commit-time "
                "data-loss backstop."
            ),
        ),
    ] = False,
    acknowledge_not_bulk_edit: Annotated[
        bool,
        typer.Option(
            "--acknowledge-not-bulk-edit",
            help="Suppress the bulk-edit inference warning when spec language resembles a bulk edit but the mission is not one.",
        ),
    ] = False,
    owned_checkout: Annotated[
        Path | None,
        owned_checkout_option(
            help=(
                "Not yet supported. Refused: owned checkouts use 'spec-kitty next "
                "--owned-checkout' and 'spec-kitty agent tasks move-task --owned-checkout' instead."
            )
        ),
    ] = None,
    base: Annotated[
        str | None,
        typer.Option(
            "--base",
            help=(
                "Explicit base ref for the lane workspace (default: auto-detect). "
                "Use this when upstream dependency branches have been merged-and-deleted "
                "and you want to start from the current target branch tip, e.g. --base main."
            ),
        ),
    ] = None,
    incorporate: Annotated[str | None, typer.Option("--incorporate", help=_INCORPORATE_OPT_HELP)] = None,
) -> None:
    """Display work package prompt with implementation instructions.

    This command outputs the full work package prompt content so agents can
    immediately see what to implement, without navigating the file system.

    Automatically moves WP from planned to in_progress (requires --agent to track who is working).

    Examples:
        spec-kitty agent action implement WP01 --agent claude
        spec-kitty agent action implement WP02 --agent claude
        spec-kitty agent action implement wp01 --agent codex
        spec-kitty agent action implement --agent gemini  # auto-detects first planned WP
    """
    # WP09 T047 (FR-018, US6): refuse before ANY side effect -- must precede
    # even the receipt reset and the sparse-checkout preflight below.
    if owned_checkout is not None:
        _refuse_owned_action(owned_checkout, mission, action="implement")

    # #5446: validate the operator force BEFORE any status read or write.
    try:
        operator_force_note = validate_force_note(force, note)
    except ValueError as exc:
        print(f"Error: {exc}")
        raise typer.Exit(1) from exc
    if force and not agent:
        print("Error: --force requires --agent (it becomes the implementer of record)")
        raise typer.Exit(1)
    if force and incorporate is not None:
        print("Error: --incorporate cannot be combined with --force: the re-review route never forces a work package out of review.")
        raise typer.Exit(1)

    # T009: the raw CLI-option surface, unresolved -- threaded through the
    # early preflight phases below instead of five separate positional args.
    request = ImplementRequest(
        wp_id=wp_id,
        mission=mission,
        agent=agent,
        allow_sparse_checkout=allow_sparse_checkout,
        acknowledge_not_bulk_edit=acknowledge_not_bulk_edit,
        force=force,
        note=operator_force_note,
        base=base,
    )

    # WP06 T029: reset the commit-receipt accumulator for this invocation.
    _reset_workflow_receipts()
    # #5796: the write-checkout claim lock of a single_branch repo-root claim is entered
    # on this stack at the guard below and released when the command finishes.
    claim_stack = contextlib.ExitStack()
    try:
        # Get repo root and feature slug
        repo_root = locate_project_root()
        if repo_root is None:
            print("Error: Could not locate project root")
            raise typer.Exit(1)
        repo_root = get_main_repo_root(repo_root)

        mission_slug = _find_mission_slug(explicit_mission=request.mission, repo_root=repo_root)

        # -- WP05/T021 FR-007: Sparse-checkout preflight -- runs BEFORE any
        # worktree creation or state changes (same surface as merge).
        _executor.implement_sparse_checkout_preflight(repo_root, mission_slug, request.agent, request.allow_sparse_checkout)

        # Ensure planning repo is on the target branch before we start
        # (needed for auto-commits and status tracking inside this command)
        main_repo_root, target_branch = _ensure_target_branch_checked_out(repo_root, mission_slug)

        # Determine which WP to implement
        if request.wp_id:
            normalized_wp_id = _normalize_wp_id(request.wp_id)
        else:
            # Auto-detect first planned WP
            _claimable_preview = _preview_claimable_wp_for_mission(repo_root, mission_slug)
            normalized_wp_id = getattr(_claimable_preview, "wp_id", None)
            if not normalized_wp_id:
                print(f"Error: {_auto_claim_failure_message(_claimable_preview)}")
                raise typer.Exit(1)

        # Find WP file to read dependencies
        wp = _executor.implement_locate_wp(repo_root, mission_slug, normalized_wp_id)

        # FR-001: every --incorporate refusal happens here, before the workspace or the claim.
        sibling = _incorporate_preflight(main_repo_root, mission_slug, normalized_wp_id, incorporate)

        # C-006 charter precondition: check BEFORE any worktree creation or
        # status transition.
        _executor.implement_check_wp_charter_precondition(main_repo_root, wp, normalized_wp_id)

        wp_meta, _ = read_wp_frontmatter(wp.path)

        # Only gate the not-yet-started claim transition (resumes on an
        # already-in-flight WP are never re-gated).
        _executor.implement_check_dependency_gate(main_repo_root, mission_slug, normalized_wp_id, wp_meta)

        (
            feature_dir,
            has_feedback,
            review_feedback_ref,
            review_feedback_file,
            _review_feedback_source,
        ) = _executor.implement_resolve_feedback_and_gate(main_repo_root, mission_slug, normalized_wp_id, wp)

        # FR-008/#1832 (C-IC05): SINGLE resolution path. Resolve the workspace
        # exactly once here, then *consume* that resolved context for the rest
        # of the implement flow (creation + verification) via
        # ``_ensure_workspace_materialized`` — never re-resolve through a second
        # authority that could independently report "no workspace could be
        # resolved" on a verified read-path.
        #
        # Seam-B (WP03, #3128 / FR-005): this is the canonical `agent action
        # implement` WP-execution write site — refuse a claim invoked from a
        # checkout the mission does not own. write_intent gates the
        # checkout-identity refusal (pure reads leave it False).
        workspace = resolve_workspace_for_wp(main_repo_root, mission_slug, normalized_wp_id, write_intent=True)
        status_execution_mode = workspace.status_execution_mode

        # #7159: resolve the dispatch binding BEFORE any lane or claim exists, so a
        # bad --profile / --invocation-id refuses without leaving either behind, and
        # the fresh lane's claim (emitted by the top-level command) records it.
        resolved_binding = _resolve_dispatch_binding(
            model=model,
            profile=profile,
            invocation_id=invocation_id,
            repo_root=main_repo_root,
            mission_id=(
                _mission_id_for_claim(main_repo_root, mission_slug)
                if invocation_id is not None
                else None
            ),
            wp_id=normalized_wp_id,
            action="implement",
        )

        def _create_workspace() -> None:
            # Without --agent the claim keeps the generic placeholder: the frontmatter
            # agent is planned, not proven, and never names the implementer (#6400).
            claim_identity = _executor.implementer_claim_identity(agent, wp_meta.resolved_agent(), resolved_binding) if agent else None
            with dispatched_claim_identity(claim_identity):
                top_level_implement(
                    wp_id=normalized_wp_id,
                    mission=mission_slug,
                    json_output=False,
                    recover=False,
                    acknowledge_not_bulk_edit=request.acknowledge_not_bulk_edit,
                    actor=agent,
                    base=request.base,
                    accepts_no_auto_commit=False,
                )

        # FR-005/#3281 (C-006): a retry over an already-materialized lane
        # worktree re-enters the allocator's idempotent reuse-path self-heal
        # instead of the prior bare `workspace.exists: return` short-circuit.
        from specify_cli.lanes.implement_support import reenter_lane_self_heal

        def _reenter_self_heal() -> None:
            # #6753 / FL1 (D3) on the DISPATCHED path: an already-materialized
            # LANE cannot be re-parented, and the allocator's own reuse-route
            # refusal is never reached from here because #3281 replaces the
            # create call with this self-heal. Without this guard the operator's
            # explicit --base would be accepted and silently dropped -- the
            # exact no-op the allocator's reuse route exists to prevent.
            #
            # A checkout-root resolution (repo_root / owned_checkout) has no
            # parent to choose, so it must keep the top-level command's FR-007
            # behaviour: say the flag was ignored and proceed, never refuse
            # (blocking a legitimate action there is the #2017 failure mode).
            if request.base is not None:
                if not workspace.runs_in_checkout_root:
                    from specify_cli.lanes.worktree_allocator import UnhonorableBaseError

                    print(f"Error: {UnhonorableBaseError(route='reuse', wp_id=normalized_wp_id, base=request.base)}")
                    print(
                        f"Lane {normalized_wp_id} already has a workspace, so it cannot be re-parented onto {request.base!r}. "
                        "Drop --base to resume it as it is, or discard the lane and re-cut it from the base: "
                        f"git worktree remove {workspace.worktree_path} && git branch -D {workspace.branch_name}, "
                        f"then re-run with --base {request.base!r}."
                    )
                    raise typer.Exit(1)
                print("Warning: --base is ignored for repository-root planning work")
            reenter_lane_self_heal(main_repo_root, mission_slug, normalized_wp_id)
            # #6650/#3946 (F-78): the third claim path (``agent action
            # implement`` over an existing lane worktree) must land on the
            # SAME shared context refresh the native implement reuse arm and
            # the orchestrator's start-implementation already run, so a later
            # WP claimed into a reused lane does not leave the context
            # pointing at the lane's first WP (ACTIVE_WP_CONTEXT_STALE).
            from specify_cli.core.dependency_graph import parse_wp_dependencies
            from specify_cli.lanes.implement_support import refresh_reused_lane_context

            refresh_reused_lane_context(
                main_repo_root,
                mission_slug,
                workspace.lane_id,
                normalized_wp_id,
                parse_wp_dependencies(wp.path),
            )

        # #5459: a repo-root lane (every single_branch WP) executes in the
        # repository root checkout, which always exists, so it never reaches
        # ``_create_workspace``. Run the shared claim seam here instead, before
        # any status event: the write-checkout refusals, then the claim base.
        _executor.enter_checkout_claim_lock(claim_stack, main_repo_root, mission_slug, workspace)
        _guard_repo_root_claim(main_repo_root, mission_slug, normalized_wp_id, workspace)

        _ensure_workspace_materialized(workspace, normalized_wp_id, _create_workspace, _reenter_self_heal)
        workspace_path = workspace.worktree_path
        _executor.warn_shared_workspace_writers(main_repo_root, mission_slug, normalized_wp_id, workspace, agent)

        # Seam C-005 (#3281/FR-007): the claim-ancestry gate runs HERE --
        # POST-materialize (after the self-heal above re-runs the planning-
        # commit + dependency-tip merges), keyed on the MERGED tip, BEFORE any
        # claim status event is emitted below. Never move this above
        # ``_ensure_workspace_materialized`` (or before it in the call
        # sequence) -- evaluating ancestry against a pre-merge HEAD deadlocks
        # an already-approved same-mission dependency that simply has not
        # been merged into this lane's worktree yet.
        from specify_cli.lanes.implement_support import (
            AncestryNotEstablishedError,
            ExecutionModeDriftError,
            resolve_claim_ancestry_gate,
        )

        # The predicate's dependency-status lookup reads the STATUS event log,
        # which is a DIFFERENT surface than the PRIMARY ``feature_dir`` above
        # (WORK_PACKAGE_TASK) for coord-topology missions -- reuse the same
        # coord-aware resolver ``implement_claim_transition`` below consults.
        status_feature_dir = _canonical_status_feature_dir(main_repo_root, mission_slug)
        # #3763: a failure of the gate's recheck self-heal surfaces as the
        # structured ANCESTRY_NOT_ESTABLISHED envelope (exit 1 with the error
        # code rendered), never as a raw traceback out of ``implement``.
        try:
            ancestry = resolve_claim_ancestry_gate(
                main_repo_root, mission_slug, status_feature_dir, normalized_wp_id, workspace_path
            )
        except (AncestryNotEstablishedError, ExecutionModeDriftError) as exc:
            print(f"Error: {exc.error_code}: {exc}")
            raise typer.Exit(1) from exc
        if not ancestry.ok:
            print(
                f"Error: cannot claim {normalized_wp_id}: ancestry could not be "
                f"established after self-heal for: {', '.join(ancestry.missing_refs)}"
            )
            raise typer.Exit(1)
        if ancestry.code_lanes_deferred_to is not None:
            from specify_cli.workspace.context import MISSION_BRANCH_CHECKOUT_KIND, mission_branch_label

            if workspace.resolution_kind == MISSION_BRANCH_CHECKOUT_KIND:
                # #7860 (FR-002): a default Mission's planning lane writes on its Mission branch.
                print(
                    "Planning work package: code dependency lanes are not merged into "
                    f"{mission_branch_label(workspace.branch_name)}, checked out in {workspace_path}; "
                    f"they reach {ancestry.code_lanes_deferred_to} through `spec-kitty consolidate` (#5296)."
                )
            else:
                print(
                    "Planning work package: code dependency lanes are not merged into the repository root "
                    f"checkout on the target branch; they reach {ancestry.code_lanes_deferred_to} "
                    "through `spec-kitty consolidate` (#5296)."
                )

        subtask_ids = [str(item) for item in wp_meta.subtasks if isinstance(item, str)]
        subtask_cmd = " ".join(subtask_ids) if subtask_ids else "<subtask-ids>"

        claim_result = _executor.implement_claim_transition(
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
            operator_force_note=request.note,
        )
        wp = claim_result.wp
        wp_slug = claim_result.wp_slug
        incorporation = _run_incorporation(main_repo_root, mission_slug, normalized_wp_id, workspace, sibling)

        # Fix-mode detection: if the WP was rejected and has review-cycle
        # artifacts, generate a focused fix-mode prompt instead of the full
        # WP prompt. The fix-prompt completely replaces the full WP prompt
        # (not appended to it).
        fix_prompt_file = _executor.implement_try_render_fix_mode_prompt(
            fix_mode_active=claim_result.fix_mode_active,
            feature_dir=feature_dir,
            wp_slug=wp_slug,
            review_feedback_ref=review_feedback_ref,
            review_feedback_file=review_feedback_file,
            workspace_path=workspace_path,
            mission_slug=mission_slug,
            normalized_wp_id=normalized_wp_id,
            repo_root=repo_root,
        )
        if fix_prompt_file is not None:
            _exit_if_incorporate_conflict(incorporation)
            return

        # Detect mission type and get deliverables_path for research missions.
        mission_type, deliverables_path = _executor.implement_resolve_mission_type(repo_root, mission_slug)

        # #6062: baseline capture is NOT run here. A claim must return promptly
        # after materializing the lane worktree and moving the WP to ``doing``;
        # running the project's test suite synchronously on the claim path is
        # what wedged ``agent action implement`` (and made it hold a lock scoped
        # to the ``for_review`` transition). The baseline is now captured lazily,
        # capture-if-missing, on the ``in_progress -> for_review`` edge where the
        # gate consumes it (``tasks_move_task_gates._mt_capture_baseline_if_missing``).

        prompt_lines = _executor.build_implement_prompt_lines(
            normalized_wp_id=normalized_wp_id,
            wp=wp,
            workspace=workspace,
            workspace_path=workspace_path,
            wp_agent_assignment=claim_result.wp_agent_assignment,
            repo_root=repo_root,
            mission_slug=mission_slug,
            target_branch=target_branch,
            subtask_cmd=subtask_cmd,
            has_feedback=has_feedback,
            review_feedback_ref=review_feedback_ref,
            review_feedback_file=review_feedback_file,
            mission_type=mission_type,
            deliverables_path=deliverables_path,
            owned=None,  # owned is None until owned-mode implement/review is unblocked (#6321 forward-readiness)
        )

        _executor.implement_finalize_and_print(
            prompt_lines=prompt_lines,
            mission_slug=mission_slug,
            normalized_wp_id=normalized_wp_id,
            repo_root=repo_root,
            workspace=workspace,
            workspace_path=workspace_path,
            has_feedback=has_feedback,
            review_feedback_ref=review_feedback_ref,
            mission_type=mission_type,
            deliverables_path=deliverables_path,
            subtask_cmd=subtask_cmd,
        )
        _exit_if_incorporate_conflict(incorporation)

    except typer.Exit:
        with contextlib.suppress(Exception):
            _print_commit_summary(command_name="implement")
        raise
    except IncorporateRefused as e:
        with contextlib.suppress(Exception):
            _print_commit_summary(command_name="implement")
        print(f"Error: {e.code}: {e.message}")
        raise typer.Exit(1) from e
    except FeatureStatusLockTimeoutError as e:
        # A claim lock held past its bound is retryable and has its own code, like the orchestrator API.
        with contextlib.suppress(Exception):
            _print_commit_summary(command_name="implement")
        print(f"Error: {e.error_code}: {e}. Another writer holds the lock; retry the claim.")
        raise typer.Exit(1)
    except Exception as e:
        # WP06 T029: surface any partial commit summary before exiting,
        # so operators see what got recorded vs. refused.
        with contextlib.suppress(Exception):
            _print_commit_summary(command_name="implement")
        print(f"Error: {e}")
        raise typer.Exit(1)
    finally:
        claim_stack.close()

    # WP06 T029: terminal commit summary for the implement command.
    _print_commit_summary(command_name="implement")


def _resolve_review_context(
    workspace_path: Path,
    repo_root: Path,
    mission_slug: str,
    wp_id: str,
    owned_files: list[str],
) -> dict:
    """Resolve git branch and base context for review prompts.

    Determines the WP's branch name, its base branch (what it was branched
    from), and the number of commits unique to this WP so reviewers know
    exactly what to diff against instead of guessing.

    Strategy:
    1. Get actual branch name from the worktree.
    2. Read canonical mission/lane branch state from workspace context and
       lanes.json.
    3. Use that state directly for review diffs; do not reconstruct branch
       names from slug strings.

    *owned_files* is the work package's declaration, read by the caller through
    :func:`wp_owned_files` (the canonical frontmatter reader).
    """
    ctx: dict = {
        "branch_name": "unknown",
        "base_branch": "unknown",
        "mission_branch": "unknown",
        "lane_branch": "unknown",
        "base_ref": "unknown",
        "commit_count": 0,
    }

    if not workspace_path.exists():
        return ctx

    workspace = resolve_workspace_for_wp(repo_root, mission_slug, wp_id)
    # WP04 / T017 / FR-002: lanes.json is LANE_STATE (PRIMARY-partition) — use its truthful kind so a
    # future LANE_STATE re-partition does not silently misroute.
    _lanes_dir = _resolve_workflow_read_dir(
        repo_root=repo_root,
        mission_slug=mission_slug,
        kind=MissionArtifactKind.LANE_STATE,
    )
    lanes_manifest = None
    try:
        from specify_cli.lanes.persistence import read_lanes_json

        lanes_manifest = read_lanes_json(_lanes_dir)
    except Exception:
        lanes_manifest = None

    mission_branch = "unknown"
    if lanes_manifest is not None and lanes_manifest.mission_branch:
        mission_branch = lanes_manifest.mission_branch
    elif workspace.context is not None and workspace.context.base_branch:
        mission_branch = workspace.context.base_branch
    ctx["mission_branch"] = mission_branch

    # No owned checkout to pass: review() refuses --owned-checkout up front (_refuse_owned_action).
    if workspace.resolution_kind == "repo_root":
        return _executor.review_context_for_repo_root_workspace(
            repo_root=repo_root, mission_slug=mission_slug, wp_id=wp_id, owned_files=owned_files, owned=None, ctx=ctx
        )

    return _executor.review_context_for_worktree_branch(
        repo_root=repo_root,
        mission_slug=mission_slug,
        wp_id=wp_id,
        workspace_path=workspace_path,
        owned_files=owned_files,
        owned=None,
        ctx=ctx,
    )


def _find_first_for_review_wp(repo_root: Path, mission_slug: str) -> str | None:
    """Find the first WP file with lane: "for_review".

    Args:
        repo_root: Repository root path
        mission_slug: Feature slug

    Returns:
        WP ID of first for_review task, or None if not found
    """
    # WP04 / T017 / FR-002: tasks/ reads route through the planning seam
    # (WORK_PACKAGE_TASK → PRIMARY) so coord-topology missions find tasks/ on
    # the primary checkout, not the STATUS-only coord husk.
    # resolve_planning_read_dir is cwd-invariant for PRIMARY-partition kinds:
    # primary_feature_dir_for_mission anchors on get_main_repo_root(repo_root),
    # so cwd / walk-up / repo_root all resolve the same primary dir — the
    # multi-branch walk was vestigial after WP04.
    # The STATUS leg uses PlacementSeam.read_dir(STATUS_STATE) so events come
    # from the authoritative coord surface under coord topology (C-001).
    tasks_dir = (
        _resolve_workflow_read_dir(
            repo_root=repo_root,
            mission_slug=mission_slug,
            kind=MissionArtifactKind.WORK_PACKAGE_TASK,
        )
        / "tasks"
    )

    if not tasks_dir.exists():
        return None

    # Find all WP files
    wp_files = sorted(tasks_dir.glob("WP*.md"))

    # Load lanes from canonical event log (lane is event-log-only).
    # WP04: status events stay on the coord-aware resolver so coord-topology
    # missions read the authoritative event log, not the primary decoy (C-001).
    _status_feature_dir = _resolve_workflow_read_dir(
        repo_root=repo_root,
        mission_slug=mission_slug,
        kind=MissionArtifactKind.STATUS_STATE,
    )
    _fr_events = []
    try:
        from specify_cli.status import read_events as _fr_read_events
        from specify_cli.status import reduce as _fr_reduce

        _fr_events = _fr_read_events(_status_feature_dir)
        _fr_snapshot = _fr_reduce(_fr_events) if _fr_events else None
        _fr_lanes: dict = {}
        if _fr_snapshot:
            for _fr_wp_id, _fr_state in _fr_snapshot.work_packages.items():
                _fr_lanes[_fr_wp_id] = Lane(_fr_state.get("lane", Lane.PLANNED))
    except Exception:
        _fr_lanes = {}

    def _is_review_claimed(_wp_id: str) -> bool:
        for _event in reversed(_fr_events):
            if getattr(_event, "wp_id", None) == _wp_id:
                return bool(
                    _event.to_lane == Lane.IN_REVIEW  # new canonical shape
                    or (
                        _event.to_lane == Lane.IN_PROGRESS  # legacy shape
                        and _event.review_ref == "action-review-claim"
                    )
                )
        return False

    for wp_file in wp_files:
        content = wp_file.read_text(encoding="utf-8-sig")
        frontmatter, _, _ = split_frontmatter(content)
        wp_id = extract_scalar(frontmatter, "work_package_id")
        if wp_id and _fr_lanes.get(wp_id, Lane.PLANNED) == Lane.FOR_REVIEW:
            return wp_id

    for wp_file in wp_files:
        content = wp_file.read_text(encoding="utf-8-sig")
        frontmatter, _, _ = split_frontmatter(content)
        wp_id = extract_scalar(frontmatter, "work_package_id")
        if wp_id and _fr_lanes.get(wp_id, Lane.PLANNED) in {Lane.IN_PROGRESS, Lane.IN_REVIEW} and _is_review_claimed(wp_id):
            return wp_id

    return None


def _refuse_review_lane(message: str) -> typer.Exit:
    """Print a lane-freshness refusal (rich-escaped, #4163) and return the ``Exit(1)`` to raise."""
    from rich.markup import escape

    from specify_cli.cli.console import console

    console.print(f"[red]{escape(message)}[/red]")
    return typer.Exit(1)


class _LockRefusal(NamedTuple):
    """A refusal to move a review lane over its review lock: the text, and whether it is a ``REVIEW_LOCK_*`` one (printed unwrapped)."""

    text: str
    is_review_lock_code: bool


def _foreign_review_lock_message(workspace: ResolvedWorkspace, main_repo_root: Path, agent: str | None) -> _LockRefusal | None:
    """Refusal for a committed, unreadable or foreign live review lock in *workspace*; ``None`` when it is free to move."""
    from specify_cli.review.lock import ReviewLock, ReviewLockReadError, review_lock_raced_refusal

    if not workspace.exists:
        return None
    try:
        lock = ReviewLock.load(Path(workspace.worktree_path))
    except ReviewLockReadError as exc:
        # Fail closed: a lock that read as corrupt is never "free to move",
        # even if a second read (racing a writer) would succeed.
        text = _review_lock_refusal_message(workspace, main_repo_root, None) or review_lock_raced_refusal(exc.path)
        return _LockRefusal(text, True)
    if lock is None or lock.is_stale() or lock.agent == (agent or "unknown"):
        return None
    return _LockRefusal(
        f"Refusing to update the lane: {workspace.worktree_path} has an active review by agent '{lock.agent}' "
        f"on {lock.wp_id} (PID {lock.pid}). Wait for it to finish, then re-run.",
        False,
    )


def _review_checkout_ref(workspace: ResolvedWorkspace, main_repo_root: Path, start_point: str | None) -> str | None:
    """The ref :func:`_create_review_worktree` would check out for a missing workspace (``None`` when it exists)."""
    if workspace.exists or not workspace.branch_name:
        return None
    # Same probe as ``_create_review_worktree``, so both name the same ref.
    if _git_capture(["git", "rev-parse", "--verify", workspace.branch_name], main_repo_root).returncode == 0:
        return workspace.branch_name
    return start_point or "HEAD"


def _review_lock_refusal_message(
    workspace: ResolvedWorkspace, main_repo_root: Path, start_point: str | None, *, claimed: bool = False
) -> str | None:
    """``REVIEW_LOCK_COMMITTED`` / ``REVIEW_LOCK_UNREADABLE`` refusal text for the lock this review would acquire, or ``None`` (#6386).

    A husk is skipped: it holds no checkout to read, and its own refusal names it.
    """
    from specify_cli.review.lock import review_lock_refusal

    if workspace.is_husk:
        return None
    return review_lock_refusal(
        Path(workspace.worktree_path),
        exists=workspace.exists,
        repo_root=main_repo_root,
        checkout_ref=_review_checkout_ref(workspace, main_repo_root, start_point),
        branch=workspace.branch_name,
        claimed=claimed,
    )


def _refuse_review_lock(message: str) -> typer.Exit:
    """Print a ``REVIEW_LOCK_*`` refusal unwrapped, so its paths and commands copy intact; return the ``Exit(1)``."""
    from rich.markup import escape

    from specify_cli.cli.console import console

    console.print(f"[red]{escape(message)}[/red]", soft_wrap=True)
    return typer.Exit(1)


def _lane_ff_target(main_repo_root: Path, branch: str, action: ReviewLaneAction) -> tuple[str, str]:
    """``(local_sha, remote_sha)`` once the remote tip provably descends from the local lane, else a refusal.

    ``action.remote_sha`` is what ``ls-remote`` listed BEFORE the fetch: under a
    concurrent force-push it can be absent locally or no longer descend from the
    local lane. :func:`advance_branch_ref` would refuse a non-descendant with a
    generic non-fast-forward error; this guard maps a missing or unknown remote sha
    (and a non-descendant) to the ``ORIGIN_LANE_DIVERGED`` refusal instead, so the
    lane is never advanced to it unchecked (fail closed).
    """
    from specify_cli.git.origin_freshness import ORIGIN_LANE_DIVERGED

    remote_ref = (action.remote_ref or "").removeprefix("refs/remotes/")
    local = _git_capture(["git", "rev-parse", "--verify", f"refs/heads/{branch}"], main_repo_root)
    remote_sha = action.remote_sha
    local_sha = local.stdout.strip() if local.returncode == 0 else ""
    present = bool(remote_sha) and _git_capture(["git", "cat-file", "-e", f"{remote_sha}^{{commit}}"], main_repo_root).returncode == 0
    descends = present and bool(local_sha) and _git_capture(["git", "merge-base", "--is-ancestor", local_sha, str(remote_sha)], main_repo_root).returncode == 0
    if not (present and descends and remote_sha):
        raise _LaneDiverged(f"{ORIGIN_LANE_DIVERGED}: {branch} cannot be fast-forwarded to {remote_ref} (the remote changed while it was read)")
    return local_sha, remote_sha


class _LaneDiverged(Exception):
    """A lane cannot be fast-forwarded to the remote tip; the message is the refusal headline."""


def _lane_diverged_outcome(branch: str, action: ReviewLaneAction, headline: str) -> None:
    """Refuse a diverged lane (exit 1), or, when the environment opts out, warn and keep the local lane."""
    from specify_cli.git.origin_freshness import OriginCheckMode, lane_diverged_text, resolve_origin_check_mode, review_warning_text

    setting = resolve_origin_check_mode(None)
    if setting.mode is OriginCheckMode.WARN:
        print(f"Warning: {review_warning_text(headline, setting)}; reviewing the last-known {branch}.")
        return
    raise _refuse_review_lane(lane_diverged_text(headline, action.verdict.remote, branch))


def _fast_forward_review_lane(workspace: ResolvedWorkspace, main_repo_root: Path, branch: str, action: ReviewLaneAction, agent: str | None) -> None:
    """Move the strictly-behind local lane to the remote tip, or refuse (exit 1) before any lock or status change."""
    from specify_cli.git.origin_freshness import ORIGIN_LANE_DIVERGED
    from specify_cli.git.ref_advance import RefAdvanceDirtyWorktreeError, RefAdvanceError, RefAdvanceNonFastForwardError, RefResyncError, advance_branch_ref
    from specify_cli.lanes.lane_tip import record_tip

    try:
        local_sha, remote_sha = _lane_ff_target(main_repo_root, branch, action)
    except _LaneDiverged as exc:
        _lane_diverged_outcome(branch, action, str(exc))
        return
    lock_refusal = _foreign_review_lock_message(workspace, main_repo_root, agent)
    if lock_refusal is not None:
        raise _refuse_review_lock(lock_refusal.text) if lock_refusal.is_review_lock_code else _refuse_review_lane(lock_refusal.text)
    try:
        advance_branch_ref(main_repo_root, branch, remote_sha, expected_old_sha=local_sha)
    except RefAdvanceDirtyWorktreeError as exc:
        raise _refuse_review_lane(f"{exc}\n  Then re-run the review.") from exc
    except RefAdvanceNonFastForwardError as exc:
        _lane_diverged_outcome(branch, action, f"{ORIGIN_LANE_DIVERGED}: {exc}")
        return
    except RefResyncError as exc:
        # The ref write succeeded (it is ours); only a checkout resync failed.
        record_tip(main_repo_root, branch, remote_sha)
        raise _refuse_review_lane(
            f"{branch} was advanced to the remote tip, but a checkout could not be resynced: {exc}\n"
            "  Fix that checkout (for example `git -C <worktree> reset --hard HEAD` once it holds no work you need), then re-run the review."
        ) from exc
    except RefAdvanceError as exc:
        raise _refuse_review_lane(f"Could not update {branch} (it changed while it was being updated): {exc}") from exc
    record_tip(main_repo_root, branch, remote_sha)
    count = _git_capture(["git", "rev-list", "--count", f"{local_sha}..{remote_sha}"], main_repo_root).stdout.strip() or "?"
    remote_ref = (action.remote_ref or "").removeprefix("refs/remotes/")
    noun = "commit" if count == "1" else "commits"
    print(f"Updated {branch} from {remote_ref} ({count} {noun})")


def _reconcile_review_lane(workspace: ResolvedWorkspace, main_repo_root: Path, wp_id: str, agent: str | None) -> str | None:
    """Bring the WP's lane to the remote's view before review (#5758); return the ref a missing lane is cut from.

    Runs before the bulk-edit gate and the review claim, so a refusal leaves the
    WP status untouched. A workspace that is a checkout root (planning lane,
    ``single_branch``) is skipped: its branch is the status evidence branch.
    """
    from specify_cli.git.origin_freshness import ReviewLaneKind, plan_review_lane, resolve_origin_check_mode

    branch = workspace.branch_name
    if workspace.runs_in_checkout_root or workspace.is_husk or not branch:
        return None
    setting = resolve_origin_check_mode(None)
    if setting.warning:
        print(f"Warning: {setting.warning}")
    action = plan_review_lane(main_repo_root, branch, setting)
    if action.kind is ReviewLaneKind.REFUSE:
        raise _refuse_review_lane(action.message or f"{branch} diverged from its remote")
    if action.kind is ReviewLaneKind.WARN:
        print(f"Warning: {action.message}; reviewing the last-known {branch} ({wp_id}).")
    elif action.kind is ReviewLaneKind.FAST_FORWARD:
        _fast_forward_review_lane(workspace, main_repo_root, branch, action, agent)
    # #7806: the claim's lane sync and the review worktree need a local head; a
    # teammate's clone may hold the lane only as the owning remote's tracking ref.
    _materialize_review_lane(workspace, main_repo_root, wp_id, branch, refreshed=action.kind is ReviewLaneKind.CREATE_FROM)
    if action.kind is ReviewLaneKind.CREATE_FROM and not workspace.exists:
        return action.remote_ref
    return None


def _materialize_review_lane(workspace: ResolvedWorkspace, main_repo_root: Path, wp_id: str, branch: str, *, refreshed: bool) -> None:
    """Create a missing local lane branch from its owning remote's tracking ref, with ``--track`` (#7806).

    A no-op when the lane is already a local head, or when this clone holds no
    tracking ref for it (an ambiguous owner included): nothing is created and the
    claim's lane sync refuses as before (fail-closed). A recorded lane work tip
    the tracking ref does not contain is stranded local work: the review refuses
    with the destroyed-lane refusal instead of cutting the lane from the remote.
    *refreshed* is ``False`` when the origin check did not refresh the ref (off,
    unreachable, ambiguous), so the creation prints a not-refreshed warning.
    """
    from kernel.git.tracking_branch import ensure_local_tracking_branch, is_local_head, owning_tracking_ref
    from specify_cli.lanes.lane_tip import read_tip
    from specify_cli.lanes.worktree_allocator import DestroyedLaneError

    if is_local_head(main_repo_root, branch):
        return
    start = owning_tracking_ref(main_repo_root, branch)
    if start is None:
        return
    tip = read_tip(main_repo_root, branch)
    if tip is not None and _git_capture(["git", "merge-base", "--is-ancestor", tip, start], main_repo_root).returncode != 0:
        refusal = DestroyedLaneError(
            lane_id=workspace.lane_id or branch,
            wp_id=wp_id,
            branch_name=branch,
            tip_sha=tip,
            rerun_command=f"spec-kitty agent action review {wp_id}",
        )
        raise _refuse_review_lane(f"{refusal.error_code}: {refusal}")
    shown = start.removeprefix("refs/remotes/")
    if not refreshed:
        print(f"Warning: {shown} was not refreshed from the remote; creating {branch} from it as last fetched.")
    if ensure_local_tracking_branch(main_repo_root, branch):
        print(f"Created {branch} from {shown} (tracking).")


def _git_capture(args: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
    """Run ``git`` with captured, replace-decoded text output; never raises on a non-zero exit."""
    return subprocess.run(args, cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)


def _create_review_worktree(
    workspace: ResolvedWorkspace,
    main_repo_root: Path,
    wp_id: str,
    *,
    start_point: str | None,
) -> None:
    """Create the review worktree for *workspace*, or exit 1 with the rendered reason.

    An existing local branch is checked out as is. A missing branch is created
    with ``-b``; *start_point* (a ref) is where it is cut from, ``None`` meaning
    the current HEAD. The checkout comes from the one lane-checkout helper
    (Mission WP09, FR-021), so it is attached, hooked and shows no Mission
    status files (FR-040).
    """
    from specify_cli.lanes.lane_checkout import (
        LaneCheckoutError,
        LaneCheckoutRequest,
        LaneCheckoutRoute,
        open_lane_checkout,
        resolve_lane_mission_dir_name,
    )

    workspace_path = workspace.worktree_path
    branch_name = workspace.branch_name
    if branch_name is None:
        print(f"Error: cannot create review workspace {workspace_path} for {wp_id}: resolved workspace has no branch name.")
        raise typer.Exit(1)
    branch_exists = _git_capture(["git", "rev-parse", "--verify", f"refs/heads/{branch_name}"], main_repo_root).returncode == 0
    create_from = None if branch_exists else (start_point or "HEAD")
    try:
        open_lane_checkout(
            LaneCheckoutRequest(
                repo_root=main_repo_root,
                mission_slug=workspace.mission_slug,
                mission_dir_name=resolve_lane_mission_dir_name(main_repo_root, workspace.mission_slug),
                lane_id=workspace.lane_id,
                branch=branch_name,
                worktree_path=workspace_path,
                create_branch_from=create_from,
                route=LaneCheckoutRoute.REVIEW,
            )
        )
    except LaneCheckoutError as exc:
        print(f"Error: could not create review workspace {workspace_path} for {wp_id}: {exc}")
        raise typer.Exit(1) from exc

    print(f"✓ Created workspace: {workspace_path}")
    if not workspace.exists:
        print(f"Error: workspace creation reported success but {workspace_path} is not a git worktree.")
        raise typer.Exit(1)
    if start_point is not None and not branch_exists:
        print(f"Created review workspace from {start_point.removeprefix('refs/remotes/')}")


def _prepare_review_workspace(
    workspace: ResolvedWorkspace,
    main_repo_root: Path,
    wp_id: str,
    agent: str | None,
    *,
    create_from: str | None = None,
) -> ResolvedWorkspace:
    """Validate/create the review workspace, then acquire review isolation.

    ``create_from`` is the remote-tracking ref a missing lane branch is cut from
    (:func:`_reconcile_review_lane`, #5758); ``None`` cuts it from HEAD.

    Order is load-bearing (#1833 AC-D2): ``ReviewLock`` persists its lock file
    INSIDE the workspace (``.spec-kitty/review-lock.json``), so acquiring it
    before the worktree exists used to mint a husk directory. The workspace
    existence/creation block must succeed first; only then is the lock
    acquired, and a failed ``git worktree add`` is a hard error (not a
    warning), leaving no lock behind.
    """
    workspace_path = workspace.worktree_path

    # A husk (directory without a .git entry) is absent-but-blocked: never
    # silently recreate a worktree on top of it — that hides the anomaly.
    if workspace.is_husk:
        print(f"Error: {husk_resolution_error(workspace_path)}")
        raise typer.Exit(1)

    if not workspace.exists:
        _create_review_worktree(workspace, main_repo_root, wp_id, start_point=create_from)

    # Concurrent review isolation: acquire review lock or apply env-var
    # isolation — only after the workspace is proven to exist.
    from rich.markup import escape

    from specify_cli.cli.console import console
    from specify_cli.review.lock import LOCK_DIR, ReviewLock, ReviewLockError, ReviewLockReadError, _get_isolation_config, _apply_env_var_isolation

    # #5434/#6386: the review lock lives in the workspace; keep ``.spec-kitty/``
    # in the common-dir exclude so an agent's ``git add -A`` cannot commit it.
    # The lane allocator writes the same entry, but a workspace created here
    # by ``git worktree add`` never passes through it.
    from specify_cli.core.git_ops import exclude_from_git_index

    exclude_from_git_index(main_repo_root, [f"{LOCK_DIR}/"])

    isolation_config = _get_isolation_config(main_repo_root)
    if isolation_config and isolation_config.get("strategy") == "env_var":
        _apply_env_var_isolation(isolation_config, agent or "unknown", wp_id)
    else:
        try:
            ReviewLock.acquire(Path(workspace.worktree_path), wp_id, agent or "unknown")
        except ReviewLockReadError as e:
            # The pre-claim check (#6386) normally refuses first; this covers a
            # lock that turned unreadable in between.
            raise _refuse_review_lock(_review_lock_refusal_message(workspace, main_repo_root, None, claimed=True) or str(e)) from e
        except ReviewLockError as e:
            # #4163: the builtin ``print`` echoed these tags literally, and the
            # lock message carries arbitrary text (agent handles, paths), so it
            # is escaped before it reaches the markup renderer.
            console.print(f"[red]{escape(str(e))}[/red]")
            raise typer.Exit(1) from e

    return workspace


@app.command(name="review")
def review(
    wp_id: Annotated[str | None, typer.Argument(help="Work package ID (e.g., WP01) - auto-detects first for_review if omitted")] = None,
    mission: Annotated[str | None, typer.Option("--mission", help="Mission slug")] = None,
    agent: Annotated[str | None, typer.Option("--agent", help="Agent name (required for auto-move to in_progress)")] = None,
    model: Annotated[str | None, typer.Option("--model", help=_MODEL_OPT_HELP)] = None,
    profile: Annotated[str | None, typer.Option("--profile", help=_PROFILE_OPT_HELP)] = None,
    invocation_id: Annotated[str | None, typer.Option("--invocation-id", help=_INVOCATION_ID_OPT_HELP)] = None,
    owned_checkout: Annotated[
        Path | None,
        owned_checkout_option(
            help=(
                "Not yet supported. Refused: owned checkouts use 'spec-kitty next "
                "--owned-checkout' and 'spec-kitty agent tasks move-task --owned-checkout' instead."
            )
        ),
    ] = None,
) -> None:
    """Display work package prompt with review instructions.

    This command outputs the full work package prompt (including any review
    feedback from previous reviews) so agents can review the implementation.

    Automatically moves WP from for_review to in_review (requires --agent to track who is reviewing).

    Examples:
        spec-kitty agent action review WP01 --agent claude
        spec-kitty agent action review wp02 --agent codex
        spec-kitty agent action review --agent gemini  # auto-detects first for_review WP
    """
    # WP09 T047 (FR-018, US6): refuse before ANY side effect -- must precede
    # even the receipt reset below.
    if owned_checkout is not None:
        _refuse_owned_action(owned_checkout, mission, action="review")

    # T010: the raw CLI-option surface, unresolved.
    request = ReviewRequest(wp_id=wp_id, mission=mission, agent=agent)

    # WP06 T029: reset the commit-receipt accumulator for this invocation.
    _reset_workflow_receipts()
    try:
        # Get repo root and feature slug
        repo_root = locate_project_root()
        if repo_root is None:
            print("Error: Could not locate project root")
            raise typer.Exit(1)

        mission_slug = _find_mission_slug(explicit_mission=request.mission, repo_root=repo_root)

        # Ensure planning repo is on the target branch before we start
        # (needed for auto-commits and status tracking inside this command)
        main_repo_root, target_branch = _ensure_target_branch_checked_out(repo_root, mission_slug)

        # #5936: review records a review claim, so it is a coordination writer.
        # In a teammate's clone the coordination branch is only a remote-tracking
        # ref and its worktree is absent, so every status read below (the
        # for_review auto-detection included) would find no canonical status.
        # Materialize the surface first, through the same seam the write uses: a
        # no-op for flat and already-materialized Missions, and a refusal when
        # this clone holds no ref for the branch at all.
        from specify_cli.coordination.surface_resolver import materialize_coord_surface_for_write

        materialize_coord_surface_for_write(main_repo_root, mission_slug)

        # Determine which WP to review
        if request.wp_id:
            normalized_wp_id = _normalize_wp_id(request.wp_id)
        else:
            # Auto-detect first for_review WP
            normalized_wp_id = _find_first_for_review_wp(repo_root, mission_slug)
            if not normalized_wp_id:
                print("Error: No work packages ready for review. Specify a WP ID explicitly.")
                raise typer.Exit(1)

        lane_ctx = _executor.review_resolve_wp_and_lane_gate(repo_root, main_repo_root, mission_slug, normalized_wp_id)
        wp = lane_ctx.wp
        feature_dir = lane_ctx.feature_dir
        current_lane = lane_ctx.current_lane
        review_workspace = lane_ctx.review_workspace
        status_execution_mode = lane_ctx.status_execution_mode

        # #5758: the lane is brought to the remote's view BEFORE the bulk-edit
        # gate judges it and before the review claim, so a refusal leaves the
        # WP status untouched.
        review_create_from = _reconcile_review_lane(review_workspace, main_repo_root, normalized_wp_id, agent)

        # Bulk edit occurrence classification + per-file diff compliance gate (FR-006/7/8).
        _executor.review_enforce_bulk_edit_gate(
            feature_dir=feature_dir,
            main_repo_root=main_repo_root,
            mission_slug=mission_slug,
            wp_id=normalized_wp_id,
        )

        # #6386: inspect the lock this review will acquire BEFORE the claim, so a
        # committed or unreadable one is refused with nothing mutated (a re-run is safe).
        lock_refusal = _review_lock_refusal_message(review_workspace, main_repo_root, review_create_from)
        if lock_refusal is not None:
            raise _refuse_review_lock(lock_refusal)

        resolved_binding = _resolve_dispatch_binding(
            model=model,
            profile=profile,
            invocation_id=invocation_id,
            repo_root=main_repo_root,
            mission_id=(
                _mission_id_for_claim(main_repo_root, mission_slug)
                if invocation_id is not None
                else None
            ),
            wp_id=normalized_wp_id,
            action="review",
        )

        wp = _executor.review_claim_transition(
            wp=wp,
            feature_dir=feature_dir,
            current_lane=current_lane,
            agent=agent,
            main_repo_root=main_repo_root,
            mission_slug=mission_slug,
            normalized_wp_id=normalized_wp_id,
            target_branch=target_branch,
            status_execution_mode=status_execution_mode,
            repo_root=repo_root,
            resolved_binding=resolved_binding,
        )

        workspace = resolve_workspace_for_wp(main_repo_root, mission_slug, normalized_wp_id)
        workspace = _prepare_review_workspace(workspace, main_repo_root, normalized_wp_id, agent, create_from=review_create_from)
        workspace_path = workspace.worktree_path
        _executor.warn_shared_workspace_writers(main_repo_root, mission_slug, normalized_wp_id, workspace, agent)

        # Resolve git context (branch name, base branch, commit count)
        review_ctx = _resolve_review_context(workspace_path, main_repo_root, mission_slug, normalized_wp_id, wp_owned_files(wp.path))

        dependents_warning = _executor.review_compute_dependents_warning(repo_root, mission_slug, normalized_wp_id)

        # WP03 (#833): resolve the agent identity 4-tuple so the review prompt
        # surfaces model / profile_id / role rather than silently dropping them.
        try:
            _review_wp_meta, _ = read_wp_frontmatter(wp.path)
            _review_agent_assignment = _review_wp_meta.resolved_agent()
        except Exception as _agent_err:
            logger.warning("Could not resolve agent identity for review prompt: %s", _agent_err)
            _review_agent_assignment = None

        # WP08 (coord-artifact-single-home-01M3V4BE, T044 binding correction):
        # review-cycle sub-artifact WRITE (mkdir) now routes through the
        # SAME write-side resolver the real rejection writer
        # (``create_rejected_review_cycle``) uses --
        # ``_review_cycle_write_location`` (``PlacementSeam.write_dir``,
        # REVIEW_CYCLE) -- never the hand-joined ``WORK_PACKAGE_TASK`` read
        # dir. Routing through the stale PRIMARY-anchored join would restart
        # cycle numbering at 1 and create an empty PRIMARY dir on every
        # review once the write seam's single-home flip ships (review-cycle
        # artifacts now live ONLY under the coordination worktree for a
        # coordination-routed Mission).
        from specify_cli.review.cycle import (
            _review_cycle_read_candidate_dirs,
            _review_cycle_write_dir,
            _review_cycle_write_location,
        )

        wp_slug = wp.path.stem
        write_location = _review_cycle_write_location(main_repo_root, mission_slug)
        sub_artifact_dir = _review_cycle_write_dir(write_location, wp_slug)
        sub_artifact_dir.mkdir(parents=True, exist_ok=True)
        # #3243: the advertised feedback path is numbered by the SAME
        # max(parsed)+1 authority the rejection writer allocates the
        # ``review-cycle-N.md`` artifact with
        # (``next_review_feedback_source_path`` -> ``ReviewCycleArtifact.
        # next_cycle_number``) — never a count of files present, which
        # diverges from the allocation on any numbering gap and silently
        # mis-numbers the printed rejection command. An unparseable sibling
        # makes the derivation refuse: fail closed HERE, with the repair
        # message, rather than printing a rejection command the writer would
        # refuse after the reviewer has already authored feedback into it
        # (the #3430 "printed command not runnable as printed" shape).
        try:
            # #5194: number across every surface a reader consults, like the allocator.
            # No owned checkout to pass: review() refuses --owned-checkout up front (_refuse_owned_action).
            review_feedback_path = next_review_feedback_source_path(
                sub_artifact_dir, _review_cycle_read_candidate_dirs(main_repo_root, mission_slug, wp_slug)
            )
        except ValueError as cycle_err:
            print(
                "Error: cannot determine the next review-cycle number for "
                f"{normalized_wp_id}: {cycle_err}\n"
                f"Note: {normalized_wp_id} is already claimed for review "
                "(in_review); remove or rename the unparseable sibling file "
                "named above, then re-run this same review command to resume."
            )
            raise typer.Exit(1)

        prompt_lines = _executor.build_review_prompt_lines(
            normalized_wp_id=normalized_wp_id,
            wp=wp,
            workspace=workspace,
            workspace_path=workspace_path,
            review_agent_assignment=_review_agent_assignment,
            repo_root=repo_root,
            mission_slug=mission_slug,
            target_branch=target_branch,
            dependents_warning=dependents_warning,
            review_ctx=review_ctx,
            main_repo_root=main_repo_root,
            review_feedback_path=review_feedback_path,
            owned=None,  # owned is None until owned-mode implement/review is unblocked (#6321 forward-readiness)
        )

        _executor.review_finalize_and_print(
            prompt_lines=prompt_lines,
            main_repo_root=main_repo_root,
            mission_slug=mission_slug,
            normalized_wp_id=normalized_wp_id,
            workspace=workspace,
            workspace_path=workspace_path,
            review_ctx=review_ctx,
            target_branch=target_branch,
            dependents_warning=dependents_warning,
            review_feedback_path=review_feedback_path,
        )

    except typer.Exit:
        with contextlib.suppress(Exception):
            _print_commit_summary(command_name="review")
        raise
    except Exception as e:
        with contextlib.suppress(Exception):
            _print_commit_summary(command_name="review")
        print(f"Error: {e}")
        raise typer.Exit(1)

    # WP06 T029: terminal commit summary for the review command.
    _print_commit_summary(command_name="review")
