"""Review-verdict and review-readiness validation, plus the issue-matrix re-export.

WP06 (#2058): cohesive seam extracted from the ``tasks`` god-module. These
helpers parse and validate review-side state: the latest review-cycle
verdict, the self-review fallback option guard, the stale/stalled review
status annotations, and the ``move-task → for_review/approved/done``
readiness validation.

The issue-matrix approval-blocker family (``_issue_matrix_approval_blocker``
and its helpers) moved to :mod:`specify_cli.tasks.issue_matrix_approval`
(#5222, F4) -- a domain home, since ``policy.merge_gates`` reuses the SAME
terminal-verdict rule and importing a private name from this CLI seam was a
policy -> CLI layer inversion. Re-exported here (self-import) so every
existing ``from ...tasks_parsing_validation import
_issue_matrix_approval_blocker`` call site (``tasks.py``,
``tasks_move_task.py``) is unaffected byte-for-byte.

Import direction is one-way (INV-2): this module may import from
``tasks_outline`` / ``tasks_materialization`` / ``tasks_dependency_graph``
(seam↔seam is allowed) but MUST
NOT import from ``tasks`` (the god-module re-exports these names back for
existing call sites).

Collaborators that live in ``tasks.py`` and that tests monkeypatch on the
``tasks`` namespace (``get_main_repo_root``, ``get_mission_type``,
``get_feature_target_branch``, ``resolve_workspace_for_wp``, and the
``tasks``-resident git helpers) are *injected* into
:func:`_validate_ready_for_review` by the thin ``tasks.py`` wrapper rather
than imported here. This keeps the existing patch contracts byte-for-byte
without re-importing the god-module.
"""

from __future__ import annotations

import logging
import shlex
import subprocess
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from kernel.git import StatusEntry, status_entries
from kernel.clock import UTC, datetime, now_utc, parse_iso
from pathlib import Path
from typing import TYPE_CHECKING, Any, Protocol

if TYPE_CHECKING:
    from mission_runtime import OwnedCheckout
    from specify_cli.workspace.context import ResolvedWorkspace

from specify_cli.cli.commands._commit_recipes import safe_commit_recipe
from specify_cli.cli.commands._git_remedies import restore_recipe
from specify_cli.cli.commands.agent.tasks_dependency_graph import (
    _count_behind_commits_outside_planning_artifacts,
    _lane_refresh_lines,
    _lane_syncs_from,
)
from specify_cli.core.constants import (
    KITTY_SPECS_DIR,
    MISSION_TYPE_RESEARCH,
)
from specify_cli.lanes._git import lane_has_commit_beyond_base
from specify_cli.lanes.lane_specs_hygiene import LaneArtifactHome, carried_to_home, present_at, resolve_lane_artifact_home
from specify_cli.meta_keys import TOPOLOGY_SOURCE_KEY, TopologySource
from specify_cli.review.dirty_classifier import status_entry_paths
from specify_cli.status import (
    Lane,
    ReviewResultLookup,
    StatusEvent,
    event_sourced_review_result,
    is_changes_requested,
    review_result_from_state,
    to_artifact_verdict,
)
from specify_cli.status import is_dossier_snapshot as _is_dossier_snapshot

logger = logging.getLogger(__name__)

# Known verdict values from the review-cycle schema.
# Unknown values warn but do NOT block (backward compatibility).
_VALID_VERDICTS: frozenset[str] = frozenset({"approved", "approved_after_orchestrator_fix", "arbiter_override", "rejected"})

# ---------------------------------------------------------------------------
# Issue-matrix approval rule (#5222, F4): moved to a domain home under
# ``specify_cli.tasks`` so ``policy.merge_gates`` (which reuses this SAME
# terminal-verdict lever) imports a policy -> domain edge instead of reaching
# up into this CLI ``agent`` command tree for a private name. Re-exported
# here (self-import) so ``tasks.py`` / ``tasks_move_task.py`` -- and every
# other existing ``from ...tasks_parsing_validation import
# _issue_matrix_approval_blocker`` call site -- are unaffected byte-for-byte.
# See :mod:`specify_cli.tasks.issue_matrix_approval` for the implementation.
# ---------------------------------------------------------------------------
from specify_cli.tasks.issue_matrix_approval import (  # noqa: E402
    SPEC_MD_FILENAME as SPEC_MD_FILENAME,
    _issue_matrix_approval_blocker as _issue_matrix_approval_blocker,
    _issue_matrix_diagnostic_lines as _issue_matrix_diagnostic_lines,
    _issue_matrix_error_prefix as _issue_matrix_error_prefix,
    _issue_matrix_evaluation as _issue_matrix_evaluation,
    _issue_matrix_in_mission_rows as _issue_matrix_in_mission_rows,
    _issue_matrix_row_issues as _issue_matrix_row_issues,
)

# ---------------------------------------------------------------------------
# Self-review fallback option guard (verbatim move from tasks.py, WP06/T022)
# ---------------------------------------------------------------------------


def _self_review_fallback_option_error(
    *,
    enabled: bool,
    target_lane: str,
    force: bool,
    intended_reviewer: str | None,
    failure_reason: str | None,
) -> str | None:
    """Validate explicit self-review fallback metadata before approval."""
    from specify_cli.status import resolve_lane_alias

    if not enabled:
        if intended_reviewer or failure_reason:
            return "--intended-reviewer/--reviewer-failure-reason require --self-review-fallback."
        return None

    if resolve_lane_alias(target_lane) not in (Lane.APPROVED, Lane.DONE):
        return "--self-review-fallback is only valid when approving or marking done."
    if not force:
        return "--self-review-fallback requires --force so force_count records the independence override."
    if not (intended_reviewer or "").strip():
        return "--self-review-fallback requires --intended-reviewer <agent>."
    if not (failure_reason or "").strip():
        return "--self-review-fallback requires --reviewer-failure-reason <reason>."
    return None


# ---------------------------------------------------------------------------
# Review-cycle verdict + status-flag helpers (verbatim move, WP06/T022)
# ---------------------------------------------------------------------------
#
# WP05 (verdict-seam-write-unification-01KZ9Q35, FR-003) retired
# ``_get_latest_review_cycle_verdict`` (the frontmatter verdict reader) along
# with its two now-dead private helpers, ``_review_cycle_number`` (the
# review-cycle-filename sort key) and ``_review_artifact_dir_for_wp`` (the
# tasks_dir-anchored artifact-dir resolver) -- neither has any remaining
# caller anywhere in this repository once the verdict reader they existed to
# support is gone.


def _latest_status_event_time(events: list[StatusEvent], wp_id: str) -> datetime | None:
    """Return the latest parsed event time for a WP."""
    latest: datetime | None = None
    for event in events:
        if event.wp_id != wp_id or not event.at:
            continue
        try:
            parsed = parse_iso(event.at)
        except ValueError:
            continue
        parsed = parsed.replace(tzinfo=UTC) if parsed.tzinfo is None else parsed.astimezone(UTC)
        if latest is None or parsed > latest:
            latest = parsed
    return latest


def _review_lookup(wp_id: str, feature_dir: Path | None, wp_states: Mapping[str, Mapping[str, Any]] | None) -> ReviewResultLookup:
    """The WP's event-sourced verdict: from an already-reduced snapshot when given, else read off *feature_dir*.

    ``wp_states`` is ``snapshot.work_packages`` of a reader that reduced the log
    through the status read door (``agent tasks status``, #7335), so a
    ref-sourced surface needs no directory.
    """
    if wp_states is not None:
        state = wp_states.get(wp_id)
        return ReviewResultLookup(slot_present=False, result=None) if state is None else review_result_from_state(state)
    if feature_dir is None:
        raise ValueError("a review verdict lookup needs feature_dir or wp_states")
    return event_sourced_review_result(feature_dir, wp_id)


def _apply_wp_review_verdict_flag(
    wp: dict[str, object],
    *,
    wp_id: str,
    stale_verdicts: list[dict[str, object]],
    feature_dir: Path | None = None,
    wp_states: Mapping[str, Mapping[str, Any]] | None = None,
) -> None:
    """Annotate a single terminal-lane WP row with its event-sourced verdict
    (FR-004/T024 -- repointed off ``review-cycle-N.md`` frontmatter onto
    :func:`~specify_cli.status.event_sourced_review_result`, the WP05 collapse).

    T064/FR-012: a damaged event-log ``review_result`` slot is folded into the
    SAME ``stale_verdicts`` channel this module already returns (a
    ``"damaged": True`` entry), rather than a new return slot -- this keeps
    the 2-tuple return shape callers outside this WP's owned surface
    (``tasks_status_cmd.py``) already unpack unchanged. **Absent** (no slot at
    all -- an un-migrated mission, or a WP that never exited ``in_review``) is
    NOT damage and raises no warning at all (mirrors the retired reader's
    "no artifact yet" case).
    """
    lookup = _review_lookup(wp_id, feature_dir, wp_states)
    if not lookup.slot_present or lookup.cleared_without_verdict:
        # Absent, or cleared by a verdict-less review exit (#5446): no damage.
        return
    if lookup.result is None:
        # refuse (FR-012): the event log recorded a verdict transition for
        # this WP but the ``review_result`` slot itself is damaged/malformed
        # -- distinguishable from "no verdict at all" purely by
        # ``slot_present``.
        damaged_warning: dict[str, object] = {
            "wp_id": wp_id,
            "artifact": None,
            "verdict": None,
            "damaged": True,
        }
        stale_verdicts.append(damaged_warning)
        wp["_damaged_verdict"] = True
        wp["damaged_review_artifact"] = damaged_warning
        return
    if is_changes_requested(lookup.result.verdict):
        stale_warning: dict[str, object] = {
            "wp_id": wp_id,
            "artifact": lookup.result.reference,
            "verdict": to_artifact_verdict(lookup.result.verdict),
        }
        stale_verdicts.append(stale_warning)
        wp["_stale_verdict"] = True
        wp["stale_review_artifact"] = stale_warning


def _apply_review_status_flags(
    work_packages: list[dict[str, object]],
    *,
    events: list[StatusEvent],
    stall_threshold_minutes: int,
    feature_dir: Path | None = None,
    wp_states: Mapping[str, Mapping[str, Any]] | None = None,
) -> tuple[list[dict[str, object]], list[dict[str, object]]]:
    """Annotate status rows with stale verdict, damaged verdict, and
    stalled-review warnings.

    The verdicts come from ``wp_states`` (``snapshot.work_packages`` of the
    caller's reduction of the status read door's surface; ``agent tasks status``,
    #7335) or, without it, from ``feature_dir``, the STATUS_STATE-authoritative
    mission dir -- WP05 (verdict-seam-write-unification-01KZ9Q35) repointed this
    off a ``tasks_dir``-anchored ``review-cycle-N.md`` frontmatter glob
    (:func:`_apply_wp_review_verdict_flag`).
    """
    stale_verdicts: list[dict[str, object]] = []
    stalled_wps: list[dict[str, object]] = []
    now = now_utc()

    for wp in work_packages:
        wp_id = wp.get("id")
        if not isinstance(wp_id, str) or not wp_id:
            continue

        lane = wp.get("lane")
        if lane in (Lane.APPROVED, Lane.DONE):
            _apply_wp_review_verdict_flag(wp, wp_id=wp_id, feature_dir=feature_dir, wp_states=wp_states, stale_verdicts=stale_verdicts)

        if lane == Lane.IN_REVIEW:
            last_event_time = _latest_status_event_time(events, wp_id)
            if last_event_time is None:
                continue
            age_minutes = int((now - last_event_time).total_seconds() / 60)
            if age_minutes > stall_threshold_minutes:
                stall_label = f"STALLED — no move-task in {age_minutes}m"
                stall_warning: dict[str, object] = {
                    "wp_id": wp_id,
                    "age_minutes": age_minutes,
                    "threshold_minutes": stall_threshold_minutes,
                }
                stalled_wps.append(stall_warning)
                wp["_stall_label"] = stall_label
                wp["review_stall"] = stall_warning

    return stale_verdicts, stalled_wps


# ---------------------------------------------------------------------------
# Review-readiness validation (WP06/T023): the ~348-LOC god-function
# ``_validate_ready_for_review`` decomposed into named, behavior-preserving
# sub-validators, each maxCC <= 15. Validation order, every gate, every error
# string, and the (bool, list[str]) return shape are preserved exactly.
# ---------------------------------------------------------------------------


class LaneSpecsDiffUnreadableError(RuntimeError):
    """The lane's kitty-specs/ merge-base diff could not be read (guard fails closed)."""


class _ConsoleLike(Protocol):
    # Positional ``print`` only — the validators render with
    # ``console.print(message)`` and never pass keyword options. A ``**kwargs``
    # protocol method is structurally UNsatisfiable by ``rich.console.Console``
    # (whose ``print`` exposes named keyword options, not ``**kwargs``), so the
    # narrow positional shape is what lets the real ``Console`` conform.
    def print(self, *values: object) -> None: ...


def _attribute_blocking_entry(paths: tuple[str, ...], wp_id: str, mission_slug: str, blocking_set: set[str]) -> str:
    """Return the honest attribution phrase for one blocking dirty entry.

    *paths* is a single-element tuple for an ordinary add/modify/delete
    porcelain line, or the ``(old, new)`` pair for a rename-form line
    (PR-FRESH-001) -- checked in that order so a rename into the moving WP's
    own directory is still reported as ``owned by {wp_id}`` even when the
    *old* side belongs to someone else, never hiding that the moving WP
    itself owns a side of the entry.

    *blocking_set* is the same blocking-path set ``classify_dirty_paths``
    already computed for this call (PR-FRESH2-001): ownership is derived
    ONLY from the side(s) that are themselves members of that set, never
    from a side ``_is_benign`` already exempted. Without this filter, a
    benign-exempted side (self-bookkeeping churn such as ``meta.json``, or
    any WP's flat ``tasks/WPxx-*.md`` task file) that merely happens to sit
    under the moving WP's own directory could resolve to ``wp_id`` via
    ``owning_wp_for_path`` alone and mislabel an entry that actually blocks
    for a wholly different (genuinely unattributable) reason — diverging
    from ``classify_dirty_paths``'s own blocking/benign partition, exactly
    what spec.md's Key Entities section forbids.

    FR-001/002/003 already route any path owned by a *different* WP into
    ``benign`` (see dirty_classifier.classify_dirty_paths), so a blocking
    entry's determined owner, for each blocking-side path, is always either
    the moving WP itself (its own residue) or "not attributable" — never a
    different, specific WP. See spec.md FR-005 / User Story 2.
    """
    from specify_cli.review.dirty_classifier import owning_wp_for_path

    for path in paths:
        if path not in blocking_set:
            continue
        if owning_wp_for_path(path, mission_slug) == wp_id:
            return f"owned by {wp_id}"
    return "not attributable to a specific work package"


def _validate_research_artifacts(
    *,
    main_repo_root: Path,
    feature_dir: Path,
    mission_slug: str,
    wp_id: str,
    mission_type: str,
    target_lane: str,
    console: _ConsoleLike,
    json_output: bool = False,
) -> list[str] | None:
    """Check 1: uncommitted planning artifacts in the planning repo (all missions).

    Returns ``None`` when this gate passes (no blocking dirty files), otherwise
    a populated ``guidance`` list that the caller returns as the failure result.
    Mutates nothing outside its local ``guidance`` accumulator.

    ``json_output`` is the caller's ``--json`` flag: the benign-dirty-files
    note is a human aside, so it is skipped under ``--json`` (#6651). It is
    the only line this gate prints, and ``console`` is stdout, where under
    ``--json`` it would land ahead of the JSON document.
    """
    # Guard (FR-013): a failed probe must not read as "nothing dirty", so a
    # GitCommandError propagates and the move is refused, never waved through.
    # No ``--untracked-files`` flag, as before: the repository's own
    # ``status.showUntrackedFiles`` decides.
    dirty = status_entries(main_repo_root, pathspecs=[str(feature_dir)], untracked=None)
    if not dirty:
        return None

    # Use the dirty classifier to partition paths into blocking vs. benign.
    # Benign paths (status artifacts, other WPs' task files, metadata) are
    # expected during concurrent multi-agent work and must NOT block handoff.
    from specify_cli.review.dirty_classifier import classify_dirty_paths, status_entry_paths

    # Each item pairs one status entry's display line with the path(s) it names.
    # A rename entry (PR-FRESH-001) carries TWO typed paths (source and
    # destination) and must be judged on BOTH: it blocks if EITHER side would
    # block for the moving WP, and is benign only when BOTH sides are. The
    # typed entry hands the classifier each path on its own, so a rename never
    # presents a composite string to a single-path classifier/regex, and a file
    # literally named ``a -> b`` is one path.
    entries: list[tuple[str, tuple[str, ...]]] = []
    for entry in dirty:
        paths = status_entry_paths(entry)
        # EXCLUDE policy (C-006): dossier snapshot writes are derived,
        # ephemeral, and recomputable; they must never self-block a
        # transition. Drop them before classification so they cannot
        # leak into the blocking bucket via a path that bypasses
        # ``.gitignore``.
        if all(_is_dossier_snapshot(path) for path in paths):
            continue
        entries.append((entry.display(), paths))

    flat_paths = [path for _line, paths in entries for path in paths]
    blocking, _benign = classify_dirty_paths(
        dirty_paths=flat_paths,
        wp_id=wp_id,
        mission_slug=mission_slug,
    )
    blocking_set = set(blocking)
    blocking_entries = [(line, paths) for line, paths in entries if blocking_set & set(paths)]

    if len(entries) > len(blocking_entries) and not json_output:
        # Log info only — benign dirty files/entries do not block review handoff.
        # Human mode only: under --json stdout carries the JSON document alone (#6651).
        benign_entry_count = len(entries) - len(blocking_entries)
        console.print(f"[dim]Note: {benign_entry_count} unrelated dirty file(s) ignored (not owned by {wp_id})[/dim]")

    if not blocking_entries:
        return None

    guidance: list[str] = []
    guidance.append(f"Blocking: {len(blocking_entries)} uncommitted file(s):")
    guidance.append("")
    guidance.append("Modified files in kitty-specs/:")
    for line, paths in blocking_entries[:5]:
        attribution = _attribute_blocking_entry(paths, wp_id, mission_slug, blocking_set)
        guidance.append(f"  {line} ({attribution})")
    if len(blocking_entries) > 5:
        guidance.append(f"  ... and {len(blocking_entries) - 5} more")
    guidance.append("")
    guidance.append(f"Commit these files before moving to {target_lane}.")
    guidance.append(f"  cd {main_repo_root}")
    _research_message = f"research({wp_id}): <describe your research outputs>"
    _docs_message = f"docs({wp_id}): <describe your changes>"
    _commit_message = _research_message if mission_type == MISSION_TYPE_RESEARCH else _docs_message
    # FR-018 (WP03 review cycle 1, #1): name --to-branch, resolved from
    # main_repo_root's own checked-out branch (the planning-artifact
    # destination) -- one extra git call on this error-guidance path is
    # acceptable.
    from specify_cli.core.git_ops import get_current_branch as _get_branch_for_research

    _research_branch = _get_branch_for_research(main_repo_root)
    guidance.append(f"  {safe_commit_recipe([f'kitty-specs/{mission_slug}/'], _commit_message, _research_branch)}")
    guidance.append("")
    guidance.append(f"Then retry: spec-kitty agent tasks move-task {wp_id} --to {target_lane}")
    return guidance


def _resolve_worktree_path(
    *,
    main_repo_root: Path,
    mission_slug: str,
    workspace: ResolvedWorkspace | None,
) -> Path:
    """Return the lane worktree path, reproducing the legacy lane-a fallback."""
    if workspace is None:
        from specify_cli.lanes.branch_naming import worktree_path as _seam_worktree_path

        # Lane naming is keyed on the creation input alone (WP07, FR-002/PD-1);
        # ``Path(...)`` is a narrow coercion: the cross-module ``specify_cli.*``
        # imports are ``follow_imports = skip`` under mypy --strict, so the
        # seam's already-``Path`` return is otherwise inferred as ``Any``.
        return Path(_seam_worktree_path(main_repo_root, mission_slug, lane_id="lane-a"))
    return Path(workspace.worktree_path)


def _check_worktree_health(worktree_path: Path, wp_id: str, target_lane: str) -> list[str] | None:
    """Husk / toplevel / detached-HEAD / in-progress-operation guards.

    Returns ``None`` when the worktree is healthy, otherwise a populated
    ``guidance`` list. Order is load-bearing (#1833): the ``.git``-marker check
    runs BEFORE any git invocation so a husk directory never causes git to walk
    up into the primary repo.
    """
    from specify_cli.workspace.context import husk_resolution_error, verify_workspace_toplevel

    guidance: list[str] = []
    if not (worktree_path / ".git").exists():
        guidance.append(str(husk_resolution_error(worktree_path)))
        return guidance

    # Last-line defense (R4): the resolved path must be the toplevel
    # of its own working tree before any other git call runs there.
    toplevel_error = verify_workspace_toplevel(worktree_path)
    if toplevel_error is not None:
        guidance.append(str(toplevel_error))
        return guidance

    # Check for detached HEAD before other git status checks
    from specify_cli.core.git_ops import get_current_branch as _get_branch

    wt_branch = _get_branch(worktree_path)
    if wt_branch is None:
        guidance.append("Detached HEAD detected in worktree!")
        guidance.append("")
        guidance.append("Please reattach to a branch before review:")
        guidance.append(f"  cd {worktree_path}")
        guidance.append("  git checkout <your-branch>")
        guidance.append("")
        guidance.append(f"Then retry: spec-kitty agent tasks move-task {wp_id} --to {target_lane}")
        return guidance

    # Check for in-progress git operations (merge/rebase/cherry-pick)
    in_progress = []
    state_checks = {
        "MERGE_HEAD": "merge",
        "REBASE_HEAD": "rebase",
        "CHERRY_PICK_HEAD": "cherry-pick",
    }
    for ref, label in state_checks.items():
        state_result = subprocess.run(
            ["git", "rev-parse", "-q", "--verify", ref], cwd=worktree_path, capture_output=True, text=True, encoding="utf-8", errors="replace", check=False
        )
        if state_result.returncode == 0:
            in_progress.append(label)

    if in_progress:
        guidance.append("In-progress git operation detected in worktree!")
        guidance.append("")
        guidance.append(f"Active operation(s): {', '.join(in_progress)}")
        guidance.append("")
        guidance.append("Resolve or abort before review:")
        guidance.append(f"  cd {worktree_path}")
        guidance.append("  git status")
        guidance.append("  git merge --abort   # if merge")
        guidance.append("  git rebase --abort  # if rebase")
        guidance.append("  git cherry-pick --abort  # if cherry-pick")
        guidance.append("")
        guidance.append(f"Then retry: spec-kitty agent tasks move-task {wp_id} --to {target_lane}")
        return guidance

    return None


def _check_branch_currency(
    *,
    worktree_path: Path,
    check_branch: str,
    mission_slug: str,
    wp_id: str,
    target_lane: str,
    behind_commits_touch_only_planning_artifacts: Callable[[Path, str, str], bool],
    lane_syncs_from_check_branch: Callable[[], bool] = lambda: False,
) -> list[str] | None:
    """Block when the lane worktree is behind its base by non-planning commits."""
    result = subprocess.run(
        ["git", "rev-list", "--count", f"HEAD..{check_branch}"],
        cwd=worktree_path,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    behind_count = 0
    if result.returncode == 0 and result.stdout.strip():
        try:
            behind_count = int(result.stdout.strip())
        except ValueError:
            behind_count = 0

    # Allow status/planning-only commits to avoid repeated rebase friction.
    if behind_count > 0 and not behind_commits_touch_only_planning_artifacts(
        worktree_path,
        check_branch,
        mission_slug,
    ):
        # #3940: report source divergence, not the raw commit count — the
        # behind set on a missions-family branch is dominated by orchestrator
        # ledger commits (kitty-specs/ + .kittify/) that are not divergence.
        non_ledger_count = _count_behind_commits_outside_planning_artifacts(
            worktree_path,
            check_branch,
            behind_count,
        )
        guidance: list[str] = []
        guidance.append(f"{check_branch} branch has new commits not in this worktree!")
        guidance.append("")
        guidance.append(
            f"Your branch is behind {check_branch} by {behind_count} commit(s) "
            f"({non_ledger_count} non-ledger commit(s) touching files outside "
            "kitty-specs/ and .kittify/)."
        )
        guidance.extend(_lane_refresh_lines(worktree_path, check_branch, mission_slug, wp_id, target_lane, syncs_from_check_branch=lane_syncs_from_check_branch()))
        return guidance
    return None


#: How many left-out paths a refusal lists before it summarises the rest.
_LEFT_OUT_LISTING_LIMIT = 10


@dataclass(frozen=True)
class LaneFilesLeftUncommitted:
    """The lane files the ``for_review`` auto-commit did not take (#7876).

    The auto-commit stages a work package's ``owned_files`` only. Every other dirty
    file stays on disk, and the uncommitted-changes guard below refuses the move and
    says how to settle each one.
    """

    wp_id: str
    #: Repository-relative paths, sorted.
    paths: tuple[str, ...] = ()
    #: Why the auto-commit left them, as one sentence.
    reason: str = ""
    #: The work package's task file (``kitty-specs/<mission>/tasks/<WP>-<slug>.md``), whose frontmatter ``owned_files`` decides the scope.
    task_file: str = ""
    #: ``kitty-specs/<other>/`` files of another Mission changed in this lane, sorted.
    other_mission_specs: tuple[str, ...] = ()


def _listed(paths: Sequence[str]) -> list[str]:
    """One indented line per path, summarising past :data:`_LEFT_OUT_LISTING_LIMIT`."""
    lines = [f"  {path}" for path in paths[:_LEFT_OUT_LISTING_LIMIT]]
    if len(paths) > _LEFT_OUT_LISTING_LIMIT:
        lines.append(f"  ... and {len(paths) - _LEFT_OUT_LISTING_LIMIT} more")
    return lines


def _entry_is_left_out(entry: StatusEntry, left_out: frozenset[str]) -> bool:
    """True when every path of *entry* is a left-out file, or an untracked directory that holds one."""

    def _covered(path: str) -> bool:
        if path.endswith("/"):
            return any(candidate.startswith(path) for candidate in left_out)
        return path in left_out

    return all(_covered(path) for path in status_entry_paths(entry))


def _left_out_guidance(left_out: LaneFilesLeftUncommitted, *, worktree_path: Path, branch: str | None) -> list[str]:
    """What the auto-commit left, why, and the three ways out (#7876)."""
    count = len(left_out.paths)
    guidance = [f"Not committed: {count} file{'' if count == 1 else 's'} the for_review auto-commit left in place. {left_out.reason}"]
    guidance.extend(_listed(left_out.paths))
    named = list(left_out.paths) if count <= _LEFT_OUT_LISTING_LIMIT else ["<path>", "..."]
    recipe = safe_commit_recipe([shlex.quote(path) for path in named], f"feat({left_out.wp_id}): <describe the change>", branch)
    ignore_recipe = safe_commit_recipe([".gitignore"], f"chore({left_out.wp_id}): ignore generated files", branch)
    guidance.extend(
        [
            "",
            f"Settle each file in {worktree_path}:",
            "  - It is not part of this work: delete it, or undo an edit to a tracked file with `git checkout -- <path>`.",
            "  - It is a new local or generated file: add a pattern for it to .gitignore, then commit .gitignore alone"
            " (.gitignore does not apply to a tracked file's edit):",
            f"      {ignore_recipe}",
            "  - It is part of this work: commit it deliberately (the commit guard warns that it is outside the work package's owned_files):",
            f"      {recipe}",
        ]
    )
    where = left_out.task_file or f"kitty-specs/<mission>/tasks/{left_out.wp_id}-<slug>.md"
    guidance.append(f"  - It belongs to {left_out.wp_id}: declare it in the `owned_files` frontmatter list of {where}, then retry.")
    return guidance


def _other_mission_specs_guidance(paths: Sequence[str], *, worktree_path: Path) -> list[str]:
    """Another Mission's ``kitty-specs/`` files changed in this lane: undo them here, or commit them in that Mission."""
    count = len(paths)
    return [
        f"Not committed: {count} file{'' if count == 1 else 's'} of another Mission's kitty-specs/, which no lane of this Mission may commit:",
        *_listed(paths),
        f"In {worktree_path}, undo each change: `git checkout -- <path>` for an edit, or delete a file that is new here.",
        "To keep a change, make it in that Mission's own checkout and commit it there; it is not part of this work package.",
    ]


def _check_uncommitted_worktree_changes(
    *,
    worktree_path: Path,
    wp_id: str,
    target_lane: str,
    filter_runtime_state_paths: Callable[[Sequence[StatusEntry]], Sequence[StatusEntry]],
    left_out: LaneFilesLeftUncommitted | None = None,
) -> list[str] | None:
    """Block when the worktree has genuine uncommitted implementation work.

    *left_out* names the files a ``for_review`` auto-commit declined to take; they get their
    own remedy, and the generic "commit your work" recipe is printed only for what remains.
    """
    # Guard (FR-013): a failed probe propagates (GitCommandError) rather than
    # reading as a clean worktree. No ``--untracked-files`` flag, as before.
    status = status_entries(worktree_path, untracked=None)
    # FR-015 / C-003: strip spec-kitty's own runtime-state files (e.g.
    # .spec-kitty/review-lock.json written by the review tooling, or
    # .kittify/ merge metadata) before deciding whether the worktree
    # has genuine uncommitted implementation work. The deny-list is a
    # fixed, named tuple (no patterns) so paths outside it still reach
    # the blocking branch and surface as "Uncommitted implementation
    # changes in worktree!" (C-004).
    uncommitted_in_worktree = filter_runtime_state_paths(status)
    if not uncommitted_in_worktree:
        return None

    staged_lines = []
    unstaged_lines = []
    for entry in uncommitted_in_worktree:
        if entry.is_untracked:
            unstaged_lines.append(entry.display())
            continue
        if entry.index != " ":
            staged_lines.append(entry.display())
        if entry.worktree != " ":
            unstaged_lines.append(entry.display())

    guidance: list[str] = []
    if staged_lines and not unstaged_lines:
        guidance.append("Staged but uncommitted changes in worktree!")
    elif staged_lines and unstaged_lines:
        guidance.append("Staged and unstaged changes in worktree!")
    else:
        guidance.append("Uncommitted implementation changes in worktree!")
    guidance.append("")
    guidance.append("Modified files:")
    for entry in uncommitted_in_worktree[:5]:
        guidance.append(f"  {entry.display()}")
    guidance.append("")
    # FR-018 (WP03 review cycle 1, #1): name --to-branch, resolved from
    # worktree_path's own checked-out branch.
    from specify_cli.core.git_ops import get_current_branch as _get_branch_for_deliverable

    _deliverable_branch = _get_branch_for_deliverable(worktree_path)
    only_left_out = False
    if left_out is not None and (left_out.paths or left_out.other_mission_specs):
        if left_out.paths:
            guidance.extend(_left_out_guidance(left_out, worktree_path=worktree_path, branch=_deliverable_branch))
            guidance.append("")
        if left_out.other_mission_specs:
            guidance.extend(_other_mission_specs_guidance(left_out.other_mission_specs, worktree_path=worktree_path))
            guidance.append("")
        left_out_set = frozenset(left_out.paths) | frozenset(left_out.other_mission_specs)
        only_left_out = all(_entry_is_left_out(entry, left_out_set) for entry in uncommitted_in_worktree)
    if not only_left_out:
        guidance.append("Commit your work first:")
        guidance.append(f"  cd {worktree_path}")
        _deliverable_recipe = safe_commit_recipe(
            ["<deliverable-path-1>", "<deliverable-path-2>", "..."], f"feat({wp_id}): <describe implementation>", _deliverable_branch
        )
        guidance.append(f"  {_deliverable_recipe}")
        guidance.append("")
    guidance.append(f"Then retry: spec-kitty agent tasks move-task {wp_id} --to {target_lane}")
    return guidance


def _check_implementation_commit_present(
    *,
    worktree_path: Path,
    check_branch: str,
    wp_id: str,
    target_lane: str,
) -> list[str] | None:
    """Block when the lane branch has no commit beyond its base."""
    # Check if branch has commits beyond base (use actual base, not target).
    # Shared with the orchestrator-api for_review gate so both enforce the
    # same "an implementation commit exists" rule.
    if lane_has_commit_beyond_base(worktree_path, check_branch):
        return None

    guidance: list[str] = []
    guidance.append("No implementation commits on lane branch!")
    guidance.append("")
    guidance.append(f"The worktree exists but has no commits beyond {check_branch}.")
    guidance.append("Either:")
    guidance.append("  1. Commit your implementation work to the worktree")
    guidance.append("  2. Or verify work is complete (use --force if nothing to commit)")
    guidance.append("")
    guidance.append(f"  cd {worktree_path}")
    # FR-018 (WP03 review cycle 1, #1): name --to-branch, resolved from
    # worktree_path's own checked-out branch.
    from specify_cli.core.git_ops import get_current_branch as _get_branch_for_commit_present

    _no_commit_branch = _get_branch_for_commit_present(worktree_path)
    _deliverable_recipe = safe_commit_recipe(
        ["<deliverable-path-1>", "<deliverable-path-2>", "..."], f"feat({wp_id}): <describe implementation>", _no_commit_branch
    )
    guidance.append(f"  {_deliverable_recipe}")
    guidance.append("")
    guidance.append(f"Then retry: spec-kitty agent tasks move-task {wp_id} --to {target_lane}")
    return guidance


def _resolve_planning_branch_for_lane_guard(
    feature_dir: Path,
    *,
    repo_root: Path | None = None,
    mission_slug: str | None = None,
) -> str | None:
    """Resolve the planning branch the lane kitty-specs guard measures against.

    FR-009 / FR-010: reads the planning branch from meta.json — ``planning_base_
    branch`` with precedence, else the meta ``target_branch`` (routed through the
    single ``read_target_branch_from_meta`` authority per FR-008 / #2139). Returns
    ``None`` for legacy missions without meta.json so callers fall back to the
    lane base ref.

    #3271: this ref is now the guard's DELTA base, not just the error-message
    hint. In coord topology a lane legitimately inherits prior missions' committed
    ``kitty-specs/**`` from the base and — via the recorded planning-commit merge
    (ADR 2026-07-29-1 / #2993) — this mission's own planning artifacts. Both are
    ancestors of the planning branch, so diffing the lane against it yields an
    empty delta for that inherited content while still flagging genuine lane-
    authored ``kitty-specs`` edits. The lane's coordination/mission base ref
    (``check_branch``), by contrast, predates the inherited content and produced a
    false positive on every transition.

    FR-061 (#7372): until a ``topology_source: default`` Mission lands, its PRIMARY
    partition (spec, tasks, WP prompts, ``lanes.json``, ``meta.json``) lives on its
    topic branch, and its lanes are cut from that branch. The planning branch the
    guard measures against is then the topic branch, not ``target_branch``, which
    carries none of that content yet. Which branch holds the PRIMARY partition is
    the placement seam's decision (``placement_seam(...).write_target`` on a
    PRIMARY kind), asked when *repo_root* and *mission_slug* are supplied.
    """
    try:
        # FR-007 route: this site was INVISIBLE to the WP07 census, whose raw
        # ``grep "load_meta("`` cannot see an aliased import. Routed onto the
        # one fail-closed reader like every other divergent wrapper. The broad
        # catch below is retained deliberately: it guards the two imports and
        # BOTH readers (pre-existing best-effort contract -- the lane guard must
        # still report contamination when the optional planning-branch metadata
        # is unavailable).
        from specify_cli.core.paths import load_meta_fail_closed as _load_meta_lggrd
        from specify_cli.core.paths import read_target_branch_from_meta as _read_target_branch_lggrd

        _meta = _load_meta_lggrd(feature_dir)
        if _meta:
            _topic = _default_mission_primary_branch(_meta, repo_root, mission_slug)
            if _topic is not None:
                return _topic
            _planning = _meta.get("planning_base_branch")
            if isinstance(_planning, str) and _planning:
                return _planning
            _target: str | None = _read_target_branch_lggrd(feature_dir)
            return _target
    except Exception as _lane_meta_exc:  # noqa: BLE001 - lane guard still reports contamination without optional metadata
        logger.debug("Could not resolve planning_base_branch for lane guard: %s", _lane_meta_exc)
    return None


def _default_mission_primary_branch(meta: dict[str, Any], repo_root: Path | None, mission_slug: str | None) -> str | None:
    """The seam's PRIMARY write ref of a default Mission, or ``None`` for every other Mission (FR-061).

    The ``topology_source`` test only decides whether to ask: the seam alone decides the ref
    (topic branch before the landing, ``target_branch`` after). Asking it for every Mission
    would change the explicit-topology precedence (``planning_base_branch`` first) this guard
    keeps. A seam that cannot resolve yields ``None``, so the caller falls through to that
    precedence rather than to the lane base (the #3271 false positive).
    """
    if repo_root is None or not mission_slug or meta.get(TOPOLOGY_SOURCE_KEY) != TopologySource.DEFAULT.value:
        return None
    from mission_runtime import MissionArtifactKind, placement_seam

    try:
        primary_ref: str = placement_seam(repo_root, mission_slug).write_target(MissionArtifactKind.SPEC).ref
    except Exception as exc:  # noqa: BLE001 - best-effort like the rest of this guard's metadata read
        logger.debug("Could not resolve the default Mission's PRIMARY ref for the lane guard: %s", exc)
        return None
    return primary_ref


def _unreadable_lane_guard_guidance(
    exc: LaneSpecsDiffUnreadableError,
    *,
    guard_base: str,
    from_meta: bool,
    feature_dir: Path,
    retry: str,
) -> list[str]:
    """Refusal text for an unreadable lane-hygiene diff: name the base ref and how to repoint it.

    The usual cause is a base ref with no local branch (``planning_base_branch``
    naming a deleted branch, or the lane's base branch missing locally), so no
    merge-base can be computed. There is no force flag: the operator repoints
    the ref or recreates the branch.
    """
    meta_path = feature_dir / "meta.json"
    if from_meta:
        origin = f"from `planning_base_branch` (or `target_branch`) in {meta_path}"
        repoint = f"or set `planning_base_branch` in {meta_path} to an existing local branch"
    else:
        origin = f"the lane's base branch; {meta_path} names no `planning_base_branch`"
        repoint = f"or add `planning_base_branch` naming an existing local branch to {meta_path}"
    return [
        str(exc),
        "",
        f"Base ref tried: '{guard_base}' ({origin}).",
        f"If '{guard_base}' has no local branch, recreate it (`git branch {guard_base} <commit>`, or `git fetch origin {guard_base}:{guard_base}`), {repoint}.",
        "",
        f"Then retry: {retry}",
    ]


def _check_kitty_specs_contamination(
    *,
    worktree_path: Path,
    check_branch: str,
    feature_dir: Path,
    wp_id: str,
    target_lane: str,
    list_wp_branch_specs_changes_for_guard: Callable[..., list[str]],
    repo_root: Path | None = None,
    mission_slug: str | None = None,
) -> list[str] | None:
    """Block when kitty-specs/ files were committed on the lane branch."""
    # #3271: measure the lane-hygiene delta against the PLANNING branch, not the
    # lane's coordination/mission base ref (``check_branch``). See
    # ``_resolve_planning_branch_for_lane_guard`` for why — inherited base content
    # and the #2993-merged planning artifacts are ancestors of the planning
    # branch, so they no longer false-positive. Legacy missions without meta.json
    # fall back to ``check_branch`` (unchanged behaviour for the flat/legacy case).
    _planning_branch = _resolve_planning_branch_for_lane_guard(feature_dir, repo_root=repo_root, mission_slug=mission_slug)
    _guard_base = _planning_branch or check_branch
    try:
        contamination_files = list_wp_branch_specs_changes_for_guard(
            worktree_path=worktree_path,
            base_branch=_guard_base,
        )
    except LaneSpecsDiffUnreadableError as exc:
        # Fail closed: an unreadable diff must refuse, never read as "no contamination".
        return _unreadable_lane_guard_guidance(
            exc,
            guard_base=_guard_base,
            from_meta=_planning_branch is not None,
            feature_dir=feature_dir,
            retry=f"spec-kitty agent tasks move-task {wp_id} --to {target_lane}",
        )
    home = resolve_lane_artifact_home(repo_root, mission_slug) if repo_root is not None and mission_slug else None
    if home is not None and home.branch != _guard_base and contamination_files:
        # A file already carried to the lane artifact home is preserved there (#5744).
        carried = carried_to_home(worktree_path, contamination_files, home.branch)
        contamination_files = [path for path in contamination_files if path not in carried]
    if not contamination_files:
        return None
    return _lane_specs_refusal(
        contamination_files,
        worktree_path=worktree_path,
        guard_base=_guard_base,
        planning_branch=_planning_branch,
        home=home,
        wp_id=wp_id,
        target_lane=target_lane,
    )


def _lane_specs_refusal(
    files: list[str],
    *,
    worktree_path: Path,
    guard_base: str,
    planning_branch: str | None,
    home: LaneArtifactHome | None,
    wp_id: str,
    target_lane: str,
) -> list[str]:
    """Refusal text whose remedy loses nothing (#5744).

    A file the lane holds is carried to the Mission's lane artifact home (the
    coordination branch, else the planning branch); a copy equal to the home's is not
    counted, so the lane copy may stay. Only a file the lane deleted is restored, from
    the lane's merge-base with the planning branch, which brings it back. The former
    remedy restored every file from that merge-base, which deleted a file the lane
    created and reverted a lane edit (#3931 F-30 follow-up).
    """
    from specify_cli.core.git_ops import get_current_branch
    from specify_cli.core.vcs.git import git_merge_base

    lane_branch = get_current_branch(worktree_path) or "HEAD"
    restore_base = git_merge_base(worktree_path, "HEAD", guard_base)
    deleted = [path for path in files if not present_at(worktree_path, "HEAD", path) and restore_base and present_at(worktree_path, restore_base, path)]
    held = [path for path in files if path not in deleted]

    guidance = ["Committed kitty-specs files on this lane branch:"]
    guidance.extend(f"  {path}" for path in files[:5])
    if len(files) > 5:
        guidance.append(f"  ... and {len(files) - 5} more")
    guidance.append("")
    if home is not None:
        kind = "the coordination branch" if home.is_coordination else "the Mission's planning branch"
        guidance.append(f"{KITTY_SPECS_DIR}/ changes are not allowed on lane branches. They belong on {home.branch} ({kind}).")
    elif planning_branch:
        guidance.append(f"{KITTY_SPECS_DIR}/ changes are not allowed on lane branches. Planning artifacts must live on: {planning_branch}")
        guidance.append(f"To see a file on the planning branch: git show {planning_branch}:{files[0]}")
    else:
        guidance.append(f"{KITTY_SPECS_DIR}/ changes are not allowed on lane branches (planning branch unknown — check {KITTY_SPECS_DIR}/ on the base branch).")
    if held:
        target = home.branch if home is not None else (planning_branch or guard_base)
        guidance.append("")
        guidance.append(f"Keep each file by carrying the lane's change to {target}; nothing is deleted, and the lane copy may stay:")
        if home is not None and home.checkout is not None:
            guidance.append(f"  cd {home.checkout}")
        else:
            guidance.append(f"  cd <a checkout of {target}>   # no checkout holds it; `git worktree add <path> {target}`")
        # A three-way apply of the lane's own change: a newer edit on the home survives, and
        # an overlap stops with conflict markers instead of overwriting either side.
        base = restore_base or f"$(git merge-base {lane_branch} {guard_base})"
        for path in held:
            guidance.append(f"  git diff --binary {base} {shlex.quote(lane_branch)} -- {shlex.quote(path)} | git apply --3way")
        guidance.append(f"  {safe_commit_recipe(held, f'chore({wp_id}): carry lane kitty-specs files', target)}")
        guidance.append("If git apply reports a conflict, resolve it in that file (keep both sides' content), then run the safe-commit line.")
    if deleted:
        guidance.append("")
        guidance.append("Bring back the kitty-specs files this lane deleted:")
        guidance.append(f"  cd {worktree_path}")
        guidance.append(f"  {restore_recipe(deleted, source=restore_base)}")
        guidance.append(f"  {safe_commit_recipe(deleted, 'chore: restore kitty-specs files deleted on the lane', lane_branch)}")
    guidance.append("")
    guidance.append(f"Then retry: spec-kitty agent tasks move-task {wp_id} --to {target_lane}")
    return guidance


def _validate_repo_root_workspace(
    *,
    workspace: ResolvedWorkspace,
    workspace_override: ResolvedWorkspace | None,
    main_repo_root: Path,
    mission_slug: str,
    wp_id: str,
    target_lane: str,
) -> tuple[bool, list[str]]:
    """Readiness verdict for a WP that runs in the repository-root checkout.

    A branchless planning_artifact WP (and an owned checkout, which has its own
    implementation guard) keeps the historic short-circuit. A repo-root WP that
    owns a real branch (single_branch code WP) has no worktree to inspect, so
    the shared claim-base ``for_review`` gate (:mod:`specify_cli.lanes.for_review_gate`,
    the same one ``agent status emit`` and the orchestrator use) decides.
    """
    if workspace_override is not None or str(getattr(target_lane, "value", target_lane)) != "for_review" or getattr(workspace, "branch_name", None) is None:
        return True, []

    from specify_cli.lanes.for_review_gate import evaluate_for_review_gate

    decision = evaluate_for_review_gate(main_repo_root, mission_slug, wp_id)
    if decision.passed:
        return True, []
    return False, [decision.reason]


def _lane_ref_gate_verdict(main_repo_root: Path, mission_slug: str, wp_id: str, target_lane: str) -> tuple[bool, list[str]] | None:
    """Shared ``for_review`` gate verdict for a WP whose lane checkout is absent.

    ``None`` falls through to the caller's success result (not a ``for_review`` move, or the
    gate passes); otherwise ``(False, [reason])``. No dirty-checkout refusal lives here (C-006).
    """
    if str(getattr(target_lane, "value", target_lane)) != "for_review":
        return None

    from specify_cli.lanes.for_review_gate import evaluate_for_review_gate

    decision = evaluate_for_review_gate(main_repo_root, mission_slug, wp_id)
    return None if decision.passed else (False, [decision.reason])


def _validate_worktree_state(
    *,
    repo_root: Path,
    main_repo_root: Path,
    feature_dir: Path,
    mission_slug: str,
    wp_id: str,
    target_lane: str,
    resolve_workspace_for_wp: Callable[[Path, str, str], ResolvedWorkspace],
    get_feature_target_branch: Callable[[Path, str], str],
    review_currency_check_branch: Callable[..., str],
    behind_commits_touch_only_planning_artifacts: Callable[[Path, str, str], bool],
    filter_runtime_state_paths: Callable[[Sequence[StatusEntry]], Sequence[StatusEntry]],
    list_wp_branch_specs_changes_for_guard: Callable[..., list[str]],
    workspace_override: ResolvedWorkspace | None = None,
    review_base_ref: str | None = None,
    check_kitty_specs: bool = True,
    left_out: LaneFilesLeftUncommitted | None = None,
) -> tuple[bool, list[str]] | None:
    """Check 2 (software-dev): worktree currency + commit gates.

    Returns ``None`` to signal "fall through to the final success result"
    (e.g. planning-artifact repo_root WP, or the worktree does not exist).
    Returns ``(True, [])`` for the early repo_root short-circuit, and
    ``(False, guidance)`` for any blocking gate.
    """
    # Planning-artifact WPs run in the repo root and have no separate worktree
    # to validate. We only short-circuit on planning-artifact mode when the
    # canonical resolver succeeds; if the WP has no on-disk markdown file (e.g.
    # in tests that mock surrounding state), fall through to the legacy
    # worktree-existence checks below rather than hard-failing.
    workspace: ResolvedWorkspace | None
    if workspace_override is not None:
        workspace = workspace_override
    else:
        try:
            workspace = resolve_workspace_for_wp(main_repo_root, mission_slug, wp_id)
        except (ValueError, FileNotFoundError):
            # PlanningWorkspaceMissing (PLANNING_CHECKOUT_MISSING, #7860) is deliberately not
            # caught: a Mission branch checked out nowhere fails closed (NFR-002).
            workspace = None

    # A shared checkout (the repository root checkout, or a default Mission's
    # Mission-branch checkout, #7860) has no lane worktree of its own to inspect.
    from specify_cli.workspace.context import is_shared_checkout_kind

    if workspace is not None and is_shared_checkout_kind(workspace.resolution_kind):
        return _validate_repo_root_workspace(
            workspace=workspace,
            workspace_override=workspace_override,
            main_repo_root=main_repo_root,
            mission_slug=mission_slug,
            wp_id=wp_id,
            target_lane=target_lane,
        )

    worktree_path = _resolve_worktree_path(
        main_repo_root=main_repo_root,
        mission_slug=mission_slug,
        workspace=workspace,
    )

    if not worktree_path.exists():
        # S2 (#7278): no lane checkout is not "nothing to check" -- the shared gate reads the lane
        # branch ref from the repository root, so this surface gives the verdict the other two give.
        return _lane_ref_gate_verdict(main_repo_root, mission_slug, wp_id, target_lane)

    health = _check_worktree_health(worktree_path, wp_id, target_lane)
    if health is not None:
        return False, health

    # Check if the lane worktree is behind the branch it is expected to
    # track. In the lane-only model this is usually the mission branch.
    target_branch = get_feature_target_branch(repo_root, mission_slug)

    check_branch = review_base_ref or review_currency_check_branch(
        main_repo_root=main_repo_root,
        mission_slug=mission_slug,
        target_branch=target_branch,
        workspace=workspace,
    )

    currency = _check_branch_currency(
        worktree_path=worktree_path,
        check_branch=check_branch,
        mission_slug=mission_slug,
        wp_id=wp_id,
        target_lane=target_lane,
        behind_commits_touch_only_planning_artifacts=behind_commits_touch_only_planning_artifacts,
        lane_syncs_from_check_branch=lambda: _lane_syncs_from(main_repo_root, mission_slug, check_branch),
    )
    if currency is not None:
        return False, currency

    uncommitted = _check_uncommitted_worktree_changes(
        worktree_path=worktree_path,
        wp_id=wp_id,
        target_lane=target_lane,
        filter_runtime_state_paths=filter_runtime_state_paths,
        left_out=left_out,
    )
    if uncommitted is not None:
        return False, uncommitted

    no_commit = _check_implementation_commit_present(
        worktree_path=worktree_path,
        check_branch=check_branch,
        wp_id=wp_id,
        target_lane=target_lane,
    )
    if no_commit is not None:
        return False, no_commit

    if check_kitty_specs:
        contamination = _check_kitty_specs_contamination(
            worktree_path=worktree_path,
            check_branch=check_branch,
            feature_dir=feature_dir,
            wp_id=wp_id,
            target_lane=target_lane,
            list_wp_branch_specs_changes_for_guard=list_wp_branch_specs_changes_for_guard,
            repo_root=main_repo_root,
            mission_slug=mission_slug,
        )
        if contamination is not None:
            return False, contamination

    return None


#: The refusal for a Mission that recorded no definition: the runtime's code (ADR-0007 D-1a).
_DEFINITION_NOT_FOUND_CODE = "MISSION_DEFINITION_NOT_FOUND"


def _unrecorded_definition_refusal(mission_dir: Path, mission_slug: str) -> list[str] | None:
    """Guidance refusing review readiness when the Mission recorded no definition, else ``None``.

    Whether a Mission produces code is a capability its recorded definition
    declares (R-10); without one the question has no answer, so readiness
    refuses as the runtime does instead of skipping the lane check
    (ADR-0007 D-1a: nothing fails open).
    """
    from runtime.next.mission_definition import FROZEN_DEFINITION_DIRNAME, frozen_definition  # noqa: PLC0415 -- lazy: only this path reads the recorded definition

    if frozen_definition(mission_dir) is not None:
        return None
    return [
        f"{_DEFINITION_NOT_FOUND_CODE}: Mission {mission_slug!r} records no mission-type definition "
        f"({mission_dir / FROZEN_DEFINITION_DIRNAME} is absent), so whether it produces code is unknown.",
        f"Record one with: spec-kitty mission-type record {mission_slug} <definition-path>",
    ]


def _is_code_producing(mission_dir: Path) -> bool:
    """Whether the Mission produces committed code — a capability its recorded definition declares (R-10).

    Never the ``software-dev`` family name: a definition that declares the
    work-package steps is code-producing. Callers refuse an unrecorded Mission
    first (:func:`_unrecorded_definition_refusal`).
    """
    from runtime.next.mission_definition import frozen_definition  # noqa: PLC0415 -- lazy: only this path reads the recorded definition

    definition = frozen_definition(mission_dir)
    return definition is not None and definition.code_producing()


def _validate_ready_for_review(
    repo_root: Path,
    mission_slug: str,
    wp_id: str,
    force: bool,
    target_lane: str = "for_review",
    *,
    owned: OwnedCheckout | None = None,
    workspace_override: ResolvedWorkspace | None = None,
    review_base_ref: str | None = None,
    check_kitty_specs: bool = True,
    left_out: LaneFilesLeftUncommitted | None = None,
    get_main_repo_root: Callable[[Path], Path],
    get_mission_type: Callable[[Path], str],
    get_feature_target_branch: Callable[[Path, str], str],
    resolve_workspace_for_wp: Callable[[Path, str, str], ResolvedWorkspace],
    review_currency_check_branch: Callable[..., str],
    behind_commits_touch_only_planning_artifacts: Callable[[Path, str, str], bool],
    filter_runtime_state_paths: Callable[[Sequence[StatusEntry]], Sequence[StatusEntry]],
    list_wp_branch_specs_changes_for_guard: Callable[..., list[str]],
    console: _ConsoleLike,
    json_output: bool = False,
) -> tuple[bool, list[str]]:
    """Validate that WP is ready for review by checking for uncommitted changes.

    For research missions: Checks for uncommitted research artifacts in planning repo.
    For software-dev missions: Checks for uncommitted changes in worktree AND
    verifies at least one implementation commit exists.

    The ``tasks``-resident collaborators are injected so that the existing
    monkeypatch contracts on the ``tasks`` namespace continue to apply; the
    thin ``tasks.py`` wrapper binds them to its live (patchable) globals.

    Args:
        repo_root: Repository root path (could be main or worktree)
        mission_slug: Feature slug (e.g., "010-lane-only-runtime")
        wp_id: Work package ID (e.g., "WP01")
        force: If True, skip validation (return success)
        target_lane: Lane the caller is transitioning to. Used to parameterize
            the retry hints emitted in guidance messages (FR-015) so reviewers
            transitioning to ``approved``/``planned`` see the correct retry
            command instead of a hard-coded ``for_review`` string.
        json_output: The caller's ``--json`` flag. Suppresses the human-only
            benign-dirty-files note so stdout stays a single JSON document
            (#6651); the verdict itself is unchanged.
        left_out: The lane files a ``for_review`` auto-commit declined to take
            (#7876); the uncommitted-changes refusal names them and their remedy.

    Returns:
        Tuple of (is_valid, guidance_messages)
        - is_valid: True if ready for review, False if blocked
        - guidance_messages: List of actionable instructions if blocked
    """
    if force:
        return True, []

    # Write path: keep main-repo-root resolution so canonical serialization
    # pins to the primary checkout regardless of where the operator stands.
    # An owned run reads the repository root off the validated fact (WP16).
    main_repo_root = owned.repository_root if owned is not None else get_main_repo_root(repo_root)
    # WP06 / FR-006 / T027: route research-artifact read to PRIMARY-partition seam.
    # research.md / meta.json / spec.md all live on PRIMARY (not the coord husk).
    # resolve_feature_dir_for_mission (coord-aware) would return the STATUS-only
    # coord husk for coord-topology missions, where these planning artifacts are absent.
    from mission_runtime import (  # late import — keeps cold-start cost low
        MissionArtifactKind,
        placement_seam,
    )

    feature_dir = placement_seam(main_repo_root, mission_slug, owned=owned).read_dir(MissionArtifactKind.RESEARCH)

    unrecorded = _unrecorded_definition_refusal(feature_dir, mission_slug)
    if unrecorded is not None:
        return False, unrecorded

    # Detect mission type from feature's meta.json
    mission_type = get_mission_type(feature_dir)

    # Check 1: Uncommitted research artifacts in planning repo (applies to ALL missions)
    # Research artifacts live in kitty-specs/ which is in the planning repo, not worktrees
    research_guidance = _validate_research_artifacts(
        main_repo_root=owned.owned_root if owned is not None else main_repo_root,
        feature_dir=feature_dir,
        mission_slug=mission_slug,
        wp_id=wp_id,
        mission_type=mission_type,
        target_lane=target_lane,
        console=console,
        json_output=json_output,
    )
    if research_guidance is not None:
        return False, research_guidance

    # Check 2: for CODE-PRODUCING missions, check the worktree for implementation
    # commits. The gate is the mission type's ``code_producing`` capability, never
    # the ``software-dev`` family name (#6328): a custom code-producing type must
    # fail review-readiness with nothing implemented, and a non-code type
    # (research / documentation / plan / a custom non-code type) keeps bypassing
    # this block, exactly as it does today.
    if _is_code_producing(feature_dir):
        worktree_result = _validate_worktree_state(
            repo_root=repo_root,
            main_repo_root=main_repo_root,
            feature_dir=feature_dir,
            mission_slug=mission_slug,
            wp_id=wp_id,
            target_lane=target_lane,
            resolve_workspace_for_wp=resolve_workspace_for_wp,
            get_feature_target_branch=get_feature_target_branch,
            review_currency_check_branch=review_currency_check_branch,
            behind_commits_touch_only_planning_artifacts=behind_commits_touch_only_planning_artifacts,
            filter_runtime_state_paths=filter_runtime_state_paths,
            list_wp_branch_specs_changes_for_guard=list_wp_branch_specs_changes_for_guard,
            workspace_override=workspace_override,
            review_base_ref=review_base_ref,
            check_kitty_specs=check_kitty_specs,
            left_out=left_out,
        )
        if worktree_result is not None:
            return worktree_result

    return True, []


__all__ = [
    "LaneFilesLeftUncommitted",
    "_apply_review_status_flags",
    # _check_branch_currency, _check_implementation_commit_present,
    # _check_kitty_specs_contamination, _check_uncommitted_worktree_changes,
    # _check_worktree_health, _issue_matrix_diagnostic_lines,
    # _issue_matrix_evaluation, _issue_matrix_in_mission_rows,
    # _issue_matrix_row_issues, _latest_status_event_time:
    # demoted — no cross-module src/ callers (WP01 harden-dead-symbol-gate).
    # (_primary_issue_matrix_satisfies was DELETED — coord-commit-integrity
    # SURFACE A #1c: a PRIMARY fallback for the COORD-partition issue-matrix was
    # the split-brain anti-pattern.)
    # (_review_artifact_dir_for_wp, _review_cycle_number,
    # _get_latest_review_cycle_verdict were DELETED — WP05
    # verdict-seam-write-unification-01KZ9Q35/FR-003: the frontmatter verdict
    # reader and its two support helpers, retired in favour of
    # ``event_sourced_review_result``.)
    # _validate_research_artifacts, _validate_worktree_state:
    # demoted — no cross-module src/ callers (WP01 harden-dead-symbol-gate).
    "_issue_matrix_approval_blocker",
    "_self_review_fallback_option_error",
    "_validate_ready_for_review",
]
