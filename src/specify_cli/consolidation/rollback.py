"""The single consolidation rollback authority (#5318 / #5332).

One pre-mutation snapshot (short branch name -> sha) is captured ONCE, and one
compare-and-swap ref restore undoes an attempt's mutation. Operator decision
DM ``01M3PD3VP1YTQ4D17HT96JA0T2``: CAS ref restore, not ``git revert`` -- a
forward revert leaves lane tips ancestors of the mission/coordination branch,
so the next run's first-parent authored range stays empty and #5318 persists.

Guarantees (``contracts/rollback-authority.md``; record-anchored since #5686):

1. A branch that is not in ``state.pre_mutation_refs`` is never moved.
2. Every restore target and every compare-and-swap expectation comes from the
   persisted record. A run-movable branch (target, mission, coordination) is
   restored only when its live tip is this run's *effective post tip*: the
   recorded post tip, or a tip a persisted advance intent proves this run wrote
   (:func:`note_advance_intent`; the chain's base must be the tip the record
   expected). Any other tip is ``NOT_RESTORED`` -- never restored and never
   reported untouched, so ``--abort`` keeps the record. Each branch is restored
   to its record restore target (:func:`begin_attempt`).
2a. Lane branches (``state.snapshot_lane_branches``) are report-only EXCEPT the run's
   own recorded auto-rebase move (``state.lane_rebase_moves``, FR-009), which is
   restored under compare-and-swap from ``after`` to ``before`` (only from the lane's
   restore target, only while the lane is still at ``after``); the lane checkout is
   resynced, its work-tip ref reset and its durable auto-rebase record deleted. Any
   other lane move is never restored (``UNCHANGED_BY_RUN`` / ``ALREADY_AT_SNAPSHOT``);
   a lane that moved again since its recorded merge is ``LANE_MOVED_SINCE_AUTO_REBASE``
   (kept, its record kept). Lanes are never recorded in ``post_mutation_refs``.
2b. A phase records a post tip only for a run-movable branch whose tip CHANGED
   during that phase, whose tip at phase entry was the tip the record expected
   (:func:`movable_branch_tips` and :func:`expected_tips` at phase entry,
   :func:`phase_records_branch` applied by :func:`record_post_mutation_tips` at
   exit, FR-011), AND whose live tip this run's persisted intent chain proves
   (:func:`intent_chain_proves`: the chain starts at the record's expected tip
   at phase exit and names the live tip as one of this run's writes; #8030).
   A foreign commit landing on the target BETWEEN phases is therefore never
   attributed to this run, not even when the next phase commits on top of it;
   nor is a foreign commit landing INSIDE a phase, after this run's last
   advance of the branch or during a phase that never moves it: the live tip
   is not in the chain, so it is not recorded and every rollback door reports
   the branch ``NOT_RESTORED`` and keeps the record. Every branch that moved
   during the phase has its advance-intent chain cleared, whether it was
   recorded or rejected. :func:`intent_chain_proves` is the ONE proof; the
   kill-window adoption (:func:`_effective_post`) uses it too.
2c. The authority never adopts a live tip it cannot explain. :func:`begin_attempt`
   marks every run-movable branch *unsettled*; a restoring rollback outcome (or,
   for the target, a reconciliation PASS via :func:`settle_branch`) settles it.
   On an unsettled branch, a tip that is neither the restore target nor the
   effective post is *unexplained*: :func:`begin_attempt` returns it and changes
   nothing, and the caller refuses. Only a move on a SETTLED branch between
   attempts becomes the new restore target (ADR A2).
2d. An operator release (:func:`release_branch`) turns a would-be
   ``NOT_RESTORED`` branch still at the released SHA into ``KEPT_BY_OPERATOR``;
   a release never keeps a branch that would be restored or is already at its
   target.
3. A landing verified by an EARLIER reconciliation
   (``reconciliation_passed_target_sha`` == live target tip) is never rolled
   back (FR-011) -- reported on its own line. A snapshotted branch that no
   longer exists never blocks the rest (slice-10 F3): a missing lane branch is
   reported (``LANE_MISSING``, with a ``git branch <b> <sha>`` recreate hint); a
   missing target/mission/coordination branch is ``NOT_RESTORED`` with the same
   hint -- never recreated silently.
4. Every worktree with a restored branch checked out is resynced, and refuses
   (``NOT_RESTORED``) when dirty -- via ``git.ref_advance``; no raw
   ``reset --hard`` lives here.
5. Every rollback persists its settle/unsettle bookkeeping, and drops the PASS
   anchor whenever the target was RESTORED (even when another branch was not);
   per-attempt progress (and the intents, the unsettled set and the releases) is
   cleared only after a full restore; a second call is idempotent (``ALREADY_AT_SNAPSHOT`` everywhere).
   The record itself outlives the attempt: the CALLER re-baselines it after a full
   restore (:func:`rebaseline_after_full_restore`, from the single rollback door), so
   the next attempt re-derives its window base and snapshot from the live tips instead
   of inheriting this attempt's (#6770).

Residuals (documented, not closed): every in-span move of a run-movable branch
reports its intent before it writes (#5931; the #8030 in-span intent gate keeps
it so), so the proof costs no legitimate restore; a move that reported none
would be unprovable, reported ``NOT_RESTORED`` and refused at the next attempt,
never adopted (fail closed, never restored over). The same holds for a nested
recorder that MOVES a branch an enclosing phase already advanced: it clears the
chain, so the enclosing phase's later advance is unproven and not recorded; the
only nested recorder (``coord_strand._restore_and_guard_coord_coherence``) moves
no ref. A pre-#8030 persisted ``attestation_undo`` record stays trusted as
written. The pre-claim step windows (attestations, the coord-strand heal) are
judged by :func:`begin_attempt`, not by the phase recorder.

This module takes primitives (repo root, ``ConsolidationState``, manifest) --
not the executor's run state -- so ``--abort`` can call it with only the
persisted record.
"""

from __future__ import annotations

import logging
import subprocess
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from enum import StrEnum
from pathlib import Path

from kernel.git.read_cache import cached_ref_read
from specify_cli.consolidation.git_probes import GitProbeError, commit_parents
from specify_cli.consolidation.landed_coordination import clear_landed_coordination_ref
from specify_cli.consolidation.state import UNSETTLED_ALL, ConsolidationState, reconciliation_passed_for_tip, save_state
from specify_cli.coordination.coherence import CheckoutRole, ResidueContext, is_status_state_path
from specify_cli.core.paths import MissionMetaReadError
from specify_cli.git.ref_advance import (
    RefAdvanceDirtyWorktreeError,
    RefAdvanceError,
    RefRestoreError,
    restore_branch_ref,
    resync_checkouts_to_tip,
    write_bookkeeping_ref,
)
from specify_cli.lanes import auto_rebase_record
from specify_cli.lanes.compute import lane_created_branch
from specify_cli.lanes.lane_tip import tip_ref
from specify_cli.lanes.models import LanesManifest

# Only the entry points other modules call. The report/outcome types and
# ``snapshot_branches`` stay public (tests and typed callers import them by name)
# but are implementation surface of these entry points, not a separate export.
__all__ = [
    "OwnMove",
    "RollbackFollowUp",
    "begin_attempt",
    "branch_tips",
    "capture_pre_mutation_snapshot",
    "expected_tips",
    "extend_intent_chain",
    "intent_branch_name",
    "intent_chain_proves",
    "moved_by_this_run",
    "missing_snapshot_branches",
    "movable_branch_tips",
    "note_advance_intent",
    "attestation_undo_seed",
    "own_moves_across",
    "persist_attestation_undo",
    "rebaseline_after_full_restore",
    "record_post_mutation_tips",
    "record_restore_target",
    "release_branch",
    "rollback_would_restore",
    "rollback_to_snapshot",
    "run_movable_branches",
    "settle_branch",
    "unexplained_branches",
]

_LOG = logging.getLogger(__name__)

_SHORT = 7
_NO_SNAPSHOT_REASON = "no pre-mutation snapshot recorded (pre-fix record)"
_MOVED_BY_OTHER_REASON = "moved by another actor since this run"
_SEEDED_NOTE = "snapshot taken when this record was resumed"
_SEEDED_HEADER = f"Rollback to the snapshot (pre-consolidation unless marked [{_SEEDED_NOTE}]):"
_SNAPSHOT_HEADER = "Rollback to the pre-consolidation snapshot:"
#: F5: at least one branch went to an ADR-A2 restore target, not its snapshot.
_RESTORE_TARGETS_HEADER = "Rollback, restored to the record's restore targets:"
_LANE_REPORT_ONLY_REASON = "lane branch: no auto-rebase move of this run recorded"
_LANE_MOVED_REASON = "moved since this run's auto-rebase merge"
_MOVE_UNPROVEN_REASON = "recorded auto-rebase move could not be verified; not restored"
_UNRECORDED_MOVE_REASON = "moved since the snapshot but no post-mutation tip was recorded (interrupted phase?); inspect before re-running"
_KEPT_WARNING = "may contain this consolidation's unverified changes"
_ADOPTED_NOTE = "adopted interrupted advance"
_COORD_CHECKOUT_NOT_RESYNCED = "coordination checkout left as found (its status files may differ from the branch tip)"
_LANDED_REF_NOT_CLEARED = "NOT cleared: the landed-coordination ref of {branch} names a landing this rollback undid"
_ABORT_COMMAND = "spec-kitty consolidate --abort"
_RESUME_COMMAND = "spec-kitty consolidate --resume"
_NEXT_STEPS_HEADER = "Next steps:"


class RollbackFollowUp(StrEnum):
    """The command that ran the rollback, so its report names a next step that command can take (#7600).

    ``RESUME`` is the fresh-run / ``--resume`` rollback door: re-running the consolidation is the
    way forward. ``ABORT`` is ``consolidate --abort``: re-running ``--abort`` (or releasing a branch
    another actor moved) completes the abort.
    """

    ABORT = "abort"
    RESUME = "resume"


class NotRestoredCause(StrEnum):
    """Why a run-movable branch was left NOT_RESTORED; picks the next step the report offers."""

    DIRTY_CHECKOUT = "dirty_checkout"
    MOVED = "moved"
    # The branch no longer exists; its snapshot SHA is the recreate point.
    MISSING = "missing"
    # The compare-and-swap restore was refused (the branch moved under it) or git failed.
    RESTORE_REFUSED = "restore_refused"


def _coord_resync_remedy(follow_up: RollbackFollowUp) -> str:
    """Operator remedy for a refused coordination resync: a NON-residue edit is present, which is never discarded."""
    rerun = f"`{_ABORT_COMMAND}`" if follow_up is RollbackFollowUp.ABORT else f"`{_RESUME_COMMAND}` or `--abort`"
    return (
        "Remedy: commit or stash the listed change in the coordination worktree "
        f"(`git -C <coordination worktree> stash`), then re-run {rerun}; "
        "the rollback then resyncs its status files to the branch tip."
    )


class BranchOutcomeKind(StrEnum):
    """What the authority did (or declined to do) for one snapshotted branch."""

    RESTORED = "restored"
    ALREADY_AT_SNAPSHOT = "already_at_snapshot"
    UNCHANGED_BY_RUN = "unchanged_by_run"
    LANE_MISSING = "lane_missing"
    NOT_RESTORED = "not_restored"
    # An operator release (``--abort --release-branch``) kept a branch that would
    # otherwise be NOT_RESTORED at the released SHA. OK for the report, never a restore.
    KEPT_BY_OPERATOR = "kept_by_operator"
    # FR-009: a lane that moved after this run's own auto-rebase merge (``expected_sha``, the
    # recorded ``after``) is never reset; ``restored_to_sha`` is the recorded ``before``.
    # OK for the report (``--abort`` may finish: a lane has no release), never re-baselineable.
    LANE_MOVED_SINCE_AUTO_REBASE = "lane_moved_since_auto_rebase"


@dataclass(frozen=True)
class BranchOutcome:
    """Per-branch rollback result."""

    branch: str
    kind: BranchOutcomeKind
    snapshot_sha: str
    observed_sha: str
    expected_sha: str | None = None
    reason: str | None = None
    # For RESTORED: the commit the branch was moved to. It is the snapshot
    # unless someone else moved the branch between attempts (``begin_attempt``).
    # For a MISSING NOT_RESTORED: the commit to recreate it at (its restore target).
    restored_to_sha: str | None = None
    # The snapshot entry was captured live when an older record was resumed (F8).
    resume_seeded: bool = False
    # For RESTORED only: the CAS expectation came from a persisted advance intent
    # (a kill-left advance of this run), not from a recorded post tip (FR-006).
    adopted_intent: bool = False
    # For NOT_RESTORED only: why, when the report can name a next step for it (#7600).
    cause: NotRestoredCause | None = None
    # For a DIRTY_CHECKOUT cause: the checkout whose local changes blocked the restore.
    blocked_checkout: str | None = None


_OK_KINDS = frozenset(
    {
        BranchOutcomeKind.RESTORED,
        BranchOutcomeKind.ALREADY_AT_SNAPSHOT,
        BranchOutcomeKind.UNCHANGED_BY_RUN,
        BranchOutcomeKind.LANE_MISSING,
        BranchOutcomeKind.KEPT_BY_OPERATOR,
        BranchOutcomeKind.LANE_MOVED_SINCE_AUTO_REBASE,
    }
)
#: Outcomes that keep a record the re-baseline must not drop (#6770, FR-009).
_NOT_REBASELINEABLE_KINDS = frozenset({BranchOutcomeKind.KEPT_BY_OPERATOR, BranchOutcomeKind.LANE_MISSING, BranchOutcomeKind.LANE_MOVED_SINCE_AUTO_REBASE})
#: A lane whose recorded auto-rebase move outlives the rollback (FR-009, T022).
_LANE_MOVE_KEPT_KINDS = frozenset({BranchOutcomeKind.LANE_MOVED_SINCE_AUTO_REBASE, BranchOutcomeKind.NOT_RESTORED, BranchOutcomeKind.LANE_MISSING})
#: Outcomes that settle a run-movable branch (FR-003).
_SETTLING_KINDS = frozenset({BranchOutcomeKind.RESTORED, BranchOutcomeKind.ALREADY_AT_SNAPSHOT, BranchOutcomeKind.KEPT_BY_OPERATOR})
#: #5638: a coordination branch the rollback did not move keeps its tip; its checkout must match it.
_COORD_KEPT_KINDS = frozenset({BranchOutcomeKind.NOT_RESTORED, BranchOutcomeKind.KEPT_BY_OPERATOR})


@dataclass(frozen=True)
class RollbackReport:
    """Aggregate rollback result; :meth:`render` is the ONLY source of rollback text (FR-009)."""

    outcomes: tuple[BranchOutcome, ...] = ()
    refused_verified_landing: bool = False
    reason: str | None = None
    # #5638: why the checkout of a coordination branch left in place could not be
    # brought back to that branch's tip (None when it was, or nothing needed it).
    coord_checkout_note: str | None = None
    # The coordination branch whose landed-coordination ref (#4041) could not be deleted after the
    # rollback undid its landing: a stale ref would let a later reclaim treat the undone landing as proved.
    landed_ref_kept: str | None = None

    @property
    def fully_restored(self) -> bool:
        """True when nothing was refused and every branch is restored or legitimately untouched."""
        return not self.refused_verified_landing and self.reason is None and self.landed_ref_kept is None and all(o.kind in _OK_KINDS for o in self.outcomes)

    @property
    def rebaselineable(self) -> bool:
        """True when this rollback may re-baseline the record (#6770): the attempt is undone AND
        nothing it left is load-bearing.

        Stricter than :attr:`fully_restored` in exactly three places. ``KEPT_BY_OPERATOR`` means an
        operator release deliberately left a branch at its post-mutation tip: that content is
        still there, it is the operator's, and the record is the only place that says so — a
        re-baseline would drop the release and its reason. ``LANE_MISSING`` means the record holds
        the last persisted copy of a deleted lane branch's snapshot SHA (the recreate hint is
        printed once), so re-baselining throws that away. ``LANE_MOVED_SINCE_AUTO_REBASE`` (FR-009)
        means a lane still carries this run's auto-rebase merge under later commits, and the record's
        ``lane_rebase_moves`` entry is the only place that says so.

        ``KEPT_BY_OPERATOR`` cannot reach the door today (releases are recorded only by ``--abort``,
        which clears the record itself, and ``begin_attempt`` wipes them before the mutation span),
        so that verdict only guards a future call site. ``LANE_MISSING`` CAN reach it: a lane branch
        deleted mid-run is reported at the door. Then nothing is re-baselined and the record keeps
        its snapshot and window base, so the #5667 shape (a stale base bent by commits landed
        between attempts) persists for that Mission until an ``--abort``.
        """
        if not self.fully_restored:
            return False
        return not any(outcome.kind in _NOT_REBASELINEABLE_KINDS for outcome in self.outcomes)

    @property
    def advanced_branches(self) -> tuple[str, ...]:
        """Branches left advanced past their snapshot because they could not be restored."""
        return tuple(o.branch for o in self.outcomes if o.kind is BranchOutcomeKind.NOT_RESTORED)

    @property
    def restored_off_snapshot(self) -> bool:
        """True when some branch was restored to a record restore target that is not its snapshot (ADR A2)."""
        return any(o.kind is BranchOutcomeKind.RESTORED and o.restored_to_sha not in (None, o.snapshot_sha) for o in self.outcomes)

    def _header(self) -> str:
        if self.restored_off_snapshot:
            return _RESTORE_TARGETS_HEADER
        return _SEEDED_HEADER if any(o.resume_seeded for o in self.outcomes) else _SNAPSHOT_HEADER

    def render(self, follow_up: RollbackFollowUp = RollbackFollowUp.RESUME) -> str:
        """Operator-facing rollback text (never claims nothing was mutated).

        ``follow_up`` names the command that ran the rollback, so every next step it prints is
        one that command can take (#7600): ``--abort`` never sends the operator to ``--resume``
        except to finish the teardown of a verified landing, which ``--abort`` cannot roll back.
        """
        if self.refused_verified_landing:
            kept = f"Kept the landing verified by an earlier reconciliation; nothing was rolled back. {self.reason or ''}".rstrip()
            if follow_up is RollbackFollowUp.ABORT:
                return f"{kept}\n{_NEXT_STEPS_HEADER}\n  {_VERIFIED_LANDING_STEP}"
            return kept
        if self.reason is not None and not self.outcomes:
            return f"Nothing was rolled back: {self.reason}."
        lines = [self._header()]
        width = max((len(o.branch) for o in self.outcomes), default=0)
        lines.extend(_render_outcome(o, width) for o in self.outcomes)
        if self.coord_checkout_note:
            lines.append(f"  {_COORD_CHECKOUT_NOT_RESYNCED}: {self.coord_checkout_note}")
            lines.append(f"  {_coord_resync_remedy(follow_up)}")
        if self.landed_ref_kept:
            lines.append(f"  {_LANDED_REF_NOT_CLEARED.format(branch=self.landed_ref_kept)}")
            rerun = _ABORT_COMMAND if follow_up is RollbackFollowUp.ABORT else _RESUME_COMMAND
            lines.append(f"  Remedy: delete it by hand (`git update-ref -d refs/spec-kitty/landed-coordination/{self.landed_ref_kept}`), then re-run `{rerun}`.")
        steps = [step for o in self.outcomes if (step := _next_step(o, follow_up)) is not None]
        if steps:
            lines.append(_NEXT_STEPS_HEADER)
            lines.extend(f"  {step}" for step in steps)
        return "\n".join(lines)


def _short(sha: str | None) -> str:
    return (sha or "")[:_SHORT]


_VERIFIED_LANDING_STEP = (
    "A verified landing is never rolled back, so `--abort` cannot finish here. "
    f"To finish the teardown of this landing instead, run `{_RESUME_COMMAND}` (it completes the consolidation)."
)


def _then_follow_up(follow_up: RollbackFollowUp) -> str:
    """The closing clause of a next step: re-run the command that ran the rollback."""
    if follow_up is RollbackFollowUp.ABORT:
        return f"re-run `{_ABORT_COMMAND}`"
    return f"resume the consolidation (`{_RESUME_COMMAND}`)"


def _next_step(outcome: BranchOutcome, follow_up: RollbackFollowUp) -> str | None:
    """The next step for one outcome, in terms of the command that ran the rollback; ``None`` when none applies."""
    if outcome.kind is BranchOutcomeKind.LANE_MOVED_SINCE_AUTO_REBASE:
        return _moved_lane_step(outcome)
    if outcome.kind is BranchOutcomeKind.NOT_RESTORED:
        return _not_restored_step(outcome, follow_up)
    return None


def _moved_lane_step(outcome: BranchOutcome) -> str:
    """FR-009: a lane that holds this run's auto-rebase merge under later commits; nothing was reset (no destructive recipe)."""
    before, after, live = _short(outcome.restored_to_sha), _short(outcome.expected_sha), _short(outcome.observed_sha)
    return (
        f"{outcome.branch}: it holds this run's auto-rebase merge {after} under later commits "
        f"(git log --oneline {before}..{live}); nothing was reset. The next consolidate judges those commits as it does today."
    )


def _not_restored_step(outcome: BranchOutcome, follow_up: RollbackFollowUp) -> str | None:
    """The next step for one NOT_RESTORED outcome; ``None`` when none applies."""
    if outcome.cause is NotRestoredCause.MISSING:
        recreate_at = outcome.restored_to_sha or outcome.snapshot_sha
        return f"{outcome.branch}: recreate it (`git branch {outcome.branch} {recreate_at}`), then {_then_follow_up(follow_up)}."
    if outcome.cause is NotRestoredCause.RESTORE_REFUSED:
        return f"{outcome.branch}: inspect it (`git log -3 {outcome.branch}`), then {_then_follow_up(follow_up)}."
    if outcome.cause is NotRestoredCause.DIRTY_CHECKOUT:
        checkout = outcome.blocked_checkout or "the checkout named above"
        if follow_up is RollbackFollowUp.ABORT:
            return f"{outcome.branch}: commit or stash the changes in {checkout}, then re-run `{_ABORT_COMMAND}`."
        return f"{outcome.branch}: commit, stash, or revert the changes in {checkout}, then resume the consolidation (`{_RESUME_COMMAND}`)."
    if outcome.cause is NotRestoredCause.MOVED and follow_up is RollbackFollowUp.ABORT:
        base = outcome.expected_sha or outcome.snapshot_sha
        return (
            f"{outcome.branch}: inspect the commits on it (`git log {_short(base)}..{_short(outcome.observed_sha)}`); "
            f'to keep them and finish the abort, run `{_ABORT_COMMAND} --release-branch {outcome.branch} --release-reason "<why>"`.'
        )
    return None


def _render_outcome(outcome: BranchOutcome, width: int) -> str:
    line = _render_outcome_line(outcome, width)
    return f"{line} [{_SEEDED_NOTE}]" if outcome.resume_seeded else line


def _render_outcome_line(outcome: BranchOutcome, width: int) -> str:
    name = outcome.branch.ljust(width)
    kind = outcome.kind
    if kind is BranchOutcomeKind.RESTORED:
        line = f"  restored   {name}  {_short(outcome.observed_sha)} -> {_short(outcome.restored_to_sha or outcome.snapshot_sha)}"
        notes = [note for note in (_ADOPTED_NOTE if outcome.adopted_intent else None, outcome.reason) if note]
        return f"{line} ({'; '.join(notes)})" if notes else line
    if kind is BranchOutcomeKind.LANE_MOVED_SINCE_AUTO_REBASE:
        return f"  kept       {name}  ({_LANE_MOVED_REASON} {_short(outcome.expected_sha)}, now at {_short(outcome.observed_sha)}; not restored)"
    if kind is BranchOutcomeKind.KEPT_BY_OPERATOR:
        return f"  kept       {name}  (released by operator: {outcome.reason or ''}; at {_short(outcome.observed_sha)}; {_KEPT_WARNING})"
    if kind is BranchOutcomeKind.ALREADY_AT_SNAPSHOT:
        return f"  unchanged  {name}  (already at {_short(outcome.observed_sha)})"
    if kind is BranchOutcomeKind.LANE_MISSING:
        return f"  missing    {name}  ({outcome.reason})"
    if kind is BranchOutcomeKind.UNCHANGED_BY_RUN:
        return f"  kept       {name}  ({outcome.reason or _LANE_REPORT_ONLY_REASON}; at {_short(outcome.observed_sha)})"
    detail = f"observed {_short(outcome.observed_sha)}"
    if outcome.expected_sha:
        detail += f", expected {_short(outcome.expected_sha)}"
    return f"  NOT restored {name}  {detail} -- {outcome.reason or 'unknown'}"


# --------------------------------------------------------------------------- git


def _live_tip(repo_root: Path, branch: str) -> str | None:
    """Commit at ``refs/heads/<branch>`` or ``None`` when it does not resolve.

    #7689: the answer is a function of this one ref (the peeled commit is an
    immutable object), so inside the run's git read cache scope a repeat costs
    no process until the ref moves. The restore itself stays a compare-and-swap
    ``update-ref``: git, not this read, enforces the expected old value.
    """
    ref = f"refs/heads/{branch}"
    result = cached_ref_read(
        repo_root,
        ref,
        "rev-parse-verify-commit",
        lambda: subprocess.run(
            ["git", "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}"],
            cwd=str(repo_root),
            capture_output=True,
            text=True,
            check=False,
        ),
    )
    sha = result.stdout.strip()
    return sha if result.returncode == 0 and sha else None


# ---------------------------------------------------------------------- snapshot


def _candidate_branches(lanes_manifest: LanesManifest, coord_ref: str | None) -> list[str]:
    """Deduped short branch names in a stable order (target, mission, coord, every lane)."""
    ordered: list[str] = [lanes_manifest.target_branch, lanes_manifest.mission_branch]
    if coord_ref is not None:
        ordered.append(coord_ref)
    # ``lane-planning`` resolves to the target branch (deduped below).
    ordered.extend(lane_created_branch(lanes_manifest, lane.lane_id) for lane in lanes_manifest.lanes)
    return list(dict.fromkeys(b for b in ordered if b))


def _lane_branches(lanes_manifest: LanesManifest, coord_ref: str | None) -> list[str]:
    """Candidate branches that are LANE branches (never the target, mission or coordination branch)."""
    movable = {lanes_manifest.target_branch, lanes_manifest.mission_branch, coord_ref}
    return [b for b in _candidate_branches(lanes_manifest, coord_ref) if b not in movable]


def snapshot_branches(repo_root: Path, lanes_manifest: LanesManifest, *, coord_ref: str | None) -> dict[str, str]:
    """Live tips of every branch a consolidation may move; unresolvable ones are skipped."""
    refs: dict[str, str] = {}
    for branch in _candidate_branches(lanes_manifest, coord_ref):
        tip = _live_tip(repo_root, branch)
        if tip is not None:
            refs[branch] = tip
    return refs


def missing_snapshot_branches(repo_root: Path, lanes_manifest: LanesManifest, *, coord_ref: str | None) -> list[str]:
    """Candidate branches that do not resolve (not snapshotted; the caller may warn)."""
    return [b for b in _candidate_branches(lanes_manifest, coord_ref) if _live_tip(repo_root, b) is None]


def capture_pre_mutation_snapshot(
    repo_root: Path,
    state: ConsolidationState,
    lanes_manifest: LanesManifest,
    *,
    coord_ref: str | None,
    is_resume: bool = False,
    seed: Mapping[str, tuple[str, str]] | None = None,
) -> dict[str, str]:
    """Capture (and persist) the pre-mutation snapshot ONCE; never recapture.

    The legacy anchors the executor persisted earlier
    (``pre_mutation_target_sha`` / ``pre_mutation_coord_sha``) seed the
    target/coord entries so a resume of an older record snapshots the true
    pre-run tips; this function is the single writer of ``pre_mutation_refs``.
    On a resume (``is_resume``) every entry NOT seeded from those anchors was
    captured live, after the earlier attempt ran; it is listed in
    ``state.resume_seeded_refs`` so the report does not call it pre-consolidation.

    ``seed`` (#7692, mission review RISK-2 / R2-a) maps a branch moved before the claim by a step
    that belongs to the run (the retarget run's attestations) to its ``(before, after)`` tips.
    While the branch is still at ``after``, ``before`` wins over the live tip and the legacy target
    anchor, and ``after`` is recorded as this run's post tip in the same save, so the rollback (a
    failure, ``--resume`` then a failure, or ``--abort``) restores the branch to ``before`` even
    when a kill lands before :func:`begin_attempt`. Applied only when the snapshot is captured.
    """
    if state.pre_mutation_refs:
        return dict(state.pre_mutation_refs)
    refs = snapshot_branches(repo_root, lanes_manifest, coord_ref=coord_ref)
    live = dict(refs)
    seeded: set[str] = set()
    if state.pre_mutation_target_sha:
        refs[lanes_manifest.target_branch] = state.pre_mutation_target_sha
        seeded.add(lanes_manifest.target_branch)
    if coord_ref is not None and state.pre_mutation_coord_sha and state.pre_mutation_coord_ref in (None, coord_ref):
        refs[coord_ref] = state.pre_mutation_coord_sha
        seeded.add(coord_ref)
    for branch, (before, after) in (seed or {}).items():
        if live.get(branch) == after:
            refs[branch] = before
            state.post_mutation_refs[branch] = after
            seeded.add(branch)
    state.pre_mutation_refs = refs
    state.snapshot_lane_branches = [b for b in _lane_branches(lanes_manifest, coord_ref) if b in refs]
    state.resume_seeded_refs = [b for b in refs if b not in seeded] if is_resume else []
    save_state(state, repo_root)
    return dict(refs)


# ---------------------------------------------------------------- attempt bookkeeping


def run_movable_branches(state: ConsolidationState) -> list[str]:
    """Snapshotted branches this run can move (target, mission, coordination) -- never a lane branch."""
    lanes = set(state.snapshot_lane_branches)
    return [b for b in state.pre_mutation_refs if b not in lanes]


def _unsettled(state: ConsolidationState) -> set[str]:
    """The unsettled run-movable branches; the malformed-record sentinel expands to all of them."""
    if UNSETTLED_ALL in state.unsettled_refs:
        return set(run_movable_branches(state))
    return set(state.unsettled_refs)


def _set_unsettled(state: ConsolidationState, branches: set[str]) -> None:
    state.unsettled_refs = [b for b in run_movable_branches(state) if b in branches]


def _record_restore_target(state: ConsolidationState, branch: str) -> str:
    """The record's restore target: an earlier attempt's target, else the snapshot."""
    return state.restore_targets.get(branch, state.pre_mutation_refs[branch])


def record_restore_target(state: ConsolidationState, branch: str) -> str:
    """Public view of the record's restore target of ``branch`` (an earlier attempt's target, else the snapshot)."""
    return _record_restore_target(state, branch)


def moved_by_this_run(state: ConsolidationState, branch: str, live: str | None) -> bool:
    """True when ``live`` is a tip this run wrote on ``branch``: its recorded post tip, or one its intent chain proves (#5334).

    The same evidence the rollback trusts (:func:`_effective_post`), and only a move: ``live`` at the
    restore target (the snapshot, or an earlier attempt's target) is not one. A branch the record
    does not snapshot is never this run's.
    """
    if live is None or (branch not in state.pre_mutation_refs and branch not in state.restore_targets):
        return False
    return live != _record_restore_target(state, branch) and _effective_post(state, branch, live) == live


def rollback_would_restore(state: ConsolidationState, branch: str, live: str) -> bool:
    """True when :func:`rollback_to_snapshot` would restore ``branch`` from ``live`` or find it already at its restore target.

    The same predicate the rollback applies (:func:`_rollback_branch`): ``live`` is
    the restore target, or this run's effective post tip (the recorded post, or a
    tip a persisted advance intent proves this run wrote). Ignores a dirty
    checkout or a compare-and-swap race, which only a real restore can see.
    """
    return live in (_record_restore_target(state, branch), _effective_post(state, branch, live))


def _expected_tip(state: ConsolidationState, branch: str) -> str:
    """The tip the record expects the branch at: the recorded post tip, else the restore target."""
    post = state.post_mutation_refs.get(branch)
    return post if post is not None else _record_restore_target(state, branch)


def intent_chain_proves(chain: Sequence[str] | None, base: str | None, live: str | None) -> bool:
    """True when ``chain`` (``[base, new1, new2, ...]``) starts at ``base`` and holds ``live`` as one of this run's writes.

    The ONE proof that a run-movable tip is this run's own (#8030): every advance
    persists its intent before its compare-and-swap (:func:`note_advance_intent`),
    so a tip the chain names after its base was written by this run. ``live ==
    base`` is not a write and proves nothing; an empty chain proves nothing.
    """
    if not chain or base is None or live is None:
        return False
    return chain[0] == base and live in chain[1:]


def _effective_post(state: ConsolidationState, branch: str, live: str) -> str | None:
    """``live`` when a persisted intent chain based on the expected tip proves this run wrote it; else the recorded post."""
    if intent_chain_proves(state.advance_intents.get(branch), _expected_tip(state, branch), live):
        return live
    return state.post_mutation_refs.get(branch)


def _classify(previous_target: str, effective_post: str | None, live: str, unsettled: bool) -> tuple[str, bool]:
    """Pure attempt-start classifier: ``(restore target, unexplained)`` for one run-movable branch.

    An explained tip (the restore target or this run's effective post) keeps the
    target. A move on a settled branch between attempts becomes the target (ADR
    A2). A move on an unsettled branch the record cannot explain keeps the
    target and is unexplained (FR-004).
    """
    if live in (previous_target, effective_post):
        return previous_target, False
    if not unsettled:
        return live, False
    return previous_target, True


@dataclass(frozen=True)
class _AttemptStart:
    """One snapshotted branch's classification at :func:`begin_attempt`."""

    live: str | None
    target: str
    post: str | None = None
    unexplained: bool = False


def _classify_live(state: ConsolidationState, branch: str, live: str, unsettled: bool) -> _AttemptStart:
    previous = _record_restore_target(state, branch)
    effective = _effective_post(state, branch, live)
    target, unexplained = _classify(previous, effective, live, unsettled)
    carried = live if not unexplained and live == effective else None
    return _AttemptStart(live, target, carried, unexplained)


def _classify_own_move(state: ConsolidationState, branch: str, own: OwnMove, live: str, unsettled: bool) -> _AttemptStart:
    """A branch this process moved itself before the claim (heal, attestations), judged by its pre-move tip.

    Only an intent-proven attestation move is an own move (#8030); the coord-strand heal never is.
    An undoable own move (``own.undo``, #7692) is run content: from the restore target it keeps
    the target and carries the live tip as this run's post, so the rollback undoes it.
    """
    origin = own.before
    previous = _record_restore_target(state, branch)
    if origin == previous:
        if own.undo:
            return _AttemptStart(live, previous, live)  # keep the target: the own move is undone with the run
        return _AttemptStart(live, live)  # re-anchor: no run content under the own move
    if origin == _effective_post(state, branch, origin):
        return _AttemptStart(live, previous, live)  # keep the target; the run content stays restorable
    if not unsettled:
        return _AttemptStart(live, live)  # a settled branch's between-attempts move (ADR A2)
    return _AttemptStart(live, previous, unexplained=True)


#: The key, inside the merge record's ``retarget``, of a retarget run's pre-claim attestation move
#: (#7692 review R2-a): ``{"branch", "before", "after"}``, persisted before the claim so a run killed
#: before its snapshot or its attempt start still undoes it (:func:`attestation_undo_seed`).
_ATTESTATION_UNDO_KEY = "attestation_undo"


def _persisted_attestation_undo(state: ConsolidationState) -> tuple[str, str, str] | None:
    """``(branch, before, after)`` of the record's persisted attestation undo, else ``None`` (malformed: ignored)."""
    undo = (state.retarget or {}).get(_ATTESTATION_UNDO_KEY)
    if isinstance(undo, dict) and all(isinstance(undo.get(key), str) and undo.get(key) for key in ("branch", "before", "after")):
        return str(undo["branch"]), str(undo["before"]), str(undo["after"])
    return None


def attestation_undo_seed(state: ConsolidationState, own_moves: Mapping[str, OwnMove]) -> dict[str, tuple[str, str]]:
    """The snapshot ``seed`` of undoable pre-claim moves: this process's own, else the record's persisted one.

    A malformed persisted entry is ignored (it can only make the attestation survive, never move a branch).
    """
    seed = {branch: (move.before, move.after) for branch, move in own_moves.items() if move.undo}
    persisted = _persisted_attestation_undo(state)
    if persisted is not None:
        seed.setdefault(persisted[0], (persisted[1], persisted[2]))
    return seed


def persist_attestation_undo(repo_root: Path, state: ConsolidationState, own_moves: Mapping[str, OwnMove]) -> dict[str, OwnMove]:
    """Persist this run's undoable pre-claim move into the record's ``retarget`` (review R2-a); return the own moves to use.

    An undoable own move that CONTINUES the record's persisted one (its ``before`` is the persisted
    ``after``: a re-run after a kill attested again) starts from the persisted origin, in the
    returned own moves and in the record alike, so the earlier attestation is undone with the run
    too (re-review MEDIUM-1). Without a retarget record or an undoable move: unchanged, nothing saved.
    """
    moves = dict(own_moves)
    undoable = [(branch, move) for branch, move in moves.items() if move.undo]
    if state.retarget is None or not undoable:
        return moves
    branch, move = undoable[0]
    persisted = _persisted_attestation_undo(state)
    if persisted is not None and persisted[0] == branch and persisted[2] == move.before:
        move = OwnMove(persisted[1], move.after, undo=True)
        moves[branch] = move
    state.retarget[_ATTESTATION_UNDO_KEY] = {"branch": branch, "before": move.before, "after": move.after}
    save_state(state, repo_root)
    return moves


@dataclass(frozen=True)
class OwnMove:
    """A run-movable branch this process moved itself before the claim: its tips immediately before and after those steps.

    ``undo`` (#7692, mission review RISK-2) marks a move that belongs to the run, so the rollback
    undoes it: the operator attestations of a retarget run on a Mission without a coordination
    branch, which land on the new target the run has not yet made the recorded one. Any other own
    move (a plain run's attestations) re-anchors and survives a rollback.
    """

    before: str
    after: str
    undo: bool = False


def own_moves_across(
    own_moves: Mapping[str, OwnMove],
    before: Mapping[str, str | None],
    after: Mapping[str, str | None],
    *,
    writes: Iterable[str],
    undo: bool = False,
) -> dict[str, OwnMove]:
    """Fold one pre-claim step of this process into ``own_moves``: ``before`` / ``after`` are the tips around that step.

    Only the branches the step can write (``writes``: the status-surface branch
    for the operator attestations; #8030: the heal is never folded)
    are considered; a move on any other branch inside the window is never this
    process's. A branch counts as moved by the step only when its tip changed across it.
    A move that continues an earlier own move (the earlier ``after`` is this
    step's ``before``) keeps the earlier origin; any other move starts from this
    step's ``before`` (a move in between was not this process's). ``undo`` marks the step's
    moves as run content (:class:`OwnMove`); a continued move keeps an earlier ``undo``.
    """
    merged = dict(own_moves)
    writable = set(writes)
    for branch, tip in after.items():
        if branch not in writable:
            continue
        start = before.get(branch)
        if tip is None or start is None or tip == start:
            continue
        prior = merged.get(branch)
        continues = prior is not None and prior.after == start
        origin = prior.before if prior is not None and continues else start
        merged[branch] = OwnMove(origin, tip, undo or (prior is not None and continues and prior.undo))
    return merged


def _lane_attempt_start(state: ConsolidationState, branch: str, snapshot: str, live: str) -> _AttemptStart:
    """Lane branches keep the pre-#5686 rule: report-only, restore target for the report.

    One exception (FR-009): a lane still at the ``after`` of this record's own auto-rebase move, recorded
    from its current restore target, keeps that target, so a ``--resume`` of an interrupted run can still
    undo the move. Any other move between attempts re-anchors the lane at its live tip.
    """
    move = _own_lane_move(state, branch, state.restore_targets.get(branch, snapshot))
    if move is not None and move[1] == live:
        return _AttemptStart(live, move[0])
    previous_post = state.post_mutation_refs.get(branch)
    target = snapshot if live in (snapshot, previous_post) else live
    return _AttemptStart(live, target, previous_post if live == previous_post else None)


def _attempt_starts(repo_root: Path, state: ConsolidationState, own_moves: Mapping[str, OwnMove]) -> dict[str, _AttemptStart]:
    unsettled = _unsettled(state)
    lanes = set(state.snapshot_lane_branches)
    starts: dict[str, _AttemptStart] = {}
    for branch, snapshot in state.pre_mutation_refs.items():
        live = _live_tip(repo_root, branch)
        own = own_moves.get(branch)
        if live is None:
            starts[branch] = _AttemptStart(None, state.restore_targets.get(branch, snapshot))
        elif branch in lanes:
            starts[branch] = _lane_attempt_start(state, branch, snapshot, live)
        elif own is not None and own.after == live:
            starts[branch] = _classify_own_move(state, branch, own, live, branch in unsettled)
        else:
            starts[branch] = _classify_live(state, branch, live, branch in unsettled)
    return starts


def unexplained_branches(repo_root: Path, state: ConsolidationState) -> list[tuple[str, str, str]]:
    """Read-only pre-check: ``(branch, restore target, live tip)`` of every unexplained run-movable branch.

    Uses the :func:`begin_attempt` classifier and mutates nothing (neither the
    record in memory nor on disk), so a caller can refuse before any step that
    could move a branch.
    """
    starts = _attempt_starts(repo_root, state, {})
    return [(b, s.target, s.live) for b, s in starts.items() if s.unexplained and s.live is not None]


def begin_attempt(repo_root: Path, state: ConsolidationState, *, own_moves: Mapping[str, OwnMove] | None = None) -> list[str]:
    """Open an attempt: fix every branch's restore target from the record; return the unexplained branches.

    Called at the end of every attempt's claim (fresh AND resume). A branch at
    its restore target or at this run's effective post tip keeps its target (and
    the post is carried, so a resumed attempt that re-moves nothing keeps its CAS
    expectation). A move between attempts on a SETTLED branch becomes the new
    restore target (ADR A2). A move on an UNSETTLED branch that the record cannot
    explain is returned: then NOTHING in the record changes and the caller
    refuses (``UNEXPLAINED_BRANCH_MOVE``). This function never raises for it.

    ``own_moves`` maps a branch to an :class:`OwnMove`: the tips immediately
    before and after this process's own pre-claim steps that moved it (the
    operator attestations, proven by their intents; :func:`own_moves_across`). Only a
    branch whose claim-time tip still equals ``after`` is judged by ``before``:
    from its restore target it re-anchors; from this run's effective post it
    keeps the target and carries the live tip as the post (never laundering run
    content into the target); otherwise it is unexplained (on an unsettled
    branch). A branch that moved again since ``after`` (another actor) gets the
    ordinary classification.

    When every branch is explained: the restore targets and carried posts are
    written, every intent and release is cleared, every run-movable branch is
    marked unsettled, and the record is saved.
    """
    starts = _attempt_starts(repo_root, state, own_moves or {})
    unexplained = [b for b, s in starts.items() if s.unexplained]
    if unexplained:
        return unexplained
    state.restore_targets.update({b: s.target for b, s in starts.items()})
    state.post_mutation_refs = {b: s.post for b, s in starts.items() if s.post is not None}
    state.advance_intents = {}
    state.released_refs = {}
    state.release_reasons = {}
    state.unsettled_refs = run_movable_branches(state)
    save_state(state, repo_root)
    return []


def intent_branch_name(branch: str) -> str:
    """The branch name an advance intent is keyed by: a ``refs/heads/<b>`` spelling is ``<b>``."""
    return branch.removeprefix("refs/heads/")


def extend_intent_chain(chain: Sequence[str] | None, old_sha: str, new_sha: str) -> list[str]:
    """The ONE chain-building rule for advance intents (persisted and step-scoped alike, #8030).

    When ``old_sha`` is an entry ``chain[i]`` (the last such entry), the result is
    ``chain[:i + 1] + [new_sha]``: an advance from the chain's last entry extends
    it, and an advance from an earlier entry drops the tail after it -- a phantom
    left by an intent whose compare-and-swap never landed (e.g. a best-effort
    write whose error was swallowed). Any other ``old_sha`` starts ``[old_sha,
    new_sha]``. Safety: ``chain[0]`` stays the base and every entry is still a
    SHA this run intended to write, so the proof (:func:`intent_chain_proves`)
    never names a commit the run did not.
    """
    entries = list(chain or ())
    for index in range(len(entries) - 1, -1, -1):
        if entries[index] == old_sha:
            return [*entries[: index + 1], new_sha]
    return [old_sha, new_sha]


def note_advance_intent(repo_root: Path, state: ConsolidationState, branch: str, old_sha: str, new_sha: str) -> None:
    """Persist, before a compare-and-swap advance, that this run is moving ``branch`` from ``old_sha`` to ``new_sha``.

    Only run-movable snapshotted branches are tracked; a ``refs/heads/<b>``
    spelling is normalised to ``<b>`` first (:func:`intent_branch_name`). The
    chain grows by the ONE rule :func:`extend_intent_chain`. Fail closed: a save
    error propagates, so the caller never advances without a persisted intent.
    """
    branch = intent_branch_name(branch)  # S8: a long spelling is the same branch, never silently untracked
    if branch not in run_movable_branches(state):
        return
    state.advance_intents[branch] = extend_intent_chain(state.advance_intents.get(branch), old_sha, new_sha)
    save_state(state, repo_root)


def clear_advance_intents(state: ConsolidationState, branches: Iterable[str]) -> None:
    """Drop the intent chains of ``branches`` (the caller saves the record)."""
    for branch in branches:
        state.advance_intents.pop(branch, None)


def release_branch(state: ConsolidationState, branch: str, live_sha: str, reason: str) -> None:
    """Record an operator release of ``branch`` at ``live_sha`` (the caller validates and saves)."""
    state.released_refs[branch] = live_sha
    state.release_reasons[branch] = reason


def settle_branch(repo_root: Path, state: ConsolidationState, branch: str) -> None:
    """Mark ``branch`` settled (e.g. the target after a reconciliation PASS) and save the record.

    The branch's intent chain is spent with it, like a settling rollback outcome
    (:func:`_settle_outcomes`): a stale chain must never adopt a later move.
    """
    unsettled = _unsettled(state)
    unsettled.discard(branch)
    _set_unsettled(state, unsettled)
    state.advance_intents.pop(branch, None)
    save_state(state, repo_root)


def branch_tips(repo_root: Path, branches: Iterable[str]) -> dict[str, str | None]:
    """Live tips of ``branches`` (``None`` for a branch that does not resolve)."""
    return {branch: _live_tip(repo_root, branch) for branch in branches}


def movable_branch_tips(repo_root: Path, state: ConsolidationState) -> dict[str, str | None]:
    """Live tips of the run-movable snapshotted branches (a phase's entry tips for :func:`record_post_mutation_tips`)."""
    return branch_tips(repo_root, run_movable_branches(state))


def expected_tips(state: ConsolidationState) -> dict[str, str]:
    """The tip the record expects each run-movable branch at: its recorded post tip, else its restore target."""
    return {branch: _expected_tip(state, branch) for branch in run_movable_branches(state)}


def phase_records_branch(entry: str | None, expected: str | None, live: str | None) -> bool:
    """FR-011: record ``live`` as this run's post tip only when it moved during the phase and the phase entered at ``expected``.

    A phase that entered at any other tip started on top of a move the record
    cannot explain (a foreign commit between phases), so its exit tip is never
    attributed to this run.
    """
    return live is not None and live != entry and entry == expected


@dataclass(frozen=True)
class PhaseExit:
    """What a recorded phase's exit found for the run-movable branches."""

    #: Post tips to record: moved, entered at the expected tip, and proven by the intent chain.
    recorded: dict[str, str]
    #: Every branch whose tip changed during the phase (its intent chain is spent).
    moved: tuple[str, ...]
    #: Moved branches NOT recorded (tainted entry or no intent-chain proof): a rollback reports them NOT_RESTORED.
    unproven: tuple[str, ...]


def _phase_proves(state: ConsolidationState, branch: str, entry: str | None, expected_at_entry: str | None, live: str | None) -> bool:
    """FR-011 taint AND #8030 proof: the phase entered at the expected tip, and this run's intent chain proves ``live``.

    The chain is judged against the record's expected tip at phase EXIT (squad
    S1): it differs from the entry-time one only when a nested recorder recorded
    a tip it had itself proved, so it is always this run's own.
    """
    return phase_records_branch(entry, expected_at_entry, live) and intent_chain_proves(state.advance_intents.get(branch), _expected_tip(state, branch), live)


def _phase_exit_tips(
    repo_root: Path,
    state: ConsolidationState,
    entry_tips: Mapping[str, str | None],
    expected: Mapping[str, str],
) -> PhaseExit:
    """Classify every run-movable branch at a recorded phase's exit (``expected``: the record's tips at phase entry)."""
    recorded: dict[str, str] = {}
    moved: list[str] = []
    unproven: list[str] = []
    for branch in run_movable_branches(state):
        live = _live_tip(repo_root, branch)
        entry = entry_tips.get(branch)
        if live == entry:
            continue
        moved.append(branch)
        if live is not None and _phase_proves(state, branch, entry, expected.get(branch), live):
            recorded[branch] = live
            continue
        unproven.append(branch)
        _LOG.debug(
            "phase recorder: %s moved %s -> %s but is not recorded (expected %s, intent chain %s)",
            branch,
            entry,
            live,
            expected.get(branch),
            state.advance_intents.get(branch),
        )
    return PhaseExit(recorded, tuple(moved), tuple(unproven))


def record_post_mutation_tips(
    repo_root: Path,
    state: ConsolidationState,
    *,
    entry_tips: Mapping[str, str | None] | None = None,
    expected_tips: Mapping[str, str] | None = None,
) -> tuple[str, ...]:
    """Persist this run's post-mutation tips (the CAS expected values); never a lane branch.

    With ``entry_tips`` (the phase recorder) ``expected_tips`` is required (the
    tips the record expected at phase entry): only a branch whose live tip
    differs from its entry tip is considered, and it is recorded only when the
    phase entered at the expected tip (:func:`phase_records_branch`, FR-011) AND
    the branch's persisted intent chain proves the live tip from the record's
    expected tip (:func:`intent_chain_proves`, #8030). Every other recorded tip
    is kept, and every branch that moved has its advance-intent chain cleared.
    Returns the moved branches that were NOT recorded.

    Without ``entry_tips``, every run-movable branch's live tip is recorded
    afresh with no proof: a whole-record write for test setup only, pinned
    unreachable from production (``tests/consolidation/test_rollback_intent_proof_8030.py``).
    """
    if entry_tips is None:
        state.post_mutation_refs = {b: live for b in run_movable_branches(state) if (live := _live_tip(repo_root, b)) is not None}
        save_state(state, repo_root)
        return ()
    if expected_tips is None:
        raise ValueError("record_post_mutation_tips: entry_tips requires expected_tips (no unchecked recording path)")
    phase_exit = _phase_exit_tips(repo_root, state, entry_tips, expected_tips)
    state.post_mutation_refs = {**state.post_mutation_refs, **phase_exit.recorded}
    clear_advance_intents(state, phase_exit.moved)
    save_state(state, repo_root)
    return phase_exit.unproven


# -------------------------------------------------------------------------- rollback


def _refusal(state: ConsolidationState, repo_root: Path, target_branch: str) -> RollbackReport | None:
    """FR-011 guard: a landing verified by an earlier reconciliation is never rolled back."""
    live_target = _live_tip(repo_root, target_branch) or ""
    if reconciliation_passed_for_tip(state, live_target):
        return RollbackReport(
            refused_verified_landing=True,
            reason=f"target {target_branch} is at {_short(live_target)}, verified by an earlier reconciliation",
        )
    return None


def _missing_branch_outcome(state: ConsolidationState, branch: str, snapshot: str) -> BranchOutcome:
    """A snapshotted branch that no longer exists: report it with a recreate hint, never block the rest (F3)."""
    if branch in state.snapshot_lane_branches:
        hint = f"no longer exists; snapshot {snapshot}; recreate with `git branch {branch} {snapshot}` if you still need it"
        return BranchOutcome(branch, BranchOutcomeKind.LANE_MISSING, snapshot, "", reason=f"lane branch {branch} {hint}")
    # #7598 fold: a run-movable branch is restored to its restore target, so that is where to recreate it.
    restore_to = state.restore_targets.get(branch, snapshot)
    hint = f"no longer exists; snapshot {snapshot}; recreate with `git branch {branch} {restore_to}` if you still need it"
    return BranchOutcome(
        branch, BranchOutcomeKind.NOT_RESTORED, snapshot, "", reason=f"branch {branch} {hint}", restored_to_sha=restore_to, cause=NotRestoredCause.MISSING
    )


@dataclass(frozen=True)
class _RunResidue:
    """The run's :class:`ResidueContext` plus the one exemption a rollback of THIS run is owed.

    A rollback undoes the run's own bookkeeping, so the Mission's own status log and snapshot
    (``status.events.jsonl`` / ``status.json``, regenerated from the events the rollback restores)
    are disposable in whatever checkout the rollback resets, under every topology. Everything else
    is the context's verdict, so another Mission's files, and every coordination-kind file of this
    Mission in a coordination worktree, still refuse (#5965 / #5966). Satisfies the
    ``ResidueClassifier`` protocol of ``git.ref_advance``; each checkout is judged by its own role.
    """

    context: ResidueContext

    def is_disposable(self, path: str) -> bool:
        # Classification is scoped to this Mission's directory names, so another Mission's log never matches.
        own_status = bool(is_status_state_path(path, mission_slug=self.context.mission_slug, mission_dir_names=self.context.mission_dir_names or None))
        return own_status or bool(self.context.is_disposable(path))

    def for_checkout(self, repo_root: Path, worktree: Path) -> _RunResidue:
        return _RunResidue(self.context.for_checkout(repo_root, worktree))


def _run_residue_context(repo_root: Path, state: ConsolidationState) -> _RunResidue | None:
    """The run's own residue context: its Mission slug and STORED topology, judged per checkout (#5966).

    Built once per rollback, not per branch. The ref-advance guard re-targets it at each checked-out
    worktree's own role, so another Mission's files are never residue. ``None`` when the Mission's
    metadata cannot be read: the callers then pass no exemption at all (the strictest answer), so an
    unreadable Mission can only make the rollback refuse a dirty checkout, never discard one.
    """
    try:
        return _RunResidue(ResidueContext.for_mission(repo_root, state.mission_slug, CheckoutRole.REPOSITORY_ROOT))
    except (FileNotFoundError, MissionMetaReadError, ValueError, OSError):
        return None


def _restore_one(
    repo_root: Path,
    branch: str,
    snapshot: str,
    restore_to: str,
    live: str,
    expected: str,
    *,
    adopted: bool,
    context: _RunResidue | None,
) -> BranchOutcome:
    try:
        restore_branch_ref(
            repo_root,
            branch,
            restore_to,
            expected_current_sha=expected,
            resync_checkouts=True,
            context=context,
        )
    except RefAdvanceDirtyWorktreeError as exc:
        return BranchOutcome(
            branch,
            BranchOutcomeKind.NOT_RESTORED,
            snapshot,
            live,
            expected,
            str(exc),
            cause=NotRestoredCause.DIRTY_CHECKOUT,
            blocked_checkout=str(exc.worktree_path),
        )
    except (RefRestoreError, RefAdvanceError) as exc:
        return BranchOutcome(branch, BranchOutcomeKind.NOT_RESTORED, snapshot, live, expected, str(exc), cause=NotRestoredCause.RESTORE_REFUSED)
    return BranchOutcome(branch, BranchOutcomeKind.RESTORED, snapshot, live, expected, restored_to_sha=restore_to, adopted_intent=adopted)


def _kept_if_released(state: ConsolidationState, refused: BranchOutcome) -> BranchOutcome:
    """A would-be NOT_RESTORED branch still at the SHA the operator released it at is KEPT_BY_OPERATOR (FR-008)."""
    if state.released_refs.get(refused.branch) != refused.observed_sha:
        return refused
    reason = state.release_reasons.get(refused.branch, "")
    return replace(refused, kind=BranchOutcomeKind.KEPT_BY_OPERATOR, expected_sha=None, reason=reason)


def _rollback_branch(repo_root: Path, state: ConsolidationState, branch: str, snapshot: str, context: _RunResidue | None) -> BranchOutcome:
    live = _live_tip(repo_root, branch)
    if live is None:
        return _missing_branch_outcome(state, branch, snapshot)
    restore_to = state.restore_targets.get(branch, snapshot)
    if live == restore_to:
        return BranchOutcome(branch, BranchOutcomeKind.ALREADY_AT_SNAPSHOT, snapshot, live)
    if branch in state.snapshot_lane_branches:
        return _rollback_lane(repo_root, state, branch, snapshot, restore_to, live, context)
    post = _effective_post(state, branch, live)
    if not rollback_would_restore(state, branch, live) or post is None:  # ``post is None`` only narrows the type
        reason = _UNRECORDED_MOVE_REASON if post is None else _MOVED_BY_OTHER_REASON
        moved = BranchOutcome(branch, BranchOutcomeKind.NOT_RESTORED, snapshot, live, post, reason, cause=NotRestoredCause.MOVED)
        return _kept_if_released(state, moved)
    adopted = post != state.post_mutation_refs.get(branch)
    return _restore_one(repo_root, branch, snapshot, restore_to, live, post, adopted=adopted, context=context)


def _own_lane_move(state: ConsolidationState, branch: str, restore_to: str) -> tuple[str, str] | None:
    """``(before, after)`` of this record's own auto-rebase move of ``branch``, recorded from ``restore_to``; else ``None``.

    The ONLY restore source for a lane (FR-009): ``post_mutation_refs`` never makes a lane restorable.
    A malformed entry (not exactly two non-empty SHAs) or one recorded from another tip (an earlier
    attempt's, whose snapshot was re-captured) is not this attempt's move (fail closed).

    ONE move per lane (squad-3 F4, a recorded residual of ADR 2026-09-19-1 Amendment 2026-11-26): a
    second auto-rebase of the same lane in one attempt is never restored. If the entry still holds the
    first move, the live tip is past its ``after`` (``LANE_MOVED_SINCE_AUTO_REBASE``); if it holds the
    second, its ``before`` is not the snapshot (report-only). Today's lane loop rebases a lane once per
    attempt; a multi-pass change must record a chain here first
    (``test_a_second_auto_rebase_of_one_lane_in_one_attempt_is_reported_not_restored``).
    """
    move = state.lane_rebase_moves.get(branch)
    if not isinstance(move, list) or len(move) != 2 or not all(isinstance(sha, str) and sha for sha in move):
        return None
    before, after = move
    if before != restore_to or before == after:
        return None
    return before, after


def _rollback_lane(
    repo_root: Path, state: ConsolidationState, branch: str, snapshot: str, restore_to: str, live: str, context: _RunResidue | None
) -> BranchOutcome:
    """FR-009: undo this run's own recorded auto-rebase move of a lane; every other lane move stays report-only."""
    move = _own_lane_move(state, branch, restore_to)
    if move is None:
        return BranchOutcome(branch, BranchOutcomeKind.UNCHANGED_BY_RUN, snapshot, live, reason=_LANE_REPORT_ONLY_REASON)
    before, after = move
    try:
        unverified = _unverified_move_reason(repo_root, branch, before, after)
    except (GitProbeError, auto_rebase_record.AutoRebaseRecordError) as exc:
        reason = f"{_MOVE_UNPROVEN_REASON}: {exc}"
        return BranchOutcome(branch, BranchOutcomeKind.NOT_RESTORED, snapshot, live, after, reason, cause=NotRestoredCause.RESTORE_REFUSED)
    if unverified is not None:
        return BranchOutcome(branch, BranchOutcomeKind.UNCHANGED_BY_RUN, snapshot, live, reason=f"{_LANE_REPORT_ONLY_REASON} ({unverified})")
    if live != after:
        return BranchOutcome(branch, BranchOutcomeKind.LANE_MOVED_SINCE_AUTO_REBASE, snapshot, live, after, _LANE_MOVED_REASON, restored_to_sha=before)
    # ``restore_branch_ref(..., resync_checkouts=True)`` dirty-checks and resyncs every checkout of the lane.
    outcome = _restore_one(repo_root, branch, snapshot, before, live, after, adopted=False, context=context)
    if outcome.kind is BranchOutcomeKind.RESTORED:
        outcome = _after_lane_restore(repo_root, state, outcome, before, after)
    return outcome


def _unverified_move_reason(repo_root: Path, branch: str, before: str, after: str) -> str | None:
    """Why the recorded move ``[before, after]`` is not provably this run's auto-rebase merge; ``None`` when it is.

    The record is state, not proof (review cycle 1): a stale or edited entry may name any commit. A lane
    is restorable only when ``after`` is a two-parent merge whose first parent is ``before`` AND the
    durable auto-rebase record (WP02) names it. Every other answer keeps the lane report-only.

    Raises:
        GitProbeError: the parents of ``after`` could not be read.
        AutoRebaseRecordError: the durable record could not be read.
    """
    parents = commit_parents(repo_root, after)
    if len(parents) != 2 or parents[0] != before:
        return f"{after[:12]} is not an auto-rebase merge of {before[:12]}"
    if not auto_rebase_record.is_recorded(repo_root, branch, after):
        return f"no auto-rebase record names {after[:12]}"
    return None


def _reset_work_tip(repo_root: Path, branch: str, before: str, after: str) -> bool:
    """Point the lane work-tip ref at ``before``, but only from a value this run wrote; ``False`` when it is not reset.

    The ref is the run's own when it is absent, still at the merge (``after``) or already at ``before``.
    Any other value was written by another actor since the merge, so it is left alone. The write is a
    compare-and-swap (``expected_old``, or ``create_only`` for an absent ref), never a blind overwrite.
    """
    ref = tip_ref(branch)
    probe = subprocess.run(["git", "rev-parse", "--verify", "--quiet", ref], cwd=str(repo_root), capture_output=True, text=True, check=False)
    current = probe.stdout.strip() if probe.returncode == 0 else None
    if current == before:
        return True
    if current is None:
        return bool(write_bookkeeping_ref(repo_root, ref, before, create_only=True))
    if current == after:
        return bool(write_bookkeeping_ref(repo_root, ref, before, expected_old=after))
    return False


def _after_lane_restore(repo_root: Path, state: ConsolidationState, outcome: BranchOutcome, before: str, after: str) -> BranchOutcome:
    """Reset the lane work-tip ref, delete the durable auto-rebase record and drop the spent entry.

    The branch IS restored, so a failed follow-up never turns the outcome into NOT_RESTORED; the
    residue is named in the outcome's reason. A left auto-rebase record is harmless: it names a merge
    no longer on the lane.
    """
    branch = outcome.branch
    residue: list[str] = []
    if not _reset_work_tip(repo_root, branch, before, after):
        residue.append(f"lane work-tip ref {tip_ref(branch)} not reset to {before[:12]}")
    if not auto_rebase_record.delete(repo_root, branch, after):
        residue.append(f"auto-rebase record {after[:12]} not deleted")
    state.lane_rebase_moves.pop(branch, None)
    if not residue:
        return outcome
    return replace(outcome, reason="restored; " + "; ".join(residue))


def _settle_outcomes(state: ConsolidationState, outcomes: Iterable[BranchOutcome]) -> None:
    """FR-003: settle every restored / already-at-target / kept branch; keep every NOT_RESTORED one unsettled.

    A settled branch's intent chain is dropped too: its proof is spent, and a
    stale chain must never adopt a later move by another actor.
    """
    movable = set(run_movable_branches(state))
    unsettled = _unsettled(state)
    for outcome in outcomes:
        if outcome.branch not in movable:
            continue
        if outcome.kind in _SETTLING_KINDS:
            unsettled.discard(outcome.branch)
            state.advance_intents.pop(outcome.branch, None)
        elif outcome.kind is BranchOutcomeKind.NOT_RESTORED:
            unsettled.add(outcome.branch)
    _set_unsettled(state, unsettled)


def _clear_bookkeeping(state: ConsolidationState, outcomes: Iterable[BranchOutcome]) -> None:
    """Reset per-attempt progress after a FULL restore; the snapshot and restore targets stay."""
    coord_ref = state.pre_mutation_coord_ref
    if any(o.branch == coord_ref and o.kind is BranchOutcomeKind.RESTORED for o in outcomes):
        state.pending_coord_reconcile = None
    state.mission_number_baked = False
    state.completed_wps = []
    state.clear_reconciliation_pass()
    state.post_mutation_refs = {}
    state.advance_intents = {}
    state.unsettled_refs = []
    state.released_refs = {}
    state.release_reasons = {}


def rebaseline_after_full_restore(state: ConsolidationState, outcomes: Iterable[BranchOutcome]) -> bool:
    """Drop the TRANSACTION geometry a FULL restore invalidated; keep only anchors that stay accurate (#6770).

    Called by the rollback door once the attempt is provably undone, and safe to call after
    :func:`_clear_bookkeeping` (it re-applies that per-attempt reset, so it owns the whole
    invariant itself rather than depending on the caller's order).

    What must go, and why. ``pre_mutation_target_sha`` is the reconciliation window base and the
    rollback CAS anchor; it describes the transaction that just ended, so a later attempt must
    re-derive it from the live target tip rather than inherit a tip that predates whatever lands
    on the target between attempts (the #5667 recurrence: those commits were re-flagged
    "un-attributable" and then restored over). The snapshot, the per-attempt restore targets, the
    recorded post tips and the settle/unsettle state all describe branches that are already back
    where they started; carrying them into the next attempt would let a later rollback restore to
    a tip two attempts old, and would wedge ``--abort`` (it restores a branch only while it still
    holds a tip this record recorded).

    What stays, and why — and the one alias that must not. On a COORDINATION topology
    ``pre_mutation_coord_sha`` / ``pre_mutation_coord_ref`` / ``pre_interrupt_lane_tips`` are the
    reconciliation CLAIM's authorship base (#5001 FOLD-4, #4982, #5051). They are still accurate
    after a full restore (the coordination branch is back at exactly the captured tip) and a
    resume that lost them would rebuild the claim from the live, possibly folded, tree and refuse
    a legitimate merge with an empty authorship set. On a LANES or SINGLE_BRANCH mission the
    status surface IS the target branch, so ``pre_mutation_coord_ref`` names the same ref as the
    target and those "anchors" are a second copy of the dead attempt's target tip: kept, they
    re-seed ``capture_pre_mutation_snapshot`` with the old tip over the freshly read live one,
    which is the stale-baseline hazard this function exists to remove, relocated into the coord
    field. So they are dropped whenever ``pre_mutation_coord_ref`` is unset or is the target.
    ``pre_interrupt_lane_tips`` go with them on those topologies: the H5 resume guard only applies
    while a coordination anchor exists, and a fresh claim re-captures the tips. On a coordination
    topology they are KEPT, because they are required: the H5 guard (``phase_claim.
    _refuse_unanchored_resume``) refuses a resume whose coordination anchor has no tip for a lane,
    and ``_resolve_pre_mutation_coord_sha`` returns the persisted anchor without re-capturing them.
    A lane is restored only from this run's own recorded auto-rebase move (FR-009); any other lane
    move during the failed attempt is report-only, and that is safe, since the per-lane CAS (``lane_tip_cas_ok``) accepts an equal, descendant or ancestor tip
    and refuses only true divergence (a rewritten lane), failing closed with the abort hint.

    A retarget record (#7692) stays too, re-marked ``committed=False``: the restore undid its
    ``meta.json`` commits, and the next run re-applies them. Its spent ``attestation_undo`` seed
    (review R2-a) is dropped.

    The record, its marker, its strategy/cleanup flags and its ``wp_order`` also stay: after a
    full restore there is nothing to resume, but the record is the Mission's own provenance
    trail, and this repository's contract is that ``--resume`` re-derives its anchors rather than
    refusing to exist.

    ``lane_rebase_moves`` keeps the entries of lanes the rollback did not restore
    (``LANE_MOVED_SINCE_AUTO_REBASE``, ``NOT_RESTORED``, ``LANE_MISSING``; FR-009): those lanes may still
    carry this run's merge. Such an outcome is never re-baselineable, so the executor's door never
    calls this then; the rule is defence in depth for any future caller.

    Idempotent, no I/O: returns ``True`` when something actually changed, so the caller decides
    whether a save (and an operator line) is needed.
    """
    outcomes = tuple(outcomes)
    kept_moves = _kept_lane_moves(state, outcomes)
    _clear_bookkeeping(state, outcomes)

    changed = False
    if state.pre_mutation_target_sha is not None:
        state.pre_mutation_target_sha = None
        changed = True
    if state.lane_rebase_moves != kept_moves:
        state.lane_rebase_moves = kept_moves
        changed = True
    for field_name in ("pre_mutation_refs", "restore_targets", "post_mutation_refs", "advance_intents", "released_refs", "release_reasons"):
        value = getattr(state, field_name)
        if value:
            setattr(state, field_name, {})
            changed = True
    for field_name in ("snapshot_lane_branches", "resume_seeded_refs", "unsettled_refs"):
        value = getattr(state, field_name)
        if value:
            setattr(state, field_name, [])
            changed = True
    if state.coord_window_sha is not None:
        state.coord_window_sha = None  # #8051: the attempt it described is undone; the next claim reads its own
        changed = True
    if _coord_anchor_is_the_target(state):
        for field_name, empty in (("pre_mutation_coord_sha", None), ("pre_mutation_coord_ref", None), ("pre_interrupt_lane_tips", {})):
            if getattr(state, field_name) != empty:
                setattr(state, field_name, empty)
                changed = True
    if state.clear_reconciliation_pass():
        changed = True
    # #7692 (squad A4): the restore undid the retarget's ``meta.json`` commits, but the operator's
    # retarget still stands. Keep the record with ``committed=False`` so a bare ``--resume`` or a
    # re-run re-applies it and is judged as a retarget (never dropped: that would strand it).
    if state.retarget is not None and state.retarget.get("committed") is not False:
        state.retarget["committed"] = False
        changed = True
    # Review R2-a: the restore undid the attestations this pre-claim undo seed named; it is spent.
    if state.retarget is not None and state.retarget.pop(_ATTESTATION_UNDO_KEY, None) is not None:
        changed = True
    return changed


def _kept_lane_moves(state: ConsolidationState, outcomes: Iterable[BranchOutcome]) -> dict[str, list[str]]:
    """The ``lane_rebase_moves`` entries of lanes the rollback did not restore (FR-009, T022)."""
    kept_lanes = {o.branch for o in outcomes if o.kind in _LANE_MOVE_KEPT_KINDS}
    return {branch: list(move) for branch, move in state.lane_rebase_moves.items() if branch in kept_lanes}


def _coord_anchor_is_the_target(state: ConsolidationState) -> bool:
    """True when the persisted coordination anchor names the TARGET ref itself (LANES / SINGLE_BRANCH).

    The status surface resolves to the coordination branch only under a coordination topology;
    otherwise it resolves to the target (``status_surface.status_surface_ref``), so
    ``pre_mutation_coord_sha`` is a second copy of the target's own transaction-start tip and must
    be dropped with it rather than re-seeding the next attempt's snapshot.
    """
    return state.pre_mutation_coord_ref is None or state.pre_mutation_coord_ref == state.target_branch


def _resync_kept_coord_checkout(repo_root: Path, state: ConsolidationState, outcomes: Iterable[BranchOutcome], context: _RunResidue | None) -> str | None:
    """Bring the checkout of a coordination branch the rollback left in place back to its tip (#5638).

    The bookkeeping byte-restore writes the pre-``done`` status bytes into the
    coordination worktree. A RESTORED coordination branch is resynced by its
    restore; one left in place (NOT_RESTORED, or kept by the operator) still
    carries the committed ``done``, so its checkout would stay dirty against its
    own HEAD and every later status write would refuse. Only toolchain residue
    is discarded; any other change refuses the resync and the checkout is left
    as found. The committed strand stays, recorded by the reconcile marker.

    Residue is decided by the run's own :class:`ResidueContext` (this Mission's slug
    and stored topology, judged against each checkout's own role). Its status log and
    snapshot are residue of THIS Mission, so an uncommitted status-log line (for
    example from an interrupted write) is reset with the rest: those bytes were
    already overwritten by the rollback's own byte-restore, so no operator-authored
    work is lost. Another Mission's files, and every coordination-kind file in a
    coordination worktree, are NOT residue and refuse the resync (#5966).

    Returns the reason the checkout was left as found, or ``None``.
    """
    coord_ref = state.pre_mutation_coord_ref
    if not coord_ref or not any(o.branch == coord_ref and o.kind in _COORD_KEPT_KINDS and o.observed_sha for o in outcomes):
        return None
    try:
        resync_checkouts_to_tip(repo_root, coord_ref, context=context)
    except (RefAdvanceDirtyWorktreeError, RefAdvanceError) as exc:
        return str(exc)
    return None


def _clear_landed_coordination_ref(repo_root: Path, state: ConsolidationState) -> str | None:
    """Delete the landed-coordination ref of this record's coordination branch; return the branch whose ref was kept.

    The ref exists only while its landing stands; a coordination anchor that names the target
    (LANES / SINGLE_BRANCH) has no such ref. ``None`` when nothing was left behind.
    """
    coord_ref = state.pre_mutation_coord_ref
    if not coord_ref or _coord_anchor_is_the_target(state):
        return None
    if clear_landed_coordination_ref(repo_root, coord_ref, target_branch=state.target_branch):
        return None
    return coord_ref.removeprefix("refs/heads/")


def rollback_to_snapshot(repo_root: Path, state: ConsolidationState, *, target_branch: str) -> RollbackReport:
    """Undo this attempt's mutation by CAS-restoring every snapshotted branch; persist the settle bookkeeping."""
    if not state.pre_mutation_refs:
        return RollbackReport(reason=_NO_SNAPSHOT_REASON)
    refused = _refusal(state, repo_root, target_branch)
    if refused is not None:
        return refused
    seeded = set(state.resume_seeded_refs)
    context = _run_residue_context(repo_root, state)
    outcomes = tuple(
        replace(outcome, resume_seeded=outcome.branch in seeded)
        for outcome in (_rollback_branch(repo_root, state, branch, snapshot, context) for branch, snapshot in state.pre_mutation_refs.items())
    )
    landed_ref_kept: str | None = None
    _settle_outcomes(state, outcomes)
    if any(o.branch == target_branch and o.kind is BranchOutcomeKind.RESTORED for o in outcomes):
        # F4: the target left the landing the PASS anchor verified; never keep a stale anchor.
        state.clear_reconciliation_pass()
        # #4041/#7491: nor a landed-coordination ref naming a tip whose landing was just undone.
        landed_ref_kept = _clear_landed_coordination_ref(repo_root, state)
    report = RollbackReport(
        outcomes=outcomes,
        coord_checkout_note=_resync_kept_coord_checkout(repo_root, state, outcomes, context),
        landed_ref_kept=landed_ref_kept,
    )
    if report.fully_restored:
        _clear_bookkeeping(state, outcomes)
    save_state(state, repo_root)
    return report
