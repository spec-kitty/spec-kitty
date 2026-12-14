"""Acceptance-not-recorded refusal for every consolidate (#8241).

``consolidate`` lands a Mission onto its target. Before this check it never read the acceptance
record, so a Mission whose ``accept`` never ran (``meta.json`` with no ``accepted_at``) landed with
exit 0 and "Reconciliation verified". One verdict, read by the entry preflight, the ``--dry-run``
forecast and ``orchestrator-api consolidate-mission``.
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from specify_cli.coordination.types import Refused

#: The Mission has no recorded acceptance (``meta.json`` ``accepted_at`` is absent or empty).
ACCEPTANCE_NOT_RECORDED = "ACCEPTANCE_NOT_RECORDED"


def acceptance_not_recorded_refusal(main_repo: Path, mission_slug: str, *, target_branch: str) -> Refused | None:
    """``ACCEPTANCE_NOT_RECORDED`` when the Mission's acceptance was never recorded, else ``None``.

    Read from the ``meta.json`` ``accept`` writes into (:func:`specify_cli.acceptance.accept_record_dir`),
    through the canonical reader (:func:`specify_cli.mission_metadata.load_meta`). Every recorder sets
    a non-empty ``accepted_at`` there: ``spec-kitty accept`` in ``local`` and ``pr`` mode (lenient and
    strict alike) and ``orchestrator-api accept-mission``. ``accept --mode checklist`` records
    nothing, so it does not count.

    Not refused (``None``):

    - an ``accepted_at`` that is a non-empty string;
    - a non-empty ``merged_at``: the Mission's landing is already recorded, and a Mission
      consolidated before this check is not disturbed;
    - a merge record for the Mission exists (a ``--resume``, or a re-run after an interrupted or
      failed attempt): that run passed or predates this check, and the record's own recovery
      (``--resume`` / ``--abort``) owns it, so nothing in flight is stranded. Found by the
      executor's own lookup (every candidate key, then the stored slug), and a record that cannot
      be read counts as present;
    - ``meta.json`` is missing, unreadable or not an object, or the Mission or its status surface
      cannot be resolved: the run's own refusals own those cases.

    Acceptance recorded before later work-package transitions still counts; freshness is not
    judged here. Read-only.
    """
    from mission_runtime import ActionContextError
    from mission_runtime.refusals import StatusReadPathNotFound
    from specify_cli.acceptance import accept_record_dir
    from specify_cli.coordination.types import Refused
    from specify_cli.core.paths import MissionMetaReadError
    from specify_cli.mission_metadata import load_meta

    try:
        meta = load_meta(accept_record_dir(main_repo, mission_slug))
    except (ActionContextError, StatusReadPathNotFound, MissionMetaReadError, OSError, ValueError):
        return None
    if not isinstance(meta, dict):
        return None
    if _non_empty(meta.get("accepted_at")) or _non_empty(meta.get("merged_at")):
        return None
    if _merge_record_exists(main_repo, mission_slug):
        return None
    return Refused(
        error_code=ACCEPTANCE_NOT_RECORDED,
        message=(f"Mission '{mission_slug}' has no recorded acceptance (meta.json has no accepted_at), so it is not consolidated onto '{target_branch}'."),
        destination_ref=target_branch,
        next_step=f"Run `spec-kitty accept --mission {mission_slug}`, then re-run consolidate.",
    )


def _non_empty(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _merge_record_exists(main_repo: Path, mission_slug: str) -> bool:
    """Whether the executor would find a merge record for the Mission (its own lookup, ``resolve``)."""
    from specify_cli.consolidation.resolve import _load_merge_state_entry_for_mission
    from specify_cli.consolidation.state import ConsolidationStateReadError

    try:
        return _load_merge_state_entry_for_mission(main_repo, mission_slug) is not None
    except (ConsolidationStateReadError, OSError, ValueError):
        return True
