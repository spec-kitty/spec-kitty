"""Lane-based merge operations.

Two-tier merge flow:
1. Lane → Mission: merge a lane branch into the mission integration branch.
2. Mission → Target: merge the mission branch into the target (e.g. main).

Both operations use temporary merge workspaces and the stale-lane
blocker to prevent overlapping file conflicts.

Strategy note (FR-006, FR-007):
- Lane→mission always uses merge commits (no-ff) regardless of strategy.
- Mission→target honors the ``strategy`` parameter (default: SQUASH).
"""

from __future__ import annotations

from kernel.git import GitCommandError, changed_paths, index_entries
from kernel.git.read_cache import Depends, cached_git_read
from kernel.git_topology import GitTopologyError, git_toplevel
from mission_runtime import MissionArtifactKind, placement_seam
import os
import subprocess
import sys
from collections.abc import Iterator
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from specify_cli.git.commit_signing import commit_command, ensure_commit_signing_ready
from specify_cli.git.merge_conclusion import MergeConclusionRefused, conclude_in_progress_op, mint_fresh_worktree, run_committing_op
from specify_cli.git.ref_advance import RefAdvanceDirtyWorktreeError, advance_branch_ref
from specify_cli.lanes._git import branch_exists as _shared_branch_exists
from specify_cli.lanes.branch_naming import lane_branch_name, worktree_path as _worktree_path
from specify_cli.lanes.compute import is_planning_lane
from specify_cli.core.constants import KITTY_SPECS_DIR
from specify_cli.lanes.models import ExecutionLane, LanesManifest
from specify_cli.lanes.persistence import read_lanes_json
from specify_cli.lanes.stale_check import (
    NO_LANE_CHECKOUT_HALT,
    SiblingLane,
    StaleCheckResult,
    check_lane_staleness,
    find_sibling_lanes,
    refine_stale_result,
)
from specify_cli.consolidation._constants import TARGET_BRANCH_CONTENT_CONFLICT
from specify_cli.consolidation.config import MergeStrategy
from specify_cli.consolidation.drivers import META_DRIVER_TWO_WAY_ENV
from specify_cli.consolidation.git_probes import mission_residue_context
from specify_cli.consolidation.workspace import abort_scratch_merge, held_merge_scratch, remove_scratch_worktree
from specify_cli.state.contract import is_target_owned_path


@dataclass(frozen=True)
class _MergeDriverSpec:
    """One custom git merge driver: config identity + ``.gitattributes`` mapping.

    ``config_key`` is the ``merge.<key>.*`` git-config namespace; ``pattern`` /
    ``target`` compose the ``<pattern> merge=<config_key>`` attributes line that
    routes matching paths to this driver (C-006).
    """

    config_key: str
    name: str
    command: str
    pattern: str
    #: Earlier releases' ``name`` values for this key. They count as "ours" when
    #: ``install_merge_driver_config`` decides whether a value is a customization.
    superseded_names: tuple[str, ...] = ()

    @property
    def attributes_line(self) -> str:
        return f"{self.pattern} merge={self.config_key}"


# C-006: the canonical merge-driver registry. Every both-sides-divergent
# ``kitty-specs/**`` bookkeeping artifact that must reconcile (not clobber) under
# ``git merge --squash`` carries a driver here. Generalized from the
# single event-log driver (DIRECTIVE_044 — parametrized, not cloned).
_MERGE_DRIVERS: tuple[_MergeDriverSpec, ...] = (
    _MergeDriverSpec(
        config_key="spec-kitty-event-log",
        name="Spec Kitty event log union merge",
        command="spec-kitty merge-driver-event-log %O %A %B",
        pattern="kitty-specs/**/status.events.jsonl",
    ),
    # coord-write-placement-closure-01KYCF83 WP06 (out-of-owned-files leeway,
    # documented in the move-task note): decisions.events.jsonl
    # (events/decision_log.py's DecisionGitLog) is structurally identical to
    # status.events.jsonl -- an append-only JSONL log with an `event_id` +
    # `at` envelope (merge_event_payloads's only schema requirement) -- so it
    # reuses the SAME driver command/config, just a second pattern, rather
    # than a new dedicated driver. Surfaced by
    # test_merge_reconciliation_class_guard.py's completeness check once WP02
    # classified DECISION_LOG as a COORD-partition (both-sides-divergent) kind.
    _MergeDriverSpec(
        config_key="spec-kitty-event-log",
        name="Spec Kitty event log union merge",
        command="spec-kitty merge-driver-event-log %O %A %B",
        pattern="kitty-specs/**/decisions.events.jsonl",
    ),
    _MergeDriverSpec(
        config_key="spec-kitty-meta",
        name="Spec Kitty mission meta field merge",
        command="spec-kitty merge-driver-meta %O %A %B",
        pattern="kitty-specs/**/meta.json",
    ),
    _MergeDriverSpec(
        config_key="spec-kitty-traces",
        name="Spec Kitty mission traces union merge",
        command="spec-kitty merge-driver-traces %O %A %B",
        pattern="kitty-specs/**/traces/*.md",
    ),
    _MergeDriverSpec(
        config_key="spec-kitty-acceptance-matrix",
        name="Spec Kitty acceptance matrix filled-side merge",
        command="spec-kitty merge-driver-acceptance-matrix %O %A %B",
        pattern="kitty-specs/**/acceptance-matrix.json",
    ),
    _MergeDriverSpec(
        config_key="spec-kitty-issue-matrix",
        name="Spec Kitty issue matrix row-aware merge",
        # 3.2.6rc1 shipped "filled-side merge" before the issue matrix became row-aware.
        superseded_names=("Spec Kitty issue matrix filled-side merge",),
        command="spec-kitty merge-driver-issue-matrix %O %A %B",
        # WP11 (FR-008): repointed from issue-matrix.md -- WP05 migrated the
        # canonical artifact to structured JSON (C-008); no .md is written by
        # any canonical path any more, so the .md pattern would be inert.
        pattern="kitty-specs/**/issue-matrix.json",
    ),
    # review-cycle-verdict-seam-rebuild-01KZ2W7W WP18 (T017/T078), DOWNGRADED
    # non-aborting by WP09/FR-014: NOT a union/field-merge -- see
    # consolidation/drivers.py::run_review_cycle_driver's docstring (moved there from
    # cli/commands/merge_driver.py, #5119) for why it never blends a collision.
    # Filename-anchored pattern (never `tasks/*.md`) so genuinely
    # single-writer WP task files (`tasks/WP*.md`,
    # `tasks/<wp>/baseline-tests.json`) are unaffected.
    _MergeDriverSpec(
        config_key="spec-kitty-review-cycle",
        name="Spec Kitty review-cycle verdict collision refusal",
        command="spec-kitty merge-driver-review-cycle %O %A %B",
        pattern="kitty-specs/**/tasks/*/review-cycle-*.md",
    ),
    # coord-artifact-single-home-01M3V4BE WP11 (FR-009b / D13 / #5023): once
    # the decisions/index.json ledger becomes a PRIMARY-partition record
    # (WP12), it starts travelling with lane and mission branches, so a
    # plain ``git merge`` can conflict or (under ``-X theirs``) silently
    # drop one lane's decision entry. This driver unions ``entries`` keyed
    # by ``decision_id`` with terminal-beats-open fold precedence -- see
    # consolidation/drivers.py::run_decision_index_driver's docstring.
    # ``DM-<ulid>.md`` artifacts get no driver: they are ULID-named, one
    # file per decision, so they cannot collide.
    _MergeDriverSpec(
        config_key="spec-kitty-decision-index",
        name="Spec Kitty decision-index entry union merge",
        command="spec-kitty merge-driver-decision-index %O %A %B",
        pattern="kitty-specs/**/decisions/index.json",
    ),
)


@dataclass
class LaneConsolidationResult:
    """Outcome of a lane merge operation."""

    success: bool
    lane_id: str
    merged_into: str
    errors: list[str] = field(default_factory=list)
    stale_check: StaleCheckResult | None = None


@dataclass
class MissionConsolidationResult:
    """Outcome of a mission-to-target merge."""

    success: bool
    mission_branch: str
    target_branch: str
    commit: str | None = None
    already_applied: bool = False
    errors: list[str] = field(default_factory=list)
    #: #7940: the mission-branch commit this integration merged, proven by reading the branch before and
    #: after the merge; ``None`` when the branch moved meanwhile (or the integration failed).
    source_sha: str | None = None
    # #4892: when the squash left unresolved content conflicts, carry the paths
    # and diagnostic code as STRUCTURED data — never fold them into ``errors``
    # prose alone. The executor's ``--resume`` "already merged" tolerance is a
    # substring match on ``errors``; a conflicting path such as
    # ``tests/test_already_applied.py`` would otherwise read as "already merged"
    # and let a real conflict slip through resume. Callers gate on this field,
    # not on the message text.
    conflicting_paths: tuple[str, ...] = ()
    diagnostic_code: str | None = None


@dataclass(frozen=True)
class MissionIntegrationPreview:
    """Read-only readiness result for mission-to-target branch integration.

    ``squashed_tree`` is the tree id the clean squash staged on the target (#7244): the
    content the landing would leave on the target from the mission branch, which the
    forecast hands to the squash content check. ``None`` when nothing was simulated
    (not a squash, a missing branch) or the squash conflicted.
    """

    conflicting_paths: tuple[str, ...] = ()
    squashed_tree: str | None = None


class _SquashMergeConflict(RuntimeError):
    """Normal squash integration left paths that no policy may auto-resolve."""

    def __init__(
        self,
        source_branch: str,
        target_branch: str,
        conflicting_paths: tuple[str, ...],
    ) -> None:
        self.conflicting_paths = conflicting_paths
        paths = ", ".join(conflicting_paths)
        super().__init__(f"Squash merge of {source_branch} into {target_branch} failed: unresolved content conflict(s): {paths}")


def _resolve_lane_manifest(
    repo_root: Path,
    mission_slug: str,
    lanes_manifest: LanesManifest | None,
) -> LanesManifest | None:
    """Return the provided manifest or load it from disk."""
    if lanes_manifest is not None:
        return lanes_manifest
    # FR-001 (#2185): ``lanes.json`` is LANE_STATE (PRIMARY-partition) — it lives
    # ONLY on the PRIMARY checkout post-#2106. The coord-aware resolver lands on
    # the STATUS-only ``-coord`` husk (no lanes.json), so route by kind.
    feature_dir = placement_seam(repo_root, mission_slug).read_dir(MissionArtifactKind.LANE_STATE)
    return read_lanes_json(feature_dir)


def _try_auto_rebase_if_stale(
    stale: StaleCheckResult,
    lane: ExecutionLane,
    branch: str,
    mission_branch: str,
    mission_slug: str,
    repo_root: Path,
    target_branch: str | None = None,
) -> tuple[StaleCheckResult, str | None]:
    """If the lane is stale and a worktree exists, attempt auto-rebase and recheck.

    Returns the (re)checked result and, when the auto-rebase ran and stopped, its halt
    reason, so the refusal can say why (#7755): :data:`NO_LANE_CHECKOUT_HALT` when the lane has no
    checkout to rebase in (FR-003); ``None`` when the lane is not stale or the auto-rebase succeeded.
    """
    if not stale.is_stale:
        return stale, None
    worktree_path = _worktree_path(repo_root, mission_slug, lane_id=lane.lane_id)
    if not worktree_path.exists():
        return stale, NO_LANE_CHECKOUT_HALT
    from specify_cli.lanes.auto_rebase import attempt_auto_rebase

    report = attempt_auto_rebase(lane, branch, mission_branch, repo_root, worktree_path, mission_slug=mission_slug, target_branch=target_branch)
    if report.succeeded:
        return check_lane_staleness(lane, branch, mission_branch, repo_root, mission_slug=mission_slug), None
    return stale, report.halt_reason


def _explain_stale(
    stale: StaleCheckResult,
    halt_reason: str | None,
    lane: ExecutionLane,
    branch: str,
    lanes_manifest: LanesManifest,
    mission_slug: str,
    repo_root: Path,
) -> StaleCheckResult:
    """Add the auto-rebase halt reason and the sibling lanes behind the overlap to a stale result (#7755).

    The run's rollback restores the Mission branch, so a sibling lane consolidated earlier in
    this run is the only source left that holds the change the lane lacks; its branch is
    never moved by the rollback.
    """
    if not stale.is_stale:
        return stale
    candidates = [
        SiblingLane(other.lane_id, lane_branch_name(mission_slug, other.lane_id, target_branch=lanes_manifest.target_branch))
        for other in lanes_manifest.lanes
        if other.lane_id != lane.lane_id and not is_planning_lane(other)
    ]
    siblings = find_sibling_lanes(repo_root, branch, lanes_manifest.mission_branch, candidates, stale.stale_files)
    return refine_stale_result(
        stale,
        lane,
        branch,
        lanes_manifest.mission_branch,
        mission_slug=mission_slug,
        auto_rebase_halt=halt_reason,
        sibling_lanes=siblings,
    )


_RESUME_HINT = "  Then resume the consolidation (`spec-kitty consolidate --resume`)."


def lane_merge_error_text(exc: RuntimeError) -> str:
    """A lane or Mission merge failure as the consolidation reports it.

    :class:`RefAdvanceDirtyWorktreeError` names only the blocker (#7600, its text is shared with
    non-consolidate commands), so the consolidation appends its own next step: resume it once
    the named checkout is clean. Every other failure is reported as raised.
    """
    if isinstance(exc, RefAdvanceDirtyWorktreeError):
        return f"{exc}\n{_RESUME_HINT}"
    return str(exc)


def consolidate_lane_into_mission(
    repo_root: Path,
    mission_slug: str,
    lane_id: str,
    lanes_manifest: LanesManifest | None = None,
) -> LaneConsolidationResult:
    """Consolidate a lane branch into the mission integration branch.

    This is the *lane-consolidation* merge (one of a mission's several lane
    branches folded into the single mission branch) -- distinct from
    :func:`integrate_mission_into_target`, which performs the later
    *branch-integration* merge of the whole mission branch into the target
    (Primary) branch. Naming these two merge steps apart removes the
    overloaded bare "merge" ambiguity (FR-003/FR-008).

    Performs stale-lane check before merging. If the lane is stale
    (overlapping files changed in mission), the merge is blocked.

    Args:
        repo_root: Repository root.
        mission_slug: Feature slug.
        lane_id: Lane to merge (e.g., "lane-a").
        lanes_manifest: Pre-loaded manifest (loaded from disk if None).

    Returns:
        LaneConsolidationResult with success/error status.
    """
    lanes_manifest = _resolve_lane_manifest(repo_root, mission_slug, lanes_manifest)
    if lanes_manifest is None:
        return LaneConsolidationResult(
            success=False,
            lane_id=lane_id,
            merged_into="",
            errors=["No lanes.json found for this mission"],
        )

    lane = next(
        (c for c in lanes_manifest.lanes if c.lane_id == lane_id),
        None,
    )
    if lane is None:
        return LaneConsolidationResult(
            success=False,
            lane_id=lane_id,
            merged_into="",
            errors=[f"Lane {lane_id} not found in lanes.json"],
        )

    branch = lane_branch_name(
        mission_slug,
        lane_id,
        target_branch=lanes_manifest.target_branch,
    )
    mission_branch = lanes_manifest.mission_branch

    if not _branch_exists(repo_root, branch):
        return LaneConsolidationResult(
            success=False,
            lane_id=lane_id,
            merged_into=mission_branch,
            errors=[f"Lane branch {branch} does not exist"],
        )

    stale = check_lane_staleness(lane, branch, mission_branch, repo_root, mission_slug=mission_slug)
    stale, halt_reason = _try_auto_rebase_if_stale(
        stale,
        lane,
        branch,
        mission_branch,
        mission_slug,
        repo_root,
        lanes_manifest.target_branch,
    )
    stale = _explain_stale(stale, halt_reason, lane, branch, lanes_manifest, mission_slug, repo_root)
    if stale.is_stale:
        return LaneConsolidationResult(
            success=False,
            lane_id=lane_id,
            merged_into=mission_branch,
            errors=[f"Lane {lane_id} is stale: overlapping files {stale.stale_files}. {stale.remediation}"],
            stale_check=stale,
        )

    try:
        _merge_branch_into(repo_root, branch, mission_branch, mission_slug=mission_slug)
    except RuntimeError as e:
        return LaneConsolidationResult(
            success=False,
            lane_id=lane_id,
            merged_into=mission_branch,
            errors=[lane_merge_error_text(e)],
        )

    return LaneConsolidationResult(
        success=True,
        lane_id=lane_id,
        merged_into=mission_branch,
    )


def integrate_mission_into_target(
    repo_root: Path,
    mission_slug: str,
    lanes_manifest: LanesManifest | None = None,
    *,
    strategy: MergeStrategy = MergeStrategy.SQUASH,
    allow_already_applied: bool = False,
) -> MissionConsolidationResult:
    """Integrate the mission branch into the target (Primary) branch.

    This is the *branch-integration* merge -- the final step of a mission,
    folding the single mission integration branch into the repository's
    target/Primary branch (e.g. ``main``). It is distinct from
    :func:`consolidate_lane_into_mission`, the earlier *lane-consolidation*
    merge that folds individual lane branches into the mission branch; keeping
    the two named apart removes the overloaded bare "merge" ambiguity
    (FR-003/FR-008).

    Only the mission branch may integrate into the target branch.

    Args:
        repo_root: Repository root.
        mission_slug: Feature slug.
        lanes_manifest: Pre-loaded manifest (loaded from disk if None).
        strategy: Merge strategy for the mission→target step (FR-006/T010).
            Defaults to SQUASH. Lane→mission is NOT affected by this parameter.

    Returns:
        MissionConsolidationResult with success/error status.
    """
    if lanes_manifest is None:
        # FR-001 (#2185): LANE_STATE read — PRIMARY-partition (see above).
        feature_dir = placement_seam(repo_root, mission_slug).read_dir(MissionArtifactKind.LANE_STATE)
        lanes_manifest = read_lanes_json(feature_dir)
        if lanes_manifest is None:
            return MissionConsolidationResult(
                success=False,
                mission_branch="",
                target_branch="",
                errors=["No lanes.json found for this mission"],
            )

    mission_branch = lanes_manifest.mission_branch
    target_branch = lanes_manifest.target_branch

    if not _branch_exists(repo_root, mission_branch):
        return MissionConsolidationResult(
            success=False,
            mission_branch=mission_branch,
            target_branch=target_branch,
            errors=[f"Mission branch {mission_branch} does not exist"],
        )

    source_before = _rev_parse(repo_root, mission_branch)
    try:
        # T010: honor strategy for mission→target only; lane→mission is not touched
        changed = _merge_branch_into(
            repo_root,
            mission_branch,
            target_branch,
            strategy=strategy,
            allow_noop_squash=allow_already_applied,
            # mission→target: a MERGE-strategy no-op must be adjudicated (never a silent
            # success), mirroring the squash no-op (#4997 Defect B). Lane→mission keeps the
            # default (False) so its benign consolidation no-ops do not raise.
            raise_on_unexpected_noop=True,
            # mission→target only: no usable ancestry after a reopen, so the meta.json
            # driver keeps its two-way rule (#5460). Lane→mission stays base-aware.
            meta_two_way=True,
            mission_slug=mission_slug,
        )
    except _SquashMergeConflict as exc:
        # #4892: a genuine target-content conflict. Surface the paths as
        # structured data (never only as ``errors`` prose) and tag the shared
        # diagnostic code so the real merge reports exactly what ``--dry-run``
        # reports — and so the resume tolerance can never mistake it for
        # "already merged".
        return MissionConsolidationResult(
            success=False,
            mission_branch=mission_branch,
            target_branch=target_branch,
            errors=[str(exc)],
            conflicting_paths=exc.conflicting_paths,
            diagnostic_code=TARGET_BRANCH_CONTENT_CONFLICT,
        )
    except RuntimeError as e:
        return MissionConsolidationResult(
            success=False,
            mission_branch=mission_branch,
            target_branch=target_branch,
            errors=[lane_merge_error_text(e)],
        )

    # Get the merge commit.
    commit = _rev_parse(repo_root, target_branch) if changed else None
    # The merge read the branch by name: it merged ``source_before`` only if the branch never moved.
    source_after = _rev_parse(repo_root, mission_branch)

    return MissionConsolidationResult(
        success=True,
        mission_branch=mission_branch,
        target_branch=target_branch,
        commit=commit,
        already_applied=not changed,
        source_sha=source_before if source_before is not None and source_before == source_after else None,
    )


# ---------------------------------------------------------------------------
# Git helpers
# ---------------------------------------------------------------------------


def _branch_exists(repo_root: Path, branch: str) -> bool:
    # Routes the existence check through the shared lanes/_git helper while
    # preserving the merge pipeline's single env authority (make_merge_env);
    # the env composes through rather than forking the helper (#1904).
    return bool(_shared_branch_exists(repo_root, branch, env=make_merge_env()))


def _git_config_get(repo_root: Path, key: str) -> str | None:
    """Return a local git config value or ``None`` when unset/unreadable.

    #7689: a function of the repository config alone; inside the run's git read
    cache scope a repeat spawns nothing until a config write changes the file.
    """
    env = make_merge_env()
    result = cached_git_read(
        repo_root,
        ("config-local-get", key),
        lambda: subprocess.run(
            ["git", "config", "--local", "--get", key],
            cwd=str(repo_root),
            capture_output=True,
            text=True,
            env=env,
        ),
        depends=Depends(config=True),
        env=env,
    )
    if result.returncode != 0:
        return None
    return result.stdout.strip()


def _git_common_dir(repo_root: Path) -> Path | None:
    """Return the repository's shared git common dir (worktree-safe).

    Read once per checkout inside a git read cache scope (#7848): the answer is the layout the
    cache itself keys its entries by, so it cannot change while an entry for it is valid.
    """
    env = make_merge_env()

    def read() -> str | None:
        result = subprocess.run(
            ["git", "rev-parse", "--git-common-dir"],
            cwd=str(repo_root),
            capture_output=True,
            text=True,
            env=env,
        )
        return result.stdout.strip() if result.returncode == 0 else None

    raw = cached_git_read(repo_root, ("git-common-dir", str(repo_root)), read, depends=Depends(head=True), env=env, store_if=lambda value: value is not None)
    if raw is None:
        return None
    path = Path(raw)
    return path if path.is_absolute() else (repo_root / path)


def _set_local_git_config(repo_root: Path, key: str, value: str) -> None:
    """Set a local git-config *key* to *value* when it is not already current."""
    if _git_config_get(repo_root, key) == value:
        return
    subprocess.run(
        ["git", "config", "--local", key, value],
        cwd=str(repo_root),
        capture_output=True,
        text=True,
        check=True,
        env=make_merge_env(),
    )


def merge_driver_attribute_lines() -> tuple[str, ...]:
    """The ``<pattern> merge=<key>`` line of every registered driver, in registry order (#6416)."""
    return tuple(dict.fromkeys(spec.attributes_line for spec in _MERGE_DRIVERS))


def registered_merge_driver_specs() -> tuple[tuple[str, str, str], ...]:
    """``(config_key, command, pattern)`` of every registered driver, in registry order: the FR-010 merge attribute guard's allowance."""
    return tuple((spec.config_key, spec.command, spec.pattern) for spec in _MERGE_DRIVERS)


def _ensure_info_attributes(repo_root: Path) -> list[str]:
    """Map the driver patterns in the shared ``.git/info/attributes``.

    The ephemeral merge worktree (``_merge_branch_into``) checks out the target
    branch tip, which need not carry a committed ``.gitattributes`` (fresh repos,
    test fixtures). ``$GIT_COMMON_DIR/info/attributes`` applies to every linked
    worktree, so seeding the driver patterns there makes the custom drivers fire
    under ``git merge --squash`` regardless of what a branch committed.
    Additive and idempotent: operator lines are preserved; missing lines appended.

    Returns the attribute lines it newly appended (``[]`` when everything was
    already present), so the caller can tear down *exactly* its own seeding —
    see :func:`_remove_info_attributes` / :func:`_ephemeral_merge_driver_activation`.
    """
    common_dir = _git_common_dir(repo_root)
    if common_dir is None:
        return []
    info_dir = common_dir / "info"
    attributes_path = info_dir / "attributes"
    existing = attributes_path.read_text(encoding="utf-8").splitlines() if attributes_path.exists() else []
    missing = [spec.attributes_line for spec in _MERGE_DRIVERS if spec.attributes_line not in existing]
    if not missing:
        return []
    info_dir.mkdir(parents=True, exist_ok=True)
    attributes_path.write_text("\n".join([*existing, *missing]).rstrip("\n") + "\n", encoding="utf-8")
    return missing


def _remove_info_attributes(repo_root: Path, added_lines: list[str]) -> None:
    """Tear down the driver attribute lines :func:`_ensure_info_attributes` seeded.

    Removes *only* ``added_lines`` from ``$GIT_COMMON_DIR/info/attributes``,
    leaving any pre-existing operator lines untouched. If the file is left empty
    (we seeded it into an otherwise-absent file), it is unlinked so the repo is
    restored to its prior state. Idempotent: an empty ``added_lines`` or a
    missing file is a no-op.

    This is the load-bearing half of the #2709/#2711 split: the git-config driver
    *definitions* persist (intended, inert without an attribute mapping), but the
    ``info/attributes`` *activation* is repo-global across worktrees and MUST NOT
    outlive the ephemeral squash merge — otherwise a later ``auto_rebase`` in the
    same repo finds the git driver pre-activated and resolves
    ``status.events.jsonl`` via ``spec-kitty merge-driver-event-log`` on PATH
    before its in-process ``R-STATUS-EVENTS-JSONL-UNION`` classifier can run.
    """
    if not added_lines:
        return
    common_dir = _git_common_dir(repo_root)
    if common_dir is None:
        return
    attributes_path = common_dir / "info" / "attributes"
    if not attributes_path.exists():
        return
    remaining = [line for line in attributes_path.read_text(encoding="utf-8").splitlines() if line not in added_lines]
    if remaining:
        attributes_path.write_text("\n".join(remaining).rstrip("\n") + "\n", encoding="utf-8")
    else:
        attributes_path.unlink()


def _ensure_merge_driver_git_config(repo_root: Path) -> None:
    """Ensure every custom merge driver's git-*config* is present (no attributes).

    Sets the ``merge.<key>.name`` / ``merge.<key>.driver`` git-config for the
    whole :data:`_MERGE_DRIVERS` registry (event-log union, ``meta.json`` field
    merge, ``traces/*.md`` union) so the drivers are *defined*. ``spec-kitty
    init`` calls this directly (#4146), so a fresh init inside an existing git
    repository gets both halves of the driver wiring; when the project is not
    a git repository yet at init time, this helper's own ``.git`` guard makes
    it a no-op and the merge path self-heals that gap later (C-006 /
    DIRECTIVE_044).

    It deliberately does **not** seed ``.git/info/attributes``: defining a driver
    is inert until an attribute maps a path to it. This is the entry point the
    stale-lane auto-rebase pipeline uses. Auto-rebase owns its own in-process
    event-log union classifier (``R-STATUS-EVENTS-JSONL-UNION``) as the fallback
    for repos that have not committed a ``.gitattributes`` mapping; pre-seeding
    ``.git/info/attributes`` here would pre-activate the git driver and silently
    pre-empt that fallback (the #2709/#2711 regression), coupling auto-rebase to
    the external ``spec-kitty merge-driver-*`` subcommands being on PATH.
    """
    if not (repo_root / ".git").exists():
        return

    for spec in _MERGE_DRIVERS:
        _set_local_git_config(repo_root, f"merge.{spec.config_key}.name", spec.name)
        _set_local_git_config(repo_root, f"merge.{spec.config_key}.driver", spec.command)


def _merge_driver_config_snapshot(repo_root: Path) -> dict[str, str | None]:
    """Capture the config keys self-healed by merge-driver activation."""
    keys = {
        key
        for spec in _MERGE_DRIVERS
        for key in (
            f"merge.{spec.config_key}.name",
            f"merge.{spec.config_key}.driver",
        )
    }
    return {key: _git_config_get(repo_root, key) for key in keys}


def _driver_config_entries() -> list[tuple[str, str, frozenset[str]]]:
    """``(git config key, value this release ships, every value a release shipped)`` for the whole registry."""
    entries: list[tuple[str, str, frozenset[str]]] = []
    for spec in _MERGE_DRIVERS:
        entries.append((f"merge.{spec.config_key}.name", spec.name, frozenset({spec.name, *spec.superseded_names})))
        entries.append((f"merge.{spec.config_key}.driver", spec.command, frozenset({spec.command})))
    return entries


def _customized_driver_values(repo_root: Path) -> list[tuple[str, str, str]]:
    """``(key, current value, shipped value)`` for each key set to a value no release shipped (local read)."""
    found: list[tuple[str, str, str]] = []
    for key, shipped, accepted in _driver_config_entries():
        current = _git_config_get(repo_root, key)
        if current is not None and current not in accepted:
            found.append((key, current, shipped))
    return found


def merge_driver_customization_warnings(repo_root: Path) -> list[str]:
    """One warning per merge-driver key the install left alone because it holds your own value."""
    return [
        f"Kept your customized git config {key} = {current!r}; Spec Kitty ships {shipped!r}. Set it to the shipped value to take ours."
        for key, current, shipped in _customized_driver_values(repo_root)
    ]


def is_git_checkout_root(repo_root: Path) -> bool:
    """``True`` when *repo_root* is itself a git working-tree root (#5759).

    Asks git (``rev-parse --show-toplevel``) instead of testing for a ``.git``
    entry, so a repository with a separate git dir (``--separate-git-dir``, a
    submodule) counts, and a project merely nested inside another repository does not.
    """
    try:
        return git_toplevel(repo_root) == repo_root.resolve()
    except GitTopologyError:
        return False


def install_merge_driver_config(repo_root: Path) -> Literal["installed", "present", "customized"]:
    """Install the per-clone merge-driver git config and report what it did.

    A key is written only when it is unset or already holds a value a Spec Kitty
    release shipped; a value you set yourself is kept (User Customization
    Preservation). ``customized`` when at least one key was kept that way
    (:func:`merge_driver_customization_warnings` names them), else ``installed``
    when at least one value was written or changed, ``present`` when the clone
    already had every one (and for a directory that is not a git repository,
    where the install is a no-op). Idempotent. This is the one public seam
    ``init`` and ``upgrade`` call (#5759); it does not seed attributes. The
    merge path's own self-heal (:func:`_ensure_merge_driver_git_config`) is a
    separate function and still restores the shipped values.

    Raises:
        OSError: git could not be run.
        subprocess.CalledProcessError: a config write failed.
        UnicodeError: git config output could not be decoded.
    """
    if not is_git_checkout_root(repo_root):
        return "present"
    before = _merge_driver_config_snapshot(repo_root)
    for key, shipped, accepted in _driver_config_entries():
        current = _git_config_get(repo_root, key)
        if current is None or current in accepted:
            _set_local_git_config(repo_root, key, shipped)
    if _customized_driver_values(repo_root):
        return "customized"
    return "installed" if _merge_driver_config_snapshot(repo_root) != before else "present"


def _restore_merge_driver_config(
    repo_root: Path,
    snapshot: dict[str, str | None],
) -> None:
    """Restore merge-driver config after a read-only preview."""
    for key, value in snapshot.items():
        if value is not None:
            _set_local_git_config(repo_root, key, value)
            continue
        subprocess.run(
            ["git", "config", "--local", "--unset-all", key],
            cwd=str(repo_root),
            capture_output=True,
            env=make_merge_env(),
        )


@contextmanager
def _ephemeral_merge_driver_activation(
    repo_root: Path,
    *,
    restore_config: bool = False,
) -> Iterator[None]:
    """Activate the custom drivers for ONE ephemeral merge, then tear the seeding down.

    Used by the squash mission→target merge (``_merge_branch_into``): its
    ephemeral merge worktree checks out the target-branch tip, which need not
    carry a committed ``.gitattributes`` (fresh repos, test fixtures), so the
    driver patterns must be seeded into ``$GIT_COMMON_DIR/info/attributes`` for
    the custom drivers to fire under ``git merge --squash`` (C-006 /
    DIRECTIVE_044).

    Seeding happens *before* the merge (so the drivers fire during it) and is
    torn down *after* (so it does not persist). Only the ``info/attributes``
    activation is ephemeral — the git-config driver *definitions*
    (:func:`_ensure_merge_driver_git_config`) and the committed ``.gitattributes``
    remain, since they are the intended persistent surface and are inert without
    an active attribute mapping. Distinct from :func:`_ensure_merge_driver_git_config`,
    which only *defines* the drivers without activating them — see that docstring
    for why auto-rebase must not seed attributes, and :func:`_remove_info_attributes`
    for why leaving this seeding in place re-couples auto-rebase to the external
    ``spec-kitty merge-driver-*`` subcommands (the #2709/#2711 regression).
    """
    if not (repo_root / ".git").exists():
        yield
        return

    config_snapshot = _merge_driver_config_snapshot(repo_root) if restore_config else None
    added: list[str] = []
    try:
        _ensure_merge_driver_git_config(repo_root)
        added = _ensure_info_attributes(repo_root)
        yield
    finally:
        _remove_info_attributes(repo_root, added)
        if config_snapshot is not None:
            _restore_merge_driver_config(repo_root, config_snapshot)


def make_merge_env() -> dict[str, str]:
    """Single environment authority for the lane-merge pipeline (AC-F1).

    Prepends the current venv's bin directory to PATH so that git's merge
    driver invocation of ``spec-kitty merge-driver-event-log`` resolves to the
    same spec-kitty binary that is currently running, not a stale global one.

    Every subprocess invocation in this module routes its ``env`` through
    this helper — no inline ``os.environ`` copies with ad-hoc PATH/GIT_*
    mutations (FR-008b; ratchet in
    ``tests/architectural/test_merge_pipeline_ratchets.py``).

    An exported ``META_DRIVER_TWO_WAY_ENV`` is dropped here: lane->mission merges
    and auto-rebases must stay base-aware, so only the mission→target overlay
    (:func:`_with_meta_two_way`) may set the two-way opt-out (#5460).
    """
    venv_bin = str(Path(sys.executable).parent)
    env = os.environ.copy()
    env["PATH"] = venv_bin + os.pathsep + env.get("PATH", "")
    env.pop(META_DRIVER_TWO_WAY_ENV, None)
    return env


def _with_meta_two_way(env: dict[str, str]) -> dict[str, str]:
    """Return *env* with the ``meta.json`` merge driver's two-way opt-out set (#5460).

    The one definition point of the overlay. Only a mission→target merge, which has
    no usable ancestry after a reopen, may carry it; lane→mission merges and
    auto-rebases keep real ancestry and stay base-aware.
    """
    return {**env, META_DRIVER_TWO_WAY_ENV: "1"}


def _rev_parse(repo_root: Path, ref: str) -> str | None:
    result = subprocess.run(
        ["git", "rev-parse", ref],
        cwd=str(repo_root),
        capture_output=True,
        text=True,
        env=make_merge_env(),
    )
    return result.stdout.strip() if result.returncode == 0 else None


def _blob_at(repo_root: Path, ref: str, rel: str, env: dict[str, str]) -> bytes | None:
    """Return the bytes of ``rel`` at ``ref``, or None when the path is absent there."""
    result = subprocess.run(
        ["git", "show", f"{ref}:{rel}"],
        cwd=str(repo_root),
        capture_output=True,
        env=env,
    )
    return result.stdout if result.returncode == 0 else None


#: Highest exit status ``git merge-file`` uses for a merge it performed (the
#: conflict count, truncated). Anything outside ``0..127`` is an error: it could
#: not merge the content at all (binary content exits 255), or it died.
_MERGE_FILE_MAX_CONFLICTS = 127


def _three_way_merge_favouring_target(
    repo_root: Path,
    merge_base: str,
    target_branch: str,
    source_branch: str,
    rel: str,
    env: dict[str, str],
) -> bytes | None:
    """3-way merge base/target/lane for ``rel``, resolving conflicts toward TARGET.

    Returns the merged bytes, or None when the target has no blob for ``rel`` (a
    delete) or ``git merge-file`` cannot merge the content (binary) — leave the
    squash result untouched. Uses ``git merge-file --ours`` so
    the lane's *disjoint* edits are unioned in losslessly and only genuinely
    *overlapping* hunks resolve to the target copy. This is the #3942 fix done
    without the data loss a wholesale target-blob overwrite would cause in the
    both-sides-advanced case (a lane edit to a different section must survive).

    Caveat — no common ancestor: when ``rel`` is add/add (absent at the merge-base
    and independently created on both sides), there is no base to anchor a disjoint
    union, so ``merge-file`` treats the whole file as one conflicting region and the
    target wins wholesale (favour-target policy). This is deliberately confined
    to paths selected by the PRIMARY planning-artifact authority.
    """
    import tempfile

    target_blob = _blob_at(repo_root, target_branch, rel, env)
    if target_blob is None:
        return None
    lane_blob = _blob_at(repo_root, source_branch, rel, env)
    if lane_blob is None:
        # Lane never had / deleted the path — no lane edits to union; target stands.
        return target_blob
    base_blob = _blob_at(repo_root, merge_base, rel, env) or b""
    with tempfile.TemporaryDirectory(prefix="kitty-3way-") as td:
        tp = Path(td) / "target"
        bp = Path(td) / "base"
        lp = Path(td) / "lane"
        tp.write_bytes(target_blob)
        bp.write_bytes(base_blob)
        lp.write_bytes(lane_blob)
        # --ours resolves every conflicting hunk toward `tp` (target) and still
        # applies lane's non-conflicting hunks; the merge is written into `tp`.
        # With --ours a text merge exits 0 (conflicting hunks resolve to target);
        # without a favour flag it would be the conflict count, capped at 127.
        # Any other status means git could not merge the content at all (a
        # binary blob under ``contracts/**``): neither side's edit can be kept, so
        # return None and let the callers leave the squash result alone -- an
        # explicit conflict stays a blocker instead of recency silently picking a
        # winner and dropping the other side's change.
        merged = subprocess.run(
            ["git", "merge-file", "-q", "--ours", str(tp), str(bp), str(lp)],
            cwd=str(repo_root),
            capture_output=True,
            env=env,
        )
        if not 0 <= merged.returncode <= _MERGE_FILE_MAX_CONFLICTS:
            return None
        return tp.read_bytes()


def _preserve_target_newer_planning_artifacts(
    repo_root: Path,
    worktree: Path,
    source_branch: str,
    target_branch: str,
    env: dict[str, str],
) -> list[str]:
    """Restore target-newer PRIMARY-partition planning files into the squash commit (#3942).

    PRIMARY-partition planning artifacts (``spec.md`` / ``tasks/WP*.md`` and the
    rest of the partition) are authored on the primary/target surface and can
    legitimately carry a *newer* target copy than the mission branch. A merge
    driver cannot detect that — it sees only three blobs, no history — so the
    pure three-way rule in
    :func:`planning_recency.target_newer_primary_artifacts` names the paths the
    target owns. Each is re-resolved by a base/target/lane 3-way merge that
    favours the target on *overlapping* conflicts while preserving the lane's
    *disjoint* edits (never a wholesale target overwrite — that would drop a lane
    edit to a different section), and the squash commit is amended so the
    reconciled content lands in the SINGLE merge commit ``advance_branch_ref``
    fast-forwards to. Only paths whose reconciled content actually differs from
    the squash result are rewritten. Returns those repo-relative paths (operator
    report / FR-002).
    """
    from specify_cli.consolidation.planning_recency import target_newer_primary_artifacts

    target_newer = target_newer_primary_artifacts(repo_root, target_branch, source_branch)
    if not target_newer:
        return []
    merge_base = subprocess.run(
        ["git", "merge-base", target_branch, source_branch],
        cwd=str(repo_root),
        capture_output=True,
        text=True,
        env=env,
    )
    if merge_base.returncode != 0 or not merge_base.stdout.strip():
        return []
    merge_base_ref = merge_base.stdout.strip()
    restored: list[str] = []
    for rel in target_newer:
        rel_str = str(rel)
        reconciled = _three_way_merge_favouring_target(repo_root, merge_base_ref, target_branch, source_branch, rel_str, env)
        if reconciled is None:
            # Target deleted (or cannot read) the path — leave the squash result
            # untouched; the #3942 clobber is a content modify, not a delete.
            continue
        dest = worktree / rel_str
        # Rewrite only when the 3-way result actually differs from the squash
        # result: when git already merged losslessly there is nothing to preserve.
        current = dest.read_bytes() if dest.exists() else None
        if current == reconciled:
            continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(reconciled)
        add = subprocess.run(
            ["git", "add", "--", rel_str],
            cwd=str(worktree),
            capture_output=True,
            text=True,
            env=env,
        )
        if add.returncode != 0:
            raise RuntimeError(f"Failed to stage restored planning artifact {rel_str}: {add.stderr.strip()}")
        restored.append(rel_str)
    if restored:
        # ``--allow-empty``: when the mission's ONLY diffs were the older
        # planning copies we just restored to the target's version, the amended
        # tree equals the parent (target tip) — there is genuinely nothing to
        # integrate, but we keep the (empty) squash commit as the merge record
        # so the ref-advance + downstream bookkeeping stay uniform.
        # C-005 recorded exception: "the restored-bookkeeping amend in a consolidation worktree
        # (`commit --amend --only -- <restored>`)" -- path-scoped, so nothing else staged is swept in.
        amend = subprocess.run(
            commit_command(worktree, "commit", "--amend", "--only", "--no-edit", "--allow-empty", "--", *restored, env=env),
            cwd=str(worktree),
            capture_output=True,
            text=True,
            env=env,
        )
        if amend.returncode != 0:
            raise RuntimeError(f"Failed to amend squash commit with preserved planning artifacts: {amend.stderr.strip() or amend.stdout.strip()}")
        # FR-002 divergence report: surface the preservation to the operator
        # (never silent) — the target carried a newer copy than the mission
        # branch for these PRIMARY-partition planning artifacts (#3942).
        print(
            f"Notice (#3942): preserved target-newer planning artifact(s) the squash would otherwise have clobbered: {', '.join(restored)}",
            file=sys.stderr,
        )
    return restored


def _unmerged_paths(
    worktree: Path,
    env: dict[str, str],
) -> tuple[str, ...]:
    """Return deterministic repo-relative paths still unresolved in the index."""
    try:
        unmerged = changed_paths(worktree, diff_filter="U", env=env)
    except GitCommandError as exc:
        # Guard: the caller refuses the merge when the conflict set is unknown.
        raise RuntimeError(f"Could not inspect squash merge conflicts: {exc.stderr.strip()}") from exc
    return tuple(sorted(str(path) for path in unmerged))


def own_mission_dir_names(repo_root: Path, mission_slug: str | None) -> frozenset[str] | None:
    """The merging Mission's ``kitty-specs/`` directory names, or ``None`` when no Mission is named.

    The single authority is :func:`mission_dir_aliases` (the slug plus a coordination
    ``<slug>-<mid8>`` name), read from the repository root checkout *repo_root*.
    """
    if mission_slug is None:
        return None
    from specify_cli.missions._read_path_resolver import mission_dir_aliases

    names: frozenset[str] = frozenset(mission_dir_aliases(repo_root, mission_slug))
    return names


#: The one rule id for a conflicted status file of ANOTHER Mission (#7887, #7929): it keeps the
#: side nearer the target and is never reduced or union-merged. Two seams apply it:
#:
#: * :func:`_keep_receiving_side` (``status.json``, stage 2 "ours"): the squash seam
#:   (Mission branch merged INTO the target) and the lane -> Mission merge (lane merged INTO the
#:   Mission branch), so the receiving side is the one nearer the target.
#: * ``lanes.auto_rebase`` (``status.json`` and ``status.events.jsonl``, stage 3 "theirs"): the
#:   auto-rebase runs ``git merge <mission branch>`` INSIDE the lane checkout, so the incoming
#:   side is the one nearer the target.
#:
#: Outside the auto-rebase, another Mission's ``status.events.jsonl`` is union-merged by its
#: ``spec-kitty-event-log`` driver and never conflicts, so it is not resolved here: a foreign
#: change it carries on the squash and lane paths is caught by the reconciliation gate
#: (``spec-kitty consolidate``) or the ``orchestrator-api consolidate-mission`` preflight, both
#: ``OTHER_MISSION_STATUS_CHANGED`` (#7930).
RULE_ID_OTHER_MISSION_STATUS = "R-OTHER-MISSION-STATUS-KEEP-TARGET-SIDE"


def is_other_mission_path(rel: str, own_dir_names: frozenset[str] | None) -> bool:
    """Whether repo-relative *rel* lies in ANOTHER Mission's ``kitty-specs/<dir>/`` (#7887, #7929).

    ``own_dir_names`` are the merging Mission's own directory names (``mission_dir_aliases``:
    the slug plus a coordination ``<slug>-<mid8>`` name). ``None`` means the caller did not
    name its Mission, and no path counts as another Mission's.
    """
    if own_dir_names is None:
        return False
    parts = Path(rel).parts
    return len(parts) >= 3 and parts[0] == KITTY_SPECS_DIR and parts[1] not in own_dir_names


def _keep_receiving_side(worktree: Path, rel: str, env: dict[str, str]) -> bool:
    """Resolve one unmerged path to the receiving side (stage 2), never reducing it (#7929).

    Used for another Mission's ``status.json`` (rule :data:`RULE_ID_OTHER_MISSION_STATUS`): its
    bytes are that Mission's archive, and on these merges (Mission branch into the target, lane
    into the Mission branch) stage 2 is the side nearer the target. A path
    present on disk is checked out from stage 2; a sparse-excluded one (a lane checkout) is
    staged through the index only and stays excluded. When the receiving side deleted it,
    the deletion stands. ``False`` leaves the path unmerged.
    """
    stages = unmerged_stages(worktree, rel, env)
    if not stages:
        return False
    on_disk = (worktree / rel).exists()
    if 2 not in stages:
        if not _git_in(worktree, ["update-index", "--force-remove", "--", rel], env):
            return False
        (worktree / rel).unlink(missing_ok=True)
        return True
    if on_disk:
        return _git_in(worktree, ["checkout", "--ours", "--", rel], env) and _git_in(worktree, ["add", "--", rel], env)
    ours = [entry for entry in index_entries(worktree, pathspecs=[rel], env=env) if entry.stage == 2 and str(entry.path) == rel]
    if len(ours) != 1:
        return False
    if not _git_in(worktree, ["update-index", "--cacheinfo", f"{ours[0].mode},{ours[0].oid},{rel}"], env):
        return False
    return _git_in(worktree, ["update-index", "--skip-worktree", "--", rel], env)


def reconcile_derived_status_snapshot_conflicts(
    worktree: Path,
    env: dict[str, str],
    *,
    own_dir_names: frozenset[str] | None = None,
) -> bool:
    """Regenerate any unmerged derived ``status.json`` from its union-merged event log.

    #4955 / #5160: ``status.json`` is a derived, disposable reduced snapshot of the
    append-only ``status.events.jsonl`` (the sole authority per the Status Model).
    The event log union-merges via its ``spec-kitty-event-log`` driver, but the
    snapshot carries no driver, so a both-sides divergence conflicts. A git
    ``merge=`` driver cannot fix this — it would see only ``status.json``'s own
    blobs, never the merged sibling event log — so the reconciliation is a
    post-merge regeneration at the seam: when EVERY still-unmerged path is a
    ``status.json`` snapshot, regenerate each from its (now union-merged) event log
    via the single canonical authority
    (:func:`specify_cli.status.reconcile_status_snapshot`) and stage it, so the
    caller can complete the merge instead of failing closed on a disposable view.

    This is the ONE authority both the mission→target squash seam
    (:func:`_run_squash_merge`) and lane allocation
    (``worktree_allocator``) use, so the reduce→materialize logic is never forked.

    Returns ``True`` when there were unmerged paths and ALL of them were derived
    snapshots that were regenerated + staged; ``False`` when there is nothing to
    resolve OR any unmerged path is a non-derived (genuinely divergent) artifact —
    in which case the caller MUST fail closed (no green-washing of a real conflict).

    #7929: with ``own_dir_names`` (the merging Mission's own directory names), another
    Mission's snapshot is never regenerated: it keeps the receiving side's bytes
    (:func:`_keep_receiving_side`), since reducing it rewrites a landed Mission's archive.
    """
    from specify_cli.status import SNAPSHOT_FILENAME

    unmerged = _unmerged_paths(worktree, env)
    if not unmerged:
        return False
    if any(Path(rel).name != SNAPSHOT_FILENAME for rel in unmerged):
        return False
    for rel in unmerged:
        # Fail closed if the snapshot was NOT actually regenerated: git leaves
        # conflict markers in an unmerged file, and there may be no authoritative
        # event log to derive from (absent, empty, or itself unmerged). In a lane
        # checkout the log is sparse-excluded from disk (Mission WP09), so it is
        # read from its merged index entry instead. Staging a non-regenerated
        # snapshot would commit conflict markers, so refuse and let the caller abort.
        if is_other_mission_path(rel, own_dir_names):
            if not _keep_receiving_side(worktree, rel, env):
                return False
        elif not _regenerate_snapshot(worktree, rel, env):
            return False
    # Never trust the add alone: only report success when the index is clean.
    return not _unmerged_paths(worktree, env)


def _regenerate_snapshot(worktree: Path, rel: str, env: dict[str, str]) -> bool:
    """Regenerate one unmerged ``status.json`` and stage it; ``False`` leaves it unmerged.

    When the merged event log is on disk, regenerate in place and ``git add``.
    In a lane checkout the status files are sparse-excluded (Mission WP09,
    FR-040, every topology with code lanes): the union-merged log is then a
    stage-0 index entry with no file on disk. Regenerate from that index blob
    in a scratch directory and stage the result through the index only, so
    the lane checkout keeps showing no status file.
    """
    from specify_cli.status import EVENTS_FILENAME, reconcile_status_snapshot

    if (worktree / rel).parent.joinpath(EVENTS_FILENAME).exists():
        return reconcile_status_snapshot((worktree / rel).parent) and _git_in(worktree, ["add", "--", rel], env)
    return _regenerate_snapshot_in_index(worktree, rel, env)


def _regenerate_snapshot_in_index(worktree: Path, rel: str, env: dict[str, str]) -> bool:
    """Stage a ``status.json`` regenerated from the index's merged event log, never touching disk.

    The snapshot is reduced in a scratch Mission directory of the same name
    that carries what an in-place regeneration would read beside the log: the
    Mission's ``meta.json`` (``mission_type`` / ``mission_number`` come from
    it) and the lane's own pre-merge snapshot (stage 2, whose recorded
    ``schema_version`` the reducer keys on). Nothing is written to disk in the
    checkout (the scratch log is seeded through the status store): the status-owned
    :func:`~specify_cli.status.materialize_snapshot` /
    :func:`~specify_cli.status.materialize_to_json` render it in memory.
    """
    import tempfile

    from specify_cli.status import EVENTS_FILENAME, materialize_snapshot, materialize_to_json, seed_scratch_event_log

    mission_rel = Path(rel).parent
    log = _index_blob(worktree, f":0:{(mission_rel / EVENTS_FILENAME).as_posix()}", env)
    # No merged log, or an empty one: no authoritative state to reduce (fail closed).
    if log is None or not log.strip():
        return False
    with tempfile.TemporaryDirectory(prefix="spec-kitty-status-") as scratch:
        scratch_dir = Path(scratch) / mission_rel.name
        scratch_dir.mkdir()
        try:
            seed_scratch_event_log(scratch_dir, log)
        except ValueError:
            return False  # an unreadable merged log: no authoritative state (fail closed)
        _seed_scratch(scratch_dir, "meta.json", _index_blob(worktree, f":0:{(mission_rel / 'meta.json').as_posix()}", env))
        _seed_scratch(scratch_dir, Path(rel).name, _index_blob(worktree, f":2:{rel}", env))
        snapshot = materialize_to_json(materialize_snapshot(scratch_dir)).encode("utf-8")
    blob = subprocess.run(["git", "hash-object", "-w", "--stdin"], cwd=str(worktree), input=snapshot, capture_output=True, env=env, check=False)
    if blob.returncode != 0:
        return False
    sha = blob.stdout.decode().strip()
    if not _git_in(worktree, ["update-index", "--cacheinfo", f"100644,{sha},{rel}"], env):
        return False
    # The conflicted copy git wrote to disk goes; the path stays excluded (skip-worktree).
    (worktree / rel).unlink(missing_ok=True)
    return _git_in(worktree, ["update-index", "--skip-worktree", "--", rel], env)


def _index_blob(worktree: Path, spec: str, env: dict[str, str]) -> bytes | None:
    """The bytes of one index entry (``:<stage>:<path>``), or ``None`` when there is none."""
    result = subprocess.run(["git", "show", spec], cwd=str(worktree), capture_output=True, env=env, check=False)
    return result.stdout if result.returncode == 0 else None


def _seed_scratch(scratch_dir: Path, name: str, content: bytes | None) -> None:
    if content is not None:
        (scratch_dir / name).write_bytes(content)


def _git_in(worktree: Path, args: list[str], env: dict[str, str]) -> bool:
    """Run ``git <args>`` in ``worktree``; return whether it succeeded."""
    result = subprocess.run(
        ["git", *args],
        cwd=str(worktree),
        capture_output=True,
        text=True,
        env=env,
    )
    return result.returncode == 0


def unmerged_stages(worktree: Path, rel: str, env: dict[str, str]) -> frozenset[int]:
    """The conflict stages (1 base, 2 ours, 3 theirs) the index holds for ``rel``.

    Read from the unmerged index entries themselves, so "this stage is absent"
    is a fact about the conflict (a deletion), never inferred from a failing
    probe. An empty set means the stage set is UNKNOWN: git failed, or ``rel``
    is not unmerged. Callers must then leave the path alone.
    """
    try:
        entries = index_entries(worktree, pathspecs=[rel], env=env)
    except GitCommandError:
        return frozenset()
    return frozenset(entry.stage for entry in entries if entry.stage and str(entry.path) == rel)


def resolve_target_owned_conflicts(worktree: Path, env: dict[str, str]) -> list[str]:
    """Resolve every unmerged target-owned path to stage 2 ("ours") (#5457).

    At each git-merge site that calls this, the worktree is checked out on the
    receiving side, so "ours" is the side whose project-global bookkeeping must
    survive: the mission branch (lane -> mission), the target (mission ->
    target) or the dependent lane (dependency-lane merge). A pre-fix upgrade
    committed a divergent ``.kittify/metadata.yaml`` on every branch; that copy
    is not lane work.

    * stage 2 present: ``git checkout --ours`` then ``git add``;
    * stage 2 absent from the unmerged entries (ours deleted the path):
      ``git rm``.

    Only paths for which :func:`is_target_owned_path` holds are touched (#4892:
    no ``-X ours`` / ``-X theirs``); every other unmerged path stays unmerged
    for the caller's existing fail-closed handling. A git failure -- including
    one reading the unmerged stages (:func:`unmerged_stages`) -- leaves that
    path unmerged too, never deleted. Returns the resolved paths, in sorted
    order.
    """
    resolved: list[str] = []
    for rel in _unmerged_paths(worktree, env):
        if not is_target_owned_path(rel):
            continue
        stages = unmerged_stages(worktree, rel, env)
        if not stages:
            continue
        if 2 in stages:
            done = _git_in(worktree, ["checkout", "--ours", "--", rel], env) and _git_in(worktree, ["add", "--", rel], env)
        else:
            done = _git_in(worktree, ["rm", "-q", "--", rel], env)
        if done:
            resolved.append(rel)
    return resolved


def _complete_merge_after_target_owned_resolution(
    worktree: Path,
    env: dict[str, str],
    *,
    own_dir_names: frozenset[str] | None = None,
) -> bool:
    """Resolve target-owned conflicts and commit the in-progress merge when nothing else is unmerged.

    FR-007: once the target-owned paths are resolved, a remainder made only of
    derived ``status.json`` snapshots is regenerated through
    :func:`reconcile_derived_status_snapshot_conflicts` (the same order as the
    squash and dependency-lane sites); any other remainder stays unmerged.

    Returns ``True`` only when at least one target-owned path was resolved, no
    unmerged path remains, and the merge-conclusion owner
    (:func:`specify_cli.git.merge_conclusion.conclude_in_progress_op`) committed
    it. Otherwise the merge is left in progress for the caller's existing abort path, and that
    includes a conflict set that cannot be read at all (``_unmerged_paths``
    raising ``RuntimeError``): an unknown conflict state fails closed.
    """
    try:
        if not resolve_target_owned_conflicts(worktree, env):
            return False
        if _unmerged_paths(worktree, env) and not reconcile_derived_status_snapshot_conflicts(worktree, env, own_dir_names=own_dir_names):
            return False
    except RuntimeError:
        return False
    return _conclude_ok(worktree, env)


def _conclude_ok(worktree: Path, env: dict[str, str]) -> bool:
    """Conclude the in-progress merge through the owner; ``False`` leaves it in progress for the caller's abort."""
    try:
        return bool(conclude_in_progress_op(worktree, env=env).returncode == 0)
    except MergeConclusionRefused:
        return False


def _resolve_planning_conflicts(
    repo_root: Path,
    worktree: Path,
    source_branch: str,
    target_branch: str,
    conflicting_paths: tuple[str, ...],
    env: dict[str, str],
) -> None:
    """Resolve only conflicts owned by the existing PRIMARY planning policy."""
    from specify_cli.consolidation.planning_recency import target_newer_primary_artifacts

    target_wins = target_newer_primary_artifacts(
        repo_root,
        target_branch,
        source_branch,
        changed_paths=conflicting_paths,
    )
    target_paths = {str(path) for path in target_wins}
    source_wins = target_newer_primary_artifacts(
        repo_root,
        source_branch,
        target_branch,
        changed_paths=(path for path in conflicting_paths if path not in target_paths),
    )
    resolutions = [(path, target_branch, source_branch) for path in target_wins] + [(path, source_branch, target_branch) for path in source_wins]
    if not resolutions:
        return
    merge_base = subprocess.run(
        ["git", "merge-base", target_branch, source_branch],
        cwd=str(repo_root),
        capture_output=True,
        text=True,
        env=env,
    )
    if merge_base.returncode != 0 or not merge_base.stdout.strip():
        return
    merge_base_ref = merge_base.stdout.strip()
    for path, preferred_branch, other_branch in resolutions:
        rel = str(path)
        reconciled = _three_way_merge_favouring_target(
            repo_root,
            merge_base_ref,
            preferred_branch,
            other_branch,
            rel,
            env,
        )
        if reconciled is None:
            # Preserve the historical #3942 scope: content reconciliation only.
            # A delete/modify ambiguity remains an explicit blocker.
            continue
        destination = worktree / rel
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(reconciled)
        staged = subprocess.run(
            ["git", "add", "--", rel],
            cwd=str(worktree),
            capture_output=True,
            text=True,
            env=env,
        )
        if staged.returncode != 0:
            raise RuntimeError(f"Failed to stage reconciled planning artifact {rel}: {staged.stderr.strip()}")


def _run_squash_merge(
    repo_root: Path,
    worktree: Path,
    source_branch: str,
    target_branch: str,
    env: dict[str, str],
    *,
    own_dir_names: frozenset[str] | None = None,
) -> bool:
    """Stage a squash merge of ``source_branch`` into the ``worktree`` index.

    Returns ``False`` when ``git merge --squash`` staged cleanly. Returns
    ``True`` when the squash conflicted and a reconciliation was needed to
    clear every unmerged path: the PRIMARY planning policy, the target-owned
    bookkeeping resolver (#5457) or the derived ``status.json`` regeneration
    (#4955). ``True`` does NOT promise staged content: when the reconciled index
    equals the target tree (for example a conflict set of only target-owned
    paths), nothing is staged and the caller reports an honest no-op.

    Raises :class:`_SquashMergeConflict` when a genuine conflict remains, and
    ``RuntimeError`` for a non-conflict failure or an unreadable conflict set.
    """
    # The squash records no ancestry: ``%O`` is the stale fork point after a reopen,
    # so the meta driver must keep its two-way rule here (#5460). Only this
    # subprocess opts out; every other pipeline git call stays base-aware.
    squash_env = _with_meta_two_way(env)
    result = subprocess.run(
        ["git", "merge", "--squash", source_branch],
        cwd=str(worktree),
        capture_output=True,
        text=True,
        env=squash_env,
    )
    if result.returncode == 0:
        return False

    conflicts = _unmerged_paths(worktree, env)
    if conflicts:
        _resolve_planning_conflicts(
            repo_root,
            worktree,
            source_branch,
            target_branch,
            conflicts,
            env,
        )
        conflicts = _unmerged_paths(worktree, env)
        # #5457: target-owned bookkeeping keeps the target's copy (stage 2).
        # It runs BEFORE the status reconcile, which declines any mixed set.
        if conflicts and resolve_target_owned_conflicts(worktree, env):
            conflicts = _unmerged_paths(worktree, env)
        # #4955: a both-sides-divergent DERIVED status.json is not a real conflict
        # — regenerate it from the union-merged event log and stage it, so a
        # routine snapshot divergence never blocks integration. Genuine
        # (non-derived) conflicts still fail closed below.
        if conflicts and reconcile_derived_status_snapshot_conflicts(worktree, env, own_dir_names=own_dir_names):
            conflicts = _unmerged_paths(worktree, env)
        if conflicts:
            raise _SquashMergeConflict(
                source_branch,
                target_branch,
                conflicts,
            )
        return True

    # A non-zero merge with no unresolved index paths is an operational error
    # (for example, a failed hook/driver), not a successful simulation.
    diagnostic = result.stderr.strip() or result.stdout.strip()
    raise RuntimeError(f"Squash merge of {source_branch} into {target_branch} failed: {diagnostic}")


def preview_mission_target_integration(
    repo_root: Path,
    source_branch: str,
    target_branch: str,
    *,
    strategy: MergeStrategy,
) -> MissionIntegrationPreview:
    """Simulate squash branch integration without committing or advancing refs.

    Scope: this previews ``source_branch`` (the current mission-branch tip)
    against ``target_branch``. It does NOT first consolidate the lane branches
    the way the real merge does (``_phase_merge_lanes``), so a conflict that
    lives only in an un-consolidated lane commit is invisible here — the real
    merge still fails closed on it. The forecast is a readiness signal, not a
    completeness guarantee.

    Missing refs retain the historical dry-run behavior: other preflights may
    still preview lifecycle/retention state before implementation has created a
    local mission branch.
    """
    if strategy != MergeStrategy.SQUASH or not _branch_exists(repo_root, source_branch) or not _branch_exists(repo_root, target_branch):
        return MissionIntegrationPreview()

    import tempfile

    tmp_path = Path(tempfile.mkdtemp(prefix="kitty-merge-preview-"))
    env = make_merge_env()
    with ExitStack() as stack:
        stack.enter_context(_ephemeral_merge_driver_activation(repo_root, restore_config=True))
        # The preview worktree is this function's own scratch checkout (tool-owned, #5965).
        stack.callback(remove_scratch_worktree, tmp_path, env=env)
        created = subprocess.run(
            ["git", "worktree", "add", "--detach", str(tmp_path), target_branch],
            cwd=str(repo_root),
            capture_output=True,
            text=True,
            env=env,
        )
        if created.returncode != 0:
            raise RuntimeError(f"Failed to create merge preview worktree: {created.stderr.strip()}")
        try:
            _run_squash_merge(
                repo_root,
                tmp_path,
                source_branch,
                target_branch,
                env,
            )
        except _SquashMergeConflict as exc:
            return MissionIntegrationPreview(exc.conflicting_paths)
        return MissionIntegrationPreview(squashed_tree=_write_index_tree(tmp_path, env))


def _write_index_tree(worktree: Path, env: dict[str, str]) -> str:
    """Write the *worktree*'s staged index as a tree object and return its id (no ref moves)."""
    written = subprocess.run(["git", "write-tree"], cwd=str(worktree), capture_output=True, text=True, env=env)
    if written.returncode != 0:
        raise RuntimeError(f"Failed to read the squash preview's staged tree: {written.stderr.strip()}")
    return written.stdout.strip()


def _merge_branch_into(
    repo_root: Path,
    source_branch: str,
    target_branch: str,
    *,
    strategy: MergeStrategy = MergeStrategy.MERGE,
    allow_noop_squash: bool = False,
    raise_on_unexpected_noop: bool = False,
    meta_two_way: bool = False,
    mission_slug: str | None = None,
) -> bool:
    """Merge source_branch into target_branch using a temporary worktree.

    Creates a detached worktree at the target branch tip, merges source
    into it using the specified strategy, then fast-forwards the target branch
    ref to the result. The main repo's checkout is never changed.

    Uses --detach to avoid "branch already checked out" errors when
    target_branch is the currently checked-out branch.

    Strategy behavior:
    - MERGE (default for lane→mission): ``git merge --no-ff``  — preserves structure
    - SQUASH: ``git merge --squash`` + explicit commit
    - REBASE: ``git rebase`` then fast-forward

    ``meta_two_way`` (mission→target only, default ``False``) runs the MERGE strategy's
    ``git merge`` with the ``meta.json`` driver's two-way opt-out, exactly as the SQUASH
    strategy always does: after a reopen the merge base of a mission→target merge is the
    stale original fork point (#5460). The REBASE strategy replays each commit on its real
    parent, so its driver runs stay base-aware.

    ``mission_slug`` names the Mission whose regenerable residue the ref advance may discard
    when it resyncs a checked-out worktree (#5965 / #5966). Without it, or when the Mission's
    stored topology is unreadable, nothing is treated as residue (the strictest answer).

    Raises RuntimeError on merge failure (including conflicts).
    """

    residue_context = mission_residue_context(repo_root, mission_slug)
    own_dir_names = own_mission_dir_names(repo_root, mission_slug)

    # Single environment authority for the lane-merge pipeline (AC-F1).
    _env = make_merge_env()

    # Seed the custom-driver ``info/attributes`` activation for the duration of
    # this ephemeral merge only, and remove the merge worktree on exit. The
    # activation is torn down when the ``with`` block closes (LIFO: worktree
    # removed first, then ``info/attributes`` restored) so it never persists into
    # a later ``auto_rebase`` (#2709/#2711 — see _ephemeral_merge_driver_activation).
    with ExitStack() as _stack:
        # #8097: the scratch directory is held alive by an OS lock for this merge, so a later run
        # can tell a killed run's leftover (prune_dead_merge_scratch) from a live one.
        tmp_path = _stack.enter_context(held_merge_scratch())
        _stack.enter_context(_ephemeral_merge_driver_activation(repo_root))
        # The merge worktree is this function's own scratch checkout (tool-owned, #5965).
        _stack.callback(remove_scratch_worktree, tmp_path, env=_env)

        # Create detached worktree at target branch tip.
        result = subprocess.run(
            ["git", "worktree", "add", "--detach", str(tmp_path), target_branch],
            cwd=str(repo_root),
            capture_output=True,
            text=True,
            env=_env,
        )
        if result.returncode != 0:
            raise RuntimeError(f"Failed to create merge worktree: {result.stderr.strip()}")

        if strategy == MergeStrategy.SQUASH:
            # The squash conclusion needs proof that this worktree started with nothing staged:
            # ``git merge --squash`` keeps whatever else is staged (FR-013).
            fresh = mint_fresh_worktree(tmp_path, _env)
            # #4892: ordinary source conflicts must remain visible. Registered
            # artifact drivers and the history-aware planning policy are the
            # only allowed auto-resolution authorities.
            try:
                planning_conflict_resolved = _run_squash_merge(
                    repo_root,
                    tmp_path,
                    source_branch,
                    target_branch,
                    _env,
                    own_dir_names=own_dir_names,
                )
            except RuntimeError:
                # ``git merge --squash`` leaves no MERGE_HEAD, so this abort is a
                # defensive no-op (it exits non-zero: "no merge to abort") — the
                # real cleanup is the ExitStack force-removing this scratch
                # worktree on the way out. Kept as a belt-and-braces reset of any
                # partially-staged index before the raise propagates.
                abort_scratch_merge(tmp_path, env=_env)
                raise
            # Squash merges do not record ancestry. On retry after a previous
            # successful squash, Git reports a clean index and a plain commit
            # would fail in this detached worktree with "Not currently on any
            # branch." Only explicit resume callers may treat that as
            # idempotent success; ordinary callers need a real merge result.
            staged = subprocess.run(
                ["git", "diff", "--cached", "--quiet"],
                cwd=str(tmp_path),
                capture_output=True,
                text=True,
                env=_env,
            )
            if staged.returncode == 0:
                # Nothing staged. #4892 review: when a planning (or, #5457,
                # target-owned / derived status) conflict resolves entirely to
                # the target copy, the target already contains the
                # mission's tree — a genuine no-op. NEVER force it through with an
                # ``--allow-empty`` commit (that fabricated an empty squash commit
                # and bypassed the FR-037 no-op check). Report the no-op so the
                # executor's zero-diff guard can adjudicate it.
                if planning_conflict_resolved or allow_noop_squash:
                    return False
                raise RuntimeError(
                    f"Squash merge of {source_branch} into {target_branch} "
                    "produced no changes; target may already contain this tree, and this run did not prove it landed it."
                )
            if staged.returncode not in (0, 1):
                raise RuntimeError(f"Could not inspect squash merge result for {source_branch} into {target_branch}: {staged.stderr.strip()}")
            # Commit the squashed result. There is guaranteed staged content here
            # (returncode == 1), so no ``--allow-empty`` is ever needed.
            result = conclude_in_progress_op(
                tmp_path,
                env=_env,
                message=f"feat({source_branch}): squash merge of mission",
                fresh=fresh,
            )
            if result.returncode != 0:
                raise RuntimeError(f"Squash commit into {target_branch} failed: {result.stderr.strip() or result.stdout.strip()}")
        elif strategy == MergeStrategy.REBASE:
            # Rebase source onto target in the isolated worktree, then
            # fast-forward target to the rebased detached HEAD. Do not check
            # out or rewrite source_branch in the user's main checkout.
            result = subprocess.run(
                ["git", "checkout", "--detach", source_branch],
                cwd=str(tmp_path),
                capture_output=True,
                text=True,
                env=_env,
            )
            if result.returncode != 0:
                raise RuntimeError(f"Failed to check out {source_branch} in merge worktree: {result.stderr.strip() or result.stdout.strip()}")
            # Rebase source on top of target. Rebase signs per the user's
            # commit.gpgsign; refuse an unusable signer before it starts (#5197).
            ensure_commit_signing_ready(tmp_path, env=_env)
            result = subprocess.run(
                ["git", "rebase", target_branch],
                cwd=str(tmp_path),
                capture_output=True,
                text=True,
                env=_env,
            )
            if result.returncode != 0:
                subprocess.run(
                    ["git", "rebase", "--abort"],
                    cwd=str(tmp_path),
                    capture_output=True,
                    env=_env,
                )
                raise RuntimeError(f"Rebase of {source_branch} onto {target_branch} failed: {result.stderr.strip() or result.stdout.strip()}")
            # Get the rebased HEAD SHA.
            rebased_sha = subprocess.run(
                ["git", "rev-parse", "HEAD"],
                cwd=str(tmp_path),
                capture_output=True,
                text=True,
                check=True,
                env=_env,
            ).stdout.strip()
            # Fast-forward the target branch to the rebased tip, resyncing any
            # worktree that has target_branch checked out (#1826 / AC-B2).
            # Coordination status residue is excluded from the dirty gate via
            # the single residue authority (FR-012 / #1878).
            advance_branch_ref(
                repo_root,
                target_branch,
                rebased_sha,
                env=_env,
                context=residue_context,
            )
            return True  # early return — ref already updated
        else:
            # MERGE strategy (default for lane→mission): no-ff merge commit.
            # The detached worktree sits at the target tip; capture it so a no-op
            # ("Already up to date") can be detected by an unchanged HEAD (#4997 Defect B).
            pre_merge_head = subprocess.run(
                ["git", "rev-parse", "HEAD"],
                cwd=str(tmp_path),
                capture_output=True,
                text=True,
                check=True,
                env=_env,
            ).stdout.strip()
            result = run_committing_op(
                tmp_path,
                "merge",
                [source_branch, "--no-edit", "-m", f"Merge {source_branch} into {target_branch}"],
                env=_with_meta_two_way(_env) if meta_two_way else _env,
            )
            # #5457: a conflict confined to target-owned bookkeeping resolves to
            # the receiving side (stage 2) and the merge completes; anything else
            # aborts and raises exactly as before.
            if result.returncode != 0 and not _complete_merge_after_target_owned_resolution(tmp_path, _env, own_dir_names=own_dir_names):
                abort_scratch_merge(tmp_path, env=_env)
                raise RuntimeError(f"Merge of {source_branch} into {target_branch} failed: {result.stderr.strip() or result.stdout.strip()}")
            post_merge_head = subprocess.run(
                ["git", "rev-parse", "HEAD"],
                cwd=str(tmp_path),
                capture_output=True,
                text=True,
                check=True,
                env=_env,
            ).stdout.strip()
            if post_merge_head == pre_merge_head:
                # "Already up to date": ``source_branch`` is already an ancestor of the
                # target, so ``git merge`` moved nothing — a genuine no-op. Report it as
                # ``changed=False`` (never the pre-#4997 always-True) so the caller's
                # ``already_applied`` is honest. For the mission→target integration
                # (``raise_on_unexpected_noop``) a no-op WITHOUT resume permission must fail
                # loud, mirroring the squash zero-staged path (#4997 Defect B / FR-037):
                # never silently reported as a successful integration (which stamped WPs
                # done and tore the mission down while the target kept none of the code).
                # The lane→mission consolidation, by contrast, has benign no-ops (a planning
                # lane carrying nothing new) — it does not raise.
                if raise_on_unexpected_noop and not allow_noop_squash:
                    raise RuntimeError(
                        f"Merge of {source_branch} into {target_branch} produced no changes; "
                        "target may already contain this tree, and this run did not prove it landed it."
                    )
                return False

        # #3942: after the squash (never for merge/rebase), preserve any
        # target-newer PRIMARY-partition planning artifact not already handled
        # during conflict resolution, amending it before the ref advances.
        if strategy == MergeStrategy.SQUASH:
            _preserve_target_newer_planning_artifacts(repo_root, tmp_path, source_branch, target_branch, _env)

        # Get the resulting commit SHA.
        merge_commit = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=str(tmp_path),
            capture_output=True,
            text=True,
            check=True,
            env=_env,
        ).stdout.strip()

        # Update the target branch ref to point to the merge commit, resyncing
        # any worktree that has target_branch checked out (#1826 / AC-B2).
        # Coordination status residue is excluded from the dirty gate via the
        # single residue authority (FR-012 / #1878).
        advance_branch_ref(
            repo_root,
            target_branch,
            merge_commit,
            env=_env,
            context=residue_context,
        )
        return True
