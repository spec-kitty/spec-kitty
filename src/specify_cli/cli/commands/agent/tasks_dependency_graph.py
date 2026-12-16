"""Dependent-gating / dependency-warning glue extracted from ``tasks.py``.

Behaviour-preserving seam extracted from ``tasks.py`` (issue #2058, WP05).
This module holds the *gating/warning glue* that sits on top of the dependency
graph library — it does NOT own the graph library itself. The
``core.dependency_graph`` call sites used by ``validate_workflow`` stay in
``tasks.py``; this seam only re-imports ``build_dependency_graph`` /
``get_dependents`` for the dependent-warning path that ``move_task`` drives.

Contents:

- :func:`compute_incomplete_dependents` — pure: given a WP id, feature dir and a
  prebuilt dependency graph, return the dependents that are not yet complete.
  Testable without the full ``move_task`` flow.
- :func:`_check_dependent_warnings` — renders the for_review dependency alert by
  composing :func:`compute_incomplete_dependents` with workspace resolution.
- :func:`_behind_commits_touch_only_planning_artifacts` — git subprocess helper
  that keeps lane transitions from being blocked by planning-only commits.
- :func:`_count_behind_commits_outside_planning_artifacts` — #3940 companion:
  counts behind-commits touching files outside the ledger trees so the block
  guidance reports source divergence, not the raw commit count.

One-way import rule (INV-2): this module MUST NOT import from
``specify_cli.cli.commands.agent.tasks``. ``tasks.py`` imports from here.
"""

from __future__ import annotations

import contextlib
import logging
from pathlib import Path

from specify_cli.cli.console import console

from specify_cli.core.dependency_graph import build_dependency_graph, get_dependents
from specify_cli.core.paths import get_main_repo_root
from specify_cli.core.vcs.git import (
    git_diff_names_checked,
    git_merge_base,
    git_rev_list_count,
)
from specify_cli.status import Lane, resolve_lane_alias
from specify_cli.status_lanes import REVIEWED_LANES, TERMINAL_LANES
from specify_cli.workspace.context import MISSION_BRANCH_CHECKOUT_KIND, ResolvedWorkspace, is_shared_checkout_kind, resolve_workspace_for_wp

logger = logging.getLogger(__name__)

__all__ = [
    "compute_incomplete_dependents",
    "_check_dependent_warnings",
    "_behind_commits_touch_only_planning_artifacts",
    "_count_behind_commits_outside_planning_artifacts",
]


# #3940: roots of the ledger/planning trees whose commits never count as
# source divergence in the lane-currency check. Whole trees, not per-mission
# subtrees — a missions-family target branch carries the orchestrator's
# ledger commits for every mission on the branch.
_PLANNING_LEDGER_ROOTS = ("kitty-specs/", ".kittify/")

#: A dependent in one of these lanes no longer needs the dependency's newer base.
_FINISHED_DEPENDENT_LANES = REVIEWED_LANES | TERMINAL_LANES



_ROUTE_REOPEN = "reopen"
_ROUTE_IMPLEMENT = "implement"
_ROUTE_MERGE = "merge"


def _refresh_route(lane_state: str, *, sync_available: bool) -> str:
    """The one rule for how a behind lane takes in new commits (#7927).

    ``approved`` / ``done``: reopen first (``implement`` refuses an approved WP, #7754, and a
    commit past the approval stamp is refused at ``consolidate``). Otherwise re-enter the WP
    when the lane sync point refreshes it, else a manual ``git merge``. Never ``git rebase``.
    Both the pre-review refusal and the Dependency Alert read this.
    """
    if resolve_lane_alias(lane_state) in (Lane.APPROVED, Lane.DONE):
        return _ROUTE_REOPEN
    return _ROUTE_IMPLEMENT if sync_available else _ROUTE_MERGE


def _lane_refresh_lines(
    worktree_path: Path,
    check_branch: str,
    mission_slug: str,
    wp_id: str,
    target_lane: str,
    *,
    syncs_from_check_branch: bool,
) -> list[str]:
    """How to bring a behind lane up to date without rewriting its history, ending with the retry (#7927).

    A lane's history holds the merge commits its claim made from its dependency lanes. ``git rebase``
    linearises them and gives every dependency commit a new SHA, so a later lane
    that merges this lane and the original dependency lanes meets two copies of the
    same change, so no remedy here rebases.

    * **Lane sync point** (*syncs_from_check_branch*): re-entering the WP
      (``agent action implement``) merges the coordination branch, which is the branch
      this lane is checked against, into the lane. That is the remedy.
    * **An ``approved`` / ``done`` move** first reopens the WP. ``implement`` refuses an
      approved WP (#7754) and re-entering an ``in_review`` one sends it back to
      ``in_progress``; and a commit added after the approval stamp is refused at
      ``consolidate`` (``LANE_MOVED_AFTER_APPROVAL``), so the refresh costs a re-review
      whichever way it is made. The route is printed one command per line.
    * **No CLI route** (not *syncs_from_check_branch*): a Mission without a
      coordination branch has no sync point (re-entry commits through ``safe_commit``
      and merges nothing), and a lane checked against another base (an explicit
      ``--base``, or the remote lane ref) is not refreshed by the coordination-branch
      sync. No ``spec-kitty`` command merges that base into the lane, so the remedy is a
      ``git merge --no-edit`` in the lane checkout, and the text says why.
    """
    route = _refresh_route(target_lane, sync_available=syncs_from_check_branch)
    retry = f"spec-kitty agent tasks move-task {wp_id} --to {target_lane} --mission {mission_slug}"
    if syncs_from_check_branch:
        refresh = [f"  spec-kitty agent action implement {wp_id} --mission {mission_slug} --agent <agent>"]
        conflict = "If it stops on a conflict, resolve it in the lane checkout it names and commit the merge there."
    else:
        refresh = [f"  cd {worktree_path}", f"  git merge --no-edit {check_branch}"]
        conflict = (
            f"No spec-kitty command refreshes this lane from {check_branch} (the lane sync point merges only the "
            "Mission's coordination branch, and this lane is not checked against one), so merge it by hand; "
            "a rebase would rewrite the merges of its dependency lanes."
        )
    if route != _ROUTE_REOPEN:
        lead = "Refresh the lane before review (this merges the new commits into the lane; never rebase it):"
        return [lead, *refresh, conflict, "", f"Then retry: {retry}"]
    reopen = f"  spec-kitty agent tasks move-task {wp_id} --to planned --review-feedback-file <file> --mission {mission_slug}"
    reclaim = [f"  spec-kitty agent action implement {wp_id} --mission {mission_slug} --agent <agent>"] if not syncs_from_check_branch else []
    return [
        f"A commit added to the lane after its review is refused at consolidate, so {wp_id} is reopened and "
        "reviewed again (this costs a re-review). Run, in order:",
        reopen,
        *reclaim,
        *refresh,
        conflict,
        f"  spec-kitty agent tasks move-task {wp_id} --to for_review --mission {mission_slug}",
        f"Then an independent reviewer reviews {wp_id} again; once approved, retry: {retry}",
    ]


def _coordination_branch(main_repo_root: Path, mission_slug: str) -> str | None:
    """The Mission's coordination branch, or ``None`` when it has none or its metadata cannot be read."""
    from mission_runtime import MissionArtifactKind, placement_seam

    from specify_cli.cli.commands.agent.workflow import _load_coord_branch_meta

    try:
        meta_dir = placement_seam(main_repo_root, mission_slug).read_dir(MissionArtifactKind.PRIMARY_METADATA)
    except Exception:  # noqa: BLE001 -- an unresolvable Mission falls back to the manual merge remedy
        logger.debug("Could not resolve the metadata of %s for the lane refresh remedy", mission_slug, exc_info=True)
        return None
    coord_branch, mission_id, mid8 = _load_coord_branch_meta(meta_dir)
    return coord_branch if coord_branch and mission_id and mid8 else None


def _lane_syncs_from(main_repo_root: Path, mission_slug: str, check_branch: str) -> bool:
    """Whether re-entering a WP of this Mission merges *check_branch* into its lane (the lane sync point).

    Re-entering a WP (``agent action implement``) commits its claim on the coordination
    branch and then merges that branch into the lane (``_commit_workflow_change`` ->
    ``sync_lane_after_coordination_commit``). That refreshes the lane from
    *check_branch* only when *check_branch* IS that coordination branch.
    """
    coord_branch = _coordination_branch(main_repo_root, mission_slug)
    return coord_branch is not None and coord_branch == check_branch


def _read_wp_lanes(feature_dir: Path) -> dict[str, Lane]:
    """Each WP's lane from the canonical event log; empty when it cannot be read."""
    try:
        from specify_cli.status import read_events as _dw_read_events
        from specify_cli.status import reduce as _dw_reduce

        _dw_events = _dw_read_events(feature_dir)
        _dw_snapshot = _dw_reduce(_dw_events) if _dw_events else None
        _dw_lanes: dict[str, Lane] = {}
        if _dw_snapshot:
            for _dw_wp_id, _dw_state in _dw_snapshot.work_packages.items():
                _dw_lanes[_dw_wp_id] = Lane(_dw_state.get("lane", Lane.PLANNED))
    except Exception:
        _dw_lanes = {}
    return _dw_lanes


def compute_incomplete_dependents(wp_id: str, feature_dir: Path, graph: dict[str, list[str]]) -> list[str]:
    """Return dependents of ``wp_id`` that are not yet complete (pure).

    Reads the canonical event log under ``feature_dir`` to resolve each
    dependent's lane and returns the subset that is not yet reviewed
    (``approved`` / ``done``) or ``canceled``: a dependent still under review
    or blocked was built on the older base too. Extracted from the ``move_task`` for_review
    dependent-warning path so the gating logic is testable without driving the
    full command flow.

    Args:
        wp_id: Work package whose dependents are inspected.
        feature_dir: Mission directory holding the status event log.
        graph: Dependency adjacency list from :func:`build_dependency_graph`.

    Returns:
        Dependent WP ids that are incomplete, in graph order.
    """
    dependents = get_dependents(wp_id, graph)
    if not dependents:
        return []

    _dw_lanes = _read_wp_lanes(feature_dir)

    incomplete = []
    for dep_id in dependents:
        # Skip any dependent we cannot read; behavior-preserving with the prior
        # ``try/except: continue`` (S110 is globally ignored as redundant with
        # this contextlib form, see pyproject [tool.ruff.lint].ignore).
        with contextlib.suppress(Exception):
            lane = _dw_lanes.get(dep_id, Lane.PLANNED)

            if resolve_lane_alias(lane) not in _FINISHED_DEPENDENT_LANES:
                incomplete.append(dep_id)

    return incomplete


def _check_dependent_warnings(repo_root: Path, mission_slug: str, wp_id: str, target_lane: str, json_mode: bool) -> None:
    """Display warning when WP moves to for_review and has incomplete dependents.

    Args:
        repo_root: Repository root path
        mission_slug: Feature slug (e.g., "010-lane-only-runtime")
        wp_id: Work package ID (e.g., "WP01")
        target_lane: Target lane being moved to
        json_mode: If True, suppress Rich console output
    """
    # Only warn when moving to for_review
    if target_lane != Lane.FOR_REVIEW:
        return

    # Don't show warnings in JSON mode
    if json_mode:
        return

    # Write path: keep main-repo-root resolution so canonical serialization
    # pins to the primary checkout regardless of where the operator stands.
    main_repo_root = get_main_repo_root(repo_root)
    # late import — keeps cold-start cost low
    from mission_runtime import MissionArtifactKind, placement_seam

    # read-surface-ssot-closeout WP08 / FR-001 / NFR-001: route the kind-blind
    # resolve_feature_dir_for_mission STATUS leg onto the kind-aware placement
    # seam. STATUS_STATE stays on the topology-aware (coord-aware) partition —
    # the SAME resolution resolve_feature_dir_for_mission produced for this
    # read — so read_events inside compute_incomplete_dependents keeps reading
    # the coordination worktree's event log for a coord-topology mission.
    feature_dir = placement_seam(main_repo_root, mission_slug).read_dir(
        MissionArtifactKind.STATUS_STATE
    )
    # WP06 / FR-004 / C-001 per-leg split: build_dependency_graph reads tasks/ from PRIMARY
    # (WORK_PACKAGE_TASK-partition); compute_incomplete_dependents reads status.events.jsonl
    # from the coord-aware feature_dir above.  Do NOT change build_dependency_graph's signature
    # — route by passing primary_dir at the CALLER only. The out-of-loop callers (policy/
    # merge_gates) now apply this SAME per-leg reroute at their own call sites (#3439 / FR-003
    # /FR-005 lifted the earlier C-009 deferral).
    primary_dir = placement_seam(main_repo_root, mission_slug).read_dir(
        MissionArtifactKind.WORK_PACKAGE_TASK
    )

    # Build dependency graph from PRIMARY (tasks/ lives there, not on coord husk).
    try:
        graph = build_dependency_graph(primary_dir)
    except Exception:
        # If we can't build the graph, skip warnings
        return

    incomplete = compute_incomplete_dependents(wp_id, feature_dir, graph)

    if incomplete:
        current_workspace = resolve_workspace_for_wp(main_repo_root, mission_slug, wp_id)
        lanes = _read_wp_lanes(feature_dir)
        has_coordination = _coordination_branch(main_repo_root, mission_slug) is not None
        moved_write_branch = _moved_wp_write_branch(main_repo_root, mission_slug, current_workspace)
        console.print("\n[yellow]⚠️  Dependency Alert[/yellow]")
        console.print(f"{', '.join(incomplete)} depend on {wp_id} (not yet done)")
        console.print("\nIf changes are requested during review:")
        console.print("  1. Notify dependent WP agents")
        console.print("  2. Dependent workspaces may need to incorporate your changes")
        for dep in incomplete:
            dep_workspace = resolve_workspace_for_wp(main_repo_root, mission_slug, dep)
            dep_lane = lanes.get(dep, Lane.PLANNED)
            for line in _dependent_rebase_lines(
                dep,
                dep_workspace,
                current_workspace,
                mission_slug=mission_slug,
                dep_lane=dep_lane,
                has_coordination=has_coordination,
                moved_write_branch=moved_write_branch,
            ):
                console.print(line)
        console.print()


def _moved_wp_write_branch(main_repo_root: Path, mission_slug: str, current_workspace: ResolvedWorkspace) -> str | None:
    """The branch the moved WP's changes are on, or ``None`` when it cannot be decided (#7332).

    A lane WP's own lane branch. A planning-lane WP has no lane branch (``branch_name`` is
    ``None``); its changes are on the planning lane's write branch, the one rule
    :func:`mission_runtime.planning_write_ref` (looked up at call time). Any failure to read the
    lanes manifest or decide that branch yields ``None``: the alert then names no base rather
    than a wrong one.
    """
    if current_workspace.branch_name is not None:
        return str(current_workspace.branch_name)
    import mission_runtime

    from specify_cli.lanes.persistence import read_lanes_json

    try:
        lanes_dir = mission_runtime.placement_seam(main_repo_root, mission_slug).read_dir(mission_runtime.MissionArtifactKind.LANE_STATE)
        manifest = read_lanes_json(lanes_dir)
        if manifest is None or not manifest.target_branch:
            return None
        return str(mission_runtime.planning_write_ref(main_repo_root, mission_slug, str(manifest.target_branch)).branch)
    except Exception:  # noqa: BLE001 -- an undecidable base is reported as unresolved, never guessed
        logger.debug("Could not decide the planning write branch of %s for the Dependency Alert", mission_slug, exc_info=True)
        return None


_SYNCABLE_DEPENDENT_LANES = frozenset({Lane.PLANNED, Lane.CLAIMED, Lane.IN_PROGRESS})
"""Dependent states whose re-entry runs the lane sync point (``in_review`` would be sent back, #7754)."""


def _dependent_rebase_lines(
    dep: str,
    dep_workspace: ResolvedWorkspace,
    current_workspace: ResolvedWorkspace,
    *,
    mission_slug: str,
    dep_lane: str,
    has_coordination: bool,
    moved_write_branch: str | None = None,
) -> list[str]:
    """The Dependency Alert lines telling the agent of dependent *dep* how to take the changes in.

    #7927: the command follows :func:`_refresh_route`, the rule the pre-review refusal uses:
    reopen an ``approved`` / ``done`` dependent; re-enter (the lane sync point, which merges the
    dependency lanes' tips into *dep*'s lane) only on a coordination Mission for a dependent not
    yet under review; otherwise a manual ``git merge``. Never ``git rebase``.

    #7332: a dependent that shares the moved WP's checkout needs no refresh, and no line ever
    names a ``None`` base. The moved WP's base is its lane branch, else *moved_write_branch*
    (the planning lane's write branch, :func:`_moved_wp_write_branch`). With neither, the
    re-entry line names no base and the manual merge says the base is unresolved instead of
    printing a command.
    """
    if dep_workspace.resolution_kind == MISSION_BRANCH_CHECKOUT_KIND:
        # #7860: a default Mission's planning lane works on its Mission branch, in the checkout
        # holding it; it has no lane worktree of its own to rebase.
        return [f"     {dep}: planning-lane workspace on {dep_workspace.planning_branch_label} ({dep_workspace.worktree_path}) — no rebase needed"]
    if dep_workspace.branch_name is None:
        # Planning-lane WP: operates in the repository root checkout, no worktree
        # to rebase. The planning workspace is up to date with the target branch.
        return [f"     {dep}: planning-lane workspace (repository root checkout) — no rebase needed; ensure the target branch is up to date"]
    if dep_workspace.branch_name == current_workspace.branch_name:
        return [f"     {dep}: shares {current_workspace.branch_name} (same lane, no separate rebase command)"]
    if is_shared_checkout_kind(dep_workspace.resolution_kind) and dep_workspace.worktree_path == current_workspace.worktree_path:
        # #7332: a single_branch Mission's code WP can share the repository root checkout with a
        # planning WP whose branch_name is None; it already sees the moved WP's changes.
        return [f"     {dep}: shares the checkout of {current_workspace.wp_id} ({dep_workspace.worktree_path}) — no separate refresh needed"]
    base = current_workspace.branch_name or moved_write_branch
    sync = has_coordination and resolve_lane_alias(dep_lane) in _SYNCABLE_DEPENDENT_LANES
    route = _refresh_route(dep_lane, sync_available=sync)
    implement = f"spec-kitty agent action implement {dep} --mission {mission_slug} --agent <agent>"
    if route == _ROUTE_REOPEN:
        return [
            f"     {dep} ({dep_lane}): do not commit to its lane by hand (consolidate would refuse a lane moved past its approval). Reopen it and review it again:",
            f"       spec-kitty agent tasks move-task {dep} --to planned --review-feedback-file <file> --mission {mission_slug}",
            f"       {implement}",
            f"       spec-kitty agent tasks move-task {dep} --to for_review --mission {mission_slug}",
        ]
    if route == _ROUTE_IMPLEMENT:
        if current_workspace.branch_name is None:
            # The sync point merges the coordination branch, not the moved WP's own branch, so a
            # planning-lane WP's write branch is not named here (#7332).
            return [f"     {dep} ({dep_lane}): re-enter it to take in {current_workspace.wp_id}'s changes (never rebase): {implement}"]
        return [f"     {dep} ({dep_lane}): re-enter it, which merges {current_workspace.branch_name} into {dep_workspace.branch_name} (never rebase): {implement}"]
    if base is None:
        return [
            f"     {dep} ({dep_lane}): merge {current_workspace.wp_id}'s changes into its lane by hand once its base is known; "
            f"the branch {current_workspace.wp_id} writes to could not be resolved, so no command is printed (never rebase)."
        ]
    return [
        f"     {dep} ({dep_lane}): merge {base} into its lane by hand (a rebase would rewrite its dependency merges):",
        f"       cd {dep_workspace.worktree_path}",
        f"       git merge --no-edit {base}",
    ]


def _behind_commits_touch_only_planning_artifacts(
    worktree_path: Path,
    check_branch: str,
    mission_slug: str,  # noqa: ARG001 — kept for the injected-callable signature (#3940)
) -> bool:
    """Return True when upstream commits only touch planning/status files.

    This prevents lane transitions from being blocked by commits that update
    task metadata on the planning branch (for example mark-status/move-task).

    Diffs ``merge_base..check_branch`` — the diff TARGET is ``check_branch``,
    not ``HEAD`` (mission merge-base-diff-ssot-01KX44SD, F1 guard). The
    merge-base step routes through the canonical two-ref
    ``core.vcs.git.git_merge_base`` primitive, which eliminates any risk of
    this site ever drifting onto the HEAD-relative ``merge_base_changed_files``
    convenience (that convenience computes ``mb..HEAD`` and would silently
    invert which commits are inspected).

    Fully consolidated onto the shared surface: the diff step uses
    ``core.vcs.git.git_diff_names_checked``, the fail-CLOSED variant that
    returns ``None`` on a diff subprocess failure (→ ``False``, block) as
    distinct from an empty tuple on a genuinely empty diff (→ ``True``,
    non-blocking). This resolves the prior NFR-002 exception where the diff
    stayed a direct subprocess call because ``git_diff_names`` collapsed
    "failed" and "empty" into the same empty tuple.

    #3940: the ledger trees are matched WHOLE — ``kitty-specs/`` and
    ``.kittify/`` at the root, not per-mission subtrees. A missions-family
    target branch carries the orchestrator's ledger/planning commits for
    *every* mission on the branch, so a lane can sit "behind" by dozens of
    commits that touch zero source paths; counting those as divergence forced
    a pointless rebase across ~90 ledger-only commits (the #3940 report). The
    check therefore decides "behind" on source divergence, not commit count.
    """
    merge_base = git_merge_base(worktree_path, "HEAD", check_branch)
    if merge_base is None:
        return False

    # Compare merge-base..check_branch to inspect only commits that HEAD is
    # behind on (the branch, not HEAD, is the diff target). Fail-closed: a diff
    # failure (None) blocks; a genuinely empty diff (()) is non-blocking.
    changed = git_diff_names_checked(worktree_path, merge_base, check_branch)
    if changed is None:
        return False

    changed_files = list(changed)
    if not changed_files:
        return True

    # #3940: whole-tree ledger roots (see _PLANNING_LEDGER_ROOTS).
    return all(path.startswith(_PLANNING_LEDGER_ROOTS) for path in changed_files)


def _count_behind_commits_outside_planning_artifacts(
    worktree_path: Path,
    check_branch: str,
    behind_count: int,
) -> int:
    """Count behind-commits touching files outside the ledger trees (#3940).

    One fail-closed ``git_rev_list_count`` call over ``HEAD..check_branch``
    with the ledger roots excluded via pathspecs, so the block guidance
    reports *source* divergence — the number of commits the lane actually
    has to rebase across — instead of the raw behind count, which is
    dominated by orchestrator ledger commits.

    Args:
        worktree_path: Lane worktree whose HEAD is behind.
        check_branch: The branch the lane is measured against.
        behind_count: The raw behind count, used as the fail-open fallback
            when the count cannot be determined (the transition already
            blocks in that state, so the message just stays conservative).

    Returns:
        The number of behind commits touching at least one file outside
        ``kitty-specs/`` and ``.kittify/``, or ``behind_count`` on failure.
    """
    pathspecs = (".", *(f":(exclude){root.rstrip('/')}" for root in _PLANNING_LEDGER_ROOTS))
    counted = git_rev_list_count(worktree_path, f"HEAD..{check_branch}", pathspecs=pathspecs, full_history=True)
    if counted is None:
        return behind_count
    return counted
