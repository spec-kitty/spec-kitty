"""InvocationWriter: append-only JSONL writer for invocation audit trail records."""

from __future__ import annotations

import json
import logging
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from kernel.clock import now_utc_iso
from kernel.event_log_append import EventLogSymlinkError, EventLogTornTailError, append_event_log_lines, event_log_lock
from kernel.resolution import resolve_rejecting_loops
from specify_cli.core.utils import ensure_within_any
from specify_cli.invocation.errors import AlreadyClosedError, InvocationError, InvocationWriteError, LegacyRecordError
from specify_cli.invocation.record import (
    OpCompletedEvent,
    OpStartedEvent,
    parse_op_event,
    validate_invocation_id,
)

if TYPE_CHECKING:
    from glossary.chokepoint import GlossaryObservationBundle

EVENTS_DIR = "kitty-ops"
INDEX_PATH = "kitty-ops/ops-index.jsonl"
OP_CLOSURES_FILENAME = "op-closures.jsonl"
OP_CLOSURES_RELATIVE_PATH = Path(EVENTS_DIR) / OP_CLOSURES_FILENAME
#: Permission bits of a new Op-record file (owner read/write only).
_RECORD_MODE = 0o600

#: ``kitty-ops/`` entries that are not per-Op records: the Op index (the
#: performance cache), the lifecycle pairing log, the closure spine and the
#: legacy ``propagation-errors.jsonl``. The first three are owned by this module
#: and ``invocation.lifecycle``; the legacy name is no longer written, but older
#: checkouts may still hold the file and it must never be read as an Op. None of
#: them names an Op.
_NON_OP_FILENAMES = frozenset(
    {
        Path(INDEX_PATH).name,
        "lifecycle.jsonl",
        "propagation-errors.jsonl",
        OP_CLOSURES_FILENAME,
    }
)

# RFC 3986 scheme followed by ``://``. Two or more characters so a Windows
# drive letter (``C:/x``, ``C:\\x``) is never mistaken for a URL scheme (#5270).
_URL_SCHEME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]+://")

logger = logging.getLogger(__name__)


def op_closures_path(repo_root: Path) -> Path:
    """Absolute path of the append-only Op-closure spine under ``repo_root``."""
    return repo_root / OP_CLOSURES_RELATIVE_PATH


def append_op_closure(repo_root: Path, record: OpCompletedEvent) -> Path:
    """Append one closure record to the Op-closure spine; return the path written.

    The spine (``kitty-ops/op-closures.jsonl``) is the sanctioned durable
    surface for doctor-sweep closures (#4397): the sweep's targets are
    pre-existing ``kitty-ops/`` archive records, which are byte-frozen by the
    historical-preservation gate — so a sweep closure is recorded here, as a
    new append-only line, instead of appending a ``completed`` event to the
    per-record file. Append-only like every other spine: never rewrites or
    removes an existing line.
    """
    path = op_closures_path(repo_root)
    path.parent.mkdir(parents=True, exist_ok=True)
    InvocationWriter._append_line_no_follow(path, record.to_jsonl_line())
    return path


def read_op_closures(repo_root: Path) -> list[OpCompletedEvent]:
    """Return all closure records in insertion order; ``[]`` when absent.

    Skips malformed lines rather than raising — a corrupt line surfaces as a
    doctor signal, same tolerance as ``lifecycle.read_lifecycle_records``.
    """
    path = op_closures_path(repo_root)
    if not path.exists():
        return []
    out: list[OpCompletedEvent] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            data = json.loads(line)
            event = parse_op_event(data)
        except (json.JSONDecodeError, ValueError, LegacyRecordError):
            continue
        if isinstance(event, OpCompletedEvent):
            out.append(event)
    return out


def closed_invocation_ids(repo_root: Path) -> set[str]:
    """Invocation ids already closed on the Op-closure spine."""
    return {event.invocation_id for event in read_op_closures(repo_root)}


def _record_has_completed_event(path: Path) -> bool:
    """True when the per-Op record carries a ``completed`` event (read-only, best effort)."""
    try:
        with path.open("r", encoding="utf-8") as handle:
            for raw_line in handle:
                line = raw_line.strip()
                if not line:
                    continue
                try:
                    event = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if isinstance(event, dict) and event.get("event") == "completed":
                    return True
    except (OSError, UnicodeDecodeError):
        # Unreadable or undecodable: not evidence of closure, so the Op stays open.
        return False
    return False


def open_invocation_ids(repo_root: Path) -> set[str]:
    """Invocation ids of the Ops that are still open in *repo_root*.

    An Op is open while its per-record file (``kitty-ops/<id>.jsonl``) exists,
    carries no ``completed`` event, and its id is not on the closure spine
    (``kitty-ops/op-closures.jsonl``). The doctor surface
    (:func:`specify_cli.doctor.ops.list_orphan_ops`) and the local-retention
    engine (:mod:`specify_cli.state.retention`, through :func:`read_ops_roster`)
    read this one rule, so "what closes an Op" has a single owner (#6739).

    A record that cannot be read counts as open: an unreadable file is not
    evidence that the Op's work is over. Files under ``kitty-ops/`` that are not
    per-Op records (the index, the lifecycle log, the closure spine and the
    legacy propagation-error log) contribute no ids.

    Args:
        repo_root: The project root holding ``kitty-ops/``.

    Returns:
        The open invocation ids; empty when ``kitty-ops/`` does not exist.
    """
    return set(read_ops_roster(repo_root).open)


@dataclass(frozen=True)
class OpRoster:
    """The Ops of one checkout as their owner sees them (#6739).

    ``recorded`` holds every invocation id that has a per-Op record; ``open``
    holds the subset whose work is not over. One directory pass answers both, so
    a scanner can judge an Op-scoped item — kept while its Op is open, eligible
    once the Op is closed, unlinked when no record exists — without reading the
    record set twice.
    """

    recorded: frozenset[str]
    open: frozenset[str]


def read_ops_roster(repo_root: Path) -> OpRoster:
    """Read every per-Op record once and report which exist and which are open.

    Args:
        repo_root: The project root holding ``kitty-ops/``.

    Returns:
        The roster; both sets are empty when ``kitty-ops/`` does not exist.
    """
    ops_dir = repo_root / EVENTS_DIR
    if not ops_dir.is_dir():
        return OpRoster(recorded=frozenset(), open=frozenset())
    closed = closed_invocation_ids(repo_root)
    recorded: set[str] = set()
    still_open: set[str] = set()
    for path in ops_dir.glob("*.jsonl"):
        if path.name in _NON_OP_FILENAMES:
            continue
        recorded.add(path.stem)
        if path.stem not in closed and not _record_has_completed_event(path):
            still_open.add(path.stem)
    return OpRoster(recorded=frozenset(recorded), open=frozenset(still_open))


def normalise_ref(ref: str, repo_root: Path) -> str:
    """Repo-relative when resolved path is under repo_root; absolute fallback.

    A ref carrying a URL scheme (``https://…``, ``file://…``, ``s3://…``) is a
    link, not a filesystem path, and is returned verbatim (#5270).

    Note: ``Path(ref).resolve()`` follows symlinks. If the caller supplies a
    symlink that points outside the repository, the resolved target will be
    recorded as an absolute path. Operators supplying ``--artifact`` flags are
    responsible for knowing what their links resolve to; the invocation trail
    faithfully records the resolved target.

    See data-model.md §6.
    """
    if _URL_SCHEME_RE.match(ref):
        return ref
    try:
        path = Path(ref)
        candidate = path if path.is_absolute() else repo_root / path
        resolved = resolve_rejecting_loops(candidate)
    except (OSError, ValueError):
        # OSError covers a symlink loop on every interpreter (#3189); ValueError
        # can occur on paths with embedded null bytes (Python 3.14+).
        return ref
    root = repo_root.resolve()
    try:
        return str(resolved.relative_to(root))
    except ValueError:
        return str(resolved)


class InvocationWriter:
    """Append-only JSONL writer for per-invocation audit trail files.

    Append-only invariant:
    - ``write_started`` uses an exclusive create (``O_EXCL``, mode 0600) under
      the ``kitty-ops`` family lock — raises on ULID collision.
    - ``write_completed`` appends under the same lock (``kernel.event_log_append``).
    - No existing line is ever mutated.
    - The already-closed check prevents double-completion without mutating records.
    """

    def __init__(self, repo_root: Path) -> None:
        self._dir = repo_root / EVENTS_DIR

    def _ensure_dir(self) -> None:
        self._dir.mkdir(parents=True, exist_ok=True)

    def invocation_path(self, invocation_id: str) -> Path:
        """Return the JSONL file path for a given invocation_id.

        Filename is invocation_id ONLY — no profile_id prefix.
        This allows profile-invocation complete to work with --invocation-id alone.
        """
        validated_id = validate_invocation_id(invocation_id)
        candidate = self._dir / f"{validated_id}.jsonl"
        ensure_within_any(candidate, roots=[self._dir])
        if candidate.is_symlink():
            raise ValueError(
                f"Invocation record must not be a symbolic link: {candidate}"
            )
        return candidate

    def _append_validated(
        self,
        path: Path,
        invocation_id: str,
        line: str,
        *,
        refuse_if_completed: bool = False,
    ) -> None:
        """Append *line* to one existing trail after verifying its started-event identity.

        The identity check and the append run under the interim event-log lock
        (#6606), anchored on the ``kitty-ops`` directory so one lock file serves
        every per-Op trail. Nothing is written when the check refuses.
        """

        def check(existing: bytes) -> None:
            try:
                rows = [json.loads(row) for row in existing.decode("utf-8").splitlines() if row.strip()]
            except (json.JSONDecodeError, UnicodeDecodeError) as exc:
                raise InvocationError(f"Invocation record is unreadable: {invocation_id}") from exc
            if not rows or rows[0].get("event") != "started":
                raise InvocationError(f"Invocation record has no started event: {invocation_id}")
            embedded_id = rows[0].get("invocation_id")
            if embedded_id != invocation_id:
                raise InvocationError(f"Invocation record identity mismatch: requested={invocation_id!r}, embedded={embedded_id!r}")
            if refuse_if_completed and any(row.get("event") == "completed" for row in rows):
                raise AlreadyClosedError(invocation_id)

        try:
            # interim-locked-append: retires at the #6193 handover (kernel.event_log_append).
            append_event_log_lines(path, [line], lock_anchor=self._dir, create=False, no_follow=True, mode=_RECORD_MODE, precondition=check)
        except FileNotFoundError as exc:
            raise InvocationError(f"Invocation record not found: {invocation_id}") from exc
        # interim-locked-append: these refusal types retire with kernel.event_log_append at #6193.
        except EventLogSymlinkError as exc:
            raise InvocationWriteError(f"Failed to open invocation record safely: {exc}") from exc
        except EventLogTornTailError as exc:
            raise InvocationError(f"Invocation record is unreadable: {invocation_id} ({exc})") from exc

    @staticmethod
    def _append_line_no_follow(path: Path, line: str) -> None:
        """Append one line without following a pre-planted final symlink.

        Goes through the interim event-log lock (#6606): one locked
        ``O_APPEND`` write, refusing a torn last line.
        """
        # interim-locked-append: retires at the #6193 handover (kernel.event_log_append).
        append_event_log_lines(path, [line], no_follow=True, mode=_RECORD_MODE)

    def _append_to_index(self, record: OpStartedEvent) -> None:
        """Append a lightweight entry to the invocation index.

        The index at ``kitty-ops/ops-index.jsonl`` stores
        ``{invocation_id, profile_id, started_at}`` per line, newest last.
        It powers the O(limit) reverse-scan in ``invocations list`` so that
        command meets NFR-008 (< 200 ms at 10 K files).

        Errors do not fail the Op — the index is a performance aid.  A missing
        index causes ``invocations list`` to fall back to directory scanning,
        which is correct but slower.  A refused append is logged: a torn index
        tail refuses every later row (#6606), and ``invocations list`` reads the
        index while it exists.
        """
        index_path = self._dir / "ops-index.jsonl"
        try:
            index_path.parent.mkdir(parents=True, exist_ok=True)
            entry = json.dumps(
                {
                    "invocation_id": record.invocation_id,
                    "profile_id": record.profile_id,
                    "started_at": record.started_at,
                }
            )
            self._append_line_no_follow(index_path, entry)
        except OSError as exc:
            # The index is a performance aid: degrade, but never silently.
            logger.warning("Op index entry for %s not written to %s: %s", record.invocation_id, index_path, exc)

    def write_started(self, record: OpStartedEvent) -> Path:
        """Write the ``started`` event. Returns the JSONL file path.

        Uses an exclusive create (``O_EXCL``, owner-only mode) to detect ULID
        collision (extremely rare but deterministically safe).

        Also appends a lightweight entry to the invocation index at
        ``kitty-ops/ops-index.jsonl`` for fast reverse-scanning
        by ``spec-kitty invocations list``.
        """
        self._ensure_dir()
        path = self.invocation_path(record.invocation_id)
        try:
            # Exclusive create (O_EXCL) detects a ULID collision (extremely rare).
            # Optional fields (router_confidence, mission_id, wp_id)
            # are omitted when None. The create runs under the trail family's
            # interim lock, so a concurrent append never sees the empty file,
            # and the trail is owner-only (``_RECORD_MODE``) like the index.
            # interim-locked-append: retires at the #6193 handover (kernel.event_log_append).
            with event_log_lock(self._dir):
                fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, _RECORD_MODE)
                with os.fdopen(fd, "w", encoding="utf-8") as f:
                    f.write(record.to_jsonl_line() + "\n")
        except FileExistsError:
            raise InvocationWriteError(
                f"ULID collision on {path} — retry with a new invocation_id"
            )
        except OSError as e:
            raise InvocationWriteError(f"Failed to write invocation record: {e}") from e
        self._append_to_index(record)
        return path

    def write_completed(self, record: OpCompletedEvent) -> Path:
        """Append the ``completed`` event to an existing invocation file.

        Raises ``AlreadyClosedError`` if a completed event already exists (idempotent guard).
        Raises ``InvocationError`` if the invocation file is not found.
        Raises ``InvocationWriteError`` on filesystem failure.
        """
        path = self.invocation_path(record.invocation_id)
        try:
            self._append_validated(path, record.invocation_id, record.to_jsonl_line(), refuse_if_completed=True)
        except (AlreadyClosedError, InvocationError, InvocationWriteError):
            raise
        except OSError as e:
            raise InvocationWriteError(f"Failed to append completed event: {e}") from e
        return path

    def append_correlation_link(
        self,
        invocation_id: str,
        *,
        kind: str = "artifact",
        ref: str | None = None,
        sha: str | None = None,
        at: str | None = None,
    ) -> None:
        """Append an artifact_link or commit_link event to the invocation JSONL.

        Exactly one of ``ref`` or ``sha`` must be provided:
        - ``ref`` → ``{"event": "artifact_link", "kind": <kind>, "ref": <ref>, ...}``
        - ``sha`` → ``{"event": "commit_link", "sha": <sha>, ...}``

        Raises:
            InvocationError: if the invocation JSONL does not exist.
            ValueError: if neither or both of ref/sha are supplied.
            InvocationWriteError: on filesystem write failure.
        """
        if (ref is None) == (sha is None):
            raise ValueError("Exactly one of ref or sha must be provided")
        path = self.invocation_path(invocation_id)
        at_ts = at or now_utc_iso()
        entry: dict[str, object] = {
            "event": "artifact_link" if ref is not None else "commit_link",
            "invocation_id": invocation_id,
            "at": at_ts,
        }
        if ref is not None:
            entry["kind"] = kind
            entry["ref"] = ref
        else:
            entry["sha"] = sha
        try:
            self._append_validated(path, invocation_id, json.dumps(entry))
        except (InvocationError, InvocationWriteError):
            raise
        except OSError as e:
            raise InvocationWriteError(
                f"Failed to append correlation event: {e}"
            ) from e

    def write_glossary_observation(
        self, invocation_id: str, bundle: GlossaryObservationBundle
    ) -> None:
        """Append glossary_checked event to invocation file. Best-effort only.

        This event is ONLY written when ``all_conflicts`` is non-empty OR
        ``error_msg`` is set. Clean invocations (no conflicts, no error) produce
        NO ``glossary_checked`` line in the trail — keeping Tier 1 files minimal.

        Readers that encounter an unknown event type may safely skip this line.
        """
        # Skip clean invocations (no conflicts and no error)
        if not bundle.all_conflicts and bundle.error_msg is None:
            return
        try:
            path = self.invocation_path(invocation_id)
            entry: dict[str, object] = {
                "event": "glossary_checked",
                "invocation_id": invocation_id,
            }
            entry.update(bundle.to_dict())
            self._append_validated(path, invocation_id, json.dumps(entry))
        except (OSError, InvocationError, InvocationWriteError, ValueError):
            pass
