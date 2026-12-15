"""Where an explicit ``lanes_with_coord`` Mission's PRIMARY partition lives (#7980).

ADR 2026-11-06-3 Amendment 2026-12-03 (accepted 2026-12-04): for an explicit
``lanes_with_coord`` Mission that has not landed, the PRIMARY partition resolves to the
Mission directory in the non-lane checkout holding its planning branch (``target_branch``),
exactly as FR-061 places a default Mission's on its Mission branch. When no checkout holds
that branch, a lookup or PRIMARY read refuses with ``PLANNING_CHECKOUT_MISSING``.

Which Missions are covered is decided in one place, :func:`mission_runtime.explicit_planning_rule_applies`;
this module only finds the branch and its holder, and builds the two refusal kinds:

* :class:`PlanningBranchNotCheckedOutError`, a :class:`MissionNotFoundError`, raised by the
  Mission lookup (``resolve_mission``) on a miss;
* :class:`PlanningMetaNotCheckedOutError`, a :class:`MissionMetaReadError`, raised by a
  PRIMARY read, the fail-closed kind the seam's consumers already handle.

Both carry ``error_code = PLANNING_CHECKOUT_MISSING`` and the one wording,
:func:`mission_runtime.planning_checkout_missing_message`.

Every explicit lookup goes through three public entry points, all built on one verdict
(:func:`explicit_planning_verdict`): :func:`explicit_primary_dir` (raising on ``UNHELD``),
:func:`held_dir` (non-raising on ``UNHELD``, for readers that keep the composed path) and
:func:`root_less_match` (a Mission with no root copy, found by its handle);
:func:`explicit_planning_checkout_root` answers which checkout a held directory is relative to. A read failure
(an unreadable ``meta.json`` or creation event, a failed git call) raises
:class:`MissionMetaReadError` from all three; none of them answers a miss for it.

Cost (NFR-001): a Mission the rule does not cover is decided from the ``meta.json`` already
on disk with no git call; a covered one costs one worktree listing; an unheld one adds the
remote-tracking probe and, when the root has no copy, the committed-copy confirmation. Inside
a run's git read cache scope (``consolidate``) the listing is the shared checkout projection
(``coordination.surface_resolver.worktree_checkouts``, #8003): a repeat costs no process until
a checkout changes, while every other probe here runs each time.
"""

from __future__ import annotations

import json
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from enum import Enum
from pathlib import Path

from kernel.git import LOCAL_REFS_PREFIX, REMOTE_REFS_PREFIX, GitCommandError, blob_at, ref_exists, ref_names, tracked_paths
from kernel.git_anchor import find_git_anchor
from specify_cli.context.mission_resolver import MissionNotFoundError
from specify_cli.core.paths import MissionMetaReadError

__all__ = [
    "HolderKind",
    "PlanningBranchNotCheckedOutError",
    "PlanningMetaNotCheckedOutError",
    "explicit_primary_dir",
    "held_dir",
    "explicit_planning_checkout_root",
    "root_less_match",
]

_KITTY_SPECS = "kitty-specs"
_EVENTS_FILENAME = "status.events.jsonl"
_MISSION_CREATED = "MissionCreated"


class HolderKind(Enum):
    """The verdict of :func:`explicit_planning_verdict`."""

    NOT_COVERED = "not_covered"  # not an explicit lanes_with_coord Mission that has not landed
    ROOT = "root"  # the repository root checkout holds the planning branch: the composed dir is right
    HELD = "held"  # another non-lane checkout holds it: read and write there
    UNHELD = "unheld"  # no checkout holds it (or its copy does not confirm the Mission): refuse


@dataclass(frozen=True)
class PlanningHolderVerdict:
    """Where a Mission's PRIMARY partition is, for the explicit planning-branch rule."""

    kind: HolderKind
    branch: str | None = None
    held_dir: Path | None = None
    holder: Path | None = None  # the checkout root that holds the planning branch (HELD)
    remote: str | None = None
    stale_copy: Path | None = None
    only_copy: bool = False  # ``stale_copy`` is the Mission's only copy: the planning branch carries none
    reason: str | None = None


_NOT_COVERED = PlanningHolderVerdict(HolderKind.NOT_COVERED)


def _message(mission_slug: str, verdict: PlanningHolderVerdict) -> str:
    from mission_runtime import planning_checkout_missing_message

    return planning_checkout_missing_message(
        mission_slug,
        verdict.branch or "",
        remote=verdict.remote,
        stale_copy=verdict.stale_copy,
        only_copy=verdict.only_copy,
        reason=verdict.reason,
    )


class PlanningBranchNotCheckedOutError(MissionNotFoundError):
    """A lookup of a covered Mission whose planning branch no checkout holds (#7980).

    A :class:`MissionNotFoundError`, so every existing handler of a lookup miss still sees a
    miss; ``selector_resolution`` and ``tasks_shared`` report its own code.
    """

    error_code = "PLANNING_CHECKOUT_MISSING"

    def __init__(self, handle: str, mission_slug: str, verdict: PlanningHolderVerdict) -> None:
        self.mission_slug = mission_slug
        self.verdict = verdict
        super().__init__(handle)
        self.args = (_message(mission_slug, verdict),)

    def __str__(self) -> str:
        return str(self.args[0])


class PlanningMetaNotCheckedOutError(MissionMetaReadError):
    """A PRIMARY read of a covered Mission whose planning branch no checkout holds (#7980).

    A :class:`MissionMetaReadError`: the fail-closed kind every PRIMARY-seam consumer already
    handles (``_default_mission_facts`` stays non-raising), and a ``GuardedReadError`` the CLI's
    error hook renders.
    """

    error_code = "PLANNING_CHECKOUT_MISSING"

    def __init__(self, meta_path: Path, mission_slug: str, verdict: PlanningHolderVerdict) -> None:
        message = _message(mission_slug, verdict)
        super().__init__(meta_path, RuntimeError(message))
        self.mission_slug = mission_slug
        self.verdict = verdict
        # the planning-checkout refusal protocol in ``mission_runtime.resolution``: what the planning-lane path reads.
        self.branch = verdict.branch
        self.remote = verdict.remote
        self.args = (message,)

    def __str__(self) -> str:
        return str(self.args[0])


# ---------------------------------------------------------------------------
# Facts
# ---------------------------------------------------------------------------


@contextmanager
def _git_failure_refuses(path: Path) -> Iterator[None]:
    """A failed git read is a refusal (a :class:`MissionMetaReadError`), never "no such Mission" or a missing copy (NFR-002)."""
    try:
        yield
    except GitCommandError as exc:
        raise MissionMetaReadError(path, exc) from exc


def _planning_branch(meta: Mapping[str, object], landed: bool) -> str | None:
    """The explicit rule's planning branch, or ``None`` (a default Mission keeps its own locator)."""
    from mission_runtime import explicit_planning_rule_applies

    target = meta.get("target_branch")
    if explicit_planning_rule_applies(meta.get("topology_source"), meta.get("topology"), target, landed):
        return str(target).strip()
    return None


def _confirms(meta: Mapping[str, object] | None, mission_id: object, branch: str) -> bool | None:
    """Whether *meta* confirms the Mission is covered with planning branch *branch*.

    ``True``: this Mission's, explicit ``lanes_with_coord``, naming *branch*. ``None``: this
    Mission's own copy, but the rule does not cover it (a default or explicit ``coord``
    Mission): not this rule's to refuse. ``False``: absent, unreadable, another Mission's, or a
    covered copy naming another planning branch.
    """
    if not meta or (mission_id and meta.get("mission_id") != mission_id):
        return False
    covered_branch = _planning_branch(meta, landed=False)
    if covered_branch is None:
        return None  # the rule does not cover this Mission (default, explicit coord, legacy)
    # Covered: it confirms only when it names the same planning branch; a covered copy naming
    # another target (rewritten after create) fails the confirmation and refuses (FR-009).
    return covered_branch == branch


def _read_meta_file(path: Path) -> Mapping[str, object] | None:
    from specify_cli.core.paths import load_meta_fail_closed

    meta = load_meta_fail_closed(path)
    return meta or None


def _remote_copy(repo_root: Path, branch: str) -> str | None:
    """The NAME of a remote holding *branch* (as ``PlanningCheckoutMissing.remote``), from the one exact matcher."""
    from specify_cli.core.create_target_switch import remote_tracking_copy

    copy = remote_tracking_copy(repo_root, branch)
    return copy.removesuffix("/" + branch) if copy is not None else None


def _untracked_copy(repo_root: Path, composed: Path) -> Path | None:
    """*composed* when it exists and git tracks none of it (a stale leftover `git switch` would refuse to overwrite)."""
    if not composed.is_dir():
        return None
    rel = composed.relative_to(repo_root).as_posix() if composed.is_relative_to(repo_root) else None
    if rel is None:
        return None
    return None if tracked_paths(repo_root, pathspecs=(rel,)) else composed


def _holder_of(repo_root: Path, branch: str) -> Path | None:
    from specify_cli.status import non_lane_checkout_holding_branch

    return non_lane_checkout_holding_branch(repo_root, branch)


def _parse_creation_event(raw: str, dir_name: str) -> tuple[str, str | None] | None:
    """``(target_branch, mission_id)`` from the first ``MissionCreated`` event in *raw*.

    Raises:
        MissionMetaReadError: a line that is not JSON (fail closed, NFR-002).
    """
    for number, line in enumerate(raw.splitlines(), start=1):
        if not line.strip():
            continue
        try:
            event = json.loads(line)
        except ValueError as exc:
            raise MissionMetaReadError(Path(_KITTY_SPECS, dir_name, _EVENTS_FILENAME), ValueError(f"line {number}: {exc}")) from exc
        if not isinstance(event, dict) or event.get("event_type") != _MISSION_CREATED:
            continue
        payload = event.get("payload")
        target = payload.get("target_branch") if isinstance(payload, dict) else None
        if isinstance(target, str) and target.strip():
            mission_id = payload.get("mission_id") if isinstance(payload, dict) else None
            return target.strip(), mission_id if isinstance(mission_id, str) else None
        return None
    return None


def creation_target_branch(repo_root: Path, dir_name: str) -> tuple[str, str | None] | None:
    """The target recorded by the Mission's ``MissionCreated`` event on its coordination branch.

    Read from the coordination worktree's file when it exists (no git call), else from the
    ``kitty/mission-<dir_name>`` branch (a ref probe, then the blob). ``None`` when neither
    carries one.

    Raises:
        MissionMetaReadError: the file or event is unreadable.
        kernel.git.GitCommandError: git failed (a missing branch or blob is ``None``, never an error).
    """
    from specify_cli.lanes.branch_naming import coord_worktree_path_for_dir, mission_branch_for_dir

    events = coord_worktree_path_for_dir(repo_root, dir_name) / _KITTY_SPECS / dir_name / _EVENTS_FILENAME
    if events.is_file():
        try:
            raw = events.read_text(encoding="utf-8")
        except OSError as exc:
            raise MissionMetaReadError(events, exc) from exc
        return _parse_creation_event(raw, dir_name)
    ref = f"{LOCAL_REFS_PREFIX}{mission_branch_for_dir(dir_name)}"
    try:
        present = ref_exists(repo_root, ref)
    except GitCommandError as exc:
        if _is_no_repository(exc, repo_root):
            return None  # no repository, so no branch to carry a creation event
        raise
    if not present:
        return None
    shown = blob_at(repo_root, ref, f"{_KITTY_SPECS}/{dir_name}/{_EVENTS_FILENAME}")
    if shown is None:
        return None
    return _parse_creation_event(shown.decode("utf-8", "replace"), dir_name)


def _committed_meta(repo_root: Path, branch: str, dir_name: str, remote: str | None) -> Mapping[str, object] | None:
    """The Mission's ``meta.json`` as committed on *branch* (or its remote copy), else ``None`` (absent or undecodable). A git failure raises."""
    from kernel.meta_decode import MetaDecodeError, decode_meta

    ref = f"{LOCAL_REFS_PREFIX}{branch}" if remote is None else f"{REMOTE_REFS_PREFIX}{remote}/{branch}"
    raw = blob_at(repo_root, ref, f"{_KITTY_SPECS}/{dir_name}/meta.json")
    if raw is None:
        return None
    try:
        return decode_meta(raw)
    except MetaDecodeError:
        return None


# ---------------------------------------------------------------------------
# Verdict
# ---------------------------------------------------------------------------


def _verdict_for(repo_root: Path, composed: Path, branch: str, mission_id: object, *, root_copy: bool) -> PlanningHolderVerdict:
    """HELD / ROOT / UNHELD (or NOT_COVERED, when the Mission's own copy says the rule does not cover it)."""
    holder = _holder_of(repo_root, branch)
    if holder is not None and holder.resolve() == repo_root.resolve():
        return PlanningHolderVerdict(HolderKind.ROOT, branch=branch)
    if holder is not None:
        held = holder / _KITTY_SPECS / composed.name
        confirmed = _confirms(_read_meta_file(held) if (held / "meta.json").is_file() else None, mission_id, branch)
        if confirmed is True:
            return PlanningHolderVerdict(HolderKind.HELD, branch=branch, held_dir=held, holder=holder)
        if confirmed is None:
            return _NOT_COVERED
        return PlanningHolderVerdict(
            HolderKind.UNHELD, branch=branch, reason=f"the checkout holding it ({holder}) carries no copy of this Mission that confirms it"
        )
    return _unheld_verdict(repo_root, composed, branch, mission_id, root_copy=root_copy)


def _unheld_verdict(repo_root: Path, composed: Path, branch: str, mission_id: object, *, root_copy: bool) -> PlanningHolderVerdict:
    """No checkout holds *branch*: the refusal's facts (NFR-001: at most 4 more git calls)."""
    exists = ref_exists(repo_root, f"{LOCAL_REFS_PREFIX}{branch}")
    remote = None if exists else _remote_copy(repo_root, branch)
    if root_copy:
        untracked = _untracked_copy(repo_root, composed)
        only_copy = untracked is not None and not _branch_carries_mission(repo_root, branch, composed.name, remote, mission_id, exists=exists)
        return PlanningHolderVerdict(HolderKind.UNHELD, branch=branch, remote=remote, stale_copy=untracked, only_copy=only_copy)
    if not exists and remote is None:
        return PlanningHolderVerdict(HolderKind.UNHELD, branch=branch, reason="it does not exist in this repository")
    confirmed = _confirms(_committed_meta(repo_root, branch, composed.name, remote), mission_id, branch)
    if confirmed is None:
        return _NOT_COVERED
    if confirmed is False:
        return PlanningHolderVerdict(HolderKind.UNHELD, branch=branch, remote=remote, reason="the planning branch carries no meta.json that confirms this Mission")
    return PlanningHolderVerdict(HolderKind.UNHELD, branch=branch, remote=remote)


def explicit_planning_verdict(repo_root: Path, composed: Path) -> PlanningHolderVerdict:
    """:func:`_explicit_planning_verdict`, where a git failure is a refusal (:class:`MissionMetaReadError`), not a miss."""
    with _git_failure_refuses(composed / "meta.json"):
        return _explicit_planning_verdict(repo_root, composed)


def _branch_carries_mission(repo_root: Path, branch: str, dir_name: str, remote: str | None, mission_id: object, *, exists: bool) -> bool:
    """Whether the planning branch (or its remote copy) commits this Mission's own ``meta.json``.

    When it does, an untracked root copy is a stale duplicate; when it does not, that copy may be
    the Mission's only one (an in-flight #7979 create wrote it where no checkout of the branch was).
    """
    if not exists and remote is None:
        return False
    return _confirms(_committed_meta(repo_root, branch, dir_name, remote), mission_id, branch) is True


def _explicit_planning_verdict(repo_root: Path, composed: Path) -> PlanningHolderVerdict:
    """Where the PRIMARY partition of the Mission composed at *composed* lives, for the explicit rule.

    *composed* is ``<repository root checkout>/kitty-specs/<dir>``. Sources, in order:

    1. the composed ``meta.json`` (no git call to decide coverage; landed per the one landed
       signal, so a landed or legacy Mission is ``NOT_COVERED``);
    2. when the root has no ``meta.json``: a coordination-worktree ``meta.json`` means a default
       Mission (``NOT_COVERED``: FR-061's locator owns it); otherwise the coordination branch's
       ``MissionCreated`` event names the planning branch, confirmed by the Mission's own
       ``meta.json`` (the holder's copy, else the committed one).

    Raises:
        MissionMetaReadError: the composed ``meta.json`` or the creation event is unreadable.
    """
    from mission_runtime import mission_has_landed

    if (composed / "meta.json").is_file():
        try:
            meta = _read_meta_file(composed)
        except MissionMetaReadError:
            # A corrupt root copy keeps today's fail-closed reader verdict downstream (NFR-002):
            # coverage cannot be read from it, so it is not this rule's to decide.
            return _NOT_COVERED
        if not meta or _planning_branch(meta, landed=False) is None:
            return _NOT_COVERED  # decided from the meta in hand: no git call, no landing read
        branch = _planning_branch(meta, mission_has_landed(composed))
        if branch is None:
            return _NOT_COVERED
        return _verdict_for(repo_root, composed, branch, meta.get("mission_id"), root_copy=True)
    from specify_cli.lanes.branch_naming import coord_worktree_path_for_dir

    if (coord_worktree_path_for_dir(repo_root, composed.name) / _KITTY_SPECS / composed.name / "meta.json").is_file():
        return _NOT_COVERED
    created = creation_target_branch(repo_root, composed.name)
    if created is None:
        return _NOT_COVERED
    branch, mission_id = created
    if _mission_branch_records_uncovered(repo_root, composed.name, mission_id):
        return _NOT_COVERED
    return _verdict_for(repo_root, composed, branch, mission_id, root_copy=False)


def _mission_branch_records_uncovered(repo_root: Path, dir_name: str, mission_id: object) -> bool:
    """Whether the Mission branch commits this Mission's own ``meta.json`` and the explicit rule does not cover it (#8176).

    A default Mission's topic branch shares the coordination branch's name, so its
    ``MissionCreated`` event alone does not make it an explicit Mission: its committed
    ``meta.json`` decides, as the coordination worktree's copy does above. Without this a
    default Mission whose root checkout lost its copy was told to switch to its target branch.
    """
    from specify_cli.lanes.branch_naming import mission_branch_for_dir

    branch = mission_branch_for_dir(dir_name)
    if not ref_exists(repo_root, f"{LOCAL_REFS_PREFIX}{branch}"):
        return False
    return _confirms(_committed_meta(repo_root, branch, dir_name, None), mission_id, branch) is None


def _mission_branch_refs(repo_root: Path, pattern: str) -> tuple[str, ...]:
    """The local ``kitty/mission-*`` refs; none when *repo_root* is not a git repository at all (no branch, no covered Mission).

    "No repository" is established by the ``.git`` walk (:func:`kernel.git_anchor.find_git_anchor`:
    absent or harmless residue at and above *repo_root*), never by git's message text: git prints
    the same "not a git repository" when it finds a repository it refuses (a garbled ``.git``, a
    pruned gitdir). A refusal with an anchor present raises, so a held Mission is not read as absent.
    """
    try:
        return ref_names(repo_root, pattern)
    except GitCommandError as exc:
        if _is_no_repository(exc, repo_root):
            return ()
        raise


def _is_no_repository(exc: GitCommandError, repo_root: Path) -> bool:
    """Whether *exc* is git saying there is no repository at *repo_root* (a root that is not a directory included), confirmed by the ``.git`` walk."""
    if not repo_root.is_dir():
        return True
    return "not a git repository" in exc.stderr and find_git_anchor(repo_root) is None


def root_less_candidates(repo_root: Path) -> list[str]:
    """Mission directory names with no root copy that a coordination worktree or ``kitty/mission-*`` branch names.

    The lookup miss path's candidates (one ``for-each-ref``); the listing never calls this.
    """
    from specify_cli.lanes.branch_naming import coord_worktree_glob, mission_branch_ref_glob, mission_dir_of_branch

    specs = repo_root / _KITTY_SPECS
    names: set[str] = set()
    worktrees = repo_root / ".worktrees"
    if worktrees.is_dir():
        for coord in worktrees.glob(coord_worktree_glob()):
            names.update(child.name for child in (coord / _KITTY_SPECS).glob("*") if (child / _EVENTS_FILENAME).is_file())
    branches = (ref.removeprefix(LOCAL_REFS_PREFIX) for ref in _mission_branch_refs(repo_root, mission_branch_ref_glob()))
    names.update(name for name in map(mission_dir_of_branch, branches) if name is not None)
    return sorted(name for name in names if not (specs / name / "meta.json").is_file())


# ---------------------------------------------------------------------------
# The locators
# ---------------------------------------------------------------------------


def held_dir(repo_root: Path, composed: Path, *, root_copy_only: bool = False) -> Path | None:
    """The holder's Mission directory of a covered Mission held elsewhere, else ``None`` -- the non-raising locator.

    ``None`` -- keep *composed* -- for every uncovered Mission and for ``UNHELD`` (the FR-061
    locator's contract: the listing, the root resolver and ``read_primary_meta`` keep the
    composed path). The raising counterpart is :func:`explicit_primary_dir`.
    *root_copy_only* skips a Mission whose repository root checkout has no ``meta.json``
    (the listing and the matched-row lookup, which never discover a root-less Mission).

    Raises:
        MissionMetaReadError: the composed ``meta.json`` or the creation event is unreadable,
            or git failed.
    """
    if root_copy_only and not (composed / "meta.json").is_file():
        return None
    verdict = explicit_planning_verdict(repo_root, composed)
    return verdict.held_dir if verdict.kind is HolderKind.HELD else None


def explicit_planning_checkout_root(repo_root: Path, feature_dir: Path) -> Path:
    """The checkout root *feature_dir* is relative to: *repo_root*, or the checkout holding it (#7980).

    A covered explicit Mission's PRIMARY directory can be in another checkout of its planning
    branch; paths recorded or compared for it (the analysis report's hash inputs, accept's
    dirty-path filter) are relative to that checkout. Read from the verdict's holder, never
    derived from the directory's depth. *repo_root* when *feature_dir* is inside it, and when
    no verdict places *feature_dir* at a holder (so an escaping path still fails closed there).

    Raises:
        MissionMetaReadError: the composed ``meta.json`` or the creation event is unreadable, or git failed.
    """
    if feature_dir.resolve().is_relative_to(repo_root.resolve()):
        return repo_root
    verdict = explicit_planning_verdict(repo_root, repo_root / _KITTY_SPECS / feature_dir.name)
    if verdict.kind is HolderKind.HELD and verdict.holder is not None and verdict.held_dir is not None and verdict.held_dir.resolve() == feature_dir.resolve():
        return verdict.holder
    return repo_root


def explicit_primary_dir(repo_root: Path, composed: Path) -> Path | None:
    """The PRIMARY directory of a covered Mission, ``None`` for any other Mission (FR-008 to FR-010).

    ``composed`` itself when the repository root checkout holds the planning branch, the
    holder's directory when another non-lane checkout does.

    Raises:
        PlanningMetaNotCheckedOutError: no checkout holds the planning branch (``PLANNING_CHECKOUT_MISSING``).
        MissionMetaReadError: the composed ``meta.json`` or the creation event is unreadable.
    """
    verdict = explicit_planning_verdict(repo_root, composed)
    if verdict.kind is HolderKind.HELD:
        return verdict.held_dir
    if verdict.kind is HolderKind.ROOT:
        return composed
    if verdict.kind is HolderKind.UNHELD:
        raise PlanningMetaNotCheckedOutError(composed / "meta.json", composed.name, verdict)
    return None


def _handle_names(handle: str, dir_name: str) -> bool:
    """The index's handle forms over a directory name: full name, mid8, mission id, or the bare human slug."""
    from mission_runtime import handle_names_mission, mid8_from_slug
    from specify_cli.lanes.branch_naming import coord_mission_dir_name

    if handle_names_mission(handle, dir_name):
        return True
    mid8 = mid8_from_slug(dir_name)
    return bool(mid8) and dir_name == coord_mission_dir_name(handle, mid8=mid8)


def root_less_match(repo_root: Path, handle: str) -> tuple[str, PlanningHolderVerdict] | None:
    """The one covered Mission with no root copy that *handle* names, with its verdict, else ``None``.

    The lookup miss path (C1): candidates are coordination-worktree directories and
    ``kitty/mission-*`` branches with no root copy. Only the Mission *handle* names is read, so a
    broken Mission cannot break the lookup of another (C5): no read failure is swallowed here.
    A verdict that cannot be read (an unreadable ``meta.json`` or creation event, a git
    failure) raises, so the lookup refuses instead of answering "No mission found". An
    ambiguous handle answers ``None`` (the ordinary miss).

    Raises:
        MissionMetaReadError: the named Mission's facts cannot be read.
    """
    with _git_failure_refuses(repo_root / _KITTY_SPECS):
        candidates = root_less_candidates(repo_root)
    named = [name for name in candidates if _handle_names(handle, name)]
    if len(named) != 1:
        return None
    name = named[0]
    with _git_failure_refuses(repo_root / _KITTY_SPECS / name / "meta.json"):
        verdict = explicit_planning_verdict(repo_root, repo_root / _KITTY_SPECS / name)
    if verdict.kind in (HolderKind.HELD, HolderKind.UNHELD):
        return name, verdict
    return None
