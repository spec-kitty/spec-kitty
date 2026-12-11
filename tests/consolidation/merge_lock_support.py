"""Merge-lock states for tests (#8097): a live holder in another process, and a killed run's leftover.

Liveness is the OS lock's, never the holder record's. A *live* holder is simulated by an OS lock on
the lock-only file through a separate open file (``flock`` excludes it exactly like a second
process); a *killed* run leaves only its holder record, which proves nothing.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from kernel.locks import SyncMachineFileLock
from specify_cli.consolidation.state import _os_lock_path
from specify_cli.consolidation.workspace import get_merge_runtime_dir

_RECORD_FILE = "lock"


def leave_killed_run_record(lock_id: str, repo: Path, *, owner_token: str | None = None, body: str | None = None) -> Path:
    """The holder record a killed run leaves behind; no process holds the lock."""
    record = get_merge_runtime_dir(lock_id, repo) / _RECORD_FILE
    record.parent.mkdir(parents=True, exist_ok=True)
    record.write_text(body if body is not None else json.dumps({"owner_token": owner_token, "acquired_at": "2026-12-11T00:00:00+00:00"}), encoding="utf-8")
    return record


@contextmanager
def held_by_another_process(lock_id: str, repo: Path, *, owner_token: str | None = None, body: str | None = None) -> Iterator[None]:
    """A live holder that is not this process's :func:`acquire_merge_lock` (its own open file, its own record)."""
    lock = SyncMachineFileLock(_os_lock_path(lock_id, repo))
    lock.__enter__()
    try:
        leave_killed_run_record(lock_id, repo, owner_token=owner_token, body=body)
        yield
    finally:
        lock.__exit__(None, None, None)
