"""Advance phases: lanes into the mission branch, then the mission into the target.

Lane consolidation (skipping integrated and fully-canceled lanes), the status
surface and target baseline, the mission-number bake plus pre-target ``done``
bookkeeping, the mission->target integration with its fail-loud handling, the
#2804 gate-artifact preservation guard, and the single_branch write-checkout
switch. Ref-moving phases carry :func:`~specify_cli.consolidation.run_state._records_post_mutation_tips`.

Moved from ``consolidation/executor.py`` by epic #2026 with no logic change.
"""

from __future__ import annotations

import subprocess
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import TYPE_CHECKING, Any, Final

import typer

if TYPE_CHECKING:
    from specify_cli.lanes.consolidation import MissionConsolidationResult
    from specify_cli.lanes.models import ExecutionLane

from specify_cli.cli.console import console
from specify_cli.coordination.surface_resolver import (
    is_under_worktrees_segment,
)
from specify_cli.core.constants import KITTY_SPECS_DIR
from specify_cli.core.git_ops import run_command
from specify_cli.core.vcs.git import capture_branch_tip

# Shared FR-004/FR-009 "fully canceled" predicate and lane-branch composer
# (single canonical home in ``lanes.compute`` — see its docstrings), imported
# under the historical private names this module's call sites use.
from specify_cli.lanes.compute import lane_created_branch as _created_lane_branch
from specify_cli.lanes.compute import lane_fully_canceled as _lane_fully_canceled
from specify_cli.consolidation._constants import (
    _STATUS_EVENTS_FILENAME,
    _STATUS_FILENAME,
    TARGET_BRANCH_CONTENT_CONFLICT,
    TARGET_BRANCH_CONTENT_CONFLICT_HEADER,
    TARGET_BRANCH_CONTENT_CONFLICT_REMEDIATION_UPDATE,
)
from specify_cli.consolidation.baseline import (
    BaselineMergeCommitError,
)
from specify_cli.consolidation.done_bookkeeping import (
    _record_merged_wps_done_for_merge,
)
from specify_cli.consolidation.git_probes import (
    _branch_trees_equal,
    _lane_already_integrated,
)
from specify_cli.consolidation.mission_number.bake import (
    _bake_mission_number_into_mission_branch,
)
from specify_cli.consolidation.lane_cleanup import branch_tip, own_auto_rebase_move
from specify_cli.consolidation.state import (
    get_state_path,
    save_state,
)
from specify_cli.mission_metadata import resolve_mission_identity
from specify_cli.consolidation.coord_strand import (
    _capture_pre_target_coord_ref_sha,
    _capture_pre_target_done_write_set,
    _restore_and_guard_coord_coherence,
    _restore_pre_target_if_at_baseline,
)
from specify_cli.consolidation.run_state import (
    LaneNamingSlugMismatch,
    _CONSOLIDATE_ABORT_COMMAND,
    _MergeRunState,
    _capture_merge_snapshots,
    _is_coord_topology_mission,
    _records_post_mutation_tips,
)

# ``specify_cli.*`` imports are followed with ``follow_imports = "skip"``, so the imported tip
# recorder reads as ``Any`` and would leave every phase it decorates untyped. Declaring its
# signature once keeps the decorated phases typed (same pattern as phase_bookkeeping).
_PhaseStep = Callable[[_MergeRunState], None]
_record_post_mutation_tips: Callable[[_PhaseStep], _PhaseStep] = _records_post_mutation_tips


# #2804 / FR-009 (write-surface-coherence WP08): the gate-artifact basenames
# whose target-checkout content the mission->target squash merge must never
# silently clobber. Both are PLACEMENT-partition kinds (``ACCEPTANCE_MATRIX`` /
# ``ISSUE_MATRIX``) that WP08's write-surface fix (``scaffold_acceptance_matrix``
# / the accept-fill path) stops authoring a SECOND, divergent PRIMARY copy of
# under coordination topology — this defense-in-depth guard covers the
# genuinely parallel case: an already-accepted target-checkout copy that
# predates that fix, or a topology where the artifacts legitimately live on the
# PRIMARY partition (``SINGLE_BRANCH`` / ``LANES``) and can still diverge from a
# stale mission-branch scaffold placeholder (the exact #2804 incident shape).
# 2026-08-07 (landing fix, verdict-seam-write-unification #3245): registered as
# a justified-survivor R-014 exemption-registry row (tests/architectural/
# tool_artifact_enrolment/registry/_GATE_ARTIFACT_FILENAMES.md) rather than
# routed through the canonical churn owner `is_toolchain_generated_churn` --
# that owner classifies an already-observed path's dirty-state disposition,
# not "the basenames for kind X", so it cannot replace this mechanism's
# unconditional forward-build of candidate snapshot paths. See the row file
# for the full rationale.
_GATE_ARTIFACT_FILENAMES: Final[tuple[str, ...]] = ("acceptance-matrix.json", "issue-matrix.json")
_META_FILENAME: Final = "meta.json"


def _gate_artifact_paths(run: _MergeRunState) -> tuple[Path, ...]:
    """Target-checkout paths for the #2804 gate-artifact preservation guard."""
    return tuple(run.target_feature_dir / name for name in _GATE_ARTIFACT_FILENAMES)


def _capture_pre_target_gate_artifacts(run: _MergeRunState) -> None:
    """Snapshot the TARGET's gate-artifact bytes BEFORE the mission->target squash.

    Called before :func:`_phase_mission_to_target` — the squash-merge step whose
    add/add resolution (via the gate-artifact merge drivers) can otherwise let the
    mission branch's stale finalize-time scaffold placeholder win over an
    already-accepted target-checkout ``acceptance-matrix.json`` /
    ``issue-matrix.json`` (#2804). A
    mission's gate artifacts are per-mission (``kitty-specs/<slug>/...``), so in
    ordinary operation (no #2404-class divergent write) target carries nothing
    here pre-merge and this snapshot is empty/``None`` — a genuine no-op for
    :func:`_restore_regressed_gate_artifacts` below.
    """
    run.pre_target_gate_artifact_snapshots = _capture_merge_snapshots(run.main_repo, *_gate_artifact_paths(run))


def _restore_regressed_gate_artifacts(run: _MergeRunState) -> None:
    """Preserve an already-accepted target gate artifact through the squash merge (#2804).

    D-PLAN-7: the durable fix is at the WRITE surface (WP08 T040/T041 stop a
    second, divergent PRIMARY-partition copy from ever being authored under
    coordination topology) — row-aware reconciliation of a genuine same-key
    divergence is WP09's merge-driver defense-in-depth, not this function's job.
    This guard is narrower and complementary: when the target checkout ALREADY
    held gate-artifact content before the squash merge (:func:`_capture_pre_
    target_gate_artifacts`) and the squash step's resolution changed it, the
    pre-merge bytes are restored verbatim — an established,
    already-accepted verdict is never silently discarded by the squash step.
    Restored paths are recorded on ``run`` so the caller can fold them into the
    same final bookkeeping commit and the post-merge porcelain-invariant gate
    (both in this module) rather than leaving the working tree unexpectedly
    dirty.
    """
    for path in _gate_artifact_paths(run):
        original = run.pre_target_gate_artifact_snapshots.get(path)
        if original is None:
            # Target held nothing here pre-merge (the ordinary, non-divergent
            # case) — whatever the squash merge produced is authoritative.
            continue
        current = path.read_bytes() if path.exists() else None
        if current == original:
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(original)
        run.gate_artifact_restored_paths.append(path)


def _lane_branch_ref_exists(run: _MergeRunState, lane_branch: str) -> bool:
    """True iff ``refs/heads/<lane_branch>`` currently resolves."""
    ret, _out, _err = run_command(
        ["git", "rev-parse", "--verify", "--quiet", f"refs/heads/{lane_branch}"],
        capture=True,
        check_return=False,
        cwd=run.main_repo,
    )
    return bool(ret == 0)


def _lane_completed_but_branch_gone(run: _MergeRunState, lane: ExecutionLane, lane_branch: str) -> bool:
    """Resume tolerance (#5021 r1): a torn-down-but-already-done lane is integrated.

    ``_lane_already_integrated`` is conservatively ``False`` whenever the lane
    branch does not resolve (correct for a FRESH merge — an unresolvable branch
    there is a real error). On ``--resume`` after a crash mid-teardown, teardown
    may have already deleted the lane branch (:func:`_phase_cleanup_worktrees_
    and_branches` runs LANE branch deletion before coordination teardown) even
    though the merge had already fully landed. ``state.completed_wps`` is
    populated only AFTER a WP's mission→target ``done`` bookkeeping already
    committed (:func:`~specify_cli.consolidation.done_bookkeeping.mark_wp_complete`),
    which itself only runs after lane consolidation + the mission→target merge
    both already succeeded — so "branch gone" + "every WP in this lane already
    recorded done" is a sound, durable "nothing left to merge" signal. Fails
    closed: only fires on resume, only when the branch is truly gone, and only
    when EVERY WP the lane carries is already done — a lane with any
    not-yet-done WP still runs the real merge attempt (and any genuine error
    surfaces there, exactly as the conservative branch already does).
    """
    if not run.is_resume or not lane.wp_ids:
        return False
    if _lane_branch_ref_exists(run, lane_branch):
        return False
    completed = set(run.state.completed_wps)
    return all(wp in completed for wp in lane.wp_ids)


def _record_own_auto_rebase(run: _MergeRunState, branch: str, *, before: str | None, mission_before: str | None) -> None:
    """#6736: persist the lane's move by this run's own auto-rebase, so cleanup expects the merged tip.

    Called after every lane consolidation attempt, successful or not (FR-009, WP07): the rollback
    reads the same record to undo a move the run made on a lane it then failed to consolidate.

    Only the exact merge ``consolidate_lane_into_mission`` makes is recorded (and only from the
    snapshot tip); any other move stays unrecorded and cleanup keeps the lane (fail closed).
    """
    if before is None or run.state.pre_mutation_refs.get(branch) != before:
        return
    move = own_auto_rebase_move(run.main_repo, branch, before=before, mission_before=mission_before)
    if move is None:
        return
    run.state.lane_rebase_moves[branch] = move
    save_state(run.state, run.main_repo)


#: The keys of a ``retarget_history`` entry, in the order the record carries them (#7692).
_RETARGET_HISTORY_KEYS: Final[tuple[str, ...]] = ("from", "to", "actor", "at", "reason")


def _retarget_mutate(record: Mapping[str, Any]) -> Callable[[dict[str, Any]], bool]:
    """The ``meta.json`` mutate a retarget applies to every copy of the record (#7692).

    Sets ``target_branch`` to the new target and appends one ``retarget_history`` entry
    (bounded, :func:`~specify_cli.mission_metadata._append_bounded`), deduplicated on
    ``(from, to, at)``: a copy that already names the new target and carries this run's
    entry is unchanged (``False``), so a resume never writes it twice (NFR-002). A pure
    function of the dict, as :func:`~specify_cli.consolidation.meta_write.commit_meta_on_branch`
    requires.
    """
    from specify_cli.mission_metadata import _append_bounded

    entry = {key: str(record.get(key) or "") for key in _RETARGET_HISTORY_KEYS}
    identity = (entry["from"], entry["to"], entry["at"])

    def mutate(meta: dict[str, Any]) -> bool:
        changed = False
        if meta.get("target_branch") != entry["to"]:
            meta["target_branch"] = entry["to"]
            changed = True
        history = meta.get("retarget_history")
        if not isinstance(history, list):
            history = []
            meta["retarget_history"] = history
        if not any(isinstance(row, dict) and (row.get("from"), row.get("to"), row.get("at")) == identity for row in history):
            _append_bounded(meta, "retarget_history", dict(entry))
            changed = True
        return changed

    return mutate


def _refuse_retarget_write(source: str, to: str, reason: str) -> typer.Exit:
    """Print why a retarget record could not be committed; the caller raises the returned exit into the door."""
    console.print(f"Error: Cannot record the retarget {source} -> {to}: {reason}", markup=False, soft_wrap=True)
    return typer.Exit(1)


def _git_failure_text(exc: subprocess.CalledProcessError) -> str:
    """The stderr (else stdout, else the exit status) of a failed git command, as text."""
    for stream in (exc.stderr, exc.output):
        text = stream.decode("utf-8", "replace") if isinstance(stream, bytes) else (stream or "")
        if text.strip():
            return " ".join(text.split())
    return f"git exited {exc.returncode}"


def _write_retarget_on_mission_branch(
    run: _MergeRunState, mission_branch: str, mutate: Callable[[dict[str, Any]], bool], *, message: str, source: str, to: str
) -> None:
    """Commit the rewritten record on the Mission branch (squad A1): the landing takes ``target_branch`` from that side.

    Its ``advance_branch_ref`` runs inside the door's ``reporting_advance_intents``, so the move
    is an intent the record can explain, and any checkout holding the branch is resynced.

    A git error from the write (a hook rejecting the commit, a dirty checkout holding the branch)
    is the named "Cannot record the retarget" refusal with its reason, raised into the door like
    every other refusal here (mission review LOW-2).
    """
    from specify_cli.consolidation.meta_write import MetaBranchOutcome, commit_meta_on_branch
    from specify_cli.git.ref_advance import RefAdvanceDirtyWorktreeError

    try:
        outcome = commit_meta_on_branch(run.main_repo, mission_branch, run.mission_slug, mutate, message=message)
    except subprocess.CalledProcessError as exc:
        raise _refuse_retarget_write(source, to, f"{mission_branch}: {_git_failure_text(exc)}") from exc
    except RefAdvanceDirtyWorktreeError as exc:
        raise _refuse_retarget_write(source, to, f"{mission_branch}: {exc}") from exc
    if outcome.outcome in (MetaBranchOutcome.WRITTEN, MetaBranchOutcome.UNCHANGED):
        return
    detail = outcome.detail or outcome.outcome.value
    if outcome.outcome is MetaBranchOutcome.NO_META_ON_BRANCH:
        detail = f"'{mission_branch}' no longer carries the mission's meta.json"
    raise _refuse_retarget_write(source, to, f"{mission_branch}: {detail}")


def _write_retarget_on_target(run: _MergeRunState, mutate: Callable[[dict[str, Any]], bool], *, message: str, source: str, to: str) -> None:
    """Commit the rewritten record on the new target in the repository root checkout; a refused commit is undone by CAS."""
    from specify_cli.consolidation.meta_write import locked_update_meta_capturing, primary_checkout_refusal, undo_meta_write
    from specify_cli.git.bookkeeping_commit import commit_merge_bookkeeping
    from specify_cli.git.commit_helpers import SafeCommitError
    from specify_cli.missions._read_path_resolver import compose_meta_json_path

    meta_path = compose_meta_json_path(run.main_repo, run.mission_slug)
    rel_meta = meta_path.relative_to(run.main_repo)
    # The world may have moved since the entry preflight judged the checkout.
    refusal = primary_checkout_refusal(run.main_repo, rel_meta, to)
    if refusal is not None:
        raise _refuse_retarget_write(source, to, refusal)
    captured = locked_update_meta_capturing(meta_path.parent, mutate, repo_root=run.main_repo)
    if captured is None:
        return
    try:
        commit_merge_bookkeeping(
            repo_root=run.main_repo,
            worktree_root=run.main_repo,
            mission_slug=run.mission_slug,
            message=message,
            paths=(rel_meta,),
            destination_ref_override=to,
        )
    except (SafeCommitError, RuntimeError) as exc:
        kept_note = undo_meta_write(meta_path, captured[0], captured[1], run.main_repo)
        raise _refuse_retarget_write(source, to, f"{exc}" + (f" ({kept_note})" if kept_note else "")) from exc


def _persist_retarget_committed(run: _MergeRunState) -> None:
    """Persist ``state.retarget["committed"] = True`` right after the record commits (#7692).

    A module-level function called through this module's global: WP04's kill arm patches
    it here (``phase_advance._persist_retarget_committed``) to stop the run between the
    commits and this save.
    """
    record = run.state.retarget
    if record is None or record.get("committed") is True:
        return
    record["committed"] = True
    save_state(run.state, run.main_repo)


@_record_post_mutation_tips
def _phase_retarget_record(run: _MergeRunState) -> None:
    """Commit the retarget record as the run's first mutation, inside the rollback door (#7692, FR-003/FR-004).

    A no-op without ``run.state.retarget``. Otherwise ``meta.json`` gets ``target_branch = to``
    plus one ``retarget_history`` entry on every branch whose tree carries it
    (:func:`~specify_cli.consolidation.preflight_retarget.retarget_record_holders`, the one owner of
    the holder rule): the Mission branch first, then the new target in the repository root
    checkout. It always runs, even when the record reads ``committed`` (a partial rollback can
    leave ``committed=True`` with a copy restored): the deduplicating mutate makes a copy that
    already carries the record ``unchanged`` (NFR-002). The decorator records both post tips;
    a refusal raises ``typer.Exit(1)`` and the door rolls back. ``lanes.json`` is not rewritten.
    """
    from specify_cli.consolidation.preflight_retarget import retarget_record_holders

    record = run.state.retarget
    if record is None:
        return
    source, to = str(record["from"]), str(record["to"])
    mission_branch = run.lanes_manifest.mission_branch
    holders = retarget_record_holders(run.main_repo, run.mission_slug, mission_branch=mission_branch, effective_target=to)
    if not holders:
        raise _refuse_retarget_write(source, to, f"neither '{mission_branch}' nor '{to}' carries the mission's meta.json any more")
    mutate = _retarget_mutate(record)
    message = f"chore({run.mission_slug}): retarget {source} -> {to}"
    if mission_branch in holders and mission_branch != to:
        _write_retarget_on_mission_branch(run, mission_branch, mutate, message=message, source=source, to=to)
    if to in holders:
        _write_retarget_on_target(run, mutate, message=message, source=source, to=to)
    _persist_retarget_committed(run)
    console.print(f"Retarget recorded: {source} -> {to}", markup=False)


@_record_post_mutation_tips
def _phase_merge_lanes(run: _MergeRunState) -> None:
    """Merge each lane branch into the mission branch (skipping integrated lanes)."""
    from specify_cli.lanes.compute import is_repo_root_lane
    from specify_cli.lanes.consolidation import consolidate_lane_into_mission

    lanes_manifest = run.lanes_manifest
    # The manifest slug is the ONE naming input; run.mission_slug is checked
    # equal to it for a real run rather than read directly below, so a future
    # divergence between the two fails loud here instead of silently
    # naming/consolidating against two different slugs.
    if run.mission_slug != lanes_manifest.mission_slug:
        raise LaneNamingSlugMismatch(
            f"run.mission_slug {run.mission_slug!r} != "
            f"lanes_manifest.mission_slug {lanes_manifest.mission_slug!r} "
            "(lane naming is keyed on the manifest slug alone)"
        )
    for lane in lanes_manifest.lanes:
        # #5100 T020: keyed on the LANE (is_repo_root_lane), never on
        # ``run.planning_artifact_only`` -- a single_branch repo-root lane
        # holding CODE WPs has no lane branch to merge regardless of whether
        # the whole run is planning-artifact-only (it is not, for a
        # single_branch mission with code WPs). This replaces the former
        # ``planning_artifact_only``-gated skip; that field keeps its other
        # uses in this module unchanged.
        if is_repo_root_lane(lane):
            console.print(f"  [green]✓[/green] {lane.lane_id} already on {lanes_manifest.target_branch}")
            continue

        # FR-004 / FR-009: skip branch integration ONLY when EVERY WP in the lane
        # is a canceled-with-provenance acceptable ending (its lane branch may
        # never have been created — the #2945 shape). A mixed lane (survivors +
        # canceled) still integrates its survivors, so this guard requires ALL
        # WPs excluded, never merely any.
        if _lane_fully_canceled(lane, run.excluded_canceled_wp_ids):
            console.print(f"  [dim]Skipping {lane.lane_id} (all WPs canceled with provenance — acceptable ending, no branch to integrate)[/dim]")
            continue

        # FR-037: skip ONLY when the lane branch is already fully integrated into
        # the mission branch (real tree state), never on the ``done`` proxy.
        _lane_branch = _created_lane_branch(lanes_manifest, lane.lane_id)
        if not is_repo_root_lane(lane) and (
            _lane_already_integrated(run.main_repo, _lane_branch, lanes_manifest.mission_branch) or _lane_completed_but_branch_gone(run, lane, _lane_branch)
        ):
            console.print(f"  [dim]Skipping {lane.lane_id} (already integrated into {lanes_manifest.mission_branch})[/dim]")
            continue
        run.any_lane_had_unintegrated_code = True

        console.print(f"  [dim]Checking and merging {lane.lane_id}...[/dim]")
        lane_before, mission_before = branch_tip(run.main_repo, _lane_branch), branch_tip(run.main_repo, lanes_manifest.mission_branch)
        lane_result = consolidate_lane_into_mission(run.main_repo, run.mission_slug, lane.lane_id, lanes_manifest)
        # FR-009 / R-03 (WP07): record this run's own auto-rebase move whatever the lane's consolidation
        # did next (still stale, or a failed merge), so the rollback can undo it; ``own_auto_rebase_move``
        # still records only the exact merge the auto-rebase makes.
        _record_own_auto_rebase(run, _lane_branch, before=lane_before, mission_before=mission_before)
        if lane_result.success:
            console.print(f"  [green]✓[/green] {lane.lane_id} → {lanes_manifest.mission_branch}")
        else:
            # T005: tolerate already-merged lanes on retry
            already_merged = any("already" in e.lower() or "up to date" in e.lower() or "ancestor" in e.lower() for e in lane_result.errors)
            if run.is_resume and already_merged:
                console.print(f"  [dim]{lane.lane_id} already merged, continuing[/dim]")
            else:
                for error in lane_result.errors:
                    console.print(f"  [red]✗[/red] {lane.lane_id}: {error}")
                raise typer.Exit(1)


def _completed_mission_projected_events_path(run: _MergeRunState) -> Path | None:
    """The completed-Mission ``--resume`` events path, or ``None`` when the Mission is not completed.

    The ONE sanctioned read of a status surface in this module (FR-008): after a
    landed consolidation the records are already projected onto the target, so a
    ``--resume`` re-entering a completed Mission keeps the PRIMARY answer
    the status read door returns (``CONSOLIDATED_TARGET``). This is a READ of projected
    records, not a write location. The landed signal is ``mission_runtime.mission_has_landed``.
    """
    from mission_runtime import mission_has_landed
    from specify_cli.status import resolve_status_read

    if not mission_has_landed(run.target_feature_dir):
        return None
    surface = resolve_status_read(run.main_repo, run.mission_slug)
    if surface.path is None:
        return None
    projected: Path = surface.path / _STATUS_EVENTS_FILENAME
    return projected


def _resolve_run_status_surface(run: _MergeRunState) -> Path:
    """The run's canonical ``status.events.jsonl`` path: ONE authority per run (ruling Q4).

    ``run.feature_dir`` was resolved once through the write accessor in the
    unlocked pre-phase; the locked driver does not re-derive the surface, except
    for the completed-Mission ``--resume`` case (see
    :func:`_completed_mission_projected_events_path`).
    """
    projected = _completed_mission_projected_events_path(run)
    return projected if projected is not None else run.feature_dir / _STATUS_EVENTS_FILENAME


def _phase_baseline_and_surface(run: _MergeRunState) -> None:
    """Capture target baseline SHA, resolve canonical mission_id + status surface paths."""
    lanes_manifest = run.lanes_manifest
    # -- Capture target baseline SHA for post-merge diff/review checks (T013) --
    # #5058: routed through ``capture_branch_tip`` (the canonical
    # ``refs/heads/``-qualified authority) so a tag sharing the target branch's
    # name cannot misresolve the baseline to the tag SHA (#4857 class).
    target_baseline_sha = capture_branch_tip(run.main_repo, lanes_manifest.target_branch)
    run.target_baseline_sha = target_baseline_sha if target_baseline_sha else "HEAD~1"

    # -- Resolve the canonical mission_id (ULID) to gate modern-mission invariants --
    # FR (#2186): baseline identity is a PRIMARY_METADATA read. Route it onto the
    # PRIMARY anchor (``target_feature_dir`` is the pre-routed
    # ``placement_seam(...).read_dir(PRIMARY_METADATA)`` result (WP06,
    # read-side-seam-primary-primitive-closure-01KYKMMT T029) — the SAME primary
    # leg the :1000/:1022 identity reads use). Reading off the coord-aware
    # ``run.feature_dir`` STATUS leg lands on the meta-less / sentinel
    # ``-coord`` husk for a coord-topology mission → a None/wrong baseline id.
    # ``run.feature_dir`` stays the coord STATUS leg, untouched (C-001).
    try:
        run.baseline_mission_id = resolve_mission_identity(run.target_feature_dir).mission_id
    except Exception:  # noqa: BLE001 — meta.json may be missing/corrupt for legacy missions
        run.baseline_mission_id = None

    status_surface_path = _resolve_run_status_surface(run)
    from specify_cli.lanes.single_branch_landing import lands_mission_branch

    in_worktree_surface = is_under_worktrees_segment(status_surface_path) and not run.planning_artifact_only
    run.done_marked_before_target = in_worktree_surface or lands_mission_branch(run.main_repo, run.lanes_manifest)
    run.canonical_events_path = status_surface_path
    run.canonical_status_path = status_surface_path.parent / _STATUS_FILENAME
    run.merge_state_path = get_state_path(run.main_repo, run.state.mission_id)


@_record_post_mutation_tips
def _phase_bake_and_pre_target_done(run: _MergeRunState) -> None:
    """Bake mission_number on the mission branch and pre-target done bookkeeping."""
    lanes_manifest = run.lanes_manifest
    if run.planning_artifact_only:
        console.print(f"  [dim]Skipping mission branch merge; {lanes_manifest.target_branch} is the planning artifact branch.[/dim]")
        run.mission_already_applied = True
        return

    # -- WP10/T053/T055: assign dense integer mission_number on mission branch --
    # #4900: thread the assigned number (rather than discard it) so the
    # target-tree write + read-back in ``_phase_capture_and_baseline`` /
    # ``_phase_commit_and_assert`` has it, instead of depending on the
    # squash + merge-driver reconciliation alone.
    try:
        run.assigned_mission_number = _bake_mission_number_into_mission_branch(
            main_repo=run.main_repo,
            mission_slug=run.mission_slug,
            mission_branch=lanes_manifest.mission_branch,
            target_branch=lanes_manifest.target_branch,
            dry_run=False,
            merge_state=run.state,
        )
    except BaselineMergeCommitError as exc:
        # No mission_number can be determined at all (the
        # bake refused before writing anything, strictly before the target is
        # touched) -- surface it and exit 1 instead of finishing with a
        # ``null`` target and exit 0.
        console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(1) from exc
    # #4764 FOLD-F1: detect + re-anchor past a primary-tree bake commit that
    # just landed directly on target_branch (see field docstring above).
    _reanchor_baseline_past_primary_tree_bake(run)

    if run.done_marked_before_target:
        assert run.canonical_events_path is not None
        assert run.canonical_status_path is not None
        assert run.merge_state_path is not None
        run.pre_target_bookkeeping_snapshots.update(
            _capture_merge_snapshots(
                run.main_repo,
                run.canonical_events_path,
                run.canonical_status_path,
                run.merge_state_path,
            )
        )
        # #2711 FR-006: capture the coordination-branch tip BEFORE the ``done``
        # emit so a rollback can revert the committed ``done`` coherently.
        _capture_pre_target_coord_ref_sha(run)
        # #2786 / #2367-B FR-005: record THIS merge's ``done`` write-set (the
        # marker's candidate set) BEFORE the bake, so the strand derivation
        # excludes any legitimately-pre-existing-``done`` WP.
        _capture_pre_target_done_write_set(run)
        # Modern coordination-backed missions must carry done events in the
        # mission branch before it is merged to target.
        try:
            _record_merged_wps_done_for_merge(
                main_repo=run.main_repo,
                feature_dir=run.feature_dir,
                mission_slug=run.mission_slug,
                lanes_manifest=lanes_manifest,
                target_branch=lanes_manifest.target_branch,
                merge_state=run.state,
                all_wp_ids=run.all_wp_ids,
            )
        except Exception as exc:
            # Working-tree bytes + strand marker only; an orphan primary-tree bake
            # commit on the target is undone by the driver's rollback door (#5385).
            _restore_and_guard_coord_coherence(run, run.pre_target_bookkeeping_snapshots, error=exc)
            raise


def _reanchor_baseline_past_primary_tree_bake(run: _MergeRunState) -> None:
    """#4764 FOLD-F1: detect + re-anchor past a primary-tree bake commit.

    The coord-topology ``_bake_mission_number_on_primary_tree`` fallback
    (``mission_number/bake.py``, invoked when meta.json is absent on the mission-branch
    tree) commits directly on ``run.main_repo``'s current checkout, which
    never leaves ``target_branch`` during a merge. Re-reading the target tip
    right after the bake call and comparing it to ``run.target_baseline_sha``
    (captured in ``_phase_baseline_and_surface``, strictly before the bake)
    detects exactly that case -- the mission-branch write path (the common
    case) never touches ``target_branch``, so this is a proven no-op there.

    When the tip moved, ``run.target_baseline_sha`` is re-anchored to the new
    tip so ``_target_branch_still_at_baseline`` keeps measuring the
    mission→target step's OWN progress, not this bookkeeping commit. Undoing
    the bake commit itself on a failure is the driver's rollback door (#5385).

    #5058: the re-read routes through ``capture_branch_tip`` — the canonical
    ``refs/heads/``-qualified authority — so a tag sharing the target branch's
    name can never re-anchor the baseline to the tag SHA.
    """
    current_tip = capture_branch_tip(run.main_repo, run.lanes_manifest.target_branch)
    if not current_tip:
        return
    if current_tip != run.target_baseline_sha:
        run.target_baseline_sha = current_tip


def _reject_zero_diff_noop_integration(run: _MergeRunState) -> None:
    """FR-037 fail-loud: refuse a zero-code no-op mission→target integration.

    Strategy-neutral (#4997 Defect B): the guard condition is content-based
    (``already_applied`` + un-integrated lane work OR the mission tree not equal to the
    target tree), so it applies to the MERGE strategy's "Already up to date" no-op exactly
    as it does to the squash no-op — the name no longer implies squash-only.
    """
    console.print(
        "[red]Error:[/red] Mission→target merge integrated zero lane "
        "diffs but un-integrated lane work remains. Refusing to report a "
        "zero-code integration as success (#1772 FR-037)."
    )
    console.print(
        f"  Mission branch: {run.lanes_manifest.mission_branch}; "
        f"target: {run.lanes_manifest.target_branch}. "
        f"Inspect the lane branches and rerun, or `{_CONSOLIDATE_ABORT_COMMAND}`."
    )
    _restore_pre_target_if_at_baseline(run)
    raise typer.Exit(1)


def _emit_mission_target_content_conflict(
    run: _MergeRunState,
    mission_result: MissionConsolidationResult,
) -> None:
    """Print the #4892 target-content conflict with the SAME code/remediation as ``--dry-run``.

    The real merge previously printed only plain prose here while the dry-run
    forecast emitted a structured ``TARGET_BRANCH_CONTENT_CONFLICT`` code — so an
    operator who trusted the preview got a different, less actionable message on
    the real run. Both paths now speak the same diagnostic vocabulary.
    """
    lanes_manifest = run.lanes_manifest
    # Render the code the result carried (data-driven parity with the dry-run),
    # falling back to the shared constant if a caller left it unset.
    diagnostic_code = getattr(mission_result, "diagnostic_code", None) or TARGET_BRANCH_CONTENT_CONFLICT
    console.print(f"[red]Error:[/red] {TARGET_BRANCH_CONTENT_CONFLICT_HEADER}")
    console.print(f"  diagnostic_code: {diagnostic_code}")
    console.print(f"  mission_branch: {lanes_manifest.mission_branch}")
    console.print(f"  target_branch: {lanes_manifest.target_branch}")
    for path in mission_result.conflicting_paths:
        console.print(f"  conflicting_path: {path}")
    console.print(f"  remediation: {TARGET_BRANCH_CONTENT_CONFLICT_REMEDIATION_UPDATE}")
    console.print("  remediation: Resolve the listed conflicts, then rerun `spec-kitty consolidate`.")


def _handle_mission_merge_result(
    run: _MergeRunState,
    mission_result: MissionConsolidationResult,
    *,
    mission_integrated_into_target: bool,
) -> None:
    """Process the mission→target result: fail-loud / retry-tolerance / success log."""
    lanes_manifest = run.lanes_manifest
    run.mission_already_applied = getattr(mission_result, "already_applied", False) is True
    if run.mission_already_applied and not run.planning_artifact_only and (run.any_lane_had_unintegrated_code or not mission_integrated_into_target):
        _reject_zero_diff_noop_integration(run)

    if not mission_result.success:
        # #4892: a real target-content conflict carries structured paths. NEVER
        # let the resume "already merged" tolerance below fire for it — the
        # tolerance is a substring match on ``errors`` and a conflicting path
        # such as ``tests/test_already_applied.py`` would otherwise read as
        # "already merged" and continue to done-marking/cleanup while the target
        # never moved. Report the SAME diagnostic code + remediation the
        # ``--dry-run`` forecast emits, then fail closed. (``getattr`` mirrors the
        # defensive ``already_applied`` read above — a real ``MissionConsolidationResult``
        # always carries the field.)
        if getattr(mission_result, "conflicting_paths", ()):
            _emit_mission_target_content_conflict(run, mission_result)
            _restore_pre_target_if_at_baseline(run)
            raise typer.Exit(1)
        # T005: tolerate already-merged on retry — but ONLY when the branch trees
        # are actually equal (#4892 hardening). The substring match on error text
        # is fragile: an operational RuntimeError (a failed hook/driver — a
        # non-zero squash with no unmerged paths) carries ``conflicting_paths=()``
        # and embeds raw git stderr, so on resume a stderr that happens to contain
        # "already"/"up to date" would otherwise be tolerated even though the
        # target never received the mission tree. Gating on the tree-equality
        # signal the executor already computed ties the tolerance to the real
        # state, not the message text.
        already_merged = any("already" in e.lower() or "up to date" in e.lower() for e in mission_result.errors)
        if run.is_resume and already_merged and mission_integrated_into_target:
            console.print(f"[dim]{lanes_manifest.mission_branch} already merged into {lanes_manifest.target_branch}[/dim]")
        else:
            for error in mission_result.errors:
                console.print(f"[red]Error:[/red] {error}")
            _restore_pre_target_if_at_baseline(run)
            raise typer.Exit(1)
    else:
        console.print(f"\n[green]✓[/green] {lanes_manifest.mission_branch} → {lanes_manifest.target_branch}")
        if run.mission_already_applied:
            console.print("  [dim]Mission changes already present on target; continuing bookkeeping.[/dim]")
        if mission_result.commit:
            console.print(f"  Commit: {mission_result.commit[:7]}")


def _target_is_this_runs_landing(run: _MergeRunState) -> bool:
    """The live target tip is a write of this run, by the rollback authority's own evidence (#5334)."""
    from specify_cli.consolidation.rollback import moved_by_this_run

    target = run.lanes_manifest.target_branch
    return moved_by_this_run(run.state, target, branch_tip(run.main_repo, target))


@_record_post_mutation_tips
def _phase_mission_to_target(run: _MergeRunState) -> None:
    """Merge the mission branch into the target branch (honoring strategy)."""
    lanes_manifest = run.lanes_manifest
    if lanes_manifest.mission_branch == lanes_manifest.target_branch:
        # #5100 T020 / research.md R-9: the unprotected single_branch
        # bookkeeping-only case -- there is no separate mission branch to
        # land, so this phase is a no-op. Checked BEFORE
        # ``run.planning_artifact_only`` below: a single_branch mission's
        # ONE repo-root lane always reads as lane-based "planning-only"
        # (plan fold B3) even when it holds CODE WPs, so gating this skip on
        # that flag alone would also incorrectly no-op a PROTECTED
        # single_branch mission (WP08/IC-05) whose ``mission_branch``
        # genuinely differs from ``target_branch`` and needs to land.
        return
    if run.planning_artifact_only:
        return

    from specify_cli.lanes.consolidation import integrate_mission_into_target

    # FR-037 (#1772 Bug 3): gate the no-op squash recovery on tree equivalence, or (#5334) on the
    # record: a resume whose target tip is this run's own write already landed the Mission (a kill
    # after the advance), so the no-op is that landing and the gate below judges it as usual.
    _mission_integrated_into_target = _branch_trees_equal(
        run.main_repo,
        lanes_manifest.mission_branch,
        lanes_manifest.target_branch,
    ) or (run.is_resume and _target_is_this_runs_landing(run))
    _allow_noop = run.is_resume and _mission_integrated_into_target
    # #7300: read BEFORE the integration, so every commit at or before this tip is part of the landing
    # and every commit after it (ours or another writer's) falls inside the late-teardown window.
    run.coord_landing_tip = branch_tip(run.main_repo, lanes_manifest.mission_branch)
    console.print(f"  [dim]Merging mission branch into {lanes_manifest.target_branch}...[/dim]")
    try:
        mission_result = integrate_mission_into_target(
            run.main_repo,
            run.mission_slug,
            lanes_manifest,
            strategy=run.strategy,
            allow_already_applied=_allow_noop,
        )
    except Exception:
        _restore_pre_target_if_at_baseline(run)
        raise
    _handle_mission_merge_result(run, mission_result, mission_integrated_into_target=_mission_integrated_into_target)
    _reanchor_primary_on_target_after_topic_landing(run)


def _reanchor_primary_on_target_after_topic_landing(run: _MergeRunState) -> None:
    """FR-062 / G4: after the landing, a default Mission's PRIMARY anchor is the target checkout.

    Before the landing, ``run.target_feature_dir`` is the placement seam's PRIMARY answer: the
    topic branch's holder (the coordination worktree). The landing carried the topic tip onto
    the target, so the post-landing phases (``baseline_merge_commit`` stamp, ``mission_number``
    read-back, retrospective, the landed-state clears) read and write the target checkout's
    copy -- never the topic branch's, which the coordination teardown deletes. Explicit and
    legacy Missions are unchanged (their anchor already is the target).
    """
    from specify_cli.lanes.single_branch_landing import lands_topic_branch

    if not lands_topic_branch(run.main_repo, run.lanes_manifest):
        return
    target_dir = _target_checkout_mission_dir(run.main_repo, run.target_feature_dir)
    if (target_dir / _META_FILENAME).is_file():
        run.target_feature_dir = target_dir


def _target_checkout_mission_dir(main_repo: Path, primary_dir: Path) -> Path:
    """The repository root checkout's (the target's) copy of the Mission directory *primary_dir* names.

    Assumes the repository root checkout is on the target branch at this point (the landing
    advanced it there); a coordination Mission's topic branch is held by its own worktree.
    """
    target_dir: Path = main_repo / KITTY_SPECS_DIR / primary_dir.name
    return target_dir


def _switch_write_checkout_after_single_branch_landing(run: _MergeRunState) -> None:
    """WP08/IC-05: back to target_branch before teardown (protected single_branch only; see lanes.single_branch_landing)."""
    from specify_cli.lanes.single_branch_landing import lands_mission_branch, switch_checkout_to_target

    # Gate on the STORED single_branch topology + meta.mission_branch, never on
    # manifest ``mission_branch != target_branch`` (true for every lanes mission).
    if not _is_coord_topology_mission(run) and lands_mission_branch(run.main_repo, run.lanes_manifest):
        switch_checkout_to_target(run.main_repo, run.lanes_manifest.mission_branch, run.lanes_manifest.target_branch)
