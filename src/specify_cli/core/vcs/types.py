"""Types shared by the git helpers."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from kernel.clock import datetime


class VCSBackend(StrEnum):
    """Supported VCS backends."""

    GIT = "git"


@dataclass
class OperationInfo:
    """
    Entry in the operation log (a git reflog entry).
    """

    operation_id: str  # Operation ID or git reflog index
    timestamp: datetime  # When operation occurred
    description: str  # What the operation did
    heads: list[str]  # Commit IDs of all heads after operation
    working_copy_commit: str  # Working copy commit after operation
    is_undoable: bool  # Can this operation be undone?
    parent_operation: str | None  # Previous operation ID
