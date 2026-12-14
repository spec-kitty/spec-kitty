"""Refuse a coordination status write that would drop committed events (#5572).

A rolled-back consolidation byte-restores the coordination worktree's
``status.events.jsonl`` / ``status.json`` to their pre-``done`` bytes while the
coordination branch HEAD still carries the committed ``done`` strand. A status
write built on those bytes commits a log that no longer holds the strand: the
event is silently lost. The transactional door calls
:func:`committed_events_missing_from_worktree` before it opens a coordination
write and refuses, rather than build on a tree that diverges from HEAD this way.
Since #5638 the rollback authority resyncs that checkout to the coordination tip
it leaves in place, so this guard is the backstop for whatever path it misses.

Only *loss* is refused: a worktree log that holds extra, uncommitted lines (an
interrupted write the surgical truncate rollback owns) is not a divergence here.

Fail closed (#5613): a committed log that cannot be read or parsed is refused
(:class:`BookkeepingStatusSurfaceUnreadable`), never reported as "nothing missing".

Repeated event ids in the committed log follow the event-log merge contract
(``status.event_log_merge.merge_event_payloads``): rows that repeat one ``event_id``
with the same payload are one event (the merge already collapses them, and the
reducer keeps one), so they never block a write; rows that share an ``event_id``
over different payloads refuse a status write, because which row is the event cannot be decided.

Since #8096 the question is asked on every surface, not only a coordination worktree:
by the transactional door before any status write, and by the commit door
(``git.commit_helpers.preflight_commit``, through :func:`refuse_status_log_loss`) for
every commit that carries a status log, whichever command built it. The commit door
checks loss of events only: it passes over a committed line that is not an event row
instead of refusing, so it never blocks a commit over damage that commit does not add.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import re
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from kernel.git import GitCommandError, run_git, tree_entry, tree_paths
from kernel.git.read_cache import Depends, cached_git_read, cached_object_read
from specify_cli.coordination.transaction_errors import BookkeepingStatusSurfaceUnreadable, StatusLogDropsCommittedEvents
from specify_cli.core.constants import KITTY_SPECS_DIR
from specify_cli.status import EVENTS_FILENAME, is_migration_actor, jsonl_lines

__all__ = ["committed_events_missing_from_checkout", "committed_events_missing_from_worktree", "refuse_status_log_loss"]


class _InvalidCommittedLog(ValueError):
    """The committed log is not a valid event log; the message says why.

    *seed_conflict* marks the one case with a supported repair: rows that share an
    ``event_id`` over different payloads and were all written by a migration.
    """

    def __init__(self, message: str, *, seed_conflict: bool = False) -> None:
        super().__init__(message)
        self.seed_conflict = seed_conflict


def _is_seed(payload: Any) -> bool:
    """Whether an event row was written by a migration (a reconstruction seed), in either actor shape."""
    actor = payload.get("actor") if isinstance(payload, dict) else None
    return isinstance(actor, (str, dict)) and is_migration_actor(actor)


def _seed_conflict_remedy(worktree_root: Path, mission: str) -> str:
    """How to repair rows of one seed ``event_id`` that two clones or releases wrote differently.

    ``doctor mission-state --fix`` repairs the repository root checkout only, so the
    command is named only for a log that lives there. For a log in a linked worktree
    (a coordination worktree) the same rule is given as steps.
    """
    cause = (
        ". Both rows are migration seeds: two clones, or two releases, restated the same legacy state differently "
        "under one seed id, and both rows were kept in a merge. "
    )
    if (worktree_root / ".git").is_dir():
        return cause + (
            f"Run `spec-kitty doctor mission-state --fix --mission {mission}` in {worktree_root} (it refuses while "
            f"the Mission directory has uncommitted changes): it keeps one row for the id, chosen so that the "
            f"Mission's status does not change and so that every clone keeps the same row whatever the order of the "
            f"rows, and saves each dropped row verbatim under .kittify/mission-state-audit/quarantine/. When no row "
            f"can be chosen that way it says so and changes nothing. Commit the repaired log and the audit trail, "
            f"then retry"
        )
    return cause + (
        f"No command repairs a log in a linked worktree such as {worktree_root} "
        f"(`spec-kitty doctor mission-state --fix` repairs the repository root checkout only). {_MANUAL_SEED_STEPS.format(mission=mission)}"
    )


#: The rule ``doctor mission-state --fix`` applies (``migration.seed_conflict``), as steps
#: for a log that command cannot reach. A hand repair that follows them keeps the row the
#: command would keep; ``tests/coordination/test_seed_conflict_repair_route.py`` pins that.
_MANUAL_SEED_STEPS = (
    "By hand, in that worktree, apply the rule that command applies. "
    "(1) Run `spec-kitty agent status materialize --mission {mission}` and save a copy of the Mission's status.json. "
    "(2) For each row with the id in turn: leave only that row for the id in the log, run the command again and "
    "compare status.json with the copy. "
    "(3) Keep the row for which status.json is the same as the copy. If that holds for more than one row, keep the "
    "one whose line sorts first as plain text (`LC_ALL=C sort`). "
    "(4) If it holds for no row, or if status.json changes when the rows for the id are only put in a different "
    "order, there is no row that is right in every clone: decide which row states the work package correctly, "
    "keep it, and tell the other clones which one. "
    "(5) Save the removed rows outside the log, commit the log there, then retry"
)


def _event_of(line: str) -> tuple[str, Any] | None:
    """The ``event_id`` and payload of one log line, or ``None`` when the line is not an event row.

    An event row is a JSON object whose ``event_id`` is a non-empty string, as the
    event-log merge reads it (``read_event_log_text``).
    """
    try:
        payload = json.loads(line)
    except (ValueError, RecursionError):  # JSONDecodeError, and the decode limits (#7439)
        return None
    if isinstance(payload, dict) and isinstance(payload.get("event_id"), str) and payload["event_id"].strip():
        return payload["event_id"], payload
    return None


def _committed_events(text: str, *, strict: bool) -> dict[str, Any]:
    """The events of a committed log by id, in first-occurrence order, each with its payload.

    A row that repeats an earlier ``event_id`` is the same event and is counted once.
    With *strict* (a status write is about to build on this log) the log must be a valid
    event log: a line that is not an event row, or a repeat of an ``event_id`` over a
    different payload (the merge contract, ``merge_event_payloads``), raises. Without it
    (a commit that only carries the log) a line that is not an event row is passed over:
    it is no event, and the store refuses to read a log that holds one.
    """
    seen: dict[str, Any] = {}
    for line_number, line in jsonl_lines(text):
        if not line.strip():
            continue
        event = _event_of(line)
        if event is None:
            if strict:
                raise _InvalidCommittedLog(f"malformed event-log line {line_number}: {line!r}")
            continue
        event_id, payload = event
        if strict and event_id in seen and seen[event_id] != payload:
            raise _InvalidCommittedLog(
                f"line {line_number} repeats event_id {event_id!r} with a different payload (conflicting rows for one event)",
                seed_conflict=_is_seed(seen[event_id]) and _is_seed(payload),
            )
        seen.setdefault(event_id, payload)
    return seen


def _working_tree_events(path: Path) -> dict[str, Any]:
    """The events the working-tree log at *path* holds, by id, read tolerantly.

    A torn trailing line from an interrupted append is legitimate there and is passed
    over. Only a regular file holds events: a missing path, a directory or a symlink
    (whose target is not what git would commit) holds none.
    """
    data = _regular_file_bytes(path)
    if data is None:
        return {}
    events: dict[str, Any] = {}
    for _, line in jsonl_lines(data.decode("utf-8", "replace")):
        event = _event_of(line)
        if event is not None:
            events.setdefault(event[0], event[1])
    return events


def _regular_file_bytes(path: Path) -> bytes | None:
    """The bytes of the regular file at *path*; ``None`` for a missing path, a directory or a symlink."""
    if path.is_symlink() or not path.is_file():
        return None
    return path.read_bytes()


def _is_blob(data: bytes, oid: str) -> bool:
    """Whether *data* is exactly the content of the git blob *oid* (SHA-1 or SHA-256 object format)."""
    digest = hashlib.new("sha256" if len(oid) == 64 else "sha1", usedforsecurity=False)
    digest.update(b"blob %d\0" % len(data))
    digest.update(data)
    return digest.hexdigest() == oid


def _log_at_head(worktree_root: Path, relative: str, events_path: Path) -> bytes | None:
    """The bytes of the log committed at HEAD, or ``None`` when HEAD does not track it.

    The question is asked by every status write and every commit that carries the log, so
    the read is kept to what the answer needs. The tree entry is one ``ls-tree``, reused
    within a run-scoped git read cache while HEAD is unchanged (a status write asks, then
    its own commit asks again). The content is read by blob id, which names immutable
    content and is cached on that id; when the working-tree file hashes to that id (the
    usual state before a write) its bytes are the content and no process is started.

    Raises:
        GitCommandError: HEAD or the blob could not be read.
        OSError: the working-tree log could not be read.
    """
    entry = cached_git_read(worktree_root, ("status-log-entry", relative), lambda: tree_entry(worktree_root, "HEAD", relative), depends=Depends(head=True))
    if entry is None:
        return None
    oid = entry.oid

    def _content() -> bytes:
        on_disk = _regular_file_bytes(events_path)
        if on_disk is not None and _is_blob(on_disk, oid):
            return on_disk
        return run_git(worktree_root, "cat-file", "blob", oid).stdout

    return cached_object_read(worktree_root, (oid,), ("status-log-blob",), _content)


def _head_is_unborn(worktree_root: Path) -> bool:
    """Whether HEAD names a branch with no commit yet (a fresh repository), as opposed to a broken ref.

    ``for-each-ref`` lists a ref that points at a missing object but not a branch that does
    not exist yet, so an unborn HEAD is told apart from a corrupt one. Any git failure
    answers ``False``: the caller then refuses, failing closed.
    """
    try:
        branch = run_git(worktree_root, "symbolic-ref", "-q", "HEAD").stdout.decode("utf-8", "replace").strip()
        if not branch:
            return False
        listed = run_git(worktree_root, "for-each-ref", "--format=%(refname)", branch).stdout.decode("utf-8", "replace").strip()
    except (GitCommandError, OSError):
        return False
    return listed == ""


def committed_events_missing_from_worktree(worktree_root: Path, events_path: Path) -> list[str]:
    """Event ids committed at the worktree's HEAD but absent from its working-tree log.

    The question a status write asks before it builds on the log. Empty when the log is
    absent at HEAD (nothing committed to lose) or the working tree still holds every
    committed event.

    Raises:
        BookkeepingStatusSurfaceUnreadable: HEAD or its committed log could not be read,
            the committed log is malformed or holds conflicting rows for one event id,
            or the working-tree log could not be read. The loss check cannot be answered, so nothing may be written.
    """
    return _committed_events_missing(worktree_root, events_path, strict=True)


def _committed_events_missing(worktree_root: Path, events_path: Path, *, strict: bool, moved_to: dict[str, Any] | None = None) -> list[str]:
    """Event ids committed at HEAD that the working-tree log lacks (see :func:`_committed_events`).

    With *moved_to* (the events of the log this one moved into), a committed event is
    kept only when that log holds it with an equal payload.
    """
    try:
        relative = events_path.relative_to(worktree_root).as_posix()
    except ValueError:
        return []

    def _unreadable(reason: str) -> BookkeepingStatusSurfaceUnreadable:
        return BookkeepingStatusSurfaceUnreadable(worktree_root=worktree_root, events_path=events_path, reason=reason)

    try:
        committed_blob = _log_at_head(worktree_root, relative, events_path)
    except GitCommandError as exc:
        if _head_is_unborn(worktree_root):
            return []  # no commit yet: nothing committed, nothing to lose (#8096)
        raise _unreadable(f"the log at HEAD could not be read ({exc})") from exc
    except OSError as exc:
        raise _unreadable(f"the working-tree log could not be read ({exc})") from exc
    if committed_blob is None:
        return []
    try:
        committed = _committed_events(committed_blob.decode("utf-8", "replace"), strict=strict)
    except _InvalidCommittedLog as exc:
        remedy = _seed_conflict_remedy(worktree_root, events_path.parent.name) if exc.seed_conflict else ""
        raise _unreadable(f"the log committed at HEAD is not a valid event log ({exc}){remedy}") from exc
    if moved_to is not None:
        return [event_id for event_id, payload in committed.items() if moved_to.get(event_id) != payload]
    try:
        present = _working_tree_events(events_path)
    except OSError as exc:
        raise _unreadable(f"the working-tree log could not be read ({exc})") from exc
    return [event_id for event_id in committed if event_id not in present]


def committed_events_missing_from_checkout(events_path: Path) -> tuple[Path, list[str]] | None:
    """The checkout holding *events_path* and the committed events its working-tree log lacks (#8096).

    For a caller that inspects a status log outside ``BookkeepingTransaction``
    (``agent status validate``, and ``finalize-tasks`` ahead of its two-surface commit): the
    checkout is the git top level of the log's directory, the commit the log would land
    on. ``None`` when the directory is not inside a git checkout, or nothing is missing.

    Raises:
        BookkeepingStatusSurfaceUnreadable: as :func:`committed_events_missing_from_worktree`.
    """
    try:
        toplevel = run_git(events_path.parent, "rev-parse", "--show-toplevel").stdout.decode("utf-8", "replace").strip()
    except (GitCommandError, OSError):
        return None
    root = Path(toplevel).resolve()
    missing = committed_events_missing_from_worktree(root, events_path.resolve())
    return (root, missing) if missing else None


def _may_hide_a_log(worktree_root: Path, path: Path) -> bool:
    """Whether committing *path* could remove a log HEAD holds beneath it.

    True for a path that is no longer a directory tree on disk where HEAD may have one:
    a path that is gone, a symlink, or a regular file standing where a Mission directory
    (or ``kitty-specs`` itself) was. Git commits such a path as the deletion of
    everything HEAD has below it.
    """
    if path.is_symlink() or not path.exists():
        return True
    if not path.is_file():
        return False  # a real directory is refused earlier by the commit door (#6750)
    try:
        parts = path.relative_to(worktree_root).parts
    except ValueError:
        return False
    return len(parts) <= 2 and parts[0] == KITTY_SPECS_DIR


def _status_logs_among(worktree_root: Path, paths: Iterable[Path]) -> list[Path]:
    """The status logs a commit of *paths* would carry.

    A requested ``status.events.jsonl`` itself, and every log HEAD holds under a requested
    path that no longer is a directory on disk (:func:`_may_hide_a_log`): removing or
    replacing a Mission directory removes its log.
    """
    logs = [path for path in paths if path.name == EVENTS_FILENAME]
    hiding: list[str] = []
    for path in paths:
        if path.name != EVENTS_FILENAME and _may_hide_a_log(worktree_root, path):
            with contextlib.suppress(ValueError):  # a path outside the checkout
                hiding.append(path.relative_to(worktree_root).as_posix())
    if hiding:
        try:
            beneath = tree_paths(worktree_root, "HEAD", pathspecs=hiding)
        except (GitCommandError, OSError):
            return logs  # no HEAD tree to expand (an unborn branch)
        hidden = sorted(worktree_root.joinpath(*entry.parts) for entry in beneath if entry.parts and entry.parts[-1] == EVENTS_FILENAME)
        logs.extend(log for log in hidden if log not in logs)
    return logs


#: The ``-<mid8>`` tail of a composed Mission directory. A mid8 is the first eight characters of
#: a ULID (uppercase Crockford base32). Uppercase is what is required here: a slug segment is
#: lowercase, so ``data-pipeline`` is never ``data`` plus a mid8, while Mission ids written by
#: hand outside the Crockford alphabet (they exist in older projects and fixtures) still fold.
_COMPOSED_SUFFIX = re.compile(r"-[0-9A-Z]{8}", re.ASCII)


def _moved_into(removed: Path, logs: Iterable[Path]) -> dict[str, Any]:
    """The events of the log *removed* may have moved into, among the *logs* of the same commit.

    Only one move is recognised: consolidation folding a Mission's composed directory
    ``<slug>-<mid8>`` into its canonical directory ``<slug>`` (or back), under the same
    parent. The suffix must be a mid8 (:data:`_COMPOSED_SUFFIX`), so ``data`` and
    ``data-pipeline`` are two Missions. A log in any other directory is not this
    Mission's log, so it keeps nothing of it.
    """
    events: dict[str, Any] = {}
    for other in logs:
        if other == removed or other.parent.parent != removed.parent.parent:
            continue
        longer, shorter = sorted((removed.parent.name, other.parent.name), key=len, reverse=True)
        if longer.startswith(shorter) and _COMPOSED_SUFFIX.fullmatch(longer[len(shorter) :]):
            with contextlib.suppress(OSError):
                for event_id, payload in _working_tree_events(other).items():
                    events.setdefault(event_id, payload)
    return events


def refuse_status_log_loss(worktree_root: Path, paths: Iterable[Path]) -> None:
    """Refuse a commit that carries a status log which lost events its HEAD has committed (#8096).

    The one check the commit door runs for every commit, so no command that commits a
    status log has to remember it. *paths* are the files about to be committed in
    *worktree_root*; only a ``status.events.jsonl`` among them, or under a requested
    path that no longer is a directory on disk, is examined. A log that is gone from
    disk keeps the events its Mission's other directory holds in the same commit, with
    equal payloads (:func:`_moved_into`), so consolidation's directory fold is not a loss.

    The door protects recorded events and does not judge the log: a committed line that
    is not an event row is passed over instead of refusing the commit, and a repeated
    ``event_id`` counts once. Validity is the status write's question
    (:func:`committed_events_missing_from_worktree`).

    Raises:
        StatusLogDropsCommittedEvents: a working-tree log lacks events committed at HEAD.
        BookkeepingStatusSurfaceUnreadable: HEAD, its committed log or the working-tree
            log could not be read.
    """
    logs = _status_logs_among(worktree_root, paths)
    for path in logs:
        # A log that is gone from disk may have moved into its Mission's other directory.
        gone = not path.exists() and not path.is_symlink()
        missing = _committed_events_missing(worktree_root, path, strict=False, moved_to=_moved_into(path, logs) if gone else None)
        if missing:
            raise StatusLogDropsCommittedEvents(worktree_root=worktree_root, events_path=path, missing_event_ids=missing)
