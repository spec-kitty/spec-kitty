"""Dry-run forecast (preview + payload build) for the merge seam.

Mission #2057 (decompose ``cli/commands/merge.py``) — IC-06 / WP06.

The ``merge --dry-run`` preview was extracted byte-for-byte out of the ``merge``
command body: lanes-manifest load, the review-artifact consistency gate preview
(emits ``REJECTED_REVIEW_ARTIFACT_CONFLICT`` in both human and JSON output), the
``would_assign_mission_number`` scan, and the JSON/human payload build. The
dry-run JSON key set is frozen by contracts/cli-surface-contract.md (FR-001,
FR-004) and re-asserted by the golden CLI test. One-way import: this module
never imports the command shim.
"""

from __future__ import annotations

import json
from pathlib import Path

import typer

from specify_cli.version_utils import cli_version
from specify_cli.cli.console import console
from specify_cli.coordination.surface_resolver import (
    CoordinationBranchDeleted,
    CoordinationWorktreeUnmaterialized,
)
from specify_cli.core.constants import KITTY_SPECS_DIR
from specify_cli.core.paths import get_main_repo_root, resolve_merge_retention
from specify_cli.consolidation.claim_inputs import ClaimInputContext, ClaimInputSource, build_claim, claim_inputs
from specify_cli.consolidation.git_probes import GitProbeError, resolve_commit
from specify_cli.consolidation.reconciliation import (
    ApprovedWpCommitSet,
    MergeOutcomeVerifier,
    VerifyResult,
    VerifyStatus,
    claim_integrity_refusal,
    print_mission_base_note,
)
from specify_cli.lanes.persistence import (
    CorruptLanesError,
    MissingLanesError,
    require_lanes_json,
)
from specify_cli.lanes.consolidation import preview_mission_target_integration
from specify_cli.lanes.compute import lane_created_branch, lane_fully_canceled
from specify_cli.lanes.models import LanesManifest
from specify_cli.consolidation._constants import (
    DEPENDENCY_REF_SET_CHANGED,
    TARGET_BRANCH_CONTENT_CONFLICT,
    TARGET_BRANCH_CONTENT_CONFLICT_HEADER,
    TARGET_BRANCH_CONTENT_CONFLICT_REMEDIATION_UPDATE,
    logger,
)
from specify_cli.consolidation.config import MergeStrategy
from specify_cli.consolidation.mission_number.bake import assign_next_mission_number
from specify_cli.consolidation.window_gap_report import WINDOW_GAPS_KEY, gap_report_json, print_gap_report
from specify_cli.consolidation.preflight import (
    _check_mission_branch,
    mission_branch_check_required,
    refuse_protected_status_target,
)
from specify_cli.consolidation.preflight_retarget import (
    merge_record_key,
    retarget_mode,
    retarget_write_branch_refusal,
    target_override_verdict,
)
from specify_cli.consolidation.preflight_acceptance import acceptance_not_recorded_refusal
from specify_cli.consolidation.preflight_skip_worktree import skip_worktree_landing_refusal
from specify_cli.consolidation.resolve import set_changed_message
from specify_cli.consolidation.state import ConsolidationStateReadError, load_state, needs_number_assignment
from mission_runtime import ActionContextError, MissionArtifactKind, placement_seam, resolve_artifact_surface
from specify_cli.post_merge.review_artifact_consistency import (
    REJECTED_REVIEW_ARTIFACT_CONFLICT,
    ReviewArtifactPreflightResult,
    format_review_artifact_finding,
    review_artifact_finding_diagnostic,
    run_review_artifact_consistency_preflight,
)


def _effective_delete_branch(delete_branch: bool, lanes_manifest: LanesManifest) -> bool:
    """Whether the merge would really delete a branch (#5100 B6).

    An unprotected single_branch mission's ``mission_branch`` is its own
    ``target_branch`` and it has no code lanes, so the executor deletes nothing;
    report that instead of the raw retention flag.
    """
    from specify_cli.lanes.compute import is_planning_lane

    if not delete_branch:
        return False
    only_planning = all(is_planning_lane(lane) for lane in lanes_manifest.lanes)
    return not (only_planning and lanes_manifest.mission_branch == lanes_manifest.target_branch)


def _emit_dry_run_error(*, error_msg: str, json_output: bool, error_code: str | None = None, claim: ApprovedWpCommitSet | None = None) -> None:
    """Emit a dry-run error in the right channel (``error_code`` added to JSON when given).

    *claim*: the claim a refusal after the claim build was judged on; its window gaps (FR-010) ride
    on the error as ``window_gaps`` (JSON) or print before the ``Error:`` line (human). A claim
    without gaps, or none, leaves the error byte-identical.
    """
    gaps = claim.window_gaps if claim is not None else ()
    if json_output:
        payload: dict[str, object] = {"spec_kitty_version": cli_version(), "error": error_msg}
        if error_code is not None:
            payload["error_code"] = error_code
        if gaps:
            payload[WINDOW_GAPS_KEY] = gap_report_json(gaps)
        print(json.dumps(payload))
    else:
        print_gap_report(console, gaps)
        console.print(f"[red]Error:[/red] {error_msg}")


def _preview_review_artifacts(
    repo_root: Path,
    resolved_feature: str,
    wp_ids: list[str],
    *,
    json_output: bool,
) -> tuple[Path, ReviewArtifactPreflightResult]:
    """Resolve the preview dir and run the review-artifact preflight, failing closed.

    The preflight reads WP lane state from the STATUS_STATE (coord) partition. On
    a coord-topology mission whose coordination branch was deleted, or whose
    coordination worktree is not materialized (#4959), that read raises
    :class:`CoordinationBranchDeleted` / :class:`CoordinationWorktreeUnmaterialized`
    -- ``StatusReadPathNotFound(Exception)`` subclasses, not ``RuntimeError`` /
    ``OSError``. #5110: render the exception's own remediation (its ``next_step``
    is folded into ``str(exc)``) and exit 1, mirroring the real consolidation
    path's STATUS_STATE read in ``executor.py``, with a valid ``--json`` error
    object carrying the stable ``error_code`` -- never a raw traceback.
    """
    main_repo = get_main_repo_root(repo_root)
    try:
        # FR-006 (#2885): the review-artifact consistency preflight needs facts from
        # TWO partitions — WP lane state (STATUS_STATE, the coord husk for a coord
        # mission) and review-cycle artifacts (WORK_PACKAGE_TASK, PRIMARY) — and it
        # resolves each from its OWN declared home internally (see
        # ``find_rejected_review_artifact_conflicts``). The dir below stays PRIMARY
        # because it ALSO drives the ``would_assign_mission_number`` scan
        # (``meta.json`` is a PRIMARY-partition fact for every topology); passing it
        # into the preflight only supplies the mission slug (``.name``). Routed
        # through the ONE affirmative surface→filesystem seam
        # (lifecycle-gate-execution-context WP02).
        feature_dir_for_preview = resolve_artifact_surface(
            main_repo,
            resolved_feature,
            MissionArtifactKind.WORK_PACKAGE_TASK,
        ).path
        preflight = run_review_artifact_consistency_preflight(feature_dir_for_preview, wp_ids=wp_ids)
    except (CoordinationBranchDeleted, CoordinationWorktreeUnmaterialized) as exc:
        _emit_dry_run_error(error_msg=str(exc), json_output=json_output, error_code=exc.error_code)
        if not json_output:
            console.print(
                "[yellow]Dry run aborted before any state change.[/yellow] "
                "Restore the mission's coordination worktree/branch as described above, "
                "then re-run [bold]spec-kitty consolidate --dry-run[/bold]."
            )
        raise typer.Exit(1) from exc
    return feature_dir_for_preview, preflight


def _emit_review_artifact_block(
    review_artifact_preflight: ReviewArtifactPreflightResult,
    *,
    main_repo_for_diag: Path,
    resolved_feature: str,
    resolved_target_branch: str,
    json_output: bool,
) -> None:
    """Emit the review-artifact gate failure (REJECTED_REVIEW_ARTIFACT_CONFLICT).

    FR-001 (WP07/T030, traced not assumed): renders ``review_artifact_preflight``
    opaquely (``.diagnostics()`` / ``.findings``) — no independent frontmatter
    re-parse of its own. The event-sourced ``review_result`` reducer slot T029
    wired into ``run_review_artifact_consistency_preflight`` therefore reaches
    the dry-run preview automatically; no additional code change is needed here.
    """
    diagnostics = review_artifact_preflight.diagnostics(
        repo_root=main_repo_for_diag,
    )
    if json_output:
        diagnostic_code = diagnostics[0]["diagnostic_code"] if diagnostics else REJECTED_REVIEW_ARTIFACT_CONFLICT
        print(
            json.dumps(
                {
                    "spec_kitty_version": cli_version(),
                    "mission_slug": resolved_feature,
                    "target_branch": resolved_target_branch,
                    "blocked": True,
                    "blockers": diagnostics,
                    "diagnostic_code": diagnostic_code,
                }
            )
        )
        return

    console.print("[red]Error:[/red] Review artifact consistency gate failed.")
    for finding in review_artifact_preflight.findings:
        diagnostic = review_artifact_finding_diagnostic(
            finding,
            repo_root=main_repo_for_diag,
        )
        console.print(f"  - {format_review_artifact_finding(finding, repo_root=main_repo_for_diag)}")
        console.print(f"    diagnostic_code: {diagnostic['diagnostic_code']}")
        console.print(f"    branch_or_work_package: {diagnostic['branch_or_work_package']}")
        console.print(f"    violated_invariant: {diagnostic['violated_invariant']}")
        console.print(f"    latest_review_cycle_path: {diagnostic['latest_review_cycle_path']}")
        if "latest_review_cycle_verdict" in diagnostic:
            console.print(f"    latest_review_cycle_verdict: {diagnostic['latest_review_cycle_verdict']}")
        remediation = diagnostic.get("remediation", [])
        if not isinstance(remediation, list):
            remediation = [str(remediation)]
        for line in remediation:
            console.print(f"    remediation: {line}")
    console.print(f"  Mission: {resolved_feature}")


def _emit_target_content_conflict(
    *,
    resolved_feature: str,
    mission_branch: str,
    target_branch: str,
    conflicting_paths: tuple[str, ...],
    json_output: bool,
) -> None:
    """Render the stable #4892 dry-run blocker."""
    remediation = [
        TARGET_BRANCH_CONTENT_CONFLICT_REMEDIATION_UPDATE,
        "Resolve the listed conflicts, then rerun `spec-kitty consolidate --dry-run`.",
    ]
    if json_output:
        print(
            json.dumps(
                {
                    "spec_kitty_version": cli_version(),
                    "mission_slug": resolved_feature,
                    "mission_branch": mission_branch,
                    "target_branch": target_branch,
                    "blocked": True,
                    "diagnostic_code": TARGET_BRANCH_CONTENT_CONFLICT,
                    "conflicting_paths": list(conflicting_paths),
                    "remediation": remediation,
                }
            )
        )
        return

    console.print(f"[red]Error:[/red] {TARGET_BRANCH_CONTENT_CONFLICT_HEADER}")
    console.print(f"  diagnostic_code: {TARGET_BRANCH_CONTENT_CONFLICT}")
    console.print(f"  mission_branch: {mission_branch}")
    console.print(f"  target_branch: {target_branch}")
    for path in conflicting_paths:
        console.print(f"  conflicting_path: {path}")
    for line in remediation:
        console.print(f"  remediation: {line}")


def _scan_would_assign_mission_number(repo_root: Path, feature_dir_for_preview: Path) -> int | None:
    """Best-effort dry-run preview of merge-time mission_number assignment (WP10/T053)."""
    if not needs_number_assignment(feature_dir_for_preview):
        return None
    try:
        result: int = assign_next_mission_number(
            get_main_repo_root(repo_root),
            get_main_repo_root(repo_root) / KITTY_SPECS_DIR,
        )
        return result
    except Exception as exc:  # noqa: BLE001 — dry-run mission_number scan is best-effort; an unavailable kitty-specs dir must not crash the preview
        logger.warning("dry-run mission_number scan failed: %s", exc)
        return None


def _refuse_protected_status_target_in_forecast(
    main_repo: Path, mission_slug: str, lanes_manifest: LanesManifest, *, json_output: bool, retarget_pair: tuple[str, str] | None = None
) -> None:
    """``--dry-run`` parity for the #5385 preflight: report the policy's refusal with its own ``error_code``.

    #7692: a retarget forecast (*retarget_pair* ``(recorded, new)``) mirrors the entry
    preflight: the write-branch refusal first
    (:func:`~specify_cli.consolidation.preflight_retarget.retarget_write_branch_refusal`), then the
    #5385 probe RE-POINTED at the new target (``retarget_to``), never skipped.
    """
    if retarget_pair is None:
        verdict = refuse_protected_status_target(main_repo, mission_slug, lanes_manifest)
    else:
        verdict = retarget_write_branch_refusal(
            mission_branch=lanes_manifest.mission_branch, recorded_target=retarget_pair[0], effective_target=retarget_pair[1]
        ) or refuse_protected_status_target(main_repo, mission_slug, lanes_manifest, retarget_to=retarget_pair[1])
    if verdict is None:
        return
    _emit_dry_run_error(
        error_msg=f"{verdict.error_code}: {verdict.message} Next step: {verdict.next_step}",
        json_output=json_output,
        error_code=verdict.error_code,
    )
    raise typer.Exit(1)


#: ``--dry-run`` error code for the #6771 forecast refusal: the landing would introduce
#: content no approved WP authored (a lane's merged dependency branch that was never
#: declared, or genuinely un-attributable work). Stable so a scripted preflight can act on it.
UNATTRIBUTABLE_CONTENT_FORECAST = "UNATTRIBUTABLE_CONTENT_FORECAST"
#: ``--dry-run`` error code for a claim-level refusal the real run would also hit (a
#: mis-declared ``--dependency-ref``, an unevaluable claim): the preview must not be green
#: while the run refuses.
CLAIM_REFUSED_FORECAST = "CLAIM_REFUSED_FORECAST"
#: ``--dry-run`` error code for an unresolved Mission slug (#5373): no Mission could be
#: auto-detected and none was named with ``--mission``. Stable so a scripted preflight can
#: act on the refusal without parsing prose.
MISSION_SLUG_UNRESOLVED = "MISSION_SLUG_UNRESOLVED"
#: ``--dry-run`` error code for an unreadable ``lanes.json`` (missing or corrupt, #5373):
#: the LANE_STATE manifest the forecast — and the real run — require.
LANES_MANIFEST_UNREADABLE = "LANES_MANIFEST_UNREADABLE"
#: ``--dry-run`` error code for a failed mission→target integration preview (#5373): the
#: scratch-worktree preview could not be built (unrelated histories, a failed
#: ``git worktree add``, an OS-level failure).
TARGET_INTEGRATION_PREVIEW_FAILED = "TARGET_INTEGRATION_PREVIEW_FAILED"
#: ``--dry-run`` error code for the #7267 refusal: the Mission branch is missing, so the
#: real run would refuse with the same "Missing mission branch" preflight
#: (``executor.py``). The dry run refuses identically instead of reporting a clean
#: forecast.
MISSION_BRANCH_MISSING = "MISSION_BRANCH_MISSING"


def _refuse_missing_mission_branch_in_forecast(
    main_repo: Path,
    resolved_feature: str,
    lanes_manifest: LanesManifest,
    *,
    json_output: bool,
) -> None:
    """Refuse the dry run on a missing Mission branch exactly when the real run would (#7267).

    Whether the check applies at all comes from the predicate the real run uses
    (:func:`mission_branch_check_required`): a planning-artifact-only Mission, which never
    creates its recorded branch, and a resume after a verified landing are not refused.
    """
    try:
        existing_state = load_state(main_repo, merge_record_key(main_repo, resolved_feature))
    except ConsolidationStateReadError:
        logger.debug("an unreadable consolidation record is read as no record by the forecast's mission-branch check", exc_info=True)
        existing_state = None
    if not mission_branch_check_required(main_repo, lanes_manifest, existing_state):
        return
    branch_ok, branch_blocker = _check_mission_branch(
        resolved_feature,
        main_repo,
        expected_branch=lanes_manifest.mission_branch,
        mission_id=lanes_manifest.mission_id,
    )
    if branch_ok:
        return
    assert branch_blocker is not None
    _emit_dry_run_error(
        error_msg=f"Missing mission branch: {branch_blocker['expected_branch']}. Run: {branch_blocker['remediation']}",
        json_output=json_output,
        error_code=MISSION_BRANCH_MISSING,
    )
    raise typer.Exit(1)


def _declared_with_recorded(
    main_repo: Path,
    resolved_feature: str,
    cli_refs: tuple[str, ...],
    *,
    json_output: bool,
) -> tuple[tuple[str, ...], dict[str, str]]:
    """The refs the real run would verify: the recorded ones (an interrupted run's record) united with the CLI's, plus their pins (#6771).

    ``--dry-run`` previews what a plain re-run or ``--resume`` would do, and that run reads the
    persisted declaration; reading only the CLI would preview a verdict the run does not reach.
    """
    try:
        recorded = load_state(main_repo, merge_record_key(main_repo, resolved_feature))
    except ConsolidationStateReadError:
        logger.debug("an unreadable consolidation record contributes no recorded dependency refs to the forecast", exc_info=True)
        recorded = None
    if recorded is None:
        return cli_refs, {}
    if cli_refs and recorded.dependency_refs and set(cli_refs) != set(recorded.dependency_refs):
        _emit_dry_run_error(error_msg=set_changed_message(recorded.dependency_refs, cli_refs), json_output=json_output, error_code=DEPENDENCY_REF_SET_CHANGED)
        raise typer.Exit(1)
    return tuple(dict.fromkeys([*recorded.dependency_refs, *cli_refs])), dict(recorded.dependency_ref_pins)


def _forecast_claim_status_dir(main_repo: Path, mission: str, *, json_output: bool) -> Path:
    """The Mission dir the dry-run claim reads, from the one status read door.

    Resolved read-only: the forecast never seeds or materializes a coordination surface. The
    claim builder reads a directory, so a ref-sourced status (an empty or unmaterialized
    coordination worktree, or a default Mission's topic branch no checkout holds) refuses with
    the door's remedy instead of forecasting an empty history.
    """
    from specify_cli.status import ref_source_remedy, resolve_status_read

    surface = resolve_status_read(main_repo, mission)
    if surface.path is not None:
        # Local annotation re-narrows to ``Path`` (the narrow-file mypy override erases the surface's type).
        status_dir: Path = surface.path
        return status_dir
    _emit_dry_run_error(
        error_msg=f"the Mission's status is read from {surface.ref}, which has no checkout for the forecast to read. {ref_source_remedy(surface, mission)}",
        json_output=json_output,
        error_code=CLAIM_REFUSED_FORECAST,
    )
    raise typer.Exit(1)


def _forecast_landing_refs(lanes_manifest: LanesManifest, target_branch: str, excluded_canceled_wp_ids: frozenset[str]) -> tuple[str, ...]:
    """The refs the landing would integrate: the mission branch, every lane branch it folds in, and the target.

    A fully-canceled lane is left out (#7881): the real run never integrates it (the #2945 lane
    skip in ``phase_advance``, the same :func:`lane_fully_canceled` predicate over the same
    excluded set), so its branch may be absent, never created or deleted by ``accept``'s cleanup,
    and reading it would refuse a landing the real run makes. A missing branch of any other lane
    still fails closed.
    """
    lane_refs = (lane_created_branch(lanes_manifest, lane.lane_id) for lane in lanes_manifest.lanes if not lane_fully_canceled(lane, excluded_canceled_wp_ids))
    return (lanes_manifest.mission_branch, *lane_refs, target_branch)


def _refuse_unattributable_in_forecast(
    *,
    repo_root: Path,
    resolved_feature: str,
    resolved_target_branch: str,
    lanes_manifest: LanesManifest,
    dependency_refs: tuple[str, ...],
    json_output: bool,
    squashed_tree: str | None = None,
    strategy: MergeStrategy = MergeStrategy.SQUASH,
    retarget: tuple[str, str] | None = None,
) -> ApprovedWpCommitSet | None:
    """Run the content check the real run will run, before any ref moves (#6771, #7244); return the claim it built.

    The pre-#6771 forecast terminated before reconciliation ever ran, so a mission whose lane
    merged a dependency branch's newer head previewed green and refused on the real run. This
    builds a claim from the same builder (so a mis-declaration refuses here too) and runs the
    content check for the real run's strategy (:meth:`MergeOutcomeVerifier.forecast_content_verdict`):

    * squash, with the tree the squash preview staged (*squashed_tree*): the squash-sound
      blob attribution over that tree, because the per-commit scan of the mission branch
      refused landings the real run makes (#7244); lane refs still get the per-commit scan,
      because the preview does not fold lanes in (#7268);
    * merge / rebase (or a squash with nothing previewed, e.g. a missing mission branch): the
      per-commit closed-world scan over the refs the landing WOULD introduce — the mission
      branch, its lane branches and the target.

    Only the content axis is forecast — the reachability axes cannot be judged before the
    landing exists. A refusal calls :func:`_emit_dry_run_error` (so ``--json`` stays valid
    JSON) and exits 1; a refusal after the claim build carries its window gaps (FR-010). Nothing
    is mutated: the claim build and the checks are read-only. Returns ``None`` when the target
    does not resolve (no claim is built). *retarget* ``(from, to)`` (#7692) swaps the status
    surface the claim's coordination base is read from, as the retargeted run's claim phase does.
    """
    main_repo = get_main_repo_root(repo_root)
    dependency_refs, dependency_pins = _declared_with_recorded(main_repo, resolved_feature, dependency_refs, json_output=json_output)
    try:
        window_base = resolve_commit(main_repo, resolved_target_branch)
    except GitProbeError:
        # No resolvable target commit means no landing window exists to forecast, and the run's
        # own target preflight owns that refusal — a preview refusing here would only duplicate
        # it with a weaker message. Everything the forecast DOES evaluate is below this point,
        # where a probe error refuses (NFR-002).
        logger.debug("no resolvable window base for the closed-world forecast", exc_info=True)
        return None
    claim: ApprovedWpCommitSet | None = None
    try:
        status_dir = _forecast_claim_status_dir(main_repo, resolved_feature, json_output=json_output)
        # FR-012 (WP09) / FR-013 (WP17): the LIVE source excludes the canceled work packages the
        # fresh run excludes and resolves the coordination base the fresh run resolves; it keeps its
        # own (read-door) status dir.
        inputs = claim_inputs(
            ClaimInputSource.LIVE,
            ClaimInputContext(
                repo_root=main_repo,
                manifest=lanes_manifest,
                status_dir=status_dir,
                strategy=strategy.value,
                resolved_target_base=window_base,
                dependency_refs=dependency_refs,
                dependency_pins=dependency_pins,
                mission_slug=resolved_feature,
                retarget=retarget,
            ),
        )
        claim = build_claim(main_repo, lanes_manifest, inputs)
        print_mission_base_note(claim, console, quiet=json_output)
        refusal = claim_integrity_refusal(claim)
        if refusal is not None:
            _emit_dry_run_error(
                error_msg=f"Reconciliation would REFUSE (fail-closed): {refusal} The real run refuses this Mission at claim time; this dry run moved nothing.",
                json_output=json_output,
                error_code=CLAIM_REFUSED_FORECAST,
                claim=claim,
            )
            raise typer.Exit(1)
        landing_refs = _forecast_landing_refs(lanes_manifest, resolved_target_branch, inputs.excluded_canceled_wp_ids)
        result = MergeOutcomeVerifier(main_repo).forecast_content_verdict(landing_refs, claim, squashed_tree=squashed_tree, target=resolved_target_branch)
    except GitProbeError as exc:
        _emit_dry_run_error(
            error_msg=f"the closed-world reconciliation window could not be read ({exc}); the forecast cannot prove the landing is attributable (fail-closed).",
            json_output=json_output,
            error_code=CLAIM_REFUSED_FORECAST,
            claim=claim,
        )
        raise typer.Exit(1) from exc
    _forecast_verdict_or_exit(claim, result, json_output=json_output)
    return claim


def _forecast_verdict_or_exit(claim: ApprovedWpCommitSet, result: VerifyResult, *, json_output: bool) -> None:
    """Return on a PASS forecast; otherwise emit the REFUSE / FAIL the real run would hit (with the claim's gaps) and exit 1."""
    if result.status is VerifyStatus.PASS:
        return
    if result.status is VerifyStatus.REFUSE:
        reason = (result.refusal_reason or "unknown refusal").rstrip(".")
        _emit_dry_run_error(
            error_msg=(
                f"Reconciliation would REFUSE (fail-closed): {reason}. The real run refuses this landing and restores its pre-run refs; this dry run moved nothing."
            ),
            json_output=json_output,
            error_code=CLAIM_REFUSED_FORECAST,
            claim=claim,
        )
        raise typer.Exit(1)
    # The SAME clause rendering and the SAME recovery hint the real run prints: one authority
    # (``Divergence.describe`` + the verifier's attribution hint), so the two surfaces agree.
    detail = result.divergence.describe().rstrip(".") if result.divergence is not None else "unknown divergence"
    hint = f" {result.attribution_hint}" if result.attribution_hint else ""
    _emit_dry_run_error(
        error_msg=(f"Reconciliation would FAIL: {detail}.{hint} The real run refuses this landing and restores its pre-run refs; this dry run moved nothing."),
        json_output=json_output,
        error_code=UNATTRIBUTABLE_CONTENT_FORECAST,
        claim=claim,
    )
    raise typer.Exit(1)


def _forecast_recorded_target(main_repo: Path, mission_slug: str, *, fallback: str) -> str:
    """The Mission's recorded target, resolved the way the real run resolves it (#6464).

    The forecast holds the UN-retargeted ``lanes.json``, whose ``target_branch`` is also
    written from the same resolution, so *fallback* is normally identical. Resolving
    ``meta.json`` anyway (explicit target ``None``) keeps the preview and the real run
    from disagreeing when the two records have drifted apart; an unreadable
    ``meta.json`` keeps the manifest's value, because this is a preview and the real
    run's own preflights own that failure.
    """
    from specify_cli.core.paths import MissionMetaReadError, resolve_merge_target_branch

    try:
        recorded_target, _source = resolve_merge_target_branch(main_repo, mission_slug, None)
    except MissionMetaReadError:
        return fallback
    return recorded_target


def _forecast_retarget_pair(
    main_repo: Path,
    mission_slug: str,
    *,
    retarget: bool,
    recorded_target: str,
    effective_target: str,
    json_output: bool,
) -> tuple[str, str] | None:
    """The ``(recorded, new)`` pair the real run would judge as a retarget, else ``None`` (#7692, FR-009).

    The decision is :func:`~specify_cli.consolidation.preflight_retarget.retarget_mode`, the one owner the
    entry preflight reads too; this caller only renders its ``RETARGET_RESUME_MISMATCH`` as a
    dry-run error with the same message and next step the real run prints.
    """
    # Review OA-1: the record's key is the executor's (meta.json identity), not the lanes.json copy.
    mode = retarget_mode(main_repo, merge_record_key(main_repo, mission_slug), retarget=retarget, recorded=recorded_target, effective=effective_target)
    if mode.mismatch is not None:
        _emit_dry_run_error(
            error_msg=f"{mode.mismatch.error_code}: {mode.mismatch.message} Next step: {mode.mismatch.next_step}",
            json_output=json_output,
            error_code=mode.mismatch.error_code,
        )
        raise typer.Exit(1)
    return mode.pair


def _refuse_protected_target_override_in_forecast(
    main_repo: Path, mission_slug: str, *, recorded_target: str, effective_target: str, json_output: bool, retarget: bool = False
) -> None:
    """``--dry-run`` parity for the #6464 and #5783 override guards: report the refusal's own ``error_code``.

    The ONE verdict (:func:`~specify_cli.consolidation.preflight_retarget.target_override_verdict`); with
    ``retarget`` (#7692) its record check is ``RETARGET_RECORD_UNWRITABLE`` against the new target,
    exactly as the entry preflight asks it.

    A probe that cannot resolve the Mission (``ActionContextError``) ends the preview with the
    same message the real run prints (``entry_preflight``), never a traceback.
    """
    try:
        verdict = target_override_verdict(
            main_repo,
            mission_slug,
            recorded_target=recorded_target,
            effective_target=effective_target,
            retarget=retarget,
        )
    except ActionContextError as exc:
        _emit_dry_run_error(
            error_msg=f"Cannot probe where the recorded target's bookkeeping would be committed: {exc}. Fix the mission's meta.json before consolidating.",
            json_output=json_output,
        )
        raise typer.Exit(1) from exc
    if verdict is None:
        return
    _emit_dry_run_error(
        error_msg=f"{verdict.error_code}: {verdict.message} Next step: {verdict.next_step}",
        json_output=json_output,
        error_code=verdict.error_code,
    )
    raise typer.Exit(1)


#: The ``--dry-run --json`` key a retarget forecast adds (#7692): ``{"from": <recorded>, "to": <new>}``.
RETARGET_KEY = "retarget"


def _entry_preflights_in_forecast(
    main_repo: Path, mission_slug: str, lanes_manifest: LanesManifest, *, effective_target: str, retarget: bool, json_output: bool
) -> tuple[str, str] | None:
    """The entry preflight's refusals, in its order, for ``--dry-run`` (FR-009); returns the admitted retarget pair.

    ``ACCEPTANCE_NOT_RECORDED`` (#8241) -> ``RETARGET_RESUME_MISMATCH`` -> write-branch refusal -> #5385 (re-pointed under a retarget)
    -> :func:`~specify_cli.consolidation.preflight_retarget.target_override_verdict`. The forecast holds the
    UN-retargeted manifest, so the recorded target is resolved from ``meta.json`` (falling back to its
    ``target_branch``) while the effective one is the resolved ``--target`` (#6464).
    """
    unaccepted = acceptance_not_recorded_refusal(main_repo, mission_slug, target_branch=effective_target)
    if unaccepted is not None:
        _emit_dry_run_error(
            error_msg=f"{unaccepted.error_code}: {unaccepted.message} Next step: {unaccepted.next_step}",
            json_output=json_output,
            error_code=unaccepted.error_code,
        )
        raise typer.Exit(1)
    recorded_target = _forecast_recorded_target(main_repo, mission_slug, fallback=lanes_manifest.target_branch)
    pair = _forecast_retarget_pair(
        main_repo,
        mission_slug,
        retarget=retarget,
        recorded_target=recorded_target,
        effective_target=effective_target,
        json_output=json_output,
    )
    _refuse_protected_status_target_in_forecast(main_repo, mission_slug, lanes_manifest, json_output=json_output, retarget_pair=pair)
    _refuse_protected_target_override_in_forecast(
        main_repo, mission_slug, recorded_target=recorded_target, effective_target=effective_target, json_output=json_output, retarget=pair is not None
    )
    skip_worktree = skip_worktree_landing_refusal(main_repo, mission_slug, lanes_manifest, target_branch=effective_target)
    if skip_worktree is not None:
        _emit_dry_run_error(
            error_msg=f"{skip_worktree.error_code}: {skip_worktree.message} Next step: {skip_worktree.next_step}",
            json_output=json_output,
            error_code=skip_worktree.error_code,
        )
        raise typer.Exit(1)
    return pair


def run_dry_run_forecast(
    *,
    repo_root: Path,
    resolved_feature: str | None,
    resolved_target_branch: str,
    resolved_strategy: MergeStrategy,
    delete_branch: bool | None,
    remove_worktree: bool | None,
    push: bool,
    json_output: bool,
    dependency_refs: tuple[str, ...] = (),
    retarget: bool = False,
) -> None:
    """Render the ``merge --dry-run`` forecast and exit.

    Behavior-preserving extraction of the dry-run block from the ``merge``
    command body. Always terminates the dry-run path (returns on success after
    printing the payload; raises ``typer.Exit(1)`` on unresolved slug / missing
    lanes / review-artifact conflict).

    ``delete_branch`` / ``remove_worktree`` are tri-state (``None`` = flag
    unset): they are resolved against the mission's ``meta.json`` retention
    policy via :func:`resolve_merge_retention` (contracts/retention-resolver-
    contract.md, consumption contract item 2) -- the SAME resolver the merge
    executor uses -- so the forecast reports the RESOLVED cleanup decision
    instead of echoing raw flags.

    ``retarget`` (#7692) is ``--retarget``: the preflights are judged the way the entry preflight
    judges a retarget (:func:`_entry_preflights_in_forecast`), the claim reads the retargeted status
    surface, and a clean forecast adds ``"retarget": {"from", "to"}`` to the payload.
    """
    if not resolved_feature:
        _emit_dry_run_error(
            error_msg="Mission slug could not be resolved. Use --mission <slug>.",
            json_output=json_output,
            error_code=MISSION_SLUG_UNRESOLVED,
        )
        raise typer.Exit(1)

    # The ONE placement seam for this mission — every partition-routed read
    # below (LANE_STATE, PRIMARY_METADATA) goes through it, mirroring the
    # executor's seam construction in ``_run_lane_based_consolidation``.
    seam = placement_seam(get_main_repo_root(repo_root), resolved_feature)
    try:
        # FR-001 (#2185): ``lanes.json`` is a LANE_STATE (PRIMARY-partition)
        # artifact — it lives ONLY on the PRIMARY checkout post-#2106. The
        # kind-blind ``candidate_feature_dir_for_mission`` lands on the STATUS-only
        # ``-coord`` husk for a coord-topology mission, where ``lanes.json`` is
        # absent → the forecast spuriously reports missing lanes. Route by kind so
        # the dry-run reads the real PRIMARY lane manifest.
        lanes_manifest = require_lanes_json(seam.read_dir(MissionArtifactKind.LANE_STATE))
    except (MissingLanesError, CorruptLanesError) as exc:
        _emit_dry_run_error(error_msg=str(exc), json_output=json_output, error_code=LANES_MANIFEST_UNREADABLE)
        raise typer.Exit(1) from exc
    # #7267 (operator ruling 2026-11-08): the dry run refuses on a missing Mission
    # branch with the SAME refusal as the real run's preflight (executor.py's
    # ``_check_mission_branch``), and under the SAME skip predicate
    # (``mission_branch_check_required``), instead of reporting a clean forecast for
    # a run that would refuse or refusing one that would land. Placed after ``require_lanes_json`` — the check needs the
    # manifest's recorded ``mission_branch`` — and before every status read, so a
    # deleted branch cannot surface as an unhandled status-read error either.
    _refuse_missing_mission_branch_in_forecast(get_main_repo_root(repo_root), resolved_feature, lanes_manifest, json_output=json_output)
    retarget_pair = _entry_preflights_in_forecast(
        get_main_repo_root(repo_root), resolved_feature, lanes_manifest, effective_target=resolved_target_branch, retarget=retarget, json_output=json_output
    )

    # FR-007/FR-008/FR-009: Run the same review-artifact consistency gate
    # that real merge runs (issue #991). When a rejected review-cycle
    # artifact still sits on an approved/done WP, real merge exits with
    # REJECTED_REVIEW_ARTIFACT_CONFLICT — dry-run must surface the same
    # blocker in both human and JSON output, so operators can trust the
    # preview as a readiness signal.
    dry_run_all_wp_ids: list[str] = [wp for lane in lanes_manifest.lanes for wp in lane.wp_ids]
    feature_dir_for_preview, review_artifact_preflight = _preview_review_artifacts(
        repo_root,
        resolved_feature,
        dry_run_all_wp_ids,
        json_output=json_output,
    )
    if not review_artifact_preflight.passed:
        _emit_review_artifact_block(
            review_artifact_preflight,
            main_repo_for_diag=get_main_repo_root(repo_root),
            resolved_feature=resolved_feature,
            resolved_target_branch=resolved_target_branch,
            json_output=json_output,
        )
        raise typer.Exit(1)

    try:
        integration_preview = preview_mission_target_integration(
            get_main_repo_root(repo_root),
            lanes_manifest.mission_branch,
            resolved_target_branch,
            strategy=resolved_strategy,
        )
    except (RuntimeError, OSError) as exc:
        # A *non-conflict* preview failure — unrelated histories, a failed
        # ``git worktree add`` (RuntimeError), or an OS-level failure from the
        # scratch worktree (mkdtemp / write_bytes / fsdecode → OSError). Route it
        # through the same channel as every other dry-run error so ``--json``
        # output stays valid JSON (a raw traceback would corrupt it) and
        # terminate the path.
        _emit_dry_run_error(error_msg=str(exc), json_output=json_output, error_code=TARGET_INTEGRATION_PREVIEW_FAILED)
        raise typer.Exit(1) from exc
    if integration_preview.conflicting_paths:
        _emit_target_content_conflict(
            resolved_feature=resolved_feature,
            mission_branch=lanes_manifest.mission_branch,
            target_branch=resolved_target_branch,
            conflicting_paths=integration_preview.conflicting_paths,
            json_output=json_output,
        )
        raise typer.Exit(1)

    # #6771 / #7244: predict the content refusal the real run's strategy would hit, on the
    # content this landing would introduce — before this preview reports anything as ready.
    claim = _refuse_unattributable_in_forecast(
        repo_root=repo_root,
        resolved_feature=resolved_feature,
        resolved_target_branch=resolved_target_branch,
        lanes_manifest=lanes_manifest,
        dependency_refs=dependency_refs,
        json_output=json_output,
        squashed_tree=integration_preview.squashed_tree if resolved_strategy is MergeStrategy.SQUASH else None,
        strategy=resolved_strategy,
        retarget=retarget_pair,
    )

    would_assign_number = _scan_would_assign_mission_number(repo_root, feature_dir_for_preview)

    # FR-008 (#3131, #3833): resolve the SAME retention decision the merge
    # executor would make -- via the single shared resolver -- off the mission's
    # PRIMARY_METADATA dir: the SAME surface the executor's retention leg reads
    # (``placement_seam(...).read_dir(MissionArtifactKind.PRIMARY_METADATA)`` in
    # ``_run_lane_based_consolidation``) and the abort path reads too. Do NOT read it off
    # ``feature_dir_for_preview`` above -- that is the WORK_PACKAGE_TASK surface
    # (kept for the review-artifact gate and the mission-number scan), a SECOND,
    # independent derivation of "where meta.json lives" that happens to resolve
    # to the same ``kitty-specs/<slug>/`` dir for every topology today; if the
    # WORK_PACKAGE_TASK home ever diverged from PRIMARY_METADATA, a preview read
    # off it would report "will delete" while the real merge retains.
    primary_meta_dir = seam.read_dir(MissionArtifactKind.PRIMARY_METADATA)
    retention_decision = resolve_merge_retention(
        primary_meta_dir,
        explicit_delete_branch=delete_branch,
        explicit_remove_worktree=remove_worktree,
    )

    payload: dict[str, object] = {
        "spec_kitty_version": cli_version(),
        "mission_slug": resolved_feature,
        "target_branch": resolved_target_branch,
        "strategy": resolved_strategy.value,
        "delete_branch": _effective_delete_branch(retention_decision.delete_branch, lanes_manifest),
        "remove_worktree": retention_decision.remove_worktree,
        "push": push,
        "mission_branch": lanes_manifest.mission_branch,
        "lanes": [lane.to_dict() for lane in lanes_manifest.lanes],
        "would_assign_mission_number": would_assign_number,
        "retention": {
            "branch_source": retention_decision.branch_source,
            "worktree_source": retention_decision.worktree_source,
            "warnings": list(retention_decision.warnings),
        },
        # FR-010: always present; ``[]`` when no work package was judged by its approval-stamp bound.
        WINDOW_GAPS_KEY: gap_report_json(claim.window_gaps) if claim is not None else [],
    }
    if retarget_pair is not None:
        # #7692 FR-009: only a retarget forecast carries the key (FR-012: none for equal targets).
        payload[RETARGET_KEY] = {"from": retarget_pair[0], "to": retarget_pair[1]}
        if not json_output:
            console.print(f"Retarget: {retarget_pair[0]} -> {retarget_pair[1]} (would be recorded first)", markup=False)
    if dependency_refs and not json_output:
        console.print(f"[cyan]declared dependency ref(s)[/cyan] {', '.join(dependency_refs)} — their commits are attributed as inherited history.")
    if would_assign_number is not None and not json_output:
        console.print(f"[cyan]would assign[/cyan] mission_number={would_assign_number} to mission {resolved_feature}")
    if json_output:
        print(json.dumps(payload))
    else:
        print_gap_report(console, claim.window_gaps if claim is not None else ())
        console.print_json(json.dumps(payload))


__all__ = ["run_dry_run_forecast"]
