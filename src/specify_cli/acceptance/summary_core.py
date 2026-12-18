#!/usr/bin/env python3
"""Pure helpers backing ``acceptance.collect_feature_summary`` (CC25).

WP04 (coord-authority-trio-degod-01KX7094) / T021: extracted from
``acceptance/__init__.py`` to bring ``collect_feature_summary`` and
``_build_recommended_fix_order`` under the S3776 <=15 complexity gate. Every
function here is a deterministic transform over already-resolved inputs (a
``WorkPackage``, a lane snapshot, an already-loaded ``mission`` object, or
plain lists/dicts) — no filesystem or git I/O of its own. The orchestrator
(``acceptance.collect_feature_summary``) stays responsible for resolving
directories, iterating work packages, and calling into the seam; it delegates
the per-WP state/metadata-issue computation, the mission path-convention
evaluation, and the final recommendation ordering to the functions below.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from specify_cli.config.path_conventions import ProjectPathConventions, load_project_path_conventions
from specify_cli.core.paths import ContractsWaiver, read_contracts_waiver_from_meta, read_path_conventions_waiver_from_meta
from specify_cli.mission import MISSION_TYPE_SOFTWARE_DEV, get_deliverables_path, get_mission_type
from specify_cli.status_lanes import has_operator_provenance, is_acceptable_ending
from specify_cli.task_utils import WorkPackage
from specify_cli.validators.paths import artifact_tokens_for_mission, normalize_path_token, validate_mission_paths

from .gates_core import AcceptanceCheckDiagnostic

# The active-work lanes: a WP in one of these is still in flight, so the
# strict-metadata gate requires the active-phase artifacts (``assignee`` and the
# live-shell ``shell_pid``). A terminal (done/approved) WP is exempt — the
# ``assignee`` and ``shell_pid`` gates key on exactly this set (#2369).
_ACTIVE_METADATA_LANES = frozenset({"doing", "in_progress", "for_review"})

_PATH_CONVENTIONS_NOT_SATISFIED = "Path conventions not satisfied."
_MOVE_TASK_CMD = "spec-kitty agent tasks move-task"


def _runtime_metadata_field(
    snapshot: Mapping[str, Any],
    key: str,
    *,
    fallback_key: str | None = None,
) -> str | None:
    """Shared read-side accessor for the agent/assignee/shell_pid metadata family.

    Reads *key* from the reduced snapshot; when absent/falsy and a
    *fallback_key* is supplied, resolves through that derived read-root slot
    instead. Only ``agent`` uses the fallback (-> the reducer's
    ``implementer_of_record`` projection, WP04 #4786): the live claim slot is
    correctly released on a review-rejection rollback (#4673), so this lets an
    ordinary reject -> re-review -> approve cycle still report the durable
    implementer of record instead of reading as unowned.
    """
    value = snapshot.get(key)
    if value:
        return str(value)
    if fallback_key is not None:
        fallback = snapshot.get(fallback_key)
        if fallback:
            return str(fallback)
    return None


@dataclass
class WorkPackageState:
    work_package_id: str
    lane: str
    title: str
    path: str
    has_lane_entry: bool
    latest_lane: str | None
    metadata: dict[str, str | None] = field(default_factory=dict)
    #: Operator-authored cancellation provenance carried from the reduced
    #: snapshot at the bucketing seam (WP02 / FR-001). The provenance-free
    #: ``lane -> [wp_id]`` bucket cannot distinguish a canceled WP with an
    #: operator reason from a synthetic one; carrying the flag per-WP here lets
    #: the acceptable-ending decision for the ``canceled`` case be made per-WP
    #: rather than lane-level. ``False`` for every non-canceled WP.
    has_operator_provenance: bool = False


def missing_implementer_issue(
    wp_id: str,
    lane: str,
    implementer: str | None,
    *,
    mission: str,
    has_provenance: bool = False,
    generic_claimant: str | None = None,
) -> str | None:
    """The strict gate's missing-implementer issue for one WP, or ``None`` (#5781).

    ``None`` when the WP has an implementer of record, and for a ``canceled`` WP
    without one whose cancellation carries operator provenance (*has_provenance*,
    #7936): an operator-canceled WP has no implementer to record, and none is
    fabricated. A synthetic cancellation keeps the check, as it stays a lane blocker.
    Otherwise the issue names a repair only when the state machine allows an implementing claim from *lane*
    (:func:`~specify_cli.status.review_roles.implementer_claim_target`); the command
    it prints is that claim, so running it records the implementer this gate reads.

    ``generic_claimant`` is the placeholder actor (one of ``GENERIC_IMPLEMENTATION_ACTORS``)
    that did claim the WP, when one did: such a claim names no implementer, so the issue
    says so and asks for the claim to be recorded under a real agent name (an
    ``orchestrator-api`` caller passes it as ``--actor``).
    """
    from specify_cli.status import implementer_claim_target, implementer_release_target

    if implementer or (lane == "canceled" and has_provenance):
        return None
    prefix = f"{wp_id}: missing agent in canonical runtime state (no implementing claim recorded"
    if generic_claimant:
        prefix += (
            f"; it was claimed by the placeholder actor '{generic_claimant}', which names no implementer: "
            "claim under a real agent name (`--agent <name>`, or `--actor <name>` for orchestrator-api)"
        )
    target = implementer_claim_target(lane)
    release = implementer_release_target(lane)
    if target is None and release is not None:
        # The lane hands back to planned (move-task asks every move to planned for a feedback file);
        # a named agent then claims it.
        return (
            f"{prefix}; run `{_MOVE_TASK_CMD} {wp_id} --to {release.value} --review-feedback-file <file> "
            f"--mission {mission}`, "
            f"then `{_MOVE_TASK_CMD} {wp_id} --to claimed --agent <name> --mission {mission}` to claim it)"
        )
    if target is None:
        # No single command records a claim from here: a review or terminal lane is left only
        # through a review verdict or a forced operator rewind, after which a real agent claims it.
        return (
            f"{prefix}; no command applies from lane '{lane}': it is left only by a review rejection back to "
            "planned or a forced operator rewind, after which a named --agent claims it)"
        )
    return f"{prefix}; run `{_MOVE_TASK_CMD} {wp_id} --to {target.value} --agent <name> --mission {mission}` to claim it)"


def build_work_package_state(
    wp: WorkPackage,
    wp_id: str,
    wp_snapshot: Mapping[str, Any] | None,
    *,
    wp_path_root: Path,
    strict_metadata: bool,
    implementer: str | None,
    generic_claimant: str | None = None,
) -> tuple[WorkPackageState, list[str]]:
    """Pure: build one WP's summary state + its metadata-gate issues.

    ``implementer`` is the WP's implementer of record, read by the caller from the
    event log through the single authority :mod:`specify_cli.status.review_roles`
    (#5781). The strict gate reads only it, never the snapshot ``agent`` slot: that
    slot is filled by a claim sidecar, which orchestrator-api claims recorded without
    before #5781, so a slot read refused every API-claimed Mission.

    ``wp`` supplies authored presentation fields only; ``wp_snapshot`` supplies
    every runtime field. Both are already-resolved inputs, so this function
    performs no filesystem or event-log I/O of its own.

    ``wp_path_root`` is the root ``wp.path`` was resolved under — for the
    accept gate the placement seam's checkout root (the MAIN repo root, or the
    owned checkout root), never the raw caller ``repo_root`` (#3656): a
    linked-worktree invocation resolves PRIMARY-partition WP reads against the
    main root, so anchoring ``relative_to`` on the worktree would raise.
    """
    title = (wp.title or "").strip('"')
    snapshot = wp_snapshot or {}
    lane_value = snapshot.get("lane")
    canonical_lane = str(lane_value) if lane_value is not None else None
    bucket_lane = canonical_lane if canonical_lane is not None else "planned"
    # Display only: the live claim slot, else the implementer of record. The gate
    # below never reads it.
    metadata: dict[str, str | None] = {
        "lane": canonical_lane,
        "agent": _runtime_metadata_field(snapshot, "agent", fallback_key="implementer_of_record") or implementer,
        "assignee": _runtime_metadata_field(snapshot, "assignee"),
        "shell_pid": _runtime_metadata_field(snapshot, "shell_pid"),
    }

    operator_provenance = has_operator_provenance(wp_snapshot)
    metadata_issues: list[str] = []
    if strict_metadata:
        missing_implementer = missing_implementer_issue(
            wp_id,
            bucket_lane,
            implementer,
            mission=wp.feature,
            has_provenance=operator_provenance,
            generic_claimant=generic_claimant,
        )
        if missing_implementer is not None:
            metadata_issues.append(missing_implementer)
        # ``shell_pid`` identifies the live interactive shell that claimed a WP
        # in ``spec-kitty next`` — an artifact of the ACTIVE-work phase, and one
        # the orchestrator executor never stamps. Require it (and ``assignee``)
        # only for active lanes: a terminal (done/approved) WP has no live
        # shell, so demanding it there is a false positive that blocks every
        # orchestrator-completed mission from passing accept (#2369).
        if canonical_lane in _ACTIVE_METADATA_LANES:
            if not metadata["assignee"]:
                metadata_issues.append(f"{wp_id}: missing assignee in canonical runtime state")
            if not metadata["shell_pid"]:
                metadata_issues.append(f"{wp_id}: missing shell_pid in canonical runtime state")

    state = WorkPackageState(
        work_package_id=wp_id,
        lane=bucket_lane,
        title=title,
        path=str(wp.path.relative_to(wp_path_root)),
        has_lane_entry=canonical_lane is not None,
        latest_lane=canonical_lane,
        metadata=metadata,
        # Read provenance through the single shared accessor (no inlined
        # ``reason_source == "operator"``); ``False`` for every non-canceled WP.
        has_operator_provenance=operator_provenance,
    )
    return state, metadata_issues


def build_canceled_wp_report(wp_id: str, wp_snapshot: Mapping[str, Any] | None) -> dict[str, str] | None:
    """Return the ``canceled_wps`` report entry for an operator-canceled WP, else ``None``.

    Pure builder for the NFR-003 ``accept --json`` ``canceled_wps`` array: an
    accept-eligible (operator-provenance) canceled WP yields the pinned shape
    ``{wp_id, reason, actor, at}`` read from the reduced snapshot slots
    (``cancellation_reason`` / ``actor`` / ``last_transition_at``); every other
    WP — including a synthetic cancellation, which stays a blocker, not a report
    entry — yields ``None``. Provenance is decided through the single shared
    :func:`has_operator_provenance` accessor.
    """
    if not has_operator_provenance(wp_snapshot):
        return None
    snapshot = wp_snapshot or {}
    return {
        "wp_id": wp_id,
        "reason": str(snapshot.get("cancellation_reason") or ""),
        "actor": str(snapshot.get("actor") or ""),
        "at": str(snapshot.get("last_transition_at") or ""),
    }


def _path_prefix_for_mission(mission: Any, feature_dir: Path) -> str | None:
    if getattr(mission, "domain", None) != "research":
        return None
    path = get_deliverables_path(feature_dir, mission_slug=feature_dir.name)
    return str(path) if path is not None else None


#: The mission-artifact token the meta.json contracts waiver governs (#5298).
_CONTRACTS_ARTIFACT = "contracts"


def _contracts_waiver_effect(mission: Any, feature_dir: Path, planning_read_dir: Path) -> tuple[frozenset[str], str | None]:
    """Resolve the meta.json contracts waiver into ``(waived tokens, notice)`` (#5298).

    Consulted only when ``contracts`` is BOTH a declared path convention and a
    declared mission artifact resolved on the mission surface (not research's
    ``path_prefix`` mode) -- exactly the case ``validate_mission_paths`` can
    waive -- so the notice never claims a waiver the validator did not apply.
    The notice is the operator-facing trail: the rationale of an honoured
    waiver, a warning when the waiver contradicts an existing ``contracts/``
    directory, or the warning of a malformed one (which waives nothing --
    fail-closed).
    """
    paths = mission.config.paths or {}
    declared = {normalize_path_token(path) for path in (paths.values() if isinstance(paths, Mapping) else paths)}
    waivable = _CONTRACTS_ARTIFACT in declared and _CONTRACTS_ARTIFACT in artifact_tokens_for_mission(mission)
    if not waivable or _path_prefix_for_mission(mission, feature_dir) is not None:
        return frozenset(), None
    waiver: ContractsWaiver = read_contracts_waiver_from_meta(planning_read_dir)
    if not waiver.waived:
        return frozenset(), waiver.warning
    if (planning_read_dir / _CONTRACTS_ARTIFACT).is_dir():
        # The Mission declares no contracts yet ships a contracts/ directory: the
        # directory satisfies the requirement, so nothing was waived. Say so.
        notice = f"Warning: meta.json declares contracts: none ({waiver.rationale}) but a contracts/ directory exists; remove the declaration or the directory."
    else:
        notice = f"contracts/ requirement waived by meta.json (contracts: none): {waiver.rationale}"
    return frozenset({_CONTRACTS_ARTIFACT}), notice


def _with_notice(text: str, notice: str | None) -> str:
    return f"{text}\n{notice}" if notice else text


def _joined_notice(*notices: str | None) -> str | None:
    present = [notice for notice in notices if notice]
    return "\n".join(present) if present else None


#: Notices naming why path conventions were advisory (#7566), kept beside the
#: misses so the decision stays auditable in the accept output.
_RUN_WAIVER_NOTICE = "path conventions waived for this run (--waive-path-conventions): {reason}"
#: Said instead of checking when there is nothing to check, so the check never vanishes silently.
_NO_DEFINITION_NOTICE = "path conventions not checked: the Mission recorded no mission-type definition"
_NO_CONVENTIONS_NOTICE = "path conventions not checked: the Mission's recorded definition declares none"
_META_WAIVER_NOTICE = "path conventions waived by meta.json (path_conventions: waived): {rationale}"


def _path_conventions_waiver_effect(planning_read_dir: Path, run_reason: str | None) -> tuple[bool, str | None]:
    """Whether path conventions are waived for this Mission, and the notice saying why (#7566).

    The per-run reason (``accept --waive-path-conventions``) and the Mission's own
    ``meta.json`` declaration both waive; both notices are kept when both apply. A
    malformed declaration waives nothing and returns its warning, which then rides
    on the blocking text. Metadata validation is never touched (C-006).
    """
    run_notice = _RUN_WAIVER_NOTICE.format(reason=run_reason.strip()) if run_reason and run_reason.strip() else None
    waiver: ContractsWaiver = read_path_conventions_waiver_from_meta(planning_read_dir)
    meta_notice = _META_WAIVER_NOTICE.format(rationale=waiver.rationale) if waiver.waived else waiver.warning
    return bool(run_notice) or waiver.waived, _joined_notice(run_notice, meta_notice)


def _overrides_for(repo_root: Path, mission_type: str) -> dict[str, str]:
    """The project's overrides for ``mission_type``: per-type over flat, key by key (#7748)."""
    conventions: ProjectPathConventions = load_project_path_conventions(repo_root)
    overrides: dict[str, str] = conventions.for_mission_type(mission_type)
    return overrides


def evaluate_path_conventions(
    mission: Any,
    repo_root: Path,
    feature_dir: Path,
    planning_read_dir: Path,
    *,
    strict_metadata: bool,
    candidate_source_roots: Sequence[Path] = (),
    holding_checkout: Path | None = None,
    path_conventions_waiver_reason: str | None = None,
) -> tuple[list[str], str | None, frozenset[str]]:
    """Evaluate mission path conventions; returns violations, warning, and dedup tokens.

    Mission path conventions block acceptance by default, but under
    ``--lenient`` (``strict_metadata=False``) they are advisory: surfaced as a
    non-blocking warning instead of a hard ``path_violations`` entry so repos
    with a non-default layout (e.g. a Go service using ``internal/`` with no
    top-level ``tests/``) can be accepted with ``accept --lenient`` rather than
    the empty-directory workaround (issue #1892). ``validate_mission_paths`` is
    invoked non-strict here so the caller owns the blocking decision rather
    than catching a raise. ``mission`` is the Mission's recorded definition as
    :func:`~specify_cli.acceptance.recorded_conventions.recorded_mission` reads
    it. When there is none, or it declares no path conventions, nothing is
    checked and the returned warning says so: ``([], <notice>, frozenset())``.

    #5298: a Mission may waive the ``contracts`` deliverable with a
    ``meta.json`` declaration (``"contracts": "none"`` + ``contracts_rationale``,
    read by :func:`~specify_cli.core.paths.read_contracts_waiver_from_meta`).
    The waived token is passed down to ``validate_mission_paths`` (the waiver
    applies at or below this single caller). The waiver's rationale -- or a
    malformed waiver's warning -- rides along in the returned text so the
    decision stays auditable in the accept output. The waived token is also
    returned with the dedup tokens (in both modes): the Mission declared the
    artifact absent on purpose, so the caller drops it from the
    "Optional artifacts missing" warning too.

    #7748: overrides resolve per mission type -- the Mission's type comes from
    ``meta.json`` (the expression ``get_mission_for_feature`` loads it with), and
    ``project.path_conventions.<type>`` wins over the flat value for that type only.

    #7566: path conventions are also advisory, with metadata still strict, when
    the run passes ``path_conventions_waiver_reason`` (``accept
    --waive-path-conventions``) or the Mission's ``meta.json`` declares
    ``"path_conventions": "waived"`` with a rationale. The latter applies on every
    accept path, orchestrator-api included (operator ruling Q4).
    """
    if mission is None:
        return [], _NO_DEFINITION_NOTICE, frozenset()
    if not mission.config.paths:
        return [], _NO_CONVENTIONS_NOTICE, frozenset()
    waived_tokens, waiver_notice = _contracts_waiver_effect(mission, feature_dir, planning_read_dir)
    # The type is read from ``feature_dir``, the same meta.json ``get_mission_for_feature``
    # loaded ``mission`` from, so the per-type overrides always match the conventions being
    # checked. The waivers read ``planning_read_dir``, the one surface every #5298 / #7566
    # waiver reader uses; the two answer different questions and need not share a file.
    mission_type = get_mission_type(feature_dir) or MISSION_TYPE_SOFTWARE_DEV

    # Mission-artifact paths (e.g. ``contracts/``) live on the PRIMARY mission
    # surface, not the repo root — resolve them via the canonical
    # ``planning_read_dir`` seam (same surface ``_missing_artifacts`` uses),
    # never ``repo_root`` (#2115 / #1716 residual). Build paths stay repo-root.
    path_result = validate_mission_paths(
        mission,
        repo_root,
        strict=False,
        path_prefix=_path_prefix_for_mission(mission, feature_dir),
        feature_dir=planning_read_dir,
        path_overrides=_overrides_for(repo_root, mission_type),
        # #4254: acceptance runs BEFORE the approved lane's source is
        # integrated, so a build path introduced by that lane exists only in
        # its worktree. The caller supplies approved lanes only.
        candidate_source_roots=candidate_source_roots,
        waived_artifact_tokens=waived_tokens,
        holding_checkout=holding_checkout,
        mission_type=mission_type,
    )
    if not path_result.missing_paths:
        return [], waiver_notice, waived_tokens
    paths_waived, paths_notice = _path_conventions_waiver_effect(planning_read_dir, path_conventions_waiver_reason)
    waiver_notice = _joined_notice(waiver_notice, paths_notice)
    artifact_tokens = artifact_tokens_for_mission(mission)
    dedup_tokens = frozenset(normalize_path_token(token) for token in path_result.missing_artifact_tokens if normalize_path_token(token) in artifact_tokens)
    # Landing fold (#7566): a path-convention waiver covers layout paths only. A
    # missing Mission artifact (e.g. ``contracts/``) keeps blocking unless its own
    # narrower waiver (#5298 ``contracts: none``) took it out of the result.
    unwaived_artifacts = dedup_tokens - waived_tokens
    if strict_metadata and (not paths_waived or unwaived_artifacts):
        return [_with_notice(path_result.format_errors() or _PATH_CONVENTIONS_NOT_SATISFIED, waiver_notice)], None, dedup_tokens | waived_tokens
    return [], _with_notice(path_result.format_warnings() or _PATH_CONVENTIONS_NOT_SATISFIED, waiver_notice), waived_tokens


def build_warnings(
    *,
    missing_optional: list[str],
    path_violations: list[str],
    path_convention_warning: str | None,
) -> list[str]:
    """Pure: assemble the summary's non-blocking warnings list."""
    warnings: list[str] = []
    if missing_optional:
        warnings.append("Optional artifacts missing: " + ", ".join(missing_optional))
    if path_violations:
        warnings.append(_PATH_CONVENTIONS_NOT_SATISFIED)
    elif path_convention_warning:
        warnings.append(path_convention_warning)
    return warnings


def _has_blocked_check(blocked_checks: list[AcceptanceCheckDiagnostic], check: str) -> bool:
    return any(item.check == check for item in blocked_checks)


def _has_non_terminal_lane(lanes: dict[str, list[str]]) -> bool:
    """True when any lane bucket holds a WP that is not unconditionally acceptable.

    Routes the retired inlined ``{"approved", "done"}`` set through the single
    acceptable-ending authority (FR-005 / directive 044). This is the
    provenance-free ``lane -> [wp_id]`` recommended-fix view, so it evaluates the
    predicate at ``has_provenance=False`` — identifying exactly the
    unconditionally-acceptable ``approved``/``done`` lanes and treating every
    other lane (``canceled`` included) as a fix candidate. The per-WP
    provenance-aware acceptability decision lives on
    ``AcceptanceSummary.all_done`` / ``.canceled_wps``.
    """
    return any(wp_ids for lane, wp_ids in lanes.items() if not is_acceptable_ending(lane, has_provenance=False))


def _lanes_need_moving(lanes: dict[str, list[str]], all_packages_acceptable: bool | None) -> bool:
    """Whether the "move all work packages" step applies: provenance-aware when the caller knows provenance."""
    if all_packages_acceptable is None:
        return _has_non_terminal_lane(lanes)
    if not any(lanes.values()):
        return False  # no tracked work packages: there is nothing to move
    delivered = any(wp_ids for lane, wp_ids in lanes.items() if is_acceptable_ending(lane, has_provenance=False))
    return not (all_packages_acceptable and delivered)


def _has_issue_containing(issues: list[str], needle: str) -> bool:
    return any(needle in issue for issue in issues)


def _build_recommended_fix_order(
    *,
    lanes: dict[str, list[str]],
    metadata_issues: list[str],
    activity_issues: list[str],
    unchecked_tasks: list[str],
    needs_clarification: list[str],
    missing_artifacts: list[str],
    git_dirty: list[str],
    path_violations: list[str],
    blocked_checks: list[AcceptanceCheckDiagnostic],
    all_packages_acceptable: bool | None = None,
) -> list[str]:
    """Pure: each independent trigger contributes exactly one message, in this
    fixed order, regardless of which inputs the caller happened to populate.

    ``all_packages_acceptable`` is the provenance-aware lane decision ``collect_feature_summary``
    holds (the same override :func:`~specify_cli.acceptance.gates_core._normalized_unchecked_tasks`
    takes). With it, an operator-canceled work package no longer asks the operator to "move all
    work packages to approved or done" (#7881): that step would undo a cancellation acceptance
    accepts. The step still fires when no work package was delivered. ``None`` keeps the
    provenance-blind lane view.
    """
    checks: list[tuple[bool, str]] = [
        (bool(git_dirty), "Commit, stash, or discard working tree changes before acceptance."),
        (
            _has_blocked_check(blocked_checks, "mission_branch"),
            "Switch to the mission branch or configured target branch named in the branch failure.",
        ),
        (bool(missing_artifacts), "Restore required mission artifacts before acceptance."),
        (bool(metadata_issues), "Fix work-package metadata issues."),
        (_lanes_need_moving(lanes, all_packages_acceptable), "Move all work packages to approved or done."),
        (bool(unchecked_tasks), "Complete unchecked items in tasks.md."),
        (bool(needs_clarification), "Resolve open NEEDS CLARIFICATION markers."),
        (
            _has_blocked_check(blocked_checks, "acceptance_matrix"),
            "Create or restore kitty-specs/<mission>/acceptance-matrix.json.",
        ),
        (
            _has_blocked_check(blocked_checks, "lanes_manifest"),
            "Restore or regenerate kitty-specs/<mission>/lanes.json.",
        ),
        (
            _has_issue_containing(activity_issues, "Evidence:"),
            "Fill missing acceptance matrix evidence fields.",
        ),
        (
            _has_issue_containing(activity_issues, "Acceptance matrix verdict is"),
            "Resolve pending or failing acceptance matrix criteria and negative invariants.",
        ),
        (
            _has_issue_containing(activity_issues, "Workflow run evidence required"),
            "Add successful GitHub Actions run evidence for workflow changes.",
        ),
        (bool(path_violations), "Fix mission path convention violations."),
    ]
    return [message for triggered, message in checks if triggered]


__all__: list[str] = []
