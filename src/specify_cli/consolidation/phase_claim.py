"""Pre-mutation phase: merge-ready gates, resume anchors and the reconciliation claim.

Everything here runs before the first ref moves: the merge-ready precondition and
merge gates, the persisted resume anchors (read-persisted-first target/coord tips,
pre-interrupt lane tips, executed strategy), the fresh-record clearing guard
(#5111), and :func:`_capture_reconciliation_claim`, which refuses a claim that fails
integrity before any mutation (#5338) and captures the pre-mutation snapshot once.

Moved from ``consolidation/executor.py`` by epic #2026 with no logic change.
"""

from __future__ import annotations

import contextlib
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import NoReturn

import typer
from rich.markup import escape

from specify_cli.cli.console import console

from specify_cli.core.vcs.git import capture_branch_tip

# Shared FR-004/FR-009 "fully canceled" predicate and lane-branch composer
# (single canonical home in ``lanes.compute`` — see its docstrings), imported
# under the historical private names this module's call sites use.
from specify_cli.lanes.compute import lane_created_branch as _created_lane_branch
from specify_cli.lanes.compute import lane_fully_canceled as _lane_fully_canceled
from specify_cli.consolidation._constants import (
    logger,
)
from specify_cli.consolidation.config import MergeStrategy
from specify_cli.consolidation.git_probes import (
    GitProbeError,
    resolve_commit,
)
from specify_cli.consolidation.preflight import (
    _enforce_canonical_status_history,
    _warn_or_confirm_hollow_reviews,
)
from specify_cli.consolidation import rollback
from specify_cli.consolidation.entry_preflight import _REFUSED_WITH_EARLIER_RECORD
from specify_cli.consolidation.claim_inputs import (
    ClaimInputContext,
    ClaimInputSource,
    build_claim,
    claim_inputs,
    live_lane_tips,
    record_was_rebaselined,
)
from specify_cli.consolidation.reconciliation import (
    claim_integrity_refusal,
    detect_legacy_in_flight_state,
    print_mission_base_note,
    write_post_fix_marker,
)
from specify_cli.consolidation.state import (
    ConsolidationState,
    clear_state,
    lane_tip_cas_ok,
    save_state,
)
from specify_cli.consolidation.window_gap_report import print_gap_report
from specify_cli.consolidation.run_state import (
    _resume_reconciliation_already_passed,
    _CONSOLIDATE_ABORT_AND_RESTART_HINT,
    _CONSOLIDATE_ABORT_COMMAND,
    _CoordCheckpoint,
    _MergeRunState,
    _NOTHING_TORN_DOWN,
    _capture_coord_checkpoint,
    _stored_topology_for,
)


#: rollback-anchor-authority (#5686, FR-005): a re-run or ``--resume`` found a
#: run-movable branch at a tip the record cannot explain.
UNEXPLAINED_BRANCH_MOVE = "UNEXPLAINED_BRANCH_MOVE"

#: #8030 (squad G): the remedy that finishes a resume-start coord-strand heal.
_DOCTOR_COORDINATION_FIX = "spec-kitty doctor coordination --mission {mission} --fix"


def _print_partial_heal_note(heal_branch: str, mission_slug: str) -> None:
    """#8030 (squad G): explain a coordination branch the resume-start heal left half-reverted.

    The verdict is unchanged; only the explanation and the first remedy differ:
    the unexplained commits are this consolidation's own partial strand revert
    (its ``pending_coord_reconcile`` marker is still set), not another actor's.
    """
    console.print(
        f"  {heal_branch}: the resume-start heal of this consolidation could not finish (its pending_coord_reconcile marker is still set), "
        "so these commits are its own partial coordination-strand revert, not another actor's, unless the git log below shows otherwise.",
        markup=False,
        soft_wrap=True,
    )
    console.print(
        f"  - finish that heal first: {_DOCTOR_COORDINATION_FIX.format(mission=mission_slug)}; it clears the marker but does not "
        f"settle {heal_branch}, so once the log below shows only revert commits, keep them with the release below.",
        markup=False,
        soft_wrap=True,
    )


def _exit_unexplained_branch_move(
    rows: Sequence[tuple[str, str, str]],
    *,
    heal_branch: str | None = None,
    mission_slug: str | None = None,
) -> NoReturn:
    """Refuse (exit 1) over ``(branch, restore target, live tip)`` rows the record cannot explain.

    Shared by the executor's read-only pre-check (before the operator
    attestations and the coord-strand heal) and the claim's ``begin_attempt``,
    so both refuse with identical text. Only non-destructive remedies (C-002), in
    order: inspect, move the branch yourself, or release it (which keeps every
    listed commit). ``heal_branch`` (the claim only) names the coordination
    branch a still-pending ``pending_coord_reconcile`` marker covers; when it is
    one of the rows, a heal-specific note and remedy come first
    (:func:`_print_partial_heal_note`).
    """
    console.print(
        "\n[red]Error:[/red] Refusing to continue this consolidation: the merge record cannot explain where these branches are now "
        "(neither their restore target nor a tip this consolidation recorded or provably wrote):",
        soft_wrap=True,
    )
    for branch, target, live in rows:
        console.print(f"  {branch}: restore target {target}, live {live}", markup=False, soft_wrap=True)
    console.print("Nothing was changed and the merge record is kept. To continue:", markup=False, soft_wrap=True)
    if heal_branch is not None and mission_slug is not None and any(row[0] == heal_branch for row in rows):
        _print_partial_heal_note(heal_branch, mission_slug)
    for branch, target, live in rows:
        console.print(f"  - inspect the unexplained commits on {branch}: git log {target}..{live}", markup=False, soft_wrap=True)
    console.print(
        "  - if these commits should not stay, move the branch yourself; spec-kitty never moves a commit it cannot prove is its own.",
        markup=False,
        soft_wrap=True,
    )
    console.print(
        f'  - to keep them, release the branch and clear the record: {_CONSOLIDATE_ABORT_COMMAND} --release-branch <branch> --release-reason "<why>" '
        "(warning: a release keeps every commit listed above on the branch).",
        markup=False,
        soft_wrap=True,
    )
    console.print(f"Error code: {UNEXPLAINED_BRANCH_MOVE}.", markup=False, soft_wrap=True)
    raise typer.Exit(1)


def _assert_mission_terminal_ready(run: _MergeRunState) -> None:
    """Unconditional merge-ready precondition (T007, FR-001/002/006, #4764).

    Refuses via ``typer.Exit(1)`` BEFORE any mutation when a non-cancelled WP
    is not yet at an acceptable ending — regardless of ``policy.merge_gates.mode``
    (never routed through the mode-softened evidence gate; C-003, no new error
    type). Built on the single shared aggregate
    :func:`~specify_cli.status_lanes.mission_terminal_acceptability` (FR-009 /
    C-SHARED-AUTHORITY), imported via the ``specify_cli.status`` facade for the
    event-log reader (C-002).

    Evaluated over ``run.all_wp_ids`` — the mission's WPs already minus
    ``run.excluded_canceled_wp_ids`` (WPs resolved ONCE at lock entry via
    :func:`~specify_cli.consolidation.done_bookkeeping.acceptably_canceled_wp_ids`,
    i.e. cancellations that already carry operator provenance and are always
    an acceptable ending) — so this call re-derives no cancellation logic of
    its own; it only asks the shared aggregate whether every remaining WP has
    reached ``approved``/``done``. A cancellation WITHOUT provenance stays in
    ``all_wp_ids`` and is correctly reported missing (US1-6).

    A WP declared in ``run.all_wp_ids`` but ABSENT from the reduced snapshot
    (no status event on the read surface at all) is treated as NOT ready and
    folded into ``missing`` — never silently dropped. A gate this is meant to
    be fail-CLOSED cannot fail-open on a WP the reducer has no record of; a
    missing snapshot entry is strictly less evidence of readiness than an
    ``in_progress`` one, so it must refuse, not pass. That absent-WP
    fail-closed rule is owned by the shared aggregate itself (its
    ``expected_wp_ids`` keyword) — this call no longer re-derives it locally
    (dedup fold, #4764).
    """
    from specify_cli.status import read_events, reduce
    from specify_cli.status_lanes import mission_terminal_acceptability

    snapshot = reduce(read_events(run.feature_dir))
    work_packages = snapshot.work_packages if hasattr(snapshot, "work_packages") else {}
    relevant = {wp_id: work_packages[wp_id] for wp_id in run.all_wp_ids if wp_id in work_packages}
    ok, missing = mission_terminal_acceptability(relevant, expected_wp_ids=run.all_wp_ids)
    if ok:
        return
    console.print(f"\n[red]Error:[/red] Mission is not merge-ready — WP(s) missing review approval: {', '.join(missing)}.")
    console.print(
        "  No lane consolidation and no mission_number bake have occurred; "
        "the mission is unchanged. Move the listed WP(s) through review "
        "(approved/done), or cancel them with operator provenance, then "
        "re-run the merge."
    )
    # Landing-pass remediation (#4764): the fresh run's own just-created state
    # is cleared by :func:`_clear_fresh_record_on_pre_mutation_exit`, which owns that rule for
    # EVERY pre-mutation exit (#5111), not just this one.
    raise typer.Exit(1)


def _planning_only_notice(run: _MergeRunState) -> str | None:
    """The banner for a run that skips branch-merge steps (#5100 B6), else ``None``.

    A single_branch mission has ONE repo-root lane so ``planning_artifact_only``
    reads True even for a code mission; calling it planning-artifact-only was
    false. Say what is actually true for that topology instead.
    """
    if not run.planning_artifact_only:
        return None
    from mission_runtime import is_single_branch

    if is_single_branch(_stored_topology_for(run.target_feature_dir)):
        return "  [dim]single_branch mission: work is committed on the write checkout; no lane branches to merge or delete.[/dim]"
    return "  [dim]Planning-artifact-only mission: target branch already contains deliverables; branch merge steps will be skipped.[/dim]"


def _phase_gates_and_state(run: _MergeRunState) -> None:
    """Unconditional merge-ready precondition, banner, merge gates, and
    bootstrap/hollow-review history guards.

    The review-artifact consistency gate runs in ``_run_lane_based_consolidation_locked``
    BEFORE merge-state is created (so a rejected mission writes no state.json).

    T007: ``_assert_mission_terminal_ready`` runs FIRST, at the top of this
    phase — before any console output that could be mistaken for progress, and
    strictly before ``_phase_merge_lanes`` (the first mutating phase). It is
    unconditional across ``policy.merge_gates.mode`` (FR-002).
    """
    from specify_cli.policy.config import load_policy_config
    from specify_cli.policy.merge_gates import evaluate_merge_gates

    _assert_mission_terminal_ready(run)

    lanes_manifest = run.lanes_manifest

    if run.is_resume:
        console.print(f"[bold cyan]Resuming[/bold cyan] merge for {run.mission_slug} ({len(run.state.completed_wps)}/{len(run.state.wp_order)} WPs already done)")

    console.print(f"[bold]Lane-based merge for {run.mission_slug}[/bold]")
    console.print(f"  Mission branch: {lanes_manifest.mission_branch}")
    console.print(f"  Lanes: {', '.join(ln.lane_id for ln in lanes_manifest.lanes)}")
    notice = _planning_only_notice(run)
    if notice is not None:
        console.print(notice)

    policy = load_policy_config(run.main_repo)
    gate_eval = evaluate_merge_gates(
        run.feature_dir,
        run.mission_slug,
        run.all_wp_ids,
        policy.merge_gates,
        run.main_repo,
    )
    for gate in gate_eval.gates:
        icon = "[green]✓[/green]" if gate.verdict == "pass" else "[yellow]⚠[/yellow]" if not gate.blocking else "[red]✗[/red]"
        console.print(f"  {icon} Gate {gate.gate_name}: {gate.details}")
    if not gate_eval.overall_pass:
        console.print("\n[red]Error:[/red] Merge gates failed.")
        raise typer.Exit(1)

    # -- Bootstrap-only canonical history guard (issue #1069) --
    _enforce_canonical_status_history(
        feature_dir=run.feature_dir,
        mission_slug=run.mission_slug,
        wp_ids=run.all_wp_ids,
    )
    _warn_or_confirm_hollow_reviews(
        feature_dir=run.feature_dir,
        wp_ids=run.all_wp_ids,
        assume_yes=run.assume_yes,
    )


def _resolve_pre_mutation_target_sha(main_repo: Path, target_branch: str, state: ConsolidationState) -> str | None:
    """Resolve the TRANSACTION-START target tip, persisting it at first capture.

    #5001 pre-merge FOLD-4. The excluded/closed-world reconciliation window base
    (and the rollback CAS anchor) MUST be the genuine pre-mutation target tip, not
    the current tip. On a fresh merge that is the live ``rev-parse`` here — before
    any lane/mission→target advance — and it is persisted into ``ConsolidationState`` so a
    later ``--resume`` (which runs AFTER attempt-1 already advanced the target)
    re-reads the ORIGINAL tip instead of recapturing the already-advanced one.
    Without this, the resume window collapses to empty and the excluded/closed-
    world axes false-PASS, and the rollback would anchor to the stale advanced tip
    (Debbie [MEDIUM] resume false-PASS). ``None`` when the target ref cannot be
    resolved (nothing is persisted — a subsequent resume re-attempts the read).

    #5058: the read routes through ``capture_branch_tip`` — the canonical
    ``refs/heads/``-qualified authority — so a tag sharing the target branch's
    name can never misresolve the transaction-start tip to the tag SHA.
    """
    persisted: str | None = state.pre_mutation_target_sha
    if persisted:
        return persisted
    resolved = capture_branch_tip(main_repo, target_branch)
    if resolved is not None:
        state.pre_mutation_target_sha = resolved
        save_state(state, main_repo)
    return resolved


def _persist_executed_strategy(
    state: ConsolidationState,
    strategy: MergeStrategy,
    *,
    is_resume: bool,
    main_repo: Path,
) -> None:
    """Persist the strategy attempt-1 ACTUALLY executes into ``ConsolidationState`` (FR-003).

    terminus-integrity-followups WP05 (T020, F14; #4982/#4985/#4991). A fresh state
    is created with the inert ``ConsolidationState.strategy`` dataclass default (``"merge"``)
    regardless of the operator's choice, so a ``--resume`` that reads it back would
    silently upgrade a squash operator to merge. The CLI resolves the effective
    strategy (explicit ``--strategy`` > persisted > config > SQUASH; an explicit flip
    on resume is refused — WP04) and hands the executor the resolved enum; this stamps
    that resolved value so the persisted record is truthful. Mirrors the C-1 target
    reseed neighbourhood. **Fresh-only:** a resume's persisted value already IS the
    executed strategy (WP04's CLI precedence sourced it), so re-stamping would be a
    no-op that could only ever overwrite the authority with a re-derived proxy — the
    persisted authority is never touched on resume (same rule as ``skip_lanes``)."""
    if is_resume:
        return
    state.strategy = strategy.value
    save_state(state, main_repo)


def _capture_pre_interrupt_lane_tips(run: _MergeRunState) -> dict[str, str]:
    """Resolve each lane BRANCH's current tip SHA at pre-mutation capture (FR-004).

    terminus-integrity-followups WP05 (T021, b2); re-keyed by
    lane-branch-naming-authority-01M3EVC4 WP02 (T031). Keyed by the lane's
    CREATED branch (never a Mission identity), so a resume CAS-checks the SAME
    ref via :func:`lane_tip_cas_ok` (``refs/heads/<key>``). Read through the one
    lane-tip reader the claim inputs share
    (:func:`~specify_cli.consolidation.claim_inputs.live_lane_tips`): the planning
    lane (its "tip" is the moving target ref) and a fully-canceled lane (FR-009;
    its branch may never have been created) are skipped, and a branch that does
    not resolve contributes no entry. Captured ONCE before ``_phase_merge_lanes``
    mutates anything."""
    # Local annotation re-narrows to ``dict[str, str]`` (the narrow-file mypy override erases the callee's return type).
    tips: dict[str, str] = live_lane_tips(run.main_repo, run.lanes_manifest, run.excluded_canceled_wp_ids)
    return tips


def _restarts_after_full_restore(run: _MergeRunState, rebaselined: bool, checkpoint: _CoordCheckpoint | None) -> bool:
    """Whether this run starts the attempt that follows a full-restore re-baseline; record where it starts (#8051).

    True on a resume whose record holds no pre-mutation snapshot and either carries the re-baselined
    signature (*rebaselined*) or already recorded a window start: the claim re-persists the target tip,
    so a claim that then refuses (``LANE_MOVED_AFTER_APPROVAL``, a git probe error) leaves a record
    without that signature, and the next run must still be read as the same restart. No snapshot
    means the new attempt has moved nothing yet, so the coordination tip is read again each time.
    Once the snapshot exists, a ``--resume`` is an ordinary resume; its windows count from the
    recorded start (:func:`~run_state.persisted_coord_window_base`).
    """
    state = run.state
    restart = run.is_resume and not state.pre_mutation_refs and (rebaselined or state.coord_window_sha is not None)
    if restart and checkpoint is not None and state.coord_window_sha != checkpoint.sha:
        state.coord_window_sha = checkpoint.sha
        save_state(state, run.main_repo)
    return restart


def _resolve_pre_mutation_coord_sha(state: ConsolidationState, run: _MergeRunState) -> str | None:
    """Resolve the TRANSACTION-START coord tip, persisting it (+ lane tips) once.

    terminus-integrity-followups WP05 (T021, FR-004; F3/F9). The coord-window twin of
    :func:`_resolve_pre_mutation_target_sha` — read-persisted-first, byte-for-byte
    shape: if a value is already persisted, return it (a ``--resume`` MUST anchor the
    reconciliation claim to the TRUE pre-mutation base, never the live checkpoint,
    which already contains attempt-1's partial consolidation and would collapse the
    approved-WP claim to empty — the #4982 vacuous-claim false PASS). Otherwise capture
    the coord checkpoint ONCE (a fresh merge, before any mutation), persist it together
    with the per-lane pre-interrupt tips, and return it. ``None`` when the coord tip
    cannot be resolved (a non-coord / legacy mission — nothing is persisted, and the
    claim falls back to the mission-branch ref). NEVER overwrites a persisted value on
    a later resume (re-poison)."""
    persisted: str | None = state.pre_mutation_coord_sha
    if persisted:
        return persisted
    # #7935 review: reuse the claim's own checkpoint read, so no commit can land between two reads and fall
    # below the base the late window and the pre-landing containment start at.
    checkpoint = run.coord_checkpoint if run.coord_checkpoint is not None else _capture_coord_checkpoint(run)
    if checkpoint is None:
        return None
    state.pre_mutation_coord_sha = checkpoint.sha
    state.pre_mutation_coord_ref = checkpoint.ref
    if not state.pre_interrupt_lane_tips:
        state.pre_interrupt_lane_tips = _capture_pre_interrupt_lane_tips(run)
    save_state(state, run.main_repo)
    # Local annotation re-narrows to ``str`` (the narrow-file mypy override erases the checkpoint's type).
    captured: str = checkpoint.sha
    return captured


def _unanchored_lane_branches(run: _MergeRunState) -> list[str]:
    """The CREATED branches of every lane the H5 resume guard requires an
    anchor for, but that ``run.state.pre_interrupt_lane_tips`` has no key for.

    lane-branch-naming-authority-01M3EVC4 WP02 (T032). Mirrors EXACTLY the
    lanes :func:`_capture_pre_interrupt_lane_tips` captures keys for (never
    the canonical ``lane-planning`` lane, never a fully-canceled lane), so a
    lane this function flags as missing is always a lane the capture step was
    supposed to key — an empty, partial, or old-form (identity-keyed) record
    is caught here, never a lane that was legitimately never captured.
    Returned sorted for a deterministic message."""
    from specify_cli.lanes.compute import is_planning_lane

    missing: list[str] = []
    for lane in run.lanes_manifest.lanes:
        if is_planning_lane(lane) or _lane_fully_canceled(lane, run.excluded_canceled_wp_ids):
            continue
        branch = _created_lane_branch(run.lanes_manifest, lane.lane_id)
        if branch not in run.state.pre_interrupt_lane_tips:
            missing.append(branch)
    return sorted(missing)


def _refuse_unanchored_resume(run: _MergeRunState, *, coord_topology: bool) -> None:
    """H5 (lane-branch-naming-authority-01M3EVC4 WP02, FR-005): refuse a resume
    whose persisted ``pre_interrupt_lane_tips`` record has no key for one of
    :func:`_unanchored_lane_branches`' CREATED branches — an empty record, a
    partial one (some lanes missing), or an old-form record keyed by an
    identity-form branch name a post-fix capture never produces. Scoped to
    ``coord_topology and state.pre_mutation_coord_sha`` (the same precondition
    the tips are captured/persisted under, H4); a canceled-only or
    planning-only manifest is exempt because the helper already excludes
    those lanes. Extracted from :func:`_enforce_resume_anchor_integrity` so
    that function stays within its complexity ceiling (DoD: current + 1)."""
    if not (coord_topology and run.state.pre_mutation_coord_sha):
        return
    missing = _unanchored_lane_branches(run)
    if not missing:
        return
    console.print(
        "\n[red]Error:[/red] cannot resume this merge: the persisted "
        "pre-interrupt lane-tip record has no anchor for lane "
        "branch(es) " + ", ".join(repr(b) for b in missing) + " (the record is empty, partial, or was written by an "
        "older release under a different name). Resuming without "
        "an anchor would disarm the resume guard. " + _CONSOLIDATE_ABORT_AND_RESTART_HINT
    )
    raise typer.Exit(1)


def _enforce_resume_anchor_integrity(run: _MergeRunState, *, coord_topology: bool) -> None:
    """Fail-closed resume guard for the persisted coord/lane-tip anchors (FR-004/005).

    terminus-integrity-followups WP05 (T022, H3/H4); lane-branch-naming-authority-
    01M3EVC4 WP02 (T032, H5). Runs only on a ``--resume``; a fresh merge has
    nothing persisted yet (the anchors are captured moments later). Order matches
    the T032 spec (after H4, before the H3 CAS loop): an old-form (identity-keyed)
    record then gets H5's message, never a misleading H3 "diverged" one.

    * **H4** — a coord-topology resume *that requires the persisted base* REFUSEs on
      its absence rather than silently collapsing to the live (already-advanced)
      checkpoint (the exact vacuous-claim false PASS this mission closes). "Requires
      it" == attempt-1 durably consolidated at least one lane (``completed_wps``
      non-empty), so the live checkpoint is poisoned by that consolidation and the
      claim MUST anchor to the persisted pre-mutation base. When attempt-1 recorded no
      consolidation, the live checkpoint is still the pristine pre-mutation tip, so the
      resolver may safely capture+persist it — refusing there would break a merge that
      was interrupted before any mutation (regression). In post-fix code the base is
      ALWAYS persisted before any consolidation (persist-before-mutate, see
      :func:`_resolve_pre_mutation_coord_sha` called from :func:`_capture_reconciliation_claim`
      before :func:`_phase_merge_lanes`), so a consolidated-but-baseless state is an
      inconsistency (corruption / pre-fix residue) and refusing it is correct.
    * **H5** — see :func:`_refuse_unanchored_resume`.
    * **H3** — each persisted pre-interrupt lane tip must satisfy the CAS expectation
      (:func:`lane_tip_cas_ok`: equal / descendant / behind-HEAD ancestor OK; true
      divergence REFUSEs), so a legitimately-advanced lane is never silently dropped
      and a superseded tip is never resurrected. The behind-HEAD #4982 window is
      explicitly NOT a refusal."""
    if not run.is_resume:
        return
    state = run.state
    manifest_lists_wps = any(lane.wp_ids for lane in run.lanes_manifest.lanes)
    attempt_one_consolidated = bool(state.completed_wps)
    if coord_topology and manifest_lists_wps and attempt_one_consolidated and not state.pre_mutation_coord_sha:
        console.print(
            "\n[red]Error:[/red] cannot resume this merge: a prior attempt already "
            "consolidated work but the pre-mutation coordination base was not "
            "persisted, so the reconciliation claim cannot be anchored to the true "
            "pre-interrupt tip. " + _CONSOLIDATE_ABORT_AND_RESTART_HINT
        )
        raise typer.Exit(1)
    _refuse_unanchored_resume(run, coord_topology=coord_topology)
    for branch, persisted_sha in state.pre_interrupt_lane_tips.items():
        if not lane_tip_cas_ok(run.main_repo, branch, persisted_sha):
            console.print(
                "\n[red]Error:[/red] cannot resume this merge: lane branch "
                f"{branch!r} diverged from its persisted pre-interrupt tip "
                f"{persisted_sha[:10]} (neither equal, ancestor, nor descendant). "
                "Resuming would drop or resurrect work. " + _CONSOLIDATE_ABORT_AND_RESTART_HINT
            )
            raise typer.Exit(1)


@contextlib.contextmanager
def _clear_fresh_record_on_pre_mutation_exit(run: _MergeRunState) -> Iterator[None]:
    """Clear a FRESH run's own transaction record if a pre-mutation phase exits.

    #5111 (and the #4764 landing-pass remediation it generalises): a fresh run
    persisted its transaction record (``state.json`` + reconciliation marker) in
    ``_load_or_create_merge_state`` before the gate/checkpoint/claim phases this
    wraps, and none of them mutates a ref, worktree, or status log. So when ANY
    of them exits -- a failed merge gate, the canonical-history guard, a
    declined hollow-review prompt or Ctrl-C, a fail-closed claim refusal, or an
    unexpected exception -- the mission is unchanged, and the fresh run's own
    record is cleared: the operator's next plain ``spec-kitty consolidate`` is
    then a genuinely fresh run that re-resolves target/strategy/push from its
    own flags, instead of an auto-resume of a zero-progress state. A
    pre-existing ``--resume``'s record is never destroyed here. A hard kill
    cannot run this handler; the marker-with-state ordering keeps that residue
    resumable (not "pre-fix").
    """
    try:
        yield
    except BaseException:
        if not run.is_resume:
            try:
                clear_state(run.main_repo, run.canonical_id)
            except OSError as clear_error:
                # Never let a failed cleanup replace the real exit (a gate
                # failure's typer.Exit, a Ctrl-C) as the operator's headline.
                # A half-cleared record is at worst an orphan marker, which the
                # next fresh run re-stamps.
                logger.warning("Could not clear the fresh consolidation record for %s: %s", run.canonical_id, clear_error)
                console.print(f"[yellow]Warning:[/yellow] could not clear this run's consolidation record ({clear_error}); a plain re-run still starts fresh.")
        raise


def _capture_reconciliation_claim(run: _MergeRunState) -> None:
    """Capture the fail-closed, reduced-snapshot claim ONCE at transaction start.

    terminus-merge-integrity WP06 (T027/T029). Runs BEFORE any mutating phase so
    the teardown gate (:func:`_phase_reconcile_before_teardown`) compares the
    post-merge target against a claim sourced from the PRE-mutation lane tips.
    Also enforces FR-012: a resumed pre-fix in-flight state (no post-fix marker)
    is refused here — before any mutation — rather than proceeding under the new
    gate against unknown-shape state. A fresh merge's marker was already written
    with its ``state.json`` (#5111); the write below is an idempotent re-stamp.
    """
    legacy = detect_legacy_in_flight_state(run.main_repo, run.canonical_id, is_resume=run.is_resume)
    if legacy is not None:
        console.print(f"[red]Error:[/red] {legacy}")
        raise typer.Exit(1)
    write_post_fix_marker(run.main_repo, run.canonical_id)

    checkpoint = _capture_coord_checkpoint(run)
    run.coord_checkpoint = checkpoint

    # terminus-integrity-followups WP05 (T021/T022, FR-004/005; F3/F9/H3/H4): the
    # reconciliation CLAIM's coord base MUST be the PERSISTED pre-mutation coord tip,
    # not the live checkpoint (which on a resume already contains attempt-1's partial
    # consolidation and would collapse the approved-WP claim to empty — the #4982
    # vacuous-claim false PASS). ``run.coord_checkpoint`` above stays the LIVE tip: it
    # anchors the projection + teardown CAS (a separate, unchanged concern). Validate
    # the persisted anchors fail-closed on resume BEFORE resolving the base, so an
    # absent base (H4) or a truly-divergent lane tip (H3) refuses rather than the
    # resolver falling back to a live capture.
    _enforce_resume_anchor_integrity(run, coord_topology=checkpoint is not None)
    # #7626: read before the target tip is re-persisted just below, which would hide the signature.
    rebaselined = run.is_resume and record_was_rebaselined(run.state)
    run.rebaselined_record = _restarts_after_full_restore(run, rebaselined, checkpoint)
    coord_base_sha = _resolve_pre_mutation_coord_sha(run.state, run)
    target_base = _resolve_pre_mutation_target_sha(run.main_repo, run.lanes_manifest.target_branch, run.state)

    # FR-012 (WP09): the claim inputs come from the one constructor -- SAVED on a resume,
    # LIVE_THEN_SAVED on a fresh run -- after the fail-closed anchor checks above. The declared
    # external dependency refs (#6771) are verified fail-closed inside the claim builder, so a bad
    # declaration refuses HERE, before the first mutation.
    inputs = claim_inputs(
        ClaimInputSource.SAVED if run.is_resume else ClaimInputSource.LIVE_THEN_SAVED,
        ClaimInputContext(
            repo_root=run.main_repo,
            manifest=run.lanes_manifest,
            status_dir=run.feature_dir,
            strategy=run.strategy.value,
            resolved_target_base=target_base,
            resolved_coord_sha=coord_base_sha,
            checkpoint_sha=checkpoint.sha if checkpoint is not None else None,
            state=run.state,
            dependency_refs=run.dependency_refs,
            dependency_pins=run.dependency_ref_pins,
            excluded_canceled_wp_ids=run.excluded_canceled_wp_ids,
            # L4: a resume reuses the frozen anchor set the executor built for the attestation check.
            prior=run.claim_inputs if run.is_resume else None,
            rebaselined=rebaselined,
        ),
    )
    coord_base = inputs.coord_base
    run.target_expected_old_sha = inputs.target_base
    run.claim_inputs = inputs
    _print_degraded_dependency_anchors(inputs.degraded_dependency_anchors)

    try:
        run.approved_wp_set = build_claim(run.main_repo, run.lanes_manifest, inputs)
    except GitProbeError as exc:
        _exit_on_claim_probe_error(exc)
    print_mission_base_note(run.approved_wp_set, console)

    _pin_dependency_refs(run)
    _print_dependency_refs(run)
    _print_no_implementation_lifts(run.feature_dir, run.approved_wp_set.no_implementation_attested_wp_ids)
    # FR-010: before the integrity refusal, so a refused run still names the work packages it judged by the weaker check.
    # The fresh run and ``--resume`` both build the claim here, so this one call covers both.
    print_gap_report(console, run.approved_wp_set.window_gaps)
    run.validated_lane_tips = dict(run.approved_wp_set.bound_lane_tips)
    run.bound_anchor_shas = _bound_anchor_shas(run, coord_base)

    # #5338: act on a claim-integrity refusal HERE, before the first mutating
    # phase, instead of storing it for the post-mutation gate. A resume whose
    # reconciliation already PASSed for the current target tip (#5021) is exempt:
    # its lane branches may legitimately be gone already.
    refusal = claim_integrity_refusal(run.approved_wp_set)
    if refusal is not None and not _resume_reconciliation_already_passed(run):
        _refuse_claim_before_mutation(run, refusal)

    # #5318 / #5332: snapshot every branch this attempt may move, strictly before
    # the first mutating phase, and fix this attempt's restore targets.
    _capture_snapshot_and_begin_attempt(run)


def _print_degraded_dependency_anchors(degraded: tuple[str, ...]) -> None:
    """Name every dependency lane a resume anchors on its LIVE tip because the record froze none (FR-015).

    A ``--resume`` anchors the closed world and the approved bound on the dependency-lane tips the
    interrupted run froze (``pre_interrupt_lane_tips``). A dependency lane the record holds no tip for
    (a record written without one: a topology with no coordination checkpoint, or an older release)
    keeps the live read, a degraded anchor (ADR 2026-11-08-2): a commit that lane gained after the
    interruption would be exempt. Said, never silent.
    """
    if not degraded:
        return
    console.print(
        "[yellow]Note:[/yellow] the saved record froze no tip for dependency lane branch(es) "
        + ", ".join(repr(branch) for branch in degraded)
        + "; this resume anchors on their live tips (degraded anchor), so a commit they gained after the interruption is not refused on the lanes that merged it.",
        soft_wrap=True,
    )


def _pin_dependency_refs(run: _MergeRunState) -> None:
    """Persist the SHAs the declared refs were verified against, once (#6771).

    Pins are written the first time a claim build verifies a ref and never rewritten: a later
    claim build (``--resume``) or the gate verifies the PINNED commit and refuses a name that
    now resolves elsewhere. A record that predates pins is pinned here, on first use.
    """
    claim = run.approved_wp_set
    if claim is None or not claim.external_dependency_pins:
        return
    fresh = {ref: sha for ref, sha in claim.external_dependency_pins.items() if ref not in run.dependency_ref_pins}
    if not fresh:
        return
    run.dependency_ref_pins.update(fresh)
    run.state.dependency_ref_pins.update(fresh)
    save_state(run.state, run.main_repo)


def _print_dependency_refs(run: _MergeRunState) -> None:
    """Name the declared external dependency refs this run's claim was built against (#6771).

    The declaration is what keeps a lane's merged dependency content out of the closed-world
    FAIL, so the run says which refs it used — an audit line, not a warning. The claim already
    verified each one fail-closed (a bad declaration never reaches here: it refuses).
    """
    if not run.dependency_refs:
        return
    from specify_cli.cli.console import console

    console.print(
        f"  [cyan]Declared dependency ref(s):[/cyan] {', '.join(run.dependency_refs)} — "
        "their commits are attributed as inherited history (verified: the mission branch reaches them, "
        "no mission spine sits in them)."
    )


def _print_no_implementation_lifts(feature_dir: Path, lifted_wp_ids: frozenset[str]) -> None:
    """Name every work package whose ``IMPLEMENTATION_MISSING`` an operator attestation lifted (#6715), with its recorded reason.

    *lifted_wp_ids* is the claim's own record of the lift, so an attestation recorded earlier
    (for example by ``accept``) is named as well as one this run recorded. The log is read
    strictly (the claim already read it strictly), so a read error here propagates into
    consolidate's rollback instead of being skipped; the lenient reader is advisory only.
    """
    if not lifted_wp_ids:
        return
    from rich.markup import escape

    from specify_cli.consolidation.no_implementation_attestation import lifted_notices
    from specify_cli.status import read_events

    for line in lifted_notices(read_events(feature_dir), lifted_wp_ids):
        console.print(f"[yellow]{escape(line)}[/yellow]", soft_wrap=True)


def _bound_anchor_shas(run: _MergeRunState, coord_base: str) -> tuple[str, ...]:
    """The mission branch, the target and the coordination base as SHAs now, for the gate's lane re-check (#5668).

    Captured before any mutation: at gate time the live mission branch already holds every
    merged lane commit, so a branch name would exempt the very commit the re-check looks
    for. A reference that does not resolve is left out, which exempts less and so only refuses more.
    """
    shas: list[str] = []
    for ref in (run.lanes_manifest.mission_branch, run.target_expected_old_sha, coord_base):
        if not ref:
            continue
        try:
            sha = resolve_commit(run.main_repo, ref)
        except GitProbeError:
            continue
        if sha not in shas:
            shas.append(sha)
    return tuple(shas)


def _verified_landing_exempt_branches(state: ConsolidationState, coord_ref: str | None) -> frozenset[str]:
    """The rows a reconciliation PASS that still holds for the live target exempts from ``UNEXPLAINED_BRANCH_MOVE`` (F1).

    Only the TARGET and the COORDINATION branch: the verified landing is never
    rolled back (FR-011), and a late coordination commit is landed by
    ``_land_late_coordination_commits`` and guarded by the teardown's
    compare-and-swap gate (#5570). The mission branch is NOT exempt: the teardown
    deletes a mission branch without a coordination topology against its live
    tip, so an unexplained commit there would be deleted at exit 0.
    """
    return frozenset(b for b in (state.target_branch, coord_ref or state.pre_mutation_coord_ref) if b)


def _pending_heal_branch(state: ConsolidationState) -> str | None:
    """The coordination branch a still-set ``pending_coord_reconcile`` marker names (a partial heal); else ``None``."""
    marker = state.pending_coord_reconcile
    return str(marker["coord_ref"]) if marker and marker.get("coord_ref") else None


def _capture_snapshot_and_begin_attempt(run: _MergeRunState) -> None:
    """Capture the pre-mutation snapshot ONCE and begin this attempt (T013).

    A resume reuses the persisted snapshot (the authority never recaptures);
    every attempt, fresh or resumed, computes its own per-branch restore targets
    and resets its post-mutation tips. A candidate branch that does not resolve is
    not snapshotted -- warn so the operator knows a rollback will not cover it.

    ``run.own_pre_claim_moves`` (#5686) lets ``begin_attempt`` judge this
    process's own pre-claim moves (the coord-strand heal, the operator
    attestations) by their pre-move tip, while the branch is still where those
    steps left it. A branch it still cannot explain
    refuses with ``UNEXPLAINED_BRANCH_MOVE``, exactly like the executor's
    pre-check; the record is then unchanged. A resume whose reconciliation PASS
    still holds for the live target tip exempts only the target and coordination
    rows (:func:`_verified_landing_exempt_branches`), as in the pre-check.
    """
    coord_ref = run.coord_checkpoint.ref if run.coord_checkpoint is not None else None
    # #7692 (RISK-2): an undoable own move is snapshotted at its pre-move tip, so the rollback undoes it.
    seed = rollback.attestation_undo_seed(run.state, run.own_pre_claim_moves)
    rollback.capture_pre_mutation_snapshot(run.main_repo, run.state, run.lanes_manifest, coord_ref=coord_ref, is_resume=run.is_resume, seed=seed)
    for branch in rollback.missing_snapshot_branches(run.main_repo, run.lanes_manifest, coord_ref=coord_ref):
        console.print(f"[yellow]Warning:[/yellow] branch {branch!r} does not exist and is not snapshotted; a rollback will not cover it.")
    unexplained = rollback.begin_attempt(run.main_repo, run.state, own_moves=run.own_pre_claim_moves)
    # A verified landing (#5021) is never rolled back (FR-011): its resume finishes the
    # teardown. The exemption covers only the target and coordination rows (F1).
    if unexplained and _resume_reconciliation_already_passed(run):
        exempt = _verified_landing_exempt_branches(run.state, coord_ref)
        unexplained = [branch for branch in unexplained if branch not in exempt]
    if unexplained:
        live = rollback.movable_branch_tips(run.main_repo, run.state)
        restore_to = {**run.state.pre_mutation_refs, **run.state.restore_targets}
        _exit_unexplained_branch_move(
            [(branch, restore_to[branch], live.get(branch) or "") for branch in unexplained],
            heal_branch=_pending_heal_branch(run.state),
            mission_slug=run.mission_slug,
        )


@dataclass(frozen=True)
class _EarlierMoves:
    """What an earlier attempt of this consolidation did to the run-movable branches, read from the persisted snapshot (#5668).

    ``moved`` is every branch whose live tip differs from the record's restore target; ``unrestorable``
    is the subset ``consolidate --abort`` will report as NOT restored, judged by the rollback's own
    predicate (:func:`rollback.rollback_would_restore`: neither the recorded post tip nor a tip a
    persisted advance intent proves); ``unknown`` could not be resolved at all, so nothing is claimed
    about them. ``restore_to`` is each branch's restore target.
    """

    target_branch: str = ""
    moved: tuple[str, ...] = ()
    unrestorable: tuple[str, ...] = ()
    unknown: tuple[str, ...] = ()
    restore_to: dict[str, str] = field(default_factory=dict)

    @property
    def touched(self) -> bool:
        """True when an earlier attempt moved, or may have moved, a branch."""
        return bool(self.moved or self.unknown)


def _claim_refusal_change_sentence(attested: tuple[str, ...]) -> str:
    """What this run changed before a claim-time refusal: nothing, or only the operator attestations (F4)."""
    if not attested:
        return "No branch, worktree or status record was changed by this run."
    return f"No branch or worktree was changed by this run; only the operator attestation(s) for {', '.join(attested)} were recorded."


def _branches_moved_by_earlier_attempts(run: _MergeRunState) -> _EarlierMoves:
    """Which run-movable branches an earlier attempt moved, judged against the record's restore targets; nothing on a fresh run (#5668).

    Post-mutation tips are written when a phase exits, never on a kill, so a kill-left
    advance is restorable only when a persisted advance intent proves it. A branch is moved
    when its live tip is not its restore target, and unrestorable when the rollback could not
    restore it from there (:func:`rollback.rollback_would_restore`).
    """
    target = run.lanes_manifest.target_branch
    if not run.is_resume:
        return _EarlierMoves(target_branch=target)
    state = run.state
    tips = rollback.movable_branch_tips(run.main_repo, state)
    restore_to = {branch: rollback.record_restore_target(state, branch) for branch in tips}
    unknown = [branch for branch, live in tips.items() if live is None]
    moved = {branch: live for branch, live in tips.items() if live is not None and live != restore_to[branch]}
    unrestorable = [branch for branch, live in moved.items() if not rollback.rollback_would_restore(state, branch, live)]
    return _EarlierMoves(target, tuple(sorted(moved)), tuple(sorted(unrestorable)), tuple(sorted(unknown)), restore_to)


def _earlier_moves_sentences(moves: _EarlierMoves) -> str:
    """What an earlier attempt did and what ``--abort`` will and will not undo about it (leading space per sentence)."""
    holds = f" (the local target '{moves.target_branch}' currently holds content from it)" if moves.target_branch in moves.moved else ""
    text = f" That attempt already moved {', '.join(moves.moved)}{holds}." if moves.moved else ""
    if moves.unrestorable:
        was = ", ".join(f"{b} (restore target {moves.restore_to[b]})" for b in moves.unrestorable)
        text += f" `{_CONSOLIDATE_ABORT_COMMAND}` will report {was} as NOT restored: the attempt was interrupted before it recorded where it stopped."
        if moves.target_branch in moves.unrestorable:
            text += f" Restore the local target '{moves.target_branch}' to {moves.restore_to[moves.target_branch]} yourself before re-running."
    if moves.unknown:
        text += f" The current tip of {', '.join(moves.unknown)} could not be resolved, so whether that attempt moved it is unknown."
    return text


def _claim_refusal_footer(attested: tuple[str, ...], moves: _EarlierMoves) -> str:
    """The closing sentences of a claim-time refusal: a fresh run changed nothing; a resume leads with ``--abort`` (#5668).

    A resume refused after an earlier attempt already advanced a branch leaves that
    content in place, so the text starts from the restore command (the same sentence an
    up-front protected-target refusal of a resume prints) and says what it will not restore.
    """
    if not moves.touched:
        return (
            f"{_claim_refusal_change_sentence(attested)} Fix the cause, then re-run; "
            f"if an earlier attempt left partial state, run `{_CONSOLIDATE_ABORT_COMMAND}` first."
        )
    recorded = f" Only the operator attestation(s) for {', '.join(attested)} were recorded by this run." if attested else ""
    return f"{_REFUSED_WITH_EARLIER_RECORD}{_earlier_moves_sentences(moves)}{recorded} Then fix the cause and re-run."


def _refuse_claim_before_mutation(run: _MergeRunState, refusal: str) -> NoReturn:
    """Refuse the claim, saying what this run recorded and what an earlier attempt of it already moved."""
    _exit_on_claim_integrity_refusal(refusal, attested=run.recorded_attestations, earlier_moves=_branches_moved_by_earlier_attempts(run))


def _exit_on_claim_integrity_refusal(
    refusal: str,
    *,
    attested: tuple[str, ...] = (),
    earlier_moves: _EarlierMoves | None = None,
) -> NoReturn:
    """Abort before any mutation because the approved-WP claim failed integrity (#5338).

    Runs strictly pre-mutation (inside ``_clear_fresh_record_on_pre_mutation_exit``),
    so no branch or worktree was changed by this run. ``--attest-canceled-superseded``
    writes its status events BEFORE the claim (FR-012); when this run recorded any
    (``attested``), the text says so instead of claiming no status record changed.
    A resume refused after an earlier attempt moved branches (``earlier_moves``) says to
    abort first (:func:`_claim_refusal_footer`).
    The verdict leads with the same ``Reconciliation refused (fail-closed)``
    header the teardown gate prints (#5359), so operators and tooling see one
    REFUSE vocabulary whether the claim refuses early or the gate refuses late.
    """
    moves = earlier_moves or _EarlierMoves()
    # A multi-line refusal ends on a recovery line: the footer starts its own line. The text is escaped (a path may
    # hold ``[id]``) and printed unwrapped, so a recovery command stays on one copyable line.
    footer_separator = "\n" if "\n" in refusal else " "
    before_any_change = "" if moves.touched else ", before any change"
    console.print(
        f"\n[red]Error:[/red] Reconciliation refused (fail-closed) at claim time{before_any_change}: {escape(refusal.rstrip('.'))}."
        f"{footer_separator}{escape(_claim_refusal_footer(attested, moves))}",
        soft_wrap=True,
    )
    raise typer.Exit(1)


def _exit_on_claim_probe_error(exc: GitProbeError) -> NoReturn:
    """Abort clean when a git probe errored while building the claim.

    #5001: a git probe (patch_id_of/changed_paths_of) errored while deriving the
    claim's excluded/authored SHA sets. This runs strictly pre-mutation — nothing
    has landed yet — so abort clean (fail-closed) rather than let the uncaught
    GitProbeError surface as a raw traceback. Mirrors how the teardown gate's own
    GitProbeError→VerifyResult.refused(...) REFUSE is reported to the operator.
    """
    console.print(
        f"\n[red]Error:[/red] Reconciliation refused (fail-closed): a git "
        f"probe failed while building the approved-WP claim: {exc}. "
        f"{_NOTHING_TORN_DOWN} and no refs/worktrees were mutated. Resolve the "
        "underlying git issue, then re-run the merge."
    )
    raise typer.Exit(1) from exc
