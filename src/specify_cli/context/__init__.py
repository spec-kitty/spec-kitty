"""Canonical context module for bound identity resolution.

Public API
----------
- ``MissionContext`` -- Frozen dataclass binding project/mission/WP identity.
- ``ContextToken`` -- Lightweight reference to a persisted context file.
- ``resolve_context`` -- Build context from explicit wp_code + mission_slug.
- ``load_context`` -- Load a persisted context by token.
- ``save_context`` -- Persist a MissionContext to disk.
"""

from specify_cli.context.errors import (
    ContextCorruptedError,
    ContextNotFoundError,
    ContextResolutionError,
    FeatureNotFoundError,
    MissingArgumentError,
    MissingIdentityError,
    WorkPackageNotFoundError,
)
from specify_cli.context.models import ContextToken, MissionContext
from specify_cli.context.resolver import resolve_context
from specify_cli.context.store import (
    load_context,
    save_context,
)

__all__ = [
    "ContextCorruptedError",
    "ContextNotFoundError",
    "ContextResolutionError",
    "ContextToken",
    "FeatureNotFoundError",
    "MissingArgumentError",
    "MissingIdentityError",
    "MissionContext",
    "WorkPackageNotFoundError",
    "load_context",
    "resolve_context",
    "save_context",
]
