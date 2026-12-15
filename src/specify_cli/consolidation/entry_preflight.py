"""Unlocked entry preflight: everything that refuses before the lock is taken.

Resolves the run's status directory and the lanes manifest (including the
``--skip-lanes`` synthesis), refuses a protected status target before any branch
moves (``PROTECTED_BRANCH_REFUSED``), and runs the refuse-before-destroy
working-tree preflight (#4752/#4753). Nothing here mutates the repository (NFR-001).

Moved from ``consolidation/executor.py`` by epic #2026 with no logic change.
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import TYPE_CHECKING

import typer
from rich.markup import escape

if TYPE_CHECKING:
    from specify_cli.coordination.types import Refused
    from specify_cli.lanes.models import LanesManifest

from specify_cli.cli.console import console
from specify_cli.coordination.coherence import (
    CheckoutRole,
    NothingIsResidue,
    ResidueContext,
    residue_context_or_strictest,
)
from specify_cli.coordination.commit_router import CoordWorktreeResolutionError
from specify_cli.coordination.coord_seed import CoordSeedForkRefused
from specify_cli.coordination.surface_resolver import (
    CoordinationBranchDeleted,
    CoordinationWorktreeUnmaterialized,
)
from specify_cli.coordination.workspace import CoordinationWorkspaceBranchMismatch
from kernel.clock import now_utc_iso
from kernel.git import GitCommandError, status_entries
from specify_cli.core.paths import (
    MissionMetaReadError,
    resolve_merge_target_branch,
)
from specify_cli.git.destructive_guard import (
    MERGE_UNSAFE_PRIMARY_DIRTY,
    DestructiveOpRefused,
    assert_checkout_on_target,
    assert_worktree_clean,
)
from specify_cli.git.ref_advance import ResidueClassifier, worktrees_with_branch_checked_out
from specify_cli.consolidation._constants import COORD_SEED_COMMIT_REFUSED_SUFFIX, COORDINATION_WORKTREE_BRANCH_MISMATCH_SUFFIX
from specify_cli.consolidation.git_probes import (
    _has_branch_ref,
    _lane_already_integrated,
)
from specify_cli.lanes.compute import lane_created_branch as _created_lane_branch
from specify_cli.lanes.single_branch_landing import worktree_lanes

from specify_cli.lanes.persistence import require_lanes_json
from specify_cli.consolidation.preflight import refuse_protected_status_target
from specify_cli.consolidation.preflight_retarget import (
    retarget_mode,
    retarget_write_branch_refusal,
    target_override_verdict,
)
from specify_cli.consolidation.preflight_acceptance import acceptance_not_recorded_refusal
from specify_cli.consolidation.preflight_skip_worktree import skip_worktree_landing_refusal
from specify_cli.consolidation.state import (
    ConsolidationState,
    get_state_path,
)
from specify_cli.mission_metadata import resolve_mission_identity
from specify_cli.status import FeatureStatusLockTimeoutError
from mission_runtime import (
    ActionContextError,
    MissionArtifactKind,
    PlacementSeam,
    SeedReport,
    placement_seam,
)
from specify_cli.consolidation.run_state import (
    _created_lane_worktree,
)


def _resolve_coord_worktree_for_preflight(
    main_repo: Path,
    mission_slug: str,
    primary_meta_dir: Path,
) -> Path | None:
    """Resolve the coordination worktree path for the T010 preflight, purely.

    Mirrors ``_is_coord_topology_mission``'s ``coordination_branch``-presence
    signal (rather than inventing a second coord-topology detector) so
    preflight and cleanup never disagree about whether a coordination
    worktree is in play (INV-2). Returns ``None`` for a non-coord-topology
    mission, or a coord mission with no recorded ``mid8`` (legacy/never
    created) — in either case there is no coordination worktree to guard.
    """
    from specify_cli.coordination.workspace import CoordinationWorkspace
    from specify_cli.core.paths import load_meta_fail_closed

    meta = load_meta_fail_closed(primary_meta_dir) or {}
    if "coordination_branch" not in meta:
        return None
    mid8 = str(meta.get("mid8", "")).strip()
    if not mid8:
        return None
    # ``coordination.workspace`` sits behind a repo-wide ``follow_imports =
    # "skip"`` mypy override (pyproject.toml), so the imported staticmethod's
    # declared ``Path`` return type is erased to ``Any`` at this call site.
    # Re-wrapping in ``Path(...)`` (a real, idempotent no-op on the already-
    # ``Path`` runtime value) restores a concrete static type instead of
    # suppressing the check.
    return Path(CoordinationWorkspace.worktree_path(main_repo, mission_slug, mid8))


def _refuse_interrupted_alias_fold(main_repo: Path, *, mission_slug: str) -> None:
    """Refuse a root checkout that an interrupted one-directory fold left dirty (#5748 / #6071).

    The fold of a bare-slug coordination Mission unlinks the composed
    ``<slug>-<mid8>`` directory's coordination-kind files before the commit that
    records the removal; a process killed between the two leaves exactly those
    deletions in the repository root checkout while the landed Mission is already
    on the target. Since #5965/#5966 the role-based residue classifier treats
    those deletions as disposable coordination residue, so
    :func:`assert_worktree_clean` no longer raises on them — the run then proceeds
    to the global merge lock (left held by the killed process) and dies with a
    ``MergeLockError`` instead of refusing, and the #5748 abort-and-restart
    guidance (keyed on a ``MERGE_UNSAFE_PRIMARY_DIRTY`` refusal) never renders.

    Detect that exact state from the RAW tracked status entries (no residue
    exemption) and refuse ``MERGE_UNSAFE_PRIMARY_DIRTY`` here, BEFORE the
    residue-aware clean check, so :func:`resume_recovery._report_interrupted_alias_fold`
    renders the ``consolidate --abort`` guidance. Recognition is exact
    (:func:`~specify_cli.consolidation.preflight.interrupted_alias_fold_guidance`):
    any other dirt — a non-deletion, a non-coordination path, a different
    directory, or a Mission with no composed directory — does not match and falls
    through to the normal residue-aware guard unchanged (NFR-002).
    """
    from specify_cli.consolidation.preflight import interrupted_alias_fold_guidance

    # Only TRACKED changes carry the fold's signature: it modifies the mission's
    # tracked primary files and deletes the composed directory's tracked
    # coordination files. Untracked entries are excluded on purpose — a stray
    # untracked file is irrelevant to the diagnosis and survives ``consolidate
    # --abort`` (which never touches untracked content), so it must not suppress
    # the refusal (and real interrupted runs leave tool-state untracked paths the
    # fixture's .gitignore does not cover).
    dirty = [entry.display() for entry in status_entries(main_repo, untracked="no", ignored=False)]
    if not dirty or interrupted_alias_fold_guidance(dirty, main_repo=main_repo, mission_slug=mission_slug) is None:
        return
    raise DestructiveOpRefused(
        error_code=MERGE_UNSAFE_PRIMARY_DIRTY,
        worktree_path=main_repo,
        dirty_entries=dirty,
        remediation="roll the interrupted consolidation back with `spec-kitty consolidate --abort`, then start fresh.",
    )


def _pre_mutation_safety_preflight(
    main_repo: Path,
    mission_slug: str,
    target_branch: str,
    lanes_manifest: LanesManifest,
    primary_meta_dir: Path,
    *,
    remove_worktree: bool,
    teardown_coordination: bool,
    resume_state: ConsolidationState | None = None,
) -> None:
    """Refuse-before-destroy preflight for #4752/#4753 (WP03/T010).

    Called from the OUTER :func:`_run_lane_based_consolidation`, BEFORE
    :func:`_run_lane_based_consolidation_locked` runs its phase list — in particular
    before ``_phase_merge_lanes`` (which git-merges lanes into the mission
    branch) and ``_phase_bake_and_pre_target_done`` (which commits a
    done-event on the coord branch). This is the only placement where a
    refusal is byte-identical to pre-invocation (NFR-001): nothing in the
    locked flow has mutated anything yet. Because both a fresh merge and a
    ``--resume`` merge route through the same outer function, ``--resume``
    honors this preflight identically (US1 AC4) with no separate wiring.

    Checks, in order:

    1. The primary checkout is on ``target_branch`` and clean
       (``MERGE_UNSAFE_PRIMARY_OFF_TARGET`` / ``MERGE_UNSAFE_PRIMARY_DIRTY`` —
       FR-001/FR-002/US1 AC1-2).
    2. Every lane worktree is clean (FR-003/US2 AC1) — unless
       ``remove_worktree`` is False (worktree retention in effect), in which
       case a dirty lane worktree is the existing retention path's concern
       (kept, never force-removed) rather than a preflight refusal (US2 AC2).
       This mirrors exactly the gate ``_phase_cleanup_worktrees_and_branches``
       already applies to its own removal loop.
    3. The coordination worktree, when the mission is coord-topology AND the
       coupled coord teardown is actually going to run (``teardown_coordination``
       — ``delete_branch AND remove_worktree``, #3131 INV-2), is clean
       (FR-004/US2 AC4). Gating on ``teardown_coordination`` rather than
       ``remove_worktree`` alone matches ``_cleanup_mission_branch_and_coordination``'s
       real gate for a coord mission, so a partial-retention merge that will
       never touch the coord triple is never refused for a dirty coord
       worktree it was never going to disturb (NFR-002 no-regression).
    4. On a ``--resume`` (``resume_state`` is the persisted merge record, #5613), no
       OTHER worktree that has the mission branch checked out is dirty in a way this run
       would trip over (:func:`_assert_mission_checkouts_clean`): any dirt while a lane
       remains to merge, else only dirt that reads an unrefreshed advance in reverse.
       Runs right after the primary checkout leg, independent of retention; a retained
       worktree that is dirty but does not lag still passes (NFR-002, as in leg 3).

    Any :class:`~specify_cli.git.destructive_guard.DestructiveOpRefused` raised
    here propagates to the caller, which aborts the merge fail-closed before
    the lock is acquired and before any mutation.
    """
    # #5965 / #5966: the guard decides disposability from the checkout ROLE, the Mission's slug and
    # its STORED topology (so a coord-partition-KIND artifact on a LANES / SINGLE_BRANCH Mission is
    # never residue, and another Mission's files never are either). Each checkout below is judged by
    # its own role, resolved from the git worktree registry.
    base_context = residue_context_or_strictest(main_repo, primary_meta_dir.name, CheckoutRole.REPOSITORY_ROOT)

    from specify_cli.lanes.single_branch_landing import expected_consolidate_checkout

    assert_checkout_on_target(main_repo, expected_consolidate_checkout(main_repo, lanes_manifest, target_branch))
    # #5748 / #6071: catch the interrupted one-directory-fold state BEFORE the
    # residue-aware clean check, which (since #5965/#5966) would otherwise exempt
    # the composed-dir coordination deletions and let the run reach the stale
    # global merge lock instead of refusing with the abort-and-restart guidance.
    _refuse_interrupted_alias_fold(main_repo, mission_slug=mission_slug)
    assert_worktree_clean(
        main_repo,
        context=base_context,
        error_code=MERGE_UNSAFE_PRIMARY_DIRTY,
    )

    if resume_state is not None:
        _assert_mission_checkouts_clean(main_repo, lanes_manifest, resume_state, context=base_context)

    if not remove_worktree:
        return

    for lane in worktree_lanes(lanes_manifest):
        # lane-branch-naming-authority-01M3EVC4 WP02 (T033): the CREATED
        # worktree (never a Mission-identity form) — the same placement
        # ``_phase_cleanup_worktrees_and_branches`` removes.
        wt_path = _created_lane_worktree(main_repo, mission_slug, lane.lane_id)
        if wt_path.exists():
            # #4753 Finding A: this worktree is removal-destined, so an
            # untracked-only operator file must block just as a tracked edit
            # does — the obstruction-only default is correct for a
            # ``reset --hard`` (``advance_branch_ref``), not a
            # ``git worktree remove --force``.
            assert_worktree_clean(wt_path, context=base_context.for_checkout(main_repo, wt_path), treat_untracked_as_dirty=True)

    if not teardown_coordination:
        return

    # WP17 (FR-009c, #5023): refuse BEFORE any mutation (NFR-001) when the
    # decisions ledger exists only on the coordination branch this merge is
    # about to tear down -- the bookkeeping projection excludes PRIMARY
    # kinds, so it would otherwise be silently lost.
    _refuse_if_coordination_ledger_unrepaired(main_repo, mission_slug)

    coord_worktree = _resolve_coord_worktree_for_preflight(main_repo, mission_slug, primary_meta_dir)
    if coord_worktree is not None and coord_worktree.exists():
        # Judged as a MISSION checkout on purpose (not COORDINATION): this leg only asks whether the dirt would trip
        # the run's own ref advances, which is the question it always answered. Whether the coordination worktree
        # holds the ONLY copy of operator files is decided where it is destroyed -- the teardown guard, after the
        # landing was verified, judges it COORDINATION and keeps the whole triple (#5965, operator decision A).
        assert_worktree_clean(coord_worktree, context=_as_mission_checkout(base_context), treat_untracked_as_dirty=True)


#: Public name for callers outside the consolidation package (``orchestrator_api``): the same
#: refuse-before-destroy preflight, importable without reaching for the private name.
pre_mutation_safety_preflight = _pre_mutation_safety_preflight


def _as_mission_checkout(context: ResidueContext | NothingIsResidue) -> ResidueContext | NothingIsResidue:
    """The same Mission judged as a MISSION checkout (a strictest classifier has no role to change)."""
    return replace(context, role=CheckoutRole.MISSION) if isinstance(context, ResidueContext) else context


def _assert_mission_checkouts_clean(
    main_repo: Path,
    lanes_manifest: LanesManifest,
    state: ConsolidationState,
    *,
    context: ResidueClassifier | None = None,
) -> None:
    """Resume leg of :func:`_pre_mutation_safety_preflight`: no worktree on the mission branch blocks the resume (#5613).

    Lane consolidation advances the mission branch and resyncs every worktree that has it
    checked out (the coordination worktree, or a mission worktree on a ``lanes`` mission);
    ``advance_branch_ref`` refuses a dirty one MID-RUN, after the lock and the merge record
    exist. A run interrupted between that ref advance and the resync leaves such a worktree
    behind its own HEAD, so a resume must see it here, before any mutation, where the lag
    can be recovered in place or refused with lag-aware advice. The repository root checkout
    has its own leg and is skipped. Obstruction-only untracked semantics: this worktree is
    reset, not removed.

    A dirty worktree is refused when a lane still remains to merge (the advance would
    refuse it mid-run) or when its dirt reads an unrefreshed advance in reverse
    (:func:`~specify_cli.consolidation.preflight.has_unrefreshed_head_advance` against the
    persisted pre-mutation tips). Otherwise it is genuine local work in a worktree this
    resume no longer advances, so it passes exactly as on a fresh merge (NFR-002). With no
    recorded tip the absence of a lag cannot be proven and the dirt is refused.

    Raises:
        DestructiveOpRefused: a worktree on the mission branch is dirty as described.
        RefAdvanceError: the worktrees could not be enumerated.
    """
    from specify_cli.consolidation.preflight import has_unrefreshed_head_advance

    mission_branch = lanes_manifest.mission_branch
    root = main_repo.resolve()
    anchors = {sha for sha in (state.pre_mutation_refs.get(mission_branch), state.pre_mutation_coord_sha) if sha}
    for checkout in worktrees_with_branch_checked_out(main_repo, mission_branch):
        if checkout.resolve() == root:
            continue
        try:
            assert_worktree_clean(
                checkout,
                context=context.for_checkout(main_repo, checkout) if context is not None else NothingIsResidue(),
            )
        except DestructiveOpRefused:
            lags = not anchors or any(has_unrefreshed_head_advance(checkout, base_sha=sha) for sha in anchors)
            if lags or _lane_remains_to_merge(main_repo, lanes_manifest, state):
                raise


def _lane_remains_to_merge(main_repo: Path, lanes_manifest: LanesManifest, state: ConsolidationState) -> bool:
    """True iff the resumed run may still advance the mission branch by merging a lane (#5613).

    The same skip rule ``_phase_merge_lanes`` applies, read before the lock: a lane is done
    when its branch is already integrated into the mission branch, or its branch is gone and
    every WP it carries is recorded complete. Anything else counts as remaining, including a
    lane whose branch cannot be read and a fully-canceled lane with no branch (the canceled
    set is not resolved this early), so the answer errs toward the stricter refusal.
    """
    completed = set(state.completed_wps)
    for lane in worktree_lanes(lanes_manifest):
        branch = _created_lane_branch(lanes_manifest, lane.lane_id)
        if _lane_already_integrated(main_repo, branch, lanes_manifest.mission_branch):
            continue
        if _has_branch_ref(main_repo, f"refs/heads/{branch}") or not lane.wp_ids or not completed.issuperset(lane.wp_ids):
            return True
    return False


def _refuse_if_coordination_ledger_unrepaired(main_repo: Path, mission_slug: str) -> None:
    """WP17 preflight leg of :func:`_pre_mutation_safety_preflight` (FR-009c).

    Raises :class:`DestructiveOpRefused` with ``error_code=
    "COORDINATION_LEDGER_UNREPAIRED"`` -- the SAME code
    ``coordination/teardown.py`` raises for the coupled discard/close/abort
    paths (NFR-004 single authority over the detection; this is a distinct
    refusal family/exception type for the consolidation preflight's own
    established fail-closed mechanism). Late-imported so the heavy
    ``decisions.fork`` dependency chain is paid only when this leg actually
    runs (``teardown_coordination`` true).
    """
    from specify_cli.decisions.fork import coordination_only_ledger, ledger_is_coordination_only  # noqa: PLC0415

    ledger = coordination_only_ledger(main_repo, mission_slug)
    if not ledger_is_coordination_only(ledger):
        return
    raise DestructiveOpRefused(
        error_code="COORDINATION_LEDGER_UNREPAIRED",
        remediation=(
            f"Mission {mission_slug!r}'s decisions ledger (decisions/index.json / DM-*.md) exists only "
            f"on the coordination branch. Run `spec-kitty doctor decisions --mission {mission_slug} "
            "--repair` to copy it into the PRIMARY ledger, then retry."
        ),
    )


def _resolve_planning_base_commit(main_repo: Path, mission_slug: str, target_branch: str) -> str | None:
    """The target-branch commit immediately before this Mission's directory appeared (#7209).

    ``--skip-lanes`` synthesizes a manifest for a direct-on-target Mission that never recorded a
    planning commit, so the evidence window (``planning_commit..target``) needs a base read from git.
    The one authority is :func:`specify_cli.lanes.planning_base.resolve_planning_base_commit`,
    anchored here on ``kitty-specs/<slug>/`` (``finalize-tasks`` anchors it on the WP task files,
    #7210). Returns ``None`` when no base can be resolved, which keeps the fail-closed refusal.
    """
    from specify_cli.lanes.planning_base import mission_dir_pathspec, resolve_planning_base_commit

    return resolve_planning_base_commit(main_repo, target_branch, mission_dir_pathspec(mission_slug))


def _synthesize_no_lane_manifest(
    *,
    main_repo: Path,
    mission_slug: str,
    status_feature_dir: Path,
    primary_meta_dir: Path,
    target_override: str | None,
) -> LanesManifest:
    """T021 (FR-012, FOLD 1): synthesize a NO-LANE manifest for a direct-on-
    target mission under ``--skip-lanes`` when ``lanes.json`` is genuinely
    absent.

    Reuses the existing, well-tested ``is_planning_artifact_only`` skip-the-
    branch-merge machinery rather than inventing a parallel phase-skip path:
    the target branch already carries the WPs' deliverables (the sanctioned
    direct-on-target fallback — no separate mission branch was ever created),
    which is exactly the precondition ``is_planning_artifact_only`` recognizes.
    The synthesized manifest's single lane uses the canonical planning-lane id
    (:data:`~specify_cli.lanes.compute.PLANNING_LANE_ID`) so every downstream
    phase that already special-cases a planning-artifact-only mission
    (``_phase_merge_lanes``, ``_phase_mission_to_target``,
    ``_phase_bake_and_pre_target_done``) takes its proven already-on-target
    branch, instead of attempting to merge the target branch into itself.

    ``mission_branch`` is set equal to the resolved target branch — there is
    no separate mission branch to merge FROM on this path. WP ids are read off
    the mission's reduced status snapshot (the same mission's WPs the T007
    precondition will evaluate), never re-derived from a different source.

    ``planning_commit_sha`` is resolved from the target branch's own history
    (:func:`_resolve_planning_base_commit`, #7209): without it
    ``wp_evidence.lane_evidence_window`` returns ``None`` and the #6715 evidence
    axis refuses ``EVIDENCE_WINDOW_UNCOMPUTABLE`` for every approved work package
    on the one topology this flag exists to serve. An unresolvable base stays
    ``None`` -- the axis then keeps refusing, fail closed.
    """
    from specify_cli.lanes.compute import PLANNING_LANE_ID
    from specify_cli.lanes.models import ExecutionLane, LanesManifest
    from specify_cli.status import read_events, reduce

    identity = resolve_mission_identity(primary_meta_dir)
    target_branch, _source = resolve_merge_target_branch(main_repo, mission_slug, target_override)
    snapshot = reduce(read_events(status_feature_dir))
    work_packages = snapshot.work_packages if hasattr(snapshot, "work_packages") else {}
    wp_ids = tuple(sorted(work_packages.keys()))
    lane = ExecutionLane(
        lane_id=PLANNING_LANE_ID,
        wp_ids=wp_ids,
        write_scope=(),
        predicted_surfaces=(),
        depends_on_lanes=(),
        parallel_group=0,
    )
    return LanesManifest(
        version=1,
        mission_slug=mission_slug,
        mission_id=identity.mission_id,
        mission_branch=target_branch,
        target_branch=target_branch,
        lanes=[lane],
        computed_at=now_utc_iso(),
        computed_from="skip-lanes direct-on-target synthesis (T021, FR-012)",
        planning_commit_sha=_resolve_planning_base_commit(main_repo, mission_slug, target_branch),
    )


def _recorded_and_effective_targets(main_repo: Path, mission_slug: str, lanes_manifest: LanesManifest) -> tuple[str, str] | None:
    """``(recorded target, effective target)`` of this run, or ``None`` when there is no override to judge.

    The effective target is ``lanes_manifest.target_branch`` (already retargeted by
    ``--target``). ``None`` for the duck-typed manifest the preflight-seam tests hand in (no
    ``target_branch``) and for an unreadable record (the pre-existing preflights own that).
    """
    effective_target = getattr(lanes_manifest, "target_branch", None)
    if not effective_target:
        # Every production caller passes a real ``LanesManifest`` (whose
        # ``target_branch`` is required); this only tolerates the duck-typed manifest
        # the preflight-seam tests hand in, where there is no retarget to judge.
        return None
    try:
        recorded_target, _source = resolve_merge_target_branch(main_repo, mission_slug, None)
    except MissionMetaReadError:
        # No readable record means no retarget to judge; the pre-existing preflights own
        # the unreadable meta.json.
        return None
    return recorded_target, str(effective_target)


def _exit_retarget_resume_mismatch(mismatch: Refused) -> typer.Exit:
    """Print ``RETARGET_RESUME_MISMATCH`` (a merge record exists, so the footer names ``--abort``); return the exit."""
    console.print(f"Error: {mismatch.error_code}: {mismatch.message}", markup=False, soft_wrap=True)
    console.print(f"  Next step: {mismatch.next_step}", markup=False, soft_wrap=True)
    console.print(_protected_refusal_footer(True), markup=False)
    return typer.Exit(1)


def _retarget_mode(main_repo: Path, canonical_id: str, *, retarget: bool, recorded: str, effective: str) -> bool:
    """Whether this run is judged as a retarget (#7692); refuses ``RETARGET_RESUME_MISMATCH`` first.

    The decision is :func:`~specify_cli.consolidation.preflight_retarget.retarget_mode`, the one owner
    the ``--dry-run`` forecast reads too; this caller only renders its mismatch.
    """
    mode = retarget_mode(main_repo, canonical_id, retarget=retarget, recorded=recorded, effective=effective)
    if mode.mismatch is not None:
        raise _exit_retarget_resume_mismatch(mode.mismatch)
    return mode.pair is not None


def _refuse_protected_status_target_or_continue(
    main_repo: Path, mission_slug: str, lanes_manifest: LanesManifest, canonical_id: str, *, retarget: bool = False
) -> tuple[str, str] | None:
    """#5385: refuse, before any branch moves, a consolidation whose ``done`` bookkeeping the policy refuses.

    Pre-lock, so a refusal writes no merge record (NFR-001). The verdict is the
    workflow mutation policy's own (``refuse_protected_status_target``), rendered
    with its ``error_code``, message and ``next_step``.

    When a merge record for this mission already exists (a ``--resume``, or a
    re-run after a crash), THIS run moved nothing, but an earlier attempt may
    have: the refusal then points at ``consolidate --abort`` (which restores the
    recorded snapshot) instead of claiming no branch moved.

    #7692: ``retarget`` is ``consolidate --retarget``. The run is judged as a retarget
    (:func:`_retarget_mode`, which also reads a persisted retarget) and then the #5385 probe
    is RE-POINTED at the new target (``retarget_to``), never skipped. A Mission whose write
    branch is its recorded target refuses first (C-006,
    :func:`~specify_cli.consolidation.preflight_retarget.retarget_write_branch_refusal`). Returns the
    admitted ``(recorded target, new target)`` pair of a retarget, else ``None``.
    """
    targets = _recorded_and_effective_targets(main_repo, mission_slug, lanes_manifest)
    is_retarget = targets is not None and _retarget_mode(main_repo, canonical_id, retarget=retarget, recorded=targets[0], effective=targets[1])
    try:
        if is_retarget and targets is not None:
            verdict = retarget_write_branch_refusal(
                mission_branch=getattr(lanes_manifest, "mission_branch", None), recorded_target=targets[0], effective_target=targets[1]
            ) or refuse_protected_status_target(main_repo, mission_slug, lanes_manifest, retarget_to=targets[1])
        else:
            verdict = refuse_protected_status_target(main_repo, mission_slug, lanes_manifest)
    except (ActionContextError, MissionMetaReadError) as exc:
        console.print(f"[red]Error:[/red] Cannot probe the done bookkeeping policy: {exc}. Fix the mission's meta.json / status surface before consolidating.")
        raise typer.Exit(1) from exc
    if verdict is None:
        _refuse_protected_target_override_or_continue(main_repo, mission_slug, lanes_manifest, canonical_id, retarget=is_retarget)
        if not (is_retarget and targets is not None):
            return None
        console.print(f"Retargeting {mission_slug}: {targets[0]} -> {targets[1]} (recorded with this run).", markup=False)
        return targets
    console.print(f"[red]Error:[/red] {verdict.error_code}: {verdict.message}")
    console.print(f"  Next step: {verdict.next_step}")
    console.print(_protected_refusal_footer(get_state_path(main_repo, canonical_id).exists()), markup=False)
    raise typer.Exit(1)


def _refuse_skip_worktree_landing_or_continue(main_repo: Path, mission_slug: str, lanes_manifest: LanesManifest, canonical_id: str) -> None:
    """Refuse, before any branch moves, a landing whose checkout resync git would refuse (``CHECKOUT_SKIP_WORKTREE_ENTRIES``).

    The verdict is :func:`~specify_cli.consolidation.preflight_skip_worktree.skip_worktree_landing_refusal`, which
    the ``--dry-run`` forecast reads too. Pre-lock, so a refusal writes no merge record (NFR-001).
    """
    verdict = skip_worktree_landing_refusal(main_repo, mission_slug, lanes_manifest, target_branch=lanes_manifest.target_branch)
    if verdict is None:
        return
    console.print(f"Error: {verdict.error_code}: {verdict.message}", markup=False, soft_wrap=True)
    console.print(f"  Next step: {verdict.next_step}", markup=False, soft_wrap=True)
    console.print(_protected_refusal_footer(get_state_path(main_repo, canonical_id).exists()), markup=False)
    raise typer.Exit(1)


def _refuse_unaccepted_mission_or_continue(main_repo: Path, mission_slug: str, target_branch: str | None = None) -> None:
    """#8241: refuse, before any branch moves, a Mission whose acceptance was never recorded (``ACCEPTANCE_NOT_RECORDED``).

    The verdict is :func:`~specify_cli.consolidation.preflight_acceptance.acceptance_not_recorded_refusal`, which
    the ``--dry-run`` forecast and ``orchestrator-api consolidate-mission`` read too. Runs before the origin
    gate and before the status directory is resolved (it is local and reads only ``meta.json``), so an
    unaccepted Mission is told so before any remote is contacted. Pre-lock, so a refusal writes no merge
    record (NFR-001); a run with a merge record is never refused by it.
    """
    verdict = acceptance_not_recorded_refusal(main_repo, mission_slug, target_branch=target_branch)
    if verdict is None:
        return
    console.print(f"Error: {verdict.error_code}: {verdict.message}", markup=False, soft_wrap=True)
    console.print(f"  Next step: {verdict.next_step}", markup=False, soft_wrap=True)
    console.print(_protected_refusal_footer(False), markup=False)
    raise typer.Exit(1)


def _refuse_protected_target_override_or_continue(
    main_repo: Path, mission_slug: str, lanes_manifest: LanesManifest, canonical_id: str, *, retarget: bool = False
) -> None:
    """#6464: refuse, before any branch moves, a ``--target`` override onto a protected branch.

    The recorded-target probe above reads ``meta.json``; this one reads the target the
    run would actually commit to (``lanes_manifest.target_branch``, already retargeted by
    ``--target``) and refuses when it is protected and is not the recorded target. Runs
    only after the recorded-target probe found nothing, so #5385's pinned refusal text
    for the recorded-target case is unchanged.

    #5783: an override the #6464 guard lets through is then refused when the recorded
    target's bookkeeping cannot be committed in this run
    (:func:`~specify_cli.consolidation.preflight.refuse_unwritable_recorded_target`): the
    write target stays the recorded one, so landing on the override would leave it unwritten.

    #7692: the chain is the ONE verdict
    (:func:`~specify_cli.consolidation.preflight_retarget.target_override_verdict`); with
    ``retarget`` (an admitted retarget) its record check is ``RETARGET_RECORD_UNWRITABLE``
    against the new target instead of #5783.

    Like its sibling this is pre-lock, so a refusal writes no merge record (NFR-001) and
    points at ``consolidate --abort`` when an earlier attempt may have moved a branch.
    """
    targets = _recorded_and_effective_targets(main_repo, mission_slug, lanes_manifest)
    if targets is None:
        return
    recorded_target, effective_target = targets
    try:
        verdict = target_override_verdict(
            main_repo,
            mission_slug,
            recorded_target=recorded_target,
            effective_target=effective_target,
            retarget=retarget,
        )
    except ActionContextError as exc:
        console.print(
            f"[red]Error:[/red] Cannot probe where the recorded target's bookkeeping would be committed: {exc}. Fix the mission's meta.json before consolidating."
        )
        raise typer.Exit(1) from exc
    if verdict is None:
        return
    console.print(f"[red]Error:[/red] {verdict.error_code}: {verdict.message}")
    console.print(f"  Next step: {verdict.next_step}")
    console.print(_protected_refusal_footer(get_state_path(main_repo, canonical_id).exists()), markup=False)
    raise typer.Exit(1)


_REFUSED_BEFORE_ANY_MOVE = "Consolidation refused before any branch moved."


_REFUSED_WITH_EARLIER_RECORD = (
    "Consolidation refused; this run moved no branch, but an earlier attempt may have. Run `spec-kitty consolidate --abort` to restore the branches it recorded."
)


def _protected_refusal_footer(merge_record_exists: bool) -> str:
    """The last line of an up-front protected-target refusal (#5385)."""
    return _REFUSED_WITH_EARLIER_RECORD if merge_record_exists else _REFUSED_BEFORE_ANY_MOVE


_META_JSON = "meta.json"
_RERUN_CONSOLIDATE = "re-run `spec-kitty consolidate`"


def _stored_coordination_branch(main_repo: Path, holder: str, meta_rel: str) -> tuple[str, dict[str, object]] | None:
    """``(declared coordination_branch, meta)`` when *holder*'s ``meta.json`` stores a coordination topology.

    Read from the branch itself (the repository root checkout carries no copy after the
    topology settlement). ``None`` for any other stored shape, or when the blob cannot be read.
    """
    import json

    from kernel.git import blob_at
    from mission_runtime import routes_through_coordination
    from specify_cli.migration.backfill_topology import stored_topology

    try:
        raw = blob_at(main_repo, holder, meta_rel)
        meta = json.loads(raw) if raw is not None else None
    except (GitCommandError, ValueError):
        return None
    if not isinstance(meta, dict):
        return None
    topology = stored_topology(meta)
    if topology is None or not routes_through_coordination(topology):
        return None
    declared = meta.get("coordination_branch")
    if not isinstance(declared, str) or not declared:
        return None
    return _short_ref(declared), meta


def _coordination_holder(main_repo: Path, mission_slug: str) -> tuple[str, dict[str, object]] | None:
    """The local coordination branch (and its ``meta.json``) that holds *mission_slug*'s PRIMARY metadata, else ``None``."""
    from specify_cli.lanes.single_branch_landing import branch_holding_path

    meta_rel = f"kitty-specs/{mission_slug}/{_META_JSON}"
    holder = branch_holding_path(main_repo, meta_rel)
    if holder is None:
        return None
    # The holder may be a lane branch (it sorts first and carries the same meta.json): the
    # coordination branch is whatever the stored topology declares, provided it is a local head.
    found = _stored_coordination_branch(main_repo, holder, meta_rel)
    if found is None or not (found[0] == holder or _has_branch_ref(main_repo, f"refs/heads/{found[0]}")):
        return None
    return found


def rematerialize_coordination_surface(main_repo: Path, mission_slug: str) -> bool:
    """Rematerialize a torn-down coordination worktree before the run resolves placement (#5406).

    ``consolidate --abort`` keeps its coordination teardown (operator ruling 2026-09-30),
    so the next run finds no coordination worktree and, after the topology settlement,
    no ``meta.json`` on the repository root checkout. When the placement seam's
    PRIMARY_METADATA dir has no ``meta.json`` and a local ``kitty/*`` branch that holds
    it stores a coordination topology naming that same branch, the coordination worktree
    is materialized through the one on-demand materializer, with the identity read from
    the branch (its default identity read sees the root checkout and would no-op).

    Returns ``True`` when the materializer was called (the caller rebuilds its seam).
    The holder is always a local branch, so the materializer's remote-only refusal is a
    backstop here (a race with a branch deletion); it exits 1 with its own remediation,
    before any state change. A coordination branch that is not local at all leaves another
    holder (a lane branch) or none, and the missing-lanes remedy then names the branch to
    fetch (:func:`_missing_lanes_remedy`).
    """
    from specify_cli.coordination.surface_resolver import materialize_coord_surface_for_write, resolve_declared_mid8

    seam = placement_seam(main_repo, mission_slug)
    if (seam.read_dir(MissionArtifactKind.PRIMARY_METADATA) / _META_JSON).is_file():
        return False
    found = _coordination_holder(main_repo, mission_slug)
    if found is None:
        return False
    coordination_branch, meta = found
    try:
        materialize_coord_surface_for_write(main_repo, mission_slug, coordination_branch=coordination_branch, mid8=resolve_declared_mid8(meta, mission_slug))
    except CoordinationWorktreeUnmaterialized as exc:
        raise _abort_before_state_change(
            exc,
            f"Create the local coordination branch [bold]{escape(coordination_branch)}[/bold] from its remote, then {_RERUN_CONSOLIDATE}.",
        ) from exc
    return True


def _missing_lanes_remedy(main_repo: Path, holder: str, lanes_rel: str) -> str:
    """The remedy for a lanes manifest that only *holder* carries, by the Mission's stored topology."""
    meta_rel = lanes_rel.rsplit("/", 1)[0] + f"/{_META_JSON}"
    stored = _stored_coordination_branch(main_repo, holder, meta_rel)
    if stored is not None:
        coordination_branch = stored[0]
        return (
            f"lanes.json is not on the current checkout, but branch {holder!r} carries this mission, "
            f"whose coordination branch is {coordination_branch!r}. `spec-kitty consolidate` rematerializes "
            "the coordination worktree from the local coordination branch; when that is not possible, "
            f"fetch or create the local branch {coordination_branch!r} and {_RERUN_CONSOLIDATE}. "
            "Do not check a Mission branch out in the repository root checkout."
        )
    return (
        f"lanes.json is not on the current checkout, but branch {holder!r} carries this mission "
        f"(a protected single_branch mission lives on its mission branch). Run `git checkout {holder}` "
        f"and {_RERUN_CONSOLIDATE} from there."
    )


def _require_lanes_json_naming_mission_branch(main_repo: Path, lanes_read_dir: Path) -> LanesManifest:
    """``require_lanes_json``, but a missing manifest names the branch that holds the mission.

    A protected single_branch mission's files exist only on its minted branch; from
    the target (or any other checkout) the stock remedy -- ``finalize-tasks`` /
    ``doctor mission-state --fix`` -- is wrong. When some ``kitty/*`` branch
    carries the manifest, say so. For a coordination-topology holder the branch
    is the coordination branch, which must never be checked out in the
    repository root checkout (#5406): the remedy says the coordination worktree
    is rematerialized from it instead.
    """
    from specify_cli.lanes.persistence import MissingLanesError
    from specify_cli.lanes.single_branch_landing import branch_holding_path

    try:
        return require_lanes_json(lanes_read_dir)
    except MissingLanesError as exc:
        try:
            rel = (lanes_read_dir / "lanes.json").relative_to(main_repo).as_posix()
        except ValueError:
            raise exc from None
        holder = branch_holding_path(main_repo, rel)
        if holder is None:
            raise
        raise MissingLanesError(_missing_lanes_remedy(main_repo, holder, rel)) from exc


_MERGE_ABORT_NOTICE = "[yellow]Merge aborted before any state change.[/yellow]"


def _abort_before_state_change(exc: Exception, hint: str) -> typer.Exit:
    """Render *exc*'s own remediation plus a clean-no-op notice; return the ``Exit(1)`` to raise."""
    console.print(f"[red]Error:[/red] {exc}")
    console.print(f"{_MERGE_ABORT_NOTICE} {hint}")
    return typer.Exit(1)


def merge_record_may_exist(seam: PlacementSeam) -> bool:
    """Whether an earlier consolidation attempt left a merge record for this Mission.

    Keyed like the executor's own record (``canonical_id``: the ``mission_id``,
    else the slug). When the identity cannot be read the answer is unknown, so it
    reads ``True``: the "an earlier attempt may have moved a branch" wording is
    then the only one that is true in both cases.
    """
    try:
        identity = resolve_mission_identity(seam.read_dir(MissionArtifactKind.PRIMARY_METADATA))
    except MissionMetaReadError:
        return True
    canonical_id = identity.mission_id if identity.mission_id is not None else seam.mission_slug
    return bool(get_state_path(seam.repo_root, canonical_id).exists())


def _branch_mismatch_cause(exc: Exception) -> CoordinationWorkspaceBranchMismatch | None:
    """The branch mismatch behind a coordination-resolution failure: *exc* itself or the cause the commit router wraps; else ``None``."""
    cause = exc if isinstance(exc, CoordinationWorkspaceBranchMismatch) else exc.__cause__
    return cause if isinstance(cause, CoordinationWorkspaceBranchMismatch) else None


def _untracked_mission_paths(worktree: Path) -> tuple[str, ...]:
    """The untracked files under ``kitty-specs/`` of the coordination worktree; ``()`` when git cannot read it.

    These are the files the seed wrote before the write location failed to resolve.
    """
    try:
        entries = status_entries(worktree, pathspecs=("kitty-specs",), untracked="all")
    except (GitCommandError, OSError):
        return ()
    return tuple(str(entry.path) for entry in entries if entry.xy == "??")


def _short_ref(ref: str) -> str:
    return ref.removeprefix("refs/heads/")


def _declared_coordination_branch(seam: PlacementSeam) -> str | None:
    """The ``coordination_branch`` the Mission's primary ``meta.json`` declares, short-named; ``None`` when absent or unreadable."""
    from specify_cli.core.paths import load_meta_fail_closed

    try:
        meta = load_meta_fail_closed(seam.read_dir(MissionArtifactKind.PRIMARY_METADATA)) or {}
    except MissionMetaReadError:
        return None
    declared = meta.get("coordination_branch")
    return _short_ref(declared) if isinstance(declared, str) and declared else None


def _refuse_on_wrong_checked_out_branch(mismatch: CoordinationWorkspaceBranchMismatch, *, merge_record_exists: bool) -> typer.Exit:
    """Render the refusal for a coordination worktree that left its declared branch (or is detached); return the ``Exit(1)`` to raise (#2908).

    The declared branch is the composed one, so the fix is to check it out again
    in the worktree. Like :func:`_refuse_on_uncomposed_coordination_branch`, this
    does NOT claim that no state changed.
    """
    expected = _short_ref(mismatch.expected_ref)
    actual = escape(_short_ref(mismatch.actual_ref))
    worktree = escape(str(mismatch.worktree_path))
    console.print(
        f"[red]Error:[/red] The coordination worktree {worktree} is on {actual}, not on the Mission's coordination branch '{escape(expected)}', "
        "so it cannot read or write the Mission's coordination status.\n"
        f"Check out the coordination branch there: [bold]git -C {worktree} checkout {escape(expected)}[/bold], then re-run [bold]spec-kitty consolidate[/bold]. "
        f"{escape(_protected_refusal_footer(merge_record_exists))}{COORDINATION_WORKTREE_BRANCH_MISMATCH_SUFFIX}"
    )
    return typer.Exit(1)


def _refuse_on_uncomposed_coordination_branch(mismatch: CoordinationWorkspaceBranchMismatch, *, merge_record_exists: bool) -> typer.Exit:
    """Render the refusal for a coordination worktree on a branch the product does not compose; return the ``Exit(1)`` to raise (#5750).

    The Mission's declared coordination branch differs from the one composed from
    its identity, so no coordination write can resolve the worktree. Unlike
    :func:`_abort_before_state_change` this does NOT claim that no state changed:
    the seed already wrote its status files, uncommitted, into the coordination
    worktree. They are named when git can list them, and said to be kept. No
    command is printed: renaming the branch and correcting ``meta.json`` and
    ``lanes.json`` recovers only when the corrected files are committed on the
    target, which is not a recovery to print blind (decision record, #5750).
    """
    declared = escape(mismatch.actual_ref.removeprefix("refs/heads/"))
    expected = escape(mismatch.expected_ref.removeprefix("refs/heads/"))
    seeded = _untracked_mission_paths(mismatch.worktree_path)
    kept = (
        "These seeded files are uncommitted in that worktree and are kept (nothing was removed):\n" + "\n".join(f"  - {escape(path)}" for path in seeded) + "\n"
        if seeded
        else ""
    )
    console.print(
        f"[red]Error:[/red] The Mission's declared coordination branch is not the one the product composes. "
        f"The coordination worktree {escape(str(mismatch.worktree_path))} is on '{declared}', but the product composes '{expected}' from the Mission's identity, "
        "so it cannot write the Mission's coordination status.\n"
        f"{kept}"
        f"{escape(_protected_refusal_footer(merge_record_exists))} "
        f"Re-running does not change this.{COORDINATION_WORKTREE_BRANCH_MISMATCH_SUFFIX}"
    )
    return typer.Exit(1)


def _refuse_on_unapplied_seed_commit(seed: SeedReport, coord_worktree: Path, *, merge_record_exists: bool) -> typer.Exit:
    """Render the refusal of a coordination seed commit that was not applied; return the ``Exit(1)`` to raise (FR-006).

    Unlike :func:`_abort_before_state_change`, this does NOT claim that no state
    changed: the seeded status files exist, uncommitted, in the coordination
    worktree. It says what is true instead: the files are kept (nothing was
    removed), re-running retries the commit, and, through the shared
    :func:`_protected_refusal_footer` wording, whether any branch moved: none did
    before this run, or, when an earlier merge record exists, none in THIS run but
    an earlier attempt may have (``consolidate --abort`` restores it). The files
    are named from ``seed.uncommitted_paths``, which a retry fills too, whereas
    ``seed.carried`` is empty on a retry.
    """
    files = "\n".join(f"  - {escape(path)}" for path in seed.uncommitted_paths)
    console.print(
        f"[red]Error:[/red] The coordination seed commit was refused ({escape(seed.commit_refused or '')}).\n"
        f"These seeded files are uncommitted in the coordination worktree {escape(str(coord_worktree))}:\n"
        f"{files}\n"
        "Nothing was removed: the files are kept. "
        f"{escape(_protected_refusal_footer(merge_record_exists))} "
        "Fix the cause of the refusal (for example a rejecting git hook), then re-run "
        f"[bold]spec-kitty consolidate[/bold] to retry the commit.{COORD_SEED_COMMIT_REFUSED_SUFFIX}"
    )
    return typer.Exit(1)


def _resolve_run_status_dir(seam: PlacementSeam) -> Path:
    """The Mission dir the run's status writes and reads land in (ruling Q4, FR-003).

    Resolved through the WRITE accessor, so the single authority also
    establishes the surface: a pre-fix EMPTY coordination surface is seeded
    once and an UNMATERIALIZED surface with a local head is materialized. This
    runs in the UNLOCKED pre-phase of ``_run_lane_based_consolidation``, before
    the global merge lock and before both pre-mutation captures
    (``_resolve_pre_mutation_coord_sha`` and
    ``rollback.capture_pre_mutation_snapshot``), so a seed commit is part of the
    pre-mutation state and a later FAIL/REFUSE rollback never undoes it. The
    seed takes the status lock outside the merge lock, so lock ordering has no
    inversion (the locked driver's status writes re-enter the reentrant lock).

    Fail closed, but NOT with a traceback, for every write-location refusal:
    nothing has been mutated, so each one is a clean no-op abort that renders
    the exception's own remediation (its ``next_step``, already in ``str(exc)``).

    A seed commit that was REFUSED (``SeedReport.commit_refused``) is the one
    exception to "nothing has been mutated": the seeded files stay, uncommitted,
    in the coordination worktree. It stops here too, with
    ``COORD_SEED_COMMIT_REFUSED`` and exit 1, before any branch moves, instead of
    carrying on into the misleading dirty-worktree remedy or a teardown over the
    uncommitted files (FR-006). The files are kept; a re-run retries the commit.
    """
    try:
        location = seam.write_dir(MissionArtifactKind.STATUS_STATE)
    except CoordinationBranchDeleted as exc:
        raise _abort_before_state_change(
            exc,
            "Recover the mission's status authority, then re-run [bold]spec-kitty consolidate[/bold].",
        ) from exc
    except CoordinationWorktreeUnmaterialized as exc:
        # Raised only for a REMOTE-ONLY coordination branch (#4970): a local head is
        # materialized by ``write_dir`` itself.
        raise _abort_before_state_change(
            exc,
            "Create the local coordination branch from its remote "
            "(for example [bold]git branch <coordination-branch> <remote>/<coordination-branch>[/bold]), "
            "then re-run [bold]spec-kitty consolidate[/bold].",
        ) from exc
    except CoordSeedForkRefused as exc:
        raise _abort_before_state_change(
            exc,
            "Inspect the diverged event logs with [bold]spec-kitty doctor decisions[/bold], then re-run [bold]spec-kitty consolidate[/bold].",
        ) from exc
    except (CoordWorktreeResolutionError, CoordinationWorkspaceBranchMismatch) as exc:
        mismatch = _branch_mismatch_cause(exc)
        if mismatch is None:
            raise  # any other resolution failure keeps the behaviour it had before #5750
        merge_record_exists = merge_record_may_exist(seam)
        if _declared_coordination_branch(seam) == _short_ref(mismatch.expected_ref):
            raise _refuse_on_wrong_checked_out_branch(mismatch, merge_record_exists=merge_record_exists) from exc
        raise _refuse_on_uncomposed_coordination_branch(mismatch, merge_record_exists=merge_record_exists) from exc
    except FeatureStatusLockTimeoutError as exc:
        raise _abort_before_state_change(
            exc,
            "Wait for the other status writer to finish, then re-run [bold]spec-kitty consolidate[/bold].",
        ) from exc
    if location.seed is not None and location.seed.commit_refused is not None:
        raise _refuse_on_unapplied_seed_commit(location.seed, location.surface_root, merge_record_exists=merge_record_may_exist(seam))
    return location.path
