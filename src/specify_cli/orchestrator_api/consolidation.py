"""orchestrator-api acceptance and consolidation verbs (#5628).

``accept-mission`` and ``consolidate-mission`` plus the lane-consolidation
preflight, execution and cleanup helpers behind them. Registered on the
app by ``commands.py``.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping, Sequence
from pathlib import Path
from dataclasses import dataclass
from typing import TYPE_CHECKING, NoReturn

if TYPE_CHECKING:
    from specify_cli.acceptance import AcceptanceSummary
    from specify_cli.core.paths import RetentionDecision
    from specify_cli.consolidation.wp_evidence import EvidenceReport
    from specify_cli.lanes.models import LanesManifest

import click
import typer

from mission_runtime import consolidation_run, placement_seam
from specify_cli.consolidation.entry_preflight import merge_record_may_exist
from specify_cli.consolidation.lane_cleanup import LaneCleanupReport
from specify_cli.consolidation.origin_gate import origin_lane_branches
from specify_cli.core.contract_gate import is_allowed_error_code, validate_outbound_payload
from specify_cli.git.destructive_guard import DestructiveOpRefused
from specify_cli.git.origin_freshness import ORIGIN_CHECK_CHOICES, OriginFreshnessRefused, resolve_origin_check_mode
from specify_cli.git.origin_gate import run_origin_gate, verdict_payloads

from .envelope import (
    make_envelope,
)


from . import _common
from . import experimental
from ._common import (
    _HELP_ACTOR,
    _HELP_MISSION_SLUG,
    _emit,
    _fail,
    _planning_read_dir,
)


logger = logging.getLogger(__name__)


@dataclass
class _MergePreflightResult:
    target_branch: str
    errors: list[str]


#: Fallback code for a :class:`DestructiveOpRefused` whose real
#: ``error_code`` (``MERGE_UNSAFE_PRIMARY_OFF_TARGET`` /
#: ``MERGE_UNSAFE_PRIMARY_DIRTY`` / ``MERGE_UNSAFE_WORKTREE_DIRTY``) is not
#: (yet) registered in ``upstream_contract.json``'s ``allowed_error_codes`` --
#: that file is a derived artifact of the upstream ``spec-kitty-events`` /
#: ``spec-kitty-saas`` contract (client-repo inversion) and is not this
#: mission's to extend. Reuses the already-registered code this same command
#: emits for every OTHER merge preflight refusal, so the envelope shape stays
#: within contract while the real code survives as diagnostic ``data``
#: (mirrors ``_fail_from_decision_error``'s ``_DECISION_UNREGISTERED_CODE_FALLBACK``
#: pattern -- never a silently-dropped, never a leaked-unregistered code).
_DESTRUCTIVE_OP_REFUSED_FALLBACK = "PREFLIGHT_FAILED"


class MergeTeardownRefused(RuntimeError):
    """A merge that landed, whose post-landing cleanup refused with a stable code (#5613).

    A ``RuntimeError``, so ``consolidate_mission`` envelopes it exactly as before
    (``PREFLIGHT_FAILED``, the message in ``data["errors"]``). The code travels in
    ``data["teardown_error_code"]`` so callers key on it instead of the prose, the
    way :func:`_fail_from_destructive_op_refused` carries ``destructive_op_error_code``.
    """

    def __init__(self, message: str, *, error_code: str) -> None:
        self.error_code = error_code
        super().__init__(message)


class CodedPreflightRefused(RuntimeError):
    """A preflight refusal, before any lane was consolidated, that carries a stable code.

    A ``RuntimeError``, so ``consolidate_mission`` envelopes it as ``PREFLIGHT_FAILED`` with
    the message in ``data["errors"]``; the code travels in ``data["preflight_error_code"]``
    (and ``data["preflight_error_codes"]``) so callers key on it instead of the prose.
    Raised directly for the #5783 retarget refusal (``TARGET_OVERRIDE_RECORDED_TARGET_UNWRITABLE``).
    """

    def __init__(self, message: str, *, error_code: str | None, error_codes: Sequence[str] | None = None) -> None:
        self.error_code = error_code
        self.error_codes = tuple(error_codes) if error_codes is not None else (() if error_code is None else (error_code,))
        super().__init__(message)


class ApprovedBoundRefused(CodedPreflightRefused):
    """A lane holds work review did not approve; refused before any lane was consolidated (#5668).

    A ``RuntimeError``, so ``consolidate_mission`` envelopes it as ``PREFLIGHT_FAILED``
    with the message in ``data["errors"]``. The refusal's own code (the leading
    ``CODE:`` of its text, the first code the text names) travels in
    ``data["preflight_error_code"]`` so callers key on it instead of the prose; ``None``
    for the one refusal that carries no code. ``data["preflight_error_codes"]`` lists every
    distinct code the text names, first code first (#5720): lanes can refuse for different
    reasons in one run, and this path never gets a mixed-lane or canceled-dependency
    refusal, so every code in the list is an approval-stamp code.
    """


_HELP_ORIGIN_CHECK = (
    "Refuse (enforce, the default) or only warn (warn) when the mission's status evidence"
    " or approved lanes are behind or unreachable on their remote; off contacts nothing and accepts stale evidence."
    " Overrides SPEC_KITTY_ORIGIN_CHECK."
)
_ORIGIN_CHECK_CHOICE = click.Choice(ORIGIN_CHECK_CHOICES)


@dataclass
class _OriginGateResult:
    """Outcome of the origin gate: warnings to carry, or a refusal's headline and additive ``data``."""

    warnings: list[str]
    refusal_message: str | None = None
    refusal_data: dict[str, object] | None = None


def _origin_gate(
    mission_dir: Path,
    main_repo_root: Path,
    mission_slug: str,
    origin_check: str | None,
    *,
    with_lanes: bool = False,
    target_branch: str | None = None,
) -> _OriginGateResult:
    """Check origin freshness before any evidence is read or any lane moves (FR-004).

    The caller raises the envelope with its own literal code (``MISSION_NOT_READY`` for
    accept, ``PREFLIGHT_FAILED`` for consolidate); ``refusal_data`` carries the additive
    ``preflight_error_code(s)`` and ``origin_freshness`` (and ``target_branch`` when the
    caller resolved one, as every other consolidate refusal carries it). Warn-mode warnings also go to stderr.
    *with_lanes* adds the approved lane branches to the check and a persisted consolidation record to the
    remedy, through the same seam inputs ``consolidate`` uses; this path has no resume, so every lane that is
    not fully canceled is checked (``origin_lane_branches(..., resume=False)``).
    """
    setting = resolve_origin_check_mode(origin_check)
    seam = placement_seam(main_repo_root, mission_slug) if with_lanes else None
    try:
        warnings = run_origin_gate(
            main_repo_root,
            mission_slug,
            setting=setting,
            lane_branches=origin_lane_branches(seam, resume=False) if seam is not None else (),
            merge_record_exists=merge_record_may_exist(seam) if seam is not None else False,
        )
    except OriginFreshnessRefused as exc:
        message = str(exc)
        data: dict[str, object] = {
            **_common._mission_identity_payload(mission_dir),
            "preflight_error_code": exc.error_code,
            "preflight_error_codes": list(exc.error_codes),
            "origin_freshness": verdict_payloads(exc.verdicts),
            "errors": [message],
        }
        if target_branch is not None:
            data["target_branch"] = target_branch
        return _OriginGateResult([], exc.headline, data)
    for warning in warnings:
        typer.echo(f"Warning: {warning}", err=True)
    return _OriginGateResult(warnings)


def _fail_from_destructive_op_refused(cmd: str, mission_dir: Path, target_branch: str, exc: DestructiveOpRefused) -> NoReturn:
    """Envelope a :class:`DestructiveOpRefused` refusal instead of letting it
    escape as a raw traceback (#4753 finding B).

    ``merge_mission`` previously caught ONLY ``RuntimeError`` around
    ``_execute_lane_merge`` -- but the pre-mutation safety preflight
    (``guarded_worktree_remove`` / ``assert_worktree_clean``, reached through
    ``_apply_lane_merge_cleanup``) raises ``DestructiveOpRefused``, a plain
    ``Exception`` subclass (C-002: deliberately NOT a ``RuntimeError``, so it
    is never conflated with ``SafeCommitHeadMismatch``). That refusal is
    exactly the module's own destructive-op safety mechanism doing its job --
    it must reach the external orchestrator as a structured failure envelope,
    not a broken JSON-first contract.
    """
    real_code = exc.error_code
    envelope_code = real_code if is_allowed_error_code("orchestrator_api", real_code) else _DESTRUCTIVE_OP_REFUSED_FALLBACK
    data: dict[str, object] = {
        **_common._mission_identity_payload(mission_dir),
        "target_branch": target_branch,
        "errors": [str(exc)],
        "destructive_op_error_code": real_code,
        "remediation": exc.remediation,
    }
    if exc.worktree_path is not None:
        data["worktree_path"] = str(exc.worktree_path)
    if exc.dirty_entries:
        data["dirty_entries"] = list(exc.dirty_entries)
    _fail(cmd, envelope_code, "Merge refused: destructive operation safety check failed", data)


def _resolve_merge_target_branch(main_repo_root: Path, mission_slug: str, target: str | None) -> str:
    """Resolve the branch ``merge-mission`` integrates into.

    Order: explicit ``--target`` > meta ``merge_target_branch`` > meta
    ``target_branch`` > repo default.

    The mission target lives in the PRIMARY-checkout meta.json (like
    ``coordination_branch``), so it is read via ``primary_feature_dir_for_mission``
    — NOT the topology-aware candidate. Under coordination topology that candidate
    resolves to the coordination worktree, whose mission dir has no meta.json; the
    prior code read that surface, missed the mission's ``target_branch``, and
    silently fell back to the repo default (main) — merging into the wrong branch.
    """
    from specify_cli.core.paths import resolve_merge_target_branch

    return resolve_merge_target_branch(main_repo_root, mission_slug, target)[0]


def _build_merge_preflight(
    main_repo_root: Path,
    mission_slug: str,
    target: str | None,
) -> _MergePreflightResult:
    """Validate merge prerequisites and collect machine-readable errors."""
    from specify_cli.core.git_preflight import build_git_preflight_failure_payload, run_git_preflight
    from specify_cli.core.git_ops import run_command
    from specify_cli.lanes.persistence import CorruptLanesError, MissingLanesError, require_lanes_json

    resolved_target = _resolve_merge_target_branch(main_repo_root, mission_slug, target)
    errors: list[str] = []

    if (main_repo_root / ".git").exists():
        preflight = run_git_preflight(main_repo_root, check_worktree_list=True)
        if not preflight.passed:
            payload = build_git_preflight_failure_payload(preflight, command_name="orchestrator-api merge-mission")
            errors.append(payload["error"])
            errors.extend(payload.get("remediation", []))

        ret_local, _, _ = run_command(
            ["git", "rev-parse", "--verify", f"refs/heads/{resolved_target}"],
            capture=True,
            check_return=False,
            cwd=main_repo_root,
        )
        ret_remote, _, _ = run_command(
            ["git", "rev-parse", "--verify", f"refs/remotes/origin/{resolved_target}"],
            capture=True,
            check_return=False,
            cwd=main_repo_root,
        )
        if ret_local != 0 and ret_remote != 0:
            errors.append(f"Target branch '{resolved_target}' does not exist locally or on origin.")

    try:
        # lanes.json is a PRIMARY-partition artifact — read from the primary
        # surface, NOT the coord worktree mission_dir (#2118).
        require_lanes_json(_planning_read_dir(main_repo_root, mission_slug))
    except (MissingLanesError, CorruptLanesError) as exc:
        errors.append(str(exc))

    return _MergePreflightResult(target_branch=resolved_target, errors=errors)


def _execute_planning_only_merge(
    main_repo_root: Path,
    mission_slug: str,
    target_branch: str,
    *,
    strategy: object,
    push: bool,
    delete_branch: bool | None,
    remove_worktree: bool | None,
) -> None:
    """Run the hardened CLI closeout path while preserving JSON-only stdout."""
    import typer

    from specify_cli.cli.commands import consolidate as merge_command

    try:
        with merge_command.console.capture():
            merge_command._run_lane_based_consolidation(
                repo_root=main_repo_root,
                mission_slug=mission_slug,
                push=push,
                delete_branch=delete_branch,
                remove_worktree=remove_worktree,
                target_override=target_branch,
                strategy=strategy,
                assume_yes=True,
                # ``consolidate-mission`` ran the origin gate with the operator's
                # ``--origin-check`` before this point; do not gate (and contact origin) twice.
                origin_gated=True,
            )
    except typer.Exit as exc:
        raise RuntimeError(f"Planning-artifact closeout failed with exit code {exc.exit_code}") from exc


def _resolve_lane_merge_retention(
    main_repo_root: Path,
    mission_slug: str,
    *,
    delete_branch: bool | None,
    remove_worktree: bool | None,
) -> tuple[RetentionDecision, bool]:
    """Resolve the retention decision + mission-branch-deletable flag (C-007/T010).

    ``_execute_lane_merge`` is a genuine SECOND deletion implementation (not a
    passthrough to ``merge/executor.py``), so NFR-003 ("all cleanup paths")
    requires it to route through the same
    :func:`~specify_cli.core.paths.resolve_merge_retention` authority rather
    than deleting unconditionally. This mirrors the executor's topology-aware
    coupling **GATE** (#3131 T008 / INV-2): for a coord-topology mission (its
    primary meta.json carries a ``coordination_branch`` key) the
    mission/coordination branch is only deletable when BOTH ``delete_branch``
    and ``remove_worktree`` resolve True (``teardown_coordination``); for a
    non-coord mission it stays keyed to ``delete_branch`` alone. This guarantees
    a **retaining** coord mission's branch is never deleted here (NFR-003).

    Scope note: only the deletion GATE mirrors the executor. The orchestrator
    does NOT perform the executor's full coordination-triple teardown
    (``_teardown_coordination_triple``: coord-marker flatten + coord-worktree
    removal) — it only deletes the mission branch. A NON-retaining coord mission
    merged through orchestrator-api therefore leaves the ``coordination_branch``
    marker/worktree un-torn-down (a pre-existing orchestrator-api limitation,
    tracked separately, NOT introduced by #3131). Full coord teardown is the
    executor/CLI ``spec-kitty consolidate`` path's responsibility.
    """
    from mission_runtime import MissionArtifactKind, placement_seam
    from specify_cli.core.paths import resolve_merge_retention
    from specify_cli.mission_metadata import load_meta_or_empty

    primary_meta_dir = placement_seam(main_repo_root, mission_slug).read_dir(MissionArtifactKind.PRIMARY_METADATA)
    retention = resolve_merge_retention(
        primary_meta_dir,
        explicit_delete_branch=delete_branch,
        explicit_remove_worktree=remove_worktree,
    )
    is_coord = "coordination_branch" in load_meta_or_empty(primary_meta_dir)
    mission_branch_deletable = retention.teardown_coordination if is_coord else retention.delete_branch
    return retention, mission_branch_deletable


def _branch_tip_sha(main_repo_root: Path, branch: str) -> str | None:
    """The tip SHA of ``refs/heads/<branch>``, or ``None`` when the branch does not exist."""
    from specify_cli.core.git_ops import run_command

    ret, out, _err = run_command(
        ["git", "rev-parse", "--verify", "--quiet", f"refs/heads/{branch}"],
        capture=True,
        check_return=False,
        cwd=main_repo_root,
    )
    return out.strip() if ret == 0 and out.strip() else None


def _delete_mission_branch_at(main_repo_root: Path, lanes_manifest: LanesManifest, approved_tip: str | None) -> None:
    """Delete the mission branch only while it still sits at *approved_tip* (#5570).

    Replaces an unconditional ``git branch -D`` (``check_return=False``) that made a commit
    landing after the merge unreachable and still reported success. A branch that moved keeps
    its commits and the merge reports a failure (:class:`MergeTeardownRefused`, a ``RuntimeError``
    that ``consolidate_mission`` envelopes) carrying the ``COORD_MOVED_AFTER_LANDING`` code, which
    its message also ends with (#5613); an already-absent branch has nothing to protect. A branch
    git refuses to drop for another reason (e.g. checked out in a coordination worktree this path does not
    remove, a pre-existing limitation) is left in place with a warning, as before.

    Raises:
        MergeTeardownRefused: the branch moved past *approved_tip*; it was NOT deleted.
    """
    import logging

    from specify_cli.consolidation._constants import COORD_MOVED_AFTER_LANDING, COORD_MOVED_AFTER_LANDING_SUFFIX
    from specify_cli.git.ref_advance import RefDeleteError, RefDeleteMismatchError, delete_branch_ref

    branch = lanes_manifest.mission_branch
    if approved_tip is None or branch == lanes_manifest.target_branch:
        return
    try:
        delete_branch_ref(main_repo_root, branch, approved_tip)
    except RefDeleteMismatchError as exc:
        if exc.actual_sha is None:
            return  # already gone: nothing was destroyed by us
        raise MergeTeardownRefused(
            f"Merge landed, but mission branch {branch!r} moved to {exc.actual_sha[:12]} during cleanup (it was at {approved_tip[:12]}); "
            f"it was NOT deleted. Review the commit(s) with `git log {lanes_manifest.target_branch}..{branch}`, "
            f"land any that belong on the target, then delete the branch yourself.{COORD_MOVED_AFTER_LANDING_SUFFIX}",
            error_code=COORD_MOVED_AFTER_LANDING,
        ) from exc
    except RefDeleteError as exc:
        logging.getLogger(__name__).warning("Mission branch %s was not deleted: %s", branch, exc)


@dataclass(frozen=True)
class MissionBranchWindow:
    """The mission branch as this call found it before its first check, and every advance it made since (#7940).

    ``start_tip`` is read once, before the first refusal check judges the Mission; ``own_advances`` are the
    ``(branch, old, new)`` moves the advance-intent sink reported while the lane consolidations, the
    integration and the done marking ran. Any other commit on the mission branch was made by another
    writer during the call.
    """

    start_tip: str | None
    own_advances: tuple[tuple[str, str, str], ...] = ()
    #: The mission-branch commit ``integrate_mission_into_target`` integrated
    #: (``MissionConsolidationResult.source_sha``); ``None`` when the branch moved during the integration,
    #: so which foreign commits it carried is unknown.
    landed_source: str | None = None


def _foreign_mission_branch_commits(main_repo_root: Path, branch: str, window: MissionBranchWindow, live_tip: str) -> list[str]:
    """Commits on the mission branch since ``window.start_tip`` that none of this call's own advances made, oldest first."""
    from specify_cli.consolidation.pre_landing_window import foreign_pre_landing_commits

    if window.start_tip is None:
        return []
    own = [(old, new) for moved, old, new in window.own_advances if moved in (branch, f"refs/heads/{branch}")]
    foreign: list[str] = foreign_pre_landing_commits(main_repo_root, base=window.start_tip, landing_tip=live_tip, own_advances=own)
    return foreign


def _refuse_foreign_mission_branch_commits(main_repo_root: Path, lanes_manifest: LanesManifest, window: MissionBranchWindow, live_tip: str) -> None:
    """#7940: keep the mission branch when another writer committed to it during this call.

    The landing (``integrate_mission_into_target``) carried such a commit unjudged, or the commit came
    after it; a compare-and-swap delete at the live tip would destroy it while the envelope reported
    success (#7300 on the API path). This path has no rollback door, so the landing stays and the cleanup
    refuses before any branch is deleted, with the same code as a branch that moves during the delete.
    A git failure raises, so an unreadable window is never read as "nothing foreign".

    Raises:
        MergeTeardownRefused: a commit this call did not make is on the mission branch; it was NOT deleted.
    """
    from specify_cli.consolidation._constants import COORD_MOVED_AFTER_LANDING, COORD_MOVED_AFTER_LANDING_SUFFIX
    from specify_cli.consolidation.pre_landing_window import foreign_pre_landing_commits

    branch = lanes_manifest.mission_branch
    target = lanes_manifest.target_branch
    foreign = _foreign_mission_branch_commits(main_repo_root, branch, window, live_tip)
    if not foreign:
        return
    parts: list[str] = []
    if window.landed_source is None:
        parts.append(
            f"{_listed(foreign)} may have landed on {target!r} as part of this merge without review (the branch moved "
            f"during the integration); review that content on {target!r} and revert what does not belong"
        )
    else:
        landed = set(foreign_pre_landing_commits(main_repo_root, base=window.start_tip or "", landing_tip=window.landed_source, own_advances=()))
        carried = [sha for sha in foreign if sha in landed]
        after = [sha for sha in foreign if sha not in landed]
        if carried:
            parts.append(
                f"{_listed(carried)} landed on {target!r} as part of this merge without review (made before the landing); "
                f"review that content on {target!r} and revert what does not belong"
            )
        if after:
            parts.append(f"{_listed(after)} came after the landing and is not on {target!r}; land any that belong on the target")
    raise MergeTeardownRefused(
        f"Merge landed, but mission branch {branch!r} holds commit(s) another writer made during the merge: "
        f"{'; '.join(parts)}. The branch was NOT deleted. Review it with `git log {target}..{branch}`, "
        f"then delete the branch yourself.{COORD_MOVED_AFTER_LANDING_SUFFIX}",
        error_code=COORD_MOVED_AFTER_LANDING,
    )


def _listed(shas: Sequence[str]) -> str:
    """Up to 20 abbreviated SHAs, with a count of the rest."""
    return ", ".join(sha[:12] for sha in shas[:20]) + (f" (and {len(shas) - 20} more)" if len(shas) > 20 else "")


def _lane_tips(main_repo_root: Path, lanes_manifest: LanesManifest) -> dict[str, str]:
    """``branch -> tip`` of every code lane, read before any lane is consolidated (the validated tips)."""
    from specify_cli.consolidation.lane_cleanup import plan_lane_cleanup

    tips: dict[str, str] = {}
    for item in plan_lane_cleanup(lanes_manifest, repo_root=main_repo_root):
        tip = _branch_tip_sha(main_repo_root, item.branch) if item.branch else None
        if item.branch and tip:
            tips[item.branch] = tip
    return tips


def _consolidated_lane_tips(lanes_manifest: LanesManifest, lane_tips: dict[str, str], excluded_canceled_wp_ids: frozenset[str]) -> dict[str, str]:
    """*lane_tips* less the fully-canceled lanes the merge loop skips (#5814): only a lane that lands is judged (#7930)."""
    from specify_cli.lanes.compute import lane_created_branch, lane_fully_canceled

    skipped = {lane_created_branch(lanes_manifest, lane.lane_id) for lane in lanes_manifest.lanes if lane_fully_canceled(lane, excluded_canceled_wp_ids)}
    return {branch: tip for branch, tip in lane_tips.items() if branch not in skipped}


def _lane_and_mission_tips(main_repo_root: Path, lanes_manifest: LanesManifest, lane_id: str) -> tuple[str, str | None, str | None]:
    """``(lane branch, its tip, the mission branch tip)`` read just before the lane is consolidated (#6736)."""
    from specify_cli.consolidation.lane_cleanup import branch_tip
    from specify_cli.lanes.compute import lane_created_branch

    branch = lane_created_branch(lanes_manifest, lane_id)
    return branch, branch_tip(main_repo_root, branch), branch_tip(main_repo_root, lanes_manifest.mission_branch)


def _follow_own_auto_rebase(main_repo_root: Path, lane_tips: dict[str, str], before: tuple[str, str | None, str | None]) -> None:
    """#6736: advance a lane's validated tip over this call's own auto-rebase merge, and only that move.

    Without it the cleanup compares the rebased lane worktree with the pre-rebase tip and keeps
    every auto-rebased lane (``WORKTREE_TIP_MOVED``). Any other move leaves the validated tip in
    place, so the cleanup still refuses it.
    """
    from specify_cli.consolidation.lane_cleanup import own_auto_rebase_move

    branch, lane_before, mission_before = before
    if lane_before is None or lane_tips.get(branch) != lane_before:
        return
    move = own_auto_rebase_move(main_repo_root, branch, before=lane_before, mission_before=mission_before)
    if move is not None:
        lane_tips[branch] = move[-1]


def _apply_lane_merge_cleanup(
    main_repo_root: Path,
    lanes_manifest: LanesManifest,
    *,
    retention: RetentionDecision,
    mission_branch_deletable: bool,
    lane_tips: Mapping[str, str] | None = None,
    mission_window: MissionBranchWindow,
) -> LaneCleanupReport:
    """Mission branch first, then the lane legs through the shared lane-cleanup module (S5, FR-031).

    Gated on the RESOLVED retention decision (#3131 T010). The mission branch is deleted as a
    compare-and-swap at the tip read here (#5570), and only when every commit on it since the call
    began is one of the call's own (*mission_window*, #7940); a refusal raises
    :class:`MergeTeardownRefused` before any lane is touched, so the lanes stay as evidence.
    After that the lane legs never raise: a lane the remover cannot remove after the landing is
    reported in ``data.lane_cleanup`` (contract 1.25.0) and the envelope stays a success.
    NOTE: unlike the executor's ``_teardown_coordination_triple``, this path does NOT flatten the
    ``coordination_branch`` marker or remove the coord worktree (pre-existing orchestrator-api
    limitation, tracked separately).
    """
    from specify_cli.consolidation import lane_cleanup
    from specify_cli.coordination.coherence import CheckoutRole, residue_context_or_strictest

    if mission_branch_deletable:
        live_tip = _branch_tip_sha(main_repo_root, lanes_manifest.mission_branch)
        if live_tip is not None and lanes_manifest.mission_branch != lanes_manifest.target_branch:
            _refuse_foreign_mission_branch_commits(main_repo_root, lanes_manifest, mission_window, live_tip)
        _delete_mission_branch_at(main_repo_root, lanes_manifest, live_tip)

    items = lane_cleanup.plan_lane_cleanup(lanes_manifest, repo_root=main_repo_root, expected_tips=lane_tips)
    context = residue_context_or_strictest(main_repo_root, lanes_manifest.mission_slug, CheckoutRole.LANE)
    target = lanes_manifest.target_branch
    # No Mission-branch proof here (#7747, A): this path has no reconciliation PASS anchor to prove against.
    landing = lane_cleanup.LocalTargetAtPass(target_ref=target, passed_sha=_branch_tip_sha(main_repo_root, target) or "")
    retention_legs = lane_cleanup.LaneRetention(remove_worktree=retention.remove_worktree, delete_branch=retention.delete_branch)
    remover = lane_cleanup.GuardedLaneRemover(main_repo_root, context=context, mission_slug=lanes_manifest.mission_slug)
    report = lane_cleanup.apply(items, remover, landing=landing, retention=retention_legs)
    for kept in report.kept:
        logger.warning("Lane %s was kept (%s): %s", kept.item.lane_id, kept.code, kept.remedy)
    return report


def _refuse_protected_status_target(main_repo_root: Path, mission_slug: str, lanes_manifest: LanesManifest) -> None:
    """#5385: refuse, before any branch moves, a consolidation whose ``done`` bookkeeping the policy refuses.

    The same up-front preflight the CLI consolidation runs
    (:func:`~specify_cli.consolidation.preflight.refuse_protected_status_target`),
    raised as the ``RuntimeError`` this path reports as a failure envelope. It
    covers both the code-lane path (which would otherwise squash onto the target
    and only then fail the ``done`` write) and the planning-artifact-only
    closeout (whose console is captured, so its own refusal line is not seen).
    """
    from specify_cli.consolidation.preflight import refuse_protected_status_target

    verdict = refuse_protected_status_target(main_repo_root, mission_slug, lanes_manifest)
    if verdict is not None:
        raise RuntimeError(f"{verdict.error_code}: {verdict.message} Next step: {verdict.next_step}")


def _refuse_protected_target_override(main_repo_root: Path, mission_slug: str, lanes_manifest: LanesManifest) -> None:
    """#6464 / #5783: refuse a ``--target`` override this path cannot land, before any branch moves.

    The recorded-target preflight above reads ``meta.json``; this one reads the target this
    path would actually commit to (``lanes_manifest.target_branch``, set from the request's
    ``--target``) and asks the CLI's ONE override verdict
    (:func:`~specify_cli.consolidation.preflight_retarget.target_override_verdict`, #7692). This command
    has no ``--retarget``, so it asks with ``retarget=False``: today's #6464 then #5783 chain.

    The envelope is unchanged (contract version unchanged): the #6464 refusal
    (``PROTECTED_BRANCH_REFUSED``) is a plain ``RuntimeError``, as before; the #5783 refusal
    (``TARGET_OVERRIDE_RECORDED_TARGET_UNWRITABLE``) is a :class:`CodedPreflightRefused`, whose
    code travels in ``data.preflight_error_code``. This path has no rollback door, so both
    refuse before the first lane is consolidated.
    """
    from specify_cli.consolidation.preflight_retarget import target_override_verdict
    from specify_cli.coordination.types import PROTECTED_BRANCH_REFUSED
    from specify_cli.core.paths import MissionMetaReadError, resolve_merge_target_branch

    try:
        recorded_target, _source = resolve_merge_target_branch(main_repo_root, mission_slug, None)
    except MissionMetaReadError:
        # No readable record means no retarget to judge; the recorded-target preflight
        # above (and the rest of the command) own the unreadable meta.json.
        return
    verdict = target_override_verdict(
        main_repo_root,
        mission_slug,
        recorded_target=recorded_target,
        effective_target=lanes_manifest.target_branch,
        retarget=False,
    )
    if verdict is None:
        return
    text = f"{verdict.error_code}: {verdict.message} Next step: {verdict.next_step}"
    if verdict.error_code == PROTECTED_BRANCH_REFUSED:
        raise RuntimeError(text)
    raise CodedPreflightRefused(text, error_code=verdict.error_code)


def _refuse_persisted_retarget(main_repo_root: Path, mission_slug: str) -> None:
    """#7692 (mission review RISK-1): refuse a Mission whose merge record persisted a retarget.

    This command has no ``--retarget`` and no rollback door, so it never finishes nor overrides a
    retarget an interrupted ``spec-kitty consolidate`` persisted
    (:func:`~specify_cli.consolidation.preflight_retarget.persisted_retarget_refusal`). A
    :class:`CodedPreflightRefused` (``RETARGET_RESUME_MISMATCH``) before any branch moves, on the
    code-lane and the planning-artifact-only paths alike; the envelope is unchanged.
    """
    from specify_cli.consolidation.preflight_retarget import (
        merge_record_key,
        persisted_retarget_refusal,
    )

    # Review OA-1: keyed like the executor (meta.json identity), never by the lanes.json copy.
    verdict = persisted_retarget_refusal(main_repo_root, merge_record_key(main_repo_root, mission_slug), mission_slug)
    if verdict is not None:
        raise CodedPreflightRefused(f"{verdict.error_code}: {verdict.message} Next step: {verdict.next_step}", error_code=verdict.error_code)


def _refuse_skip_worktree_landing(main_repo_root: Path, mission_slug: str, lanes_manifest: LanesManifest) -> None:
    """#7692: refuse, before any branch moves, a run whose checkout marks a file it writes as skip-worktree.

    The CLI's one verdict (:func:`~specify_cli.consolidation.preflight_skip_worktree.skip_worktree_landing_refusal`).
    Witnessed before it: with the bit on ``status.events.jsonl`` this command squashed onto the
    target and then crashed in its ``done`` status commit, and this path has no rollback door. A
    :class:`CodedPreflightRefused` (``CHECKOUT_SKIP_WORKTREE_ENTRIES``, contract 1.29.0).
    """
    from specify_cli.consolidation.preflight_skip_worktree import skip_worktree_landing_refusal

    verdict = skip_worktree_landing_refusal(main_repo_root, mission_slug, lanes_manifest, target_branch=lanes_manifest.target_branch)
    if verdict is not None:
        raise CodedPreflightRefused(f"{verdict.error_code}: {verdict.message} Next step: {verdict.next_step}", error_code=verdict.error_code)


def _refuse_unaccepted_mission(main_repo_root: Path, mission_slug: str, target_branch: str) -> None:
    """#8241: refuse, before any branch moves, a Mission whose acceptance was never recorded.

    The CLI's one verdict (:func:`~specify_cli.consolidation.preflight_acceptance.acceptance_not_recorded_refusal`);
    ``accept-mission`` records the acceptance it reads. Called by ``consolidate_mission`` before its origin gate. A :class:`CodedPreflightRefused`
    (``ACCEPTANCE_NOT_RECORDED``, contract 1.40.0).
    """
    from specify_cli.consolidation.preflight_acceptance import acceptance_not_recorded_refusal

    verdict = acceptance_not_recorded_refusal(main_repo_root, mission_slug, target_branch=target_branch)
    if verdict is not None:
        raise CodedPreflightRefused(f"{verdict.error_code}: {verdict.message} Next step: {verdict.next_step}", error_code=verdict.error_code)


def _orchestrator_refusal_text(refusal: str) -> str:
    """The lane-check refusal for this command's envelope: ``consolidate-mission`` has no attestation flag.

    The shared text names ``--attest-approved-reviewed`` as one recovery for an unstamped
    approval; this command cannot take it, so say where attestation is done.
    """
    from specify_cli.consolidation.approved_bound import ATTEST_APPROVED_FLAG

    if ATTEST_APPROVED_FLAG not in refusal:
        return refusal
    return f"{refusal}\nconsolidate-mission has no attestation flag: attestation is done with `spec-kitty consolidate` (CLI only), not with this command."


def _refuse_post_approval_lane_content(main_repo_root: Path, mission_dir: Path, mission_slug: str, lanes_manifest: LanesManifest) -> None:
    """#5668: refuse, before the first lane is consolidated, a lane holding content committed after review approved it.

    This path merges lanes with no claim and no gate behind it (and no rollback), so
    the same lane check the ``consolidate`` claim runs
    (:func:`~specify_cli.consolidation.reconciliation.approved_bound_refusal`) must
    precede the first merge. The excluded work packages and the window base are the
    ones the executor resolves for a fresh run. Anything that stops the check from
    answering (an unreadable status log, an unresolvable base, a git probe error) refuses as well.

    The codes it can carry (``ApprovedBoundRefused.error_code`` / ``error_codes``, read with
    :func:`~specify_cli.consolidation.approved_bound.refusal_codes`): ``LANE_MOVED_AFTER_APPROVAL``,
    ``APPROVAL_STAMP_MISSING``, ``APPROVAL_STAMP_NOT_ON_LANE`` and, since contract 1.31.0,
    ``RESOLUTION_MERGE_UNREVIEWED`` (FR-004: a merge on an approved lane that carries its own content
    and that no review approval of the lane reaches).
    """
    from specify_cli.consolidation.approved_bound import refusal_codes
    from specify_cli.consolidation.done_bookkeeping import acceptably_canceled_wp_ids
    from specify_cli.consolidation.git_probes import resolve_commit
    from specify_cli.consolidation.reconciliation import approved_bound_refusal
    from specify_cli.status import StoreError

    # The target's tip is the one base every lane is measured from: it predates every commit this run merges
    # (the mission branch or a coordination tip would not on a resumed run), and an unresolvable target raises.
    target_tip = resolve_commit(main_repo_root, lanes_manifest.target_branch)
    try:
        refusal = approved_bound_refusal(
            main_repo_root,
            mission_dir,
            lanes_manifest,
            coord_base_ref=target_tip,
            excluded_canceled_wp_ids=acceptably_canceled_wp_ids(main_repo_root, mission_slug),
            excluded_window_base=target_tip,
        )
    except (StoreError, OSError) as exc:
        raise RuntimeError(f"The approved lanes could not be checked against what review approved ({exc}); no lane was merged.") from exc
    if refusal is not None:
        codes = refusal_codes(refusal)
        raise ApprovedBoundRefused(
            _orchestrator_refusal_text(refusal),
            error_code=codes[0] if codes else None,
            error_codes=codes,
        )


#: #7930: the containment code of ``consolidate-mission`` (contract 1.33.0), the code the
#: ``spec-kitty consolidate`` gate FAILs with for the same change.
OTHER_MISSION_STATUS_CHANGED = "OTHER_MISSION_STATUS_CHANGED"


def _approved_wp_ids_by_lane(mission_dir: Path, lanes_manifest: LanesManifest) -> dict[str, tuple[str, ...]]:
    """Each lane's approved (or done) work packages, as the ``consolidate`` gate's claim names them.

    A recovery step moves a work package back for rework, so it must name one the lane carries as
    approved; a lane's other work packages (canceled, in flight) are not the change's carrier.
    """
    from specify_cli.consolidation.reconciliation import _APPROVED_MEMBERSHIP_LANES
    from specify_cli.status import materialize_snapshot

    work_packages = materialize_snapshot(mission_dir).work_packages or {}
    return {
        lane.lane_id: tuple(wp for wp in lane.wp_ids if str(work_packages.get(wp, {}).get("lane", "")) in _APPROVED_MEMBERSHIP_LANES)
        for lane in lanes_manifest.lanes
    }


def _refuse_other_mission_status_changes(
    main_repo_root: Path,
    mission_dir: Path,
    mission_slug: str,
    lanes_manifest: LanesManifest,
    *,
    lane_tips: dict[str, str],
    mission_tip: str | None,
) -> None:
    """#7930: refuse, before the first lane is consolidated, a landing that changes another Mission's status files.

    This path lands with no reconciliation gate behind it (and no rollback), so it cannot rely
    on the ``OTHER_MISSION_STATUS_CHANGED`` gate verdict of ``spec-kitty consolidate``. The
    Mission branch and every validated lane tip are judged by their own changes since they
    forked from the target (operator ruling 2026-11-29: containment by refusal). A ref that
    cannot be read refuses as well. *mission_tip* is the call's one Mission-branch read (``start_tip``, #7940),
    so the tip judged here is the tip the cleanup's foreign-commit window starts from.
    """
    from specify_cli.consolidation.git_probes import GitProbeError, resolve_commit
    from specify_cli.consolidation.reconciliation import _planning_prefix
    from specify_cli.consolidation.reconciliation_other_mission import other_mission_status_changes_by_carrier
    from specify_cli.consolidation.reconciliation_rendering import other_mission_status_recovery
    from specify_cli.status import StoreError

    try:
        lane_wp_ids = _approved_wp_ids_by_lane(mission_dir, lanes_manifest)
        target_tip = resolve_commit(main_repo_root, lanes_manifest.target_branch)
        changes = other_mission_status_changes_by_carrier(
            main_repo_root,
            mission_slug,
            _planning_prefix(main_repo_root, mission_dir),
            target_tip,
            mission_tip=mission_tip,
            lane_tips=lane_tips,
            lane_wp_ids=lane_wp_ids,
            target=lanes_manifest.target_branch,
            mission_branch=lanes_manifest.mission_branch,
        )
    except (GitProbeError, StoreError, OSError) as exc:
        raise RuntimeError(f"The landing could not be checked for another Mission's status files ({exc}); no lane was merged.") from exc
    if changes:
        listed = ", ".join(f"'{change.path}'" for change in changes)
        rerun = f"spec-kitty orchestrator-api consolidate-mission --mission {mission_slug}"
        recoveries = " ".join(f"For '{change.path}': {other_mission_status_recovery(change, rerun, clear_record=False)}." for change in changes)
        raise CodedPreflightRefused(
            f"{OTHER_MISSION_STATUS_CHANGED}: this landing changes another Mission's status record ({listed}); "
            f"a landing writes only its own Mission's status, and no lane was merged. {recoveries}",
            error_code=OTHER_MISSION_STATUS_CHANGED,
        )


def _refuse_unauthorized_other_mission_changes(
    main_repo_root: Path,
    mission_dir: Path,
    mission_slug: str,
    lanes_manifest: LanesManifest,
    *,
    lane_tips: dict[str, str],
    mission_tip: str | None,
) -> None:
    """R-7: refuse, before the first lane is consolidated, a change to another Mission's files outside the authorised scope.

    The same check ``spec-kitty consolidate`` runs at claim time
    (:func:`~specify_cli.consolidation.cross_mission_scope.landing_refusal`, operator decision
    2026-12-10), over the refs this path lands: the Mission branch (*mission_tip*, the call's one
    read) and each validated lane tip. With no claim there are no inherited-history exemptions,
    as for :func:`_refuse_other_mission_status_changes`: a stacked Mission lands with
    ``spec-kitty consolidate``. A status surface or ref that cannot be read refuses as well.
    """
    from specify_cli.consolidation.cross_mission_scope import OTHER_MISSION_CHANGE_UNAUTHORIZED, landing_refusal
    from specify_cli.consolidation.done_bookkeeping import acceptably_canceled_wp_ids
    from specify_cli.consolidation.git_probes import GitProbeError, resolve_commit
    from specify_cli.consolidation.reconciliation import _planning_prefix
    from specify_cli.status import StoreError, materialize_snapshot

    try:
        target_tip = resolve_commit(main_repo_root, lanes_manifest.target_branch)
        work_packages = materialize_snapshot(mission_dir).work_packages or {}
        refusal = landing_refusal(
            main_repo_root,
            mission_dir,
            lanes_manifest,
            work_packages,
            acceptably_canceled_wp_ids(main_repo_root, mission_slug),
            planning_prefix=_planning_prefix(main_repo_root, mission_dir),
            target_tip=target_tip,
            mission_tip=mission_tip,
            lane_tips=lane_tips,
            rerun=f"spec-kitty orchestrator-api consolidate-mission --mission {mission_slug}",
        )
    except (GitProbeError, StoreError, OSError) as exc:
        raise RuntimeError(f"The landing could not be checked for changes to another Mission's files ({exc}); no lane was merged.") from exc
    if refusal is not None:
        raise CodedPreflightRefused(refusal, error_code=OTHER_MISSION_CHANGE_UNAUTHORIZED)


def _no_implementation_attestation_note(refusal: str, command: str) -> str:
    """*refusal*, plus a note that this *command* cannot record the no-implementation attestation it names (#6715)."""
    from specify_cli.consolidation.wp_evidence import ATTEST_NO_IMPLEMENTATION_FLAG

    if ATTEST_NO_IMPLEMENTATION_FLAG not in refusal:
        return refusal
    return (
        f"{refusal}\n{command} has no attestation flag: attestation is done with `spec-kitty accept` or `spec-kitty consolidate` (CLI only), not with this command."
    )


def _evidence_report(main_repo_root: Path, mission_dir: Path, mission_slug: str, lanes_manifest: LanesManifest) -> EvidenceReport:
    """The #5939 / #6715 evidence + independence verdict for this Mission, every topology.

    The excluded (acceptably canceled) work packages are the ones the executor resolves. A status
    surface that cannot be read raises :class:`RuntimeError`, so the caller refuses.
    """
    from specify_cli.consolidation.done_bookkeeping import acceptably_canceled_wp_ids
    from specify_cli.consolidation.wp_evidence import mission_evidence_report
    from specify_cli.status import StoreError

    try:
        return mission_evidence_report(
            main_repo_root,
            mission_dir,
            lanes_manifest,
            excluded_canceled_wp_ids=acceptably_canceled_wp_ids(main_repo_root, mission_slug),
        )
    except (StoreError, OSError) as exc:
        raise RuntimeError(f"The Mission could not be checked for implementation evidence ({exc}); no work was merged.") from exc


def _refuse_hollow_or_self_reviewed_content(main_repo_root: Path, mission_dir: Path, mission_slug: str, lanes_manifest: LanesManifest) -> None:
    """#5939 / #6715: refuse, before any lane is merged, an approved WP with no implementation or no independent review.

    The ``consolidate`` CLI runs this axis inside ``build_approved_wp_set``; this command merges
    lanes with no claim builder behind it (and short-circuits single_branch and planning-only
    Missions to ``_execute_planning_only_merge``), so the shared predicate
    (:func:`~specify_cli.consolidation.wp_evidence.mission_evidence_report`) runs here on every
    topology, before the first merge.
    """
    report = _evidence_report(main_repo_root, mission_dir, mission_slug, lanes_manifest)
    if report.refusal is not None:
        codes = report.codes
        raise ApprovedBoundRefused(
            _no_implementation_attestation_note(report.refusal, "consolidate-mission"),
            error_code=codes[0] if codes else None,
            error_codes=codes,
        )


@consolidation_run
def _execute_lane_merge(
    main_repo_root: Path,
    mission_dir: Path,
    mission_slug: str,
    target_branch: str,
    *,
    strategy: str,
    push: bool,
    delete_branch: bool | None,
    remove_worktree: bool | None,
) -> LaneCleanupReport:
    """Execute the lane-based merge flow without emitting console prose; return the lane outcomes."""
    from specify_cli.cli.commands.consolidate import _mark_wp_merged_done
    from specify_cli.core.git_ops import has_remote, run_command
    from specify_cli.lanes.compute import is_planning_artifact_only, lane_fully_canceled
    from specify_cli.lanes.consolidation import consolidate_lane_into_mission, integrate_mission_into_target
    from specify_cli.git.ref_advance import reporting_advance_intents
    from specify_cli.lanes.persistence import require_lanes_json
    from specify_cli.consolidation.config import MergeStrategy
    from specify_cli.consolidation.done_bookkeeping import acceptably_canceled_wp_ids
    from specify_cli.consolidation.entry_preflight import pre_mutation_safety_preflight
    from specify_cli.policy.config import load_policy_config
    from specify_cli.policy.merge_gates import evaluate_merge_gates
    from mission_runtime import MissionArtifactKind, placement_seam

    # lanes.json is PRIMARY-partition — read from the primary surface, not the
    # coord worktree mission_dir (#2118).
    lanes_manifest = require_lanes_json(_planning_read_dir(main_repo_root, mission_slug))
    lanes_manifest.target_branch = target_branch
    merge_strategy = MergeStrategy(strategy)
    # #7940: the mission branch as found before the first check judges it -- the one read every check and
    # the cleanup's foreign-commit window share, so a commit made while the checks run is foreign too.
    start_tip = _branch_tip_sha(main_repo_root, lanes_manifest.mission_branch)
    _refuse_persisted_retarget(main_repo_root, mission_slug)
    _refuse_skip_worktree_landing(main_repo_root, mission_slug, lanes_manifest)
    _refuse_protected_status_target(main_repo_root, mission_slug, lanes_manifest)
    _refuse_protected_target_override(main_repo_root, mission_slug, lanes_manifest)
    # #5939 / #6715: fail-closed evidence + independence backstop on every topology, before the
    # planning-only short-circuit below (a protected single_branch manifest reads
    # planning-artifact-only but lands real code, and a planning lane is judged too).
    _refuse_hollow_or_self_reviewed_content(main_repo_root, mission_dir, mission_slug, lanes_manifest)

    if is_planning_artifact_only(lanes_manifest):
        # S8 (#7283, FR-076): a single_branch Mission that lands a minted Mission branch is bounded by its
        # approval windows; the same claim check refuses here with the reused codes, before the closeout runs.
        _refuse_post_approval_lane_content(main_repo_root, mission_dir, mission_slug, lanes_manifest)
        # #7930: the planning-only path lands the Mission branch with no gate either; it has no code lane.
        _refuse_other_mission_status_changes(main_repo_root, mission_dir, mission_slug, lanes_manifest, lane_tips={}, mission_tip=start_tip)
        # R-7: another Mission's other files change only inside the authorised scope.
        _refuse_unauthorized_other_mission_changes(main_repo_root, mission_dir, mission_slug, lanes_manifest, lane_tips={}, mission_tip=start_tip)
        _execute_planning_only_merge(
            main_repo_root,
            mission_slug,
            target_branch,
            strategy=merge_strategy,
            push=push,
            delete_branch=delete_branch,
            remove_worktree=remove_worktree,
        )
        return LaneCleanupReport(results=())  # a planning-only Mission has no code lane to clean up

    # #3131 C-007/T010: resolve once, before any gate/merge work, so the
    # cleanup gates below never delete unconditionally.
    retention, mission_branch_deletable = _resolve_lane_merge_retention(
        main_repo_root,
        mission_slug,
        delete_branch=delete_branch,
        remove_worktree=remove_worktree,
    )

    policy = load_policy_config(main_repo_root)
    # #5814: exclude fully-canceled-with-provenance lanes at parity with host
    # `consolidate` (phase_advance.py: `if lane_fully_canceled(...): continue`).
    # A fully-canceled lane's committed content must never ride onto the target,
    # and its work packages are neither gate-evaluated nor marked merged/done.
    # Reuses the canonical predicate (`lanes.compute.lane_fully_canceled`) and the
    # canonical excluded set (`acceptably_canceled_wp_ids`) the host loop and the
    # approved-bound refusal already use -- no second authority.
    excluded_canceled_wp_ids = frozenset(acceptably_canceled_wp_ids(main_repo_root, mission_slug))
    all_wp_ids = [wp for lane in lanes_manifest.lanes for wp in lane.wp_ids if wp not in excluded_canceled_wp_ids]
    gate_eval = evaluate_merge_gates(
        mission_dir,
        mission_slug,
        all_wp_ids,
        policy.merge_gates,
        main_repo_root,
    )
    if not gate_eval.overall_pass:
        blocking = [gate.details for gate in gate_eval.gates if gate.blocking]
        raise RuntimeError("; ".join(blocking) or "Merge gates failed.")

    _refuse_post_approval_lane_content(main_repo_root, mission_dir, mission_slug, lanes_manifest)
    # S5: the lane tips the checks above validated; cleanup judges each lane branch against them.
    lane_tips = _lane_tips(main_repo_root, lanes_manifest)
    # #7930: no gate stands behind this path, so another Mission's status files refuse here.
    _refuse_other_mission_status_changes(
        main_repo_root,
        mission_dir,
        mission_slug,
        lanes_manifest,
        lane_tips=_consolidated_lane_tips(lanes_manifest, lane_tips, excluded_canceled_wp_ids),
        mission_tip=start_tip,
    )
    # R-7: the same refs, judged for another Mission's other files against the authorised scope.
    _refuse_unauthorized_other_mission_changes(
        main_repo_root,
        mission_dir,
        mission_slug,
        lanes_manifest,
        lane_tips=_consolidated_lane_tips(lanes_manifest, lane_tips, excluded_canceled_wp_ids),
        mission_tip=start_tip,
    )

    # #4796: hoist the shared refuse-before-destroy preflight to PRE-mutation, at
    # parity with the CLI path (``executor.py`` runs
    # ``_pre_mutation_safety_preflight_with_recovery`` before any ref moves). The
    # orchestrator code-lane path previously ran its FIRST lane-worktree dirty check
    # only at post-merge cleanup (``_apply_lane_merge_cleanup`` ->
    # ``guarded_worktree_remove``), so a completed+pushed merge was reported
    # ``PREFLIGHT_FAILED`` — truthful reason, false timing. Running the same shared
    # check HERE, before the lane/mission/target mutations below, makes that envelope
    # fire truthfully pre-mutation (the ``DestructiveOpRefused`` is caught in
    # ``consolidate_mission`` and enveloped ``PREFLIGHT_FAILED`` unchanged). Gate the
    # lane-worktree leg on the SAME resolved ``remove_worktree`` the cleanup's own
    # removal loop uses (``retention.remove_worktree``), so a retaining merge is never
    # refused for a worktree it would keep. ``teardown_coordination=False``:
    # ``_apply_lane_merge_cleanup`` deletes only the mission branch and never tears
    # down the coordination triple (a documented orchestrator-api limitation — see
    # ``_resolve_lane_merge_retention``), so guarding the coord worktree (leg 3) here
    # would refuse on dirt this path never disturbs (NFR-002). There is no resume
    # state on this path, so the resume leg is inert. No snapshot/rollback machinery
    # is built here, so a refusal is byte-identical to pre-invocation (NFR-001).
    primary_meta_dir = placement_seam(main_repo_root, mission_slug).read_dir(MissionArtifactKind.PRIMARY_METADATA)
    pre_mutation_safety_preflight(
        main_repo_root,
        mission_slug,
        target_branch,
        lanes_manifest,
        primary_meta_dir,
        remove_worktree=retention.remove_worktree,
        teardown_coordination=False,
    )

    # #7940: every branch advance this call makes from here (lane consolidations, the integration, the done
    # marking: each reports to the sink). The cleanup refuses to delete the branch over a commit since
    # ``start_tip`` none of them made.
    own_advances: list[tuple[str, str, str]] = []
    with reporting_advance_intents(lambda branch, old, new: own_advances.append((branch, old, new))):
        for lane in lanes_manifest.lanes:
            if lane_fully_canceled(lane, excluded_canceled_wp_ids):
                continue  # #5814: never integrate a fully-canceled lane's content (host parity)
            before = _lane_and_mission_tips(main_repo_root, lanes_manifest, lane.lane_id)
            lane_result = consolidate_lane_into_mission(main_repo_root, mission_slug, lane.lane_id, lanes_manifest)
            if not lane_result.success:
                raise RuntimeError("; ".join(lane_result.errors) or f"Lane {lane.lane_id} merge failed.")
            _follow_own_auto_rebase(main_repo_root, lane_tips, before)

        mission_result = integrate_mission_into_target(
            main_repo_root,
            mission_slug,
            lanes_manifest,
            strategy=merge_strategy,
        )
        if not mission_result.success:
            raise RuntimeError("; ".join(mission_result.errors) or "Mission merge failed.")

        for lane in lanes_manifest.lanes:
            if lane_fully_canceled(lane, excluded_canceled_wp_ids):
                continue  # #5814: a skipped fully-canceled lane's WPs stay canceled, never marked done
            for wp_id in lane.wp_ids:
                _mark_wp_merged_done(main_repo_root, mission_slug, wp_id, lanes_manifest.target_branch)

    if push and has_remote(main_repo_root):
        run_command(["git", "push", "origin", lanes_manifest.target_branch], cwd=main_repo_root)

    # #3131 T010: gated on the RESOLVED decision, not the raw (possibly unset)
    # caller args — a retaining mission's branches/worktree survive.
    return _apply_lane_merge_cleanup(
        main_repo_root,
        lanes_manifest,
        retention=retention,
        mission_branch_deletable=mission_branch_deletable,
        lane_tips=lane_tips,
        mission_window=MissionBranchWindow(start_tip=start_tip, own_advances=tuple(own_advances), landed_source=mission_result.source_sha),
    )


# ── Command 8: accept-mission ──────────────────────────────────────────────


def _readiness_failure_payload(mission_dir: Path, summary: AcceptanceSummary) -> dict[str, object]:
    """FR-007/C-001 error-data shape for a failed host readiness verdict.

    ``summary.outstanding()`` already returns ``dict[str, list[str]]`` (JSON-safe
    as-is); ``skipped_checks``/``blocked_checks`` are lists of
    ``AcceptanceCheckDiagnostic`` and are serialised through its own
    ``to_dict()`` (``{check, detail}``) rather than a second, driftable
    ad-hoc shape.
    """
    return {
        **_common._mission_identity_payload(mission_dir),
        "outstanding": summary.outstanding(),
        "activity_issues": list(summary.activity_issues),
        "skipped_checks": [item.to_dict() for item in summary.skipped_checks],
        "blocked_checks": [item.to_dict() for item in summary.blocked_checks],
    }


def _stamp_mission_acceptance_or_fail(cmd: str, mission_dir: Path, summary: AcceptanceSummary, actor: str) -> str:
    """Record acceptance inside the WP01/WP02 locked pre-stamp verdict guard.

    Calls the SAME ``_stamp_acceptance_record`` seam the host ``accept`` CLI
    uses (never ``feature_status_lock``/``locked_acceptance_verdict_guard``
    directly here -- one lock-composition call site) -- it re-reads the
    acceptance matrix fresh under the per-mission status lock immediately
    before writing, and applies the identical planning-artifact-only bypass
    rule (any OTHER missing matrix dir fails closed). Both a guard refusal
    (a verdict committed after the readiness check above but before this
    stamp -- SC-005) and a lock-acquisition timeout surface as
    ``specify_cli.acceptance.AcceptanceError`` and map to ``MISSION_NOT_READY``
    here -- never a raw traceback.
    """
    from specify_cli.acceptance import AcceptanceError, _stamp_acceptance_record
    from specify_cli.mission_metadata import load_meta_strict

    from specify_cli.acceptance.matrix import AcceptanceMatrixParseError

    try:
        _stamp_acceptance_record(summary, actor, "orchestrator", None)
    except (AcceptanceError, AcceptanceMatrixParseError) as exc:
        # A matrix left malformed between the readiness check and the guard's
        # locked re-read refuses like any other not-ready verdict.
        _fail(cmd, "MISSION_NOT_READY", str(exc), _common._mission_identity_payload(mission_dir))
    # Read back from ``summary.feature_dir`` -- the PRIMARY anchor
    # ``_stamp_acceptance_record``/``record_acceptance`` actually wrote
    # ``meta.json`` into (``acceptance/__init__.py``'s
    # ``_primary_anchor_feature_dir``) -- never ``mission_dir``, which for a
    # coord-topology mission is the coordination worktree's STATUS dir and
    # carries no ``meta.json`` at all (review cycle 1, Issue 1): reading from
    # the wrong directory let the write succeed and then raised a raw
    # ``FileNotFoundError`` instead of returning the JSON envelope.
    meta = load_meta_strict(summary.feature_dir)
    return str(meta["accepted_at"])


def _refuse_unevidenced_acceptance(cmd: str, main_repo_root: Path, mission_dir: Path, mission_slug: str) -> None:
    """#6715: ``MISSION_NOT_READY`` when an approved WP has no implementation evidence or no independent review.

    The same predicate ``accept`` and ``consolidate`` run, on every topology; the codes ride in
    ``data.evidence_error_codes``. A missing or unreadable ``lanes.json`` or status surface
    refuses too (the evidence window cannot be computed).
    """
    from specify_cli.consolidation.wp_evidence import EVIDENCE_WINDOW_UNCOMPUTABLE
    from specify_cli.lanes.persistence import CorruptLanesError, read_lanes_json

    identity = _common._mission_identity_payload(mission_dir)
    try:
        lanes_manifest = read_lanes_json(_planning_read_dir(main_repo_root, mission_slug))
    except CorruptLanesError as exc:
        lanes_manifest, unreadable, corrupt = None, str(exc), True
    else:
        unreadable, corrupt = "lanes.json could not be read", False
    if lanes_manifest is None:
        if not corrupt:
            # No manifest at all: the acceptance-readiness verdict before this gate owns that case and
            # refuses with its own ``lanes_manifest`` blocked check, so this gate stays quiet.
            return
        message = f"{EVIDENCE_WINDOW_UNCOMPUTABLE}: the implementation-evidence window cannot be computed ({unreadable})."
        _fail(cmd, "MISSION_NOT_READY", message, {**identity, "evidence_error_codes": [EVIDENCE_WINDOW_UNCOMPUTABLE]})
        return
    try:
        report = _evidence_report(main_repo_root, mission_dir, mission_slug, lanes_manifest)
    except RuntimeError as exc:
        _fail(cmd, "MISSION_NOT_READY", str(exc), identity)
        return
    if report.refusal is not None:
        message = _no_implementation_attestation_note(report.refusal, cmd)
        _fail(cmd, "MISSION_NOT_READY", message, {**identity, "evidence_error_codes": report.codes})


def accept_mission(
    mission: str = typer.Option(..., "--mission", help=_HELP_MISSION_SLUG),
    actor: str = typer.Option(..., "--actor", help=_HELP_ACTOR),
    origin_check: str | None = typer.Option(None, "--origin-check", click_type=_ORIGIN_CHECK_CHOICE, help=_HELP_ORIGIN_CHECK),
) -> None:
    """Accept a Mission once every WP is approved, done, or canceled with operator provenance."""
    cmd = "accept-mission"

    main_repo_root = _common._get_main_repo_root()
    mission_dir = _common._resolve_mission_dir_or_fail(cmd, main_repo_root, mission)
    origin = _origin_gate(mission_dir, main_repo_root, mission, origin_check)
    if origin.refusal_data is not None:
        _fail(cmd, "MISSION_NOT_READY", str(origin.refusal_message), origin.refusal_data)

    from specify_cli.status import materialize
    from specify_cli.core.dependency_graph import build_dependency_graph

    # STATUS read off the coord-aware dir; dependency graph (WP frontmatter,
    # PRIMARY-partition) off the primary surface (#2118).
    snapshot = materialize(mission_dir)
    dep_graph = build_dependency_graph(_planning_read_dir(main_repo_root, mission))

    # Every WP (from dep_graph) must be at an acceptable ending: approved, done, or canceled with
    # operator provenance (#5818). The provenance-aware aggregate is the one authority host
    # ``accept`` and ``consolidate`` use; a WP with no events fails closed as incomplete.
    from specify_cli.status_lanes import mission_terminal_acceptability

    all_wp_ids = set(dep_graph.keys()) | set(snapshot.work_packages.keys())
    _ready, incomplete = mission_terminal_acceptability(snapshot.work_packages, expected_wp_ids=all_wp_ids)
    if incomplete:
        _fail(
            cmd,
            "MISSION_NOT_READY",
            f"Mission has {len(incomplete)} incomplete WP(s)",
            {
                **_common._mission_identity_payload(mission_dir),
                "incomplete_wps": sorted(incomplete),
            },
        )
        return

    from specify_cli.acceptance import ACCEPTANCE_CHECKS_FAILED_MESSAGE, AcceptanceError, collect_feature_summary
    from specify_cli.acceptance.matrix import AcceptanceMatrixParseError
    from specify_cli.config.path_conventions import PathConventionsConfigError
    from specify_cli.upgrade.pre30_guard import Pre30LayoutError

    try:
        # FR-007 / C-001: pin ``strict_metadata=True`` explicitly -- the same
        # single readiness authority the host ``accept`` CLI uses -- rather
        # than resting on the parameter's current default.
        summary = collect_feature_summary(main_repo_root, mission, strict_metadata=True)
    except Pre30LayoutError as exc:
        # #1057 / squad Blocker 1: pre-3.0 lane-directory missions hard-reject
        # rather than producing a vacuous all-done summary. A mission whose layout
        # the runtime no longer reads is not acceptable until migrated, so it maps
        # to MISSION_NOT_READY; the full `spec-kitty upgrade` instruction rides in
        # the message field (keeping the orchestrator JSON envelope contract).
        _fail(cmd, "MISSION_NOT_READY", str(exc), _common._mission_identity_payload(mission_dir))
        return
    except PathConventionsConfigError as exc:
        _fail(
            cmd,
            "MISSION_NOT_READY",
            str(exc),
            {
                "message": str(exc),
                **_common._mission_identity_payload(mission_dir),
            },
        )
        return
    except (AcceptanceError, AcceptanceMatrixParseError) as exc:
        # A malformed acceptance matrix or an undecodable artifact (the host
        # ``accept`` CLI reports both) refuses inside the JSON envelope rather
        # than escaping as a traceback.
        _fail(cmd, "MISSION_NOT_READY", str(exc), _common._mission_identity_payload(mission_dir))
        return

    if not summary.ok:
        # FR-007/FR-009/FR-010/C-001/C-002 (#4934): the host readiness verdict
        # (the SAME ``AcceptanceSummary.ok`` the CLI ``accept`` command gates
        # on) is now APPLIED here instead of being computed and discarded --
        # the pre-fix defect this WP closes. No second readiness computation
        # (C-001); the existing ``MISSION_NOT_READY`` error code is reused
        # (C-002) rather than minting a new one.
        _fail(cmd, "MISSION_NOT_READY", ACCEPTANCE_CHECKS_FAILED_MESSAGE, _readiness_failure_payload(mission_dir, summary))
        return
    # #6715: owned-file evidence and review independence, after the readiness verdict so a
    # Mission that is not ready still reports what is outstanding (#4934).
    _refuse_unevidenced_acceptance(cmd, main_repo_root, mission_dir, mission)

    accepted_at = _stamp_mission_acceptance_or_fail(cmd, mission_dir, summary, actor)
    approved_wps = list(summary.lanes.get("approved", []))
    done_wps = list(summary.lanes.get("done", []))

    data = {
        **_common._mission_identity_payload(mission_dir),
        "accepted": True,
        "mode": "auto",
        "accepted_at": accepted_at,
        "accepted_wps": [*approved_wps, *done_wps],
        "approved_wps": approved_wps,
        "done_wps": done_wps,
        "merge_pending_wps": approved_wps,
        # 1.35.0 (#5818): WPs canceled with operator provenance, accepted as descoped.
        "canceled_wps": sorted(entry["wp_id"] for entry in summary.canceled_wps),
    }
    if origin.warnings:
        data["origin_warnings"] = origin.warnings
    validate_outbound_payload(data, "orchestrator_api")
    envelope = make_envelope(
        command=cmd,
        success=True,
        data=data,
    )
    _emit(envelope)


# ── Command 9: consolidate-mission ──────────────────────────────────────────
# #3080 (post-plan A4): renamed from ``merge-mission`` for canonical-word
# consistency with the host CLI's ``spec-kitty consolidate``. The lane-
# consolidation semantics are unchanged; only the command/function names and
# the envelope's ``command`` field moved.


def consolidate_mission(
    mission: str = typer.Option(..., "--mission", help=_HELP_MISSION_SLUG),
    target: str = typer.Option(None, "--target", help="Target branch to merge into (auto-detected from meta.json)"),
    strategy: str = typer.Option("merge", "--strategy", help="Merge strategy: merge, squash, or rebase"),
    push: bool = typer.Option(False, "--push", help="Push target branch after merge"),
    origin_check: str | None = typer.Option(None, "--origin-check", click_type=_ORIGIN_CHECK_CHOICE, help=_HELP_ORIGIN_CHECK),
) -> None:
    """Consolidate a lane-based mission into target."""
    cmd = "consolidate-mission"

    # B6' (DL10): experimental and outside the supported envelope. Refuse before
    # any repository read, every flag and strategy included, unless opted in.
    gated = experimental.refusal(cmd, mission)
    if gated is not None:
        _fail(cmd, "UNSUPPORTED_CAPABILITY", *gated)

    _SUPPORTED_STRATEGIES = frozenset(["merge", "squash", "rebase"])
    if strategy not in _SUPPORTED_STRATEGIES:
        _fail(
            cmd,
            "UNSUPPORTED_STRATEGY",
            f"Strategy '{strategy}' is not supported. Supported strategies: {sorted(_SUPPORTED_STRATEGIES)}",
            {"strategy": strategy, "supported": sorted(_SUPPORTED_STRATEGIES)},
        )
        return

    main_repo_root = _common._get_main_repo_root()
    mission_dir = _common._resolve_mission_dir_or_fail(cmd, main_repo_root, mission)

    preflight = _build_merge_preflight(main_repo_root, mission, target)
    if preflight.errors:
        _fail(
            cmd,
            "PREFLIGHT_FAILED",
            "Merge failed",
            {
                **_common._mission_identity_payload(mission_dir),
                "target_branch": preflight.target_branch,
                "errors": preflight.errors,
            },
        )
        return

    try:
        # #8241: local (meta.json only), so it runs before the origin gate contacts the remote.
        _refuse_unaccepted_mission(main_repo_root, mission, preflight.target_branch)
    except CodedPreflightRefused as exc:
        _fail(
            cmd,
            "PREFLIGHT_FAILED",
            "Merge failed",
            {
                **_common._mission_identity_payload(mission_dir),
                "target_branch": preflight.target_branch,
                "errors": [str(exc)],
                "preflight_error_code": exc.error_code,
                "preflight_error_codes": list(exc.error_codes),
            },
        )
    origin = _origin_gate(
        mission_dir,
        main_repo_root,
        mission,
        origin_check,
        with_lanes=True,
        target_branch=preflight.target_branch,
    )
    if origin.refusal_data is not None:
        _fail(cmd, "PREFLIGHT_FAILED", str(origin.refusal_message), origin.refusal_data)
    try:
        # #3131 C-007/T010: unset (None) so the mission's meta.json retention
        # policy governs — this CLI has no --delete-branch/--remove-worktree
        # flags of its own, so hardcoding True/True here silently bypassed a
        # retaining mission's policy every time (the exact NFR-003 gap).
        lane_cleanup_report = _execute_lane_merge(
            main_repo_root,
            mission_dir,
            mission,
            preflight.target_branch,
            strategy=strategy,
            push=push,
            delete_branch=None,
            remove_worktree=None,
        )
    except DestructiveOpRefused as exc:
        # #4753 finding B: DestructiveOpRefused is NOT a RuntimeError
        # (C-002) -- the except clause below never sees it, so this must be
        # caught first or it escapes as a raw traceback.
        _fail_from_destructive_op_refused(cmd, mission_dir, preflight.target_branch, exc)
    except RuntimeError as exc:
        failure: dict[str, object] = {
            **_common._mission_identity_payload(mission_dir),
            "target_branch": preflight.target_branch,
            "errors": [str(exc)],
        }
        if isinstance(exc, MergeTeardownRefused):
            # #5613: the stable code, beside the unchanged envelope code and message.
            failure["teardown_error_code"] = exc.error_code
        if isinstance(exc, CodedPreflightRefused) and exc.error_code is not None:
            # #5668 / #5783: the preflight refusal's code, machine-readable and additive.
            failure["preflight_error_code"] = exc.error_code
            failure["preflight_error_codes"] = list(exc.error_codes)
        _fail(cmd, "PREFLIGHT_FAILED", "Merge failed", failure)
        return

    data = {
        **_common._mission_identity_payload(mission_dir),
        "merged": True,
        "target_branch": preflight.target_branch,
        "strategy": strategy,
        "worktree_removed": False,
        # contract 1.25.0 (S5, FR-039a): one object per code lane, removed / kept / retained_by_policy.
        "lane_cleanup": lane_cleanup_report.to_json(main_repo_root),
    }
    if origin.warnings:
        data["origin_warnings"] = origin.warnings
    validate_outbound_payload(data, "orchestrator_api")
    envelope = make_envelope(
        command=cmd,
        success=True,
        data=data,
    )
    _emit(envelope)
