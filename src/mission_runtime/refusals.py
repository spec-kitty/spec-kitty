"""Typed refusals of Mission resolution that the seam and its callers share.

A caller of the placement seam has to catch these. They are defined here, in
the package that owns the seam, so the seam and the layers above it name one
type from one place. ``specify_cli.missions._read_path_resolver`` re-exports
both classes, so existing imports and ``except`` clauses match the same class
objects.

:class:`~mission_runtime.resolution.ActionContextError` is the third member of
the vocabulary and is exported beside these on the package root. The two
coordination refusals that subclass :class:`StatusReadPathNotFound`
(``CoordinationBranchDeleted`` and ``CoordinationWorktreeUnmaterialized``) stay
in ``specify_cli.coordination.surface_resolver``: their constructors compose a
recovery text from coordination state that this package does not own.

Standard library only.
"""

from __future__ import annotations

from pathlib import Path

__all__ = ["MissionSelectorAmbiguous", "StatusReadPathNotFound"]

_STATUS_READ_PATH_NOT_FOUND_CODE = "STATUS_READ_PATH_NOT_FOUND"
_MISSION_AMBIGUOUS_SELECTOR_CODE = "MISSION_AMBIGUOUS_SELECTOR"


class MissionSelectorAmbiguous(Exception):
    """A mission handle (mid8 / numeric prefix / human slug) matched more than
    one mission.

    Carries a stable ``error_code`` (``MISSION_AMBIGUOUS_SELECTOR``) so callers
    route on it without string parsing. This is the C-CTX-4 / C-009
    no-silent-fallback path: an ambiguous selector is an explicit, structured
    error — never a silent pick of a wrong-but-plausible mission directory.
    """

    error_code: str = _MISSION_AMBIGUOUS_SELECTOR_CODE

    def __init__(self, *, handle: str, candidates: list[str]) -> None:
        self.handle = handle
        self.candidates = candidates
        super().__init__(
            f"Mission handle {handle!r} matches multiple missions: {', '.join(candidates)}. Re-run with a more specific handle (full slug or full mission_id)."
        )


class StatusReadPathNotFound(Exception):
    """Neither the coordination worktree nor the primary checkout carries
    the requested mission directory.

    Carries a stable ``error_code`` (``STATUS_READ_PATH_NOT_FOUND``) so
    callers can route on it without string parsing.
    """

    error_code: str = _STATUS_READ_PATH_NOT_FOUND_CODE

    def __init__(
        self,
        *,
        repo_root: Path,
        mission_slug: str,
        mid8: str,
        coord_candidate: Path,
        primary_candidate: Path,
    ) -> None:
        self.repo_root = repo_root
        self.mission_slug = mission_slug
        self.mid8 = mid8
        self.coord_candidate = coord_candidate
        self.primary_candidate = primary_candidate
        super().__init__(f"Status read path not found for {mission_slug!r} (mid8={mid8!r}): checked {coord_candidate} and {primary_candidate}")
