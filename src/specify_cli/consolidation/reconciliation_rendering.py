"""Refusal and clause text shared by the reconciliation checks (Mission consolidation-window-provenance-01M6Y84D, WP11).

The recovery tail, the compound-refusal separators, the two content error codes and the helpers that
render a divergence entry or join refusals. Moved verbatim out of ``reconciliation.py``; that module
re-exports every name, so no caller changes (C-005).
"""

from __future__ import annotations

from collections.abc import Sequence

from specify_cli.consolidation.canceled_attestation import ATTEST_FLAG, ATTEST_REASON_FLAG
from specify_cli.consolidation.reconciliation_claim_types import _GAP_ABSENT, CanceledDependencyContent, MissingApprovedContent
from specify_cli.consolidation.reconciliation_other_mission import OtherMissionStatusChange
from specify_cli.core.commit_recipe import safe_commit_recipe
from specify_cli.consolidation.wp_attribution import CanceledPathState


# Mixed-lane canceled-content recovery tail (contract C4 / NFR-003, #5046):
# shared by the FAIL rendering (:func:`_describe_canceled_content`) and both
# REFUSE reasons the axis can raise (hoisted per Sonar S1192 — used 4+ times).
_RECOVERY_TAIL = "then re-run spec-kitty consolidate"


#: The compound claim refusal (#5720): the first refusal, then the approved-bound refusals the
#: operator would otherwise meet one run later. The first refusal is never reworded.
_ALSO_HAS = "This Mission also has:"


_BOTH_NEEDED = (
    "Both parts need their own fix, in either order: the recovery in the first part does not approve the new content, "
    "and approving the work package again does not clear the first part. Re-run spec-kitty consolidate after both."
)


#: Error code of the #5571 verdict: an approved lane's final authored content is
#: absent from (or not applied to) the target and no later approved lane
#: superseded the path -- e.g. the operator committed the staged deletions an
#: interrupted run left behind. A content verdict: it FAILs and rolls back.
APPROVED_CONTENT_MISSING = "APPROVED_CONTENT_MISSING"


#: Error code of the #5569 verdict (#5613): a fully-canceled dependency lane's
#: content reached an approved lane through the allocator's fast-forwarded
#: dependency step and is on the target. Rendered alongside the strategy axis's
#: own clause. A content verdict: it FAILs and no attestation lifts it, for a
#: stamped and for a legacy (unstamped) canceled WP alike.
CANCELED_REACHABLE_VIA_DEPENDENCY = "CANCELED_REACHABLE_VIA_DEPENDENCY"


#: Error code of the #7930 verdict: the landing changed another Mission's status file
#: (``status.json`` / ``status.events.jsonl``). A landing writes only its own Mission's
#: status; another Mission's status bytes are that Mission's archive (#7887). A content
#: verdict: it FAILs and rolls back, and no attestation lifts it.
OTHER_MISSION_STATUS_CHANGED = "OTHER_MISSION_STATUS_CHANGED"


#: The commit message the #7887 G4 recoveries print (no ``;``: the clause contract splits on it).
_UNDO_MESSAGE = "Undo the change to another Mission's status file"


def _undo_commands(change: OtherMissionStatusChange, branch: str | None) -> str:
    """The commands that put *change*'s path back to the target's state in the current checkout, as printed text.

    A path the target held is restored from it, one it lacked is removed (``git checkout`` cannot
    restore a path its source does not have). The commit is a ``spec-kitty safe-commit`` recipe, which
    asserts the checkout is on *branch* before it stages (``None``: the checkout's own branch).
    """
    target = change.target or "<target>"
    undo = f"git checkout {target} -- {change.path}" if change.target_has_path else f"git rm -q -- {change.path}"
    return f"`{undo}` then `{safe_commit_recipe([change.path], _UNDO_MESSAGE, branch)}`"


def _mission_branch(change: OtherMissionStatusChange) -> str | None:
    """The Mission branch for the commit recipe's ``--to-branch``: as read by the caller, else named from the slug."""
    from specify_cli.lanes.branch_naming import mission_branch_name

    if change.mission_branch:
        return change.mission_branch
    return mission_branch_name(change.mission_slug) if change.mission_slug else None


def _lane_branch(change: OtherMissionStatusChange, lane_id: str) -> str | None:
    """The lane's branch, for the commit recipe's ``--to-branch``; ``None`` when the Mission or target is unknown."""
    from specify_cli.lanes.branch_naming import lane_branch_name

    if not change.mission_slug or not change.target:
        return None
    return lane_branch_name(change.mission_slug, lane_id, target_branch=change.target)


def _clear_record(change: OtherMissionStatusChange) -> str:
    """The abort that clears a rolled-back attempt's record before the re-run (the gate already restored every branch)."""
    return f"spec-kitty consolidate --abort --mission {change.mission_slug or '<mission>'}"


def other_mission_status_recovery(change: OtherMissionStatusChange, rerun: str, *, clear_record: bool = True) -> str:
    """The recovery for one ``OTHER_MISSION_STATUS_CHANGED`` finding, as numbered steps that run as printed (#7887 G4).

    * A change an approved lane carries comes back with that lane on every re-run, so it is undone
      on the lane and the work package is reviewed again: a lane commit made after its approval is
      refused (``LANE_MOVED_AFTER_APPROVAL``) until a new approval reaches it.
    * Otherwise the change sits on the Mission branch, and is undone there.

    *rerun* is the command that re-runs the landing. With *clear_record* (the ``consolidate`` gate, which rolled
    back and kept its record) the recovery aborts that record first: resumed, its stale coordination anchor makes
    the re-run's teardown judge commits the recovery itself made. No ``;``: the clause contract splits on it.
    """
    mission = change.mission_slug or "<mission>"
    if not change.carriers:
        clear = f"(2) `{_clear_record(change)}` (clears this rolled-back attempt's record), (3)" if clear_record else "(2)"
        return (
            f"the Mission branch carries this change, so undo it there: (1) in the checkout that holds the Mission branch "
            f"(`git worktree list` shows it) run {_undo_commands(change, _mission_branch(change))}, {clear} `{rerun}`"
        )
    lane_id, wp_ids = change.carriers[0]
    others = "".join(f", then the same for lane {lane} ({', '.join(wps)})" for lane, wps in change.carriers[1:])
    wp = wp_ids[-1] if wp_ids else "<WP>"
    return (
        f"approved lane {lane_id} ({', '.join(wp_ids)}) carries this change, so it comes back with the lane on every re-run: "
        f"undo it on the lane and have {wp} reviewed again: (1) `spec-kitty agent tasks move-task {wp} --to in_progress --mission {mission}`, "
        f'(2) `spec-kitty agent action implement {wp} --mission {mission} --agent <agent>` (its "Workspace:" line names the lane checkout), '
        f"(3) in that checkout run {_undo_commands(change, _lane_branch(change, lane_id))}, "
        f"(4) `spec-kitty agent tasks move-task {wp} --to for_review --mission {mission} --agent <agent>` "
        f"and have an independent reviewer approve {wp} again{others}, "
        + (f"(5) `{_clear_record(change)}` (clears this rolled-back attempt's record, so the re-run starts fresh), (6) " if clear_record else "(5) ")
        + f"`{rerun}`"
    )


def _describe_other_mission_status(change: OtherMissionStatusChange) -> str:
    """Render one #7930 clause: the other Mission's status path, then its recovery (one ``;``)."""
    situation = (
        f"{OTHER_MISSION_STATUS_CHANGED}: file '{change.path}' is another Mission's status record and this landing changed it "
        "— a landing writes only its own Mission's status"
    )
    rerun = f"spec-kitty consolidate --mission {change.mission_slug}" if change.mission_slug else "spec-kitty consolidate"
    return f"{situation}; {other_mission_status_recovery(change, rerun)}"


def _describe_canceled_content(entry: CanceledPathState) -> str:
    """Render one mixed-lane canceled-content divergence clause (contract C4).

    Exactly one internal ``;`` — a situation clause naming the path (in single
    quotes) together with its wording, then a recovery clause — matching the
    binding rendering contract with the real-CLI suite
    (``tests/terminus/test_mixed_lane_canceled_content_verdicts.py`` extracts
    the verdict block, splits it on ``;``, and matches each path to its own
    clause; the recovery clause coming AFTER never shadows the situation
    clause a path-substring search finds first).
    """
    who = f"canceled {entry.wp_id}"
    recovery = f"revert {entry.wp_id}'s change to '{entry.path}' on the lane through a surviving WP's governed work, {_RECOVERY_TAIL}"
    if entry.canceled_state is None:
        situation = f"file '{entry.path}' was deleted by {who} (lane {entry.lane_id}) and that deletion is on the target — approved content would be lost"
    else:
        situation = f"file '{entry.path}'{_renamed_note(entry.renamed_from)} carries {who}'s change (lane {entry.lane_id}) on the target — canceled work would ship"
    return f"{situation}; {recovery}"


def _renamed_note(renamed_from: str | None) -> str:
    """`` (renamed from '<old>')`` for canceled content a survivor moved to a new path (#6309), else empty.

    No ``;`` (the clause contract splits situation from recovery on it).
    """
    return f" (renamed from '{renamed_from}')" if renamed_from else ""


def _describe_approved_content_missing(entry: MissingApprovedContent) -> str:
    """Render one #5571 clause: names the approved WP(s), their lane(s) and the path.

    One ``;`` between the situation and the recovery, like
    :func:`_describe_canceled_content`. The recovery names the cause an operator
    can act on: a worktree that was committed while it lagged its own HEAD. The
    axis only reports a path the target itself left alone since the lane was cut
    (:func:`_dropped_own_change`), so the loss is on the mission side and the
    recovery says so: it must never read as advice to revert a target commit.
    """
    who = ", ".join(entry.wp_ids)
    lanes = ", ".join(entry.lane_ids)
    if entry.expected is None:
        what = f"its deletion of '{entry.path}' is not applied to the target"
    elif entry.found == _GAP_ABSENT:
        what = f"file '{entry.path}' is absent from the target"
    else:
        what = f"file '{entry.path}' on the target still holds its pre-consolidation content"
    situation = f"{APPROVED_CONTENT_MISSING}: approved {who} (lane {lanes}) {what} and no later approved WP superseded it — approved work would be dropped"
    recovery = (
        f"restore {who}'s change to '{entry.path}' on the mission branch — the target branch did not change this path, so revert nothing there "
        f"(if you committed the staged changes of a lagging coordination or mission worktree, revert that commit on the mission branch, "
        f"and never commit such changes — discard them with `git reset --hard HEAD`), {_RECOVERY_TAIL}"
    )
    return f"{situation}; {recovery}"


def _describe_canceled_reachable(entry: CanceledDependencyContent) -> str:
    """Render one ``CANCELED_REACHABLE_VIA_DEPENDENCY`` clause: the canceled WP(s), both lanes and the path.

    One ``;`` between the situation and the recovery, like
    :func:`_describe_canceled_content`. No attestation is offered: the content is
    on the target, and an attestation only ever covers attribution evidence.
    """
    who = f"canceled {', '.join(entry.wp_ids)}"
    effect = "its deletion" if entry.state is None else "its change"
    situation = (
        f"{CANCELED_REACHABLE_VIA_DEPENDENCY}: file '{entry.path}'{_renamed_note(entry.renamed_from)} carries {who}'s work "
        f"(lane {entry.canceled_lane_id}), which reached "
        f"approved lane {entry.carrier_lane_id} through a dependency lane, and {effect} IS on the target — canceled work would ship"
    )
    recovery = (
        f"undo {effect} to '{entry.path}' on lane {entry.carrier_lane_id} through a surviving WP's governed work "
        f"(do not rebuild the lane, and no attestation lifts this while the content ships), {_RECOVERY_TAIL}"
    )
    return f"{situation}; {recovery}"


def _join_refusals(refusals: Sequence[str]) -> str:
    """One text for several refusals of one kind, in the order given: every refusal is named, none is reworded.

    One refusal per line: each ends in a sentence of its own, so a ``; `` join would read ``....; mixed lane ...``.
    The sibling multi-refusal texts further down join with ``; `` and stay as they are.
    """
    return "\n".join(refusals)


def _attest_tail(wp_id: str) -> str:
    """The FR-012 override step, named in every REFUSE it can lift."""
    return f're-run spec-kitty consolidate with {ATTEST_FLAG} {wp_id} {ATTEST_REASON_FLAG} "<what you checked>"'


__all__ = [
    "APPROVED_CONTENT_MISSING",
    "CANCELED_REACHABLE_VIA_DEPENDENCY",
    "OTHER_MISSION_STATUS_CHANGED",
    "_ALSO_HAS",
    "_BOTH_NEEDED",
    "_RECOVERY_TAIL",
    "_attest_tail",
    "_describe_approved_content_missing",
    "_describe_canceled_content",
    "_describe_canceled_reachable",
    "_describe_other_mission_status",
    "_join_refusals",
    "_renamed_note",
    "other_mission_status_recovery",
]
