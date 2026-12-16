"""Pure per-WP commit attribution resolver (mixed-lane-authorship-soundness / #5046, WP04).

For ONE canceled WP in ONE mixed lane, :func:`resolve_canceled_wp` returns
either the WP's attributed commit set + unsuperseded canceled content
(:class:`Attributed`), or a typed reason the WP's commits could not be
bounded (:class:`Unattributable`). This is the ONLY place the window /
supersession rules live (plan.md D-2/D-3); ``reconciliation.py`` (WP05) only
wires this module's output into the claim and the verifier — it must not
duplicate any of this logic.

Pure except for git reads: every git probe used here (`git_probes.py`) is
fail-closed — a git error never reads as "no content" (see each probe's own
docstring). ``events`` is passed in already read (the caller reads it once
via the ``specify_cli.status`` facade and maps a ``StoreError`` onto
``UnattributableReason.EVENTS_UNREADABLE`` itself — this module never reads
the event log from disk).

Design references: plan.md D-2/D-3 (steps 2-4); data-model.md (``WorkWindow``,
``AttributionOutcome``, ``CanceledPathState``); research.md R-5, R-7, R-9
(R1, R3, R5-R8), R-10 (B3, B4); contracts/attribution-and-verdicts.md (C1-C4).
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator, Sequence
from dataclasses import dataclass, replace
from enum import StrEnum
from pathlib import Path
from typing import NamedTuple

from specify_cli.status import (
    WINDOW_OPENING_LANES,
    StatusEvent,
    WindowGap,
    is_migration_event,
    stamp_of,
    window_opener_events,
)
from specify_cli.status_lanes import NEVER_STARTED_LANES, NON_AUTHORABLE_LANES

from .git_probes import (
    GitProbeError,
    changed_paths_of,
    commit_parents,
    commits_in_range,
    first_parent_commits_in_range,
    is_merge_commit,
    path_state_at,
    sha_reachable_from,
)
from .line_attribution import LineAttribution

# Lane values a WP transition can carry (status/models.py::Lane is a StrEnum;
# these plain-str sets compare/hash equal to its members).
_IMPLEMENTATION_LANES: frozenset[str] = frozenset({"claimed", "in_progress", "blocked"})
_REVIEW_LANES: frozenset[str] = frozenset({"for_review", "in_review"})
# Narrower than _IMPLEMENTATION_LANES: plan.md D-3 step 2 defines "entered
# implementation" as a transition into claimed/in_progress specifically —
# blocked still counts INSIDE an already-open window (R6), but reaching
# blocked without ever having been claimed/in_progress (planned -> blocked ->
# canceled) is not, by itself, entering implementation (review cycle 1,
# issue 4).
_ENTERED_IMPLEMENTATION_LANES: frozenset[str] = WINDOW_OPENING_LANES
# The lanes a WP may be canceled FROM and still have provably never started
# (spec-kitty#5937).
_NEVER_STARTED_CANCEL_FROM: frozenset[str] = frozenset({"planned", "blocked"})
# The only lanes a WP of a never-started lane may ever have moved INTO
# (spec-kitty#5937) are ``status_lanes.NEVER_STARTED_LANES``.
# The only lanes a WP of a never-started lane may ever have LEFT (spec-kitty#8309):
# the never-started lanes plus the pre-finalize ``genesis``. A transition out of
# any other lane proves the WP started, even when the event into it is missing.
_NEVER_STARTED_FROM_LANES: frozenset[str] = NEVER_STARTED_LANES | NON_AUTHORABLE_LANES

# ``MIGRATION_ACTOR_PREFIX`` (``specify_cli.status``): a migration-synthesized event reconstructs
# state and never opens, closes or extends a work window (FR-011).


class WindowKind(StrEnum):
    """Which class of lane state a :class:`WorkWindow` covers (data-model.md)."""

    IMPLEMENTATION = "implementation"
    REVIEW = "review"


@dataclass(frozen=True, slots=True)
class WorkWindow:
    """One contiguous interval a WP spent inside one :class:`WindowKind` (T016).

    ``open_head`` / ``close_head`` are the ``lane_head`` stamps
    (``policy_metadata[LANE_HEAD_KEY]``) on the transitions that entered and
    left the interval; either is ``None`` when that transition carried no
    stamp (pre-WP03 events, or a transition made outside the governed
    workflow). ``still_open`` is True for a window with NO closing transition
    at all (the WP was canceled — or the event stream ends — while still
    inside this window's class); it is kept as an explicit field, distinct
    from ``close_head is None``, because a CLOSED window whose closing
    transition simply lacked a stamp (``no_stamp``, T016) and a window that
    never closed at all (``open_window``, T016) are two different
    :class:`UnattributableReason`\\ s the data-model.md ``close_head``-only
    summary compresses into one ``None`` — this field is what lets
    :func:`_window_commits` tell them apart without re-scanning the event
    stream.
    """

    wp_id: str
    kind: WindowKind
    open_head: str | None
    close_head: str | None
    still_open: bool


class UnattributableReason(StrEnum):
    """Why a canceled WP's commit set could not be bounded (data-model.md)."""

    NO_STAMP = "no_stamp"
    OPEN_WINDOW = "open_window"
    STAMP_NOT_ANCESTOR_OF_LANE_TIP = "stamp_not_ancestor_of_lane_tip"
    CONTESTED_COMMIT = "contested_commit"
    EVENTS_UNREADABLE = "events_unreadable"
    SPINE_UNREADABLE = "spine_unreadable"
    #: FR-013 closed world: every WP window of the mixed lane resolved, yet a
    #: non-merge, non-bookkeeping first-parent commit lies in NO WP's window.
    COMMIT_OUTSIDE_WINDOWS = "commit_outside_windows"
    #: #5569: some outside-window commit was authored by a FULLY-canceled lane and
    #: inherited by this lane. No attestation anchor may exempt it, so unlike
    #: ``COMMIT_OUTSIDE_WINDOWS`` it is never overridable.
    CANCELED_LANE_CONTENT = "canceled_lane_content"


@dataclass(frozen=True, slots=True)
class CanceledPathState:
    """One path whose newest on-spine state is the canceled WP's own, unsuperseded (T019).

    ``canceled_state`` / ``pre_state`` are blob shas, or ``None`` for
    "absent" (the path did not exist, or the canceled WP deleted it). When a
    survivor renamed the canceled path (#6309), ``path`` is the new path,
    ``canceled_state`` is read there and ``renamed_from`` names the old one.
    ``pre_state_by_survivor`` is True when a non-canceled, non-merge lane
    commit touched ``path`` BEFORE the canceled WP's oldest touch — i.e. the
    pre-state was itself produced on the lane by a surviving WP, not merely
    inherited from the window base (R1; consumed by WP05 to tell "approved
    work undone" from "target already had it").

    ``pre_state_by_survivor`` counts ANY non-canceled, non-merge spine
    commit older than the canceled WP's oldest touch — not only a commit
    inside another WP's resolved window. That includes a commit that falls
    inside no WP's window at all, and a commit that belongs to a DIFFERENT
    canceled WP of the same lane (this resolver call only knows about ONE
    canceled WP at a time; a sibling canceled WP's own commits are
    "non-canceled" from THIS call's point of view). This is the safe
    direction for WP05: it can only ever make ``pre_state_by_survivor`` True
    when it should have been False, which biases the verifier toward FAIL
    (flagging as "approved work undone"), never toward a silent PASS.
    """

    wp_id: str
    lane_id: str
    path: str
    canceled_state: str | None
    pre_state: str | None
    pre_state_by_survivor: bool
    #: #6309: the canceled path when a survivor renamed it; ``path`` is then where
    #: the canceled content lives in the lane's final state (what the target is
    #: compared at), and ``pre_state`` is still read at this original path.
    renamed_from: str | None = None


@dataclass(frozen=True, slots=True)
class Attributed:
    """The canceled WP's commit set was resolved without contest (T020)."""

    commits: frozenset[str]
    canceled_content: frozenset[CanceledPathState]


@dataclass(frozen=True, slots=True)
class Unattributable:
    """The canceled WP's commit set could NOT be bounded; ``detail`` is operator-facing (NFR-003)."""

    reason: UnattributableReason
    detail: str

    @classmethod
    def for_reason(cls, reason: UnattributableReason, lane_id: str, wp_id: str) -> Unattributable:
        """The canonical outcome for *reason*, with its ``_DETAIL_TEMPLATES`` detail."""
        return cls(reason, _detail_for(reason, lane_id, wp_id))


AttributionOutcome = Attributed | Unattributable


#: How many offending commit shas a detail names before summarising the rest.
_DETAIL_COMMIT_SAMPLE = 3

#: Operator-facing detail per reason (NFR-003). TOTAL over
#: :class:`UnattributableReason` (a test iterates the enum): every template may
#: use ``{wp_id}``, ``{lane_id}``, ``{commits}`` (short shas) and ``{path}``.
_DETAIL_TEMPLATES: dict[UnattributableReason, str] = {
    UnattributableReason.NO_STAMP: (
        "{wp_id} in {lane_id} entered implementation but its lifecycle events carry no "
        "commit attribution (missions created before this change, or a transition made "
        "outside the governed workflow)"
    ),
    UnattributableReason.OPEN_WINDOW: ("{wp_id} in {lane_id} has a work window that never closed before it was canceled; its commit set cannot be bounded"),
    UnattributableReason.STAMP_NOT_ANCESTOR_OF_LANE_TIP: (
        "{wp_id} in {lane_id} carries a lane-head stamp that is not an ancestor of the "
        "lane's current tip (the lane's history was rewritten after the stamp was recorded)"
    ),
    UnattributableReason.CONTESTED_COMMIT: (
        "{wp_id} in {lane_id} shares commit(s) ({commits}) with another WP's work window in "
        "the same lane — lane WPs ran concurrently, so per-WP attribution cannot be resolved"
    ),
    UnattributableReason.EVENTS_UNREADABLE: ("{wp_id} in {lane_id}: the mission's lifecycle event log could not be read"),
    UnattributableReason.SPINE_UNREADABLE: ("{wp_id} in {lane_id}: the lane's git history could not be read to resolve commit attribution"),
    UnattributableReason.COMMIT_OUTSIDE_WINDOWS: (
        "{lane_id} carries commit(s) {commits} (touching '{path}') that lie outside every WP's "
        "recorded work window — no governed WP owns them, so canceled {wp_id}'s content "
        "cannot be told apart from approved work"
    ),
    UnattributableReason.CANCELED_LANE_CONTENT: (
        "{lane_id} carries commit(s) {commits} (touching '{path}') that a fully-canceled lane "
        "authored and {lane_id} inherited — canceled work that must not ship (found while "
        "attributing canceled {wp_id})"
    ),
}


def _short_shas(commits: Sequence[str]) -> str:
    """Up to :data:`_DETAIL_COMMIT_SAMPLE` short shas, plus a count of the rest."""
    if not commits:
        return "(none recorded)"
    sample = ", ".join(sha[:10] for sha in commits[:_DETAIL_COMMIT_SAMPLE])
    rest = len(commits) - _DETAIL_COMMIT_SAMPLE
    return f"{sample} and {rest} more" if rest > 0 else sample


def _detail_for(
    reason: UnattributableReason,
    lane_id: str,
    wp_id: str,
    *,
    commits: Sequence[str] = (),
    path: str = "(unknown path)",
) -> str:
    """Operator-facing detail naming the lane, the WP, and what is missing (NFR-003)."""
    return _DETAIL_TEMPLATES[reason].format(wp_id=wp_id, lane_id=lane_id, commits=_short_shas(commits), path=path)


def _contested_detail(lane_id: str, wp_id: str, contested: frozenset[str]) -> str:
    return _detail_for(UnattributableReason.CONTESTED_COMMIT, lane_id, wp_id, commits=sorted(contested))


def _classify(lane: str) -> WindowKind | None:
    if lane in _IMPLEMENTATION_LANES:
        return WindowKind.IMPLEMENTATION
    if lane in _REVIEW_LANES:
        return WindowKind.REVIEW
    return None


def _entered_implementation(events: Sequence[StatusEvent], wp_id: str) -> bool:
    """True iff *wp_id* has any transition INTO ``claimed``/``in_progress`` (T020, plan.md D-3 step 2).

    Uses :data:`_ENTERED_IMPLEMENTATION_LANES`, NOT :data:`_IMPLEMENTATION_LANES`
    — the latter also covers ``blocked`` for window membership (R6), but a WP
    that only ever reached ``blocked`` (e.g. ``planned`` -> ``blocked`` ->
    ``canceled``, never ``claimed``/``in_progress``) has done no
    implementation work to attribute, per the plan's own gate. A
    migration-synthesized event (FR-011) never counts: a backfill seed
    ``planned -> claimed`` for a WP canceled from ``planned`` is not work.
    """
    return any(event.wp_id == wp_id and event.to_lane in _ENTERED_IMPLEMENTATION_LANES and not is_migration_event(event) for event in events)


def lane_never_started(events: Sequence[StatusEvent], wp_ids: Iterable[str]) -> bool:
    """True iff the event log positively proves that no WP of a lane ever started (spec-kitty#5937).

    The proof holds when *wp_ids* is non-empty, every id has a recorded
    transition into ``canceled`` from ``planned`` or ``blocked``, and every
    event of every id is a transition into ``planned``, ``blocked`` or
    ``canceled`` (:data:`~specify_cli.status_lanes.NEVER_STARTED_LANES`). A lane branch is created only
    when a WP of the lane moves past those lanes (a claim creates it, and so
    does ``agent action review`` on a WP forced into ``for_review``), so such a
    lane never had a branch and has no commits a dependent lane could have
    inherited.

    Every such event must also LEAVE a never-started lane or ``genesis``
    (:data:`_NEVER_STARTED_FROM_LANES`, spec-kitty#8309). A truncated log such as
    ``in_review -> planned -> canceled`` enters only never-started lanes, but its
    first ``from_lane`` shows the WP was in review, so it is no proof.

    The proof must be positive: an empty, missing or partial log (a WP with no
    events, or canceled from a later lane with its claim missing) is never
    proof, so the caller keeps refusing.

    Migration-synthesized events COUNT here, unlike in
    :func:`_entered_implementation` and the :func:`resolve_canceled_wp` early
    return. The backfill mints a seed ``planned -> claimed`` only from real
    legacy claim state (``migration/backfill_runtime_state._resolve_anchor``),
    so a seed is evidence that the WP did start and a branch may have existed.
    Those two reconstruct work windows inside a branch that exists, where a
    seed opens no window; this predicate decides whether a branch ever existed.
    """
    ids = frozenset(wp_ids)
    if not ids:
        return False
    canceled_unstarted: set[str] = set()
    for event in events:
        if event.wp_id not in ids:
            continue
        if event.to_lane not in NEVER_STARTED_LANES:
            return False
        if event.from_lane not in _NEVER_STARTED_FROM_LANES:
            return False
        if event.to_lane == "canceled" and event.from_lane in _NEVER_STARTED_CANCEL_FROM:
            canceled_unstarted.add(event.wp_id)
    return canceled_unstarted == ids


def wp_windows(events: Sequence[StatusEvent], wp_ids: frozenset[str]) -> dict[str, list[WorkWindow]]:
    """Reconstruct each WP's :class:`WorkWindow` sequence from events in append order (T016).

    A transition among states of the SAME class (``claimed`` -> ``in_progress``,
    ``in_progress`` <-> ``blocked``) never opens a new window — "the batch
    shares one head". A transition that changes class closes the current
    window (if any) with THIS event's stamp and, if the new state is itself a
    window class, opens the next window with the SAME event's stamp (a
    ``for_review`` -> ``in_progress`` rework re-enters implementation as a
    NEW window, not a resumption of the earlier one). Migration-synthesized
    events (FR-011, :func:`specify_cli.status.is_migration_actor`) are skipped entirely.
    """
    open_state: dict[str, tuple[WindowKind, str | None]] = {}
    result: dict[str, list[WorkWindow]] = {wp_id: [] for wp_id in wp_ids}
    for event in events:
        wp_id = event.wp_id
        if wp_id not in wp_ids or is_migration_event(event):
            continue
        to_class = _classify(event.to_lane)
        stamp = stamp_of(event)
        current = open_state.get(wp_id)
        if current is not None:
            current_kind, open_head = current
            if to_class == current_kind:
                continue  # same class — window stays open, no new entry
            result[wp_id].append(
                WorkWindow(
                    wp_id=wp_id,
                    kind=current_kind,
                    open_head=open_head,
                    close_head=stamp,
                    still_open=False,
                )
            )
            del open_state[wp_id]
        if to_class is not None:
            open_state[wp_id] = (to_class, stamp)
    for wp_id, (kind, open_head) in open_state.items():
        result[wp_id].append(WorkWindow(wp_id=wp_id, kind=kind, open_head=open_head, close_head=None, still_open=True))
    return result


def window_stamps(window: WorkWindow) -> tuple[str, str] | None:
    """``(open_head, close_head)`` of *window*, or ``None`` when either stamp is missing.

    The one statement of the ``no_stamp`` rule, shared by :func:`_window_commits`
    (which resolves the commits between the two) and :func:`lacks_lane_head_stamps`
    (which only asks whether they exist).
    """
    if window.open_head is None or window.close_head is None:
        return None
    return window.open_head, window.close_head


def merges_in_canceled_windows(
    repo_root: Path,
    events: Sequence[StatusEvent],
    canceled_wp_ids: Iterable[str],
    merges: Sequence[str],
) -> dict[str, str]:
    """``{merge: canceled work package}`` for each of *merges* inside a canceled work package's window.

    The one canceled-window rule (squad-3 A1), read by the claim's FR-004 check
    (``reconciliation_bound``) and by ``implement --incorporate``. The windows are this module's
    own reconstruction (:func:`wp_windows`); a merge is inside a window when the close stamp
    reaches it and the open stamp does not, through ANY parent (a hand merge hidden behind a
    clean merge is inside too). A window that is still open, or that lacks a stamp at either end,
    cannot be bounded, so it holds every merge (fail closed; never a raise). A range git cannot
    read raises :class:`GitProbeError`.
    """
    canceled = frozenset(canceled_wp_ids)
    if not canceled or not merges:
        return {}
    pending = set(merges)
    inside: dict[str, str] = {}
    for wp_id, windows in wp_windows(events, canceled).items():
        for window in windows:
            stamps = None if window.still_open else window_stamps(window)
            held = pending if stamps is None else pending.intersection(commits_in_range(repo_root, *stamps))
            for sha in held:
                inside.setdefault(sha, wp_id)
    return inside


def _window_commits(
    repo_root: Path,
    window: WorkWindow,
    lane_branch: str,
    spine_set: frozenset[str],
    merge_cache: dict[str, bool],
) -> tuple[frozenset[str], UnattributableReason | None]:
    """Resolve ONE window's non-merge, on-spine commits, or a failure reason (T017/T018 support).

    Stamp validity (R8): a stamp is valid iff it equals the lane tip or is an
    ancestor of it — :func:`sha_reachable_from` alone answers BOTH (a commit
    is its own ancestor under ``git merge-base --is-ancestor``), so a fork-point
    open stamp (the first WP's ``open_head``, which sits OUTSIDE the
    ``coord_base..lane`` range) is correctly valid without ever testing range
    membership.
    """
    if window.still_open:
        return frozenset(), UnattributableReason.OPEN_WINDOW
    stamps = window_stamps(window)
    if stamps is None:
        return frozenset(), UnattributableReason.NO_STAMP
    open_head, close_head = stamps
    if not sha_reachable_from(repo_root, open_head, lane_branch):
        return frozenset(), UnattributableReason.STAMP_NOT_ANCESTOR_OF_LANE_TIP
    if not sha_reachable_from(repo_root, close_head, lane_branch):
        return frozenset(), UnattributableReason.STAMP_NOT_ANCESTOR_OF_LANE_TIP
    try:
        raw = first_parent_commits_in_range(repo_root, open_head, close_head)
    except GitProbeError:
        return frozenset(), UnattributableReason.SPINE_UNREADABLE
    commits: set[str] = set()
    for sha in raw:
        if sha not in spine_set:
            continue
        if sha not in merge_cache:
            try:
                merge_cache[sha] = is_merge_commit(repo_root, sha)
            except GitProbeError:
                return frozenset(), UnattributableReason.SPINE_UNREADABLE
        if merge_cache[sha]:
            continue  # R3/B4 — a merge commit never attributes to a WP
        commits.add(sha)
    return frozenset(commits), None


def _resolve_wp_windows(
    repo_root: Path,
    windows: list[WorkWindow],
    lane_branch: str,
    spine_set: frozenset[str],
    merge_cache: dict[str, bool],
) -> tuple[dict[WindowKind, frozenset[str]], UnattributableReason | None]:
    """Resolve every window of ONE WP, bucketed by :class:`WindowKind`.

    Fails the WHOLE resolution on the first window that cannot be bounded
    (missing/open/invalid stamp, or an unreadable spine range) — for BOTH the
    canceled WP and every sibling of its lane (review cycle 1, issue 1). C1
    legalizes a missing stamp (best-effort capture), so an unresolvable
    SIBLING window is a real, reachable state, not a corner case: treating it
    as "contributes no commits" would silently fold the sibling's own
    unattributed commits into the canceled WP's set with no contest, hiding a
    genuine R1 undo (a survivor commit the resolver could not see "wins" a
    self-revert check it should never have passed). There is therefore no
    lenient mode here any more — an unresolvable window anywhere in the
    lane's active WPs REFUSEs the whole attribution, never just silently
    narrows the canceled WP's own commit set.
    """
    by_kind: dict[WindowKind, set[str]] = {WindowKind.IMPLEMENTATION: set(), WindowKind.REVIEW: set()}
    for window in windows:
        commits, reason = _window_commits(repo_root, window, lane_branch, spine_set, merge_cache)
        if reason is not None:
            return {}, reason
        by_kind[window.kind].update(commits)
    return {kind: frozenset(members) for kind, members in by_kind.items()}, None


def _resolve_contested(
    canceled_by_kind: dict[WindowKind, frozenset[str]],
    sibling_impl: frozenset[str],
    sibling_review: frozenset[str],
) -> frozenset[str]:
    """T018: implementation-window overlap with any sibling implementation window,
    or review-window overlap with ANY sibling window (implementation or review) — R5/R7.
    """
    canceled_impl = canceled_by_kind.get(WindowKind.IMPLEMENTATION, frozenset())
    canceled_review = canceled_by_kind.get(WindowKind.REVIEW, frozenset())
    contested_impl = canceled_impl & sibling_impl
    contested_review = canceled_review & (sibling_impl | sibling_review)
    return frozenset(contested_impl | contested_review)


@dataclass(frozen=True, slots=True)
class _SpineWalk:
    """What ONE newest->oldest spine walk learned (T019 + FR-013)."""

    canceled_content: frozenset[CanceledPathState]
    #: ``(sha, first non-bookkeeping path)`` of every non-merge content commit
    #: in NO resolved window, newest first (FR-013 closed world).
    outside_windows: tuple[tuple[str, str], ...]


def _content_commits(
    repo_root: Path,
    spine: Sequence[str],
    is_bookkeeping: Callable[[str], bool],
    merge_cache: dict[str, bool],
) -> Iterator[tuple[int, str, list[str]]]:
    """The per-commit step every spine walk shares: ``(index, sha, content paths)``, in *spine* order.

    A merge commit is skipped (R3/B4 -- merges never attribute, supersede or get
    superseded) and bookkeeping paths are dropped, so a commit is yielded with the
    non-bookkeeping paths it changed (possibly none). ``index`` is the commit's
    position on *spine*. Lazy: a walk that stops early reads no further commit.
    """
    for idx, sha in enumerate(spine):
        if sha not in merge_cache:
            merge_cache[sha] = is_merge_commit(repo_root, sha)
        if merge_cache[sha]:
            continue
        yield idx, sha, [path for path in changed_paths_of(repo_root, sha) if not is_bookkeeping(path)]


@dataclass(frozen=True)
class _PathTouches:
    """What the spine walk learned about one path a canceled commit touched.

    ``toucher`` is the path's newest non-merge toucher (its blob is the lane's final
    state for the path), ``oldest_canceled`` the canceled WP's oldest touch,
    ``canceled_shas`` every canceled touch, newest first, and ``lane_tip`` the
    lane's final commit (where a renamed path is judged).
    """

    path: str
    toucher: str
    oldest_canceled: str
    canceled_shas: tuple[str, ...]
    lane_tip: str


def _canceled_path_state(
    attribution: LineAttribution,
    touches: _PathTouches,
    canceled_commits: frozenset[str],
    *,
    pre_state_by_survivor: bool,
    owner: tuple[str, str],
) -> CanceledPathState | None:
    """The :class:`CanceledPathState` for one path, or ``None`` when no canceled content survives.

    When the newest toucher is a SURVIVOR (the pre-#5932 R7 drop), the path is kept
    only when line attribution (:class:`~specify_cli.consolidation.line_attribution.
    LineAttribution`, #6309) finds a canceled commit's change still in the final
    state: a non-trivial line still attributed to a canceled commit, a canceled
    deletion still in effect, or (via a rename) either at the new path. A probe error
    raises :class:`GitProbeError` (fail-closed; the caller maps it onto
    ``SPINE_UNREADABLE``). When the canceled commit is itself the newest toucher the
    final state is its own, as before #5932.
    """
    path, toucher = touches.path, touches.toucher
    final_path, final_ref = path, toucher
    if toucher not in canceled_commits:
        survival = attribution.survival(touches.canceled_shas, path, toucher, floor=touches.oldest_canceled, tip=touches.lane_tip)
        if not survival.survives or survival.final_path is None:
            return None  # superseded — no canceled commit's change still lives in the final state
        final_path, final_ref = survival.final_path, survival.final_ref
    # The final state is what the integrated target carries: the survivor's blob
    # embedding the canceled content, or the canceled commit's own blob.
    canceled_state = path_state_at(attribution.repo_root, final_ref, final_path)
    pre_state = path_state_at(attribution.repo_root, f"{touches.oldest_canceled}^", path)
    if canceled_state == pre_state and final_path == path:
        return None  # net-zero: the final blob is back at the pre-canceled state
    wp_id, lane_id = owner
    return CanceledPathState(
        wp_id=wp_id,
        lane_id=lane_id,
        path=final_path,
        canceled_state=canceled_state,
        pre_state=pre_state,
        pre_state_by_survivor=pre_state_by_survivor,
        renamed_from=path if final_path != path else None,
    )


def _canceled_content_walk(
    repo_root: Path,
    spine: list[str],
    canceled_commits: frozenset[str],
    covered: frozenset[str],
    is_bookkeeping: Callable[[str], bool],
    wp_id: str,
    lane_id: str,
    merge_cache: dict[str, bool],
) -> _SpineWalk:
    """ONE newest->oldest spine walk producing the newest toucher, the
    canceled WP's oldest touch per path (T019, NFR-001 — never walk twice),
    AND the commits outside every resolved window (FR-013).

    For each non-merge, non-bookkeeping path touched on the spine: the FIRST
    commit seen (newest) is recorded as that path's ``newest_toucher``; every
    commit IN ``canceled_commits`` that touches the path OVERWRITES
    ``oldest_canceled_{idx,sha}`` for it, so after the full walk that holds
    the LAST (oldest) canceled touch. A path produces a
    :class:`CanceledPathState` when a canceled commit touched it AND that
    canceled change still lives in the lane's final state
    (:func:`_canceled_path_state`, line attribution, #6309): a later survivor
    that appended to, kept part of, or renamed the path keeps the canceled
    lines, and a survivor that left a canceled deletion standing keeps that
    deletion, so line-level authorship — not a bare path-touch (the pre-#5932
    R7 rule) and not the #5932 all-lines subset test — decides. A full
    overwrite leaves no canceled line, so that path is genuinely superseded and
    no entry is produced. ``pre_state_by_survivor`` compares walk
    POSITIONS (index 0 = newest): a survivor's oldest recorded touch index
    strictly greater than the canceled WP's oldest touch index means some
    survivor commit is OLDER on the spine than the canceled WP's first change to
    that path (R1).

    A non-merge commit that is not in *covered* (the union of every resolved
    window of every lane WP that entered implementation) and touches at least
    one non-bookkeeping path is recorded in ``outside_windows`` — the same
    ``changed_paths_of`` read, no extra walk.
    """
    newest_toucher: dict[str, str] = {}
    oldest_canceled_idx: dict[str, int] = {}
    oldest_canceled_sha: dict[str, str] = {}
    canceled_shas_by_path: dict[str, list[str]] = {}
    oldest_survivor_idx: dict[str, int] = {}
    outside: list[tuple[str, str]] = []
    for idx, sha, content_paths in _content_commits(repo_root, spine, is_bookkeeping, merge_cache):
        is_canceled = sha in canceled_commits
        if content_paths and sha not in covered:
            outside.append((sha, content_paths[0]))
        for path in content_paths:
            if path not in newest_toucher:
                newest_toucher[path] = sha
            if is_canceled:
                oldest_canceled_idx[path] = idx
                oldest_canceled_sha[path] = sha
                canceled_shas_by_path.setdefault(path, []).append(sha)
            else:
                oldest_survivor_idx[path] = idx

    attribution = LineAttribution(repo_root)
    results: set[CanceledPathState] = set()
    for path, toucher in newest_toucher.items():
        if path not in oldest_canceled_sha:
            continue  # no canceled commit touched this path — not canceled content
        entry = _canceled_path_state(
            attribution,
            _PathTouches(path, toucher, oldest_canceled_sha[path], tuple(canceled_shas_by_path[path]), spine[0]),
            canceled_commits,
            pre_state_by_survivor=oldest_survivor_idx.get(path, -1) > oldest_canceled_idx[path],
            owner=(wp_id, lane_id),
        )
        if entry is not None:
            results.add(entry)
    return _SpineWalk(canceled_content=frozenset(results), outside_windows=tuple(outside))


def _resolve_sibling_windows(
    repo_root: Path,
    events: Sequence[StatusEvent],
    windows_by_wp: dict[str, list[WorkWindow]],
    siblings: Iterable[str],
    lane_branch: str,
    spine_set: frozenset[str],
    merge_cache: dict[str, bool],
) -> tuple[frozenset[str], frozenset[str], tuple[str, UnattributableReason] | None]:
    """Resolve every sibling that entered implementation; bucket impl/review commits.

    Returns ``(impl, review, failure)`` where *failure* names the
    first sibling whose windows could not be bounded, with the reason.

    A sibling that never entered implementation (T020, plan.md D-3 step 2) did
    no implementation work to attribute — the SAME gate the canceled WP itself
    gets. Skipping it BEFORE resolving its windows matters concretely:
    ``planned -> blocked`` is a legal transition and ``blocked`` opens an
    implementation window (R6), so a sibling that only ever reached
    ``blocked`` would otherwise have that window resolved — and either REFUSE
    the whole lane over a stamp it never needed, or silently claim overlap
    with the canceled WP's real commits (review cycle 2, issue 6).
    """
    impl: set[str] = set()
    review: set[str] = set()
    for wp_id in sorted(siblings):
        if not _entered_implementation(events, wp_id):
            continue
        by_kind, reason = _resolve_wp_windows(repo_root, windows_by_wp.get(wp_id, []), lane_branch, spine_set, merge_cache)
        if reason is not None:
            return frozenset(), frozenset(), (wp_id, reason)
        impl |= by_kind.get(WindowKind.IMPLEMENTATION, frozenset())
        review |= by_kind.get(WindowKind.REVIEW, frozenset())
    return frozenset(impl), frozenset(review), None


def first_governed_open_stamp(events: Sequence[StatusEvent], wp_ids: frozenset[str]) -> str | None:
    """The lane head when the lane's FIRST governed work began (FR-013 anchor).

    The stamp on the first non-migration transition of any lane WP into an
    implementation-class lane. Everything reachable from it predates every WP
    window of this lane: the lane's creation, and whatever the allocator merged
    in before work started (dependency lanes fast-forwarded without ``--no-ff``,
    ``lanes/worktree_allocator.py``; the recorded planning-artifact commit merge,
    which can fast-forward target-branch commits). None of that is a straggler.
    """
    for event in events:
        if event.wp_id in wp_ids and not is_migration_event(event) and _classify(event.to_lane) is WindowKind.IMPLEMENTATION:
            stamp: str | None = stamp_of(event)
            if stamp is not None:
                return stamp
    return None


def approval_window_open_stamp(events: Sequence[StatusEvent], wp_id: str) -> str | None:
    """The head when *wp_id* first entered implementation: ``O_k`` of a ``single_branch`` approval window.

    The stamp on the WP's first non-migration transition into ``claimed`` or ``in_progress``,
    or ``None`` when that first entry carries no stamp (a claim made before stamping began) or
    the WP never entered implementation. Later entries are never consulted: a stamped rework
    must not stand in for an unstamped first claim, or the WP's own earlier commits would fall
    outside its window. ``None`` makes the caller degrade to the claim base (A-8).

    Unlike :func:`first_governed_open_stamp` (the mixed-lane closed-world anchor, which also
    counts ``blocked``), a ``blocked`` move opens nothing here: a WP blocked at the start would
    otherwise open its window before the work of WPs approved ahead of it.

    The candidates come from :func:`window_opener_events` with ``cycle=False`` (the whole
    history, no skip), the selector :func:`window_open_of` shares, so the opener rule lives
    in one place.
    """
    candidates = window_opener_events(events, wp_id, cycle=False).candidates
    return stamp_of(candidates[0]) if candidates else None


@dataclass(frozen=True, slots=True)
class GapEntry:
    """One approved work package the approved bound judged by its degraded window (data-model section 5).

    ``reason`` is the :attr:`WindowGapReason.report_text` of the gap ("not recorded", ...);
    ``cause`` and ``detail`` echo a recorded gap; ``sha`` is the recorded SHA a ``not on lane``
    gap could not find on the lane; ``malformed`` marks a ``not recorded`` gap whose opener
    carried a value that violates the contract. The claim carries these as ``window_gaps``.
    """

    wp_id: str
    lane_id: str
    reason: str
    cause: str | None = None
    detail: str = ""
    sha: str | None = None
    malformed: bool = False

    @classmethod
    def from_gap(cls, wp_id: str, lane_id: str, gap: WindowGap) -> GapEntry:
        """The entry for *wp_id* on *lane_id* whose window-open SHA is the typed *gap*."""
        return cls(
            wp_id=wp_id,
            lane_id=lane_id,
            reason=gap.reason.report_text,
            cause=gap.cause,
            detail=gap.detail,
            sha=gap.sha,
            malformed=gap.malformed,
        )


def lane_dependency_merges(repo_root: Path, spine: Iterable[str], dependency_tips: Sequence[str]) -> frozenset[str]:
    """The lane's OWN dependency merges on its first-parent *spine* (#7307).

    A spine commit with two or more parents whose non-first parent is reachable from a
    declared dependency lane's tip (*dependency_tips*), every non-first parent alike: the implement allocator's
    ``Merge dependency lane X into Y`` (``lanes/worktree_allocator.py``), or an operator's
    hand-made merge of the same dependency. Such a merge is the lane's work: whatever it
    adds beyond its parents (a conflict resolution) is attributed to this lane, while the
    commits it brings in are judged through the dependency lane's own spine.

    Claim-builder tolerance (like :func:`lane_own_commits`' callers): a commit whose
    parents cannot be read is left out, which only attributes less, so the verifier
    judges it and REFUSEs on its own probe error. A merge from anything that is not a
    dependency lane (a carrier merge, a foreign branch) is never returned.
    """
    if not dependency_tips:
        return frozenset()
    merges: set[str] = set()
    for sha in spine:
        try:
            parents = commit_parents(repo_root, sha)
        except GitProbeError:
            continue
        if len(parents) < 2:
            continue
        if all(any(sha_reachable_from(repo_root, parent, tip) for tip in dependency_tips) for parent in parents[1:]):
            merges.add(sha)
    return frozenset(merges)


def lane_exempt_commits(repo_root: Path, coord_base_ref: str, anchors: Iterable[str]) -> frozenset[str]:
    """Commits after *coord_base_ref* that predate a lane's own work (the lane-base authority).

    The union of ``coord_base_ref..anchor`` over every anchor: the lane head at its
    first governed claim, each dependency-lane tip, the target's pre-consolidation
    tip, an operator attestation's own stamp. These name history that is NOT the
    lane's own new work. An anchor git cannot read is skipped, which exempts
    less. Whether that is safe depends on the consumer's polarity: for the FR-013
    closed world (:func:`_outside_after_anchors`) a smaller exempt set leaves more
    commits "outside", so it can only REFUSE more; for :func:`lane_own_commits` it
    makes more commits "own", which is the safe direction only for a set that is
    SUBTRACTED from a claim (the fully-canceled lanes' commits) and would
    over-claim if used to ADD authorship. It never widens what passes.

    The single answer to "what did this lane author since its base" for BOTH the
    FR-013 closed world (:func:`_outside_after_anchors`) and the authorship claim
    (:func:`lane_own_commits`, #5569) — no second copy of the anchor walk.
    """
    exempt: set[str] = set()
    for anchor in anchors:
        try:
            exempt.update(commits_in_range(repo_root, coord_base_ref, anchor))
        except GitProbeError:
            continue
    return frozenset(exempt)


def lane_own_commits(repo_root: Path, coord_base_ref: str, lane_commits: Iterable[str], anchors: Iterable[str]) -> frozenset[str]:
    """The subset of *lane_commits* the lane authored itself: not reachable from any anchor (#5569).

    Commits that precede the lane's base (shared ancestry reachable from an
    anchor) are never "own" — an approved lane that shares them keeps them.
    """
    return frozenset(lane_commits) - lane_exempt_commits(repo_root, coord_base_ref, anchors)


def _outside_after_anchors(
    repo_root: Path,
    coord_base_ref: str,
    outside: tuple[tuple[str, str], ...],
    anchors: Iterable[str],
    *,
    never_exempt: frozenset[str],
) -> tuple[tuple[str, str], ...]:
    """Drop outside-window commits reachable from any anchor (FR-013 closed world).

    Anchors name history that is not this lane's own new work: the lane head at
    its first governed claim, each dependency-lane tip (later allocator merges
    of a dependency lane), the target's pre-consolidation tip (already shipped),
    and an operator attestation's own lane-head stamp (FR-012 — commits after
    the attestation stay checked). Only commits AFTER the lane's own base that
    lie in no own-WP window remain "outside". An anchor git cannot read is
    skipped: that exempts less, so it can only REFUSE more, never PASS more.

    *never_exempt* (#5569) are commits a fully-canceled lane authored: however an
    anchor reaches them (the dependent lane's first-claim stamp, a transitive
    dependency tip), they are canceled content, never "history that predates the
    lane", so they stay outside. This only shrinks the exempt set.
    """
    if not outside:
        return outside
    exempt = lane_exempt_commits(repo_root, coord_base_ref, anchors) - never_exempt
    return tuple(item for item in outside if item[0] not in exempt)


def _closed_world_refusal(walk: _SpineWalk, lane_id: str, wp_id: str, *, never_exempt: frozenset[str]) -> Unattributable:
    """FR-013: name the lane, up to three short shas and one offending path.

    When any outside commit is a fully-canceled lane's own (*never_exempt*, #5569)
    the refusal is the non-overridable ``CANCELED_LANE_CONTENT`` and names only
    those commits: no attestation can lift it.
    """
    inherited = [(sha, path) for sha, path in walk.outside_windows if sha in never_exempt]
    reason = UnattributableReason.CANCELED_LANE_CONTENT if inherited else UnattributableReason.COMMIT_OUTSIDE_WINDOWS
    items = inherited or walk.outside_windows
    return Unattributable(reason, _detail_for(reason, lane_id, wp_id, commits=[sha for sha, _path in items], path=items[0][1]))


def resolve_canceled_wp(
    repo_root: Path,
    *,
    events: Sequence[StatusEvent],
    lane_id: str,
    lane_wp_ids: Iterable[str],
    canceled_wp_id: str,
    lane_branch: str,
    coord_base_ref: str,
    is_bookkeeping: Callable[[str], bool],
    closed_world_anchors: Sequence[str] = (),
    never_exempt_commits: frozenset[str],
) -> AttributionOutcome:
    """Resolve one canceled WP's attributed commits + unsuperseded canceled content.

    Pure except for git reads against *repo_root*. ``events`` must already be
    read (append/causal order — never sorted by wall clock, per CLAUDE.md's
    reducer-duality caveat); a caller that hit ``StoreError`` reading them
    should map that to ``Unattributable(EVENTS_UNREADABLE, ...)`` itself
    rather than calling this function.

    **Closed world (FR-013, ADR 2026-09-29-1).** When EVERY window of every lane WP that entered implementation resolved, a
    non-merge, non-bookkeeping first-parent commit of ``coord_base..lane``
    that lies in no WP's window, and is not reachable from the lane's first
    governed open stamp or from any of *closed_world_anchors* (dependency-lane
    tips, the target's pre-consolidation tip, an attestation stamp — see
    :func:`_outside_after_anchors`), returns
    ``Unattributable(COMMIT_OUTSIDE_WINDOWS)``. The check is computed in the
    same spine walk as the canceled content. For a canceled WP that never
    entered implementation it runs only when at least one sibling entered
    implementation and all sibling windows resolved; otherwise that WP keeps
    today's behaviour (an empty :class:`Attributed`, no git read). An operator
    attestation (FR-012) reaches this check only as one more anchor — its own
    ``lane_head`` stamp — so a straggler committed after it is still refused.

    *never_exempt_commits* (#5569) are a fully-canceled lane's own commits; no
    anchor may exempt them from the closed world (see :func:`_outside_after_anchors`).
    """
    wp_ids = frozenset(lane_wp_ids) | {canceled_wp_id}
    entered = _entered_implementation(events, canceled_wp_id)
    siblings = wp_ids - {canceled_wp_id}
    if not entered and not any(_entered_implementation(events, wp) for wp in siblings):
        return Attributed(commits=frozenset(), canceled_content=frozenset())

    try:
        spine = first_parent_commits_in_range(repo_root, coord_base_ref, lane_branch)
    except GitProbeError:
        return Unattributable(
            UnattributableReason.SPINE_UNREADABLE,
            _detail_for(UnattributableReason.SPINE_UNREADABLE, lane_id, canceled_wp_id),
        )
    spine_set = frozenset(spine)
    windows_by_wp = wp_windows(events, wp_ids)
    merge_cache: dict[str, bool] = {}

    canceled_by_kind: dict[WindowKind, frozenset[str]] = {WindowKind.IMPLEMENTATION: frozenset(), WindowKind.REVIEW: frozenset()}
    if entered:
        canceled_by_kind, reason = _resolve_wp_windows(repo_root, windows_by_wp.get(canceled_wp_id, []), lane_branch, spine_set, merge_cache)
        if reason is not None:
            return Unattributable(reason, _detail_for(reason, lane_id, canceled_wp_id))

    sibling_impl, sibling_review, failure = _resolve_sibling_windows(repo_root, events, windows_by_wp, siblings, lane_branch, spine_set, merge_cache)
    if failure is not None:
        if not entered:
            # Not every window resolved: the closed world cannot be evaluated,
            # and a never-implemented canceled WP has nothing of its own to
            # attribute — today's behaviour (FR-013 applies to resolved lanes).
            return Attributed(commits=frozenset(), canceled_content=frozenset())
        # A sibling's unresolvable window must not be read as "no overlap with
        # the canceled WP" (review cycle 1, issue 1) — name the sibling and the
        # lane (NFR-003), reusing the same reason vocabulary.
        failed_wp, sib_reason = failure
        return Unattributable(sib_reason, _detail_for(sib_reason, lane_id, failed_wp))

    contested = _resolve_contested(canceled_by_kind, sibling_impl, sibling_review)
    if contested:
        return Unattributable(
            UnattributableReason.CONTESTED_COMMIT,
            _contested_detail(lane_id, canceled_wp_id, contested),
        )

    canceled_commits = canceled_by_kind[WindowKind.IMPLEMENTATION] | canceled_by_kind[WindowKind.REVIEW]
    covered = canceled_commits | sibling_impl | sibling_review
    try:
        walk = _canceled_content_walk(repo_root, spine, canceled_commits, covered, is_bookkeeping, canceled_wp_id, lane_id, merge_cache)
    except GitProbeError:
        return Unattributable(
            UnattributableReason.SPINE_UNREADABLE,
            _detail_for(UnattributableReason.SPINE_UNREADABLE, lane_id, canceled_wp_id),
        )
    if walk.outside_windows:
        base_anchor = first_governed_open_stamp(events, wp_ids)
        anchors = [*([base_anchor] if base_anchor else []), *closed_world_anchors]
        outside = _outside_after_anchors(repo_root, coord_base_ref, walk.outside_windows, anchors, never_exempt=never_exempt_commits)
        if outside:
            return _closed_world_refusal(replace(walk, outside_windows=outside), lane_id, canceled_wp_id, never_exempt=never_exempt_commits)

    return Attributed(commits=canceled_commits, canceled_content=walk.canceled_content)


def lacks_lane_head_stamps(events: Sequence[StatusEvent], wp_id: str) -> bool:
    """True when *wp_id* did governed work but a closed work window carries no ``lane_head`` stamp (#5613).

    The event-only half of the ``no_stamp`` rule of :func:`_window_commits`
    (:func:`window_stamps`): a legacy mission (created before lane-head stamps), a
    transition made outside the governed workflow, or a modern mission whose
    best-effort stamp capture failed. No git is read. A WP that never entered implementation
    has no work to attribute and is not "unstamped"; a window that never closed is
    a different reason (``open_window``) and is not reported here.
    """
    if not _entered_implementation(events, wp_id):
        return False
    windows = wp_windows(events, frozenset({wp_id}))[wp_id]
    return any(not window.still_open and window_stamps(window) is None for window in windows)


class LiveCanceledContent(NamedTuple):
    """What a canceled commit left on a carrier lane at one path (#5613, #6309).

    ``sha`` is the newest canceled commit whose change lives there, ``state`` the
    carrier lane's FINAL blob at the path (what the integrated target carries), or
    ``None`` when the path is absent there, and ``renamed_from`` the canceled path
    when a carrier commit renamed it.
    """

    sha: str
    state: str | None
    renamed_from: str | None = None


def canceled_spine_content(
    repo_root: Path,
    spine: Sequence[str],
    canceled_commits: frozenset[str],
    is_bookkeeping: Callable[[str], bool],
) -> tuple[frozenset[str], dict[str, LiveCanceledContent]]:
    """What a fully-canceled lane's commits leave on ONE carrier lane's first-parent spine (#5613).

    *spine* is newest-first. Returns ``(superseded, live)``:

    * ``superseded`` -- canceled commits EVERY content path of which is superseded
      on the spine: a later survivor touched the path and line attribution
      (:class:`~specify_cli.consolidation.line_attribution.LineAttribution`, #6309)
      finds none of the commit's change in the carrier lane's final state — no
      non-trivial line still attributed to it, no deletion of it still in effect.
      Nothing of such a commit is the lane's final state, so nothing of it ships.
      A survivor that appended to, partially reworked or renamed the path keeps the
      canceled lines, so the commit is NOT superseded.
    * ``live`` -- final path -> :class:`LiveCanceledContent` for every path a
      canceled commit touched whose change still lives in the lane's final state.
      A path a carrier commit renamed is reported at its new name.

    A merge commit neither supersedes nor is superseded (its first-parent diff can
    carry the canceled content itself). A canceled commit that touches no content
    path is not superseded: it stays out of the approved claim, as before. Raises
    :class:`GitProbeError` when a commit cannot be read or attributed; the caller
    decides.
    """
    # Nothing older than the oldest canceled commit can supersede or be canceled
    # content, so the walk (the same per-commit step as :func:`_canceled_content_walk`)
    # ends there; a spine without a canceled commit reads nothing.
    oldest_canceled = max((idx for idx, sha in enumerate(spine) if sha in canceled_commits), default=-1)
    if oldest_canceled < 0:
        return frozenset(), {}
    final_ref = spine[0]  # newest-first: the carrier lane's final state for every path
    attribution = LineAttribution(repo_root)
    floor = spine[oldest_canceled]  # one blame per path covers every canceled commit
    on_spine = canceled_commits.intersection(spine)  # never approved rework of a deletion's spot
    survivor_paths: set[str] = set()
    superseded: set[str] = set()
    newest_canceled: dict[str, tuple[str, str | None]] = {}
    for _idx, sha, paths in _content_commits(repo_root, spine[: oldest_canceled + 1], is_bookkeeping, {}):
        if sha not in canceled_commits:
            survivor_paths.update(paths)
            continue
        # A path no later survivor touched is still this commit's (or a newer canceled
        # commit's); a survivor-touched path is judged by line attribution (#6309).
        locations: list[tuple[str, str | None]] = []
        for path in paths:
            if path not in survivor_paths:
                locations.append((path, None))
                continue
            survival = attribution.survival((sha,), path, final_ref, floor=floor, other_canceled=on_spine)
            if survival.survives and survival.final_path is not None:
                locations.append((survival.final_path, path if survival.final_path != path else None))
        if paths and not locations:
            superseded.add(sha)
        for final_path, renamed_from in locations:
            newest_canceled.setdefault(final_path, (sha, renamed_from))
    live = {path: LiveCanceledContent(sha, path_state_at(repo_root, final_ref, path), renamed_from) for path, (sha, renamed_from) in newest_canceled.items()}
    return frozenset(superseded), live


__all__ = [
    "AttributionOutcome",
    "Attributed",
    "Unattributable",
    "UnattributableReason",
    "CanceledPathState",
    "canceled_spine_content",
    "approval_window_open_stamp",
    "first_governed_open_stamp",
    "GapEntry",
    "lacks_lane_head_stamps",
    "lane_dependency_merges",
    "lane_exempt_commits",
    "lane_never_started",
    "lane_own_commits",
    "merges_in_canceled_windows",
    "resolve_canceled_wp",
]
