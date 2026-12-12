"""The explicit two-partition migration ledger (ADR 2026-10-17-1).

The ledger is the execution authority for "already applied". It is two
append-only JSONL files, partitioned by whether a migration's effect is tracked
or clone-local:

* ``.kittify/migration-ledger.jsonl`` — tracked; authority for migrations whose
  ``clone_local_effect`` is False (the effect travels with the commit).
* ``.kittify/migrations/clone-local.jsonl`` — per-clone, inside the already
  IGNORED ``.kittify/migrations/`` surface; authority for migrations whose
  ``clone_local_effect`` is True (the effect — ``.git/info/exclude``,
  ``git config --local``, ``.git/hooks`` — does not travel).

``clone_local_effect`` is the **routing key**: it decides which partition a
record is written to and read from.

Durability (NFR-001): every append is a full-file atomic rewrite via
``specify_cli/core/atomic.py`` (→ ``kernel.atomic``), never ``O_APPEND`` — a
crash leaves a valid old-or-new ledger, never a torn/partial file.

Concurrency (#6613, ADR ``2026-10-17-1`` §1 as amended 2026-10-30): a
read-modify-write with no lock lets two ``upgrade``/``migrate`` processes on one
checkout read the same lines, and the second ``os.replace`` then drops the
first's record — a lost ``success`` record silently re-selects an applied
migration. Every append therefore holds a dedicated sidecar lock
(:func:`ledger_lock_path`) across its read and its write, taken through the
canonical ``kernel.locks.machine_file_lock`` primitive the ADR names as the
extension point. Bounded wait (:data:`LEDGER_LOCK_TIMEOUT_S`), and a wait that
expires raises :class:`MigrationLedgerLockTimeoutError` having appended nothing.

The lock is per ledger **file**, not per repository: the file is what can lose a
record, and a git-keyed lock would both over-serialize unrelated checkouts and
need a git invocation on a path that must also run outside a repository. It is
never the payload itself — the primitive writes its own record into the file it
locks and truncates it on release — and it never lives in the checkout at all:
it sits in the per-user machine lock directory (:func:`ledger_lock_path`), keyed
by a digest of the ledger file's resolved path. A lock inside the repository is
an untracked ``git status`` entry whenever ``.gitignore`` lacks the 3.2.4 entry,
so ``upgrade`` would dirty a clean checkout.

This module must NOT import ``base.py``: it reaches migration identity and
``content_hash_sources`` through defensive ``getattr`` so it works whether or
not those ClassVars exist yet (they land in WP02).
"""

from __future__ import annotations

import hashlib
import inspect
import json
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from kernel.clock import datetime, now_utc, parse_iso
from kernel.content_digest import sha256_digest
from kernel.locks import LockAcquireTimeout, machine_file_lock
from kernel.user_dirs import user_state_dir

from specify_cli.core.atomic import atomic_write
from specify_cli.core.git_ops import is_git_repo
from specify_cli.version_utils import get_version

from .metadata import _LEGACY_MIGRATION_ID_MAP

#: Tracked partition — a sibling of ``metadata.yaml`` (confirmed not git-ignored).
TRACKED_LEDGER_RELPATH = ".kittify/migration-ledger.jsonl"
#: Per-clone partition — inside the already-IGNORED ``.kittify/migrations/`` surface.
CLONE_LOCAL_LEDGER_RELPATH = ".kittify/migrations/clone-local.jsonl"
#: Folder, under the per-user state directory, that holds every ledger lock
#: file. Machine scope, never the checkout: a lock inside the repository is an
#: untracked file in ``git status`` whenever ``.gitignore`` lacks the entry.
LEDGER_LOCK_SUBPATH = ("spec-kitty", "locks", "migration-ledger")

# Record field keys (hoisted; S1192).
_K_ID = "id"
_K_APPLIED_AT = "applied_at"
_K_RESULT = "result"
_K_IDENTITY = "identity"
_K_CONTENT_HASH = "content_hash"
_K_CLI_VERSION = "cli_version"
_K_CLONE_LOCAL = "clone_local"
_K_SUPERSEDED_BY = "superseded_by"

#: Suffix of the dedicated lock-only sidecar taken around a partition's
#: read-modify-write. Never the payload path itself: ``kernel.locks`` writes its
#: own record into the file it locks and truncates it on release (kernel G3).
_LOCK_SUFFIX = ".lock"
#: Bounded wait for the ledger lock. Far above one atomic rewrite (a read of a
#: few hundred JSONL lines plus one ``os.replace``), far below a hang that would
#: leave an operator staring at an upgrade.
LEDGER_LOCK_TIMEOUT_S: float = 30.0


class MigrationLedgerLockTimeoutError(RuntimeError):
    """The ledger lock was not acquired within ``LEDGER_LOCK_TIMEOUT_S``; nothing was appended."""


def ledger_lock_path(ledger_path: Path | str) -> Path:
    """The lock-only sidecar for *ledger_path*, in the machine lock directory.

    ``<user state dir>/spec-kitty/locks/migration-ledger/<sha256(resolved ledger
    path)[:32]>.lock``: a dedicated sidecar (deliberately not the payload, which
    ``kernel.locks`` would truncate) kept OUT of the repository, so it can never
    be a ``git status`` entry nor reach an upgrade autocommit, whatever the
    project's ``.gitignore`` says. Keyed by a digest of the ledger file's
    resolved absolute path, so the two partitions — and two projects — take
    distinct locks and unrelated appends never exclude each other. No git is
    consulted, so it works outside a repository.
    """
    digest = hashlib.sha256(str(Path(ledger_path).resolve()).encode("utf-8")).hexdigest()[:32]  # noqa: TID251 - a path-keyed lock file name, not charter content (hash_content would normalise the path)
    return user_state_dir().joinpath(*LEDGER_LOCK_SUBPATH) / (digest + _LOCK_SUFFIX)


@contextmanager
def _ledger_lock(ledger_path: Path) -> Iterator[Path]:
    """Hold the exclusive lock for *ledger_path*'s read-modify-write; yield the lock file.

    Blocking with a bounded wait (``LEDGER_LOCK_TIMEOUT_S``): a second appender
    waits for the in-flight writer instead of failing instantly, and a holder
    that never releases surfaces as :class:`MigrationLedgerLockTimeoutError`
    rather than a hang. ``reentrant=True`` is the primitive's own per-thread
    re-entrancy, so a nested append from the holding thread neither deadlocks
    nor takes the OS lock twice.
    """
    lock_path = ledger_lock_path(ledger_path)
    try:
        with machine_file_lock(lock_path, blocking=True, timeout_s=LEDGER_LOCK_TIMEOUT_S, reentrant=True):
            yield lock_path
    except LockAcquireTimeout as exc:
        raise MigrationLedgerLockTimeoutError(
            f"{lock_path}: the migration ledger lock was not acquired within {LEDGER_LOCK_TIMEOUT_S}s, "
            "so nothing was appended. Another spec-kitty process is writing this ledger; retry when it finishes."
        ) from exc


_PARTITION_TRACKED = "tracked"
_PARTITION_CLONE_LOCAL = "clone-local"


@dataclass
class LedgerRecord:
    """One append-only ledger record (FR-003).

    ``clone_local`` is serialized only when True: a tracked record omits the
    key entirely; a per-clone record carries ``clone_local: true``.

    ``superseded_by`` is serialized only when set: the runner sets it on the
    record of a superseded substitute's own run (``supersession.py``), so its
    ``skipped`` reads apart from a ``skipped`` the shipped migration itself
    recorded, which the adoption backfill copies unmarked (#6629).
    """

    id: str
    applied_at: datetime
    result: str
    identity: str
    content_hash: str
    cli_version: str
    clone_local: bool = False
    superseded_by: str = ""

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            _K_ID: self.id,
            _K_APPLIED_AT: self.applied_at.isoformat(),
            _K_RESULT: self.result,
            _K_IDENTITY: self.identity,
            _K_CONTENT_HASH: self.content_hash,
            _K_CLI_VERSION: self.cli_version,
        }
        if self.clone_local:
            payload[_K_CLONE_LOCAL] = True
        if self.superseded_by:
            payload[_K_SUPERSEDED_BY] = self.superseded_by
        return payload

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> LedgerRecord:
        record_id = data[_K_ID]
        return cls(
            id=record_id,
            applied_at=parse_iso(data[_K_APPLIED_AT]),
            result=data[_K_RESULT],
            identity=data.get(_K_IDENTITY, record_id),
            content_hash=data.get(_K_CONTENT_HASH, ""),
            cli_version=data.get(_K_CLI_VERSION, "unknown"),
            clone_local=bool(data.get(_K_CLONE_LOCAL, False)),
            superseded_by=str(data.get(_K_SUPERSEDED_BY, "")),
        )


def current_cli_version() -> str:
    """The CLI version to stamp on a record (robust; never raises)."""
    return str(get_version())


def _migration_id_of(migration: object) -> str:
    # `migration` is typed `object` by deliberate design (see the module
    # docstring: the ledger must not import base.py); every real caller passes a
    # BaseMigration, which always carries `migration_id`.
    return str(migration.migration_id)  # type: ignore[attr-defined]


def _identity_of(migration: object) -> str:
    """The stable drift key: ``identity`` ClassVar if present (WP02), else ``migration_id``."""
    return str(getattr(migration, "identity", None) or _migration_id_of(migration))


def _migration_module_file(migration: object) -> Path:
    source = inspect.getsourcefile(type(migration)) or inspect.getfile(type(migration))
    return Path(source)


def _resolve_source(migration: object, name: str) -> Path:
    candidate = Path(name)
    if candidate.is_absolute():
        return candidate
    return _migration_module_file(migration).parent / name


def compute_content_hash(migration: object) -> str:
    """``sha256:<hex>`` over the migration's defining source bytes (D2).

    By default the single defining module file; when the migration declares a
    ``content_hash_sources`` tuple, the sorted-concatenated bytes of those
    files (module-relative or absolute) — deterministic regardless of the
    declaration order.
    """
    sources: tuple[str, ...] = getattr(migration, "content_hash_sources", ())
    if sources:
        paths = sorted((_resolve_source(migration, name) for name in sources), key=str)
        data = b"".join(path.read_bytes() for path in paths)
    else:
        data = _migration_module_file(migration).read_bytes()
    return sha256_digest(data)


def build_record(
    migration: object,
    result: str,
    *,
    cli_version: str | None = None,
    applied_at: datetime | None = None,
    superseded_by: str = "",
) -> LedgerRecord:
    """Build a record for *migration*, routing-key and drift fields filled in.

    Identity and ``clone_local`` are read via defensive ``getattr`` so this
    never import-depends on ``base.py``. *superseded_by* marks a superseded
    substitute's own outcome; a record copied from legacy history leaves it empty.
    """
    return LedgerRecord(
        id=_migration_id_of(migration),
        applied_at=applied_at or now_utc(),
        result=result,
        identity=_identity_of(migration),
        content_hash=compute_content_hash(migration),
        cli_version=cli_version or current_cli_version(),
        clone_local=bool(getattr(migration, "clone_local_effect", False)),
        superseded_by=superseded_by,
    )


def _parse_records(lines: list[str]) -> list[LedgerRecord]:
    records: list[LedgerRecord] = []
    for line in lines:
        try:
            records.append(LedgerRecord.from_dict(json.loads(line)))
        except (ValueError, KeyError):
            continue  # a malformed line is skipped, not fatal
    return records


class LedgerEvidenceError(ValueError):
    """A ledger partition is present but cannot serve as evidence of what wrote it."""


def recorded_cli_versions(project_root: Path | str) -> list[str] | None:
    """The ``cli_version`` of every record in both partitions, read strictly.

    Returns ``None`` when neither partition exists. Unlike the selection read,
    which skips a malformed line, this read raises :class:`LedgerEvidenceError`
    when a present partition cannot be read or holds a line that is not a
    well-formed record: such a file says nothing reliable about the release
    that wrote it.
    """
    ledger = MigrationLedger(project_root)
    paths = [path for path in (ledger.tracked_path, ledger.clone_local_path) if path.exists()]
    if not paths:
        return None
    versions: list[str] = []
    for path in paths:
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            raise LedgerEvidenceError(f"{path.name} cannot be read: {exc}") from exc
        for number, line in enumerate(text.splitlines(), start=1):
            if not line.strip():
                continue
            try:
                data = json.loads(line)
                record = LedgerRecord.from_dict(data)
            except (ValueError, KeyError, TypeError, AttributeError) as exc:
                raise LedgerEvidenceError(f"line {number} of {path.name} is not a ledger record") from exc
            versions.append(record.cli_version)
    return versions


def _normalize_records(records: list[LedgerRecord]) -> list[LedgerRecord]:
    """Apply legacy-id normalization on read and collapse aliases to one record (FR-009)."""
    by_id: dict[str, LedgerRecord] = {}
    for record in records:
        canonical = _LEGACY_MIGRATION_ID_MAP.get(record.id, record.id)
        by_id[canonical] = record if canonical == record.id else replace(record, id=canonical)
    return list(by_id.values())


@dataclass(frozen=True)
class LedgerReportRow:
    """One assembled report row — the single shape WP03's surface and ``--json`` consume (D2)."""

    id: str
    identity: str
    partition: str
    applied: bool
    result: str | None
    drift: bool | None
    in_place_here: bool | None


class MigrationLedger:
    """Read/append the two-partition ledger, routed by ``clone_local_effect``."""

    def __init__(self, project_root: Path | str) -> None:
        self.project_root = Path(project_root)

    @property
    def tracked_path(self) -> Path:
        return self.project_root / TRACKED_LEDGER_RELPATH

    @property
    def clone_local_path(self) -> Path:
        return self.project_root / CLONE_LOCAL_LEDGER_RELPATH

    def _path_for(self, clone_local: bool) -> Path:
        return self.clone_local_path if clone_local else self.tracked_path

    @staticmethod
    def _read_raw_lines(path: Path) -> list[str]:
        try:
            text = path.read_text(encoding="utf-8")
        except OSError:
            return []
        return [line for line in text.splitlines() if line.strip()]

    def _read(self, path: Path) -> list[LedgerRecord]:
        return _normalize_records(_parse_records(self._read_raw_lines(path)))

    def read_tracked(self) -> list[LedgerRecord]:
        return self._read(self.tracked_path)

    def read_clone_local(self) -> list[LedgerRecord]:
        return self._read(self.clone_local_path)

    def read_all(self) -> list[LedgerRecord]:
        return self.read_tracked() + self.read_clone_local()

    def applicable_records_for(self, migration: object) -> list[LedgerRecord]:
        """Records from the partition that is authoritative for *migration* (routing key)."""
        return self._read(self._path_for(bool(getattr(migration, "clone_local_effect", False))))

    def append(self, record: LedgerRecord) -> None:
        """Append *record* via a locked full-file atomic rewrite (NFR-001 — no O_APPEND)."""
        self._append_lines(self._path_for(record.clone_local), [json.dumps(record.to_dict(), ensure_ascii=False)])

    def append_many(self, records: list[LedgerRecord]) -> None:
        """Append *records* with one locked full-file atomic rewrite per partition.

        A crash leaves each partition with all of its new records or none,
        never a prefix (the adoption backfill relies on this, #6431). The
        partitions are written one after the other, each under its own lock:
        no code path ever holds one partition's lock while taking the other's,
        so there is no lock order to get wrong.
        """
        for clone_local in (False, True):
            batch = [record for record in records if record.clone_local == clone_local]
            if not batch:
                continue
            self._append_lines(
                self._path_for(clone_local),
                [json.dumps(record.to_dict(), ensure_ascii=False) for record in batch],
            )

    def _append_lines(self, path: Path, new_lines: list[str]) -> None:
        """Read *path*, add *new_lines*, and replace it atomically — holding its lock throughout.

        The single site of the read-modify-write: the read and the ``os.replace``
        must happen inside one lock hold, or a concurrent appender writes a file
        built from the same pre-append read (#6613).
        """
        with _ledger_lock(path):
            lines = self._read_raw_lines(path)
            lines.extend(new_lines)
            atomic_write(path, "\n".join(lines) + "\n", mkdir=True)

    def recorded_ids_for(self, migration: object) -> set[str]:
        return {record.id for record in self.applicable_records_for(migration)}

    def drift_for(self, migration: object) -> bool | None:
        """Recorded-hash vs current-hash by ``identity``; ``None`` when not recorded (D2, audit only)."""
        identity = _identity_of(migration)
        match = next((r for r in self.applicable_records_for(migration) if r.identity == identity), None)
        if match is None:
            return None
        return match.content_hash != compute_content_hash(migration)


#: The ledger result that settles a migration; the single source of the success-only
#: "applied" rule, shared with ``registry.migration_settled``.
SETTLED_RESULT = "success"

#: The ledger result a re-evaluation records when it finds nothing to do. It never
#: settles a migration and never replaces a held :data:`SETTLED_RESULT` (#6688).
SKIPPED_RESULT = "skipped"


def _safe_detect(migration: object, project_root: Path) -> bool:
    detect = getattr(migration, "detect", None)
    if detect is None:
        return False
    try:
        return bool(detect(project_root))
    except Exception:  # noqa: BLE001 - report assembly never fails on one migration's detect()
        return False


def clone_local_effect_in_place(migration: object, project_root: Path | str) -> bool:
    """True only when a clone-local migration's effect is verifiably present on this checkout.

    The single predicate the init seed and the adoption backfill use before they
    record a clone-local migration as settled without running it. A clone-local
    effect lives in the git directory (``.git/info/exclude``,
    ``git config --local``, ``.git/hooks``), so with no git repository it cannot
    be present: a ``detect()`` that reports "nothing to do" there only means
    "nothing to do YET" (#6431, the "interrupted upgrade" scenario: ``init``
    outside git must leave the step pending for the first upgrade after
    ``git init``). Otherwise ``detect()`` False means the old state is gone, so
    the effect is in place. A ``detect()`` error reads as "not in place", so the
    migration stays pending rather than being wrongly settled.
    """
    root = Path(project_root)
    if not is_git_repo(root):
        return False
    detect = getattr(migration, "detect", None)
    if detect is None:
        return False
    try:
        return not detect(root)
    except Exception:  # noqa: BLE001 - one migration's flaky probe must leave it pending, never fail the caller
        return False


def assemble_report(migrations: Sequence[object], project_root: Path | str) -> list[LedgerReportRow]:
    """Assemble declared/applied/partition/in-place/drift rows for the read surface (D2).

    ``in_place_here`` is meaningful only for a clone-local migration: ``detect()``
    True means the OLD state is present (effect absent), so in-place is ``not
    detect()``. For a tracked migration it is ``None``.
    """
    ledger = MigrationLedger(project_root)
    root = Path(project_root)
    rows: list[LedgerReportRow] = []
    for migration in migrations:
        clone_local = bool(getattr(migration, "clone_local_effect", False))
        identity = _identity_of(migration)
        match = next(
            (r for r in ledger.applicable_records_for(migration) if r.identity == identity),
            None,
        )
        rows.append(
            LedgerReportRow(
                id=_migration_id_of(migration),
                identity=identity,
                partition=_PARTITION_CLONE_LOCAL if clone_local else _PARTITION_TRACKED,
                applied=match is not None and match.result == SETTLED_RESULT,
                result=match.result if match else None,
                drift=ledger.drift_for(migration) if match is not None else None,
                in_place_here=(not _safe_detect(migration, root)) if clone_local else None,
            )
        )
    return rows


@dataclass(frozen=True)
class RetiredLedgerRow:
    """A ledger record whose migration this release no longer ships.

    Its history stays readable: the record names the step, the partition it
    was written to, its result and the CLI release that wrote it.
    """

    id: str
    partition: str
    result: str
    cli_version: str


def retired_records(migrations: Sequence[object], project_root: Path | str) -> list[RetiredLedgerRow]:
    """Records, in both partitions, of migrations no longer declared (removed below the upgrade floor).

    A record matches a declared migration by its id or its drift identity; every
    other record is reported as retired, never dropped or treated as an error.
    """
    declared = {_migration_id_of(m) for m in migrations} | {_identity_of(m) for m in migrations}
    ledger = MigrationLedger(project_root)
    rows: list[RetiredLedgerRow] = []
    for partition, records in ((_PARTITION_TRACKED, ledger.read_tracked()), (_PARTITION_CLONE_LOCAL, ledger.read_clone_local())):
        for record in records:
            if record.id in declared or record.identity in declared:
                continue
            rows.append(RetiredLedgerRow(id=record.id, partition=partition, result=record.result, cli_version=record.cli_version))
    return rows
