"""Typed refusals that the seam and its callers in other layers share.

Three refusals a caller above or beside the seam has to catch, and four refusal
codes. They are defined here, in the package that owns the seam, so
``mission_runtime``, ``runtime`` and ``specify_cli`` name one type from one place:

* :class:`StatusReadPathNotFound` and :class:`MissionSelectorAmbiguous`, the two
  read-resolution refusals. ``specify_cli.missions._read_path_resolver``
  re-exports both, and ``specify_cli.coordination.surface_resolver`` re-exports
  the first.
* :class:`ClosedPhaseWriteRefused` (#8149), which
  ``specify_cli.coordination.commit_router`` raises and re-exports, and
  ``CONSOLIDATED_CHECKOUT_MISMATCH``, the code it shares with
  ``ActionContextError``; ``mission_runtime.resolution`` still exposes the code.
* The codes of the placement guard against a missing ``meta.json`` (#8176),
  ``MISSION_METADATA_UNRECORDED`` and ``MISSION_METADATA_NOT_CHECKED_OUT``, and
  ``PLANNING_WRITE_REF_UNAVAILABLE``; ``mission_runtime.resolution`` exposes them.

The old import paths stay as re-exports of the same objects, so existing imports
and ``except`` clauses are unaffected.

This is not every refusal ``mission_runtime`` defines.
:class:`~mission_runtime.resolution.ActionContextError` and the planning-lane
refusals (``PlanningCheckoutMissing``, ``PlanningWriteRefUnavailable``) stay in
``resolution.py``, and other modules of the package define their own; those are
exported on the package root. The two coordination refusals that subclass :class:`StatusReadPathNotFound`
(``CoordinationBranchDeleted`` and ``CoordinationWorktreeUnmaterialized``) stay
in ``specify_cli.coordination.surface_resolver``: their constructors compose a
recovery text from coordination state that this package does not own.

Standard library only.
"""

from __future__ import annotations

from pathlib import Path

__all__ = [
    "CLAIM_ON_CONSOLIDATED_MISSION",
    "CONSOLIDATED_CHECKOUT_MISMATCH",
    "MISSION_METADATA_NOT_CHECKED_OUT",
    "MISSION_METADATA_UNRECORDED",
    "PLANNING_WRITE_REF_UNAVAILABLE",
    "ClosedPhaseWriteRefused",
    "MissionSelectorAmbiguous",
    "StatusReadPathNotFound",
]

#: #8149: the code of a closed-phase write whose invoking checkout does not carry the Mission's
#: landing (``assert_consolidated_write_checkout`` raises it as an ``ActionContextError`` code).
#: The one definition; ``mission_runtime.resolution`` and the package root re-export it.
CONSOLIDATED_CHECKOUT_MISMATCH = "CONSOLIDATED_CHECKOUT_MISMATCH"

#: #8231: the code of ``implement``'s refusal to claim a work package of a coordination Mission
#: whose consolidation has closed (:func:`mission_runtime.consolidation_closed`). The one
#: definition; the package root re-exports it.
CLAIM_ON_CONSOLIDATED_MISSION = "CLAIM_ON_CONSOLIDATED_MISSION"

#: #8176: the codes of ``mission_runtime.resolution.MissionMetadataAbsent`` (no ``meta.json`` where a
#: write would land). ``UNRECORDED``: nothing records the Mission. ``NOT_CHECKED_OUT``: refs record
#: it and none names a destination. The class stays beside its base class in ``resolution.py``.
MISSION_METADATA_UNRECORDED = "MISSION_METADATA_UNRECORDED"
MISSION_METADATA_NOT_CHECKED_OUT = "MISSION_METADATA_NOT_CHECKED_OUT"

#: The ``error_code`` of ``mission_runtime.resolution.PlanningWriteRefUnavailable`` (#7860), which
#: a gate that renders the refusal reports (#8176).
PLANNING_WRITE_REF_UNAVAILABLE = "PLANNING_WRITE_REF_UNAVAILABLE"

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


class ClosedPhaseWriteRefused(RuntimeError):
    """#8149: a closed Mission's coordination write cannot land in the invoking checkout.

    ``code`` is ``CONSOLIDATED_CHECKOUT_MISMATCH`` (its branch does not carry the landing) or
    ``PROTECTED_BRANCH_REFUSED`` (its branch is protected); ``str(exc)`` is the rendered text.
    ``branch`` is the invoking checkout's branch when the gate got as far as reading it (the
    protected refusal), else ``""``.

    Raised by ``specify_cli.coordination.commit_router.closed_phase_write_destination``, which
    re-exports the class.
    """

    def __init__(self, code: str, diagnostic: str, *, branch: str = "") -> None:
        super().__init__(diagnostic)
        self.code = code
        self.branch = branch
