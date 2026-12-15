"""Merge state persistence for resume capability.

Implements FR-013: per-mission merge state at the canonical runtime location
.kittify/runtime/merge/<mission_id>/state.json with lock support to prevent
concurrent merge operations.
"""

from __future__ import annotations

import json
import logging
import subprocess
from collections.abc import Iterable, Mapping
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from kernel.atomic import atomic_write
from kernel.clock import now_utc_iso
from kernel.errors import GuardedReadError
from kernel.guarded_read import read_guarded
from kernel.locks import LockNotAcquired, SyncMachineFileLock, anchored_lock_path
from specify_cli.consolidation.workspace import STATE_FILENAME, get_merge_runtime_dir, post_fix_marker_path

__all__ = [
    "MergeAmbiguousStateError",
    "MergeLockError",
    "ConsolidationStateReadError",
    "ConsolidationState",
    "STRAND_SHAS_KEY",
    "UNSETTLED_ALL",
    "marker_strand_shas",
    "reconciliation_passed_for_tip",
    "save_state",
    "load_state",
    "clear_state",
    "drop_post_fix_marker",
    "has_active_consolidation",
    "iter_pending_coord_reconcile_markers",
    "get_state_path",
    "acquire_merge_lock",
    "release_merge_lock",
    "release_merge_lock_if_owned",
    "read_merge_lock_owner",
    "is_merge_locked",
    "detect_git_merge_state",
    "abort_git_merge",
    "needs_number_assignment",
]

_STATE_FILE = STATE_FILENAME
_LOCK_FILE = "lock"
#: The OS advisory lock (#8097): held by the running consolidate for its whole run and released by the
#: kernel when that process exits, however it exits. ``_LOCK_FILE`` beside it only records who holds it.
_OS_LOCK_FILE = "run.lock"
_OS_LOCK_SUBDIRECTORY = "consolidate-merge"

_logger = logging.getLogger(__name__)

#: The keys a persisted ``retarget`` record must carry to be honoured (#7692).
_RETARGET_REQUIRED_KEYS = ("from", "to", "committed")


def _retarget_or_none(value: object) -> dict[str, Any] | None:
    """A persisted ``retarget`` record when well formed, else ``None`` with a logged warning (#7692).

    Well formed: a dict whose ``from`` / ``to`` are non-empty strings and whose ``committed`` is a
    bool. Anything else is never honoured (a half-read record must not retarget a run), so it loads
    as ``None``; the warning names what was dropped.
    """
    if value is None:
        return None
    if (
        isinstance(value, dict)
        and all(key in value for key in _RETARGET_REQUIRED_KEYS)
        and all(isinstance(value[key], str) and value[key] for key in ("from", "to"))
        and isinstance(value["committed"], bool)
    ):
        return dict(value)
    _logger.warning("Ignoring a malformed retarget record in the consolidation state: %r", value)
    return None


class MergeAmbiguousStateError(Exception):
    """Raised when multiple active merge states exist and no mission_id was given.

    Pass ``--mission <slug>`` (or ``--mission-id <id>``) to disambiguate.
    """

    def __init__(self, mission_ids: list[str]) -> None:
        self.mission_ids = mission_ids
        ids_formatted = "\n  ".join(mission_ids)
        super().__init__(f"Multiple active merge states found — pass --mission to disambiguate:\n  {ids_formatted}")


class ConsolidationStateReadError(GuardedReadError, RuntimeError):
    """Raised when a persisted merge ``state.json`` exists but cannot be decoded.

    Mission cli-error-surface-seam WP07/#4746: pre-fix, ``_load_state_file``
    silently collapsed ``(json.JSONDecodeError, TypeError, KeyError)`` into a
    ``None`` return — indistinguishable from "no merge in progress". That is
    a fail-open bug, not a benign presentation gap: a corrupt resumable-merge
    state silently masquerading as "nothing to resume" can lose in-progress
    merge bookkeeping. Never raised for a genuinely absent state file (D5) —
    that branch stays outside the guard.
    """


class MergeLockError(Exception):
    """Raised when a live consolidate holds the merge lock (#8097: only a running process can hold it)."""

    def __init__(self, mission_id: str, lock_path: Path, *, holder: str | None = None) -> None:
        self.mission_id = mission_id
        self.lock_path = lock_path
        self.holder = holder
        held_by = f"the consolidation of Mission {holder}" if holder else "another consolidation"
        super().__init__(
            f"{held_by} is running in this repository and holds the merge lock; only one consolidation runs at a time. "
            "Let it finish (or stop it), then run this command again. Nothing was changed."
        )


_REF_MAP_FIELDS = ("pre_mutation_refs", "post_mutation_refs", "restore_targets", "released_refs", "release_reasons", "dependency_ref_pins")


def _str_map_or_empty(value: object) -> dict[str, str]:
    """Return ``value`` when it is a ``dict[str, str]``; otherwise ``{}`` (fail closed)."""
    if isinstance(value, dict) and all(isinstance(k, str) and isinstance(v, str) for k, v in value.items()):
        return dict(value)
    return {}


_REF_LIST_FIELDS = ("snapshot_lane_branches", "resume_seeded_refs", "dependency_refs", "pre_landing_foreign_commits")


def _str_list_or_empty(value: object) -> list[str]:
    """Return ``value`` when it is a ``list[str]``; otherwise ``[]`` (fail closed)."""
    if isinstance(value, list) and all(isinstance(item, str) for item in value):
        return list(value)
    return []


#: ``unsettled_refs`` sentinel: a malformed list loads as "every run-movable
#: branch is unsettled" (fail closed); the rollback authority expands it.
UNSETTLED_ALL = "*"


def _unsettled_or_all(value: object) -> list[str]:
    """Return ``value`` when it is a ``list[str]``; otherwise ``[UNSETTLED_ALL]`` (fail closed)."""
    if isinstance(value, list) and all(isinstance(item, str) for item in value):
        return list(value)
    return [UNSETTLED_ALL]


def _intent_chains_or_empty(value: object) -> dict[str, list[str]]:
    """Return ``value`` when every entry is a ``str -> list[str]`` chain of >= 2 SHAs; otherwise ``{}`` (no proof)."""
    if not isinstance(value, dict):
        return {}
    chains: dict[str, list[str]] = {}
    for branch, chain in value.items():
        if not (isinstance(branch, str) and isinstance(chain, list) and len(chain) >= 2 and all(isinstance(sha, str) for sha in chain)):
            return {}
        chains[branch] = list(chain)
    return chains


#: Key under which a ``pending_coord_reconcile`` marker records the SHAs of the
#: strand's own status-log commits (#5572). Optional: a marker written before the
#: field existed has no such key and reads as ``None`` (see :func:`marker_strand_shas`).
STRAND_SHAS_KEY = "strand_shas"


def marker_strand_shas(marker: Mapping[str, Any] | None) -> list[str] | None:
    """The strand commit SHAs a marker recorded, or ``None`` when it recorded none (#5572).

    ``None`` means a legacy marker (it predates the field) or a malformed value;
    the heal treats both as "nothing was recorded" and refuses rather than guess
    which commits are the strand. An explicitly recorded empty list is returned
    as ``[]`` — recorded, but no commit.
    """
    if not marker:
        return None
    value = marker.get(STRAND_SHAS_KEY)
    if isinstance(value, list) and all(isinstance(item, str) for item in value):
        return list(value)
    return None


def reconciliation_passed_for_tip(state: ConsolidationState, current_target_sha: str) -> bool:
    """True when a reconciliation PASS was recorded for exactly this target tip."""
    return bool(current_target_sha) and state.reconciliation_passed_target_sha == current_target_sha


@dataclass
class ConsolidationState:
    """Persisted state for resumable merge operations."""

    mission_id: str  # Per-mission scoping (e.g. "057-feature-name")
    mission_slug: str  # Display alias for the feature
    target_branch: str
    wp_order: list[str]
    # #2711 FR-007: ADVISORY HINT ONLY. The authority for resume progress is the
    # durable event log (the committed coordination ref); this list is confirmed
    # against it in ``done_bookkeeping._reconcile_completed_wps_for_resume`` and a
    # stale entry (no durable ``done``) is dropped so the resume re-emits.
    completed_wps: list[str] = field(default_factory=list)
    current_wp: str | None = None
    has_pending_conflicts: bool = False
    strategy: str = "merge"  # "merge", "squash", or "rebase"
    workspace_path: str | None = None  # Absolute path to merge workspace
    started_at: str = field(default_factory=now_utc_iso)
    updated_at: str = field(default_factory=now_utc_iso)
    mission_number_baked: bool = False  # WP04 — set True once mission_number is committed
    push_requested: bool = False  # WP02 — True when --push was passed at merge start
    # Effective cleanup choices from the first attempt. None denotes a legacy
    # state that predates persisted retention.
    delete_branch: bool | None = None
    remove_worktree: bool | None = None
    # #2786 / #2367-B FR-004: durable coord-strand reconcile marker. A plain dict
    # (NOT a nested dataclass) because ``from_dict`` rehydrates JSON objects as
    # dicts and drops unknown keys — so pre-existing state files that predate this
    # field simply rehydrate to ``None`` with no migration. Keys (see data-model):
    # ``coord_ref``, ``captured_sha``, ``coord_worktree``, ``stranded_wp_ids``,
    # ``revert_error``, ``detected_at``, and (#5572, OPTIONAL — absent on a legacy
    # marker, read via :func:`marker_strand_shas`) ``strand_shas``: the strand's own
    # status-log commit SHAs, recorded when the marker is written.
    pending_coord_reconcile: dict[str, Any] | None = None
    # terminus-safety-invariant-01M2XFT7 FOLD-F2 (T021, FR-012): mirrors the
    # executor's transient ``_MergeRunState.skip_lanes`` (merge/executor.py)
    # so a genuinely-lanes.json-absent direct-on-target mission's
    # ``--skip-lanes``/``--no-lanes`` choice survives a ``merge --resume``.
    # Pre-fix a resume re-derives ``skip_lanes=False`` from CLI defaults and
    # ``require_lanes_json`` raises ``MissingLanesError`` mid-resume, which
    # reads as a regression on a mission that was never going to have a lanes
    # manifest. Round-trips through ``from_dict``'s known-fields filter
    # exactly like ``mission_number_baked`` — back-compat for state files
    # written before this field existed (absent key -> default ``False``).
    skip_lanes: bool = False
    # #6771: the external dependency refs the operator DECLARED for this transaction
    # (``consolidate --dependency-ref``), persisted so a ``--resume`` re-derives the same
    # reconciliation claim, and so the claim the interrupted run built is auditable. A ref
    # is only *recorded* here; it is verified (resolves, the mission branch reaches it, no
    # mission-spine commit in it) when the claim is built, and the sets it exempts are
    # emptied the moment a guard fails. Empty for every run that declared none.
    dependency_refs: list[str] = field(default_factory=list)
    # #6771: ``ref -> SHA`` each declared ref was verified against, written ONCE when the claim
    # is first built and never rewritten. The gate and a ``--resume`` verify THESE commits; a
    # name that now resolves elsewhere refuses (``DEPENDENCY_REF_MOVED``). Back-compat: a
    # record written before this field holds names only, so its refs are UNPINNED -- the next
    # claim build resolves and pins them (first use), exactly the pre-pin behaviour for that
    # one record. A malformed value loads as ``{}`` (unpinned), never as a pin.
    dependency_ref_pins: dict[str, str] = field(default_factory=dict)
    # terminus-merge-integrity-01M380R6 #5001 pre-merge FOLD-4: the target ref's
    # tip at TRANSACTION START (before any lane/mission->target advance) -- the
    # excluded/closed-world reconciliation window base AND the rollback CAS anchor.
    # Captured live ONCE on a fresh merge and persisted here, then re-read on
    # ``--resume`` instead of recaptured: a post-fix resume runs AFTER attempt-1
    # already advanced the target, so a live recapture would read the
    # already-advanced tip -- collapsing the excluded window to empty (false PASS)
    # and anchoring the rollback to the stale advanced tip. Round-trips through
    # ``from_dict``'s known-fields filter like ``skip_lanes`` (absent key ->
    # default ``None``).
    pre_mutation_target_sha: str | None = None
    # terminus-integrity-followups-01M393QR WP04 (WS2, FR-004, INV-2): the
    # coordination ref tip captured ONCE before the first mutation of the
    # interrupted run -- the coord-window twin of ``pre_mutation_target_sha``.
    # Read-persisted-first on resume (WP05 executor reseed): a resume derives
    # the reconciliation claim's ``coord_base`` from THIS value, never a live
    # ``_capture_coord_checkpoint`` (which already contains attempt-1's partial
    # consolidation and would collapse the approved-WP claim to empty -- a false
    # PASS). Round-trips through ``from_dict``'s known-fields filter like
    # ``pre_mutation_target_sha`` (absent key -> default ``None``); an absent
    # value on a resume that requires it ⇒ the executor REFUSEs (H4).
    pre_mutation_coord_sha: str | None = None
    pre_mutation_coord_ref: str | None = None
    # Per-lane branch tip (lane_id -> tip SHA) captured ONCE before the
    # interrupted run's consolidation. On resume each persisted tip is a CAS
    # expectation compared as a git OBJECT (see :func:`lane_tip_cas_ok`): the
    # live state must be the persisted commit, a descendant, or a strict
    # ancestor (behind-HEAD -- the #4982 window, which MUST NOT refuse); the
    # lane branch ref may be gone (already consolidated). Defaults to an empty
    # dict so a legacy state loads cleanly.
    pre_interrupt_lane_tips: dict[str, str] = field(default_factory=dict)
    # terminus-reconciliation-attribution-integrity-01M3D4RW WP02 (#5021 residual
    # 1, T008): the TARGET branch tip SHA at the exact moment the reconciliation
    # gate (``phase_gate._phase_reconcile_before_teardown``) recorded a PASS for a
    # squash merge. A compare-and-swap anchor, not a bare boolean: ``--resume``
    # short-circuits the content-axis re-verification ONLY when this persisted
    # SHA still equals the target branch's CURRENT tip (``run_state._resume_
    # reconciliation_already_passed``) -- anything that moved the target since
    # (a rollback, a further commit) falls through to the full gate, so a
    # genuinely-incomplete merge is never silently tolerated (R2 guard). Without
    # this, a resume interrupted mid-teardown (e.g. the lane branch already
    # deleted) rebuilds ``authored_blobs`` from an unresolvable lane range
    # (``_lane_first_parent_spine`` tolerates the ``GitProbeError`` into an EMPTY
    # spine) and the squash blob axis REFUSEs a legitimately-completed merge.
    # Round-trips through ``from_dict``'s known-fields filter like the other
    # anchors (absent key -> default ``None``).
    reconciliation_passed_target_sha: str | None = None
    # #7491 (Mission coord-closeout-leftovers): the coordination tip whose records
    # the verified landing covered -- ``run.coord_tip_after_projection`` at the
    # reconciliation PASS, advanced only where teardown proved a late window
    # landed. Written ONLY with the PASS anchor above and cleared/restored with
    # it (:meth:`clear_reconciliation_pass` / :meth:`restore_reconciliation_pass`),
    # so it never outlives the landing it describes. A ``--resume`` uses it as the
    # late-window base only behind ``landing_verified_for_resume`` plus an
    # ancestry check (``phase_teardown._verified_resume_base``). Absent in legacy
    # records -> ``None`` (the resume falls back to ``pre_mutation_coord_sha``).
    coord_tip_after_projection: str | None = None
    # #8051: the coordination tip the attempt that follows a full-restore re-baseline (#6770) started
    # at. ``pre_mutation_coord_sha`` above still holds the FAILED attempt's tip, which the claim needs;
    # the coordination windows of the new attempt, and of a ``--resume`` of it, count from here, so the
    # rework committed between the attempts is not judged as a late change. Written by the claim phase
    # while the new attempt has no snapshot yet (re-read on every such claim, so a claim-time refusal
    # does not freeze it), cleared by the next re-baseline. ``None`` on every other record.
    coord_window_sha: str | None = None
    # consolidation-claim-rollback-integrity-01M3PD1T WP02 (#5318/#5332): the
    # single pre-mutation snapshot (short branch name -> sha), written ONCE by
    # ``consolidation.rollback.capture_pre_mutation_snapshot`` and never
    # recaptured; ``post_mutation_refs`` holds the tips THIS attempt produced
    # (the compare-and-swap expected value of a rollback); ``restore_targets``
    # is the per-attempt restore commit (``rollback.begin_attempt``). Malformed
    # values load as ``{}`` (fail closed: "no snapshot"), never coerced.
    pre_mutation_refs: dict[str, str] = field(default_factory=dict)
    post_mutation_refs: dict[str, str] = field(default_factory=dict)
    restore_targets: dict[str, str] = field(default_factory=dict)
    # Slice-10 folds (F1/F2): ``snapshot_lane_branches`` names the snapshotted
    # branches that are LANE branches -- report-only (consolidation does not
    # move them; any move is another actor's). Absent in older records -> ``[]``;
    # a malformed value loads as ``[]`` (fail closed: every branch run-movable).
    snapshot_lane_branches: list[str] = field(default_factory=list)
    # Slice-10 F8: snapshot entries captured LIVE when an older record (one with
    # no snapshot) was RESUMED -- not pre-consolidation commits, so the rollback
    # report words them as "snapshot taken when this record was resumed".
    # Absent in older records -> ``[]``.
    resume_seeded_refs: list[str] = field(default_factory=list)
    # rollback-anchor-authority (#5686): run-movable branches this record's run
    # may have left with unrestored, unverified moves. ``rollback.begin_attempt``
    # marks every run-movable branch; a RESTORED / ALREADY_AT_SNAPSHOT /
    # KEPT_BY_OPERATOR rollback outcome (or, for the target, a reconciliation
    # PASS) settles it. A move on an unsettled branch that the record cannot
    # explain is never re-anchored. Absent in older records -> ``[]`` (nothing
    # unsettled); a malformed value loads as ``[UNSETTLED_ALL]`` (fail closed:
    # every run-movable branch unsettled).
    unsettled_refs: list[str] = field(default_factory=list)
    # #5686 FR-006: per-branch advance intent chains ``[base, new1, new2, ...]``,
    # persisted before each compare-and-swap advance inside the span
    # (``rollback.note_advance_intent``). A live tip in the chain counts as this
    # run's post tip only when the base is the tip the record expected. Absent or
    # malformed -> ``{}`` (fail closed: no proof).
    advance_intents: dict[str, list[str]] = field(default_factory=dict)
    # #7300 containment (#7935): the commits another writer landed on the coordination branch between
    # ``pre_mutation_coord_sha`` and the landing tip, computed by a first run's gate (only it knows which
    # pre-landing commits were its own) and persisted with the PASS anchor, so a resume's teardown judges
    # them too. Absent in older records, or malformed -> ``[]``.
    pre_landing_foreign_commits: list[str] = field(default_factory=list)
    # #5686 FR-008: ``consolidate --abort --release-branch`` releases. Branch ->
    # live SHA at release time (the release binds to it) and branch -> operator
    # reason. Absent or malformed -> ``{}``.
    released_refs: dict[str, str] = field(default_factory=dict)
    release_reasons: dict[str, str] = field(default_factory=dict)
    # S5 FR-035 (#7280): set, and saved, right before the first lane leg of the cleanup that
    # follows a verified landing. A ``--resume`` after a kill inside that cleanup then goes
    # straight back to cleanup (``run_state.landing_verified_for_resume``) instead of re-running
    # the gate against lane branches it already deleted. Additive, read with a default; the
    # record is cleared at the end of the run, so it is never carried across ``--abort``.
    cleanup_started: bool = False
    # #6736 / FR-009: lane branch -> ``[before, after]``, the lane's claim-validated tip and its tip
    # after this run's own auto-rebase merge. Written by ``phase_advance`` after EVERY lane
    # consolidation attempt (WP07), only when the lane moved by exactly that merge
    # (``lane_cleanup.own_auto_rebase_move``), and saved. Two readers: lane cleanup follows a move
    # only from the snapshot tip it starts from (``lane_cleanup.cleanup_expected_tips``), and the
    # rollback (``rollback._rollback_lane``) restores ``after -> before`` under compare-and-swap and
    # drops the entry; the entry of a lane reported ``LANE_MOVED_SINCE_AUTO_REBASE`` (or not
    # restored) is kept. Absent or malformed -> ``{}`` (fail closed: the cleanup expects the
    # snapshot tip and keeps a moved lane; the rollback restores no lane without a well-formed record).
    lane_rebase_moves: dict[str, list[str]] = field(default_factory=dict)
    # #7692: ``consolidate --target <b> --retarget``. ``{"from", "to", "actor", "at", "reason",
    # "committed"}``: written with ``committed=False`` on a fresh retarget run (before the claim),
    # set to ``committed=True`` by ``phase_advance._phase_retarget_record`` right after it commits
    # the rewritten ``meta.json``; a full-restore re-baseline keeps it with ``committed=False``, and
    # ``--abort`` clears the whole record. Absent in older records -> ``None``; a malformed value
    # loads as ``None`` (never honoured) with a logged warning.
    retarget: dict[str, Any] | None = None

    def retarget_pair(self) -> tuple[str, str] | None:
        """``(from, to)`` of the persisted retarget, else ``None`` (#7692)."""
        if self.retarget is None:
            return None
        return str(self.retarget["from"]), str(self.retarget["to"])

    def to_dict(self) -> dict[str, Any]:
        """Convert to JSON-serializable dict."""
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ConsolidationState:
        """Create from dict (loaded JSON).

        Backward-compatible: older state files that predate the
        ``mission_number_baked`` field (added in WP04) load with the safe
        default of ``False`` so that resume correctly re-enters the
        idempotency check rather than blindly skipping it.
        """
        known_fields = {f.name for f in cls.__dataclass_fields__.values()}
        filtered = {k: v for k, v in data.items() if k in known_fields}
        for name in _REF_MAP_FIELDS:
            if name in filtered:
                filtered[name] = _str_map_or_empty(filtered[name])
        for name in _REF_LIST_FIELDS:
            if name in filtered:
                filtered[name] = _str_list_or_empty(filtered[name])
        if "unsettled_refs" in filtered:
            filtered["unsettled_refs"] = _unsettled_or_all(filtered["unsettled_refs"])
        if "advance_intents" in filtered:
            filtered["advance_intents"] = _intent_chains_or_empty(filtered["advance_intents"])
        if "lane_rebase_moves" in filtered:
            filtered["lane_rebase_moves"] = _intent_chains_or_empty(filtered["lane_rebase_moves"])
        if "cleanup_started" in filtered:
            filtered["cleanup_started"] = filtered["cleanup_started"] is True  # never truthiness-coerced
        if "retarget" in filtered:
            filtered["retarget"] = _retarget_or_none(filtered["retarget"])
        return cls(**filtered)

    @property
    def remaining_wps(self) -> list[str]:
        """WPs not yet merged."""
        completed_set = set(self.completed_wps)
        return [wp for wp in self.wp_order if wp not in completed_set]

    @property
    def progress_percent(self) -> float:
        """Completion percentage."""
        if not self.wp_order:
            return 0.0
        return len(self.completed_wps) / len(self.wp_order) * 100

    def mark_wp_complete(self, wp_id: str) -> None:
        """Mark a WP as successfully merged."""
        if wp_id not in self.completed_wps:
            self.completed_wps.append(wp_id)
        self.current_wp = None
        self.has_pending_conflicts = False
        self.updated_at = now_utc_iso()

    def set_current_wp(self, wp_id: str) -> None:
        """Set the currently-merging WP."""
        self.current_wp = wp_id
        self.updated_at = now_utc_iso()

    def set_pending_conflicts(self, has_conflicts: bool = True) -> None:
        """Mark that there are pending conflicts to resolve."""
        self.has_pending_conflicts = has_conflicts
        self.updated_at = now_utc_iso()

    def clear_reconciliation_pass(self) -> bool:
        """Drop the reconciliation PASS anchor (#5021) and its coordination tip (#7491); return whether anything changed.

        The one clear door for ``reconciliation_passed_target_sha`` and the
        ``coord_tip_after_projection`` paired with it, so the two are always
        cleared together. A pure field mutator: it neither persists the record
        nor touches git.
        """
        return self.restore_reconciliation_pass(None)

    def record_reconciliation_pass(self, anchor: str, coord_tip: str | None) -> bool:
        """Record a verified landing: the PASS anchor (#5021) and the coordination tip the merge projected (#7491), in one write.

        A pure field mutator (the caller persists); returns whether either changed.
        """
        if not anchor:
            raise ValueError("a reconciliation PASS anchor must name a target tip")
        return self.restore_reconciliation_pass(anchor, coord_tip)

    def advance_pass_anchor(self, commit_sha: str) -> bool:
        """Move a recorded PASS anchor to *commit_sha*, a target commit this run made on top of it; ``False`` when none is recorded."""
        if not self.reconciliation_passed_target_sha or not commit_sha:
            return False
        self.reconciliation_passed_target_sha = commit_sha
        return True

    def advance_proven_coordination_tip(self, proven_tip: str) -> bool:
        """Move the recorded coordination tip to *proven_tip*; only beside a PASS anchor, and ``False`` when it is already that tip."""
        if not self.reconciliation_passed_target_sha or self.coord_tip_after_projection == proven_tip:
            return False
        self.coord_tip_after_projection = proven_tip
        return True

    def reconciliation_pass_pair(self) -> tuple[str | None, str | None]:
        """The PASS anchor and its coordination tip, as :meth:`restore_reconciliation_pass` takes them back."""
        return self.reconciliation_passed_target_sha, self.coord_tip_after_projection

    def restore_reconciliation_pass(self, anchor: str | None, coord_tip: str | None = None) -> bool:
        """Set the reconciliation PASS anchor (#5021) and its coordination tip (#7491) back; return whether either changed.

        The one restore door for the pair (``None`` clears the anchor; a tip
        without an anchor is never kept, since it is only sound beside a verified
        landing). A pure field mutator: the caller persists the record when this
        returns ``True``.
        """
        tip = coord_tip if anchor is not None else None
        if anchor is None and self.pre_landing_foreign_commits:
            # #7935: the foreign pre-landing commits are listed with the PASS anchor, so they go with it.
            self.pre_landing_foreign_commits = []
            changed = True
        else:
            changed = False
        if (self.reconciliation_passed_target_sha, self.coord_tip_after_projection) == (anchor, tip):
            return changed
        self.reconciliation_passed_target_sha = anchor
        self.coord_tip_after_projection = tip
        return True


def get_state_path(repo_root: Path, mission_id: str | None = None) -> Path:
    """Return the path to the merge state file.

    When mission_id is provided (new canonical location):
        .kittify/runtime/merge/<mission_id>/state.json

    When mission_id is None (legacy compatibility, deprecated):
        .kittify/merge-state.json
    """
    if mission_id is not None:
        state_path: Path = get_merge_runtime_dir(mission_id, repo_root) / _STATE_FILE
        return state_path
    # Legacy path — only used by the CLI's --abort/--resume handlers
    return repo_root / ".kittify" / "merge-state.json"


def save_state(state: ConsolidationState, repo_root: Path) -> None:
    """Persist merge state to .kittify/runtime/merge/<mission_id>/state.json.

    Args:
        state: ConsolidationState to persist (must have mission_id set)
        repo_root: Repository root path
    """
    state_path = get_state_path(repo_root, state.mission_id)
    state.updated_at = now_utc_iso()
    # NFR-001: serialize first, then temp file + rename, so a kill or a
    # serialization error leaves either the previous or the new record intact.
    atomic_write(state_path, json.dumps(state.to_dict(), indent=2), mkdir=True)


def load_state(repo_root: Path, mission_id: str | None = None) -> ConsolidationState | None:
    """Load merge state from the canonical runtime location.

    Args:
        repo_root: Repository root path
        mission_id: If given, load from the per-mission path; otherwise scan
                    for active state files under .kittify/runtime/merge/.
                    When exactly one active state is found it is returned.
                    When multiple active states are found,
                    :class:`MergeAmbiguousStateError` is raised — callers must
                    pass ``mission_id`` to disambiguate.

    Returns:
        ConsolidationState if found and valid, None otherwise

    Raises:
        MergeAmbiguousStateError: When multiple active merge states exist and
            no ``mission_id`` was provided.
        ConsolidationStateReadError: When ``mission_id`` is given and that mission's
            ``state.json`` exists but cannot be decoded (fail-closed; never
            raised for a missing file). The no-``mission_id`` scan below
            deliberately does NOT raise this — see its own note.
    """
    if mission_id is not None:
        return _load_state_file(get_state_path(repo_root, mission_id))

    # Scan for all active state files
    runtime_merge_dir = repo_root / ".kittify" / "runtime" / "merge"
    if not runtime_merge_dir.exists():
        return None

    active_states: list[ConsolidationState] = []
    for candidate in sorted(runtime_merge_dir.iterdir()):
        state_file = candidate / _STATE_FILE
        # A corrupt state file for ONE mission must not block resolving an
        # active merge for another (this scan enumerates every mission's
        # runtime dir, unlike the single-mission path above) -- skip it
        # rather than propagating ConsolidationStateReadError. The caller passing an
        # explicit mission_id (the fail-closed path) still sees the error.
        try:
            state = _load_state_file(state_file)
        except ConsolidationStateReadError:
            continue
        if state is not None:
            active_states.append(state)

    if len(active_states) == 0:
        return None
    if len(active_states) == 1:
        return active_states[0]

    # Multiple active merge states: require caller to disambiguate
    raise MergeAmbiguousStateError([s.mission_id for s in active_states])


def _parse_merge_state(content: bytes | str) -> ConsolidationState:
    """Decode already-read *content* into a :class:`ConsolidationState`."""
    text = content.decode("utf-8") if isinstance(content, bytes) else content
    data = json.loads(text)
    return ConsolidationState.from_dict(data)


def _load_state_file(state_path: Path) -> ConsolidationState | None:
    """Load and parse a single state JSON file.

    Returns:
        ``None`` when *state_path* does not exist. Never ``None`` for a
        present-but-corrupt file (D5) — that raises :class:`ConsolidationStateReadError`.

    Raises:
        ConsolidationStateReadError: when *state_path* exists but cannot be decoded
            (non-UTF-8 bytes, malformed JSON, or a schema mismatch).
    """
    if not state_path.exists():
        return None
    return read_guarded(
        state_path,
        _parse_merge_state,
        errors=(json.JSONDecodeError, TypeError, KeyError),
        error_cls=ConsolidationStateReadError,
    )


def clear_state(repo_root: Path, mission_id: str | None = None) -> bool:
    """Remove a merge transaction record: ``state.json`` and its reconciliation marker.

    The FR-012 marker is created with a fresh ``state.json`` and must never
    outlive it (#5111): a leftover marker would vouch for a later, unrelated
    state, and a marker-less state is refused as pre-fix. Clearing both here
    makes ``--abort``, the pre-mutation refusal clear, and finalize consistent
    by construction -- ``clear_state`` is the ONLY owner of clearing the whole
    record. The one marker-only removal (a legacy-migration provenance strip)
    goes through :func:`drop_post_fix_marker` in this module, never a direct
    unlink elsewhere.

    Args:
        repo_root: Repository root path
        mission_id: If given, clear only that mission's state.

    Returns:
        True if a state file was removed, False if it didn't exist (an orphan
        marker is still removed, but does not count as cleared state)
    """
    if mission_id is not None:
        state_path = get_state_path(repo_root, mission_id)
        cleared = state_path.exists()
        # Mirror creation (marker, then state): delete the state FIRST, so a hard
        # kill between the two unlinks leaves a harmless orphan marker -- never a
        # marker-less state the next run would refuse as pre-fix.
        state_path.unlink(missing_ok=True)
        post_fix_marker_path(mission_id, repo_root).unlink(missing_ok=True)
        return cleared

    # Clear the first active state found
    runtime_merge_dir = repo_root / ".kittify" / "runtime" / "merge"
    if runtime_merge_dir.exists():
        for candidate in sorted(runtime_merge_dir.iterdir()):
            state_file = candidate / _STATE_FILE
            if state_file.exists():
                state_file.unlink()
                post_fix_marker_path(candidate.name, repo_root).unlink(missing_ok=True)
                return True

    return False


def drop_post_fix_marker(repo_root: Path, mission_id: str) -> None:
    """Remove only *mission_id*'s reconciliation marker, leaving any state in place.

    For the legacy-migration provenance strip (#5111): a migrated state is
    pre-fix and must stay marker-less, so an orphan marker already in the
    canonical dir must not vouch for it. Every full-record clear goes through
    :func:`clear_state` instead.
    """
    post_fix_marker_path(mission_id, repo_root).unlink(missing_ok=True)


def has_active_consolidation(repo_root: Path, mission_id: str | None = None) -> bool:
    """Check if there is an active merge state with remaining WPs.

    Args:
        repo_root: Repository root path
        mission_id: If given, check only that mission's state.
    """
    state = load_state(repo_root, mission_id)
    if state is None:
        return False
    return len(state.remaining_wps) > 0


def iter_pending_coord_reconcile_markers(repo_root: Path) -> Iterable[ConsolidationState]:
    """Yield every persisted merge state that carries a ``pending_coord_reconcile`` marker.

    The coordination doctor (#2786 / #2367-B WP04) must enumerate stranded-coord
    markers across ALL active missions, but :func:`load_state` with
    ``mission_id=None`` **raises** :class:`MergeAmbiguousStateError` as soon as two
    or more active states exist — so it cannot be used to enumerate. This iterator
    is the enumeration seam: ``state.py`` owns the runtime-path shape
    (``.kittify/runtime/merge/*/state.json``), so the doctor consumes this rather
    than re-implementing the scan (which would be a second path authority /
    DIR-044 breach).

    States whose ``pending_coord_reconcile`` is ``None`` (the common, coherent
    case) and unparseable state files are skipped. Yields in deterministic
    ``mission_id``-directory sort order.

    Args:
        repo_root: Repository root path.

    Yields:
        Each :class:`ConsolidationState` carrying a non-``None`` ``pending_coord_reconcile``.
    """
    runtime_merge_dir = repo_root / ".kittify" / "runtime" / "merge"
    if not runtime_merge_dir.exists():
        return
    for candidate in sorted(runtime_merge_dir.iterdir()):
        try:
            state = _load_state_file(candidate / _STATE_FILE)
        except ConsolidationStateReadError:
            # Documented "unparseable state files are skipped" contract
            # (docstring above) -- a corrupt state for one mission must not
            # abort the safety-net scan across every other mission.
            continue
        if state is not None and state.pending_coord_reconcile is not None:
            yield state


# ---------------------------------------------------------------------------
# Lock management
# ---------------------------------------------------------------------------


#: The OS locks this process holds, by lock key and repository: released by :func:`release_merge_lock`,
#: and by the kernel when the process dies (#8097).
_HELD_LOCKS: dict[tuple[str, str], SyncMachineFileLock] = {}


def _lock_key(mission_id: str, repo_root: Path) -> tuple[str, str]:
    return (mission_id, str(repo_root.resolve()))


def _git_common_dir(repo_root: Path) -> Path | None:
    probe = subprocess.run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"], cwd=str(repo_root), capture_output=True, text=True, check=False)
    return Path(probe.stdout.strip()) if probe.returncode == 0 and probe.stdout.strip() else None


def _os_lock_path(mission_id: str, repo_root: Path) -> Path:
    """The lock-only file: under the git common dir's ``spec-kitty-locks/`` (never in the checkout, shared by every
    worktree), keyed on the merge runtime directory; beside that directory only outside a git repository."""
    runtime = get_merge_runtime_dir(mission_id, repo_root)
    common = _git_common_dir(repo_root)
    if common is None:
        return runtime / _OS_LOCK_FILE
    return anchored_lock_path(runtime, common_dir=common, subdirectory=_OS_LOCK_SUBDIRECTORY)


def _held_by_a_live_process(mission_id: str, repo_root: Path) -> bool:
    """``True`` when a running process, this one included, holds the OS lock (one non-blocking probe)."""
    if _lock_key(mission_id, repo_root) in _HELD_LOCKS:
        return True
    probe = SyncMachineFileLock(_os_lock_path(mission_id, repo_root))
    try:
        probe.__enter__()
    except LockNotAcquired:
        return True
    probe.__exit__(None, None, None)
    return False


def acquire_merge_lock(mission_id: str, repo_root: Path, *, owner_token: str | None = None) -> bool:
    """Take the merge lock for the rest of this process's run; ``False`` when a live process holds it.

    #8097: the lock is an OS advisory lock (:class:`kernel.locks.SyncMachineFileLock`, ``flock`` on
    POSIX, ``msvcrt.locking`` on Windows) on a lock-only file, held until :func:`release_merge_lock`
    or until this process exits, however it exits: a consolidate killed by ``SIGKILL``, an OOM kill
    or a crash leaves nothing that blocks the next run, while a live run (of any Mission) still
    excludes every other. The old exclusive-create file could not tell a dead run from a live one,
    so a killed run blocked ``--resume`` until someone deleted the file by hand.

    The ``lock`` file beside it records the holder: ``owner_token`` (the acquiring merge's
    ``merge-state-id``, the canonical Mission id, WP09) and the time. It is written after the OS lock
    is held and only describes it; a leftover copy from a dead run is overwritten, never trusted.

    Args:
        mission_id: Lock key (mission id, or the shared ``__global_merge__`` key).
        repo_root: Repository root path.
        owner_token: The acquiring merge's ``merge-state-id`` (``None`` records no owner).

    Returns:
        ``True`` when this process now holds the lock (also when it already did), ``False`` when
        another live process holds it.
    """
    key = _lock_key(mission_id, repo_root)
    if key in _HELD_LOCKS:
        return True
    lock = SyncMachineFileLock(_os_lock_path(mission_id, repo_root))
    try:
        lock.__enter__()
    except LockNotAcquired:
        return False
    _HELD_LOCKS[key] = lock
    try:
        get_merge_runtime_dir(mission_id, repo_root).mkdir(parents=True, exist_ok=True)
        atomic_write(get_merge_runtime_dir(mission_id, repo_root) / _LOCK_FILE, json.dumps({"owner_token": owner_token, "acquired_at": now_utc_iso()}))
    except BaseException:
        release_merge_lock(mission_id, repo_root)
        raise
    return True


def read_merge_lock_owner(mission_id: str, repo_root: Path) -> str | None:
    """Return the ``owner_token`` recorded in a merge lock, or ``None``.

    ``None`` is returned when the lock is absent, unreadable, or carries a
    legacy (pre-WP09) bare-timestamp body with no ``owner_token`` — an unowned
    lock whose ownership cannot be proven. The record says who took the lock last; whether that
    run is still alive is :func:`merge_lock_held`'s question.
    """
    lock_path = get_merge_runtime_dir(mission_id, repo_root) / _LOCK_FILE
    try:
        raw = lock_path.read_text(encoding="utf-8")
    except OSError:
        return None
    try:
        body = json.loads(raw)
    except (ValueError, TypeError):
        return None
    if isinstance(body, dict):
        token = body.get("owner_token")
        if isinstance(token, str) and token:
            return token
    return None


def merge_lock_held(mission_id: str, repo_root: Path) -> bool:
    """``True`` while a running process (this one included) holds the merge lock (#8097)."""
    return _held_by_a_live_process(mission_id, repo_root)


def release_merge_lock_if_owned(mission_id: str, repo_root: Path, *, owner_token: str | None) -> str:
    """Release a merge lock ONLY when no other running process holds it (WP09, #4996; #8097).

    * ``released_owned`` — this process holds the lock (it took it for this abort or run): released.
    * ``released_stale`` — no running process holds it; the holder record a dead run left behind is
      removed. Liveness is the OS lock's, never the record's: a killed run of this Mission or of
      another one, and a legacy record, are all stale once their process is gone.
    * ``left_live`` — another running process holds it, whatever Mission it names: left untouched.
    * ``absent`` — no lock and no record.

    Args:
        mission_id: Lock key (e.g. the shared ``__global_merge__`` key).
        repo_root: Repository root path.
        owner_token: The aborting invocation's ``merge-state-id``; kept for the callers, the
            OS lock alone decides.
    """
    del owner_token  # the OS lock proves liveness; a token cannot (#8097)
    record = get_merge_runtime_dir(mission_id, repo_root) / _LOCK_FILE
    if _lock_key(mission_id, repo_root) in _HELD_LOCKS:
        release_merge_lock(mission_id, repo_root)
        return "released_owned"
    if _held_by_a_live_process(mission_id, repo_root):
        return "left_live"
    if not record.exists():
        return "absent"
    record.unlink(missing_ok=True)
    return "released_stale"


def release_merge_lock(mission_id: str, repo_root: Path) -> None:
    """Release the merge lock this process holds and remove its holder record.

    Used by the merge executor for the lock it took (the happy-path ``finally``). A lock this
    process does not hold is left alone, so a live run elsewhere keeps it; a dead run's record is
    removed by :func:`release_merge_lock_if_owned`.

    Args:
        mission_id: Mission/feature slug identifier
        repo_root: Repository root path
    """
    lock = _HELD_LOCKS.pop(_lock_key(mission_id, repo_root), None)
    if lock is None:
        return
    try:
        (get_merge_runtime_dir(mission_id, repo_root) / _LOCK_FILE).unlink(missing_ok=True)
    finally:
        lock.__exit__(None, None, None)


def is_merge_locked(mission_id: str, repo_root: Path) -> bool:
    """Check whether a running consolidate holds the merge lock for the given key (#8097).

    Args:
        mission_id: Mission/feature slug identifier
        repo_root: Repository root path
    """
    return merge_lock_held(mission_id, repo_root)


# ---------------------------------------------------------------------------
# Git merge state helpers (unchanged from original)
# ---------------------------------------------------------------------------


def needs_number_assignment(feature_dir: Path) -> bool:
    """Return True if the mission's ``meta.json`` lacks an integer ``mission_number``.

    The merge-time number-assignment gate (FR-044, WP10/T051): a mission needs
    a number assigned when its ``meta.json`` carries ``mission_number: null``.
    Any non-null value -- including legacy string forms like ``"042"`` -- is
    treated as already assigned because the mission_metadata loader coerces
    string forms to ``int`` at read time.

    Args:
        feature_dir: Path to the mission's ``kitty-specs/<slug>/`` directory.

    Returns:
        ``True`` if ``mission_number`` resolves to ``None``; ``False`` if it
        resolves to any integer (including ``0``).  Returns ``False`` if the
        ``meta.json`` file is missing -- there is nothing to assign into.
    """
    # Imported lazily to avoid a circular import (mission_metadata may import
    # nothing in this module today, but the merge package wires into many
    # higher-level subsystems and we want to keep the import surface tight).
    from specify_cli.mission_metadata import resolve_mission_identity

    if not (feature_dir / "meta.json").exists():
        return False

    identity = resolve_mission_identity(feature_dir)
    return identity.mission_number is None


def detect_git_merge_state(repo_root: Path) -> bool:
    """Check if git has an active merge in progress via MERGE_HEAD."""
    result = subprocess.run(
        ["git", "rev-parse", "-q", "--verify", "MERGE_HEAD"],
        cwd=str(repo_root),
        capture_output=True,
        check=False,
    )
    return result.returncode == 0


def abort_git_merge(repo_root: Path) -> bool:
    """Abort an in-progress git merge in a spec-kitty-owned merge workspace.

    Despite the parameter name (kept for backward compatibility with existing
    call sites and test monkeypatches), the path is NOT the operator's
    repository root: it is a scoped worktree the tool created (the persisted
    per-mission merge workspace at ``.kittify/runtime/merge/<mission_id>/workspace/``
    or an ephemeral lane-consolidation tmp worktree). The abort runs through
    :func:`specify_cli.consolidation.workspace.abort_scratch_merge`, i.e. the
    destructive-op guard with a tool-owned context (#5965 / #5966).

    #4754: callers MUST NOT invoke this with the operator's own repository
    root unless they have already confirmed active spec-kitty consolidate state
    exists for that root. The merge pipeline runs ``git merge`` exclusively
    inside spec-kitty-owned worktrees -- never directly against a repository's
    primary checkout. A ``MERGE_HEAD`` found in an operator's primary checkout
    is always THEIR OWN in-progress merge and must never be touched. See
    ``cli.commands.merge._dispatch_abort`` for the gated, workspace-scoped call
    site.

    Returns:
        True if merge was aborted, False if no merge was in progress
    """
    if not detect_git_merge_state(repo_root):
        return False

    from specify_cli.consolidation.workspace import abort_scratch_merge  # deferred: workspace imports this module

    return bool(abort_scratch_merge(repo_root))


# ---------------------------------------------------------------------------
# Lane-tip compare-and-swap (WP04 — WS2 resume fidelity, FR-004)
# ---------------------------------------------------------------------------


def _commit_object_exists(repo: Path, sha: str) -> bool:
    """Return True if *sha* resolves to a commit object in *repo*.

    Resolves the persisted SHA as a git OBJECT, never a branch ref — a
    already-consolidated lane's branch may be gone while its commit still lives
    in history.
    """
    result = subprocess.run(
        ["git", "rev-parse", "--verify", "--quiet", f"{sha}^{{commit}}"],
        cwd=str(repo),
        capture_output=True,
        check=False,
    )
    return result.returncode == 0


def _resolve_branch_tip(repo: Path, lane_id: str) -> str | None:
    """Return the commit SHA at ``refs/heads/<lane_id>`` or ``None`` if absent."""
    result = subprocess.run(
        ["git", "rev-parse", "--verify", "--quiet", f"refs/heads/{lane_id}^{{commit}}"],
        cwd=str(repo),
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        return None
    return result.stdout.strip() or None


def _is_ancestor(repo: Path, ancestor: str, descendant: str) -> bool:
    """Return True if *ancestor* is an ancestor of (or equal to) *descendant*."""
    result = subprocess.run(
        ["git", "merge-base", "--is-ancestor", ancestor, descendant],
        cwd=str(repo),
        capture_output=True,
        check=False,
    )
    return result.returncode == 0


def lane_tip_cas_ok(repo: Path, lane_id: str, persisted_sha: str) -> bool:
    """Compare-and-swap check for a persisted pre-interrupt lane tip.

    terminus-integrity-followups-01M393QR WP04 (WS2, FR-004, INV-2, D/F8): a
    resumed merge judges reachability against the pre-interrupt lane tip
    persisted in :attr:`ConsolidationState.pre_interrupt_lane_tips`, NOT the live
    resume-start delta. The persisted SHA is treated as a CAS expectation
    compared **as a git object**:

    * live tip **equal** to the persisted commit ⇒ OK;
    * live tip a **descendant** (the branch advanced past the persisted tip) ⇒ OK;
    * live tip a **strict ancestor** (behind-HEAD — the interrupted advance left
      the ref behind its own HEAD; the exact #4982 window) ⇒ **OK, never
      refused**;
    * the lane **branch ref is gone** (already consolidated) but the persisted
      commit still resolves as an object ⇒ OK (branch-ref existence is never
      required — reachability is checked against the object DB);
    * **true divergence** (the persisted commit is neither an ancestor of, equal
      to, nor a descendant of the live tip) ⇒ REFUSE.

    An empty or unresolvable *persisted_sha* is a required base that is absent or
    corrupt ⇒ REFUSE (fail-closed; the caller's H4 guard). This function never
    mutates any ref — it is a pure predicate.

    Args:
        repo: Repository (or worktree) root to probe.
        lane_id: Lane branch short name (``refs/heads/<lane_id>``).
        persisted_sha: The pre-interrupt tip SHA captured for this lane.

    Returns:
        ``True`` when the live state satisfies the CAS expectation; ``False`` on
        true divergence or an absent/unresolvable persisted base.
    """
    if not persisted_sha or not _commit_object_exists(repo, persisted_sha):
        return False
    live_tip = _resolve_branch_tip(repo, lane_id)
    if live_tip is None:
        # Branch already consolidated away; the persisted commit still resolves
        # as an object (checked above), so the pre-interrupt tip is preserved.
        return True
    # Accept equal, descendant, OR strict ancestor (behind-HEAD). REFUSE only
    # true divergence (neither commit reachable from the other).
    return _is_ancestor(repo, persisted_sha, live_tip) or _is_ancestor(repo, live_tip, persisted_sha)
