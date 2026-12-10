"""Git helpers: availability detection, the backend enum and reflog entries.

The standalone ``git_*`` probes live in :mod:`specify_cli.core.vcs.git`.
"""

from __future__ import annotations

from .detection import is_git_available
from .types import OperationInfo, VCSBackend

__all__ = [
    "OperationInfo",
    "VCSBackend",
    "is_git_available",
]
